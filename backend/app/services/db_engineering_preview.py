"""Read-only prototype engineering preview over detached PostgreSQL catalog rows."""
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.engineering.electrical_rules import ERCReport, check_db_rules
from app.engineering.functional import DBFunctionalIntent, build_db_cem
from app.engineering.methods import screen_demand, screen_method
from app.engineering.rules import RegistryRecord
from app.engineering.screening_contracts import MethodRequest, MethodScreen, Quantity, ScreenIssue
from app.engineering.selection import (
    CatalogLock, FeederConstraint, SelectionReport, select_feeders, selected_components,
)
from app.models.cem import CanonicalEngineeringModel, ComponentRef
from app.models.identity import StableID, unique_ids
from app.models.loads import LoadSchedule
from app.services.design_errors import DesignError


class ScopedMethodRequest(RegistryRecord):
    subject_id: StableID
    request: MethodRequest


class ScopedMethodScreen(RegistryRecord):
    subject_id: StableID
    result: MethodScreen


class ModuleInstance(RegistryRecord):
    component_id: StableID
    catalog_id: StableID
    component_version_id: StableID


class DBEngineeringPreviewRequest(RegistryRecord):
    schema_version: Literal['db-preview-1'] = 'db-preview-1'
    load_schedule: LoadSchedule
    phases: Literal[1, 3]
    scenario_id: StableID
    reserve: Quantity | None = None
    calculations: tuple[ScopedMethodRequest, ...] = Field(default=(), max_length=500)
    constraints: tuple[FeederConstraint, ...] = Field(default=(), max_length=48)
    locks: tuple[CatalogLock, ...] = Field(default=(), max_length=48)
    preferred_catalog_ids: tuple[StableID, ...] = ()
    topology: DBFunctionalIntent | None = None
    module_instances: tuple[ModuleInstance, ...] = Field(default=(), max_length=200)
    include_schematic: bool = False

    @field_validator('phases', mode='before')
    @classmethod
    def strict_phases(cls, value):
        if type(value) is not int:
            raise ValueError('Phase count must be an integer.')
        return value

    @model_validator(mode='after')
    def unique_method_subjects(self):
        keys = [(m.subject_id, m.request.method_id) for m in self.calculations]
        if len(keys) != len(set(keys)):
            raise ValueError('Each method/subject pair must be unique.')
        unique_ids((m.component_id for m in self.module_instances), 'preview.modules')
        feeders = {f.id for f in self.load_schedule.feeders}
        for constraint in self.constraints:
            if constraint.feeder_id not in feeders:
                raise ValueError('Constraint feeder is outside the load schedule.')
        return self


class DBEngineeringPreview(RegistryRecord):
    schema_version: Literal['db-preview-1'] = 'db-preview-1'
    engine_version: Literal['db-prototype-preview-1'] = 'db-prototype-preview-1'
    # Even all enumerated predicates MET cannot resolve the absent human review.
    engineering_status: Literal['UNRESOLVED', 'VIOLATED'] = 'UNRESOLVED'
    review_status: Literal['PENDING_QUALIFIED_REVIEW'] = 'PENDING_QUALIFIED_REVIEW'
    demand: MethodScreen
    calculations: tuple[ScopedMethodScreen, ...]
    selection: SelectionReport | None = None
    cem: CanonicalEngineeringModel | None = None
    erc: ERCReport | None = None
    schematic: dict | None = None
    unresolved: tuple[ScreenIssue, ...]


