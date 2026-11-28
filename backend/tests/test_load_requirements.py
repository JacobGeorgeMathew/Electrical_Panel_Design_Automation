"""P4-T01 contracts; fixture is shared with TypeScript, never an engineering oracle."""
from copy import deepcopy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.models.loads import LoadSchedule
from app.models.requirements import RequirementItem, RequirementSet
from app.services.calculation_engine import CalculationEngine
from app.services.design_errors import DesignError
from app.services.project_service import ProjectService
from app.services.requirement_engine import RequirementEngine


@pytest.fixture
def schedule():
    return json.loads((Path(__file__).parents[2] / 'frontend/src/types/fixtures/load-schedule-v1.json').read_text())


def test_shared_contract_round_trip_and_schema(schedule):
    parsed = LoadSchedule.model_validate(schedule)
    assert json.loads(parsed.model_dump_json()) == schedule
    requirement = RequirementItem(id='load_schedule', label='Loads', value=schedule)
    requirements = RequirementSet(project_id='P', archetype='DB', items=[requirement])
    assert RequirementSet.model_validate_json(requirements.model_dump_json()) == requirements
    assert requirements.items[0].value == schedule
    schema = RequirementSet.model_json_schema(mode='validation')
    assert 'LoadSchedule' in schema['$defs']
    from app.main import app
    assert 'LoadSchedule' in app.openapi()['components']['schemas']
    renamed = deepcopy(schedule)
    renamed['feeders'][0]['name'] = 'Renamed'
    renamed['feeders'][0]['loads'][0]['name'] = 'Renamed load'
    assert LoadSchedule.model_validate(renamed).feeders[0].loads[0].id == parsed.feeders[0].loads[0].id


@pytest.mark.parametrize('mutation', [
    lambda s: s['feeders'].append(deepcopy(s['feeders'][0])),
    lambda s: s['feeders'][0]['loads'].append(deepcopy(s['feeders'][0]['loads'][0])),
    lambda s: s['feeders'][0]['loads'][0]['connected_current'].update(unit='kW'),
    lambda s: s['feeders'][0]['loads'][0]['connected_current'].update(value=float('inf')),
    lambda s: s['feeders'][0]['loads'][0]['connected_current'].update(value=True),
    lambda s: s['feeders'][0]['loads'][0]['connected_current'].update(value='10'),
    lambda s: s['feeders'][0]['loads'][0]['connected_current'].update(state='MISSING'),
    lambda s: s['feeders'][0]['loads'][0]['connected_current'].update(evidence_ids=['absent']),
    lambda s: s['feeders'][0]['loads'][0]['demand_factor'].update(value=1.1),
    lambda s: s['feeders'][0].update(id=' '),
    lambda s: s.update(schema_version='2.0.0'),
])
def test_rejects_invalid_units_finiteness_states_and_references(schedule, mutation):
    mutation(schedule)
    with pytest.raises(ValidationError):
        LoadSchedule.model_validate(schedule)


def test_missing_loads_can_be_saved_but_not_calculated(schedule):
    schedule['feeders'][0]['loads'][0]['connected_current'].update(value=None, state='MISSING')
    values = {'num_feeders': 4, 'load_schedule': schedule}
    engine = RequirementEngine()
    template = engine.get_template('DB')
    result = engine.validate_requirements('P', 'DB', values)
    assert not result.is_valid
    assert any('connected_current is missing' in e for e in result.validation_errors)
    draft = ProjectService.validate(template, 'P', values, allow_incomplete_loads=True)
    assert not draft.is_valid and draft.items[-1].value == schedule
    with pytest.raises(DesignError, match='Complete mandatory') as error:
        CalculationEngine().calculate_db_parameters(values)
    assert error.value.code == 'MISSING_LOAD_DATA'
    with pytest.raises(DesignError):
        ProjectService.validate(template, 'P', values)


