"""Prototype DB screening contracts. Evidence provenance is not human approval."""
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.engineering.rules import RegistryRecord
from app.models.identity import StableID, unique_ids, require_reference

Unit = Literal['1', 'A', 'V', '%', 'mm', 'm', 'mm2', 'ohm/km', 'V/A/km',
               'kA RMS', 'kA peak', 's', 'A2 s', 'Hz']


class Quantity(RegistryRecord):
    id: StableID
    key: StableID
    value: float = Field(strict=True)
    unit: Unit
    evidence_ids: tuple[StableID, ...] = Field(min_length=1)


class MethodCase(RegistryRecord):
    archetype: Literal['DB'] = 'DB'
    topology: Literal['SINGLE_SUPPLY_RADIAL_AC'] = 'SINGLE_SUPPLY_RADIAL_AC'
    waveform: Literal['SINUSOIDAL_STEADY_STATE'] = 'SINUSOIDAL_STEADY_STATE'
    phases: Literal[1, 3]
    voltage_reference: Literal['LN', 'LL']
    frequency_hz: float = Field(gt=0, strict=True)
    device_class: Literal['FIXED_CIRCUIT_BREAKER'] = 'FIXED_CIRCUIT_BREAKER'
    assembly_id: StableID | None = None
    rating_configuration_id: StableID | None = None
    cable_id: StableID | None = None
    cable_version: StableID | None = None
    table_row_id: StableID | None = None
    route_id: StableID | None = None
    connection_id: StableID | None = None
    device_id: StableID | None = None
    device_version: StableID | None = None

    @field_validator('phases', mode='before')
    @classmethod
    def strict_phases(cls, value):
        if type(value) is not int:
            raise ValueError('Phase count must be an integer, not a boolean or string.')
        return value

    @model_validator(mode='after')
    def voltage_basis(self):
        if self.voltage_reference != ('LN' if self.phases == 1 else 'LL'):
            raise ValueError('1P uses LN voltage; balanced 3P uses LL voltage.')
        return self


class MethodRequest(RegistryRecord):
    method_id: Literal['M02', 'M03', 'M04', 'M05']
    method_version: Literal['0.2.0'] = '0.2.0'
    variant: Literal['RX', 'COEFFICIENT'] = 'RX'
    case: MethodCase
    quantities: tuple[Quantity, ...] = ()
    # Identifies caller-supplied source records, not an approval manifest.
    evidence_ids: tuple[StableID, ...] = ()

    @model_validator(mode='after')
    def references(self):
        if self.method_id != 'M05' and self.variant != 'RX':
            raise ValueError('Only voltage-drop screening has a coefficient variant.')
        unique_ids((q.id for q in self.quantities), 'quantities.ids')
        unique_ids((q.key for q in self.quantities), 'quantities.keys')
        evidence = unique_ids(self.evidence_ids, 'method.evidence')
        for q in self.quantities:
            unique_ids(q.evidence_ids, 'quantity.evidence')
            for ref in q.evidence_ids:
                require_reference(ref, evidence, 'quantity.evidence')
        return self


class ScreenValue(RegistryRecord):
    key: StableID
    value: float
    unit: Unit


class ScreenIssue(RegistryRecord):
    code: StableID
    reference_id: StableID
    message: str


class MethodScreen(RegistryRecord):
    method_id: StableID
    method_version: Literal['0.2.0'] = '0.2.0'
    rule_version: Literal['db-numeric-screens-1'] = 'db-numeric-screens-1'
    source_ids: tuple[StableID, ...]
    input_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    input_ids: tuple[StableID, ...]
    evidence_ids: tuple[StableID, ...]
    status: Literal['CALCULATED', 'MET', 'VIOLATED', 'UNRESOLVED']
    review_status: Literal['PENDING_QUALIFIED_REVIEW'] = 'PENDING_QUALIFIED_REVIEW'
    intermediate_results: tuple[ScreenValue, ...] = ()
    checks: tuple[tuple[StableID, bool], ...] = ()
    unresolved: tuple[ScreenIssue, ...] = ()

    @model_validator(mode='after')
    def result_consistency(self):
        unique_ids(self.input_ids, 'screen.input_ids')
        unique_ids((v.key for v in self.intermediate_results), 'screen.results')
        unique_ids((key for key, _ in self.checks), 'screen.checks')
        expected = ('VIOLATED' if any(not ok for _, ok in self.checks) else
                    'UNRESOLVED' if self.unresolved else 'MET' if self.checks else 'CALCULATED')
        if self.status != expected:
            raise ValueError('Screen status must retain failures and unresolved data.')
        return self