def run_db_preview(project_id, request: DBEngineeringPreviewRequest, catalog):
    request = DBEngineeringPreviewRequest.model_validate(request.model_dump(mode='python'))
    demand = screen_demand(request.load_schedule, phases=request.phases,
                           scenario_id=request.scenario_id, reserve=request.reserve)
    calculations = tuple(ScopedMethodScreen(subject_id=m.subject_id, result=screen_method(m.request))
                         for m in request.calculations)
    unresolved = [ScreenIssue(code='QUALIFIED_REVIEW_PENDING', reference_id='D03',
                             message='Prototype screening does not establish qualified engineering approval.')]
    missing = {method for method in ('M02', 'M03', 'M04', 'M05') if method not in {m.request.method_id for m in request.calculations}}
    unresolved.extend(ScreenIssue(code='REQUIRED_METHOD_MISSING', reference_id=method,
                                  message='A required engineering capability has no supplied calculation.') for method in sorted(missing))
    scoped = {(m.subject_id, m.request.method_id): m.request for m in request.calculations}
    feeder_ids = {f.id for f in request.load_schedule.feeders}
    for item in request.calculations:
        if (item.request.method_id == 'M02' and item.subject_id != project_id) or (
            item.request.method_id in {'M03', 'M04'} and item.subject_id not in feeder_ids
        ):
            raise DesignError('CALCULATION_SUBJECT_MISMATCH', 'Calculation subject must identify this panel or a declared feeder.')
        if item.request.method_id == 'M02':
            actual = next((v.value for v in demand.intermediate_results if v.key == 'maximum_phase_a'), None)
            load = next((q.value for q in item.request.quantities if q.key == 'load_a'), None)
            if actual is not None and load is not None and load < actual:
                raise DesignError('LOAD_ENVELOPE_MISMATCH', 'Busbar loading understates the calculated phase-current envelope.')
    for feeder in request.load_schedule.feeders:
        for method in ('M03', 'M04'):
            if (feeder.id, method) not in scoped:
                unresolved.append(ScreenIssue(code='FEEDER_METHOD_MISSING', reference_id=feeder.id,
                    message=f'{method} has not been supplied for this feeder.'))
    for constraint in request.constraints:
        m4 = next((m for m in calculations if m.subject_id == constraint.feeder_id and m.result.method_id == 'M04'), None)
        if m4:
            capacity = next((v.value for v in m4.result.intermediate_results if v.key == 'corrected_capacity_a'), None)
            basis = scoped[constraint.feeder_id, 'M04'].case
            if capacity != constraint.capacity_a or (basis.cable_id, basis.cable_version) != (constraint.cable_id, constraint.cable_version):
                raise DesignError('CABLE_CONSTRAINT_MISMATCH', 'Feeder capacity/cable pins differ from the supplied conductor calculation.')
    selection, cem, erc, schematic = None, None, None, None
    if request.load_schedule.calculation_errors(len(request.load_schedule.feeders), request.phases):
        unresolved.append(ScreenIssue(code='LOAD_DATA_INCOMPLETE', reference_id='load_schedule', message='Complete load and environment data before selection.'))
    else:
        selection = select_feeders(request.load_schedule, phases=request.phases, scenario_id=request.scenario_id,
            constraints=request.constraints, catalog=catalog, locks=request.locks,
            preferred_catalog_ids=request.preferred_catalog_ids)
        for feeder in selection.feeders:
            m3 = scoped.get((feeder.feeder_id, 'M03'))
            if m3 and feeder.selected_catalog_id:
                row = next(row for row in catalog if row['id'] == feeder.selected_catalog_id)
                constraint = next(c for c in request.constraints if c.feeder_id == feeder.feeder_id)
                if (m3.case.device_id, m3.case.device_version) != (feeder.selected_catalog_id, feeder.component_version_id) or (
                    m3.case.cable_id, m3.case.cable_version) != (constraint.cable_id, constraint.cable_version):
                    raise DesignError('PROTECTION_PRODUCT_PIN_MISMATCH', 'Protection device/cable pins differ from selection.')
                values = {q.key: q.value for q in m3.quantities}
                expected = dict(design_a=feeder.design_current_a, rating_a=row['current_rating'],
                    capacity_a=constraint.capacity_a, fault_ka=constraint.prospective_fault_ka,
                    supply_voltage_v=constraint.applied_voltage_v,
                    i2_a=row['specification']['db_engineering']['i2_a'],
                    breaking_ka=row['specification']['db_engineering']['breaking_ka'],
                    breaking_voltage_v=row['specification']['db_engineering']['voltage_v'],
                    device_frequency_hz=row['specification']['db_engineering']['frequency_hz'], protected_poles=row['poles'])
                if m3.case.phases != row['poles'] or m3.case.frequency_hz != constraint.frequency_hz:
                    raise DesignError('PROTECTION_CASE_MISMATCH', 'Protection applicability differs from the selected feeder.')
                if any(key in values and values[key] != value for key, value in expected.items()):
                    raise DesignError('PROTECTION_SELECTION_MISMATCH', 'Protection inputs differ from the selected feeder device/load/cable/fault basis.')
    if request.topology:
        if selection is None or selection.status != 'FEASIBLE_SCREEN':
            unresolved.append(ScreenIssue(code='SELECTION_NOT_FEASIBLE', reference_id='topology', message='Topology preview requires feasible feeder choices.'))
        else:
            if request.topology.phases != request.phases:
                raise DesignError('TOPOLOGY_PHASE_MISMATCH', 'Topology and load schedule supply phase counts differ.')
            chosen = {f.feeder_id: f for f in selection.feeders}
            feeders = {f.id: f for f in request.topology.feeders}
            modules = {m.id: m for m in request.topology.modules}
            if set(feeders) != set(chosen) or any(
                feeders[key].phase_assignment != chosen[key].phase_assignment or
                modules[feeders[key].breaker_module_id].component_id != chosen[key].component_id
                for key in chosen
            ):
                raise DesignError('TOPOLOGY_FEEDER_MISMATCH', 'Topology feeder IDs, phases and protective components must match selection.')
            components = selected_components(selection, catalog)
            by_code = {row['id']: row for row in catalog}
            for instance in request.module_instances:
                row = by_code.get(instance.catalog_id)
                if row is None or row.get('component_version_id') != instance.component_version_id:
                    raise DesignError('MODULE_CATALOG_PIN_MISMATCH', 'A module catalog/version pin is unavailable.')
                components.append(ComponentRef.model_validate({**row, 'id': instance.component_id, 'catalog_id': instance.catalog_id}))
            cem, _ = build_db_cem(project_id, 'DB-'+project_id, components, request.topology)
            erc = check_db_rules(cem, request.topology)
            if request.include_schematic and erc.status == 'MET':
                from app.services.schematic_engine import SchematicEngine
                schematic = SchematicEngine().generate_schematic_data(cem)
    else:
        unresolved.append(ScreenIssue(code='TOPOLOGY_NOT_SUPPLIED', reference_id='topology', message='Functional terminal intent and its catalog pins are required for ERC.'))
    violated = any(m.result.status == 'VIOLATED' for m in calculations) or (
        selection is not None and selection.status == 'INFEASIBLE') or (erc is not None and erc.status == 'VIOLATED')
    return DBEngineeringPreview(engineering_status='VIOLATED' if violated else 'UNRESOLVED',
        demand=demand, calculations=calculations, selection=selection,
        cem=cem, erc=erc, schematic=schematic, unresolved=tuple(unresolved))


def preview_for_project(service, project_id, request):
    """One read transaction, closed before all arithmetic, selection and drawing."""
    from app.persistence.repositories import CatalogRepository, ProjectRepository
    with service.db.sessions() as session:
        project = ProjectRepository(session).get(project_id)
        if project['archetype'] != 'DB':
            raise DesignError('UNSUPPORTED_ARCHETYPE', 'Only prototype DB screening is supported.')
        rows = CatalogRepository(session, service.assets).engine_catalog()
    return run_db_preview(project['id'], request, rows)
