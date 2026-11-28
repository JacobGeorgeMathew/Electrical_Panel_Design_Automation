"""Deterministic fixed-breaker screening against a detached, versioned catalog.

No repeated feeder mix, stock inference, scalar-rating substitution or manual-lock
fallback. Missing product evidence is unresolved; matching is not certification.
"""
from typing import Literal

from pydantic import Field, ValidationError, model_validator

from app.engineering.methods import _digest, screen_demand
from app.engineering.rules import RegistryRecord
from app.models.cem import ComponentRef
from app.models.identity import StableID, unique_ids, require_reference
from app.models.loads import LoadSchedule


class BreakerData(RegistryRecord):
    schema_version: Literal['1.0.0'] = '1.0.0'
    device_class: Literal['FIXED_CIRCUIT_BREAKER']
    available: bool = Field(strict=True)
    availability_evidence_id: StableID
    voltage_v: float = Field(gt=0, strict=True)
    frequency_hz: float = Field(gt=0, strict=True)
    i2_a: float = Field(gt=0, strict=True)
    breaking_ka: float = Field(gt=0, strict=True)
    evidence_ids: tuple[StableID, ...] = Field(min_length=1)

    @model_validator(mode='after')
    def availability_source(self):
        unique_ids(self.evidence_ids, 'breaker.evidence')
        require_reference(self.availability_evidence_id, self.evidence_ids, 'breaker.availability')
        return self


class FeederConstraint(RegistryRecord):
    feeder_id: StableID
    cable_id: StableID
    cable_version: StableID
    capacity_a: float | None = Field(default=None, gt=0, strict=True)
    prospective_fault_ka: float | None = Field(default=None, ge=0, strict=True)
    applied_voltage_v: float = Field(gt=0, strict=True)
    frequency_hz: float = Field(gt=0, strict=True)
    # Evidence references identify the upstream cable/fault assessment, not approval.
    evidence_ids: tuple[StableID, ...] = Field(min_length=1)


class CatalogLock(RegistryRecord):
    feeder_id: StableID
    catalog_id: StableID
    component_version_id: StableID


class CandidateDecision(RegistryRecord):
    catalog_id: StableID
    component_version_id: StableID | None
    status: Literal['ADMISSIBLE', 'REJECTED', 'UNRESOLVED']
    reasons: tuple[StableID, ...]


class FeederSelection(RegistryRecord):
    feeder_id: StableID
    component_id: StableID
    phase_assignment: Literal['L1', 'L2', 'L3', 'BALANCED_3P']
    design_current_a: float = Field(ge=0)
    selected_catalog_id: StableID | None = None
    component_version_id: StableID | None = None
    alternatives: tuple[CandidateDecision, ...]
    rejected: tuple[CandidateDecision, ...]
    status: Literal['FEASIBLE_SCREEN', 'INFEASIBLE', 'UNRESOLVED']
    locked: bool
    rationale: str


class SelectionReport(RegistryRecord):
    algorithm_version: Literal['db-constrained-selection-1'] = 'db-constrained-selection-1'
    method_version: Literal['0.2.0'] = '0.2.0'
    rule_version: Literal['db-numeric-screens-1'] = 'db-numeric-screens-1'
    catalog_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    input_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    review_status: Literal['PENDING_QUALIFIED_REVIEW'] = 'PENDING_QUALIFIED_REVIEW'
    feeders: tuple[FeederSelection, ...]
    status: Literal['FEASIBLE_SCREEN', 'INFEASIBLE', 'UNRESOLVED']


