from copy import deepcopy
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from app.services.db_engineering_preview import (
    DBEngineeringPreviewRequest, DBEngineeringPreview, preview_for_project, run_db_preview,
)
from app.api.dependencies import get_service
from app.main import create_app
from app.services.design_errors import DesignError
from tests.local_client import LocalClient
from tests.test_constrained_selection import mixed_schedule, selection_inputs
from tests.test_numeric_screens import request as method_request


def preview_body():
    inputs = selection_inputs()
    return DBEngineeringPreviewRequest(load_schedule=mixed_schedule(), phases=3, scenario_id='scenario-1',
        constraints=inputs['constraints'], reserve=dict(id='reserve', key='reserve_fraction', value=0, unit='1', evidence_ids=['fixture']))


def test_preview_runs_real_numeric_and_selection_engines_without_publication():
    request = preview_body()
    before = request.model_dump_json()
    result = run_db_preview('P', request, selection_inputs()['catalog'])
    assert result.demand.status == 'CALCULATED'
    assert result.selection.status == 'FEASIBLE_SCREEN'
    assert result.engineering_status == 'UNRESOLVED'
    assert result.review_status == 'PENDING_QUALIFIED_REVIEW'
    assert result.cem is None and result.erc is None
    assert {'QUALIFIED_REVIEW_PENDING', 'REQUIRED_METHOD_MISSING', 'FEEDER_METHOD_MISSING', 'TOPOLOGY_NOT_SUPPLIED'} <= {i.code for i in result.unresolved}
    assert DBEngineeringPreview.model_validate_json(result.model_dump_json()) == result
    assert request.model_dump_json() == before


def test_real_api_has_pydantic_openapi_contract_and_no_client_catalog_override():
    app = create_app()
    service = SimpleNamespace()
    app.dependency_overrides[get_service] = lambda: service
    from app.api import routes_requirements
    original = routes_requirements.preview_for_project
    try:
        routes_requirements.preview_for_project = lambda s, key, request: run_db_preview(key, request, selection_inputs()['catalog'])
        client = LocalClient(app)
        response = client.post('/api/projects/P/requirements/engineering-preview', json=preview_body().model_dump(mode='json'))
        assert response.status_code == 200, response.text
        assert response.json()['engineering_status'] == 'UNRESOLVED'
        schema = client.get('/openapi.json').json()['components']['schemas']
        assert {'DBEngineeringPreview', 'DBEngineeringPreviewRequest', 'MethodRequest', 'DBFunctionalIntent', 'ERCReport'} <= set(schema)
        body = preview_body().model_dump(mode='json')
        body['catalog'] = selection_inputs()['catalog']
        assert client.post('/api/projects/P/requirements/engineering-preview', json=body).status_code == 422
    finally:
        routes_requirements.preview_for_project = original


def test_catalog_read_session_closes_before_engine_execution(monkeypatch):
    from app.persistence import repositories
    from app.services import db_engineering_preview as module
    state = {'open': False, 'closed': False}
    class Sessions:
        @contextmanager
        def __call__(self):
            state['open'] = True
            try:
                yield object()
            finally:
                state['open'] = False
                state['closed'] = True
    class Projects:
        def __init__(self, session): pass
        def get(self, key):
            assert state['open']
            return {'id': key, 'archetype': 'DB'}
    class Catalog:
        def __init__(self, session, assets): pass
        def engine_catalog(self):
            assert state['open']
            return selection_inputs()['catalog']
    original = module.run_db_preview
    def detached(*args):
        assert state['closed'] and not state['open']
        return original(*args)
    monkeypatch.setattr(repositories, 'ProjectRepository', Projects)
    monkeypatch.setattr(repositories, 'CatalogRepository', Catalog)
    monkeypatch.setattr(module, 'run_db_preview', detached)
    service = SimpleNamespace(db=SimpleNamespace(sessions=Sessions()), assets=object())
    assert preview_for_project(service, 'P', preview_body()).selection.status == 'FEASIBLE_SCREEN'


