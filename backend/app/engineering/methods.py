"""Versioned, fail-closed assessment of proposed DB calculation capabilities.

No M01–M05 formula is enabled: D03 has no approved methods, values or tolerances.
The report preserves input identity/evidence and explains why no calculation ran.
Legacy numeric CalculationResult records are deliberately not this contract.
"""
import hashlib
import json
from types import MappingProxyType
from typing import Literal

from pydantic import Field, StrictFloat, StrictStr, model_validator

from app.engineering.rules import RULES_VERSION, RegistryRecord, get_rule
from app.models.identity import StableID, require_reference, unique_ids
from app.models.loads import EvidenceState, LoadSchedule
from app.services.design_errors import DesignError

REGISTRY_VERSION = 'db-methods-proposed-1'
METHOD_VERSION = '0.1.0'


class MethodDefinition(RegistryRecord):
    id: StableID
    version: StableID
    status: Literal['PROPOSED'] = 'PROPOSED'
    archetype: Literal['DB'] = 'DB'
    title: str
    source_id: Literal['D03'] = 'D03'
    rule_id: StableID
    rule_version: StableID
    dependencies: tuple[StableID, ...] = ()


METHODS = MappingProxyType({(method_id, METHOD_VERSION): MethodDefinition(
    id=method_id, version=METHOD_VERSION, title=title, rule_id=f'{method_id}.eligibility',
    rule_version=RULES_VERSION, dependencies=dependencies,
) for method_id, title, dependencies in (
    ('M01', 'Per-phase demand', ()),
    ('M02', 'Busbar compatibility', ('M01',)),
    ('M03', 'Protection screening', ('M01', 'M04')),
    ('M04', 'Conductor selection', ('M01',)),
    ('M05', 'Route-based voltage drop', ('M01', 'M04')),
)})


def get_method(method_id: str, version: str) -> MethodDefinition:
    try:
        return METHODS[method_id, version]
    except KeyError as exc:
        raise DesignError('METHOD_VERSION_UNAVAILABLE', 'The requested calculation method version is unavailable.',
                          {'method_id': method_id, 'method_version': version}) from exc


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


class InputTrace(RegistryRecord):
    id: StableID
    scope: Literal['environment', 'feeder', 'load']
    owner_id: StableID
    field: StableID
    value: StrictFloat | StrictStr | None
    unit: Literal['A', '1', 'degC', 'm'] | None
    state: EvidenceState
    evidence_ids: tuple[StableID, ...]

    @model_validator(mode='after')
    def consistent_trace(self):
        if self.id != 'input:' + _digest([self.scope, self.owner_id, self.field]):
            raise ValueError('Trace ID must identify its scope, owner and field.')
        if (self.state == 'MISSING') != (self.value is None):
            raise ValueError('Trace state must match presence of its value.')
        if self.value is not None and not self.evidence_ids:
            raise ValueError('Supplied trace values require evidence IDs.')
        units = {
            ('environment', 'ambient_temperature'): 'degC',
            ('environment', 'altitude'): 'm',
            ('environment', 'installation_method'): None,
            ('feeder', 'phase_assignment'): None,
            ('load', 'connected_current'): 'A',
            ('load', 'demand_factor'): '1',
            ('load', 'power_factor'): '1',
        }
        if (self.scope, self.field) not in units or self.unit != units[self.scope, self.field]:
            raise ValueError('Trace field and unit must agree with the load contract.')
        unique_ids(self.evidence_ids, 'trace.evidence_ids')
        return self


class UnresolvedItem(RegistryRecord):
    code: Literal['METHOD_NOT_APPROVED', 'DATA_CONTRACT_UNAVAILABLE', 'MISSING_LOAD_DATA',
                  'UNSUPPORTED_SUPPLY', 'UNSUPPORTED_ARCHETYPE']
    reference_id: StableID
    message: str


