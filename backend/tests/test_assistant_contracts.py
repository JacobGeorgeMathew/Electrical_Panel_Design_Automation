"""Offline design-contract evidence; no provider, database or write capability."""
import asyncio
from copy import deepcopy
import json
from pathlib import Path

from fastapi import FastAPI
import pytest
from pydantic import ValidationError

from app.ai.contracts import (
    AssistantRequest, AssistantUnavailable, OperationProposal, ProviderLimits,
    ProviderUnavailableError, RESPONSE_ADAPTER, decode_response, request_assistance,
)

FIXTURE = Path(__file__).resolve().parents[2] / 'frontend/src/types/fixtures/assistant-v1.json'


def fixture():
    return json.loads(FIXTURE.read_text())


def request(intent='operation_proposal'):
    body = fixture()
    return AssistantRequest(request_id=body['request_id'], intent=intent,
        prompt='Explain or propose only.', base=body['batch'],
        sources=[dict(source_id='source-1', version='v1', sha256='b'*64, text='Saved evidence.')],
        object_ids=['QF001', 'PDM-QF001', 'req-1'], check_statuses={'check-1': 'UNRESOLVED'},
        feasible_candidate_ids=['candidate-1'])


def test_shared_fixture_roundtrip_and_openapi():
    body = fixture()
    parsed = decode_response(request(), json.dumps(body))
    assert isinstance(parsed, OperationProposal)
    assert RESPONSE_ADAPTER.validate_json(parsed.model_dump_json()) == parsed
    schema = RESPONSE_ADAPTER.json_schema()
    assert set(schema['discriminator']['mapping']) == {
        'requirement_question', 'explanation', 'design_review', 'candidate_recommendation', 'operation_proposal'}
    app = FastAPI()

    @app.post('/contract-only', response_model=OperationProposal)
    def contract_only(data: AssistantRequest):
        return parsed

    assert app.openapi()['components']['schemas']['OperationProposal']['additionalProperties'] is False
    # Uses the existing operation schema, with finite mm and original stable IDs.
    assert parsed.batch.operations[0].parameters.position_mm.x == 140
    assert parsed.batch.operations[0].target.pdm_component_id == 'PDM-QF001'


@pytest.mark.parametrize('kind,target,parameters,models', [
    ('UpdateRequirement', {'requirement_id': 'req-1'}, {'value': 230}, ['requirements']),
    ('MoveComponent', {'cem_component_id': 'QF001', 'pdm_component_id': 'PDM-QF001'},
        {'position_mm': {'x': 140, 'y': 200.25, 'z': 37.5}}, ['pdm']),
    ('SetPlacementLock', {'cem_component_id': 'QF001', 'pdm_component_id': 'PDM-QF001'},
        {'locked': True}, ['pdm']),
    ('ChangeComponentRating', {'cem_component_id': 'QF001'},
        {'catalog_id': 'catalog-1', 'component_version_id': 'version-1', 'current_rating': 63}, ['cem']),
    ('ResizeEnclosure', {'enclosure_id': 'enclosure-1'}, {'catalog_id': 'catalog-1',
        'component_version_id': 'version-1', 'width': 600, 'height': 800, 'depth': 200}, ['pdm']),
    ('OptimizePlacement', {'id': 'panel-1'},
        {'enclosure_component_version_id': 'enc-v1', 'candidate_sha256': 'c'*64}, ['pdm']),
    ('MoveSymbol', {'symbol_id': 'symbol-1'}, {'position_mm': {'x': 200, 'y': 160}}, ['schematic']),
    ('UpdateSchematicLabel', {'kind': 'symbol', 'id': 'symbol-1'}, {'label': 'New label'}, ['schematic']),
])
def test_each_allowlisted_intent_uses_existing_operation_and_is_unaccepted(kind, target, parameters, models):
    from app.persistence.operations import _prepare
    from app.persistence.repositories import PersistenceError
    from tests.test_document_contract import document_fixture
    body = fixture()
    body['batch']['operations'][0].update(type=kind, target=target, parameters=parameters, affected_models=models)
    context = request().model_dump()
    context['base'] = body['batch']
    context['object_ids'] += ['enclosure-1', 'panel-1', 'symbol-1']
    result = decode_response(AssistantRequest.model_validate(context), json.dumps(body))
    assert isinstance(result, OperationProposal)
    with pytest.raises(PersistenceError) as error:
        _prepare(document_fixture(), result.batch)
    assert error.value.code == 'OPERATION_PROPOSAL_REQUIRES_ACCEPTANCE'


@pytest.mark.parametrize('intent', ['requirement_question', 'explanation', 'design_review', 'candidate_recommendation'])
def test_read_only_responses(intent):
    req = request(intent)
    statement = dict(kind='stored_fact', text='Saved evidence.', object_ids=['QF001'], citations=[
        dict(source_id='source-1', version='v1', sha256='b'*64, start=0, end=5)])
    payloads = {
        'requirement_question': dict(questions=[dict(requirement_id='req-1', reason='ambiguous_unit',
            question='Which voltage unit?', expected_unit='V')]),
        'explanation': dict(statements=[statement]),
        'design_review': dict(findings=[dict(check_id='check-1', observed_status='UNRESOLVED', explanation=statement)]),
        'candidate_recommendation': dict(candidates=[dict(candidate_id='candidate-1', rationale=statement)]),
    }
    body = dict(request_id=str(req.request_id), intent=intent, **payloads[intent])
    before = req.model_dump_json()
    assert not isinstance(decode_response(req, json.dumps(body)), AssistantUnavailable)
    assert req.model_dump_json() == before
    # Each intent rejects invented references, including otherwise valid JSON.
    raw = json.dumps(body).replace('req-1', 'unknown').replace('source-1', 'unknown').replace('candidate-1', 'unknown')
    assert decode_response(req, raw).code == 'INVALID_OUTPUT'


