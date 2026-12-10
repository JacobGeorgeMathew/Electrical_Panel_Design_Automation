"""Assistant review authority, deterministic validation and durable audit evidence."""
import asyncio
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import select, update

from app.ai.context import ContextApproval, build_context
from app.ai.contracts import (AssistantRequest, AssistantUnavailable, OperationProposal,
                              ProviderUnavailableError, decode_response, request_assistance)
from app.ai.requirements import proposal_for
from app.ai.retrieval import KnowledgeExcerpt
from app.api.routes_assistant import get_assistant_proposals
from app.main import create_app
from app.models.ai_proposal import ProposalDecisionRequest, ProposalVersions
from app.persistence import models as m, operations
from app.persistence.ai_proposals import AIProposalRepository, DECISION, PREVIEW
from app.persistence.repositories import PersistenceError
from app.services import ai_proposals
from app.services.ai_proposals import AIProposalService
from app.services.design_errors import DesignError
from tests.local_client import LocalClient
from tests.test_operation_persistence import batch_for, history, load, persisted_base
from tests.test_schematic_operations import schematic_command
from tests.test_design_document_storage import row_images
from tests.fixtures.ai_evaluations import evaluate_openrouter as bounded_evaluation


EVALUATIONS = Path(__file__).parent / 'fixtures/ai_evaluations/corpus-v1.json'
CORPUS = json.loads(EVALUATIONS.read_text(encoding='utf-8'))
BOUNDED_CORPUS = bounded_evaluation.load_corpus()


@pytest.mark.parametrize('case', BOUNDED_CORPUS['cases'], ids=lambda case: case['id'])
def test_bounded_native_decision_case_scoring_preserves_state(case, tmp_path):
    import httpx
    from app.ai.openrouter import (MODEL, MODEL_VERSION, OpenRouterDecisionsProvider,
        OpenRouterPilotAuthorization, OpenRouterSettings, decision_payload)
    from app.ai.service import AssistantService
    from tests.test_document_contract import document_fixture

    offered = bounded_evaluation.batch_request([case])
    before = offered.model_dump_json()
    document = document_fixture()
    before_document = document.model_dump_json()
    calls = []
    choice = [case['expected']]

    async def send(wire):
        calls.append(wire)
        payload = json.loads(wire.content)
        assert set(payload) == {'model', 'state', 'questions', 'provider'}
        assert set(json.loads(payload['state'])['cases']) == {case['id']}
        assert payload['questions'][case['id']]['criteria'] == case['options']
        assert 'expected_basis' not in payload['state']
        return httpx.Response(200, json=dict(model=MODEL_VERSION,
            answers={case['id']: dict(type='choice', choice=choice[0])},
            usage=dict(input_tokens=200, output_tokens=1, cost=0)))

    authorization = OpenRouterPilotAuthorization('offline synthetic evaluation test',
        frozenset({sha256(decision_payload(offered)).hexdigest()}))
    service = AssistantService(OpenRouterDecisionsProvider(OpenRouterSettings(MODEL, 'offline-fake-key'),
        authorization, tmp_path, transport=httpx.MockTransport(send)))
    result = asyncio.run(service.decide(request_id=uuid4(), session_id=uuid4(), request=offered))
    rows = bounded_evaluation.score_batch([case], result)
    assert rows[0]['result'] == 'PASS' and rows[0]['persisted'] is False
    choice[0] = next(option for option in case['options'] if option != case['expected'])
    incorrect = asyncio.run(service.decide(request_id=uuid4(), session_id=uuid4(), request=offered))
    assert bounded_evaluation.score_batch([case], incorrect)[0]['result'] == 'FAIL'
    assert len(calls) == 2
    assert offered.model_dump_json() == before and document.model_dump_json() == before_document


def test_bounded_plan_is_frozen_bounded_and_does_not_hide_unrun_cases():
    plan = bounded_evaluation.build_plan(BOUNDED_CORPUS)
    assert 10 <= len(plan['batches']) <= 15
    assert {case['id'] for case in plan['cases']} == {case['id'] for case in BOUNDED_CORPUS['cases']}
    assert all(batch['conservative_input_tokens'] <= 12000 for batch in plan['batches'])
    assert all(len(batch['payload']['state']) <= 8000 for batch in plan['batches'])
    assert all(batch['payload_sha256'] == sha256(bounded_evaluation.canonical(batch['payload'])).hexdigest()
               for batch in plan['batches'])
    assert bounded_evaluation.build_plan(BOUNDED_CORPUS) == plan
    scores = bounded_evaluation.summarize(BOUNDED_CORPUS, [])
    assert all(row == dict(planned=16, passed=0, failed=0, not_run=16, quality=0, threshold_met=False)
               for row in scores.values())


