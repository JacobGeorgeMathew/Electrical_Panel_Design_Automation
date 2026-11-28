"""Software contracts only: all catalog numbers/reviewers here are synthetic."""
import copy
import json
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import bindparam, cast, delete, insert, select, text, update
from sqlalchemy.dialects.postgresql import JSONB

from app.models.catalog_engineering import EngineeringCatalogContract
from app.persistence import models as m
from app.persistence.assets import AssetStore, content_hash
from app.persistence.repositories import CatalogRepository, PersistenceError

FIXTURE = Path(__file__).resolve().parents[2] / 'frontend/src/types/fixtures/catalog-engineering-v1.json'


@pytest.fixture
def contract():
    return json.loads(FIXTURE.read_text())


def reviewed(payload):
    """Fabricated review metadata for validation tests, never production approval."""
    result = copy.deepcopy(payload)
    source = result['evidence'][0]
    source.update(locator='Synthetic fixture section 1', source_sha256='0' * 64,
                  usage_permission_reference='Synthetic test data owned by the test author', review={
                      'reviewer': 'SYNTHETIC TEST REVIEWER ONLY',
                      'reviewed_at': '2026-11-18T00:00:00Z',
                      'decision_reference': 'synthetic://test-only-not-engineering-approval',
                      'scope': 'Synthetic contract validation only'})

    def visit(value):
        if isinstance(value, dict):
            if value.get('state') == 'UNVERIFIED':
                value['state'] = 'REVIEWED'
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
    visit(result)
    return result


def test_shared_fixture_and_missing_values_round_trip(contract):
    model = EngineeringCatalogContract.model_validate(contract)
    assert model.model_dump(mode='json') == contract
    assert model.terminals[0].id == 'T-IN'
    assert model.heat_loss.value[0].loss.value == 0
    missing = EngineeringCatalogContract()
    assert missing.conductor is None and missing.terminals is None and missing.mounting is None
    assert missing.heat_loss.state == 'MISSING' and missing.heat_loss.value is None
    assert EngineeringCatalogContract.model_validate_json(missing.model_dump_json()) == missing
    assert EngineeringCatalogContract.model_validate(reviewed(contract)).conductor.cross_section.state == 'REVIEWED'


@pytest.mark.parametrize('path,bad', [
    (('conductor', 'outside_diameter', 'value', 'unit'), 'cm'),
    (('conductor', 'cross_section', 'value', 'unit'), 'mm'),
    (('conductor', 'ampacity', 'value', 0, 'current', 'unit'), 'kA'),
    (('terminals', 0, 'position', 'value', 'unit'), 'm'),
    (('mounting', 'permitted_orientations', 'value', 0, 'unit'), 'rad'),
    (('heat_loss', 'value', 0, 'loss', 'unit'), 'kW'),
    (('conductor', 'outside_diameter', 'value', 'value'), float('inf')),
    (('terminals', 0, 'position', 'value', 'x'), float('nan')),
    (('conductor', 'cross_section', 'value', 'value'), True),
    (('conductor', 'cross_section', 'value', 'value'), '2.5'),
    (('conductor', 'minimum_bend_radius', 'value', 'value'), 0),
    (('terminals', 0, 'capacities', 'value', 0, 'conductor_count'), 1.5),
    (('terminals', 0, 'capacities', 'value', 0, 'maximum_cross_section', 'value'), 1),
    (('conductor', 'material', 'value'), ' '),
    (('conductor', 'outside_diameter', 'evidence_ids'), ['missing-source']),
    (('conductor', 'outside_diameter', 'evidence_ids'), ['synthetic-source', 'synthetic-source']),
    (('conductor', 'outside_diameter', 'state'), 'MISSING'),
    (('heat_loss', 'value'), []),
    (('schema_version',), '2.0.0'),
])
def test_rejects_invalid_contract_even_with_review_metadata(contract, path, bad):
    payload = reviewed(contract)
    target = payload
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = bad
    with pytest.raises(ValidationError):
        EngineeringCatalogContract.model_validate(payload)


