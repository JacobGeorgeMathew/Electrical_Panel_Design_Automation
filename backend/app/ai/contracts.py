"""Assistant boundary v1: pure schemas/decoding, without provider or write access.

These models grant no approval. Context must be assembled by trusted server code;
validated proposals still require deterministic preview and human acceptance.
"""
import asyncio
from typing import Annotated, Literal, Protocol
from uuid import UUID

from pydantic import Field, TypeAdapter, ValidationError, model_validator

from app.models.document import SHA256
from app.models.identity import ContractModel, StableID, unique_ids
from app.models.operations import (
    ChangeComponentRating, MoveComponent, MoveSymbol, OperationPreviewRequest,
    OptimizePlacement, ResizeEnclosure, SetPlacementLock, UpdateRequirement,
    UpdateSchematicLabel,
)

Intent = Literal['requirement_question', 'explanation', 'design_review',
                 'candidate_recommendation', 'operation_proposal']
AssistantOperation = Annotated[
    UpdateRequirement | MoveComponent | SetPlacementLock | ChangeComponentRating |
    ResizeEnclosure | OptimizePlacement | MoveSymbol | UpdateSchematicLabel,
    Field(discriminator='type'),
]
Text = Annotated[str, Field(min_length=1, max_length=4000)]


class ProviderLimits(ContractModel):
    """Proposed ceilings; D05 must authorize equal or tighter deployment limits."""
    input_tokens: int = Field(default=12000, strict=True, ge=1, le=12000)
    output_tokens: int = Field(default=2000, strict=True, ge=1, le=2000)
    deadline_ms: int = Field(default=20000, strict=True, ge=1, le=20000)
    max_cost_usd: float = Field(default=0.05, strict=True, gt=0, le=0.05)
    attempts: Literal[1] = 1


class Source(ContractModel):
    source_id: StableID
    version: StableID
    sha256: SHA256
    # Bounded, redacted excerpts only; offsets are relative to this exact text.
    text: Annotated[str, Field(min_length=1, max_length=8000)]


class Citation(ContractModel):
    source_id: StableID
    version: StableID
    sha256: SHA256
    start: int = Field(strict=True, ge=0)
    end: int = Field(strict=True, gt=0)


class Statement(ContractModel):
    kind: Literal['stored_fact', 'assumption', 'unavailable', 'suggestion']
    text: Text
    citations: list[Citation] = Field(max_length=8)
    object_ids: list[StableID] = Field(max_length=20)

    @model_validator(mode='after')
    def factual_evidence(self):
        if self.kind == 'stored_fact' and not self.citations:
            raise ValueError('Stored facts require source evidence.')
        return self


class AssistantBase(ContractModel):
    schema_version: Literal['1.0.0'] = '1.0.0'
    request_id: UUID
    persisted: Literal[False] = False
    authority: Literal['ADVISORY_ONLY'] = 'ADVISORY_ONLY'


class RequirementQuestion(ContractModel):
    requirement_id: StableID
    reason: Literal['missing', 'ambiguous_unit', 'conflicting', 'unsupported']
    question: Text
    # No inferred value: changing a requirement requires UpdateRequirement.
    expected_unit: Literal['V', 'A', 'W', 'kW', 'Hz', 'mm', 'count', 'none', 'unknown']


class RequirementQuestions(AssistantBase):
    intent: Literal['requirement_question']
    questions: list[RequirementQuestion] = Field(min_length=1, max_length=20)


class Explanation(AssistantBase):
    intent: Literal['explanation']
    statements: list[Statement] = Field(min_length=1, max_length=20)


class ReviewFinding(ContractModel):
    check_id: StableID
    observed_status: Literal['PASS', 'FAIL', 'UNRESOLVED', 'NOT_APPLICABLE']
    explanation: Statement


class DesignReview(AssistantBase):
    intent: Literal['design_review']
    findings: list[ReviewFinding] = Field(min_length=1, max_length=20)


class Candidate(ContractModel):
    candidate_id: StableID
    rationale: Statement


class CandidateRecommendation(AssistantBase):
    intent: Literal['candidate_recommendation']
    candidates: list[Candidate] = Field(min_length=1, max_length=10)


class ProposalBatch(OperationPreviewRequest):
    # One edit per proposal in v1 avoids provider-authored intermediate hashes.
    operations: list[AssistantOperation] = Field(min_length=1, max_length=1)


class OperationProposal(AssistantBase):
    intent: Literal['operation_proposal']
    proposal_id: StableID
    status: Literal['REVIEW_REQUIRED'] = 'REVIEW_REQUIRED'
    rationale: Statement
    batch: ProposalBatch

    @model_validator(mode='after')
    def proposal_only(self):
        for operation in self.batch.operations:
            if (operation.origin.kind != 'AI_PROPOSAL' or
                    operation.origin.proposal_id != self.proposal_id or
                    operation.proposal_status != 'PROPOSED' or operation.origin.job_id is not None):
                raise ValueError('Only unaccepted AI proposals with matching provenance are allowed.')
        return self


AssistantResponse = Annotated[
    RequirementQuestions | Explanation | DesignReview | CandidateRecommendation | OperationProposal,
    Field(discriminator='intent'),
]
RESPONSE_ADAPTER = TypeAdapter(AssistantResponse)