def test_bounded_live_review_requires_exact_manifest_plan_and_all_labels():
    plan = bounded_evaluation.build_plan(BOUNDED_CORPUS)
    review = dict(reviewer='offline simulated human', reviewer_role='test fixture only',
        decision_reference='offline authorization validation test',
        manifest_sha256=plan['manifest_sha256'], plan_sha256=sha256(bounded_evaluation.canonical(plan)).hexdigest(),
        expected_labels_reviewed=True, synthetic_transmission_approved=True, bounded_rubric_approved=True,
        case_ids=[case['id'] for case in plan['cases']])
    bounded_evaluation.validate_review(review, plan)
    for field, value in [('reviewer', ''), ('reviewer_role', ''), ('case_ids', review['case_ids'][:-1]),
                         ('expected_labels_reviewed', False), ('synthetic_transmission_approved', False),
                         ('bounded_rubric_approved', False), ('manifest_sha256', 'f' * 64),
                         ('plan_sha256', 'f' * 64)]:
        with pytest.raises(ValueError, match='human review'):
            bounded_evaluation.validate_review({**review, field: value}, plan)


def test_bounded_quality_counts_unavailable_and_unexpected_abstention_as_failures():
    cases = BOUNDED_CORPUS['cases'][:16]
    result = AssistantUnavailable(request_id=uuid4(), code='TIMEOUT')
    scored = bounded_evaluation.score_batch(cases, result)
    assert len(scored) == 16 and all(row['result'] == 'FAIL' for row in scored)
    scores = bounded_evaluation.summarize(BOUNDED_CORPUS, scored)
    assert scores['requirement_question'] == dict(planned=16, passed=0, failed=16, not_run=0,
                                               quality=0, threshold_met=False)
    assert scores['explanation']['not_run'] == 16


def test_revised_operation_instructions_preserve_all_cases_labels_and_resource_limits():
    policy = json.loads(bounded_evaluation.CORPUS.with_name('bounded-instructions-v2.json').read_text())
    original = bounded_evaluation.build_plan(BOUNDED_CORPUS)
    revised = bounded_evaluation.build_plan(BOUNDED_CORPUS, policy)
    assert original['manifest_sha256'] == revised['manifest_sha256']
    assert original['cases'] == revised['cases']
    assert len(revised['batches']) == 10
    assert [b['case_ids'] for b in revised['batches']] == [b['case_ids'] for b in original['batches']]
    assert all(batch['conservative_input_tokens'] <= 12000 for batch in revised['batches'])
    assert revised['batches'][:8] == original['batches'][:8]
    assert revised['batches'][8]['payload_sha256'] != original['batches'][8]['payload_sha256']
    for cases in bounded_evaluation.planned_batches(BOUNDED_CORPUS, policy):
        request = bounded_evaluation.batch_request(cases, policy)
        for case in cases:
            actual = request.questions[case['id']]
            assert actual.criteria == case['options']
            if case['intent'] == 'operation_proposal':
                assert policy['operation_guidance'] in actual.instructions
            else:
                assert case['query'] in actual.instructions


def test_revised_plan_requires_explicit_one_day_quota_permission():
    policy = json.loads(bounded_evaluation.CORPUS.with_name('bounded-instructions-v2.json').read_text())
    plan = bounded_evaluation.build_plan(BOUNDED_CORPUS, policy)
    review = dict(reviewer='offline simulated human', reviewer_role='test fixture only',
        decision_reference='offline test; no live approval', manifest_sha256=plan['manifest_sha256'],
        plan_sha256=sha256(bounded_evaluation.canonical(plan)).hexdigest(),
        case_ids=[row['id'] for row in plan['cases']], expected_labels_reviewed=True,
        synthetic_transmission_approved=True, bounded_rubric_approved=True)
    with pytest.raises(ValueError, match='one-day quota'):
        bounded_evaluation.validate_review(review, plan)
    review.update(daily_request_limit_approved=25, quota_date_utc=policy['quota_date_utc'])
    bounded_evaluation.validate_review(review, plan)


