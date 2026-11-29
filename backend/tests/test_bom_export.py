"""Frozen quantities, provenance, spreadsheet escaping and read-only API scope."""
from copy import deepcopy
import csv
import io
import json

import pytest

from app.documents import bom_export
from app.documents.bom_export import bom_csv, parts_schedule
from app.persistence.assets import content_hash
from app.persistence.repositories import PersistenceError


@pytest.fixture
def design():
    bom = [dict(component_id='Q1', catalog_id='BREAKER', name='Breaker',
                category='MCB', quantity=3, unit='each', heat_loss_w=2),
           dict(component_id='RAIL-1', catalog_id='DIN_RAIL_35', name='Rail',
                category='DIN_RAIL', quantity=1, unit='cut', cut_length_mm=350)]
    return dict(revision_id='old-revision', revision_no=1, snapshot_sha256='saved-root',
        output_manifest_sha256='saved-bundle', bom=bom,
        output_manifest={'outputs': {'BOM': {'sha256': content_hash(bom)}}},
        manifest={'component_versions': {'Q1': 'breaker-v1'},
                  'product_versions': {'Q1': 'product-v1'},
                  'hardware_component_versions': {'DIN_RAIL_35': 'rail-v1'}},
        cem={'state': 'FINAL_VALIDATED', 'components': [{'id': 'Q1',
            'catalog_id': 'BREAKER', 'component_version_id': 'breaker-v1',
            'engineering_contract': {'evidence': [{'id': 'datasheet', 'sha256': 'source-hash'}]}}]},
        pdm={'rails': [{'id': 'RAIL-1'}], 'validation_policy': {'version': 'strict-v1'}},
        validation_errors=[], cad={'primitives': [{'id': 'CAD-Q1', 'name': 'Display body'},
                                                {'id': 'CAD-Q1-handle', 'name': 'Display handle'}]})


def csv_rows(design):
    return list(csv.DictReader(io.StringIO(bom_csv(design).decode('utf-8'), newline='')))


def test_quantities_ids_and_all_stored_fields_are_preserved(design):
    before = deepcopy(design)
    schedule = parts_schedule(design)
    rows = csv_rows(design)
    assert [json.loads(row['stored_bom_row_json']) for row in rows] == design['bom']
    assert [row['component_id'] for row in rows] == ['Q1', 'RAIL-1']
    assert sum(float(row['quantity']) for row in rows) == 4
    assert [row['component_version_id'] for row in rows] == ['breaker-v1', 'rail-v1']
    assert rows[0]['product_version_id'] == 'product-v1'
    assert json.loads(rows[0]['provenance_json'])['engineering_contract']['evidence'][0]['sha256'] == 'source-hash'
    assert len(schedule['engineering_bom']) == 2
    assert len(schedule['display_only_parts']) == 2
    assert all(p['procurement_status'] == 'EXCLUDED_DISPLAY_REPRESENTATION'
               for p in schedule['display_only_parts'])
    assert schedule['status']['engineering_approval'] == 'NOT_ESTABLISHED_BY_EXPORT'
    assert design == before
    schedule['publication_pins']['component_versions'].clear()
    assert design == before


@pytest.mark.parametrize('text', ['=1+1', '+CMD()', '-1+1', '@SUM(A1)', '\t=1', '\r=1',
                                  '\n=1', '  =1', '\x00=1', '\ufeff=1'])
def test_spreadsheet_formulas_are_escaped(design, text):
    design['bom'][0]['name'] = text
    design['output_manifest']['outputs']['BOM']['sha256'] = content_hash(design['bom'])
    row = csv_rows(design)[0]
    assert row['name'] == "'" + text
    assert json.loads(row['stored_bom_row_json'])['name'] == text


def test_csv_quotes_newlines_unicode_and_delimiters(design):
    name = 'Breaker, "quoted"\r\nΩ next row'
    design['bom'][0]['name'] = name
    design['output_manifest']['outputs']['BOM']['sha256'] = content_hash(design['bom'])
    rows = csv_rows(design)
    assert len(rows) == 2 and rows[0]['name'] == name


def test_current_state_flags_do_not_change_export_bytes(design):
    before = bom_csv(design), parts_schedule(design)
    design.update(is_stale=True, is_non_current=True, is_input_stale=True,
                  is_version_incompatible=True, lock_version=999)
    assert (bom_csv(design), parts_schedule(design)) == before


