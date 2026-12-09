"""Bridge advisory proposals to deterministic previews and local review."""
from datetime import datetime, timedelta, timezone

from app.ai.context import DocumentContext
from app.ai.contracts import (
    AssistantRequest, Citation, OperationProposal, ProviderUnavailableError, decode_response,
)
from app.ai.provider import redact, strict_json
from app.ai.requirements import extract_requirement
from app.models.ai_proposal import ProposalEvidence, ProposalVersions, RetainedAIProposal
from app.persistence.ai_proposals import AIProposalRepository
from app.persistence.assets import AssetStore
from app.persistence.documents import DocumentRepository
from app.persistence.operations import OperationBatchRepository, require_current_base
from app.persistence.repositories import CatalogRepository, PersistenceError, ProjectRepository
from app.services.design_errors import DesignError
from app.services.document_service import DocumentService
from app.services.operations.engineering import EngineeringChoices, load_questions

REVIEW_LIFETIME = timedelta(minutes=10)


def _normalize_parameters(value):
    if isinstance(value, dict):
        return {key: _normalize_parameters(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_normalize_parameters(item) for item in value]
    if isinstance(value, str) and '\x00' in value:
        raise DesignError('AI_PROPOSAL_INPUT', 'Proposal parameters contain unsupported text.')
    # PostgreSQL JSONB drops the sign of zero. Use the stored representation
    # before computing any preview or snapshot hash.
    return 0.0 if isinstance(value, float) and value == 0 else value


class AIProposalService:
    def __init__(self, database):
        self.db = database

    def preview_response(self, key, offered: AssistantRequest, raw: str,
                         versions: ProposalVersions, context: DocumentContext):
        """Trusted backend ingress. The provider receives no review or write capability."""
        try:
            if len(raw.encode()) > 32768:
                raise ValueError('Oversized output.')
            strict_json(raw)
        except (ValueError, RecursionError):
            raise ProviderUnavailableError('INVALID_OUTPUT') from None
        proposal = decode_response(offered, raw)
        if not isinstance(proposal, OperationProposal) or len(proposal.proposal_id) > 128:
            raise ProviderUnavailableError('INVALID_OUTPUT')
        evidence = []
        for citation in proposal.rationale.citations:
            source = context.resolve(citation)
            evidence.append(ProposalEvidence(citation=citation, source_id=source.source_id,
                source_version=source.version, source_sha256=source.identity[-1]))
        proposal.rationale.text = redact(proposal.rationale.text)
        data = proposal.model_dump(mode='json')
        operation = data['batch']['operations'][0]
        operation['parameters'] = _normalize_parameters(operation['parameters'])
        return self._preview(key, OperationProposal.model_validate(data), versions, evidence, context=context)

    def preview_requirement(self, key, data):
        with self.db.sessions() as session:
            project = ProjectRepository(session).row(key)
            base = DocumentRepository(session).load(project)
            catalog = CatalogRepository(session, AssetStore(self.db.settings.asset_root))
            questions = load_questions(catalog, base, project['archetype_version_id'])
        try:
            extraction = extract_requirement(data.text, data.requirement_id, base,
                                             EngineeringChoices(questions=questions), 'assistant')
        except ProviderUnavailableError:
            raise PersistenceError('AI_PROPOSAL_INPUT', 'Choose a supported numeric requirement.', 422) from None
        if extraction.proposal is None:
            return extraction.question
        # Retain input offsets and digest without copying the supplied text into audit storage.
        proposal = extraction.proposal
        digest = extraction.input_sha256
        citations = [Citation(source_id='user-input', version=digest, sha256=digest, start=start, end=end)
                     for start, end in extraction.spans[:8]]
        proposal.rationale.citations = citations
        evidence = [ProposalEvidence(citation=citation, source_id='user-input', source_version=digest,
                                     source_sha256=digest) for citation in citations]
        versions = ProposalVersions(model='deterministic-requirements-1.0.0', prompt='local-extraction-1.0.0')
        return self._preview(key, proposal, versions, evidence)

    def _preview(self, key, proposal, versions, evidence, *, context=None):
        batch = proposal.batch
        preview = DocumentService(self.db).preview_operations(key, batch)
        if context is not None:
            context.require_document(preview.candidate)
        operation = batch.operations[0]
        if operation.type == 'OptimizePlacement' and operation.parameters.candidate_sha256 is None:
            operation.parameters.candidate_sha256 = preview.candidate.document.models.pdm.sha256
        with self.db.sessions.begin() as session:
            project = ProjectRepository(session).row(key, lock=True)
            require_current_base(session, project, batch, preview.before_content_sha256)
            record = RetainedAIProposal(proposal=proposal, versions=versions, evidence=evidence,
                preview=preview, expires_at=datetime.now(timezone.utc) + REVIEW_LIFETIME)
            return AIProposalRepository(session, project['id']).retain(record)

    def review(self, key, proposal_id):
        with self.db.sessions() as session:
            project = ProjectRepository(session).row(key)
            return AIProposalRepository(session, project['id']).review(proposal_id)

    def reject(self, key, proposal_id, data):
        with self.db.sessions.begin() as session:
            project = ProjectRepository(session).row(key, lock=True)
            audit = AIProposalRepository(session, project['id'])
            review = audit.review(proposal_id, data.review_sha256)
            if review.decision is not None and review.decision.status == 'APPLIED':
                raise PersistenceError('AI_PROPOSAL_DECIDED', 'This proposal has already been applied.', 409)
            return review.decision or audit.decide(review, 'REJECTED')

    def apply(self, key, proposal_id, data, idempotency_key):
        return OperationBatchRepository(self.db).accept_assistant(key, proposal_id, data.review_sha256, idempotency_key)
