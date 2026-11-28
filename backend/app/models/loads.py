"""Opt-in, current-based DB load intent. Missing values are valid draft data.

This contract records evidence, not its engineering approval. IDs are allocated
once by the author and must survive rename, reorder, save and import.
"""
from typing import Literal

from pydantic import Field, model_validator

from app.models.identity import ContractModel, StableID, unique_ids, require_reference

EvidenceState = Literal['CONFIRMED', 'ASSUMED', 'MISSING', 'DERIVED']


class SourceEvidence(ContractModel):
    id: StableID
    kind: Literal['USER', 'DOCUMENT', 'METHOD', 'LEGACY_DEFAULT']
    reference: str = Field(min_length=1, max_length=2000)
    locator: str | None = Field(default=None, max_length=500)


class TracedInput(ContractModel):
    state: EvidenceState = 'MISSING'
    evidence_ids: list[StableID] = Field(default_factory=list)

    @model_validator(mode='after')
    def consistent_state(self):
        value = self.value
        if (self.state == 'MISSING') != (value is None):
            raise ValueError('MISSING requires null; other states require a value.')
        if value is not None and not self.evidence_ids:
            raise ValueError('A supplied value requires source evidence, including assumptions and derivations.')
        unique_ids(self.evidence_ids, 'evidence_ids')
        return self


class CurrentInput(TracedInput):
    value: float | None = Field(default=None, ge=0, strict=True)
    unit: Literal['A'] = 'A'


class FactorInput(TracedInput):
    value: float | None = Field(default=None, ge=0, le=1, strict=True)
    unit: Literal['1'] = '1'


class TemperatureInput(TracedInput):
    value: float | None = Field(default=None, ge=-273.15, strict=True)
    unit: Literal['degC'] = 'degC'


class AltitudeInput(TracedInput):
    value: float | None = Field(default=None, ge=0, strict=True)
    unit: Literal['m'] = 'm'


class InstallationInput(TracedInput):
    value: str | None = Field(default=None, min_length=1, max_length=1000)


class PhaseInput(TracedInput):
    value: Literal['L1', 'L2', 'L3', 'BALANCED_3P'] | None = None


class Load(ContractModel):
    id: StableID
    name: str = Field(min_length=1, max_length=200)
    # RMS current per line; no conversion from unspecified power or voltage.
    connected_current: CurrentInput = Field(default_factory=CurrentInput)
    demand_factor: FactorInput = Field(default_factory=FactorInput)
    power_factor: FactorInput = Field(default_factory=FactorInput)


class Feeder(ContractModel):
    id: StableID
    name: str = Field(min_length=1, max_length=200)
    phase_assignment: PhaseInput = Field(default_factory=PhaseInput)
    loads: list[Load] = Field(default_factory=list, max_length=100)


class Environment(ContractModel):
    ambient_temperature: TemperatureInput = Field(default_factory=TemperatureInput)
    altitude: AltitudeInput = Field(default_factory=AltitudeInput)
    installation_method: InstallationInput = Field(default_factory=InstallationInput)


class LoadSchedule(ContractModel):
    schema_version: Literal['1.0.0'] = '1.0.0'
    feeders: list[Feeder] = Field(default_factory=list, max_length=48)
    environment: Environment = Field(default_factory=Environment)
    evidence: list[SourceEvidence] = Field(default_factory=list, max_length=1000)

    @model_validator(mode='after')
    def references(self):
        unique_ids((f.id for f in self.feeders), 'feeders')
        unique_ids((load.id for f in self.feeders for load in f.loads), 'loads')
        evidence = unique_ids((e.id for e in self.evidence), 'evidence')
        for path, item in self.traced_inputs():
            for ref in item.evidence_ids:
                require_reference(ref, evidence, path)
        return self

    def traced_inputs(self):
        for key in type(self.environment).model_fields:
            yield f'environment.{key}', getattr(self.environment, key)
        for feeder in self.feeders:
            yield f'feeder[{feeder.id}].phase_assignment', feeder.phase_assignment
            for load in feeder.loads:
                for key in ('connected_current', 'demand_factor', 'power_factor'):
                    yield f'load[{load.id}].{key}', getattr(load, key)

    def calculation_errors(self, num_feeders=None, phases=None):
        errors = [f'{path} is missing.' for path, item in self.traced_inputs()
                  if item.state == 'MISSING']
        if not self.feeders:
            errors.append('At least one feeder is required for load-aware calculations.')
        if num_feeders is not None and len(self.feeders) != num_feeders:
            errors.append('Load schedule feeder count must match num_feeders.')
        for feeder in self.feeders:
            if not feeder.loads:
                errors.append(f'Feeder {feeder.id} has no load data.')
            if phases == 1 and feeder.phase_assignment.value not in (None, 'L1'):
                errors.append(f'Feeder {feeder.id} phase assignment requires a three-phase supply.')
            for load in feeder.loads:
                if load.power_factor.value == 0:
                    errors.append(f'Load {load.id} power factor must be greater than zero for calculations.')
        return errors
