from copy import deepcopy

import pytest

from app.engineering.selection import (
    CatalogLock, FeederConstraint, SelectionReport, select_feeders, selected_components,
)
from app.models.loads import LoadSchedule
from app.services.design_errors import DesignError


def mixed_schedule():
    traced = dict(state='CONFIRMED', evidence_ids=['fixture'])
    feeders = []
    for key, phase, current in [('lighting', 'L1', 10), ('socket', 'L2', 28), ('balanced', 'BALANCED_3P', 35)]:
        feeders.append(dict(id=key, name=key,
            phase_assignment=dict(**traced, value=phase), loads=[dict(id='load-'+key, name=key,
                connected_current=dict(**traced, value=current, unit='A'),
                demand_factor=dict(**traced, value=1, unit='1'), power_factor=dict(**traced, value=1, unit='1'))]))
    return LoadSchedule.model_validate(dict(feeders=feeders, evidence=[dict(id='fixture', kind='USER', reference='Synthetic')],
        environment=dict(ambient_temperature=dict(**traced, value=35, unit='degC'),
            altitude=dict(**traced, value=0, unit='m'), installation_method=dict(**traced, value='Synthetic'))))


def device(code, rating, poles=1, voltage=230):
    return dict(id=code, component_version_id='version-'+code, product_version_id='product-'+code,
        name=code, category='MCB', current_rating=rating, breaking_capacity=999,
        poles=poles, width=18*poles, height=80, depth=60, mounting='DIN_RAIL',
        heat_loss=2, cad_model='fixture', terminals=[dict(id='IN'), dict(id='OUT')],
        specification=dict(db_engineering=dict(device_class='FIXED_CIRCUIT_BREAKER', available=True,
            availability_evidence_id='fixture', voltage_v=voltage, frequency_hz=50,
            i2_a=rating*1.45, breaking_ka=10, evidence_ids=['fixture'])))


def selection_inputs():
    return dict(phases=3, scenario_id='scenario-1',
        constraints=tuple(FeederConstraint(feeder_id=key, cable_id='cable-'+key,
            cable_version='cable-1', capacity_a=capacity, prospective_fault_ka=10,
            applied_voltage_v=voltage, frequency_hz=50, evidence_ids=('fixture',))
            for key, capacity, voltage in [('lighting', 20, 230), ('socket', 40, 230), ('balanced', 50, 400)]),
        catalog=[device('small', 13), device('medium', 32), device('three-pole', 40, 3, 400)])


def test_mixed_load_choices_and_exact_pins_are_deterministic():
    inputs = selection_inputs()
    result = select_feeders(mixed_schedule(), **inputs)
    assert result.status == 'FEASIBLE_SCREEN'
    assert {f.feeder_id: f.selected_catalog_id for f in result.feeders} == {
        'lighting': 'small', 'socket': 'medium', 'balanced': 'three-pole'}
    assert all(f.component_version_id == 'version-'+f.selected_catalog_id for f in result.feeders)
    assert result.review_status == 'PENDING_QUALIFIED_REVIEW'
    assert SelectionReport.model_validate_json(result.model_dump_json()) == result
    assert [c.catalog_id for c in selected_components(result, inputs['catalog'])] == [f.selected_catalog_id for f in result.feeders]
    reordered = deepcopy(inputs)
    reordered['catalog'].reverse()
    assert select_feeders(mixed_schedule(), **reordered) == result


def test_soft_preference_never_overrides_cable_or_pole_constraints():
    result = select_feeders(mixed_schedule(), **selection_inputs(), preferred_catalog_ids=('three-pole', 'medium', 'small'))
    light = next(f for f in result.feeders if f.feeder_id == 'lighting')
    assert light.selected_catalog_id == 'small'
    assert any('CABLE_CAPACITY' in d.reasons for d in light.rejected)
    assert any('POLE_COUNT' in d.reasons for d in light.rejected)


