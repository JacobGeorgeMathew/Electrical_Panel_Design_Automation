"""Project-scoped, append-only assistant review events in existing provenance."""
from datetime import datetime, timezone
from hashlib import sha256
from uuid import uuid5

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.models.ai_proposal import AIProposalReview, ProposalDecision, RetainedAIProposal
from app.persistence import models as m
from app.persistence.assets import canonical_json
from app.persistence.repositories import PersistenceError

PREVIEW = 'AI_PROPOSAL_PREVIEW'
DECISION = 'AI_PROPOSAL_DECISION'


def _integrity_error():
    return PersistenceError('AI_PROPOSAL_INTEGRITY', 'Stored proposal audit data failed verification.', 409)


class AIProposalRepository:
    def __init__(self, session, project_id):
        self.session = session
        self.project_id = project_id

    def _event_id(self, kind, proposal_id):
        return uuid5(self.project_id, f'{kind}:{proposal_id}')

    def _write(self, kind, proposal_id, record, actor_id):
        # Preserve the canonical bytes across JSONB number normalization.
        payload = canonical_json(record.model_dump(mode='json'))
        digest = sha256(payload).hexdigest()
        source = 'RULE' if kind == PREVIEW else 'USER'
        written = self.session.scalar(insert(m.provenance).values(
            id=self._event_id(kind, proposal_id), project_id=self.project_id,
            subject_kind=kind, subject_key=proposal_id, source_kind=source,
            source_ref=digest, actor_id=actor_id, details={'record': payload.decode()},
        ).on_conflict_do_nothing(index_elements=['id']).returning(m.provenance.c.id))
        return digest if written is not None else None

    def _read(self, kind, proposal_id, contract):
        row = self.session.execute(select(m.provenance).where(
            m.provenance.c.id == self._event_id(kind, proposal_id),
            m.provenance.c.project_id == self.project_id,
            m.provenance.c.subject_kind == kind, m.provenance.c.subject_key == proposal_id,
        )).mappings().first()
        if row is None:
            return None, None
        try:
            payload = row['details']['record'].encode()
            if sha256(payload).hexdigest() != row['source_ref']:
                raise ValueError('Record hash changed.')
            return contract.model_validate_json(payload), row['source_ref']
        except (ValidationError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
            raise _integrity_error() from None

    def retain(self, record):
        proposal = record.proposal
        digest = self._write(PREVIEW, proposal.proposal_id, record, proposal.batch.operations[0].origin.actor_id)
        if digest is None:
            raise PersistenceError('AI_PROPOSAL_ID_CONFLICT', 'Create a new proposal and preview it again.', 409)
        return AIProposalReview(record=record, review_sha256=digest)

    def review(self, proposal_id, review_sha256=None):
        record, digest = self._read(PREVIEW, proposal_id, RetainedAIProposal)
        if record is None:
            raise PersistenceError('AI_PROPOSAL_NOT_FOUND', 'Assistant proposal was not found.', 404)
        if (record.proposal.proposal_id != proposal_id
                or record.preview.candidate.document.project_id != str(self.project_id)):
            raise _integrity_error()
        if review_sha256 is not None and review_sha256 != digest:
            raise PersistenceError('AI_PROPOSAL_REVIEW_CHANGED', 'Review the retained preview before deciding.', 409)
        decision, _ = self._read(DECISION, proposal_id, ProposalDecision)
        if decision is not None:
            batch = record.proposal.batch
            if (decision.review_sha256 != digest or (decision.status == 'APPLIED' and
                    (decision.batch_id != batch.batch_id or
                     decision.operation_ids != [operation.operation_id for operation in batch.operations]))):
                raise _integrity_error()
        return AIProposalReview(record=record, review_sha256=digest, decision=decision)

    @staticmethod
    def require_unexpired(review):
        if datetime.now(timezone.utc) >= review.record.expires_at:
            raise PersistenceError('AI_PROPOSAL_EXPIRED', 'Create and review a new proposal.', 409)

    def decide(self, review, status):
        """Called under the same active project lock used by operation commits."""
        proposal = review.record.proposal
        batch = proposal.batch
        decision = ProposalDecision(status=status, decided_at=datetime.now(timezone.utc),
            review_sha256=review.review_sha256, batch_id=batch.batch_id if status == 'APPLIED' else None,
            operation_ids=[op.operation_id for op in batch.operations] if status == 'APPLIED' else [])
        if self._write(DECISION, proposal.proposal_id, decision, decision.actor_id) is None:
            raise PersistenceError('AI_PROPOSAL_DECIDED', 'This proposal already has a decision.', 409)
        return decision
