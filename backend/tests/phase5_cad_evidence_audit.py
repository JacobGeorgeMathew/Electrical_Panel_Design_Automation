"""Read-only audit of retained P5-T11 current/historical native artifacts.

Run from backend/: .venv/bin/python -m tests.phase5_cad_evidence_audit DIRECTORY
Reads actual float32 GLB vertex buffers, not just accessor bound metadata.
"""
import hashlib
import json
import math
from pathlib import Path
import struct
import sys
from xml.etree import ElementTree as ET

from app.persistence.assets import content_hash


def audit(directory):
    root = Path(directory)
    result = json.loads((root / 'result.json').read_text())
    assert result['status'] == 'PASS'
    summaries = []
    for case in result['cases']:
        path = root / case['scope']
        for kind, name in [('CAD_ASSEMBLY', 'assembly.json'), ('NATIVE_STEP', 'panel.step'),
                           ('NATIVE_PREVIEW', 'panel.glb'), ('NATIVE_VERIFICATION', 'verification.json')]:
            assert hashlib.sha256((path / name).read_bytes()).hexdigest() == case['hashes'][kind]
        report = json.loads((path / 'verification.json').read_text())
        revision = json.loads((path / 'revision.json').read_text())
        assembly = json.loads((path / 'assembly.json').read_text())
        metadata = json.loads(ET.parse(path / 'panel.svg').getroot().find(
            '{http://www.w3.org/2000/svg}metadata').text)
        assert metadata['pdm_sha256'] == report['pdm_sha256'] == content_hash(revision['pdm'])
        assert metadata['units'] == report['units'] == report['reopen']['units'] == 'mm'
        assert metadata['revision_id'] == report['revision_id'] == revision['revision_id']
        before = {i['feature_id']: i for i in report['export']['instances']}
        after = {i['feature_id']: i for i in report['reopen']['occurrences']}
        expected = {i['feature_id']: i for i in assembly['instances']}
        assert set(before) == set(after) == set(expected)
        errors, volumes = [], []
        for key, item in after.items():
            assert item['valid'] and item['solid_count'] == 1
            assert expected[key]['object_id'] in item['parents']
            errors.extend(abs(x-y) for x, y in zip(item['bounds_mm'], before[key]['bounds_mm']))
            delta = abs(item['volume_mm3'] - before[key]['volume_mm3'])
            assert delta <= max(1e-6, before[key]['volume_mm3'] * 1e-6)
            volumes.append(delta / before[key]['volume_mm3'])
        assert max(errors) <= .05
        data = (path / 'panel.glb').read_bytes()
        assert struct.unpack_from('<4sII', data) == (b'glTF', 2, len(data))
        size = struct.unpack_from('<I', data, 12)[0]
        gltf = json.loads(data[20:20+size])
        assert gltf['asset']['extras']['mm_to_render'] == .001
        assert {n['extras']['feature_id'] for n in gltf['nodes']} == set(expected)
        mesh_errors = []
        for node in gltf['nodes']:
            accessor = gltf['accessors'][gltf['meshes'][node['mesh']]['primitives'][0]['attributes']['POSITION']]
            assert accessor['componentType'] == 5126 and accessor['type'] == 'VEC3'
            view = gltf['bufferViews'][accessor['bufferView']]
            assert view.get('byteStride', 12) == 12
            offset = 28 + size + view.get('byteOffset', 0) + accessor.get('byteOffset', 0)
            values = struct.unpack_from('<' + str(accessor['count'] * 3) + 'f', data, offset)
            assert all(math.isfinite(v) for v in values)
            bounds = [min(values[k::3]) for k in range(3)] + [max(values[k::3]) for k in range(3)]
            native = after[node['extras']['feature_id']]['bounds_mm']
            mesh_errors.extend(abs(x * 1000 - y) for x, y in zip(bounds, native))
        assert max(mesh_errors) <= .101
        summaries.append(dict(scope=case['scope'], solids=len(expected),
            maximum_named_bounds_error_mm=max(errors), maximum_relative_volume_error=max(volumes),
            maximum_actual_glb_bounds_error_mm=max(mesh_errors), native_python=report['export']['python_version']))
    return dict(status='PASS', cases=summaries, human_acceptance='PENDING')


if __name__ == '__main__':
    print(json.dumps(audit(sys.argv[1]), indent=2))
