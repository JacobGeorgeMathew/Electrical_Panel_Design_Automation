"""Frozen wiring identity and conservative cut-length evidence; no human approval."""
from copy import deepcopy
import csv
import io
import json

import pytest

from app.documents import wiring_export
from app.documents.wiring_export import allowance_basis_sha256, wiring_schedule, wire_cut_csv
from app.persistence.assets import content_hash
from app.persistence.repositories import PersistenceError


def freeze(design):
    bundle = design['output_manifest']
    for kind in ('CEM', 'PDM'):
        bundle['outputs'][kind] = {'sha256': content_hash(design[kind.lower()])}
    design['output_manifest_sha256'] = content_hash(bundle)
    design['manifest']['output_manifest_sha256'] = design['output_manifest_sha256']
    design['snapshot_sha256'] = content_hash(dict(cem=content_hash(design['cem']),
        pdm=content_hash(design['pdm']), manifest=design['manifest']))
    return design


@pytest.fixture
def design():
    connection = dict(id='C1', net_id='N1', from_component='Q1', from_terminal='OUT',
        to_component='X1', to_terminal='IN', wire_class='POWER',
        conductor_material=None, cross_section_mm2=None, insulation_type=None)
    route = dict(id='R1', conductor_id='C1', net_id='N1', from_component='Q1',
        from_terminal='OUT', to_component='X1', to_terminal='IN', wire_class='POWER',
        length_mm=100.1, waypoints=[dict(x=0, y=0, z=0), dict(x=100.1, y=0, z=0)],
        status='PASS', dimension_source='generic-preview-estimate', wire_diameter_mm=3,
        geometry=dict(id='G1', route_id='R1', centerline_length_mm=97.2, status='PASS',
            checks=[dict(type='WIRE_SEPARATION', status='UNRESOLVED')]))
    return freeze(dict(revision_id='saved-revision', revision_no=1,
        output_manifest={'project_revision_id': 'saved-revision', 'outputs': {}},
        manifest={'engine_version': 'frozen-engine'}, validation_errors=[],
        cem=dict(panel_type='DB', components=[dict(id='Q1', terminals=[{'id': 'OUT'}]),
            dict(id='X1', terminals=[{'id': 'IN'}, {'id': 'SPARE'}])],
            connections=[connection], nets=[dict(id='N1', wire_class='POWER',
                                               connections=[deepcopy(connection)])]),
        pdm=dict(routes=[route], construction={}, validation_policy={'version': 'strict-v1'})))


def approve(design, value=20):
    """Synthetic review-shaped metadata only; never an engineering signature."""
    record = dict(connection_id='C1', route_id='R1',
        basis_sha256=allowance_basis_sha256(design['cem']['connections'][0], design['pdm']['routes'][0]),
        basis='ROUTED_POLYLINE_MM', allowance_mm=value, status='APPROVED',
        approved_by='SYNTHETIC TEST REVIEWER', decision_id='TEST-ONLY', reference='fixture only')
    design['pdm']['construction']['wiring_export'] = dict(schema_version='1.0.0', cut_allowances=[record])
    freeze(design)
    return record


def row(design):
    return wiring_schedule(design)['connections'][0]


def test_schedule_preserves_unique_sources_lengths_and_unused_terminals(design):
    before = deepcopy(design)
    schedule = wiring_schedule(design)
    wire = schedule['connections'][0]
    assert wire['connection_id'] == 'C1' and wire['route_id'] == 'R1'
    assert wire['stored_connection'] == design['cem']['connections'][0]
    assert wire['routed_length_mm'] == 100.1
    assert wire['preview_centerline_length_mm'] == 97.2
    assert wire['approved_cut_allowance_mm'] is None
    assert wire['provisional_cut_length_mm'] is None
    assert not wire['manufacturing_ready'] and not schedule['manufacturing_ready']
    assert 'CUT_ALLOWANCE_MISSING' in wire['blockers']
    assert 'MISSING_OR_INVALID_CROSS_SECTION_MM2' in wire['blockers']
    assert 'MANUFACTURER_CONDUCTOR_DETAILS_UNRESOLVED' in wire['blockers']
    assert wire['conductor_specification']['insulation_diameter_mm'] is None  # no 3 mm inference
    assert [(t['terminal_id'], t['connection_ids']) for t in schedule['terminals']] == [
        ('OUT', ['C1']), ('IN', ['C1']), ('SPARE', [])]
    assert design == before
    schedule['connections'][0]['route_evidence']['checks'].clear()
    assert design == before


