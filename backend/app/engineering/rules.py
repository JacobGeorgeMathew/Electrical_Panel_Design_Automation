"""Immutable proposed rule metadata, pinned independently of catalog versions.

D03 approves no engineering predicates. These records enumerate missing evidence;
they do not implement the proposed numeric tests or grant their applicability.
"""
from types import MappingProxyType
from typing import Literal

from pydantic import ConfigDict

from app.models.identity import ContractModel, StableID
from app.services.design_errors import DesignError

RULES_VERSION = 'db-rules-proposed-1'


class RegistryRecord(ContractModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False, frozen=True)


class RequiredData(RegistryRecord):
    id: StableID
    # A declared unit is a requirement, never evidence that a value was supplied.
    unit: str | None = None


class RuleDefinition(RegistryRecord):
    id: StableID
    version: StableID
    method_id: StableID
    status: Literal['PROPOSED'] = 'PROPOSED'
    description: str
    source_id: Literal['D03'] = 'D03'
    required_data: tuple[RequiredData, ...]


def _rule(method_id, description, data):
    return RuleDefinition(id=f'{method_id}.eligibility', version=RULES_VERSION,
                          method_id=method_id, description=description,
                          required_data=tuple(RequiredData(id=key, unit=unit) for key, unit in data))


_RECORDS = (
    _rule('M01', 'Demand requires reviewed scenarios and separate reserve evidence.', (
        ('scenario_basis', None), ('reserve_fraction', '1'),
    )),
    _rule('M02', 'Busbar continuous, neutral and fault duty require exact assembly evidence.', (
        ('assembly_configuration', None), ('continuous_rating', 'A'),
        ('neutral_duty', 'A'), ('voltage_rating', 'V'), ('frequency', 'Hz'),
        ('support_span', 'mm'), ('short_time_rating', 'kA RMS'),
        ('fault_duration', 's'), ('peak_rating', 'kA peak'), ('derating_curve', None),
    )),
    _rule('M03', 'Protection requires current, interruption, disconnection and energy evidence.', (
        ('device_class_and_settings', None), ('design_current', 'A'),
        ('device_rating', 'A'), ('corrected_cable_capacity', 'A'),
        ('conventional_trip_current', 'A'), ('voltage_rating', 'V'), ('frequency', 'Hz'),
        ('prospective_fault', 'kA RMS'), ('interrupting_rating_at_voltage', 'kA RMS'),
        ('earthing_arrangement', None), ('disconnection_curve', None),
        ('fault_duration', 's'), ('let_through_energy', 'A2 s'), ('derating_curve', None),
    )),
    _rule('M04', 'Cable sizing requires adopted tables, corrections, terminations and fault evidence.', (
        ('conductor_configuration', None), ('section', 'mm2'),
        ('reference_capacity', 'A'), ('capacity_table_row', None),
        ('temperature_factor', '1'), ('grouping_factor', '1'),
        ('termination_temperature', 'degC'), ('fault_energy', 'A2 s'),
        ('fault_constant_with_units', None),
    )),
    _rule('M05', 'Voltage drop requires route identity, actual length and matching cable data.', (
        ('route_and_connection_ids', None), ('one_way_route_length', 'mm'),
        ('external_service_allowance', 'm'), ('operating_resistance', 'ohm/km'),
        ('reactance', 'ohm/km'), ('current', 'A'), ('supply_voltage', 'V'),
        ('power_factor', '1'), ('upstream_drop', 'V'), ('project_drop_limit', '%'),
        ('cable_operating_conditions', None),
    )),
)
RULES = MappingProxyType({(rule.id, rule.version): rule for rule in _RECORDS})


def get_rule(rule_id: str, version: str) -> RuleDefinition:
    """Exact lookup only: unknown/stale pins cannot select a newer rule."""
    try:
        return RULES[rule_id, version]
    except KeyError as exc:
        raise DesignError('RULE_VERSION_UNAVAILABLE', 'The requested rule version is unavailable.',
                          {'rule_id': rule_id, 'rule_version': version}) from exc