def test_complete_schedule_cannot_fall_through_to_legacy_mix(schedule):
    for index in range(2, 5):
        feeder = deepcopy(schedule['feeders'][0])
        feeder['id'] = f'feeder-{index}'
        feeder['loads'][0]['id'] = f'load-{index}'
        schedule['feeders'].append(feeder)
    values = {'num_feeders': 4, 'load_schedule': schedule}
    assert RequirementEngine().validate_requirements('P', 'DB', values).is_valid
    with pytest.raises(DesignError) as error:
        CalculationEngine().calculate_db_parameters(values)
    assert error.value.code == 'LOAD_METHOD_UNAVAILABLE'
    from app.services.orchestrator import DesignOrchestrator
    with pytest.raises(DesignError) as generation_error:
        DesignOrchestrator().generate_design('LOAD-DRAFT', values, persist_requirements=False)
    assert generation_error.value.code == 'LOAD_METHOD_UNAVAILABLE'
    assert len(CalculationEngine().calculate_db_parameters({})) == 7
    legacy = RequirementEngine().validate_requirements('P', 'DB', {})
    assert legacy.is_valid and all(i.state.value == 'ASSUMED' for i in legacy.items)
    assert any('Legacy DB assumptions' in w for w in legacy.validation_warnings)


def test_malformed_schedule_is_not_a_storable_missing_value(schedule):
    schedule['feeders'][0]['loads'][0]['connected_current']['unit'] = 'kW'
    with pytest.raises(DesignError):
        ProjectService.validate(RequirementEngine().get_template('DB'), 'P',
                                {'load_schedule': schedule}, allow_incomplete_loads=True)
    with pytest.raises(ValidationError):
        RequirementItem(id='load_schedule', label='Loads', value=schedule)


def test_requirement_operation_retains_incomplete_load_intent(schedule):
    from app.models.document import SnapshotReference, snapshot_sha256
    from app.models.operations import OperationPreviewRequest
    from app.services.operations.engineering import EngineeringChoices
    from app.services.operations.registry import preview_operations
    from tests.test_document_contract import document_fixture
    from tests.test_operations import request_for
    base = document_fixture()
    base.snapshots.requirements.items = [RequirementItem(id='load_schedule', label='Loads', value=schedule)]
    base.document.models.requirements = SnapshotReference(sha256=snapshot_sha256(base.snapshots.requirements))
    questions = RequirementEngine().get_questions()
    engine = RequirementEngine(templates={'DB': {'questions': [q.model_dump() for q in questions]}})
    assert sum(q.id == 'load_schedule' for q in engine.get_questions()) == 1
    body = request_for(base, 'UpdateRequirement')
    edited = deepcopy(schedule)
    edited['feeders'][0]['loads'][0]['connected_current'].update(value=None, state='MISSING')
    body['operations'][0]['parameters']['value'] = edited
    result = preview_operations(base, OperationPreviewRequest.model_validate(body), EngineeringChoices(questions=tuple(questions)))
    assert result.candidate.snapshots.requirements.items[0].value == edited
    assert base.snapshots.requirements.items[0].value == schedule
    assert not result.candidate.snapshots.requirements.is_valid


def test_api_draft_round_trip_generation_guard_and_document_save(api, schedule):
    response = api.post('/api/projects', json={'name': 'Load draft', 'requirements': {'load_schedule': schedule}})
    assert response.status_code == 201, response.text
    project = response.json()
    key = project['id']
    assert api.get(f'/api/projects/{key}').json()['requirements']['load_schedule'] == schedule
    validated = api.post(f'/api/projects/{key}/requirements/validate', json=project['requirements']).json()
    assert not validated['is_valid']  # One supplied feeder versus twelve default ways.
    path = f'/api/v1/projects/{key}/document'
    view = api.get(path).json()
    draft = deepcopy(view['snapshots']['requirements'])
    draft['items'] = [RequirementItem(id='load_schedule', label='Loads', value=schedule).model_dump(mode='json')]
    saved = api.put(path, json={'document_id': view['document']['document_id'],
        'expected_version': project['lock_version'], 'expected_document_sequence': view['document']['document_sequence'],
        'requirements': draft, 'configuration': {}})
    assert saved.status_code == 200, saved.text
    assert api.get(path).json()['snapshots']['requirements']['items'][0]['value'] == schedule
    assert api.get(f'/api/projects/{key}/revisions').json() == []
    for method, path, body in (
        ('post', f'/api/projects/{key}/duplicate', {'expected_version': saved.json()['document']['lock_version'], 'name': 'Load copy'}),
        ('post', '/api/projects/import', api.get(f'/api/projects/{key}/export').json()),
    ):
        copied = getattr(api, method)(path, json=body)
        assert copied.status_code == 201, copied.text
        assert copied.json()['requirements']['load_schedule'] == schedule
        copied_view = api.get(f"/api/v1/projects/{copied.json()['id']}/document").json()
        assert copied_view['snapshots']['requirements']['items'][0]['value'] == schedule