def test_missing_pin_and_validation_are_explicit(design):
    design['manifest']['hardware_component_versions'].clear()
    design['validation_errors'] = [{'severity': 'WARNING', 'message': 'Unresolved'}]
    schedule = parts_schedule(design)
    assert schedule['engineering_bom'][1]['catalog_evidence_status'] == 'INCOMPLETE'
    assert schedule['engineering_bom'][1]['component_version_id'] is None
    assert schedule['status']['physical_validation_status'] == 'VIOLATIONS'
    assert schedule['status']['validation_errors'] == design['validation_errors']


@pytest.mark.parametrize('change', ['legacy', 'hash', 'quantity', 'duplicate', 'pin', 'limit'])
def test_invalid_or_unbounded_data_fails_with_redacted_error(design, monkeypatch, change):
    if change == 'legacy':
        design['bom'] = None
    elif change == 'hash':
        design['bom'][0]['quantity'] = 900
    elif change == 'quantity':
        design['bom'][0]['quantity'] = True
    elif change == 'duplicate':
        design['bom'].append(deepcopy(design['bom'][0]))
    elif change == 'pin':
        design['manifest']['component_versions']['Q1'] = 'wrong-version'
    else:
        monkeypatch.setattr(bom_export, 'MAX_ROWS', 1)
    if change in ('quantity', 'duplicate'):
        design['output_manifest']['outputs']['BOM']['sha256'] = content_hash(design['bom'])
    with pytest.raises(PersistenceError) as caught:
        bom_csv(design)
    assert caught.value.code in ('BOM_EXPORT_INVALID', 'REVISION_OUTPUT_MISSING')
    assert 'Q1' not in str(caught.value) and 'wrong-version' not in str(caught.value)


def test_byte_limit_and_empty_bom(design, monkeypatch):
    monkeypatch.setattr(bom_export, 'MAX_BYTES', 10)
    with pytest.raises(PersistenceError):
        parts_schedule(design)
    monkeypatch.setattr(bom_export, 'MAX_BYTES', 16 * 1024 * 1024)
    design['bom'] = []
    design['output_manifest']['outputs']['BOM']['sha256'] = content_hash([])
    assert csv_rows(design) == []
    assert parts_schedule(design)['revision_id'] == 'old-revision'


def test_revision_export_api_is_frozen_and_scoped(api, postgres_database, monkeypatch):
    from app.persistence.repositories import CatalogRepository
    from app.services.project_service import ProjectService
    from tests.historical_publication import seed_historical_revision
    from tests.test_postgres import create, checked
    from tests.test_revision_reader import disable_generators

    service = ProjectService(postgres_database)
    project = create(api)
    other = create(api)
    first = seed_historical_revision(service, project['id'], {'num_feeders': 4}, project['lock_version'])
    root = '/api/projects/' + project['id'] + '/revisions/' + first['revision_id']
    response = api.get(root + '/bom.csv')
    assert response.status_code == 200
    schedule = checked(api.get(root + '/parts-schedule'))
    assert [r['stored_bom_row'] for r in schedule['engineering_bom']] == first['bom']
    assert [r['component_id'] for r in csv.DictReader(io.StringIO(response.text))] == [
        r['component_id'] for r in first['bom']]
    assert 'attachment' in response.headers['content-disposition']
    assert response.headers['x-panel-revision'] == first['revision_id']
    assert response.headers['x-panel-bom-sha256'] == content_hash(first['bom'])
    assert response.headers['x-panel-engineering-approval'] == 'NOT_ESTABLISHED_BY_EXPORT'
    seed_historical_revision(service, project['id'], {'num_feeders': 5}, first['lock_version'])
    disable_generators(monkeypatch)

    def forbidden(*args, **kwargs):
        raise AssertionError('Export consulted current catalog')

    monkeypatch.setattr(CatalogRepository, 'engine_catalog', forbidden)
    monkeypatch.setattr(CatalogRepository, 'hardware_catalog', forbidden)
    assert api.get(root + '/bom.csv').content == response.content
    assert checked(api.get(root + '/parts-schedule')) == schedule
    for suffix in ('/bom.csv', '/parts-schedule'):
        wrong = '/api/projects/' + other['id'] + '/revisions/' + first['revision_id'] + suffix
        assert api.get(wrong).status_code == 404
        assert api.get(root + suffix, headers={'Origin': 'https://hostile.invalid'}).status_code == 403
        # Existing policy protects local GETs by peer/host/origin; session tokens
        # are required for mutations. Exports retain that read-only contract.
        assert api.get(root + suffix, headers={'X-Panel-Session': 'invalid'}).status_code == 200
        assert api.get(root + suffix, headers={'X-Forwarded-Host': 'evil.invalid'}).status_code == 403
