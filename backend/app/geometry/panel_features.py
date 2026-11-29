"""Bounded panel features derived from saved PDM, with stable semantic IDs."""
from app.models.cad_document import AssemblyInput, GeometryInstance, Placement
from app.models.identity import finite_tree
from app.models.pdm import PhysicalDesignModel
from app.persistence.assets import content_hash
from app.services.cad_engine import CADEngine
from app.services.design_errors import DesignError
import math


def saved_wire_segments(route):
    """Freeze analytic fillets from saved waypoints and already-validated radii.

    No routing/refitting occurs here. Export consumes these fixed parameters,
    avoiding thousands of polygonal miter faces for a sampled circular bend.
    """
    from app.services.wire_geometry import sub,add,mul,unit,dot
    points=[]
    for point in route.waypoints:
        p=(point.x,point.y,point.z)
        if not points or math.dist(points[-1],p)>1e-7:points.append(p)
    cursor=points[0];radii=iter(route.geometry.bend_radii_mm);segments=[]
    def line(end):
        nonlocal cursor
        if math.dist(cursor,end)>1e-7:segments.append(dict(kind='LINE',start_mm=cursor,end_mm=end))
        cursor=end
    for a,b,c in zip(points,points[1:],points[2:]):
        u,v=unit(sub(a,b)),unit(sub(c,b));angle=math.acos(max(-1,min(1,dot(u,v))))
        if angle>math.pi-1e-6:continue
        radius=next(radii);trim=radius/math.tan(angle/2)
        entry,exit=add(b,mul(u,trim)),add(b,mul(v,trim))
        centre=add(b,mul(unit(add(u,v)),radius/math.sin(angle/2)))
        middle=add(centre,mul(unit(add(unit(sub(entry,centre)),unit(sub(exit,centre)))),radius))
        line(entry)
        segments.append(dict(kind='ARC',start_mm=entry,mid_mm=middle,end_mm=exit,radius_mm=radius))
        cursor=exit
    line(points[-1])
    if next(radii,None) is not None:raise ValueError('Saved bend count differs from the spine.')
    return segments


def panel_assembly(pdm: PhysicalDesignModel | dict, revision_id: str, *, model_versions: dict[str, str],
                   tolerance=None) -> AssemblyInput:
    source = pdm.model_dump(mode='json') if isinstance(pdm, PhysicalDesignModel) else pdm
    source_hash = content_hash(source)
    pdm = PhysicalDesignModel.model_validate(source)
    finite_tree(pdm)
    if any(route.geometry is None or route.geometry.status != 'PASS' for route in pdm.routes):
        raise DesignError('WIRE_GEOMETRY_UNVALIDATED', 'Saved wire geometry is unavailable.')
    if pdm.validation_results:
        raise DesignError('PHYSICAL_VALIDATION_FAILED', 'Saved physical violations prevent exact export.')
    components = {c.id: c for c in pdm.components}
    hardware = {i.id for i in [*pdm.rails, *pdm.ducts, *pdm.accessories]}
    primitives = CADEngine().generate_parametric_geometry(pdm)['primitives']
    instances = []
    for primitive in primitives:
        kind = primitive['type']
        if kind == 'ENVELOPE':
            continue
        if kind not in {'BOX', 'CYLINDER', 'TUBE'}:
            raise DesignError('UNSUPPORTED_CAD_FEATURE', 'Exact panel feature is unsupported.')
        feature_id = primitive['id']
        owner = primitive.get('pdm_component_id') or primitive.get('object_id')
        if kind == 'TUBE':
            owner = primitive['route_id']
            feature = dict(kind=kind, points_mm=[tuple(p[k] for k in ('x', 'y', 'z')) for p in primitive['points']],
                           radius_mm=primitive['radius'], route_id=owner, conductor_id=primitive['conductor_id'],
                           net_id=primitive['net_id'])
            route=next(r for r in pdm.routes if r.id==owner)
            feature['segments']=saved_wire_segments(route)
            placement = Placement()
        else:
            if kind == 'BOX':
                feature = dict(kind=kind, dimensions_mm=tuple(primitive['dimensions'][k] for k in ('width', 'height', 'depth')))
            else:
                feature = dict(kind=kind, radius_mm=primitive['radius'], height_mm=primitive['height'])
            placement = Placement(centre_mm=tuple(primitive['position'][k] for k in ('x', 'y', 'z')),
                                  quaternion_xyzw=primitive.get('rotation_xyzw', (0, 0, 0, 1)))
        owner = owner or ('BACKPLATE' if feature_id == 'CAD-BACKPLATE' else pdm.enclosure_id)
        if owner in components:
            model = components[owner].cad_model_version_id
            if not model or model_versions.get(owner) != model:
                raise DesignError('CAD_MODEL_PIN_MISSING', 'Exact component model version is required.')
        else:
            model = model_versions.get(owner, 'panel-features-1')
        dependencies = ('CAD-BACKPLATE',) if owner in components or owner in hardware else ()
        instances.append(GeometryInstance(feature_id=feature_id, object_id=owner, pdm_id=pdm.id,
            parent_id=pdm.id, cem_component_id=primitive.get('cem_component_id'), model_version=model,
            dependencies=dependencies, placement=placement, feature=feature,
            color=primitive.get('color', '#94A3B8')))
    kwargs = {'tolerance': tolerance} if tolerance is not None else {}
    return AssemblyInput(pdm_id=pdm.id, revision_id=revision_id, pdm_sha256=source_hash,
                         instances=tuple(instances), **kwargs)
