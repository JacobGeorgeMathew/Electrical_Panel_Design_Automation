"""Synthetic review metadata tests software rules, never engineering authority."""
import copy
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from app.persistence import models as m
from app.persistence.assets import AssetStore, content_hash
from app.persistence.catalog_quality import audit_catalog, audit_catalog_record
from app.persistence.import_reviewed import (
    CatalogRecord, ReviewedCatalogSample, import_reviewed_catalog, load_reviewed_sample,
)
from app.persistence.repositories import CatalogRepository, PersistenceError

FIXTURES = Path(__file__).parent / 'fixtures/catalog_reviewed'
REVIEW = {'reviewer': 'SYNTHETIC TEST REVIEWER ONLY', 'reviewed_at': '2026-11-28T00:00:00Z',
          'decision_reference': 'synthetic://not-human-approval', 'scope': 'Software tests only'}


def packet():
    return json.loads((FIXTURES / 'pending-sample.json').read_text())


def approved(payload):
    """Fabricated in-memory test approval, not saved as a real reviewed fixture."""
    payload = copy.deepcopy(payload)
    payload['approval'] = {'engineering_review': REVIEW, 'data_rights_review': REVIEW,
                           'record_sha256': {}}
    for record in payload['records']:
        model = CatalogRecord.model_validate(record)
        payload['approval']['record_sha256'][model.key] = content_hash(model.model_dump(mode='json'))
    return payload


def write_packet(tmp_path, payload):
    # Test-generated files are temporary runtime artifacts, not authored repo files.
    path = tmp_path / 'sample.json'
    path.write_text(json.dumps(payload))
    (tmp_path / 'synthetic-source.txt').write_bytes((FIXTURES / 'synthetic-source.txt').read_bytes())
    return path


def complete_record():
    shared = Path(__file__).resolve().parents[2] / 'frontend/src/types/fixtures/catalog-engineering-v1.json'
    contract = json.loads(shared.read_text())
    source = packet()['records'][0]['engineering_contract']['evidence'][0]
    source['review'] = REVIEW
    contract['evidence'] = [source]
    def review(value):
        if isinstance(value, dict):
            if value.get('state') == 'UNVERIFIED':
                value['state'] = 'REVIEWED'
            for child in value.values():
                review(child)
        elif isinstance(value, list):
            for child in value:
                review(child)
    review(contract)
    record = packet()['records'][0]
    record.update(code='SYNTHETIC-COMPLETE', name='Synthetic combined contract fixture only',
                  engineering_contract=contract, geometry={
                      'state': 'REVIEWED', 'evidence_ids': ['synthetic-source'], 'value': {
                          axis: {'value': number, 'unit': 'mm'}
                          for axis, number in [('width', 20), ('height', 40), ('depth', 60)]}})
    return record


def test_pending_fixture_is_schema_valid_but_cannot_import():
    model = ReviewedCatalogSample.model_validate(packet())
    assert model.approval is None
    assert model.records[0].geometry.value is None
    with pytest.raises(PersistenceError) as error:
        load_reviewed_sample(FIXTURES / 'pending-sample.json')
    assert error.value.code == 'INVALID_REVIEWED_CATALOG'


@pytest.mark.parametrize('change', ['no_approval', 'no_rights', 'missing_source', 'bad_hash', 'changed_source',
                                 'traversal', 'absolute', 'symlink', 'extra_record', 'changed_record',
                                 'bad_unit', 'bad_geometry_ref', 'nominal', 'unlocated', 'unpermitted'])
def test_invalid_packets_never_open_a_transaction(tmp_path, change):
    payload = approved(packet())
    record = payload['records'][0]
    source = record['engineering_contract']['evidence'][0]
    if change == 'no_approval':
        payload['approval'] = None
    elif change == 'no_rights':
        del payload['approval']['data_rights_review']
    elif change == 'missing_source':
        payload['source_files']['synthetic-source'] = 'missing.txt'
    elif change == 'bad_hash':
        source['source_sha256'] = '0' * 64
        payload = approved(payload)
    elif change == 'traversal':
        payload['source_files']['synthetic-source'] = '../outside.txt'
    elif change == 'absolute':
        payload['source_files']['synthetic-source'] = str((FIXTURES / 'synthetic-source.txt').resolve())
    elif change == 'symlink':
        (tmp_path / 'escape.txt').symlink_to((FIXTURES / 'synthetic-source.txt').resolve())
        payload['source_files']['synthetic-source'] = 'escape.txt'
    elif change == 'extra_record':
        extra = copy.deepcopy(record)
        extra['code'] = 'UNAPPROVED-EXTRA'
        payload['records'].append(extra)
    elif change == 'changed_record':
        record['name'] = 'Changed after approval'
    elif change in {'bad_unit', 'bad_geometry_ref'}:
        payload['records'] = [complete_record()]
        payload = approved(payload)
        if change == 'bad_unit':
            payload['records'][0]['geometry']['value']['width']['unit'] = 'cm'
        else:
            payload['records'][0]['geometry']['evidence_ids'] = ['unknown']
    elif change == 'nominal':
        source['kind'] = 'LEGACY_NOMINAL'
        payload = approved(payload)
    elif change in {'unlocated', 'unpermitted'}:
        source['locator' if change == 'unlocated' else 'usage_permission_reference'] = None
        payload = approved(payload)
    path = write_packet(tmp_path, payload)
    if change == 'changed_source':
        (tmp_path / 'synthetic-source.txt').write_text('Changed bytes')
    # database=None proves validation rejects before any database access.
    with pytest.raises(PersistenceError) as error:
        import_reviewed_catalog(None, path)
    assert error.value.code == 'INVALID_REVIEWED_CATALOG'
    assert str(tmp_path) not in error.value.message