def select_feeders(schedule: LoadSchedule, *, phases: int, scenario_id: str,
                   constraints: tuple[FeederConstraint, ...], catalog: list[dict],
                   locks: tuple[CatalogLock, ...] = (), preferred_catalog_ids: tuple[str, ...] = ()) -> SelectionReport:
    """Hard constraints filter first; preferences rank only admissible choices.

    Conductor ampacity and fault-level evidence are compulsory. Full disconnection,
    energy, coordination and panel review remain separate M03/whole-board obligations.
    Catalog IDs refer to code, versions refer to exact detached published records.
    """
    schedule = LoadSchedule.model_validate(schedule.model_dump(mode='python'))
    constraints = tuple(FeederConstraint.model_validate(c.model_dump() if isinstance(c, FeederConstraint) else c) for c in constraints)
    locks = tuple(CatalogLock.model_validate(c.model_dump() if isinstance(c, CatalogLock) else c) for c in locks)
    unique_ids((c.feeder_id for c in constraints), 'selection.constraints')
    unique_ids((c.feeder_id for c in locks), 'selection.locks')
    unique_ids((r['id'] for r in catalog), 'selection.catalog')
    feeder_ids = {f.id for f in schedule.feeders}
    for item in (*constraints, *locks):
        require_reference(item.feeder_id, feeder_ids, 'selection.feeder')
    demand = screen_demand(schedule, phases=phases, scenario_id=scenario_id)
    currents = {v.key: v.value for v in demand.intermediate_results}
    by_constraint = {c.feeder_id: c for c in constraints}
    by_lock = {c.feeder_id: c for c in locks}
    preferences = {key: index for index, key in reversed(list(enumerate(preferred_catalog_ids)))}
    reports = []
    rows = sorted((r for r in catalog if r.get('category') == 'MCB'), key=lambda r: r['id'])
    for feeder in sorted(schedule.feeders, key=lambda f: f.id):
        binding = by_constraint.get(feeder.id)
        lock = by_lock.get(feeder.id)
        current = currents.get('feeder:' + _digest(feeder.id))
        role = feeder.phase_assignment.value
        if current is None or role is None:
            # Draft load absence is not zero load. Return structured unresolved.
            from app.services.design_errors import DesignError
            raise DesignError('MISSING_LOAD_DATA', 'Complete load scenario data before constrained selection.')
        poles = 3 if role == 'BALANCED_3P' else 1
        decisions, ranks = [], {}
        for row in rows:
            code, version = row['id'], row.get('component_version_id')
            rejected, unknown = [], []
            if not version:
                unknown.append('COMPONENT_VERSION_MISSING')
            if row.get('poles') != poles:
                rejected.append('POLE_COUNT')
            rating = row.get('current_rating')
            width = row.get('width')
            if type(rating) not in (int, float) or not 0 < rating < float('inf'):
                unknown.append('RATING_MISSING')
            elif rating < current:
                rejected.append('LOAD_CURRENT')
            if type(width) not in (int, float) or not 0 < width < float('inf'):
                unknown.append('GEOMETRY_MISSING')
            if binding is None:
                unknown.append('FEEDER_CONSTRAINT_MISSING')
            elif binding.capacity_a is None:
                unknown.append('CABLE_CAPACITY_MISSING')
            elif type(rating) in (int, float) and rating > binding.capacity_a:
                rejected.append('CABLE_CAPACITY')
            if binding is None or binding.prospective_fault_ka is None:
                unknown.append('FAULT_LEVEL_MISSING')
            try:
                data = BreakerData.model_validate((row.get('specification') or {}).get('db_engineering'))
            except ValidationError:
                data = None
                unknown.append('PRODUCT_EVIDENCE_MISSING')
            if data:
                if not data.available:
                    rejected.append('UNAVAILABLE')
                if binding:
                    if data.voltage_v != binding.applied_voltage_v:
                        rejected.append('VOLTAGE_RATING_BASIS')
                    if data.frequency_hz != binding.frequency_hz:
                        rejected.append('FREQUENCY')
                    if binding.capacity_a is not None and data.i2_a > 1.45*binding.capacity_a:
                        rejected.append('CONVENTIONAL_TRIP')
                    if binding.prospective_fault_ka is not None and data.breaking_ka < binding.prospective_fault_ka:
                        rejected.append('BREAKING_CAPACITY')
            status = 'REJECTED' if rejected else 'UNRESOLVED' if unknown else 'ADMISSIBLE'
            decisions.append(CandidateDecision(catalog_id=code, component_version_id=version,
                status=status, reasons=tuple(rejected + unknown)))
            if status == 'ADMISSIBLE':
                ranks[code] = (preferences.get(code, len(preferences)), rating, width, code)
        admissible = sorted((d for d in decisions if d.status == 'ADMISSIBLE'), key=lambda d: ranks[d.catalog_id])
        chosen = admissible[0] if admissible else None
        status = 'FEASIBLE_SCREEN' if chosen else 'UNRESOLVED' if any(d.status == 'UNRESOLVED' for d in decisions) else 'INFEASIBLE'
        rationale = 'Hard current/pole/voltage/frequency/interruption/availability screens precede preference, rating, width and stable catalog ID.'
        if lock:
            chosen = next((d for d in admissible if d.catalog_id == lock.catalog_id and d.component_version_id == lock.component_version_id), None)
            if chosen:
                status = 'FEASIBLE_SCREEN'
                rationale = 'Exact manual catalog/version lock retained after hard screens.'
            else:
                locked = next((d for d in decisions if d.catalog_id == lock.catalog_id and d.component_version_id == lock.component_version_id), None)
                status = 'UNRESOLVED' if locked is None or locked.status == 'UNRESOLVED' else 'INFEASIBLE'
                rationale = 'Manual lock is unavailable, stale or violates hard constraints; no automatic substitution.'
        reports.append(FeederSelection(feeder_id=feeder.id, component_id='FDR:' + _digest(feeder.id),
            phase_assignment=role, design_current_a=current,
            selected_catalog_id=chosen.catalog_id if chosen else None,
            component_version_id=chosen.component_version_id if chosen else None,
            alternatives=tuple(admissible), rejected=tuple(d for d in decisions if d.status != 'ADMISSIBLE'),
            status=status, locked=lock is not None, rationale=rationale))
    status = 'INFEASIBLE' if any(f.status == 'INFEASIBLE' for f in reports) else 'UNRESOLVED' if not reports or any(f.status == 'UNRESOLVED' for f in reports) else 'FEASIBLE_SCREEN'
    return SelectionReport(catalog_sha256=_digest(sorted(catalog, key=lambda r: r['id'])),
        input_sha256=_digest(dict(schedule=schedule.model_dump(mode='json'), phases=phases, scenario_id=scenario_id,
            constraints=[c.model_dump(mode='json') for c in constraints], locks=[c.model_dump(mode='json') for c in locks],
            preferred_catalog_ids=preferred_catalog_ids)), feeders=tuple(reports), status=status)


def selected_components(report: SelectionReport, catalog: list[dict]) -> list[ComponentRef]:
    """Project choices only against the exact catalog bytes used by selection."""
    from app.services.design_errors import DesignError
    if _digest(sorted(catalog, key=lambda r: r['id'])) != report.catalog_sha256:
        raise DesignError('CATALOG_PIN_MISMATCH', 'Catalog changed since selection.')
    if report.status != 'FEASIBLE_SCREEN':
        raise DesignError('NO_FEASIBLE_COMPONENT', 'Resolve every feeder selection before projecting components.',
                          {'feeders': [{'feeder_id': f.feeder_id, 'status': f.status} for f in report.feeders]})
    by_code = {r['id']: r for r in catalog}
    return [ComponentRef.model_validate({**by_code[f.selected_catalog_id], 'id': f.component_id,
        'catalog_id': f.selected_catalog_id}) for f in report.feeders]