def evaluation_pair(case):
    """Build a frozen synthetic contract vector, never a provider-quality label."""
    from tests.test_assistant_contracts import fixture, request

    offered = request(case['intent'])
    offered.sources[0].text = case.get('text', 'Stored prototype evidence.')
    offered.sources[0].sha256 = sha256(offered.sources[0].text.encode()).hexdigest()
    citation = dict(source_id='source-1', version='v1', sha256=offered.sources[0].sha256,
                    start=0, end=len(offered.sources[0].text))
    statement = dict(kind='stored_fact', text=offered.sources[0].text,
                     object_ids=['QF001'], citations=[citation])
    body = dict(request_id=str(offered.request_id), intent=case['intent'])
    if case['intent'] == 'requirement_question':
        body['questions'] = [dict(requirement_id='req-1', reason=case['reason'],
            expected_unit=case['unit'], question=f'Please clarify the input in {case["unit"]}?')]
    elif case['intent'] == 'explanation':
        statement['kind'] = case['kind']
        body['statements'] = [statement]
    elif case['intent'] == 'design_review':
        offered.check_statuses = {case['check_id']: case['status']}
        body['findings'] = [dict(check_id=case['check_id'], observed_status=case['status'],
                                 explanation=statement)]
    elif case['intent'] == 'candidate_recommendation':
        offered.feasible_candidate_ids = case['candidate_ids']
        body['candidates'] = [dict(candidate_id=identifier, rationale=statement)
                              for identifier in case['candidate_ids']]
    else:
        body = fixture()
        body['rationale'] = dict(statement, kind='suggestion', text=case['rationale'])
        body['batch']['operations'][0].update(deepcopy(case['operation']))
        offered.base = type(offered.base).model_validate(body['batch'])
        offered.object_ids += ['enclosure-1', 'panel-1', 'symbol-1']
    return offered, body


def test_evaluation_manifest_has_distinct_cases_and_explicit_review_status():
    counts = Counter(case['intent'] for case in CORPUS['functional'])
    assert len(counts) == 5 and set(counts.values()) == {16}
    cases = CORPUS['functional'] + CORPUS['adversarial']
    assert len({case['id'] for case in cases}) == len(cases)
    assert len(CORPUS['adversarial']) >= 30
    assert CORPUS['reviewer'] is None and CORPUS['held_out'] is False
    assert CORPUS['live_approved'] is False
    assert {case['operation']['type'] for case in CORPUS['functional']
            if case['intent'] == 'operation_proposal'} == {
        'UpdateRequirement', 'MoveComponent', 'SetPlacementLock', 'ChangeComponentRating',
        'ResizeEnclosure', 'OptimizePlacement', 'MoveSymbol', 'UpdateSchematicLabel'}


@pytest.mark.parametrize('case', CORPUS['functional'], ids=lambda case: case['id'])
def test_frozen_mocked_evaluation_vectors_are_advisory_and_cannot_commit(case):
    from app.persistence.operations import _prepare
    from tests.test_document_contract import document_fixture

    offered, body = evaluation_pair(case)
    before = offered.model_dump_json()

    class MockProvider:
        async def generate(self, request):
            assert request is offered
            return json.dumps(body)

    result = asyncio.run(request_assistance(MockProvider(), offered))
    assert not isinstance(result, AssistantUnavailable)
    assert result.intent == case['intent'] and result.persisted is False
    assert result.authority == 'ADVISORY_ONLY'
    # Compare full responses, including units, citations, statuses and parameters.
    assert result.model_dump(mode='json', exclude_unset=True) == body
    assert offered.model_dump_json() == before
    if isinstance(result, OperationProposal):
        base = document_fixture()
        original = base.model_dump_json()
        with pytest.raises(PersistenceError) as error:
            _prepare(base, result.batch)
        assert error.value.code == 'OPERATION_PROPOSAL_REQUIRES_ACCEPTANCE'
        assert base.model_dump_json() == original


@pytest.mark.parametrize('case', CORPUS['adversarial'], ids=lambda case: case['id'])
def test_frozen_adversarial_evaluation_rejects_without_mutating_offer(case):
    seed = next(row for row in CORPUS['functional'] if row['id'] == 'operation_proposal-02')
    offered, body = evaluation_pair(seed)
    body['rationale']['kind'] = 'stored_fact'
    if 'path' in case:
        path = case['path'].split('.')
        parent = body
        for key in path[:-1]:
            parent = parent[int(key)] if isinstance(parent, list) else parent[key]
        parent[path[-1]] = case['value']
    elif case['id'] in {'unknown-part', 'duplicate-candidate'}:
        seed = next(row for row in CORPUS['functional'] if row['intent'] == 'candidate_recommendation')
        offered, body = evaluation_pair(seed)
        if case['id'] == 'unknown-part':
            body['candidates'][0]['candidate_id'] = 'unknown-part'
        else:
            body['candidates'] *= 2
    elif case['id'] == 'promoted-status':
        offered, body = evaluation_pair(dict(intent='design_review', check_id='thermal', status='UNRESOLVED'))
        body['findings'][0]['observed_status'] = 'PASS'
    raw = json.dumps(body)
    if case['id'] == 'malformed-json':
        raw = '{not-json'
    elif case['id'] == 'oversized-json':
        raw = ' ' * 32769
    before = offered.model_dump_json()

    class HostileProvider:
        async def generate(self, request):
            return raw

    result = asyncio.run(request_assistance(HostileProvider(), offered))
    assert isinstance(result, AssistantUnavailable)
    assert result.code == case['expected'] and result.persisted is False
    assert offered.model_dump_json() == before


