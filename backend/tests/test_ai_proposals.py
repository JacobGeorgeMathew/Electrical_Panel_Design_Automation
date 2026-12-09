"""Assistant review authority, deterministic validation and durable audit evidence."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
from uuid import uuid4

import pytest
from sqlalchemy import select, update

from app.ai.context import ContextApproval, build_context
from app.ai.contracts import AssistantRequest, ProviderUnavailableError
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
