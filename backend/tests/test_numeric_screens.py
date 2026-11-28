"""Independent arithmetic and missing/unsupported-data tests; review is pending."""
from copy import deepcopy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.engineering.methods import screen_demand, screen_method
from app.engineering.rules import NUMERIC_INPUTS
from app.engineering.screening_contracts import MethodRequest, MethodScreen, Quantity
from app.models.loads import LoadSchedule


def quantities(method, values):
    units = dict(NUMERIC_INPUTS[method])
    units.update(coefficient_v_a_km='V/A/km', resistance_ohm_km='ohm/km',
                 reactance_ohm_km='ohm/km', power_factor='1')
    return [dict(id=f'input:{key}', key=key, value=value, unit=units[key], evidence_ids=['fixture'])
            for key, value in values.items()]


def request(method, values=None):
    defaults = {
        'M02': dict(load_a=20, rating_a=32, derating_factor=0.8, neutral_load_a=20,
                    supply_voltage_v=400, rated_voltage_v=690, rated_frequency_hz=50,
                    neutral_rating_a=32, fault_ka=10, fault_duration_s=1,
                    withstand_ka=10, withstand_duration_s=1, peak_fault_ka=20, peak_withstand_ka=20),
        'M03': dict(design_a=16, rating_a=20, capacity_a=24, i2_a=29,
                    device_frequency_hz=50, protected_poles=3,
                    fault_ka=10, breaking_ka=10, supply_voltage_v=230, breaking_voltage_v=230,
                    minimum_fault_a=100, curve_fault_a=100, trip_time_s=0.1, max_trip_time_s=0.2,
                    let_through_a2s=10000, cable_withstand_a2s=10000),
        'M04': dict(reference_capacity_a=30, temperature_factor=0.8, grouping_factor=0.9,
                    section_mm2=4, design_a=20, let_through_a2s=10000, cable_withstand_a2s=10000),
        'M05': dict(route_length_mm=50000, external_length_m=0, service_length_m=0,
                    current_a=100, voltage_v=400, upstream_drop_v=10, limit_pct=3.75,
                    coefficient_v_a_km=1),
    }
    return dict(method_id=method, variant='COEFFICIENT' if method == 'M05' else 'RX', case=dict(phases=3, voltage_reference='LL', frequency_hz=50,
        assembly_id='fixture-assembly', rating_configuration_id='fixture-assembly', cable_id='fixture-cable',
        cable_version='fixture-cable-1', table_row_id='fixture-table-row', route_id='route-1', connection_id='wire-1',
        device_id='fixture-device', device_version='fixture-device-1'),
        quantities=quantities(method, defaults[method] if values is None else values), evidence_ids=['fixture'])


@pytest.mark.parametrize('method', ['M02', 'M03', 'M04', 'M05'])
def test_normal_numeric_screens_are_pending_review_and_round_trip(method):
    result = screen_method(request(method))
    assert result.status == 'MET'
    assert result.review_status == 'PENDING_QUALIFIED_REVIEW'
    assert not result.unresolved and all(ok for _, ok in result.checks)
    assert MethodScreen.model_validate_json(result.model_dump_json()) == result
    assert result.method_version == '0.2.0' and result.rule_version == 'db-numeric-screens-1'
    assert result.input_ids and result.evidence_ids == ('fixture',)


def test_external_publisher_voltage_case_is_not_generated_from_our_engine():
    cases = json.loads((Path(__file__).parent/'fixtures/engineering_reference/published-cases.json').read_text())
    case = next(c for c in cases['cases'] if c['id'] == 'publisher-voltage-normal')
    result = screen_method(request('M05'))
    values = {v.key: v.value for v in result.intermediate_results}
    for key in ('cable_drop_v', 'total_drop_v', 'total_drop_pct'):
        assert values[key] == pytest.approx(case['expected'][key], abs=case['absolute_tolerance'])
    assert values['one_way_length_m'] == 50
    assert cases['review']['status'] == 'REVIEW_PENDING'


def test_correction_arithmetic_and_busbar_capacity_without_fixed_margins():
    cable = screen_method(request('M04'))
    assert cable.intermediate_results[0].value == pytest.approx(21.6)
    busbar = screen_method(request('M02'))
    assert busbar.intermediate_results[0].value == 25.6


def test_single_phase_rx_formula_and_balanced_formula_have_distinct_voltage_bases():
    body = request('M05', dict(route_length_mm=50000, external_length_m=0, service_length_m=0,
        current_a=20, voltage_v=230, upstream_drop_v=0, limit_pct=1,
        resistance_ohm_km=1, reactance_ohm_km=0, power_factor=1))
    body['case'].update(phases=1, voltage_reference='LN')
    body['variant'] = 'RX'
    result = screen_method(body)
    assert {v.key: v.value for v in result.intermediate_results}['cable_drop_v'] == 2
    body['case'].update(phases=3, voltage_reference='LL')
    result = screen_method(body)
    assert {v.key: v.value for v in result.intermediate_results}['cable_drop_v'] == pytest.approx(3**0.5)


@pytest.mark.parametrize('method', ['M02', 'M03', 'M04', 'M05'])
def test_each_required_quantity_missing_prevents_positive_complete_screen(method):
    body = request(method)
    for index in range(len(body['quantities'])):
        modified = deepcopy(body)
        missing = modified['quantities'].pop(index)
        result = screen_method(modified)
        assert result.status == 'UNRESOLVED', missing
        assert any(i.code == 'MISSING_INPUT' and i.reference_id == missing['key'] for i in result.unresolved)