@pytest.mark.parametrize('allowance', [0, 20.5])
def test_recorded_allowance_never_releases_geometry_cut_list(design, allowance):
    approve(design, allowance)
    wire = row(design)
    assert wire['approved_cut_allowance_mm'] == allowance
    assert wire['provisional_cut_length_mm'] == 100.1 + allowance
    assert wire['length_status'] == 'PROVISIONAL_GEOMETRY'
    assert not wire['manufacturing_ready']
    assert 'CUT_ALLOWANCE_MISSING' not in wire['blockers']


@pytest.mark.parametrize('field,value', [('allowance_mm', -1), ('allowance_mm', True),
    ('status', 'DRAFT'), ('approved_by', ''), ('decision_id', '  '), ('reference', ''),
    ('route_id', 'foreign-route'), ('basis', 'PREVIEW_MM'), ('basis_sha256', 'old-hash')])
def test_unapproved_or_misbound_allowance_is_traceable_and_not_used(design, field, value):
    record = approve(design)
    record[field] = value
    freeze(design)
    wire = row(design)
    assert wire['allowance_record'][field] == value
    assert wire['approved_cut_allowance_mm'] is None
    assert wire['provisional_cut_length_mm'] is None
    assert 'CUT_ALLOWANCE_NOT_APPROVED_FOR_SAVED_WIRE' in wire['blockers']


def test_changed_specification_invalidates_old_decision(design):
    approve(design)
    design['cem']['connections'][0]['cross_section_mm2'] = 2.5
    design['cem']['nets'][0]['connections'] = deepcopy(design['cem']['connections'])
    freeze(design)
    assert row(design)['approved_cut_allowance_mm'] is None


def test_supplied_specification_and_pass_checks_do_not_invent_manufacturing_approval(design):
    connection = design['cem']['connections'][0]
    connection.update(conductor_material='Cu', cross_section_mm2=2.5,
        insulation_type='PVC', insulation_diameter_mm=4.1, minimum_bend_radius_mm=12,
        conductor_class='5', termination='ferrule', design_current_a=10,
        conductor_catalog={'component_version_id': 'TEST-WIRE-V1', 'engineering': {}})
    design['cem']['nets'][0]['connections'] = [deepcopy(connection)]
    route = design['pdm']['routes'][0]
    route.update(dimension_source='catalog', wire_diameter_mm=4.1)
    route['geometry']['checks'] = [{'type': 'TEST-ONLY', 'status': 'PASS'}]
    approve(design)
    wire = row(design)
    assert wire['conductor_specification']['cross_section_mm2'] == 2.5
    assert wire['conductor_specification']['conductor_catalog']['component_version_id'] == 'TEST-WIRE-V1'
    assert not any(b.startswith('MISSING_OR_INVALID_') for b in wire['blockers'])
    assert not wire['manufacturing_ready']
    assert 'MANUFACTURING_RELEASE_NOT_ESTABLISHED' in wire['blockers']
    route['length_mm'] += 1
    freeze(design)
    assert row(design)['approved_cut_allowance_mm'] is None


def test_physical_violations_are_preserved_and_block_rows(design):
    design['validation_errors'] = [{'severity': 'WARNING', 'message': 'Saved warning'}]
    design['pdm']['validation_results'] = [{'severity': 'CRITICAL', 'message': 'Saved failure'}]
    freeze(design)
    schedule = wiring_schedule(design)
    assert schedule['validation_errors'] == design['validation_errors']
    assert schedule['pdm_validation_results'] == design['pdm']['validation_results']
    assert 'SAVED_PHYSICAL_VALIDATION_VIOLATIONS' in schedule['connections'][0]['blockers']


@pytest.mark.parametrize('change', ['duplicate_connection', 'duplicate_route', 'orphan',
    'missing_route', 'endpoint', 'net', 'class', 'unknown_terminal', 'duplicate_terminal',
    'projection', 'geometry_link', 'missing_conductor_id', 'unsupported_panel', 'hash',
    'bundle_hash', 'root_hash', 'allowance_duplicate', 'allowance_orphan'])
