"""P4-T04 unavailable-method/trace contracts; no engineering approval is inferred."""
from copy import deepcopy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.engineering.methods import (
    METHODS, METHOD_VERSION, CalculationAssessment, assess_db_methods, get_method,
)
from app.engineering.rules import RULES, RULES_VERSION, get_rule
from app.models.loads import LoadSchedule
from app.services.calculation_engine import CalculationEngine
from app.services.design_errors import DesignError


@pytest.fixture
def schedule():
    path = Path(__file__).parents[2] / 'frontend/src/types/fixtures/load-schedule-v1.json'
    return LoadSchedule.model_validate_json(path.read_text())


def assess(schedule, **kwargs):
    return assess_db_methods(schedule, num_feeders=len(schedule.feeders), phases=3, **kwargs)


def test_exact_version_lookup_and_deeply_immutable_metadata():
    assert {key[0] for key in METHODS} == {'M01', 'M02', 'M03', 'M04', 'M05'}
    for key in METHODS:
        method = get_method(*key)
        rule = get_rule(method.rule_id, method.rule_version)
        assert method.status == rule.status == 'PROPOSED'
        assert rule.method_id == method.id and method.source_id == rule.source_id == 'D03'
        with pytest.raises(ValidationError):
            method.status = 'REVIEWED'
        with pytest.raises(ValidationError):
            rule.required_data[0].unit = 'kW'
        for pin in ('latest', 'unknown', '0.0.0'):
            with pytest.raises(DesignError) as error:
                get_method(method.id, pin)
            assert error.value.code == 'METHOD_VERSION_UNAVAILABLE'
            with pytest.raises(DesignError) as error:
                get_rule(rule.id, pin)
            assert error.value.code == 'RULE_VERSION_UNAVAILABLE'
    with pytest.raises(TypeError):
        METHODS['M01', METHOD_VERSION] = None
    with pytest.raises(TypeError):
        RULES['M01.eligibility', RULES_VERSION] = None


def test_complete_inputs_remain_unresolved_without_formulas_or_intermediates(schedule):
    assert not schedule.calculation_errors(len(schedule.feeders), 3)
    result = assess(schedule)
    assert result.status == 'UNRESOLVED'
    for method in result.methods:
        assert method.status == 'UNRESOLVED'
        assert not method.intermediate_results
        assert any(item.code == 'METHOD_NOT_APPROVED' and item.reference_id == 'D03'
                   for item in method.unresolved)
    assert result == assess(schedule)
    assert result == CalculationAssessment.model_validate_json(result.model_dump_json())
    assert CalculationAssessment.model_json_schema()['properties']['status']['const'] == 'UNRESOLVED'


def test_missing_fault_derating_and_length_cannot_pass_any_capability(schedule):
    methods = {m.method_id: m for m in assess(schedule).methods}
    for method_id, missing in (
        ('M02', {'derating_curve', 'short_time_rating', 'fault_duration'}),
        ('M03', {'prospective_fault', 'derating_curve', 'disconnection_curve', 'let_through_energy'}),
        ('M04', {'temperature_factor', 'grouping_factor', 'capacity_table_row', 'fault_energy'}),
        ('M05', {'one_way_route_length', 'operating_resistance', 'project_drop_limit'}),
    ):
        method = methods[method_id]
        assert method.status == 'UNRESOLVED'
        assert missing <= {u.reference_id for u in method.unresolved
                           if u.code == 'DATA_CONTRACT_UNAVAILABLE'}
        rule = get_rule(method.rule_id, method.rule_version)
        assert all(d.unit for d in rule.required_data if d.id in missing - {
            'derating_curve', 'disconnection_curve', 'capacity_table_row',
        })


def test_input_identity_evidence_units_and_hashes_survive_rename_reorder(schedule):
    seed = schedule.model_dump(mode='json')
    second = deepcopy(seed['feeders'][0])
    # Feeder/load namespaces can legally contain the same opaque identity.
    second['id'] = seed['feeders'][0]['loads'][0]['id']
    second['loads'][0]['id'] = 'second-load'
    seed['feeders'].append(second)
    another_load = deepcopy(seed['feeders'][0]['loads'][0])
    another_load['id'] = 'another-load'
    seed['feeders'][0]['loads'].append(another_load)
    schedule = LoadSchedule.model_validate(seed)
    original = assess(schedule)
    modified = schedule.model_dump(mode='json')
    modified['feeders'][0]['name'] = 'New feeder label'
    modified['feeders'][0]['loads'][0]['name'] = 'New load label'
    modified['feeders'].reverse()
    for feeder in modified['feeders']:
        feeder['loads'].reverse()
    modified['evidence'].reverse()
    renamed = assess(LoadSchedule.model_validate(modified))
    assert renamed.inputs == original.inputs
    assert renamed.methods == original.methods
    assert renamed.schedule_sha256 != original.schedule_sha256
    by_id = {t.id: t for t in original.inputs}
    for method in original.methods:
        assert set(method.input_ids) == set(by_id)
    load = schedule.feeders[0].loads[0]
    trace = next(t for t in original.inputs if t.field == 'connected_current' and t.owner_id == load.id)
    assert trace.owner_id == load.id
    assert trace.value == load.connected_current.value
    assert trace.unit == 'A'
    assert trace.evidence_ids == tuple(load.connected_current.evidence_ids)
    changed = schedule.model_dump(mode='json')
    changed['feeders'][0]['loads'][0]['connected_current']['value'] += 1
    changed_result = assess(LoadSchedule.model_validate(changed))
    assert {t.id for t in changed_result.inputs} == set(by_id)
    assert changed_result.input_sha256 != original.input_sha256
    one_phase = assess_db_methods(schedule, num_feeders=len(schedule.feeders), phases=1)
    assert one_phase.schedule_sha256 == original.schedule_sha256
    assert one_phase.input_sha256 != original.input_sha256