class MethodAssessment(RegistryRecord):
    method_id: StableID
    method_version: StableID
    rule_id: StableID
    rule_version: StableID
    status: Literal['UNRESOLVED'] = 'UNRESOLVED'
    input_ids: tuple[StableID, ...]
    # No numeric intermediate/output can be constructed by an unavailable method.
    intermediate_results: tuple[()] = ()
    unresolved: tuple[UnresolvedItem, ...] = Field(min_length=1)

    @model_validator(mode='after')
    def exact_pins(self):
        method = METHODS.get((self.method_id, self.method_version))
        if method is None:
            raise ValueError('Assessment method pin is unavailable.')
        if (self.rule_id, self.rule_version) != (method.rule_id, method.rule_version):
            raise ValueError('Assessment rule pin differs from the method definition.')
        rule = get_rule(self.rule_id, self.rule_version)
        if rule.method_id != method.id or (self.rule_id, self.rule_version) != (
            method.rule_id, method.rule_version
        ):
            raise ValueError('Assessment method and rule pins must agree.')
        unique_ids(self.input_ids, 'assessment.input_ids')
        if not any(item.code == 'METHOD_NOT_APPROVED' for item in self.unresolved):
            raise ValueError('Proposed methods must retain their approval blocker.')
        return self


class CalculationAssessment(RegistryRecord):
    schema_version: Literal['1.0.0'] = '1.0.0'
    registry_version: Literal['db-methods-proposed-1'] = REGISTRY_VERSION
    rules_version: Literal['db-rules-proposed-1'] = RULES_VERSION
    status: Literal['UNRESOLVED'] = 'UNRESOLVED'
    schedule_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    # Includes the schedule and the supply/count/archetype guard arguments.
    input_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    evidence_ids: tuple[StableID, ...]
    inputs: tuple[InputTrace, ...]
    methods: tuple[MethodAssessment, ...]

    @model_validator(mode='after')
    def references(self):
        evidence = unique_ids(self.evidence_ids, 'assessment.evidence')
        inputs = unique_ids((item.id for item in self.inputs), 'assessment.inputs')
        unique_ids((item.method_id for item in self.methods), 'assessment.methods')
        if {item.method_id for item in self.methods} != {key[0] for key in METHODS}:
            raise ValueError('Every proposed capability must retain its assessment.')
        for item in self.inputs:
            for ref in item.evidence_ids:
                require_reference(ref, evidence, 'assessment.evidence')
        for method in self.methods:
            for ref in method.input_ids:
                require_reference(ref, inputs, 'assessment.inputs')
        return self

    def error_details(self):
        """Bounded public diagnostics; raw workload values remain internal.

        Full input/evidence trace is available from assess_db_methods(), rather
        than placing schedules or unbounded ID lists into public error details.
        """
        return dict(registry_version=self.registry_version, rules_version=self.rules_version,
                    status=self.status, schedule_sha256=self.schedule_sha256,
                    input_sha256=self.input_sha256,
                    trace_count=len(self.inputs), methods=[dict(
                        method_id=m.method_id, method_version=m.method_version,
                        rule_id=m.rule_id, rule_version=m.rule_version, status=m.status,
                        unresolved=[item.model_dump(mode='json') for item in m.unresolved],
                    ) for m in self.methods])


def _trace(scope, owner_id, field, item):
    return InputTrace(id='input:' + _digest([scope, owner_id, field]), scope=scope,
                      owner_id=owner_id, field=field, value=item.value,
                      unit=getattr(item, 'unit', None), state=item.state,
                      evidence_ids=tuple(item.evidence_ids))


