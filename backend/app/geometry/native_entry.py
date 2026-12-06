"""Fixed server-owned FreeCAD entry point; reads declarative JSON, never code.

This file runs under the archive's Python ABI, without backend dependencies.
"""
import json
import hashlib
import re
import time
import resource
import sys

STAGE = 'input'
FEATURE = ''
import os
from pathlib import Path

import FreeCAD as App
import Part


def stats(shape):
    # Conservative BREP boxes can overestimate curved-wire extrema by >0.5 mm.
    # Exact surface bounds must not depend on a cached preview triangulation.
    box = shape.optimalBoundingBox(False,False)
    result = dict(bounds_mm=[box.XMin, box.YMin, box.ZMin, box.XMax, box.YMax, box.ZMax],
                  valid=not shape.isNull() and shape.isValid(), volume_mm3=shape.Volume,
                  solid_count=len(shape.Solids))
    if not result['valid'] or result['solid_count'] < 1 or result['volume_mm3'] <= 0:
        raise ValueError('Invalid shape')
    return result


def build_feature(instance,transition=2):
    feature = instance['feature']
    kind = feature['kind']
    if kind == 'BOX':
        w, h, d = feature['dimensions_mm']
        shape = Part.makeBox(w, h, d)
        shape.translate(App.Vector(-w/2, -h/2, -d/2))
    elif kind == 'CYLINDER':
        shape = Part.makeCylinder(feature['radius_mm'], feature['height_mm'])
        shape.translate(App.Vector(0, 0, -feature['height_mm']/2))
    elif kind == 'TUBE':
        points = [App.Vector(*point) for point in feature['points_mm']]
        if feature.get('segments'):
            edges=[]
            for segment in feature['segments']:
                a,b=App.Vector(*segment['start_mm']),App.Vector(*segment['end_mm'])
                edges.append(Part.makeLine(a,b) if segment['kind']=='LINE' else
                    Part.Arc(a,App.Vector(*segment['mid_mm']),b).toShape())
            spine=Part.Wire(edges)
        else:
            spine = Part.Wire(Part.makePolygon(points).Edges)
        profile = Part.Wire([Part.makeCircle(feature['radius_mm'], points[0], points[1]-points[0])])
        return spine.makePipeShell([profile], True, False, transition)
    else:
        raise ValueError('Unsupported feature')
    placement = instance['placement']
    shape.Placement = App.Placement(App.Vector(*placement['centre_mm']),
        App.Rotation(*placement['quaternion_xyzw'])).multiply(shape.Placement)
    return shape


def build_assembly(assembly):
    global STAGE, FEATURE
    doc = App.newDocument('BoundedPanel')
    root = doc.addObject('App::Part', 'PanelAssembly')
    root.Label = assembly['pdm_id']
    groups, shapes, mapping = {}, [], []
    for instance in assembly['instances']:
        STAGE = 'build-feature'
        FEATURE = hashlib.sha256(instance['feature_id'].encode()).hexdigest()[:16]
        object_id = instance['object_id']
        if object_id not in groups:
            group = doc.addObject('App::Part', 'O_'+hashlib.sha256(object_id.encode()).hexdigest()[:32])
            # Distinct namespaces prevent STEP/FreeCAD from auto-renaming a
            # single-feature instance whose object ID equals its feature ID.
            group.Label = 'Instance:'+object_id if assembly['feature_version']=='panel-features-2' else object_id
            root.addObject(group)
            groups[object_id] = group
        name = 'F_'+hashlib.sha256(instance['feature_id'].encode()).hexdigest()[:32]
        obj = doc.addObject('Part::Feature', name)
        obj.Label = instance['feature_id']
        # RightCorner preserves the saved polygonal spine. RoundCorner fails
        # on tight 3D sampled fillets; retain it only for frozen v1 inputs.
        obj.Shape = build_feature(instance,1 if assembly['feature_version']=='panel-features-2' else 2)
        groups[object_id].addObject(obj)
        shape_stats = stats(obj.Shape)
        if shape_stats['solid_count'] != 1:
            raise ValueError('A bounded feature must produce one solid')
        mapping.append(dict(feature_id=instance['feature_id'], object_id=object_id,
                            model_version=instance['model_version'], native_name=name, **shape_stats))
        shapes.append(obj.Shape)
    doc.recompute()
    return doc, root, Part.makeCompound(shapes), mapping


def tessellate(shape, tolerance, absolute=False):
    if absolute:
        import MeshPart
        mesh=MeshPart.meshFromShape(Shape=shape,LinearDeflection=tolerance,AngularDeflection=.5,Relative=False)
        vertices=[p.Vector for p in mesh.Points]
        triangles=[f.PointIndices for f in mesh.Facets]
    else:
        vertices, triangles = shape.tessellate(tolerance)
    if not vertices or not triangles or len(vertices) > 500000 or len(triangles) > 1000000:
        raise ValueError('Tessellation limit')
    return dict(vertices_mm=[[v.x, v.y, v.z] for v in vertices], triangles=[list(t) for t in triangles])