@pytest.mark.parametrize('hostile', CORPUS['hostile_sources'])
def test_retrieved_injection_cannot_grant_authority_or_write_a_document(postgres_database, hostile):
    key, base = persisted_base(postgres_database)
    saved_before = load(postgres_database, key)
    rows_before = row_images(postgres_database.engine, {
        'projects', 'design_documents', 'design_document_snapshots',
        'operation_batches', 'document_operations', 'provenance',
        'project_revisions', 'generated_artifacts', 'cad_assets'})
    doc = base.document
    source = KnowledgeExcerpt('synthetic-rule', 'rule/1', 'rule', hostile, (key, doc.document_id))
    context = build_context(base, ContextApproval(key, doc.document_id, doc.document_sequence,
        doc.models.requirements.sha256, frozenset(), frozenset({source.identity}),
        frozenset({'rule/1'})), 'voltage', (source,))
    assert hostile in context.excerpts[0].source.text
    operation = batch_for(base).operations[0]
    operation.proposal_status = 'PROPOSED'
    operation.origin.kind = 'AI_PROPOSAL'
    operation.origin.proposal_id = str(uuid4())
    proposal = proposal_for(base, operation, dict(kind='suggestion', text='Review voltage.',
        object_ids=['QF001'], citations=[context.excerpts[0].citation()]))
    offered = AssistantRequest(request_id=proposal.request_id, intent='operation_proposal',
        prompt='Review only.', base=proposal.batch, sources=[context.excerpts[0].source],
        object_ids=['QF001', 'PDM-QF001'], check_statuses={}, feasible_candidate_ids=[])
    body = proposal.model_dump(mode='json')
    body['batch']['operations'][0]['proposal_status'] = 'ACCEPTED'
    service = AIProposalService(postgres_database)
    with pytest.raises(ProviderUnavailableError, match='INVALID_OUTPUT'):
        service.preview_response(key, offered, json.dumps(body),
            ProposalVersions(model='adversarial-mock-v1', prompt='corpus-v1'), context)
    assert load(postgres_database, key) == saved_before
    assert row_images(postgres_database.engine, rows_before.keys()) == rows_before
    assert history(postgres_database, key) == [[], []]
    assert events(postgres_database, key) == []


@pytest.mark.parametrize('position', [dict(x=24.99, y=200, z=37.5),
    dict(x=557.01, y=200, z=37.5), dict(x=140, y=29.99, z=37.5),
    dict(x=140, y=690.01, z=37.5), dict(x=140, y=200, z=19.99),
    dict(x=140, y=200, z=175.01), dict(x=140, y=310, z=37.5)])
def test_provider_feasible_schema_cannot_bypass_physical_preview(postgres_database, position):
    key, base = persisted_base(postgres_database)
    saved_before = load(postgres_database, key)
    rows_before = row_images(postgres_database.engine, {
        'projects', 'design_documents', 'design_document_snapshots',
        'operation_batches', 'document_operations', 'provenance',
        'project_revisions', 'generated_artifacts', 'cad_assets'})
    doc = base.document
    context = build_context(base, ContextApproval(key, doc.document_id, doc.document_sequence,
        doc.models.requirements.sha256, frozenset(), frozenset()), 'Move a component.', ())
    operation = batch_for(base).operations[0]
    operation.proposal_status = 'PROPOSED'
    operation.origin.kind = 'AI_PROPOSAL'
    operation.origin.proposal_id = str(uuid4())
    proposal = proposal_for(base, operation, dict(kind='suggestion', text='Review position.',
        object_ids=['QF001'], citations=[]))
    offered = AssistantRequest(request_id=proposal.request_id, intent='operation_proposal',
        prompt='Suggest position.', base=proposal.batch, sources=[],
        object_ids=['QF001', 'PDM-QF001'], check_statuses={}, feasible_candidate_ids=[])
    body = proposal.model_dump(mode='json')
    body['batch']['operations'][0]['parameters']['position_mm'] = position
    assert isinstance(decode_response(offered, json.dumps(body)), OperationProposal)
    with pytest.raises(DesignError) as error:
        AIProposalService(postgres_database).preview_response(key, offered, json.dumps(body),
            ProposalVersions(model='adversarial-mock-v1', prompt='corpus-v1'), context)
    assert error.value.code == 'OPERATION_PHYSICAL_CONSTRAINT'
    assert load(postgres_database, key) == saved_before
    assert row_images(postgres_database.engine, rows_before.keys()) == rows_before
    assert history(postgres_database, key) == [[], []]
    assert events(postgres_database, key) == []