class AssistantRequest(ContractModel):
    schema_version: Literal['1.0.0'] = '1.0.0'
    request_id: UUID
    intent: Intent
    prompt: Text
    limits: ProviderLimits = Field(default_factory=ProviderLimits)
    # Server-owned fence and registries, never populated from provider output.
    base: OperationPreviewRequest
    sources: list[Source] = Field(max_length=20)
    object_ids: list[StableID] = Field(max_length=500)
    check_statuses: dict[StableID, Literal['PASS', 'FAIL', 'UNRESOLVED', 'NOT_APPLICABLE']]
    feasible_candidate_ids: list[StableID] = Field(max_length=50)

    @model_validator(mode='after')
    def bounded_context(self):
        unique_ids((source.source_id for source in self.sources), 'sources')
        unique_ids(self.object_ids, 'object_ids')
        unique_ids(self.feasible_candidate_ids, 'feasible_candidate_ids')
        if len(self.model_dump_json().encode()) > 65536:
            raise ValueError('Context exceeds 64 KiB.')
        return self


FailureCode = Literal['PROVIDER_UNAVAILABLE', 'TIMEOUT', 'RATE_LIMITED', 'BUDGET_EXCEEDED',
                      'CANCELLED', 'INVALID_OUTPUT', 'CONTEXT_UNAVAILABLE']


class AssistantUnavailable(ContractModel):
    schema_version: Literal['1.0.0'] = '1.0.0'
    request_id: UUID
    status: Literal['UNAVAILABLE'] = 'UNAVAILABLE'
    code: FailureCode
    persisted: Literal[False] = False
    message: Literal['Assistant unavailable. Continue with manual editing and deterministic validation.'] = (
        'Assistant unavailable. Continue with manual editing and deterministic validation.')


class ProviderUnavailableError(Exception):
    """Adapters map provider errors here without exposing raw error bodies."""

    def __init__(self, code: FailureCode):
        self.code = code
        super().__init__(code)


class StructuredProvider(Protocol):
    async def generate(self, request: AssistantRequest) -> str:
        """Return one JSON object conforming to RESPONSE_ADAPTER's JSON Schema.

        Enforce request limits before/during I/O; raise ProviderUnavailableError
        for outages, cancellation or exhausted budgets. Never run tools/code.
        """
        ...


def decode_response(request: AssistantRequest, raw: str) -> AssistantResponse | AssistantUnavailable:
    """Pure fail-closed decode; semantic/engineering validation remains separate."""
    try:
        if len(raw.encode()) > 32768:
            raise ValueError('Response exceeds 32 KiB.')
        response = RESPONSE_ADAPTER.validate_json(raw)
        if response.request_id != request.request_id or response.intent != request.intent:
            raise ValueError('Response does not match request.')
        sources = {source.source_id: source for source in request.sources}

        def statement(item):
            if not set(item.object_ids) <= set(request.object_ids):
                raise ValueError('Unknown object reference.')
            for citation in item.citations:
                source = sources.get(citation.source_id)
                if (source is None or (citation.version, citation.sha256) != (source.version, source.sha256)
                        or not 0 <= citation.start < citation.end <= len(source.text)):
                    raise ValueError('Unknown or out-of-range citation.')

        if isinstance(response, RequirementQuestions):
            if any(q.requirement_id not in request.object_ids for q in response.questions):
                raise ValueError('Unknown requirement reference.')
        elif isinstance(response, Explanation):
            for item in response.statements:
                statement(item)
        elif isinstance(response, DesignReview):
            for finding in response.findings:
                if request.check_statuses.get(finding.check_id) != finding.observed_status:
                    raise ValueError('Unknown check or changed validation status.')
                statement(finding.explanation)
        elif isinstance(response, CandidateRecommendation):
            unique_ids((c.candidate_id for c in response.candidates), 'candidates')
            for candidate in response.candidates:
                if candidate.candidate_id not in request.feasible_candidate_ids:
                    raise ValueError('Candidate is outside deterministic feasible set.')
                statement(candidate.rationale)
        elif isinstance(response, OperationProposal):
            statement(response.rationale)
            # Base contains server-issued operation/batch IDs and proposal origin.
            # Provider may fill only target/parameters of the offered operation.
            offered = request.base.model_dump(mode='json')
            proposed = response.batch.model_dump(mode='json')
            for batch in (offered, proposed):
                for op in batch['operations']:
                    op.pop('target')
                    op.pop('parameters')
            if proposed != offered:
                raise ValueError('Operation identity, allowlist or base fence changed.')
            for operation in response.batch.operations:
                if any(value not in request.object_ids for key, value in operation.target.model_dump().items()
                       if key != 'kind'):
                    raise ValueError('Unknown operation target.')
        return response
    except (ValidationError, ValueError, TypeError, KeyError, RecursionError):
        return AssistantUnavailable(request_id=request.request_id, code='INVALID_OUTPUT')


async def request_assistance(provider: StructuredProvider, request: AssistantRequest):
    """Reference adapter seam: returns data only; no execution or persistence."""
    try:
        raw = await asyncio.wait_for(provider.generate(request), request.limits.deadline_ms / 1000)
        return decode_response(request, raw)
    except ProviderUnavailableError as error:
        return AssistantUnavailable(request_id=request.request_id, code=error.code)
    except asyncio.TimeoutError:
        return AssistantUnavailable(request_id=request.request_id, code='TIMEOUT')
    except asyncio.CancelledError:
        return AssistantUnavailable(request_id=request.request_id, code='CANCELLED')
    except Exception:
        return AssistantUnavailable(request_id=request.request_id, code='PROVIDER_UNAVAILABLE')
