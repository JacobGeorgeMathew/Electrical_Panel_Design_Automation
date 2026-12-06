"""Cross-representation acceptance on actual native current/historical exports.

Disposable low-level publications are test histories, never engineering approval.
"""
import hashlib
import json
import os
from pathlib import Path
import struct
from xml.etree import ElementTree as ET

import pytest

from app.jobs.runner import JobRunner
from app.persistence.assets import content_hash
from app.services.project_service import ProjectService
from tests.test_native_cad import seed_native_revision
from tests.test_postgres import checked, create


def test_current_and_historical_native_outputs_match_frozen_documents(
    api, postgres_database, monkeypatch,
):
    if not os.environ.get('PANEL_NATIVE_RUNTIME'):
        pytest.skip('Pinned native runtime required for cross-representation acceptance')
    from tests.native_step_completion_support import export_frozen_only
    from app.jobs import runner as runner_module

    api.app.state.cad_executor.shutdown()
    project = create(api)
    service = ProjectService(postgres_database, executor=object())
    first = seed_native_revision(service, project['id'], project['lock_version'], 4)
    head = seed_native_revision(service, project['id'], first['lock_version'], 5)
    # Includes frozen SVG/PDF, primitive GLB, script and exact declaration bytes.
    originals = {
        revision['revision_id']: {a['id']: api.get(a['url']).content for a in revision['artifacts']}
        for revision in (first, head)
    }
    # The child and parent both forbid reconstructing inputs during export.
    monkeypatch.setattr(runner_module, 'export_cad', export_frozen_only)
    from app.geometry import panel_features
    monkeypatch.setattr(panel_features, 'panel_assembly', lambda *a, **k: pytest.fail('Rebuilt assembly'))
    runner = JobRunner(postgres_database)
    evidence = os.environ.get('PANEL_PHASE5_ACCEPTANCE_EVIDENCE')
    if evidence:
        directory = Path(evidence).resolve()
        directory.mkdir(parents=True, exist_ok=False)
    summaries = []
    for scope, revision in [('historical', first), ('current', head)]:
        base = '/api/projects/' + project['id']
        request = dict(file_format='STEP', expected_version=head['lock_version'],
                       revision_id=revision['revision_id'])
        job = checked(api.post(base + '/cad-generation', json=request), 202)
        assert runner.run_once() is True
        status = checked(api.get(base + '/cad-generation/' + job['id']))
        assert status['status'] == 'READY'
        saved = service.load_revision(project['id'], revision['revision_id'])
        by_kind = {a['type']: a for a in saved['artifacts']}
        payloads = {kind: api.get(by_kind[kind]['url']).content for kind in (
            'CAD_ASSEMBLY', 'NATIVE_STEP', 'NATIVE_PREVIEW', 'NATIVE_VERIFICATION')}
        for kind, data in payloads.items():
            assert hashlib.sha256(data).hexdigest() == by_kind[kind]['sha256']
        assembly = json.loads(payloads['CAD_ASSEMBLY'])
        report = json.loads(payloads['NATIVE_VERIFICATION'])
        assert report['revision_id'] == assembly['revision_id'] == revision['revision_id']
        assert report['pdm_sha256'] == assembly['pdm_sha256'] == content_hash(revision['pdm'])
        assert report['assembly_sha256'] == by_kind['CAD_ASSEMBLY']['sha256']
        assert report['units'] == report['reopen']['units'] == assembly['units'] == 'mm'
        assert report['geometry_quality'] == 'PASS' and report['reopen']['valid']
        assert report['export']['pid'] != report['reopen']['pid']
        expected = {i['feature_id']: i for i in assembly['instances']}
        occurrences = {o['feature_id']: o for o in report['reopen']['occurrences']}
        assert set(occurrences) == set(expected)
        assert report['export']['solid_count'] == report['reopen']['solid_count'] == len(expected)
        pdm = revision['pdm']
        routes = {r['id']: r for r in pdm['routes']}
        assert {i['feature']['route_id'] for i in expected.values() if i['feature']['kind'] == 'TUBE'} == set(routes)
        for component in pdm['components']:
            parts = [i for i in expected.values() if i['object_id'] == component['id']]
            assert parts
            assert all(i['cem_component_id'] == component['cem_component_id']
                       and i['model_version'] == component['cad_model_version_id'] for i in parts)
        enclosure = [0, 0, 0, pdm['enclosure_width'], pdm['enclosure_height'], pdm['enclosure_depth']]
        shell = [occurrences['CABINET-' + side]['bounds_mm']
                 for side in ('REAR', 'LEFT', 'RIGHT', 'TOP', 'BOTTOM')]
        shell_bounds = [min(b[k] for b in shell) for k in range(3)]
        shell_bounds += [max(b[k] for b in shell) for k in range(3, 6)]
        assert shell_bounds == pytest.approx(enclosure, abs=.05)

        glb = payloads['NATIVE_PREVIEW']
        size = struct.unpack_from('<I', glb, 12)[0]
        gltf = json.loads(glb[20:20+size])
        assert gltf['asset']['extras']['mm_to_render'] == .001
        assert {n['extras']['feature_id'] for n in gltf['nodes']} == set(expected)
        for node in gltf['nodes']:
            identity = node['extras']['feature_id']
            assert node['extras']['object_id'] == expected[identity]['object_id']
            assert node['extras']['model_version'] == expected[identity]['model_version']
            feature = expected[identity]['feature']
            if feature['kind'] == 'TUBE':
                route = routes[feature['route_id']]
                for key in ('route_id', 'conductor_id', 'net_id'):
                    assert node['extras'][key] == feature[key] == route['id' if key == 'route_id' else key]
                for index in (0, -1):
                    assert feature['points_mm'][index] == [route['geometry']['centerline'][index][k] for k in 'xyz']
            accessor = gltf['accessors'][gltf['meshes'][node['mesh']]['primitives'][0]['attributes']['POSITION']]
            assert accessor['min'] + accessor['max'] == pytest.approx(
                [v / 1000 for v in occurrences[identity]['bounds_mm']], abs=.000101)

        svg = api.get(base + '/revisions/' + revision['revision_id'] + '/drawings/panel.svg').content
        panel = ET.fromstring(svg)
        ns = {'s': 'http://www.w3.org/2000/svg'}
        metadata = json.loads(panel.find('s:metadata', ns).text)
        assert metadata['pdm_sha256'] == report['pdm_sha256']
        assert metadata['schematic_sha256'] == content_hash(revision['schematic'])
        assert metadata['units'] == 'mm' and metadata['revision_id'] == revision['revision_id']
        rectangles = [r for r in panel.findall('s:rect', ns) if r.get('data-source')]
        owners = {r.get('data-object-id') for r in rectangles}
        assert {c['id'] for c in pdm['components']} <= owners
        assert len([r for r in rectangles if r.get('data-object-id') == pdm['enclosure_id']]) == 3
        for rectangle in rectangles:
            if rectangle.get('data-object-id') == pdm['enclosure_id']:
                assert json.loads(rectangle.get('data-source'))['bounds_mm'] == pytest.approx(enclosure, abs=.05)
        # Drawings promise envelopes; native detailed device surfaces are not
        # equated to those envelopes. The backplate is an exact common solid.
        plate = [pdm['mounting_plate_' + k] for k in 'xyz']
        plate += [plate[0] + pdm['mounting_plate_width'],
                  plate[1] + pdm['mounting_plate_height'], plate[2] + 3]
        assert occurrences['CAD-BACKPLATE']['bounds_mm'] == pytest.approx(plate, abs=.05)
        assert len([r for r in rectangles if r.get('data-object-id') == 'BACKPLATE']) == 3
        for rectangle in rectangles:
            if rectangle.get('data-object-id') == 'BACKPLATE':
                assert json.loads(rectangle.get('data-source'))['bounds_mm'] == pytest.approx(plate, abs=.05)
        for artifact in revision['artifacts']:
            assert api.get(artifact['url']).content == originals[revision['revision_id']][artifact['id']]
        assert service.load_revision(project['id'])['snapshot_sha256'] == head['snapshot_sha256']
        assert checked(api.post(base + '/cad-generation', json=request), 202)['id'] == job['id']
        summary = dict(scope=scope, revision_id=revision['revision_id'],
                       components=len(pdm['components']), routes=len(pdm['routes']),
                       solids=len(expected), pdm_sha256=report['pdm_sha256'],
                       enclosure_bounds_mm=enclosure, native_assembly_bounds_mm=report['reopen']['bounds_mm'],
                       hashes={kind: hashlib.sha256(data).hexdigest() for kind, data in payloads.items()},
                       units='mm', render_units='m', no_regeneration=True,
                       original_bytes_preserved=True, head_unchanged=True)
        summaries.append(summary)
        if evidence:
            case = directory / scope
            case.mkdir()
            for kind, name in [('NATIVE_STEP', 'panel.step'), ('NATIVE_PREVIEW', 'panel.glb'),
                               ('NATIVE_VERIFICATION', 'verification.json'), ('CAD_ASSEMBLY', 'assembly.json')]:
                (case / name).write_bytes(payloads[kind])
            (case / 'panel.svg').write_bytes(svg)
            (case / 'revision.json').write_text(json.dumps(revision, indent=2))
    if evidence:
        (directory / 'result.json').write_text(json.dumps(dict(status='PASS', cases=summaries), indent=2))