def test_duplicate_terminal_and_mounting_ids_cannot_be_reviewed(contract):
    for section in ('terminals', 'mounting'):
        payload = reviewed(contract)
        items = payload['terminals'] if section == 'terminals' else payload['mounting']['permitted_mountings']['value']
        items.append(copy.deepcopy(items[0]))
        with pytest.raises(ValidationError, match='Duplicate ID'):
            EngineeringCatalogContract.model_validate(payload)


def test_nominal_values_cannot_be_promoted_by_changing_state(contract):
    contract['evidence'][0]['kind'] = 'LEGACY_NOMINAL'
    contract['conductor']['outside_diameter']['state'] = 'REVIEWED'
    with pytest.raises(ValidationError, match='reviewed source evidence'):
        EngineeringCatalogContract.model_validate(contract)
    with pytest.raises(ValidationError, match='nominal data cannot be reviewed'):
        EngineeringCatalogContract.model_validate(reviewed(contract))


@pytest.mark.parametrize('missing', ['locator', 'source_sha256', 'usage_permission_reference', 'review'])
def test_reviewed_values_require_attributable_source_review(contract, missing):
    payload = reviewed(contract)
    payload['evidence'][0][missing] = None
    with pytest.raises(ValidationError):
        EngineeringCatalogContract.model_validate(payload)


def test_catalog_read_rejects_dangling_version_references(contract):
    with pytest.raises(PersistenceError, match='Pinned catalog'):
        CatalogRepository._engineering_contract(contract, [], [{'mounting_code': 'DIN_RAIL'}])
    with pytest.raises(PersistenceError, match='Pinned catalog'):
        CatalogRepository._engineering_contract(contract, [{'id': 'T-IN'}], [])


@pytest.mark.parametrize('mode', ['values', 'executemany', 'multi_values', 'named_bind', 'expression', 'multi_expression', 'from_select'])
def test_insert_validation_has_no_bind_or_expression_bypass(contract, mode):
    from app.persistence.publication_guards import validate_catalog_insert
    contract['conductor']['outside_diameter']['state'] = 'REVIEWED'
    statement = insert(m.component_versions)
    params, many = {}, []
    if mode == 'values':
        statement = statement.values(engineering_contract=contract)
    elif mode == 'executemany':
        many = [{'engineering_contract': contract}]
    elif mode == 'multi_values':
        statement = statement.values([{'engineering_contract': contract}])
    elif mode == 'named_bind':
        statement = statement.values(engineering_contract=bindparam('payload'))
        params = {'payload': contract}
    elif mode in {'expression', 'multi_expression'}:
        value = cast(bindparam('payload', contract), JSONB)
        statement = (statement.values(engineering_contract=value) if mode == 'expression' else
                     statement.values([{'engineering_contract': value}]))
    else:
        statement = statement.from_select(['engineering_contract'], select(m.component_versions.c.engineering_contract))
    with pytest.raises(PersistenceError) as error:
        validate_catalog_insert(statement, many, params)
    assert error.value.code == 'INVALID_CATALOG_ENGINEERING'


def test_openapi_exposes_typed_optional_evidence():
    from app.main import create_app
    schemas = create_app().openapi()['components']['schemas']
    prop = schemas['CatalogComponentView']['properties']['engineering_contract']
    assert {'$ref': '#/components/schemas/EngineeringCatalogContract'} in prop['anyOf']
    assert {'type': 'null'} in prop['anyOf']
    assert schemas['EngineeringCatalogContract']['properties']['schema_version']['const'] == '1.0.0'


