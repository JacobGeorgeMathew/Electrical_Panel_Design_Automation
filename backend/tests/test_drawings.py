"""Saved-input geometry, independent PDF reading and frozen-artifact regression."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from xml.etree import ElementTree as ET

import pytest

from app.documents import drawings
from app.documents.drawings import render_drawings, drawing_files, saved_drawing
from app.persistence.assets import AssetStore
from app.persistence.repositories import PersistenceError
from tests.fixtures.cad_reference.spike import load_reference

NS = {'s': 'http://www.w3.org/2000/svg'}


@pytest.fixture
def reference():
    _, pdm = load_reference()
    schematic = dict(coordinate_system='schematic-mm-top-left', width=300, height=400,
        symbols=[dict(id='COUPON', x=40, y=60, width=100, height=60, label='COUPON\n40A',
            terminals=[dict(id='T', port_id='COUPON:T', x=90, y=60, direction='TOP')]),
            dict(id='PANEL_ROOT', x=40, y=200, width=110, height=60, label='Panel',
            terminals=[dict(id='EARTH_STUD', port_id='PANEL_ROOT:EARTH_STUD', x=95, y=200, direction='TOP')])],
        wires=[dict(id='CONN-REFERENCE', source_port_id='COUPON:T', target_port_id='PANEL_ROOT:EARTH_STUD',
            waypoints=[dict(x=90, y=60), dict(x=90, y=180), dict(x=95, y=180), dict(x=95, y=200)],
            junctions=[])])
    return dict(pdm=pdm.model_dump(mode='json'), schematic=schematic, validation_errors=[])


def root(data):
    return ET.fromstring(data)


def text_labels(data):
    return [g.attrib['aria-label'] for g in root(data).findall('s:g', NS)]


def object_rects(data, identity):
    return [r for r in root(data).findall('s:rect', NS)
            if r.get('data-object-id') == identity and r.get('data-source')]


def test_reference_dimensions_offsets_pivot_pin_labels_and_status(reference):
    before = deepcopy(reference)
    output = render_drawings(reference, 'saved-revision-A')
    assert reference == before
    assert output == render_drawings(reference, 'saved-revision-A')
    panel = root(output['panel.svg'])
    metadata = json.loads(panel.find('s:metadata', NS).text)
    assert metadata['units'] == 'mm' and metadata['scale'] == .2
    assert metadata['revision_id'] == 'saved-revision-A'
    # Independent approved coupon expectations: rotation moves lower X from
    # 80 to 70, lower Y from 100 to 110; no second mounting-plate offset.
    expected = load_reference()[0]['independent_expectations']
    for name, key in [('PDM-COUPON', 'mounted_part_bounds_mm'), ('BACKPLATE', 'backplate_bounds_mm')]:
        rectangles = object_rects(output['panel.svg'], name)
        assert len(rectangles) == 3
        assert all(json.loads(r.attrib['data-source'])['bounds_mm'] == expected[key] for r in rectangles)
    front = object_rects(output['panel.svg'], 'PDM-COUPON')[0]
    assert [float(front.get(k)) for k in ('x', 'y', 'width', 'height')] == pytest.approx([44, 89, 8, 4], abs=1e-6)
    labels = text_labels(output['panel.svg'])
    assert {'300 mm', '400 mm', '150 mm'} <= set(labels)
    assert any('PDM-COUPON | 40 x 20 x 30' in s for s in text_labels(output['panel-key.svg']))
    assert 'T' in text_labels(output['schematic.svg'])
    assert 'EARTH_STUD' in text_labels(output['schematic.svg'])
    assert any('NO RECORDED PHYSICAL VIOLATIONS' in s and 'NOT ESTABLISHED' in s for s in labels)
    # The coupon deliberately retains unresolved engineering evidence.
    assert reference['pdm']['routes'][0]['status'] == 'UNRESOLVED'
    reference['validation_errors'] = [{'severity': 'WARNING'}]
    assert any('PHYSICAL VIOLATIONS RECORDED' in s
               for s in text_labels(render_drawings(reference, 'A')['panel.svg']))


def typed_schematic(reference):
    page = reference['schematic']
    page.update(schema_version='1.0.0', page_id='saved-page', width_mm=page.pop('width'), height_mm=page.pop('height'))
    for symbol in page['symbols']:
        symbol.update(component_id=symbol['id'], position={k: symbol.pop(k) for k in ('x', 'y')},
            width_mm=symbol.pop('width'), height_mm=symbol.pop('height'), pins=symbol.pop('terminals'))
        for pin in symbol['pins']:
            pin.update(terminal_id=pin['id'], id=pin.pop('port_id'), position={k: pin.pop(k) for k in ('x', 'y')})
    for wire in page['wires']:
        wire.update(source_pin_id=wire.pop('source_port_id'), target_pin_id=wire.pop('target_port_id'))
    return reference


def test_typed_saved_page_keeps_edited_pin_labels_and_literal_xml(reference):
    typed_schematic(reference)
    reference['schematic']['symbols'][0]['pins'][0]['label'] = 'T<&"Ω'
    result = render_drawings(reference, 'revision-A')
    assert 'T<&"Ω' in text_labels(result['schematic.svg'])
    assert root(result['schematic.svg']).find('.//s:script', NS) is None
    assert b'<script' not in result['schematic.svg']
    assert all(u.get('href').startswith('#g') for u in root(result['schematic.svg']).findall('.//s:use', NS))
    assert b'/ToUnicode' in result['drawings.pdf'] and b'/Subtype /Type3' in result['drawings.pdf']


def test_long_saved_panel_identity_wraps_without_losing_characters(reference):
    text = 'PANEL-' + '0123456789abcdef'*3
    reference['schematic']['symbols'][1]['label'] = text
    output = render_drawings(reference, 'A')
    symbol_rows = [g.get('aria-label') for g in root(output['schematic.svg']).findall('s:g', NS)
                   if g.get('data-object-id') == 'PANEL_ROOT']
    assert ''.join(symbol_rows) == text


def test_panel_scale_reserves_paper_space_for_dimensions_and_title_block(reference):
    reference['pdm'].update(enclosure_height=850, enclosure_depth=100)
    panel = root(render_drawings(reference, 'A')['panel.svg'])
    assert json.loads(panel.find('s:metadata', NS).text)['scale'] == .1
    for rectangle in panel.findall('s:rect', NS):
        if rectangle.get('data-source'):
            assert float(rectangle.get('x'))+float(rectangle.get('width')) <= 400
            assert float(rectangle.get('y'))+float(rectangle.get('height')) <= 245


def test_crowded_pin_labels_rotate_without_changing_saved_pin_positions(reference):
    symbol = reference['schematic']['symbols'][0]
    symbol['terminals'].append(dict(id='L2_IN', port_id='COUPON:L2_IN', x=95, y=60, direction='TOP'))
    symbol['terminals'][0]['id'] = 'L1_IN'
    output = render_drawings(reference, 'A')
    page = root(output['schematic.svg'])
    labels = [g for g in page.findall('s:g', NS) if g.get('data-object-id') in ('COUPON:T', 'COUPON:L2_IN')]
    assert {g.get('aria-label') for g in labels} == {'L1_IN', 'L2_IN'}
    assert all('rotate(-90)' in g.get('transform') for g in labels)
    pins = [r for r in page.findall('s:rect', NS) if r.get('data-object-id') == 'COUPON:T']
    assert float(pins[0].get('x'))+.4 == 70  # original 90 mm at 1:2, plus 25 mm margin


@pytest.mark.parametrize('change,code', [
    ('missing_schematic', 'REVISION_OUTPUT_MISSING'),
    ('plate', 'DRAWING_GEOMETRY_UNAVAILABLE'), ('nan', 'DRAWING_GEOMETRY_UNAVAILABLE'),
    ('rotation', 'DRAWING_GEOMETRY_UNAVAILABLE'), ('outside', 'DRAWING_GEOMETRY_OUTSIDE'),
    ('pin', 'DRAWING_PIN_MISMATCH'), ('glyph', 'DRAWING_GLYPH_UNAVAILABLE'),
    ('limit', 'DRAWING_LIMIT_EXCEEDED'),
])
def test_missing_or_unsupported_inputs_fail_explicitly(reference, monkeypatch, change, code):
    if change == 'missing_schematic': reference['schematic'] = None
    if change == 'plate': reference['pdm']['mounting_plate_width'] = None
    if change == 'nan': reference['pdm']['enclosure_width'] = float('nan')
    if change == 'rotation': reference['pdm']['components'][0]['rotation_deg'] = 45
    if change == 'outside': reference['pdm']['components'][0]['position']['x'] = -100
    if change == 'pin': reference['schematic']['wires'][0]['waypoints'][0]['x'] = 91
    if change == 'glyph': reference['schematic']['symbols'][0]['label'] = '端子'
    if change == 'limit': monkeypatch.setattr(drawings, 'MAX_ENTITIES', 2)
    with pytest.raises(PersistenceError) as error:
        render_drawings(reference, 'old-revision')
    assert error.value.code == code
    assert '/home/' not in str(error.value)


def test_saved_bytes_survive_renderer_replacement_and_missing_asset_fails(reference, tmp_path, monkeypatch):
    assets = AssetStore(tmp_path)
    files = drawing_files(reference, 'A', assets)
    design = dict(output_manifest={'artifacts': files})
    original = {name: saved_drawing(design, name, assets)[0].read_bytes() for name in drawings.FORMATS}
    monkeypatch.setattr(drawings, 'render_drawings', lambda *args: pytest.fail('Historical rerender'))
    monkeypatch.setattr(drawings, 'VERSION', 'future-version')
    assert {name: saved_drawing(design, name, assets)[0].read_bytes() for name in original} == original
    path, ref = saved_drawing(design, 'panel.svg', assets)
    path.unlink()
    with pytest.raises(PersistenceError) as error:
        saved_drawing(design, 'panel.svg', assets)
    assert error.value.code == 'DRAWING_ASSET_UNAVAILABLE'
    with pytest.raises(PersistenceError) as error:
        saved_drawing({'output_manifest': None}, 'panel.svg', assets)
    assert error.value.code == 'REVISION_OUTPUT_MISSING'


def test_pdf_independent_poppler_reopen_dimensions_and_labels(reference, tmp_path):
    if not shutil.which('pdftotext') or not shutil.which('pdfinfo'):
        pytest.skip('Independent Poppler PDF reader unavailable')
    typed_schematic(reference)
    reference['schematic']['symbols'][0]['pins'][0]['label'] = 'T<&"Ω'
    output = render_drawings(reference, 'reference-revision')
    path = tmp_path/'drawings.pdf'
    path.write_bytes(output['drawings.pdf'])
    info = subprocess.run(['pdfinfo', str(path)], capture_output=True, check=True, text=True).stdout
    assert 'Pages:           3' in info and '1190.55 x 841.89 pts (A3)' in info
    text = subprocess.run(['pdftotext', '-layout', str(path), '-'], capture_output=True, check=True, text=True).stdout
    assert all(t in text for t in ('EARTH_STUD', 'COUPON', '300 mm', '400 mm', '150 mm',
                                  'reference-revision', 'NOT ESTABLISHED', 'T<&"Ω'))


def test_drawings_agree_with_executed_native_step_reopen(reference, tmp_path):
    if not os.environ.get('PANEL_NATIVE_RUNTIME'):
        pytest.skip('Pinned native runtime not requested')
    from app.geometry.step_export import export_assembly
    from tests.test_native_cad import reference_assembly
    assembly = reference_assembly()
    result = export_assembly(assembly)
    verification = json.loads(result['verification'])
    assert verification['export']['pid'] != verification['reopen']['pid']
    assert verification['reopen']['units'] == 'mm' and verification['reopen']['solid_count'] == 42
    output = render_drawings(reference, assembly.revision_id)
    expected = load_reference()[0]['independent_expectations']
    for object_id, feature_id, bounds in [('PDM-COUPON', 'PDM-COUPON-BODY', 'mounted_part_bounds_mm'),
                                         ('BACKPLATE', 'CAD-BACKPLATE', 'backplate_bounds_mm')]:
        occurrence = next(o for o in verification['reopen']['occurrences'] if o['feature_id'] == feature_id)
        assert occurrence['valid'] is True
        assert occurrence['bounds_mm'] == pytest.approx(expected[bounds], abs=.05)
        for rectangle in object_rects(output['panel.svg'], object_id):
            assert json.loads(rectangle.get('data-source'))['bounds_mm'] == pytest.approx(occurrence['bounds_mm'], abs=.05)
    # Optional retained review evidence is written once into a fresh directory.
    if os.environ.get('PANEL_DRAWING_EVIDENCE'):
        evidence = Path(os.environ['PANEL_DRAWING_EVIDENCE'])
        evidence.mkdir(parents=True, exist_ok=False)
        for name, data in output.items(): (evidence/name).write_bytes(data)
        (evidence/'reference.step').write_bytes(result['step'])
        (evidence/'native-verification.json').write_bytes(result['verification'])
        (evidence/'inputs.json').write_text(json.dumps(reference, indent=2))
        (evidence/'hashes.json').write_text(json.dumps({name: hashlib.sha256(data).hexdigest()
            for name, data in output.items()}, indent=2))


def test_revision_drawing_download_is_frozen_scoped_and_portable(api, postgres_database, monkeypatch):
    from app.services.project_service import ProjectService
    from tests.test_native_cad import seed_native_revision
    from tests.test_postgres import create, checked
    from tests.test_revision_reader import disable_generators
    service = ProjectService(postgres_database)
    project, other = create(api), create(api)
    first = seed_native_revision(service, project['id'], project['lock_version'], 4)
    base = '/api/projects/' + project['id'] + '/revisions/' + first['revision_id'] + '/drawings/'
    original = {}
    for name in drawings.FORMATS:
        response = api.get(base + name)
        assert response.status_code == 200, response.text
        original[name] = response.content
        assert response.headers['x-panel-revision'] == first['revision_id']
        assert response.headers['etag'] == hashlib.sha256(response.content).hexdigest()
        assert 'attachment' in response.headers['content-disposition']
    if os.environ.get('PANEL_DRAWING_BOARD_EVIDENCE'):
        evidence = Path(os.environ['PANEL_DRAWING_BOARD_EVIDENCE'])
        evidence.mkdir(parents=True, exist_ok=False)
        for name, data in original.items(): (evidence/name).write_bytes(data)
        (evidence/'inputs.json').write_text(json.dumps({k: first[k] for k in (
            'revision_id', 'revision_no', 'schematic', 'pdm', 'validation_errors')}, indent=2))
    second = seed_native_revision(service, project['id'], first['lock_version'], 5)
    assert second['revision_id'] != first['revision_id']
    disable_generators(monkeypatch)
    monkeypatch.setattr(drawings, 'render_drawings', lambda *a: pytest.fail('Historical drawing rerender'))
    for name, data in original.items():
        assert api.get(base + name).content == data
        assert api.get(base + name, headers={'Origin': 'https://hostile.invalid'}).status_code == 403
        wrong = '/api/projects/' + other['id'] + '/revisions/' + first['revision_id'] + '/drawings/' + name
        assert api.get(wrong).status_code == 404
    package = checked(api.get('/api/projects/' + project['id'] + '/export'))
    imported = checked(api.post('/api/projects/import', json=package), 201)
    revisions = checked(api.get('/api/projects/' + imported['id'] + '/revisions'))
    old = next(r for r in revisions if r['revision_no'] == first['revision_no'])
    for name, data in original.items():
        downloaded = api.get('/api/projects/' + imported['id'] + '/revisions/' + old['id'] + '/drawings/' + name)
        assert downloaded.status_code == 200, downloaded.text
        assert downloaded.content == data  # source revision printed on portable frozen bytes