@pytest.mark.parametrize('phases', [None, 0, 2, 4, True, '3'])
def test_unsupported_supply_is_explicit_not_na(schedule, phases):
    result = assess_db_methods(schedule, num_feeders=len(schedule.feeders), phases=phases)
    assert all(any(u.code == 'UNSUPPORTED_SUPPLY' for u in m.unresolved) for m in result.methods)


def test_missing_schedule_and_unsupported_archetype_are_explicit():
    result = assess_db_methods(LoadSchedule(), archetype='MCC')
    assert all({'MISSING_LOAD_DATA', 'UNSUPPORTED_ARCHETYPE', 'UNSUPPORTED_SUPPLY'} <=
               {u.code for u in m.unresolved} for m in result.methods)


def test_input_state_is_preserved_not_promoted_to_approval(schedule):
    payload = schedule.model_dump(mode='json')
    current = payload['feeders'][0]['loads'][0]['connected_current']
    for state in ('CONFIRMED', 'ASSUMED', 'DERIVED'):
        current['state'] = state
        result = assess(LoadSchedule.model_validate(payload))
        assert next(t for t in result.inputs if t.field == 'connected_current').state == state
        assert all(m.status == 'UNRESOLVED' for m in result.methods)
    current.update(state='MISSING', value=None)
    result = assess(LoadSchedule.model_validate(payload))
    assert any(u.code == 'MISSING_LOAD_DATA' for u in result.methods[0].unresolved)


@pytest.mark.parametrize('mutation', [
    lambda p: p.update(status='PASS'),
    lambda p: p['methods'][0].update(method_version='latest'),
    lambda p: p['methods'][0].update(rule_version='latest'),
    lambda p: p['methods'][0].update(status='PASS'),
    lambda p: p['methods'][0].update(intermediate_results=[1.0]),
    lambda p: p['methods'][0].update(input_ids=['absent']),
    lambda p: p['inputs'][0].update(evidence_ids=['absent']),
    lambda p: p['inputs'][0].update(value=float('inf')),
    lambda p: p['inputs'][0].update(unit='kW'),
    lambda p: p['inputs'][0].update(unit='A' if p['inputs'][0]['unit'] != 'A' else 'm'),
    lambda p: p['inputs'][0].update(id='invented'),
    lambda p: p['methods'].pop(),
])
def test_report_rejects_false_success_stale_pins_and_broken_references(schedule, mutation):
    payload = assess(schedule).model_dump(mode='json')
    mutation(payload)
    with pytest.raises(ValidationError):
        CalculationAssessment.model_validate(payload)


def test_execution_boundary_revalidates_bypassed_draft_models(schedule):
    forged = schedule.model_copy(deep=True)
    forged.feeders[0].loads[0].connected_current.value = float('nan')
    with pytest.raises(ValidationError):
        assess(forged)


@pytest.mark.parametrize('incomplete', [False, True])
def test_engine_returns_safe_structured_unresolved_diagnostics(schedule, incomplete):
    payload = schedule.model_dump(mode='json')
    if incomplete:
        payload['feeders'][0]['loads'][0]['connected_current'].update(value=None, state='MISSING')
    before = deepcopy(payload)
    with pytest.raises(DesignError) as error:
        CalculationEngine().calculate_db_parameters(dict(load_schedule=payload, num_feeders=len(schedule.feeders), phases=3))
    assert error.value.code == ('MISSING_LOAD_DATA' if incomplete else 'LOAD_METHOD_UNAVAILABLE')
    details = error.value.as_dict()['error']['details']
    assert details['status'] == 'UNRESOLVED' and len(details['methods']) == 5
    assert details['registry_version'] == 'db-methods-proposed-1'
    assert details['trace_count'] == len(assess(schedule).inputs)
    assert all(m['method_version'] == METHOD_VERSION for m in details['methods'])
    assert all(m['rule_version'] == RULES_VERSION for m in details['methods'])
    assert 'inputs' not in details and 'evidence' not in details
    assert all('value' not in u for m in details['methods'] for u in m['unresolved'])
    assert payload == before
