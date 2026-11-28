"""Synthetic software cases only; no approved thermal method/tolerances exist."""
from copy import deepcopy

import pytest
from pydantic import ValidationError

from app.engineering.thermal_screen import (
    ThermalScreen, ThermalScreenRequest, screen_saved_thermal, screen_thermal,
)
from app.models.cem import CanonicalEngineeringModel
from app.models.pdm import PhysicalDesignModel


@pytest.fixture
def request_data():
    # Fabricated source review exercises the schema; it grants no real approval.
    evidence = dict(id='test-source', kind='TEST', reference='Synthetic test only',
        locator='Test fixture', source_sha256='0'*64, usage_permission_reference='test-only',
        review=dict(reviewer='SYNTHETIC TEST REVIEWER', reviewed_at='2026-11-28T00:00:00Z',
                    decision_reference='synthetic://not-engineering-approval', scope='Software test'))
    return dict(ambient=dict(value=35.0, state='CONFIRMED', evidence_ids=['test-ambient']),
        enclosure=dict(enclosure_id='enc', width_mm=800.0, height_mm=1200.0, depth_mm=300.0,
                       configuration_id='test-cabinet', installation='test-wall', ventilation='test-sealed',
                       evidence_ids=['test-cabinet-source']),
        devices=[dict(component_id='device-1', catalog_id='catalog-1', component_version_id='v1',
            current=dict(value=16.0, state='CONFIRMED', evidence_ids=['test-load']),
            conditions='test-condition', engineering=dict(evidence=[evidence], heat_loss=dict(
                state='REVIEWED', evidence_ids=['test-source'], value=[dict(loss=dict(value=2.5),
                basis='DEVICE', reference_current=dict(value=16.0),
                ambient_temperature=dict(value=35.0), conditions='test-condition')])))] )


def run(data):
    return screen_thermal(ThermalScreenRequest.model_validate(data))


def codes(result):
    return {issue.code for issue in result.unresolved}


def test_exact_catalog_ledger_is_not_temperature_or_compliance(request_data):
    original = deepcopy(request_data)
    result = run(request_data)
    assert result.catalog_loss_subtotal_w == 2.5
    entry, = result.loss_entries
    assert (entry.component_id, entry.catalog_id, entry.component_version_id) == ('device-1', 'catalog-1', 'v1')
    assert (entry.multiplier, entry.evidence_ids) == (1, ('test-source',))
    assert result.status == 'UNRESOLVED' and result.review_status == 'PENDING_QUALIFIED_REVIEW'
    assert {'METHOD_NOT_APPROVED', 'LOSS_BUDGET_INCOMPLETE', 'HEAT_TRANSFER_UNAVAILABLE',
            'TEMPERATURE_LIMITS_UNAVAILABLE'} == codes(result)
    assert result.estimated_internal_temperature_degc is None and result.estimated_rise_k is None
    assert ThermalScreen.model_validate_json(result.model_dump_json()) == result
    assert request_data == original


def test_explicit_per_pole_and_quantity_accounting_and_true_zero(request_data):
    device = request_data['devices'][0]
    device.update(quantity=2, loaded_poles=3)
    device['engineering']['heat_loss']['value'][0]['basis'] = 'PER_POLE'
    assert run(request_data).catalog_loss_subtotal_w == 15.0
    device['engineering']['heat_loss']['value'][0]['loss']['value'] = 0.0
    assert run(request_data).catalog_loss_subtotal_w == 0.0
    assert run(request_data).status == 'UNRESOLVED'


@pytest.mark.parametrize('field,value,code', [
    ('current', dict(value=15.99, state='CONFIRMED', evidence_ids=['load']), 'UNSUPPORTED_LOSS_POINT'),
    ('current', dict(value=16.01, state='CONFIRMED', evidence_ids=['load']), 'UNSUPPORTED_LOSS_POINT'),
    ('current', dict(value=16.0, state='ASSUMED', evidence_ids=['load']), 'UNCONFIRMED_LOAD'),
    ('current', dict(), 'MISSING_LOAD'), ('conditions', None, 'MISSING_LOSS_CONDITIONS'),
    ('conditions', 'other', 'UNSUPPORTED_LOSS_POINT'),
    ('component_version_id', None, 'MISSING_CATALOG_PIN'),
])
def test_missing_or_unmatched_device_data_never_enters_ledger(request_data, field, value, code):
    request_data['devices'][0][field] = value
    result = run(request_data)
    assert code in codes(result) and result.status == 'UNRESOLVED'
    assert result.catalog_loss_subtotal_w is None and not result.loss_entries


@pytest.mark.parametrize('ambient', [None, 34.999999, 35.000001])
def test_ambient_missing_or_outside_exact_catalog_point_is_unresolved(request_data, ambient):
    request_data['ambient'] = dict() if ambient is None else dict(
        value=ambient, state='CONFIRMED', evidence_ids=['ambient'])
    result = run(request_data)
    assert ('MISSING_AMBIENT' if ambient is None else 'UNSUPPORTED_LOSS_POINT') in codes(result)
    assert result.catalog_loss_subtotal_w is None and result.estimated_rise_k is None