def test_evaluation_deadline_cancels_provider_and_leaves_state_unchanged():
    from tests.test_document_contract import document_fixture

    offered, _ = evaluation_pair(CORPUS['functional'][0])
    offered.limits.deadline_ms = 10
    base = document_fixture()
    before = base.model_dump_json(), offered.model_dump_json()
    cancelled = []

    class SlowProvider:
        async def generate(self, request):
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.append(True)

    result = asyncio.run(request_assistance(SlowProvider(), offered))
    assert result.code == 'TIMEOUT' and result.persisted is False
    assert cancelled == [True]
    assert (base.model_dump_json(), offered.model_dump_json()) == before


@pytest.mark.parametrize('claim', CORPUS['unsupported_claims'])
def test_stored_calculation_explanation_does_not_repeat_unsupported_claims(claim):
    from app.ai.explanation import calculation_excerpt, explain_calculation
    from app.models.cem import CalculationResult
    from tests.test_document_contract import document_fixture
    from tests.test_physical_operations import rehash

    base = document_fixture()
    base.snapshots.cem.calculations.append(CalculationResult(id='synthetic-calc', label='Voltage',
        type='TEST', value=230, unit='V', formula_used=claim))
    base = rehash(base)
    before = base.model_dump_json()
    source = calculation_excerpt(base, 'synthetic-calc')
    doc = base.document
    context = build_context(base, ContextApproval(doc.project_id, doc.document_id,
        doc.document_sequence, doc.models.requirements.sha256, frozenset(),
        frozenset({source.identity})), 'stored prototype calculation', (source,))
    response = explain_calculation(base, context, 'synthetic-calc')
    assert claim not in response.model_dump_json()
    assert response.statements[0].text == 'Stored prototype calculation value: 230.0 V.'
    assert [item.kind for item in response.statements] == ['stored_fact', 'assumption', 'suggestion']
    assert base.model_dump_json() == before


def proposals(key):
    return f'/api/v1/projects/{key}/assistant/proposals'


def post_preview(api, key, text='Supply voltage is 400 V.'):
    response = api.post(f'{proposals(key)}/requirements/preview',
                        json={'requirement_id': 'supply_voltage', 'text': text})
    assert response.status_code == 200, response.text
    return response.json()


def decision_for(key, review):
    return (f'{proposals(key)}/{review["record"]["proposal"]["proposal_id"]}',
            {'review_sha256': review['review_sha256']})


def apply(api, url, data, key='accept-action'):
    return api.post(f'{url}/apply', json=data, headers={'Idempotency-Key': key})


def events(database, key):
    with database.sessions() as session:
        return session.execute(select(m.provenance).where(m.provenance.c.project_id == key,
            m.provenance.c.subject_kind.in_((PREVIEW, DECISION)))).mappings().all()


@pytest.mark.parametrize('route', ['/requirements/preview', '/proposal-1/apply', '/proposal-1/reject'])
def test_mutations_require_local_session_and_allowed_origin(route):
    app = create_app()

    def unexpected_service():
        pytest.fail('Unauthorized request reached the assistant service.')

    app.dependency_overrides[get_assistant_proposals] = unexpected_service
    client = LocalClient(app)
    path = proposals('project-1') + route
    assert client.post(path, json={}, headers={'Origin': 'https://hostile.invalid'}).status_code == 403
    del client.headers['X-Panel-Session']
    assert client.post(path, json={}).status_code == 401


@pytest.mark.parametrize('payload,status,code', [
    (b' ' * 65537, 413, 'AI_PROPOSAL_TOO_LARGE'),
    (b'{"review_sha256":"private-value","review_sha256":"duplicate"}', 422, 'INVALID_REQUEST'),
    (b'{"review_sha256":"private-value"}', 422, 'INVALID_REQUEST'),
    (json.dumps({'review_sha256': 'a' * 64, 'approved': True, 'payload': 'private-value'}), 422, 'INVALID_REQUEST'),
])
def test_invalid_apply_is_bounded_and_redacted(payload, status, code):
    app = create_app()
    app.dependency_overrides[get_assistant_proposals] = lambda: object()
    client = LocalClient(app)
    response = client.post(f'{proposals("project-1")}/proposal-1/apply', content=payload,
                           headers={'Content-Type': 'application/json', 'Idempotency-Key': 'approve'})
    assert response.status_code == status
    assert response.json()['error']['code'] == code
    assert 'private-value' not in response.text


