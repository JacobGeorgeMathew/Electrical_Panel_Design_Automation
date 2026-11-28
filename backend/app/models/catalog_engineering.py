"""Version-pinned catalog evidence, not engineering release eligibility.

Canonical units only: callers must explicitly convert source units before entry.
Positions are relative to the component's local origin in millimetres, not PDM
enclosure coordinates. Review records attest to supplied human evidence; software
validation cannot authenticate a reviewer or grant engineering/data rights.
"""
from typing import Literal

from pydantic import Field, model_validator

from app.models.identity import ContractModel, StableID, require_reference, unique_ids
from app.models.pdm import AccessEnvelope, MountingConstraint, DuctSection, PhysicalZone
from app.models.catalog_evidence import CatalogEvidence, CatalogReview, CatalogValue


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


class MountingGeometry(ContractModel):
    constraint: MountingConstraint
    access_envelopes: list[AccessEnvelope]


class MountingOption(ContractModel):
    code: StableID
    interface: str = Field(min_length=1, pattern=r'\S')
    conditions: str = Field(min_length=1, pattern=r'\S')
    geometry: CatalogValue[MountingGeometry] | None = Field(default=None, exclude_if=lambda v: v is None)


class MountingCatalogData(ContractModel):
    permitted_mountings: CatalogValue[list[MountingOption]] = Field(default_factory=CatalogValue[list[MountingOption]])
    permitted_orientations: CatalogValue[list[PermittedOrientation]] = Field(default_factory=CatalogValue[list[PermittedOrientation]])


class HeatLossRating(ContractModel):
    loss: PowerLoss
    basis: Literal['PER_POLE', 'DEVICE', 'ASSEMBLY']
    reference_current: Current
    ambient_temperature: Temperature
    conditions: str = Field(min_length=1, pattern=r'\S')


class CabinetGeometry(ContractModel):
    unit: Literal['mm'] = 'mm'
    mounting_plate_width: float = Field(strict=True,gt=0)
    mounting_plate_height: float = Field(strict=True,gt=0)
    mounting_plate_offset_x: float = Field(strict=True,ge=0)
    mounting_plate_offset_y: float = Field(strict=True,ge=0)
    mounting_plate_offset_z: float = Field(strict=True,ge=0)
    ip_rating: StableID
    max_thermal_dissipation: float = Field(strict=True,ge=0)
    zones: list[PhysicalZone] = Field(min_length=1)

    @model_validator(mode='after')
    def contained_zones(self):
        unique_ids((z.name for z in self.zones),'cabinet.zones')
        for z in self.zones:
            if (z.x_min<self.mounting_plate_offset_x or z.x_max>self.mounting_plate_offset_x+self.mounting_plate_width
                    or z.y_min<self.mounting_plate_offset_y or z.y_max>self.mounting_plate_offset_y+self.mounting_plate_height
                    or z.z_min<self.mounting_plate_offset_z or z.x_min>=z.x_max or z.y_min>=z.y_max or z.z_min>=z.z_max):
                raise ValueError('Cabinet functional zones must have positive extents inside its mounting frame.')
        return self


class EngineeringCatalogContract(ContractModel):
    schema_version: Literal['1.0.0'] = '1.0.0'
    # Null sections mean unknown, not inapplicable. [] records no declared entries.
    conductor: ConductorCatalogData | None = None
    terminals: list[TerminalCatalogData] | None = None
    mounting: MountingCatalogData | None = None
    heat_loss: CatalogValue[list[HeatLossRating]] = Field(default_factory=CatalogValue[list[HeatLossRating]])
    evidence: list[CatalogEvidence] = Field(default_factory=list)
    enclosure: CatalogValue[CabinetGeometry] | None = Field(default=None,exclude_if=lambda v:v is None)
    duct: CatalogValue[DuctSection] | None = Field(default=None,exclude_if=lambda v:v is None)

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
