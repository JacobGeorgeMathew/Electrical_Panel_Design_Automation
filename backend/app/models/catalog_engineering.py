"""Version-pinned catalog evidence, not engineering release eligibility.

Canonical units only: callers must explicitly convert source units before entry.
Positions are relative to the component's local origin in millimetres, not PDM
enclosure coordinates. Review records attest to supplied human evidence; software
validation cannot authenticate a reviewer or grant engineering/data rights.
"""
from typing import Generic, Literal, TypeVar

from pydantic import AwareDatetime, Field, model_validator

from app.models.identity import ContractModel, StableID, require_reference, unique_ids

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


class Length(ContractModel):
    value: float = Field(gt=0, strict=True)
    unit: Literal['mm'] = 'mm'


class Area(ContractModel):
    value: float = Field(gt=0, strict=True)
    unit: Literal['mm2'] = 'mm2'


class Current(ContractModel):
    value: float = Field(gt=0, strict=True)
    unit: Literal['A'] = 'A'


class Temperature(ContractModel):
    value: float = Field(ge=-273.15, strict=True)
    unit: Literal['degC'] = 'degC'


class PowerLoss(ContractModel):
    value: float = Field(ge=0, strict=True)
    unit: Literal['W'] = 'W'


class TerminalPosition(ContractModel):
    x: float = Field(strict=True)
    y: float = Field(strict=True)
    z: float = Field(strict=True)
    unit: Literal['mm'] = 'mm'
    datum: Literal['COMPONENT_LOCAL_ORIGIN'] = 'COMPONENT_LOCAL_ORIGIN'


class AmpacityRating(ContractModel):
    current: Current
    ambient_temperature: Temperature
    conductor_temperature_limit: Temperature
    installation_method: str = Field(min_length=1, pattern=r'\S')
    loaded_conductors: int = Field(ge=1, strict=True)
    conditions: str = Field(min_length=1, pattern=r'\S')


class ConductorCatalogData(ContractModel):
    material: CatalogValue[StableID] = Field(default_factory=CatalogValue[StableID])
    construction: CatalogValue[StableID] = Field(default_factory=CatalogValue[StableID])
    insulation: CatalogValue[StableID] = Field(default_factory=CatalogValue[StableID])
    cross_section: CatalogValue[Area] = Field(default_factory=CatalogValue[Area])
    outside_diameter: CatalogValue[Length] = Field(default_factory=CatalogValue[Length])
    minimum_bend_radius: CatalogValue[Length] = Field(default_factory=CatalogValue[Length])
    bend_conditions: CatalogValue[StableID] = Field(default_factory=CatalogValue[StableID])
    ampacity: CatalogValue[list[AmpacityRating]] = Field(default_factory=CatalogValue[list[AmpacityRating]])


class TerminalCapacity(ContractModel):
    """One exact conductor/clamp configuration; section is per conductor."""
    conductor_material: StableID
    conductor_class: StableID
    termination: StableID
    conductor_count: int = Field(ge=1, strict=True)
    minimum_cross_section: Area
    maximum_cross_section: Area
    current: Current
    conditions: str = Field(min_length=1, pattern=r'\S')

    @model_validator(mode='after')
    def section_range(self):
        if self.maximum_cross_section.value < self.minimum_cross_section.value:
            raise ValueError('Terminal section range is reversed.')
        return self


class TerminalCatalogData(ContractModel):
    id: StableID
    position: CatalogValue[TerminalPosition] = Field(default_factory=CatalogValue[TerminalPosition])
    capacities: CatalogValue[list[TerminalCapacity]] = Field(default_factory=CatalogValue[list[TerminalCapacity]])


class PermittedOrientation(ContractModel):
    """Explicit permitted Euler rotation about component-local X, Y, Z axes."""
    x: float = Field(ge=-180, le=180, strict=True)
    y: float = Field(ge=-180, le=180, strict=True)
    z: float = Field(ge=-180, le=180, strict=True)
    unit: Literal['deg'] = 'deg'
    rotation_order: Literal['XYZ'] = 'XYZ'


class MountingOption(ContractModel):
    code: StableID
    interface: str = Field(min_length=1, pattern=r'\S')
    conditions: str = Field(min_length=1, pattern=r'\S')


class MountingCatalogData(ContractModel):
    permitted_mountings: CatalogValue[list[MountingOption]] = Field(default_factory=CatalogValue[list[MountingOption]])
    permitted_orientations: CatalogValue[list[PermittedOrientation]] = Field(default_factory=CatalogValue[list[PermittedOrientation]])


class HeatLossRating(ContractModel):
    loss: PowerLoss
    basis: Literal['PER_POLE', 'DEVICE', 'ASSEMBLY']
    reference_current: Current
    ambient_temperature: Temperature
    conditions: str = Field(min_length=1, pattern=r'\S')


class EngineeringCatalogContract(ContractModel):
    schema_version: Literal['1.0.0'] = '1.0.0'
    # Null sections mean unknown, not inapplicable. [] records no declared entries.
    conductor: ConductorCatalogData | None = None
    terminals: list[TerminalCatalogData] | None = None
    mounting: MountingCatalogData | None = None
    heat_loss: CatalogValue[list[HeatLossRating]] = Field(default_factory=CatalogValue[list[HeatLossRating]])
    evidence: list[CatalogEvidence] = Field(default_factory=list)

    @model_validator(mode='after')
    def references_and_reviews(self):
        sources = {source.id: source for source in self.evidence}
        unique_ids((source.id for source in self.evidence), 'evidence')
        unique_ids((terminal.id for terminal in self.terminals or []), 'terminals')
        if self.mounting and self.mounting.permitted_mountings.value:
            unique_ids((item.code for item in self.mounting.permitted_mountings.value), 'mountings')
        for item in self.traced_values(self):
            if isinstance(item.value, list) and not item.value:
                raise ValueError('A supplied rating/permission list must contain at least one entry.')
            for ref in item.evidence_ids:
                require_reference(ref, sources, 'catalog evidence')
                if item.state == 'REVIEWED' and sources[ref].review is None:
                    raise ValueError('Reviewed values require reviewed source evidence; nominal values remain unverified.')
        return self

    @classmethod
    def traced_values(cls, value):
        if isinstance(value, CatalogValue):
            yield value
        elif isinstance(value, ContractModel):
            for name in type(value).model_fields:
                yield from cls.traced_values(getattr(value, name))
        elif isinstance(value, list):
            for child in value:
                yield from cls.traced_values(child)