def test_manifest_is_bounded_and_rejects_duplicates():
    payload = packet()
    payload['records'] *= 101
    with pytest.raises(ValidationError):
        ReviewedCatalogSample.model_validate(payload)
    payload['records'] = payload['records'][:2]
    with pytest.raises(ValidationError):
        ReviewedCatalogSample.model_validate(payload)


def test_legacy_audit_has_exact_objects_no_zero_defaults():
    row = dict(id=uuid4(), code='LEGACY-TEST', version_no=2, specification={},
               width_mm=None, height_mm=0, depth_mm=10, engineering_contract=None)
    findings = audit_catalog_record(row, terminals=[{'id': 'LEGACY-T1'}])
    assert {(item['path'], item['state']) for item in findings} >= {
        ('geometry.width', 'MISSING'), ('geometry.height', 'INVALID'),
        ('geometry.depth', 'UNVERIFIED'), ('engineering_contract.conductor', 'MISSING'),
        ('engineering_contract.terminals', 'MISSING'), ('engineering_contract.mounting', 'MISSING'),
        ('engineering_contract.heat_loss', 'MISSING'),
        ('engineering_contract.terminals[LEGACY-T1].capacities', 'MISSING')}
    assert all(item['component_version_id'] == str(row['id']) and item['version_no'] == 2
               and item['component_code'] == 'LEGACY-TEST' for item in findings)


def test_invalid_contract_and_version_children_are_findings():
    contract = complete_record()['engineering_contract']
    row = dict(id=uuid4(), code='INVALID-TEST', version_no=1, engineering_contract=contract)
    assert any(item['state'] == 'INVALID' and item['path'] == 'engineering_contract'
               for item in audit_catalog_record(row))
    row['engineering_contract'] = {'schema_version': 'unknown'}
    assert any(item['state'] == 'INVALID' for item in audit_catalog_record(row))


def test_each_conductor_mounting_and_heat_field_keeps_its_state():
    payload = complete_record()['engineering_contract']
    payload['conductor']['minimum_bend_radius'] = {'state': 'MISSING'}
    payload['conductor']['ampacity']['state'] = 'UNVERIFIED'
    payload['mounting']['permitted_orientations'] = {'state': 'MISSING'}
    row = dict(id=uuid4(), code='MIXED-STATES', version_no=3, engineering_contract=payload)
    findings = audit_catalog_record(row, terminals=[{'id': 'T-IN'}], mounts=[{'mounting_code': 'DIN_RAIL'}])
    assert {(item['path'], item['state']) for item in findings} >= {
        ('engineering_contract.conductor.minimum_bend_radius', 'MISSING'),
        ('engineering_contract.conductor.ampacity', 'UNVERIFIED'),
        ('engineering_contract.mounting.permitted_orientations', 'MISSING')}
    assert not any(item['path'] == 'engineering_contract.heat_loss' for item in findings)


@pytest.mark.parametrize('has_findings', [False, True])
def test_audit_cli_json_exit_status_and_close(monkeypatch, capsys, has_findings):
    from app.persistence import catalog_quality, manage
    closed = []
    db = SimpleNamespace(ready=lambda: True, close=lambda: closed.append(True))
    report = {'published_versions': 1, 'incomplete_versions': int(has_findings),
              'findings': [{'state': 'MISSING'}] if has_findings else []}
    monkeypatch.setattr(manage.Settings, 'load', lambda: None)
    monkeypatch.setattr(manage, 'Database', lambda _: db)
    monkeypatch.setattr(catalog_quality, 'audit_catalog', lambda database: report)
    monkeypatch.setattr('sys.argv', ['manage', 'audit-catalog'])
    if has_findings:
        with pytest.raises(SystemExit) as error:
            manage.main()
        assert error.value.code == 1
    else:
        manage.main()
    assert json.loads(capsys.readouterr().out) == report
    assert closed == [True]


@pytest.mark.parametrize('argv', [['import-reviewed-catalog'], ['audit-catalog', '--sample', 'unused.json']])
def test_cli_requires_explicit_sample_only_for_import(monkeypatch, argv):
    from app.persistence import manage
    monkeypatch.setattr('sys.argv', ['manage', *argv])
    with pytest.raises(SystemExit) as error:
        manage.main()
    assert error.value.code == 2


def counts(session):
    return {table.name: session.scalar(select(func.count()).select_from(table)) for table in (
        m.components, m.component_versions, m.component_terminals, m.component_mounting, m.provenance)}