def assess_db_methods(schedule: LoadSchedule, *, num_feeders=None, phases=None,
                      archetype='DB') -> CalculationAssessment:
    """Pure capability check. No defaults, numeric formulas, I/O or approval input.

    Values in the current draft schema are traced, not accepted as applicability
    evidence. Required data outside that schema remains explicitly unavailable.
    """
    # Revalidate even model_construct/model_copy payloads at the execution boundary.
    schedule = LoadSchedule.model_validate(schedule.model_dump(mode='python'))
    traces = [_trace('environment', 'environment', key, getattr(schedule.environment, key))
              for key in type(schedule.environment).model_fields]
    for feeder in schedule.feeders:
        traces.append(_trace('feeder', feeder.id, 'phase_assignment', feeder.phase_assignment))
        for load in feeder.loads:
            for key in ('connected_current', 'demand_factor', 'power_factor'):
                traces.append(_trace('load', load.id, key, getattr(load, key)))
    common = []
    errors = schedule.calculation_errors(num_feeders, phases)
    if errors:
        common.append(UnresolvedItem(code='MISSING_LOAD_DATA', reference_id='load_schedule',
                                     message='Correct load schedule completeness and phase/count consistency.'))
    if type(phases) is not int or phases not in (1, 3):
        common.append(UnresolvedItem(code='UNSUPPORTED_SUPPLY', reference_id='phases',
                                     message='An explicit supported supply phase count is required.'))
    if archetype != 'DB':
        common.append(UnresolvedItem(code='UNSUPPORTED_ARCHETYPE', reference_id='archetype',
                                     message='Only the DB archetype is in the proposed method scope.'))
    assessments = []
    for key in METHODS:
        method = get_method(*key)
        rule = get_rule(method.rule_id, method.rule_version)
        unresolved = [UnresolvedItem(code='METHOD_NOT_APPROVED', reference_id='D03',
                                    message='Qualified method, applicability and reference-case approval is absent.')]
        unresolved.extend(common)
        unresolved.extend(UnresolvedItem(code='DATA_CONTRACT_UNAVAILABLE', reference_id=data.id,
                                         message='Required evidence is outside the current load schedule contract.')
                          for data in rule.required_data)
        assessments.append(MethodAssessment(method_id=method.id, method_version=method.version,
            rule_id=rule.id, rule_version=rule.version,
            input_ids=tuple(sorted(t.id for t in traces)), unresolved=tuple(unresolved)))
    payload = schedule.model_dump(mode='json')
    return CalculationAssessment(schedule_sha256=_digest(payload),
        input_sha256=_digest(dict(load_schedule=payload, num_feeders=num_feeders,
                                 phases=phases, archetype=archetype)),
        evidence_ids=tuple(sorted(e.id for e in schedule.evidence)),
        inputs=tuple(sorted(traces, key=lambda t: t.id)), methods=tuple(assessments))