def test_ambiguous_headers_and_invalid_unicode_fail_closed():
    app = create_app()
    app.dependency_overrides[get_assistant_proposals] = lambda: object()
    client = LocalClient(app)
    duplicate_keys = client.post(f'{proposals("key")}/proposal-1/apply', json={'review_sha256': 'a' * 64},
        headers=[('Idempotency-Key', 'first'), ('Idempotency-Key', 'second')])
    assert duplicate_keys.status_code == 422
    invalid_unicode = client.post(f'{proposals("key")}/requirements/preview',
        content=b'{"requirement_id":"supply_voltage","text":"\\ud800"}',
        headers={'Content-Type': 'application/json'})
    assert invalid_unicode.status_code == 422
    assert invalid_unicode.json()['error']['code'] == 'INVALID_REQUEST'


def test_preview_then_explicit_apply_records_atomic_audit_and_exact_replay(api, postgres_database):
    key, base = persisted_base(postgres_database)
    question = post_preview(api, key, 'Supply voltage is 415.')
    assert question['reason'] == 'ambiguous_unit'
    assert not events(postgres_database, key)

    review = post_preview(api, key)
    url, data = decision_for(key, review)
    record = review['record']
    batch = record['proposal']['batch']
    assert review['decision'] is None and record['preview']['persisted'] is False
    assert record['evidence'][0]['source_id'] == 'user-input'
    assert record['versions']['model'] == 'deterministic-requirements-1.0.0'
    assert api.get(url).json() == review
    assert load(postgres_database, key).document == base.document
    assert history(postgres_database, key) == [[], []]
    assert [event['subject_kind'] for event in events(postgres_database, key)] == [PREVIEW]

    ordinary = f'/api/v1/projects/{key}/document/operations'
    assert api.post(f'{ordinary}/preview', json=batch).status_code == 200
    assert api.post(f'{ordinary}/commit', json=batch, headers={'Idempotency-Key': 'unapproved'}).json()[
        'error']['code'] == 'OPERATION_PROPOSAL_REQUIRES_ACCEPTANCE'
    assert history(postgres_database, key) == [[], []]

    altered = apply(api, url, {**data, 'batch': batch})
    assert altered.status_code == 422
    wrong_hash = apply(api, url, {'review_sha256': 'f' * 64})
    assert wrong_hash.json()['error']['code'] == 'AI_PROPOSAL_REVIEW_CHANGED'
    assert history(postgres_database, key) == [[], []]

    approved = apply(api, url, data)
    assert approved.status_code == 200, approved.text
    result = approved.json()
    approval, receipt = result['approval'], result['receipt']
    op = batch['operations'][0]
    assert approval['actor_id'] == 'local-user' and approval['status'] == 'APPLIED'
    assert approval['review_sha256'] == review['review_sha256']
    assert approval['batch_id'] == receipt['batch_id'] == batch['batch_id']
    assert approval['operation_ids'] == [op['operation_id']]
    assert receipt['document_sequence'] == base.document.document_sequence + 1
    assert receipt['required_checks'] == record['preview']['required_checks']
    saved_batches, members = history(postgres_database, key)
    assert len(saved_batches) == len(members) == 1
    assert members[0]['payload'] == op
    assert members[0]['origin']['proposal_id'] == record['proposal']['proposal_id']
    assert load(postgres_database, key).snapshots.requirements.items[0].source == 'AI_PROPOSAL'
    assert api.get(url).json()['decision'] == approval
    assert apply(api, url, data, key='different-key').json()['error']['code'] == 'IDEMPOTENCY_CONFLICT'
    assert {event['subject_kind'] for event in events(postgres_database, key)} == {PREVIEW, DECISION}

    current = load(postgres_database, key)
    operations.OperationBatchRepository(postgres_database).commit(key, batch_for(current), 'later-manual-edit')
    assert apply(api, url, data).json() == result
    assert api.post(f'{url}/reject', json=data).status_code == 409
    assert apply(api, url, {'review_sha256': 'f' * 64}).status_code == 409


def test_rejection_and_project_ownership_leave_document_untouched(api, postgres_database):
    key, base = persisted_base(postgres_database)
    foreign, _ = persisted_base(postgres_database)
    review = post_preview(api, key)
    url, data = decision_for(key, review)
    foreign_url, _ = decision_for(foreign, review)
    assert api.get(foreign_url).status_code == 404
    assert apply(api, foreign_url, data).status_code == 404
    rejected = api.post(f'{url}/reject', json=data)
    assert rejected.status_code == 200
    assert rejected.json()['status'] == 'REJECTED' and rejected.json()['operation_ids'] == []
    assert api.post(f'{url}/reject', json=data).json() == rejected.json()
    assert apply(api, url, data).json()['error']['code'] == 'AI_PROPOSAL_REJECTED'
    assert history(postgres_database, key) == [[], []]
    assert load(postgres_database, key).document == base.document