def test_ambiguous_or_corrupt_mappings_fail_closed(design, change):
    connection = design['cem']['nets'][0]['connections'][0]
    route = design['pdm']['routes'][0]
    if change == 'duplicate_connection':
        design['cem']['nets'][0]['connections'].append(deepcopy(connection))
    elif change == 'duplicate_route':
        design['pdm']['routes'].append({**route, 'id': 'R2'})
    elif change == 'orphan':
        route['conductor_id'] = 'foreign'
    elif change == 'missing_route':
        design['pdm']['routes'].clear()
    elif change == 'endpoint':
        route['from_terminal'] = 'IN'
    elif change in ('net', 'class'):
        route['net_id' if change == 'net' else 'wire_class'] = 'foreign'
    elif change == 'unknown_terminal':
        route['from_terminal'] = connection['from_terminal'] = 'UNKNOWN'
        design['cem']['connections'] = [deepcopy(connection)]
    elif change == 'duplicate_terminal':
        design['cem']['components'][0]['terminals'].append({'id': 'OUT'})
    elif change == 'projection':
        design['cem']['connections'][0]['wire_class'] = 'PE'
    elif change == 'geometry_link':
        route['geometry']['route_id'] = 'foreign'
    elif change == 'missing_conductor_id':
        del route['conductor_id']
    elif change == 'unsupported_panel':
        design['cem']['panel_type'] = 'MCC'
    elif change.startswith('allowance_'):
        record = approve(design)
        if change == 'allowance_duplicate':
            design['pdm']['construction']['wiring_export']['cut_allowances'].append(deepcopy(record))
        else:
            record['connection_id'] = 'foreign'
    freeze(design)
    if change == 'hash':
        route['length_mm'] = 999
    elif change == 'bundle_hash':
        design['output_manifest_sha256'] = 'invalid'
    elif change == 'root_hash':
        design['snapshot_sha256'] = 'invalid'
    with pytest.raises(PersistenceError) as caught:
        wiring_schedule(design)
    assert caught.value.code == 'WIRING_EXPORT_INVALID'
    assert 'foreign' not in str(caught.value)


def test_virtual_earth_anchor_and_missing_lengths_remain_unresolved(design):
    conn = design['cem']['connections'][0]
    conn.update(from_component='PANEL_ROOT', from_terminal='EARTH_STUD')
    design['cem']['nets'][0]['connections'] = [deepcopy(conn)]
    design['pdm']['routes'][0].update(from_component='PANEL_ROOT', from_terminal='EARTH_STUD',
                                     length_mm=None, geometry=None)
    freeze(design)
    wire = row(design)
    assert wire['routed_length_mm'] is None and wire['preview_centerline_length_mm'] is None
    assert 'VIRTUAL_EARTH_ANCHOR' in wire['blockers']
    assert 'ROUTED_LENGTH_MISSING_OR_INVALID' in wire['blockers']
    assert wiring_schedule(design)['terminals'][0]['status'] == 'UNRESOLVED_VIRTUAL_EARTH_ANCHOR'


@pytest.mark.parametrize('text', ['=SUM(1)', ' \t@CMD', '\ufeff+CMD', 'a, "Ω"\r\nnext'])
def test_csv_preserves_ids_escapes_text_and_reports_blockers(design, text):
    design['cem']['connections'][0]['id'] = text
    design['cem']['nets'][0]['connections'] = deepcopy(design['cem']['connections'])
    design['pdm']['routes'][0]['conductor_id'] = text
    freeze(design)
    result = list(csv.DictReader(io.StringIO(wire_cut_csv(design).decode(), newline='')))
    assert len(result) == 1
    expected = "'" + text if text != 'a, "Ω"\r\nnext' else text
    assert result[0]['connection_id'] == expected
    assert result[0]['approved_cut_allowance_mm'] == ''
    assert result[0]['manufacturing_ready'] == 'False'
    assert 'CUT_ALLOWANCE_MISSING' in json.loads(result[0]['blockers_json'])
    assert row(design)['connection_id'] == text