def screen_method(request):
    """Execute a bounded prototype predicate; never grant qualified approval.

    Fault/time/voltage bases must match exactly. No curve interpolation, rating
    extrapolation, table import, current-density rule or display rounding occurs.
    Known failed predicates take precedence over missing-data status.
    """
    import math
    from app.engineering.rules import NUMERIC_INPUTS, get_numeric_method
    from app.engineering.screening_contracts import MethodRequest, MethodScreen, ScreenIssue, ScreenValue

    request = MethodRequest.model_validate(request.model_dump(mode='python') if isinstance(request, MethodRequest) else request)
    get_numeric_method(request.method_id, request.method_version)
    values = {q.key: q for q in request.quantities}
    expected = dict(NUMERIC_INPUTS[request.method_id])
    if request.method_id == 'M05':
        if request.variant == 'COEFFICIENT':
            expected['coefficient_v_a_km'] = 'V/A/km'
        else:
            expected.update(resistance_ohm_km='ohm/km', reactance_ohm_km='ohm/km', power_factor='1')
    issues, results, checks = [], [], []

    def issue(code, key, message):
        issues.append(ScreenIssue(code=code, reference_id=key, message=message))

    for key in sorted(set(values) - set(expected)):
        issue('UNSUPPORTED_INPUT', key, 'This method does not consume this input.')
    for key, unit in expected.items():
        q = values.get(key)
        if q is None:
            issue('MISSING_INPUT', key, 'Required data is missing; no default is used.')
        elif q.unit != unit:
            issue('UNIT_MISMATCH', q.id, f'Expected {unit}.')
        elif q.value < 0 or (key.endswith('factor') and not 0 < q.value <= 1) or (
            key in {'voltage_v', 'supply_voltage_v', 'breaking_voltage_v', 'section_mm2',
                    'reference_capacity_a', 'capacity_a', 'rating_a', 'withstand_duration_s',
                    'rated_voltage_v', 'rated_frequency_hz',
                    'minimum_fault_a', 'curve_fault_a', 'max_trip_time_s', 'power_factor', 'i2_a',
                    'breaking_ka', 'fault_ka', 'withstand_ka', 'fault_duration_s', 'peak_withstand_ka',
                    'cable_withstand_a2s', 'device_frequency_hz', 'protected_poles'} and q.value <= 0
        ) or (key == 'power_factor' and q.value > 1):
            issue('OUTSIDE_DOMAIN', q.id, 'Value is outside the bounded method domain.')
    invalid_keys = {q.key for q in request.quantities if any(i.reference_id == q.id for i in issues)}
    v = {key: q.value for key, q in values.items() if key in expected and key not in invalid_keys}

    def present(*keys):
        return all(key in v for key in keys)

    def result(key, value, unit):
        if not math.isfinite(value):
            issue('NONFINITE_RESULT', key, 'Arithmetic exceeds the finite numeric domain.')
        else:
            results.append(ScreenValue(key=key, value=value, unit=unit))

    def check(key, ok):
        checks.append((key, bool(ok)))

    method, case = request.method_id, request.case
    if method == 'M02':
        if not case.assembly_id or case.assembly_id != case.rating_configuration_id:
            issue('ASSEMBLY_EVIDENCE_MISSING', 'assembly_id', 'Exact installed and rated assembly configuration must match.')
        if present('supply_voltage_v', 'rated_voltage_v'):
            check('voltage_rating', v['supply_voltage_v'] <= v['rated_voltage_v'])
        if present('rated_frequency_hz'):
            check('frequency_basis', v['rated_frequency_hz'] == case.frequency_hz)
        if present('rating_a', 'derating_factor'):
            capacity = v['rating_a'] * v['derating_factor']
            result('corrected_rating_a', capacity, 'A')
            if present('load_a'):
                check('continuous_current', v['load_a'] <= capacity)
        if present('neutral_load_a', 'neutral_rating_a'):
            check('neutral_duty', v['neutral_load_a'] <= v['neutral_rating_a'])
        if present('fault_duration_s', 'withstand_duration_s'):
            if v['fault_duration_s'] != v['withstand_duration_s']:
                issue('FAULT_DURATION_MISMATCH', 'fault_duration_s', 'No busbar withstand-time interpolation is implemented.')
            elif present('fault_ka', 'withstand_ka'):
                check('rms_fault_duty', v['fault_ka'] <= v['withstand_ka'])
        if present('peak_fault_ka', 'peak_withstand_ka'):
            check('peak_fault_duty', v['peak_fault_ka'] <= v['peak_withstand_ka'])
    elif method == 'M03':
        if not all((case.device_id, case.device_version, case.cable_id, case.cable_version)):
            issue('PROTECTION_PRODUCT_PINS_MISSING', 'device_id', 'Exact protective device and cable versions are required.')
        if present('device_frequency_hz'):
            check('frequency_basis', v['device_frequency_hz'] == case.frequency_hz)
        if present('protected_poles'):
            check('protected_poles', v['protected_poles'] == case.phases)
        if present('design_a', 'rating_a', 'capacity_a'):
            check('current_coordination', v['design_a'] <= v['rating_a'] <= v['capacity_a'])
        if present('i2_a', 'capacity_a'):
            result('conventional_trip_limit_a', 1.45*v['capacity_a'], 'A')
            check('conventional_trip', v['i2_a'] <= 1.45*v['capacity_a'])
        if present('supply_voltage_v', 'breaking_voltage_v'):
            if v['supply_voltage_v'] != v['breaking_voltage_v']:
                issue('BREAKING_VOLTAGE_MISMATCH', 'breaking_voltage_v', 'Interruption rating must be evidenced at the applied voltage.')
            elif present('fault_ka', 'breaking_ka'):
                check('interruption', v['fault_ka'] <= v['breaking_ka'])
        if present('minimum_fault_a', 'curve_fault_a'):
            if v['minimum_fault_a'] != v['curve_fault_a']:
                issue('CURVE_FAULT_MISMATCH', 'curve_fault_a', 'Trip time must correspond to the declared minimum fault current.')
            elif present('trip_time_s', 'max_trip_time_s'):
                check('disconnection_time', v['trip_time_s'] <= v['max_trip_time_s'])
        if present('let_through_a2s', 'cable_withstand_a2s'):
            check('fault_energy', v['let_through_a2s'] <= v['cable_withstand_a2s'])
    elif method == 'M04':
        if not all((case.cable_id, case.cable_version, case.table_row_id)):
            issue('CABLE_TABLE_EVIDENCE_MISSING', 'cable_id', 'Exact cable version and applicable capacity-table row are required.')
        if present('reference_capacity_a', 'temperature_factor', 'grouping_factor'):
            capacity = v['reference_capacity_a']*v['temperature_factor']*v['grouping_factor']
            result('corrected_capacity_a', capacity, 'A')
            if present('design_a'):
                check('continuous_current', v['design_a'] <= capacity)
        if present('let_through_a2s', 'cable_withstand_a2s'):
            check('fault_energy', v['let_through_a2s'] <= v['cable_withstand_a2s'])
    elif method == 'M05':
        if not all((case.route_id, case.connection_id, case.cable_id, case.cable_version)):
            issue('ROUTE_CABLE_EVIDENCE_MISSING', 'route_id', 'Stable route/connection and matching cable/version references are required.')
        if present('route_length_mm', 'external_length_m', 'service_length_m'):
            length = v['route_length_mm']/1000 + v['external_length_m'] + v['service_length_m']
            result('one_way_length_m', length, 'm')
            coefficient = v.get('coefficient_v_a_km')
            if coefficient is None and present('resistance_ohm_km', 'reactance_ohm_km', 'power_factor'):
                pf = v['power_factor']
                sin_phi = math.sqrt(max(0.0, 1-pf*pf))
                result('sin_phi', sin_phi, '1')
                coefficient = (2 if case.phases == 1 else math.sqrt(3)) * (
                    v['resistance_ohm_km']*pf + v['reactance_ohm_km']*sin_phi)
            if coefficient is not None:
                result('coefficient_v_a_km', coefficient, 'V/A/km')
                if present('current_a', 'voltage_v', 'upstream_drop_v'):
                    drop = coefficient*v['current_a']*length/1000
                    total = drop + v['upstream_drop_v']
                    percent = total*100/v['voltage_v']
                    result('cable_drop_v', drop, 'V')
                    result('total_drop_v', total, 'V')
                    result('total_drop_pct', percent, '%')
                    if present('limit_pct'):
                        check('voltage_drop', percent <= v['limit_pct'])
    status = 'VIOLATED' if any(not ok for _, ok in checks) else 'UNRESOLVED' if issues else 'MET' if checks else 'CALCULATED'
    sources = {'M02': ('D03',), 'M03': ('S03',), 'M04': ('S04',), 'M05': ('S05',)}
    return MethodScreen(method_id=method, source_ids=sources[method],
        input_sha256=_digest(request.model_dump(mode='json')),
        input_ids=tuple(q.id for q in request.quantities), evidence_ids=request.evidence_ids,
        status=status, intermediate_results=tuple(results), checks=tuple(checks), unresolved=tuple(issues))