@pytest.mark.parametrize('change', ['schema', 'request', 'intent', 'approved', 'origin', 'target', 'fence',
    'nan', 'infinity', 'numeric_string', 'extra', 'execute', 'type', 'duplicate', 'proposal', 'id', 'actor'])
def test_invalid_proposals_fail_closed(change):
    body = fixture()
    op = body['batch']['operations'][0]
    if change == 'schema': body['schema_version'] = '2.0.0'
    elif change == 'request': body['request_id'] = '22222222-2222-4222-8222-222222222222'
    elif change == 'intent': body['intent'] = 'execute'
    elif change == 'approved': body['approved'] = True
    elif change == 'origin': op['origin']['kind'] = 'MANUAL'
    elif change == 'target': op['target']['cem_component_id'] = 'invented'
    elif change == 'fence': body['batch']['base_sequence'] += 1
    elif change == 'nan': op['parameters']['position_mm']['x'] = float('nan')
    elif change == 'infinity': op['parameters']['position_mm']['x'] = float('inf')
    elif change == 'numeric_string': op['parameters']['position_mm']['x'] = '140'
    elif change == 'extra': op['parameters']['code'] = 'run()'
    elif change == 'execute': body['tools'] = ['shell']
    elif change == 'type': op['type'] = 'ApplyGeneration'
    elif change == 'duplicate': body['batch']['operations'] *= 2
    elif change == 'proposal': body['proposal_id'] = 'other'
    elif change == 'id': op['target']['cem_component_id'] = ' QF001 '
    else: op['origin']['actor_id'] = 'human'
    req = request()
    before = req.model_dump_json()
    result = decode_response(req, json.dumps(body))
    assert result.code == 'INVALID_OUTPUT' and result.persisted is False
    assert req.model_dump_json() == before


def test_review_cannot_promote_unresolved_and_citation_spans_are_fenced():
    req = request('design_review')
    body = dict(request_id=str(req.request_id), intent=req.intent, findings=[dict(
        check_id='check-1', observed_status='PASS', explanation=dict(kind='unavailable',
        text='Missing evidence', citations=[], object_ids=[]))])
    assert decode_response(req, json.dumps(body)).code == 'INVALID_OUTPUT'
    body['findings'][0]['observed_status'] = 'UNRESOLVED'
    body['findings'][0]['explanation']['citations'] = [dict(
        source_id='source-1', version='v1', sha256='b'*64, start=0, end=999)]
    assert decode_response(req, json.dumps(body)).code == 'INVALID_OUTPUT'


@pytest.mark.parametrize('raw', ['not JSON', '{}', '[]', 'x'*32769])
def test_malformed_or_oversized_output(raw):
    assert decode_response(request(), raw).code == 'INVALID_OUTPUT'


def test_context_and_budget_limits():
    with pytest.raises(ValidationError):
        ProviderLimits(max_cost_usd=float('nan'))
    with pytest.raises(ValidationError):
        ProviderLimits(input_tokens=12001)
    body = request().model_dump()
    body['sources'] *= 2
    with pytest.raises(ValidationError):
        AssistantRequest.model_validate(body)
    body = request().model_dump()
    body['sources'] = [dict(source_id=f's-{i}', version='v1', sha256='b'*64, text='x'*8000) for i in range(10)]
    with pytest.raises(ValidationError):
        AssistantRequest.model_validate(body)


def test_existing_writer_rejects_assistant_proposal_before_any_write():
    from app.persistence.operations import _prepare
    from app.persistence.repositories import PersistenceError
    from tests.test_document_contract import document_fixture
    base = document_fixture()
    before = base.model_dump_json()
    proposal = RESPONSE_ADAPTER.validate_python(fixture())
    with pytest.raises(PersistenceError) as error:
        _prepare(base, proposal.batch)
    assert error.value.code == 'OPERATION_PROPOSAL_REQUIRES_ACCEPTANCE'
    assert base.model_dump_json() == before


@pytest.mark.parametrize('code', ['PROVIDER_UNAVAILABLE', 'TIMEOUT', 'RATE_LIMITED', 'BUDGET_EXCEEDED', 'CANCELLED'])
def test_provider_failure_is_sanitized_data_only(code):
    class OfflineProvider:
        async def generate(self, req):
            raise ProviderUnavailableError(code)
    req = request()
    before = deepcopy(req)
    result = asyncio.run(request_assistance(OfflineProvider(), req))
    assert result.code == code and result.persisted is False
    assert req == before


def test_deadline_and_unexpected_provider_failure():
    class SlowProvider:
        async def generate(self, req):
            await asyncio.sleep(1)
    class BrokenProvider:
        async def generate(self, req):
            raise RuntimeError('secret provider error')
    req = request()
    req.limits.deadline_ms = 1
    assert asyncio.run(request_assistance(SlowProvider(), req)).code == 'TIMEOUT'
    result = asyncio.run(request_assistance(BrokenProvider(), request()))
    assert result.code == 'PROVIDER_UNAVAILABLE'
    assert 'secret' not in result.model_dump_json()