def test_legacy_limits_and_current_flags(design, monkeypatch):
    original = wire_cut_csv(design), wiring_schedule(design)
    design.update(is_stale=True, is_non_current=True, lock_version=900)
    assert (wire_cut_csv(design), wiring_schedule(design)) == original
    with monkeypatch.context() as patch:
        patch.setattr(wiring_export, 'MAX_ROWS', 1)
        with pytest.raises(PersistenceError):
            wiring_schedule(design)
    with monkeypatch.context() as patch:
        patch.setattr(wiring_export, 'MAX_BYTES', 10)
        with pytest.raises(PersistenceError):
            wiring_schedule(design)
    design['output_manifest'] = None
    with pytest.raises(PersistenceError) as caught:
        wiring_schedule(design)
    assert caught.value.code == 'REVISION_OUTPUT_MISSING'


def test_empty_wiring_has_headers_without_fabricated_wires(design):
    design['cem'].update(nets=[], connections=[])
    design['pdm']['routes'] = []
    freeze(design)
    assert wiring_schedule(design)['connections'] == []
    assert len(wiring_schedule(design)['terminals']) == 3
    assert list(csv.DictReader(io.StringIO(wire_cut_csv(design).decode()))) == []


def test_actual_engine_output_maps_every_wire_without_regeneration():
    from app.services.orchestrator import DesignOrchestrator
    generated = DesignOrchestrator().generate_design('WIRING-SCHEDULE-TEST', persist_requirements=False)
    generated.update(revision_id='test-only', revision_no=1, manifest={},
        output_manifest={'project_revision_id': 'test-only', 'outputs': {}})
    freeze(generated)
    schedule = wiring_schedule(generated)
    assert {r['connection_id'] for r in schedule['connections']} == {
        c['id'] for c in generated['cem']['connections']}
    assert {r['route_id'] for r in schedule['connections']} == {
        r['id'] for r in generated['pdm']['routes']}
    assert all(not r['manufacturing_ready'] for r in schedule['connections'])


def test_revision_api_is_owned_frozen_and_independent_of_current_catalog(api, postgres_database, monkeypatch):
    from app.persistence.repositories import CatalogRepository
    from app.services.project_service import ProjectService
    from tests.historical_publication import seed_historical_revision
    from tests.test_postgres import create, checked
    from tests.test_revision_reader import disable_generators

    service = ProjectService(postgres_database)
    project, other = create(api), create(api)
    first = seed_historical_revision(service, project['id'], {'num_feeders': 4}, project['lock_version'])
    root = '/api/projects/' + project['id'] + '/revisions/' + first['revision_id']
    schedule = checked(api.get(root + '/wiring-schedule'))
    download = api.get(root + '/wire-cut.csv')
    assert download.status_code == 200
    assert download.headers['x-panel-length-status'] == 'PROVISIONAL_GEOMETRY'
    assert download.headers['x-panel-snapshot-sha256'] == first['snapshot_sha256']
    assert 'attachment' in download.headers['content-disposition']
    assert {r['connection_id'] for r in schedule['connections']} == {
        c['id'] for c in first['cem']['connections']}
    assert len(schedule['connections']) == len(first['pdm']['routes'])
    assert [r['route_id'] for r in csv.DictReader(io.StringIO(download.text))] == [
        r['route_id'] for r in schedule['connections']]
    seed_historical_revision(service, project['id'], {'num_feeders': 5}, first['lock_version'])
    disable_generators(monkeypatch)

    def forbidden(*args, **kwargs):
        raise AssertionError('Wiring export consulted live catalogs')

    monkeypatch.setattr(CatalogRepository, 'engine_catalog', forbidden)
    monkeypatch.setattr(CatalogRepository, 'hardware_catalog', forbidden)
    assert checked(api.get(root + '/wiring-schedule')) == schedule
    assert api.get(root + '/wire-cut.csv').content == download.content
    for suffix in ('/wiring-schedule', '/wire-cut.csv'):
        foreign = '/api/projects/' + other['id'] + '/revisions/' + first['revision_id'] + suffix
        assert api.get(foreign).status_code == 404
        assert api.get(root + suffix, headers={'Origin': 'https://hostile.invalid'}).status_code == 403