def test_import_idempotence_incomplete_audit_and_historical_pins(postgres_database, tmp_path):
    db = postgres_database
    payload = packet()
    payload['sample_id'] = 'SYNTHETIC-' + uuid4().hex
    incomplete = payload['records'][0]
    incomplete['code'] += '-' + uuid4().hex
    complete = complete_record()
    complete['code'] += '-' + uuid4().hex
    incomplete['engineering_contract']['evidence'] = copy.deepcopy(complete['engineering_contract']['evidence'])
    payload['records'].append(complete)
    # Explicit unverified supplied data must remain unverified after import.
    incomplete['geometry'] = copy.deepcopy(complete['geometry'])
    incomplete['geometry']['state'] = 'UNVERIFIED'
    payload = approved(payload)
    path = write_packet(tmp_path, payload)
    with db.sessions() as session:
        old_rows = [dict(row) for row in session.execute(select(m.component_versions)).mappings()]
    assert import_reviewed_catalog(db, path)['created_versions'] == 2
    with db.sessions() as session:
        after_first = counts(session)
        repo = CatalogRepository(session, AssetStore(db.settings.asset_root))
        result = repo.get_component(incomplete['code'])
        complete_result = repo.get_component(complete['code'])
        version_id = result['component_version_id']
        assert result['engineering_contract']['terminals'][0]['position']['value'] is None
        assert result['engineering_contract']['heat_loss']['value'] is None
        assert session.scalar(select(m.component_terminals.c.coordinate_mm).where(
            m.component_terminals.c.component_version_id == version_id)) is None
        old_pinned = repo.engineering_contract(version_id)
    assert import_reviewed_catalog(db, path) == {'sample_id': payload['sample_id'],
                                               'created_versions': 0, 'unchanged_versions': 2}
    with db.sessions() as session:
        assert counts(session) == after_first
        current = {row['id']: dict(row) for row in session.execute(select(m.component_versions)).mappings()}
        assert all(current[row['id']] == row for row in old_rows)
    audit = audit_catalog(db)
    with db.sessions() as session:
        assert counts(session) == after_first  # Auditing did not write any rows.
    findings = [item for item in audit['findings'] if item['component_code'] == incomplete['code']]
    assert {(item['path'], item['state']) for item in findings} >= {
        ('geometry', 'UNVERIFIED'), ('engineering_contract.terminals[T-UNKNOWN].position', 'MISSING'),
        ('engineering_contract.terminals[T-UNKNOWN].capacities', 'MISSING'),
        ('engineering_contract.conductor', 'MISSING'), ('engineering_contract.mounting', 'MISSING'),
        ('engineering_contract.heat_loss', 'MISSING')}
    assert not [item for item in audit['findings'] if item['component_code'] == complete['code']]
    assert complete_result['engineering_contract']['heat_loss']['value'][0]['loss']['value'] == 0
    # A new sample/version appends without changing the exact prior-version read.
    payload['sample_id'] += '-NEW'
    for record in payload['records']:
        record['version_no'] = 2
    path = write_packet(tmp_path, approved(payload))
    assert import_reviewed_catalog(db, path)['created_versions'] == 2
    with db.sessions() as session:
        repo = CatalogRepository(session, AssetStore(db.settings.asset_root))
        assert repo.engineering_contract(version_id) == old_pinned
        assert repo.get_component(incomplete['code'])['version_no'] == 2
    # Reimport of the older sample still resolves its exact historical versions.
    original = copy.deepcopy(payload)
    original['sample_id'] = original['sample_id'].removesuffix('-NEW')
    for record in original['records']:
        record['version_no'] = 1
    assert import_reviewed_catalog(db, write_packet(tmp_path, approved(original)))['unchanged_versions'] == 2


def test_conflicts_and_batch_failure_are_atomic(postgres_database, tmp_path):
    db = postgres_database
    payload = packet()
    payload['sample_id'] = 'SYNTHETIC-CONFLICT-' + uuid4().hex
    payload['records'][0]['code'] += '-' + uuid4().hex
    path = write_packet(tmp_path, approved(payload))
    import_reviewed_catalog(db, path)
    with db.sessions() as session:
        before = counts(session)
    changed = copy.deepcopy(payload)
    changed['records'][0]['name'] = 'Changed published name'
    for variant in (changed, {**payload, 'sample_id': payload['sample_id'] + '-OTHER'}):
        with pytest.raises(PersistenceError) as error:
            import_reviewed_catalog(db, write_packet(tmp_path, approved(variant)))
        assert error.value.code == 'REVIEWED_CATALOG_CONFLICT'
    # First row would be inserted, second conflicts: transaction must roll back.
    fresh = copy.deepcopy(payload['records'][0])
    fresh['code'] = 'SYNTHETIC-ROLLBACK-' + uuid4().hex
    batch = {**payload, 'sample_id': payload['sample_id'] + '-BATCH', 'records': [fresh, payload['records'][0]]}
    with pytest.raises(PersistenceError):
        import_reviewed_catalog(db, write_packet(tmp_path, approved(batch)))
    with db.sessions() as session:
        assert counts(session) == before
        assert session.scalar(select(m.components.c.id).where(m.components.c.code == fresh['code'])) is None
