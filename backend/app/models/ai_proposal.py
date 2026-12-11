"""Retained assistant preview and explicit local review contracts."""
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, field_validator, model_validator

from app.ai.contracts import Citation, OperationProposal
from app.models.document import SHA256
from app.models.identity import ContractModel, StableID
from app.models.operations import OperationPreview

ProposalID = Annotated[StableID, Field(max_length=128)]
Version = Annotated[StableID, Field(max_length=160)]


class ProposalVersions(ContractModel):
    model: Version
    prompt: Version


class ProposalEvidence(ContractModel):
    citation: Citation
    source_id: StableID
    source_version: StableID
    source_sha256: SHA256


class RetainedAIProposal(ContractModel):
    schema_version: Literal['1.0.0'] = '1.0.0'
    proposal: OperationProposal
    versions: ProposalVersions
    evidence: list[ProposalEvidence] = Field(max_length=8)
    preview: OperationPreview
    expires_at: AwareDatetime

    @model_validator(mode='after')
    def binds_preview_and_evidence(self):
        batch = self.proposal.batch
        doc = self.preview.candidate.document
        if (self.preview.batch_id != batch.batch_id or self.preview.base_sequence != batch.base_sequence
                or (doc.document_id, doc.document_sequence, doc.lock_version, doc.base_revision_id) !=
                (batch.document_id, batch.base_sequence, batch.expected_version, batch.base_revision_id)):
            raise ValueError('Preview differs from the proposal base.')
        if [item.citation for item in self.evidence] != self.proposal.rationale.citations:
            raise ValueError('Evidence must resolve every proposal citation.')
        return self


class ProposalDecisionRequest(ContractModel):
    review_sha256: SHA256


class RequirementProposalRequest(ContractModel):
    requirement_id: Annotated[StableID, Field(max_length=128)]
    text: str = Field(min_length=1, max_length=4000)

    @field_validator('text')
    @classmethod
    def utf8_text(cls, text):
        text.encode('utf-8')
        return text


class ProposalDecision(ContractModel):
    status: Literal['APPLIED', 'REJECTED']
    actor_id: Literal['local-user'] = 'local-user'
    decided_at: AwareDatetime
    review_sha256: SHA256
    batch_id: UUID | None = None
    operation_ids: list[UUID] = Field(default_factory=list, max_length=1)

    @model_validator(mode='after')
    def binds_applied_operations(self):
        applied = self.status == 'APPLIED'
        if applied != (self.batch_id is not None) or applied != bool(self.operation_ids):
            raise ValueError('Only Applied decisions reference committed operations.')
        return self


class AIProposalReview(ContractModel):
    review_sha256: SHA256
    record: RetainedAIProposal
    decision: ProposalDecision | None = None


class AIProposalApplied(ContractModel):
    approval: ProposalDecision
    receipt: dict
