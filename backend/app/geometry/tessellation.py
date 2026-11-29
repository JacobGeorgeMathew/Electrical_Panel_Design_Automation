"""Identity-preserving native GLB in metres, cached by exact declared inputs."""
import json
import math
import struct
from threading import RLock

from app.models.cad_document import AssemblyInput
from app.persistence.assets import canonical_json, content_hash
from app.jobs.worker import WorkerFailure

VERSION = 'native-tessellation-2'


def tessellation_key(assembly: AssemblyInput):
    return content_hash(dict(generator=VERSION, assembly=assembly.model_dump(mode='json')))


def native_glb(assembly: AssemblyInput, meshes: list[dict]) -> bytes:
    expected = {i.feature_id: i for i in assembly.instances}
    if len(meshes) != len(expected) or {m.get('feature_id') for m in meshes} != set(expected):
        raise WorkerFailure('TESSELLATION_IDENTITY_INVALID')
    binary = bytearray()
    gltf = dict(asset=dict(version='2.0', generator=VERSION,
                          extras=dict(source_units='mm', render_units='m', mm_to_render=.001,
                                      linear_deflection_mm=assembly.tolerance.tessellation_mm,
                                      geometry_feature_version=assembly.feature_version,
                                      kernel=assembly.kernel.model_dump(), geometry_quality='NATIVE_VALIDATED',
                                      engineering_validation='SEPARATE')),
                scene=0, scenes=[{'nodes': []}], nodes=[], meshes=[], buffers=[], bufferViews=[], accessors=[])

    def accessor(values, code, component, kind, count, bounds=None):
        while len(binary) % 4:
            binary.append(0)
        start = len(binary)
        binary.extend(struct.pack('<'+str(len(values))+code, *values))
        view = len(gltf['bufferViews'])
        gltf['bufferViews'].append(dict(buffer=0, byteOffset=start, byteLength=len(binary)-start))
        item = dict(bufferView=view, componentType=component, count=count, type=kind)
        if bounds:
            item.update(min=bounds[0], max=bounds[1])
        gltf['accessors'].append(item)
        return len(gltf['accessors'])-1

    total_vertices = 0
    for mesh in meshes:
        instance = expected[mesh['feature_id']]
        vertices, triangles = mesh['vertices_mm'], mesh['triangles']
        total_vertices += len(vertices)
        if (mesh['object_id'] != instance.object_id or not 3 <= len(vertices) <= 500000
                or total_vertices > 1000000 or not 1 <= len(triangles) <= 1000000
                or any(len(v) != 3 or any(type(x) not in (int, float) or not math.isfinite(x) or abs(x) > 100000 for x in v) for v in vertices)
                or any(len(t) != 3 or any(type(index) is not int or not 0 <= index < len(vertices) for index in t) for t in triangles)):
            raise WorkerFailure('TESSELLATION_INPUT_INVALID')
        # Flat normals preserve native sharp feature edges without relying on a
        # browser to reconstruct vertex normals across distinct BREP faces.
        positions, normals = [], []
        for triangle in triangles:
            a, b, c = [vertices[index] for index in triangle]
            u, v = [b[k]-a[k] for k in range(3)], [c[k]-a[k] for k in range(3)]
            normal = [u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0]]
            length = math.sqrt(sum(n*n for n in normal))
            if length < 1e-12:
                raise WorkerFailure('TESSELLATION_DEGENERATE')
            for point in (a, b, c):
                positions.extend(x/1000 for x in point)
                normals.extend(n/length for n in normal)
        bounds = [[min(positions[k::3]) for k in range(3)], [max(positions[k::3]) for k in range(3)]]
        attrs = dict(POSITION=accessor(positions, 'f', 5126, 'VEC3', len(positions)//3, bounds),
                     NORMAL=accessor(normals, 'f', 5126, 'VEC3', len(normals)//3))
        index = len(gltf['meshes'])
        gltf['meshes'].append(dict(primitives=[dict(attributes=attrs, mode=4)]))
        extras = dict(id=instance.feature_id, feature_id=instance.feature_id, object_id=instance.object_id,
                      pdm_component_id=instance.object_id, cem_component_id=instance.cem_component_id,
                      model_version=instance.model_version)
        if instance.feature.kind == 'TUBE':
            extras.update(route_id=instance.feature.route_id, conductor_id=instance.feature.conductor_id,
                          net_id=instance.feature.net_id)
        gltf['nodes'].append(dict(name=instance.feature_id, mesh=index, extras=extras))
        gltf['scenes'][0]['nodes'].append(index)
        if len(binary) > 32*1024**2:
            raise WorkerFailure('TESSELLATION_OUTPUT_LIMIT')
    gltf['buffers'] = [dict(byteLength=len(binary))]
    document = canonical_json(gltf)
    document += b' '*((-len(document)) % 4)
    binary += b'\0'*((-len(binary)) % 4)
    return (struct.pack('<4sII', b'glTF', 2, 12+8+len(document)+8+len(binary))
            + struct.pack('<I4s', len(document), b'JSON')+document
            + struct.pack('<I4s', len(binary), b'BIN\0')+binary)


class TessellationCache:
    """Bounded process-local index; managed content bytes remain immutable.

    A restart evicts the index safely. Every hit re-verifies managed hashes.
    """
    def __init__(self, assets):
        self.assets, self._entries, self._lock = assets, {}, RLock()

    def preview(self, assembly, *, cancelled=lambda: False):
        from app.geometry.native_worker import NativeKernel
        key = tessellation_key(assembly)
        with self._lock:
            ref = self._entries.get(key)
        if ref:
            self.assets.verified_path(ref['storage_key'], ref['sha256'], ref['byte_size'])
            return ref
        result = NativeKernel().assembly(assembly, cancelled=cancelled)
        data = native_glb(assembly, json.loads(result['files']['preview.json']))
        ref = self.assets.put(data, 'glb')
        with self._lock:
            if len(self._entries) >= 128:
                self._entries.pop(next(iter(self._entries)))
            self._entries[key] = ref
        return ref
