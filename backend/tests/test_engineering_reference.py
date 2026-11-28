"""Integrity/arithmetic of review inputs, not approval or production-method tests."""
import json
import math
from pathlib import Path

import pytest

ROOT = Path(__file__).parent / 'fixtures/engineering_reference'


def read(name):
    return json.loads((ROOT / name).read_text())


def test_reference_origins_ids_and_review_are_explicit():
    sources = read('sources.json')
    ids = {s['id'] for s in sources['sources']}
    assert len(ids) == len(sources['sources'])
    for name in ('published-cases.json', 'worked-cases.json'):
        payload = read(name)
        assert payload['review']['status'] == 'REVIEW_PENDING'
        assert all(payload['review'][key] is None for key in ('reviewer', 'reviewed_at', 'decision', 'signature'))
        cases = payload['cases']
        assert len({c['id'] for c in cases}) == len(cases)
        assert {'normal', 'boundary', 'infeasible'} <= {c['kind'] for c in cases}
        assert all(set(c['source_ids']) <= ids and c['source_ids'] for c in cases)


def test_publisher_worked_values_by_separate_arithmetic():
    cases = {c['id']: c for c in read('published-cases.json')['cases']}
    voltage = cases['publisher-voltage-normal']
    inputs, expected = voltage['inputs'], voltage['expected']
    # Publisher coefficient method, not the implementation's fixed R/length.
    cable = inputs['coefficient_v_per_a_km'] * inputs['current_a'] * inputs['length_m'] / 1000
    assert cable == expected['cable_drop_v']
    assert cable + inputs['upstream_drop_v'] == expected['total_drop_v']
    assert expected['total_drop_v'] * 100 / inputs['voltage_v'] == expected['total_drop_pct']
    current = cases['publisher-current-normal']
    i = current['inputs']
    assert 1000*i['active_power_kw']/(math.sqrt(3)*i['line_voltage_v']*i['power_factor']) == pytest.approx(
        current['expected']['current_a'], abs=current['absolute_tolerance'])
    thermal = cases['publisher-passive-thermal']
    t = thermal['inputs']
    rise = t['loss_w']/(t['effective_area_m2']*t['k_w_per_m2_k'])
    assert rise == pytest.approx(thermal['expected']['rise_k'], abs=thermal['absolute_tolerance'])
    assert rise+t['ambient_degc'] > t['desired_max_internal_degc']


@pytest.mark.parametrize('case', read('worked-cases.json')['cases'], ids=lambda c: c['id'])
def test_synthetic_worksheet_arithmetic_without_application_imports(case):
    p, t = case['protection_conductor'], case['thermal']
    capacity = p['reference_capacity_a']*p['temperature_factor']*p['group_factor']
    assert capacity == pytest.approx(p['expected_capacity_a'], abs=case['absolute_tolerance'])
    current_ok = p['design_a'] <= p['device_a'] <= capacity and p['device_i2_a'] <= 1.45*capacity
    assert current_ok == p['expected_current_screen']
    assert (p['fault_ka'] <= p['interrupting_ka']) == p['expected_interrupting_screen']
    loss = sum(t['device_losses_w'])+t['conductor_loss_w']
    rise = loss/(t['effective_area_m2']*t['k_w_per_m2_k'])
    assert loss == t['expected_total_w']
    assert rise == pytest.approx(t['expected_rise_k'], abs=case['absolute_tolerance'])
    assert rise+t['ambient_degc'] == pytest.approx(t['expected_internal_degc'], abs=case['absolute_tolerance'])
    assert (rise+t['ambient_degc'] <= t['limit_degc']) == t['expected_screen']
    if 'demand' in case:
        d = case['demand']
        currents = [0.0, 0.0, 0.0]
        for load in d['loads']:
            for index, phase in enumerate(('L1', 'L2', 'L3')):
                if load['phase'] in (phase, 'BALANCED_3P'):
                    currents[index] += load['current_a']*load['demand_factor']
        assert currents == d['expected_phase_a']
        assert max(currents)*(1+d['reserve_fraction']) == pytest.approx(d['expected_reserved_max_a'])
    assert case['whole_panel_status'] == 'UNRESOLVED'