def test_unknown_unreviewed_ambiguous_and_assembly_loss_basis(request_data):
    device = request_data['devices'][0]
    device['engineering']['heat_loss']['state'] = 'UNVERIFIED'
    assert 'MISSING_REVIEWED_HEAT_LOSS' in codes(run(request_data))
    device['engineering']['heat_loss']['state'] = 'REVIEWED'
    rating = device['engineering']['heat_loss']['value'][0]
    device['engineering']['heat_loss']['value'].append(deepcopy(rating))
    assert 'UNSUPPORTED_LOSS_POINT' in codes(run(request_data))
    device['engineering']['heat_loss']['value'].pop()
    for basis in ('ASSEMBLY', 'PER_POLE'):
        rating['basis'] = basis
        assert 'UNSUPPORTED_LOSS_BASIS' in codes(run(request_data))


def test_missing_enclosure_and_unsupported_archetype_explained(request_data):
    request_data['archetype'] = 'MCC'
    request_data['enclosure'] = dict(enclosure_id='enc')
    result = run(request_data)
    assert {'UNSUPPORTED_ARCHETYPE', 'MISSING_ENCLOSURE_DATA', 'MISSING_ENCLOSURE_EVIDENCE'} <= codes(result)
    assert result.status == 'UNRESOLVED' and result.estimated_internal_temperature_degc is None


@pytest.mark.parametrize('bad', [float('nan'), float('inf'), -1.0, True, '800'])
def test_rejects_malformed_physical_inputs(request_data, bad):
    request_data['enclosure']['width_mm'] = bad
    with pytest.raises(ValidationError):
        run(request_data)


def test_no_approval_or_temperature_override_and_execution_boundary_revalidation(request_data):
    request_data['approval'] = 'pretend'
    with pytest.raises(ValidationError):
        run(request_data)
    del request_data['approval']
    request = ThermalScreenRequest.model_validate(request_data)
    bad = request.model_copy(update={'ambient': dict(value=float('inf'), state='CONFIRMED', evidence_ids=['x'])})
    with pytest.raises(ValidationError):
        screen_thermal(bad)
    payload = run(request_data).model_dump()
    payload.update(status='PASS', estimated_rise_k=1.0)
    with pytest.raises(ValidationError):
        ThermalScreen.model_validate(payload)


def test_identity_order_hash_and_catalog_changes_are_traceable(request_data):
    second = deepcopy(request_data['devices'][0])
    second['component_id'] = 'device-2'
    request_data['devices'].append(second)
    original = run(request_data)
    request_data['devices'].reverse()
    assert run(request_data) == original
    request_data['devices'][0]['component_version_id'] = 'v2'
    assert run(request_data).input_sha256 != original.input_sha256
    request_data['devices'][0]['component_id'] = request_data['devices'][1]['component_id']
    with pytest.raises(ValueError, match='Duplicate ID'):
        run(request_data)


def test_saved_adapter_explains_absent_data_without_defaulting_or_mutating():
    cem = CanonicalEngineeringModel(project_id='p', panel_id='panel')
    pdm = PhysicalDesignModel(id='pdm', project_id='p', panel_id='panel', enclosure_id='enc',
        enclosure_width=800, enclosure_height=1200, enclosure_depth=300, ip_rating='IP54')
    original = (cem.model_dump(), pdm.model_dump())
    result = screen_saved_thermal(cem, pdm)
    assert {'MISSING_AMBIENT', 'MISSING_DEVICE_INVENTORY', 'MISSING_ENCLOSURE_DATA'} <= codes(result)
    assert result.catalog_loss_subtotal_w is None
    assert (cem.model_dump(), pdm.model_dump()) == original


def test_saved_adapter_reads_explicit_schedule_ambient():
    schedule = dict(environment=dict(ambient_temperature=dict(
        value=41.0, state='CONFIRMED', evidence_ids=['ambient'])),
        evidence=[dict(id='ambient', kind='USER', reference='Synthetic test input')])
    cem = CanonicalEngineeringModel(project_id='p', panel_id='panel', requirements=[
        dict(id='load_schedule', label='Loads', value=schedule)])
    pdm = PhysicalDesignModel(id='pdm', project_id='p', panel_id='panel', enclosure_id='enc',
        enclosure_width=800, enclosure_height=1200, enclosure_depth=300, ip_rating='IP54')
    assert 'MISSING_AMBIENT' not in codes(screen_saved_thermal(cem, pdm))


@pytest.mark.parametrize('quantity', [2, 10**400])
def test_overflow_is_unresolved_without_nonfinite_outputs(request_data, quantity):
    request_data['devices'][0]['engineering']['heat_loss']['value'][0]['loss']['value'] = 1e308
    request_data['devices'][0]['quantity'] = quantity
    result = run(request_data)
    assert 'NONFINITE_LOSS' in codes(result)
    assert result.catalog_loss_subtotal_w is None