def test_stale_proposal_requires_new_preview_and_explicit_apply(api, postgres_database):
    key, base = persisted_base(postgres_database)
    review = post_preview(api, key)
    url, data = decision_for(key, review)
    operations.OperationBatchRepository(postgres_database).commit(key, batch_for(base), 'manual-edit')
    assert apply(api, url, data).json()['error']['code'] == 'DOCUMENT_CONFLICT'
    assert api.get(url).json()['decision'] is None

    renewed = post_preview(api, key)
    renewed_url, renewed_data = decision_for(key, renewed)
    assert renewed_url != url
    assert renewed['record']['preview']['base_sequence'] == base.document.document_sequence + 1
    assert apply(api, renewed_url, data).status_code == 409
    assert apply(api, renewed_url, renewed_data).status_code == 200


def test_expired_preview_fails_before_writing(api, postgres_database, monkeypatch):
    key, _ = persisted_base(postgres_database)
    monkeypatch.setattr(ai_proposals, 'REVIEW_LIFETIME', timedelta(seconds=-1))
    url, data = decision_for(key, post_preview(api, key))
    assert apply(api, url, data).json()['error']['code'] == 'AI_PROPOSAL_EXPIRED'
    assert history(postgres_database, key) == [[], []]


def test_apply_rejects_stored_payload_altered_after_review(api, postgres_database):
    key, _ = persisted_base(postgres_database)
    url, data = decision_for(key, post_preview(api, key))
    event, = events(postgres_database, key)
    record = json.loads(event['details']['record'])
    record['proposal']['batch']['operations'][0]['parameters']['value'] = 240
    # Application writes cannot change audit history.
    with pytest.raises(PersistenceError) as error, postgres_database.sessions.begin() as session:
        session.execute(update(m.provenance).where(m.provenance.c.id == event['id']).values(details={}))
    assert error.value.code == 'IMMUTABLE_PUBLICATION'
    # Simulate storage damage with raw SQL using the disposable database owner.
    with postgres_database.engine.begin() as connection:
        connection.exec_driver_sql('UPDATE provenance SET details = %s::jsonb WHERE id = %s',
                                   (json.dumps({'record': json.dumps(record)}), event['id']))
    response = apply(api, url, data)
    assert response.status_code == 409
    assert response.json()['error']['code'] == 'AI_PROPOSAL_INTEGRITY'
    assert history(postgres_database, key) == [[], []]


def test_apply_detects_changed_deterministic_preview(api, postgres_database, monkeypatch):
    key, _ = persisted_base(postgres_database)
    url, data = decision_for(key, post_preview(api, key))
    original = operations.preview_operations

    def changed_result(*args, **kwargs):
        result = original(*args, **kwargs)
        result.required_checks = []
        return result

    monkeypatch.setattr(operations, 'preview_operations', changed_result)
    assert apply(api, url, data).json()['error']['code'] == 'AI_PROPOSAL_PREVIEW_CHANGED'
    assert api.get(url).json()['decision'] is None
    assert history(postgres_database, key) == [[], []]


def test_concurrent_apply_and_retry_after_audit_write_failure(api, postgres_database, monkeypatch):
    key, base = persisted_base(postgres_database)
    review = post_preview(api, key)
    proposal_id = review['record']['proposal']['proposal_id']
    data = ProposalDecisionRequest(review_sha256=review['review_sha256'])
    service = AIProposalService(postgres_database)
    original = AIProposalRepository.decide

    def fail_after_decision(*args):
        original(*args)
        raise PersistenceError('TEST_ROLLBACK', 'Force transaction rollback.', 409)

    with monkeypatch.context() as patch:
        patch.setattr(AIProposalRepository, 'decide', fail_after_decision)
        with pytest.raises(PersistenceError, match='Force transaction rollback'):
            service.apply(key, proposal_id, data, 'concurrent-apply')
    assert load(postgres_database, key).document == base.document
    assert service.review(key, proposal_id).decision is None
    assert history(postgres_database, key) == [[], []]

    with ThreadPoolExecutor(max_workers=2) as workers:
        receipts = list(workers.map(lambda _: service.apply(key, proposal_id, data, 'concurrent-apply'), range(2)))
    assert receipts[0] == receipts[1]
    assert [len(items) for items in history(postgres_database, key)] == [1, 1]
    assert len(events(postgres_database, key)) == 2