def test_conductor_capacity_cannot_be_substituted_after_calculation():
    body = preview_body().model_dump(mode='json')
    body['calculations'] = [dict(subject_id='lighting', request=method_request('M04'))]
    with pytest.raises(DesignError) as error:
        run_db_preview('P', DBEngineeringPreviewRequest.model_validate(body), selection_inputs()['catalog'])
    assert error.value.code == 'CABLE_CONSTRAINT_MISMATCH'


def test_known_numerical_failure_is_never_hidden_by_pending_review():
    body = preview_body().model_dump(mode='json')
    request = method_request('M02')
    next(q for q in request['quantities'] if q['key'] == 'load_a')['value'] = 100
    body['calculations'] = [dict(subject_id='P', request=request)]
    result = run_db_preview('P', DBEngineeringPreviewRequest.model_validate(body), selection_inputs()['catalog'])
    assert result.engineering_status == 'VIOLATED'


def test_full_preview_composes_selection_functional_graph_erc_and_schematic():
    from tests.test_db_functional_erc import functional_fixture
    from app.engineering.functional import DBFunctionalIntent
    inputs = selection_inputs()
    schedule = mixed_schedule().model_dump(mode='json')
    schedule['feeders'] = [f for f in schedule['feeders'] if f['id'] == 'lighting']
    rows = deepcopy(inputs['catalog'])
    rows[0]['terminals'] = [dict(id=terminal, x=0, y=0, z=0) for terminal in ('QI', 'QO')]
    body = dict(load_schedule=schedule, phases=1, scenario_id='scenario-1',
        constraints=[c.model_dump(mode='json') for c in inputs['constraints'] if c.feeder_id == 'lighting'])
    selected = run_db_preview('P', DBEngineeringPreviewRequest.model_validate(body), rows).selection.feeders[0]
    components, intent = functional_fixture()
    module_instances = []
    for component in components:
        if component.id != 'breaker':
            row = component.model_dump(mode='json')
            row['id'] = component.catalog_id
            rows.append(row)
            module_instances.append(dict(component_id=component.id, catalog_id=component.catalog_id,
                                         component_version_id=component.component_version_id))
    topology = intent.model_dump(mode='json')
    for module in topology['modules']:
        if module['id'] == 'breaker':
            module['component_id'] = selected.component_id
            module['component_version_id'] = selected.component_version_id
    for capacity in topology['capacities']:
        if capacity['component_id'] == 'breaker':
            capacity['component_id'] = selected.component_id
    body.update(topology=topology, module_instances=module_instances, include_schematic=True)
    result = run_db_preview('P', DBEngineeringPreviewRequest.model_validate(body), rows)
    assert result.erc.status == 'MET', result.erc
    assert len(result.cem.modules) == 7
    assert result.schematic and len(result.schematic['wires']) == 8
    assert result.engineering_status == 'UNRESOLVED' and result.review_status == 'PENDING_QUALIFIED_REVIEW'
    assert result.cem.components and {w['conductor_id'] for w in result.schematic['wires']} == {c.id for c in result.cem.connections}


def test_api_preview_is_read_only_on_isolated_postgres(api):
    response = api.post('/api/projects', json={'name': 'Engineering preview'})
    assert response.status_code == 201
    project = response.json()
    key = project['id']
    before = api.get(f'/api/projects/{key}').json()
    response = api.post(f'/api/projects/{key}/requirements/engineering-preview', json=preview_body().model_dump(mode='json'))
    assert response.status_code == 200, response.text
    # Existing SQL catalog has no new engineering evidence, which remains missing.
    assert response.json()['selection']['status'] != 'FEASIBLE_SCREEN'
    assert api.get(f'/api/projects/{key}').json() == before
    assert api.get(f'/api/projects/{key}/revisions').json() == []