@pytest.mark.parametrize('method,key,value', [
    ('M02', 'load_a', 25.600001), ('M02', 'peak_fault_ka', 20.000001),
    ('M02', 'supply_voltage_v', 690.000001), ('M02', 'rated_frequency_hz', 60),
    ('M03', 'fault_ka', 10.000001), ('M03', 'i2_a', 34.800001),
    ('M03', 'device_frequency_hz', 60), ('M03', 'protected_poles', 1),
    ('M03', 'trip_time_s', 0.200001), ('M04', 'design_a', 21.600001),
    ('M04', 'let_through_a2s', 10000.000001), ('M05', 'limit_pct', 3.749999),
])
def test_limits_compare_unrounded_values(method, key, value):
    body = request(method)
    next(q for q in body['quantities'] if q['key'] == key)['value'] = value
    assert screen_method(body).status == 'VIOLATED'


@pytest.mark.parametrize('method,key,value,code', [
    ('M02', 'fault_duration_s', 0.5, 'FAULT_DURATION_MISMATCH'),
    ('M03', 'breaking_voltage_v', 400, 'BREAKING_VOLTAGE_MISMATCH'),
    ('M03', 'curve_fault_a', 150, 'CURVE_FAULT_MISMATCH'),
    ('M04', 'grouping_factor', 1.1, 'OUTSIDE_DOMAIN'),
])
def test_unknown_applicability_never_interpolates(method, key, value, code):
    body = request(method)
    next(q for q in body['quantities'] if q['key'] == key)['value'] = value
    result = screen_method(body)
    assert result.status == 'UNRESOLVED'
    assert any(i.code == code for i in result.unresolved)


@pytest.mark.parametrize('mutation', [
    lambda b: b['quantities'][0].update(value=float('inf')),
    lambda b: b['quantities'][0].update(value=True),
    lambda b: b['quantities'][0].update(value='20'),
    lambda b: b['quantities'][0].update(evidence_ids=['unknown']),
    lambda b: b['quantities'].append(deepcopy(b['quantities'][0])),
    lambda b: b['case'].update(topology='MULTIPLE_SUPPLIES'),
    lambda b: b['case'].update(phases=1),
    lambda b: b['case'].update(phases=True),
    lambda b: b.update(method_version='latest'),
])
def test_finite_inputs_references_and_supported_contracts(mutation):
    body = request('M03')
    mutation(body)
    with pytest.raises(ValidationError):
        MethodRequest.model_validate(body)


def test_demand_scenario_independent_arithmetic_and_separate_reserve():
    evidence = dict(value=1.0, state='CONFIRMED', evidence_ids=['fixture'])
    feeders = []
    for index, (phase, current, factor) in enumerate([('L1', 10, 0.8), ('L2', 15, 0.6), ('BALANCED_3P', 4, 1)]):
        feeders.append(dict(id=f'feeder-{index}', name='Fixture',
            phase_assignment={**evidence, 'value': phase}, loads=[dict(id=f'load-{index}', name='Fixture',
                connected_current={**evidence, 'value': current, 'unit': 'A'},
                demand_factor={**evidence, 'value': factor, 'unit': '1'}, power_factor={**evidence, 'unit': '1'})]))
    schedule = LoadSchedule.model_validate(dict(feeders=feeders, evidence=[dict(id='fixture', kind='USER', reference='Synthetic')],
        environment=dict(ambient_temperature={**evidence, 'value': 35, 'unit': 'degC'},
            altitude={**evidence, 'value': 0, 'unit': 'm'}, installation_method={**evidence, 'value': 'Synthetic'})))
    reserve = Quantity(id='reserve', key='reserve_fraction', value=0.1, unit='1', evidence_ids=('fixture',))
    result = screen_demand(schedule, phases=3, scenario_id='scenario-1', reserve=reserve)
    values = {v.key: v.value for v in result.intermediate_results}
    assert [values[f'demand_l{i}_a'] for i in (1, 2, 3)] == [12, 13, 4]
    assert values['reserved_maximum_a'] == pytest.approx(14.3)
    assert result.status == 'CALCULATED'
    assert screen_demand(schedule, phases=3, scenario_id='scenario-1').status == 'UNRESOLVED'


def test_legacy_missing_data_is_not_labelled_an_engineering_pass():
    from app.services.calculation_engine import CalculationEngine
    results = CalculationEngine().calculate_db_parameters({})
    assert len(results) == 7
    assert all(r.status == 'UNRESOLVED' for r in results if r.type != 'total_capacity')
    assert all('not an engineering sizing or protection pass' in r.notes for r in results)


def test_numeric_registry_pins_source_revisions_and_rejects_latest():
    from app.engineering.rules import get_numeric_method
    from app.services.design_errors import DesignError
    method = get_numeric_method('M03', '0.2.0')
    assert method.status == 'PROTOTYPE_REVIEW_PENDING'
    assert method.source_versions == (('S03', '29756'),)
    with pytest.raises(DesignError):
        get_numeric_method('M03', 'latest')


def test_shared_typescript_request_fixture_matches_numeric_engine():
    fixture = json.loads((Path(__file__).parents[2]/'frontend/src/types/fixtures/db-screening-v1.json').read_text())
    result = screen_method(fixture['request'])
    assert result.status == fixture['expected']['status']
    assert result.review_status == fixture['expected']['review_status']
    assert {v.key: v.value for v in result.intermediate_results}['total_drop_pct'] == fixture['expected']['total_drop_pct']