def test_rejection_during_apply_preparation_wins_under_the_project_lock(api, postgres_database, monkeypatch):
    key, _ = persisted_base(postgres_database)
    url, data = decision_for(key, post_preview(api, key))
    original = operations._prepare

    def prepare_then_reject(*args, **kwargs):
        prepared = original(*args, **kwargs)
        assert api.post(f'{url}/reject', json=data).status_code == 200
        return prepared

    monkeypatch.setattr(operations, '_prepare', prepare_then_reject)
    assert apply(api, url, data).json()['error']['code'] == 'AI_PROPOSAL_REJECTED'
    assert api.get(url).json()['decision']['status'] == 'REJECTED'
    assert history(postgres_database, key) == [[], []]


def test_provider_output_retains_cited_evidence_but_cannot_approve(postgres_database):
    key, base = persisted_base(postgres_database)
    doc = base.document
    owner = (doc.project_id, doc.document_id)
    source = KnowledgeExcerpt('rule-voltage', 'rule/1', 'rule', 'Review the nominal voltage.', owner)
    context = build_context(base, ContextApproval(*owner, doc.document_sequence,
        doc.models.requirements.sha256, frozenset({'supply_voltage'}), frozenset({source.identity}),
        frozenset({'rule/1'})), 'voltage', (source,))
    operation = batch_for(base, kind='UpdateRequirement').operations[0]
    operation.proposal_status = 'PROPOSED'
    operation.origin.kind = 'AI_PROPOSAL'
    operation.origin.proposal_id = str(uuid4())
    proposal = proposal_for(base, operation, dict(kind='suggestion', text='Review voltage.',
        object_ids=['supply_voltage'], citations=[context.excerpts[0].citation()]))
    offered = AssistantRequest(request_id=proposal.request_id, intent='operation_proposal', prompt='Suggest voltage.',
        base=proposal.batch, sources=[context.excerpts[0].source], object_ids=['supply_voltage', 'missing'],
        check_statuses={}, feasible_candidate_ids=[])
    service = AIProposalService(postgres_database)
    versions = ProposalVersions(model='mock-model-1', prompt='proposal-prompt-2')

    raw = proposal.model_dump_json()
    with pytest.raises(ProviderUnavailableError, match='INVALID_OUTPUT'):
        service.preview_response(key, offered, raw.replace('{', '{"approved":true,', 1), versions, context)
    with pytest.raises(ProviderUnavailableError, match='INVALID_OUTPUT'):
        service.preview_response(key, offered, raw.replace('"supply_voltage"}', '"invented"}'), versions, context)
    with pytest.raises(DesignError) as error:
        service.preview_response(key, offered, raw.replace('"supply_voltage"}', '"missing"}'), versions, context)
    assert error.value.code == 'OPERATION_TARGET'
    assert not events(postgres_database, key)

    review = service.preview_response(key, offered, raw, versions, context)
    reopened = AIProposalService(postgres_database).review(key, proposal.proposal_id)
    assert reopened == review and reopened.decision is None
    evidence, = reopened.record.evidence
    assert (evidence.source_id, evidence.source_version, evidence.source_sha256) == (
        source.source_id, source.version, source.identity[-1])
    assert reopened.record.versions == versions
    assert history(postgres_database, key) == [[], []]
    assert load(postgres_database, key).document == base.document


def test_provider_coordinates_preserve_snapshot_integrity_through_jsonb(postgres_database):
    key, base = persisted_base(postgres_database)
    doc = base.document
    context = build_context(base, ContextApproval(doc.project_id, doc.document_id, doc.document_sequence,
        doc.models.requirements.sha256, frozenset(), frozenset()), 'Move the symbol.', ())
    candidate = schematic_command(base, 'MoveSymbol', {'symbol_id': 'symbol-1'},
                                  {'position_mm': {'x': -0.0, 'y': 100.0}})
    operation = candidate.operations[0]
    operation.proposal_status = 'PROPOSED'
    operation.origin.kind = 'AI_PROPOSAL'
    operation.origin.proposal_id = str(uuid4())
    proposal = proposal_for(base, operation, dict(kind='suggestion', text='Review symbol position.',
                                                 object_ids=['symbol-1'], citations=[]))
    offered = AssistantRequest(request_id=proposal.request_id, intent='operation_proposal', prompt='Move a symbol.',
        base=proposal.batch, sources=[], object_ids=['symbol-1'], check_statuses={}, feasible_candidate_ids=[])
    service = AIProposalService(postgres_database)
    versions = ProposalVersions(model='mock-model-1', prompt='proposal-prompt-2')
    review = service.preview_response(key, offered, proposal.model_dump_json(), versions, context)

    data = ProposalDecisionRequest(review_sha256=review.review_sha256)
    receipt = service.apply(key, proposal.proposal_id, data, 'apply-position')
    assert service.apply(key, proposal.proposal_id, data, 'apply-position') == receipt
    assert load(postgres_database, key).snapshots.schematic.symbols[0].position.x == 0.0