def screen_demand(schedule: LoadSchedule, *, phases, scenario_id, reserve=None):
    """Arithmetic per-phase current envelope for one caller-declared scenario.

    Sums RMS magnitudes conservatively; does not claim an exact unbalanced phasor
    solution. Individual demand factors come from schedule evidence, never a
    global factor. Reserve is a separate explicit fraction, not actual demand.
    """
    from app.engineering.screening_contracts import Quantity, MethodScreen, ScreenIssue, ScreenValue
    schedule = LoadSchedule.model_validate(schedule.model_dump(mode='python'))
    traces = assess_db_methods(schedule, num_feeders=len(schedule.feeders), phases=phases)
    issues = [ScreenIssue(code='LOAD_DATA_INCOMPLETE', reference_id='load_schedule', message=error)
              for error in schedule.calculation_errors(len(schedule.feeders), phases)]
    if type(phases) is not int or phases not in (1, 3):
        issues.append(ScreenIssue(code='UNSUPPORTED_SUPPLY', reference_id='phases', message='Only 1P and 3P supplies are supported.'))
    if not isinstance(scenario_id, str) or not scenario_id.strip():
        issues.append(ScreenIssue(code='MISSING_SCENARIO', reference_id='scenario_id', message='Identify the simultaneous operating scenario.'))
    values = []
    if not issues:
        totals = {phase: 0.0 for phase in ('L1', 'L2', 'L3')[:phases]}
        for feeder in sorted(schedule.feeders, key=lambda f: f.id):
            current = sum(load.connected_current.value*load.demand_factor.value for load in feeder.loads)
            assigned = feeder.phase_assignment.value
            roles = tuple(totals) if assigned == 'BALANCED_3P' else (assigned,)
            values.append(ScreenValue(key='feeder:' + _digest(feeder.id), value=current, unit='A'))
            for role in roles:
                totals[role] += current
        values.extend(ScreenValue(key=f'demand_{phase.lower()}_a', value=current, unit='A') for phase, current in totals.items())
        maximum = max(totals.values())
        values.append(ScreenValue(key='maximum_phase_a', value=maximum, unit='A'))
        if reserve is None:
            issues.append(ScreenIssue(code='MISSING_RESERVE', reference_id='reserve_fraction', message='Specify reserve separately, including an evidenced zero if none is intended.'))
        else:
            reserve = Quantity.model_validate(reserve.model_dump(mode='python') if isinstance(reserve, Quantity) else reserve)
            if reserve.unit != '1' or not 0 <= reserve.value <= 1:
                issues.append(ScreenIssue(code='INVALID_RESERVE', reference_id=reserve.id, message='Reserve must be a dimensionless fraction between zero and one.'))
            elif not set(reserve.evidence_ids) <= set(traces.evidence_ids):
                issues.append(ScreenIssue(code='UNKNOWN_RESERVE_EVIDENCE', reference_id=reserve.id, message='Reserve evidence must refer to the supplied schedule evidence registry.'))
            else:
                values.append(ScreenValue(key='reserved_maximum_a', value=maximum*(1+reserve.value), unit='A'))
    return MethodScreen(method_id='M01', source_ids=('S01',),
        input_sha256=_digest(dict(schedule=schedule.model_dump(mode='json'), phases=phases,
                                 scenario_id=scenario_id, reserve=reserve.model_dump(mode='json') if hasattr(reserve, 'model_dump') else reserve)),
        input_ids=tuple(t.id for t in traces.inputs) + ((reserve.id,) if hasattr(reserve, 'id') else ()),
        evidence_ids=traces.evidence_ids, status='UNRESOLVED' if issues else 'CALCULATED',
        intermediate_results=tuple(values), unresolved=tuple(issues))