def test_infeasible_lock_is_preserved_without_silent_substitution():
    lock = CatalogLock(feeder_id='lighting', catalog_id='medium', component_version_id='version-medium')
    result = select_feeders(mixed_schedule(), **selection_inputs(), locks=(lock,))
    light = next(f for f in result.feeders if f.feeder_id == 'lighting')
    assert light.status == 'INFEASIBLE' and light.selected_catalog_id is None and light.locked
    assert light.alternatives[0].catalog_id == 'small'
    with pytest.raises(DesignError) as error:
        selected_components(result, selection_inputs()['catalog'])
    assert error.value.code == 'NO_FEASIBLE_COMPONENT'


def test_valid_nonminimal_lock_is_retained_and_stale_version_is_unresolved():
    inputs = selection_inputs()
    inputs['constraints'] = tuple(c.model_copy(update={'capacity_a': 40}) if c.feeder_id == 'lighting' else c for c in inputs['constraints'])
    lock = CatalogLock(feeder_id='lighting', catalog_id='medium', component_version_id='version-medium')
    good = select_feeders(mixed_schedule(), **inputs, locks=(lock,))
    assert next(f for f in good.feeders if f.feeder_id == 'lighting').selected_catalog_id == 'medium'
    stale = select_feeders(mixed_schedule(), **inputs, locks=(lock.model_copy(update={'component_version_id': 'old'}),))
    assert next(f for f in stale.feeders if f.feeder_id == 'lighting').status == 'UNRESOLVED'


@pytest.mark.parametrize('mutation,reason', [
    (lambda i: i['catalog'][0]['specification']['db_engineering'].update(available=False), 'UNAVAILABLE'),
    (lambda i: i['catalog'][0]['specification']['db_engineering'].update(breaking_ka=6), 'BREAKING_CAPACITY'),
    (lambda i: i['catalog'][0]['specification']['db_engineering'].update(i2_a=100), 'CONVENTIONAL_TRIP'),
    (lambda i: i['catalog'][0]['specification']['db_engineering'].update(frequency_hz=60), 'FREQUENCY'),
    (lambda i: i['catalog'][0]['specification']['db_engineering'].update(voltage_v=400), 'VOLTAGE_RATING_BASIS'),
])
def test_hard_catalog_evidence_is_enforced_even_if_legacy_scalar_is_high(mutation, reason):
    inputs = selection_inputs()
    mutation(inputs)
    light = next(f for f in select_feeders(mixed_schedule(), **inputs).feeders if f.feeder_id == 'lighting')
    assert light.status == 'INFEASIBLE'
    assert reason in next(d for d in light.rejected if d.catalog_id == 'small').reasons


@pytest.mark.parametrize('missing', ['capacity_a', 'prospective_fault_ka'])
def test_missing_cable_or_fault_data_never_yields_feasible_selection(missing):
    inputs = selection_inputs()
    inputs['constraints'] = tuple(c.model_copy(update={missing: None}) for c in inputs['constraints'])
    result = select_feeders(mixed_schedule(), **inputs)
    assert result.status == 'UNRESOLVED' and all(f.selected_catalog_id is None for f in result.feeders)


def test_catalog_integrity_and_no_feasible_candidate_have_structured_failure():
    inputs = selection_inputs()
    good = select_feeders(mixed_schedule(), **inputs)
    changed = deepcopy(inputs['catalog'])
    changed[0]['current_rating'] = 14
    with pytest.raises(DesignError, match='Catalog changed'):
        selected_components(good, changed)
    assert select_feeders(mixed_schedule(), **{**inputs, 'catalog': []}).status == 'INFEASIBLE'
    missing = deepcopy(inputs)
    missing['catalog'][0]['specification'] = {}
    assert next(f for f in select_feeders(mixed_schedule(), **missing).feeders if f.feeder_id == 'lighting').status == 'UNRESOLVED'