def main():
    started = time.perf_counter()
    scratch = Path(os.environ['PANEL_NATIVE_DIRECTORY'])
    global STAGE
    try:
        request = json.loads((scratch/'request.json').read_text())
        pin = request['kernel']
        if ('.'.join(App.Version()[:3]) != pin['version'] or Part.OCC_VERSION != pin['occt']
                or sys.version_info[:2] != (3, 11)):
            response = {'error': 'NATIVE_RUNTIME_UNSUPPORTED'}
        elif request['operation'] == 'probe':
            response = {'kernel': pin, 'valid': True}
        elif request['operation'] == 'assembly':
            assembly = request['assembly']
            doc, root, shape, mapping = build_assembly(assembly)
            # Preserve the semantic hierarchy; an independent sidecar remains
            # authoritative regardless of downstream face/edge renumbering.
            import Import
            App.ParamGet('User parameter:BaseApp/Preferences/Mod/Part/STEP').SetString('Scheme', 'AP214IS')
            App.ParamGet('User parameter:BaseApp/Preferences/Units').SetInt('UserSchema', 0)
            STAGE = 'export-step'
            (scratch/'progress.json').write_text(json.dumps({'stage':STAGE}))
            Import.export([root], str(scratch/'model.step'))
            response = dict(kernel=pin, **stats(shape), instances=mapping,
                            solids=[stats(s) for s in shape.Solids])
            meshes = []
            (scratch/'progress.json').write_text(json.dumps({'stage':'tessellate'}))
            by_name = {obj.Name: obj for obj in doc.Objects}
            for item in mapping:
                STAGE = 'tessellate'
                meshes.append(dict(feature_id=item['feature_id'], object_id=item['object_id'],
                    **tessellate(by_name[item['native_name']].Shape, assembly['tolerance']['tessellation_mm'],
                                 absolute=assembly['feature_version']=='panel-features-2')))
            (scratch/'progress.json').write_text(json.dumps({'stage':'preview-json'}))
            (scratch/'preview.json').write_text(json.dumps(meshes, allow_nan=False))
        elif request['operation'] == 'import':
            STAGE = 'import-step'
            shape = Part.read(str(scratch/'input.step'))
            source_stats = stats(shape)
            if source_stats['solid_count'] > 1000:
                raise ValueError('Solid limit')
            shape.translate(App.Vector(*[-v for v in request['origin_mm']]))
            mapping, meshes = [], []
            for index, solid in enumerate(shape.Solids):
                identity = request['source_sha256']+'-solid-'+str(index)
                mapping.append(dict(feature_id=identity, object_id=identity, **stats(solid)))
                meshes.append(dict(feature_id=identity, object_id=identity, **tessellate(solid, .1)))
            (scratch/'preview.json').write_text(json.dumps(meshes, allow_nan=False))
            response = dict(kernel=pin, **stats(shape), source=source_stats, instances=mapping,
                            source_sha256=request['source_sha256'], origin_mm=request['origin_mm'],
                            solids=[stats(s) for s in shape.Solids], units='mm')
        elif request['operation'] == 'reopen':
            # This process receives STEP only, never source PDM/features or BREP.
            path = scratch/'input.step'
            STAGE = 'read-step'
            shape = Part.read(str(path))
            import Import
            doc = App.newDocument('IndependentSTEPReader')
            STAGE = 'read-hierarchy'
            Import.insert(str(path), doc.Name)
            STAGE = 'read-occurrences'
            occurrences = []
            for obj in doc.Objects:
                if (hasattr(obj, 'Shape') and not hasattr(obj, 'Group')
                        and not obj.Shape.isNull() and obj.Shape.Solids):
                    labels = [p.Label for p in obj.InList if p.TypeId == 'App::Part']
                    parents = [label[len('Instance:'):] if label.startswith('Instance:') else label for label in labels]
                    occurrences.append(dict(feature_id=obj.Label, parents=parents, parent_instance_labels=labels, **stats(obj.Shape)))
            text = path.read_text(encoding='ascii', errors='replace')
            response = dict(kernel=pin, **stats(shape), solids=[stats(s) for s in shape.Solids],
                occurrences=occurrences, source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                units='mm' if re.search(r'SI_UNIT\s*\(\s*\.MILLI\.\s*,\s*\.METRE\.\s*\)', text) else 'UNVERIFIED')
        else:
            raise ValueError('Unsupported operation')
    except Exception as error:
        response = {'error': 'NATIVE_GEOMETRY_FAILED', 'stage': STAGE, 'exception': type(error).__name__, 'feature': FEATURE}
    response.update(pid=os.getpid(), operation_ms=(time.perf_counter()-started)*1000,
                    max_rss_kib_linux=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                    freecad_build=App.Version(), python_version=sys.version.split()[0],
                    occt_version=Part.OCC_VERSION,bounds_method='OCCT-optimal-no-triangulation')
    (scratch/'response.json').write_text(json.dumps(response, allow_nan=False))


if os.environ.get('PANEL_NATIVE_DIRECTORY') and not os.environ.get('PANEL_NATIVE_ENTERED'):
    os.environ['PANEL_NATIVE_ENTERED'] = '1'
    main()
