"""Common source evidence; independent of component/physical geometry models."""
from typing import Generic, Literal, TypeVar
from pydantic import AwareDatetime, Field, model_validator
from app.models.identity import ContractModel, StableID, unique_ids

T = TypeVar('T')


class CatalogReview(ContractModel):
    reviewer: str = Field(min_length=1, pattern=r'\S')
    reviewed_at: AwareDatetime
    decision_reference: str = Field(min_length=1, pattern=r'\S')
    scope: str = Field(min_length=1, pattern=r'\S')


class CatalogEvidence(ContractModel):
    id: StableID
    kind: Literal['MANUFACTURER', 'TEST', 'ENGINEERING_DECISION', 'LEGACY_NOMINAL']
    reference: str = Field(min_length=1, pattern=r'\S')
    locator: str | None = Field(default=None, min_length=1, pattern=r'\S')
    source_sha256: str | None = Field(default=None, pattern=r'^[0-9a-f]{64}$')
    usage_permission_reference: str | None = Field(default=None, min_length=1, pattern=r'\S')
    review: CatalogReview | None = None

    @model_validator(mode='after')
    def reviewed_source(self):
        if self.review is not None and (self.kind == 'LEGACY_NOMINAL' or not all((
                self.locator, self.source_sha256, self.usage_permission_reference))):
            raise ValueError('Reviewed evidence requires a located, hashed, permitted source; nominal data cannot be reviewed.')
        return self


class CatalogValue(ContractModel, Generic[T]):
    state: Literal['MISSING', 'UNVERIFIED', 'REVIEWED'] = 'MISSING'
    value: T | None = None
    evidence_ids: list[StableID] = Field(default_factory=list)

    @model_validator(mode='after')
    def consistent_value(self):
        if (self.state == 'MISSING') != (self.value is None):
            raise ValueError('MISSING requires null; supplied values require an explicit evidence state.')
        if self.value is not None and not self.evidence_ids:
            raise ValueError('Supplied values require evidence, including unverified nominal values.')
        unique_ids(self.evidence_ids, 'evidence_ids')
        return self