# Independently versioned executable prototype screens. No catalog tables or
# default factors are copied here; every engineering value must be supplied.
NUMERIC_RULES_VERSION = 'db-numeric-screens-1'
NUMERIC_SOURCES = MappingProxyType({
    'S01': 'https://www.electrical-installation.org/enwiki/Estimation_of_actual_maximum_kVA_demand',
    'S03': 'https://www.electrical-installation.org/enwiki/Practical_values_for_a_protective_scheme',
    'S04': 'https://www.electrical-installation.org/enwiki/General_method_for_cable_sizing',
    'S05': 'https://www.electrical-installation.org/enwiki/Calculation_of_voltage_drop_in_steady_load_conditions',
})
NUMERIC_SOURCE_REVISIONS = MappingProxyType({'S01': '29478', 'S03': '29756', 'S04': '29541', 'S05': '29653', 'D03': 'review-packet-v1-PENDING'})

# Tuple pairs retain units at the rule boundary. A missing value is unresolved.
NUMERIC_INPUTS = MappingProxyType({
    'M02': (('load_a', 'A'), ('rating_a', 'A'), ('derating_factor', '1'),
            ('supply_voltage_v', 'V'), ('rated_voltage_v', 'V'), ('rated_frequency_hz', 'Hz'),
            ('neutral_load_a', 'A'), ('neutral_rating_a', 'A'),
            ('fault_ka', 'kA RMS'), ('fault_duration_s', 's'),
            ('withstand_ka', 'kA RMS'), ('withstand_duration_s', 's'),
            ('peak_fault_ka', 'kA peak'), ('peak_withstand_ka', 'kA peak')),
    'M03': (('design_a', 'A'), ('rating_a', 'A'), ('capacity_a', 'A'), ('i2_a', 'A'),
            ('device_frequency_hz', 'Hz'), ('protected_poles', '1'),
            ('fault_ka', 'kA RMS'), ('breaking_ka', 'kA RMS'),
            ('supply_voltage_v', 'V'), ('breaking_voltage_v', 'V'),
            ('minimum_fault_a', 'A'), ('curve_fault_a', 'A'),
            ('trip_time_s', 's'), ('max_trip_time_s', 's'),
            ('let_through_a2s', 'A2 s'), ('cable_withstand_a2s', 'A2 s')),
    'M04': (('reference_capacity_a', 'A'), ('temperature_factor', '1'),
            ('grouping_factor', '1'), ('section_mm2', 'mm2'), ('design_a', 'A'),
            ('let_through_a2s', 'A2 s'), ('cable_withstand_a2s', 'A2 s')),
    'M05': (('route_length_mm', 'mm'), ('external_length_m', 'm'), ('service_length_m', 'm'),
            ('current_a', 'A'), ('voltage_v', 'V'), ('upstream_drop_v', 'V'), ('limit_pct', '%')),
})


class NumericMethodDefinition(RegistryRecord):
    id: StableID
    version: Literal['0.2.0'] = '0.2.0'
    status: Literal['PROTOTYPE_REVIEW_PENDING'] = 'PROTOTYPE_REVIEW_PENDING'
    rule_version: Literal['db-numeric-screens-1'] = NUMERIC_RULES_VERSION
    source_versions: tuple[tuple[StableID, StableID], ...]
    required_quantities: tuple[tuple[StableID, str], ...]
    applicability: str


NUMERIC_METHODS = MappingProxyType({(key, '0.2.0'): NumericMethodDefinition(
    id=key, source_versions=tuple((source, NUMERIC_SOURCE_REVISIONS[source]) for source in sources),
    required_quantities=NUMERIC_INPUTS.get(key, ()),
    applicability='Single-supply radial DB; sinusoidal steady-state; supplied exact product/table/route evidence; no extrapolation or certification.',
) for key, sources in (('M01', ('S01',)), ('M02', ('D03',)), ('M03', ('S03',)), ('M04', ('S04',)), ('M05', ('S05',)))})


def get_numeric_method(method_id, version):
    try:
        return NUMERIC_METHODS[method_id, version]
    except KeyError as exc:
        raise DesignError('METHOD_VERSION_UNAVAILABLE', 'The requested numeric screen version is unavailable.') from exc