def test_upgrade_retains_preexisting_published_catalog_rows(postgres_database):
    from alembic import command
    from app.persistence.manage import alembic_config
    from tests.test_design_document_storage import isolated_database
    with isolated_database(postgres_database.settings) as db:
        cfg = alembic_config(db.settings.url)
        command.upgrade(cfg, '0008_jobs')
        component_id, version_id = uuid4(), uuid4()
        with db.engine.begin() as conn:
            conn.execute(insert(m.components).values(id=component_id, code='SYNTHETIC-MIGRATION',
                         name='Legacy nominal test', category_code='TEST', component_kind='PART'))
            conn.execute(insert(m.component_versions).values(id=version_id, component_id=component_id,
                         version_no=1, status='PUBLISHED', width_mm=17.25,
                         specification={'nominal': 'unverified', 'opaque': '001.00'}))
            before = conn.scalar(text('SELECT to_jsonb(v) FROM component_versions v WHERE id=:id'), {'id': version_id})
        command.upgrade(cfg, 'head')
        with db.engine.connect() as conn:
            after = conn.scalar(text("SELECT to_jsonb(v) - 'engineering_contract' FROM component_versions v WHERE id=:id"), {'id': version_id})
            assert after == before
            assert conn.scalar(select(m.component_versions.c.engineering_contract).where(m.component_versions.c.id == version_id)) is None
        assert db.ready()
        command.check(cfg)


def version_values(component_id, number, contract):
    return dict(id=uuid4(), component_id=component_id, version_no=number, status='PUBLISHED',
                specification={'synthetic_contract_test': True}, engineering_contract=contract)


def test_new_versions_preserve_old_published_contracts(postgres_database, contract):
    db = postgres_database
    component_id = uuid4()
    old = version_values(component_id, 1, None)
    new = version_values(component_id, 2, contract)
    third = version_values(component_id, 3, reviewed(contract))
    third['engineering_contract']['conductor']['outside_diameter']['value']['value'] = 5
    with db.sessions.begin() as session:
        session.execute(insert(m.components).values(id=component_id, code='TEST-' + uuid4().hex,
                        name='Synthetic catalog only', category_code='TEST', component_kind='PART'))
        session.execute(insert(m.component_versions).values(old))
        old_row = dict(session.execute(select(m.component_versions).where(m.component_versions.c.id == old['id'])).mappings().one())
        for row in (new, third):
            session.execute(insert(m.component_versions).values(row))
            session.execute(insert(m.component_terminals).values(component_version_id=row['id'], code='T-IN', terminal_kind='POWER'))
            session.execute(insert(m.component_mounting).values(component_version_id=row['id'], mounting_code='DIN_RAIL'))
        repo = CatalogRepository(session, AssetStore(db.settings.asset_root))
        assert repo.engineering_contract(old['id']) is None
        assert repo.engineering_contract(new['id']) == contract
        assert repo.engineering_contract(third['id']) == third['engineering_contract']
        assert dict(session.execute(select(m.component_versions).where(m.component_versions.c.id == old['id'])).mappings().one()) == old_row
        # Publication guards reject changes and deletion, even for an old null contract.
        for row in (old, new, third):
            for statement in (update(m.component_versions).where(m.component_versions.c.id == row['id']).values(engineering_contract=contract),
                              delete(m.component_versions).where(m.component_versions.c.id == row['id'])):
                with pytest.raises(PersistenceError) as error:
                    session.execute(statement)
                assert error.value.code == 'IMMUTABLE_PUBLICATION'
        stored = session.scalar(select(m.component_versions.c.engineering_contract).where(m.component_versions.c.id == new['id']))
        assert content_hash(stored) == content_hash(contract)


@pytest.mark.parametrize('mode', ['values', 'executemany', 'multi_values'])
def test_all_application_inserts_reject_unreviewed_promotion(postgres_database, contract, mode):
    contract['conductor']['outside_diameter']['state'] = 'REVIEWED'
    rows = [version_values(uuid4(), 1, contract)]
    # No FK write occurs: the engine validates the contract before sending SQL.
    with postgres_database.sessions.begin() as session:
        with pytest.raises(PersistenceError) as error:
            if mode == 'executemany':
                session.execute(insert(m.component_versions), rows)
            elif mode == 'multi_values':
                session.execute(insert(m.component_versions).values(rows))
            else:
                session.execute(insert(m.component_versions).values(rows[0]))
        assert error.value.code == 'INVALID_CATALOG_ENGINEERING'
        assert 'synthetic' not in error.value.message.lower()


def test_existing_published_catalogs_remain_unknown(api):
    response = api.get('/api/components/MCB_16A_1P_10KA')
    assert response.status_code == 200
    assert response.json()['engineering_contract'] is None
