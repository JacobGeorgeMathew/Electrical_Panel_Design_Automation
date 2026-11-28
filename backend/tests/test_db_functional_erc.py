from copy import deepcopy

import pytest
from pydantic import ValidationError

from app.engineering.functional import DBFunctionalIntent, build_db_cem
from app.engineering.electrical_rules import check_db_rules
from app.models.cem import ComponentRef, ConnectionRef, NetRef
from app.services.design_errors import DesignError
from app.services.schematic_engine import SchematicEngine


def functional_fixture():
    definitions = [
        ('supply', 'SOURCE', 'TERMINAL', [('SL', 'L1', 'LOAD'), ('SN', 'N', 'LOAD'), ('SPE', 'PE', 'LOAD')]),
        ('main', 'INCOMER', 'MCCB', [('MI', 'L1', 'LINE'), ('MO', 'L1', 'LOAD')]),
        ('bar', 'PHASE_BAR', 'BUSBAR', [('BI', 'L1', 'LINE'), ('BO', 'L1', 'LOAD')]),
        ('neutral', 'NEUTRAL_BAR', 'NEUTRAL_BAR', [('NI', 'N', 'LINE'), ('NO', 'N', 'LOAD')]),
        ('earth', 'PE_BAR', 'EARTH_BAR', [('EI', 'PE', 'LINE'), ('EO', 'PE', 'LOAD')]),
        ('breaker', 'BREAKER', 'MCB', [('QI', 'L1', 'LINE'), ('QO', 'L1', 'LOAD')]),
        ('outlet', 'OUTLET', 'TERMINAL', [('XL', 'L1', 'LINE'), ('XN', 'N', 'LINE'), ('XPE', 'PE', 'LINE')]),
    ]
    components, modules, capacities = [], [], []
    for key, kind, category, ports in definitions:
        components.append(ComponentRef(id=key, catalog_id='catalog-'+key, component_version_id='version-'+key,
            name=key, category=category, current_rating=32, breaking_capacity=10, poles=1,
            width=18, height=80, depth=60, mounting='DIN_RAIL', heat_loss=1, cad_model='fixture',
            terminals=[dict(id=terminal, x=0, y=0, z=0) for terminal, _, _ in ports]))
        modules.append(dict(id=key, kind=kind, component_id=key, component_version_id='version-'+key,
            ports=[dict(terminal_id=terminal, role=role, side=side) for terminal, role, side in ports]))
        capacities.extend(dict(component_id=key, terminal_id=terminal, configuration_id='fixture-single-clamp',
            max_conductors=1, min_section_mm2=1, max_section_mm2=6, material='COPPER', evidence_id='fixture')
            for terminal, _, _ in ports)
    intent = DBFunctionalIntent.model_validate(dict(supply_id='supply-1', phases=1, voltage_v=230,
        modules=modules, feeders=[dict(id='lighting', phase_assignment='L1', breaker_module_id='breaker',
            outlet_module_id='outlet', neutral_required=True)], conductor_material='COPPER', conductor_section_mm2=4,
        conductor_evidence_id='fixture', evidence_ids=['fixture'], capacities=capacities,
        equivalences=[dict(id=key+'-tie', members=[(key, first), (key, second)], evidence_id='fixture')
            for key, first, second in [('bar', 'BI', 'BO'), ('neutral', 'NI', 'NO'), ('earth', 'EI', 'EO')]]))
    return components, intent


def build():
    components, intent = functional_fixture()
    cem, evidence = build_db_cem('P', 'DB-P', components, intent)
    return cem, intent, evidence


def sync(cem):
    cem.connections = [c.model_copy(deep=True) for net in cem.nets for c in net.connections]


def test_supported_db_equivalence_and_protected_paths_are_complete():
    cem, intent, evidence = build()
    result = check_db_rules(cem, intent)
    assert result.status == 'MET', result
    assert result.protected_feeder_ids == ('lighting',)
    assert len(result.checked_connection_ids) == len(cem.connections) == 8
    assert result.review_status == 'PENDING_QUALIFIED_REVIEW'
    assert len(evidence.equivalences) == 3
    assert len(cem.nets) == 5  # Several physical conductors share the bus net.
    for conn in cem.connections:
        assert conn.from_terminal and conn.to_terminal and conn.cross_section_mm2 == 4
        edge = next(e for e in cem.electrical_graph.edges if e.properties['connection_id'] == conn.id)
        assert edge.properties['conductor_id'] == conn.id
    assert 'PANEL_ROOT' not in {c.id for c in cem.components}


def test_terminal_label_rename_does_not_allocate_new_net_or_conductor_ids():
    components, intent = functional_fixture()
    original, _ = build_db_cem('P', 'DB-P', components, intent)
    for c in components:
        c.name = 'Renamed'
    components.reverse()
    renamed, _ = build_db_cem('P', 'DB-P', components, intent)
    assert original.nets == renamed.nets
    assert [c.id for c in original.connections] == [c.id for c in renamed.connections]


@pytest.mark.parametrize('mutation,code', [
    (lambda c: setattr(c.nets[0].connections[0], 'to_terminal', 'absent'), 'UNKNOWN_TERMINAL'),
    (lambda c: c.nets[0].connections.append(c.nets[0].connections[0].model_copy()), 'DUPLICATE_CONNECTION_ID'),
    (lambda c: setattr(next(n for n in c.nets if n.wire_class == 'PE').connections[-1], 'to_terminal', 'XN'), 'PE_BOUNDARY_CONFLICT'),
    (lambda c: setattr(c.nets[0].connections[0], 'cross_section_mm2', 10), 'TERMINAL_CONDUCTOR_MISMATCH'),
])
def test_dangling_phase_boundary_and_capacity_failures(mutation, code):
    cem, intent, _ = build()
    mutation(cem)
    sync(cem)
    result = check_db_rules(cem, intent)
    assert result.status == 'VIOLATED'
    assert code in {i.code for i in result.issues}
    assert all(i.requirement_ids and i.source_ids for i in result.issues)


def test_conductor_count_uses_actual_clamp_occupancy_not_equivalent_bus_group_total():
    cem, intent, _ = build()
    # Two distinct bar clamps are equivalent but each has one physical wire.
    assert check_db_rules(cem, intent).status == 'MET'
    net = next(n for n in cem.nets if n.id == 'NET:BUS:L1')
    branch = next(c for c in net.connections if c.from_component == 'bar')
    branch.from_terminal = 'BI'
    sync(cem)
    result = check_db_rules(cem, intent)
    assert any(i.code == 'TERMINAL_OVERCAPACITY' for i in result.issues)


def test_missing_real_pe_path_fails_even_if_phase_path_is_valid():
    cem, intent, _ = build()
    net = next(n for n in cem.nets if n.wire_class == 'PE')
    net.connections = [c for c in net.connections if c.to_component != 'outlet']
    sync(cem)
    result = check_db_rules(cem, intent)
    assert any(i.code == 'GROUND_PATH_MISSING' and i.status == 'FAIL' for i in result.issues)


def test_bypass_conductor_cannot_be_hidden_by_device_transfer_edge():
    cem, intent, _ = build()
    bypass = ConnectionRef(id='bypass', from_component='breaker', from_terminal='QI',
        to_component='breaker', to_terminal='QO', net_id='bypass-net', cross_section_mm2=4, conductor_material='COPPER')
    cem.nets.append(NetRef(id='bypass-net', name='bypass', voltage_level=230, wire_class='POWER', connections=[bypass]))
    sync(cem)
    result = check_db_rules(cem, intent)
    assert any(i.code == 'PROTECTION_PATH_BYPASS' for i in result.issues)


def test_missing_capacity_or_equivalence_evidence_is_unresolved():
    cem, intent, _ = build()
    assert check_db_rules(cem, intent.model_copy(update={'capacities': ()})).status == 'UNRESOLVED'
    payload = intent.model_dump(mode='json')
    payload['equivalences'][0]['evidence_id'] = None
    unresolved = check_db_rules(cem, DBFunctionalIntent.model_validate(payload))
    assert unresolved.status == 'UNRESOLVED'
    assert 'MISSING_EQUIVALENCE_EVIDENCE' in {i.code for i in unresolved.issues}


def test_pins_and_archetype_cannot_be_silently_inferred():
    components, intent = functional_fixture()
    components[0].component_version_id = 'other-version'
    with pytest.raises(DesignError, match='category/version'):
        build_db_cem('P', 'DB-P', components, intent)
    body = intent.model_dump(mode='json')
    body['feeders'][0]['phase_assignment'] = 'L2'
    with pytest.raises(ValidationError):
        DBFunctionalIntent.model_validate(body)


def test_schematic_projection_keeps_wire_net_and_terminal_identity():
    cem, _, _ = build()
    schematic = SchematicEngine().generate_schematic_data(cem)
    assert {w['conductor_id'] for w in schematic['wires']} == {c.id for c in cem.connections}
    assert {w['net_id'] for w in schematic['wires']} == {n.id for n in cem.nets}
    assert all(w['source_port_id'] and w['target_port_id'] for w in schematic['wires'])


def test_three_phase_balanced_paths_preserve_phase_separation_and_equivalence():
    components, intent = functional_fixture()
    body = intent.model_dump(mode='json')
    body.update(phases=3, voltage_v=400)
    body['feeders'][0]['phase_assignment'] = 'BALANCED_3P'
    for module in body['modules']:
        phase_port = [p for p in module['ports'] if p['role'] == 'L1']
        component = next(c for c in components if c.id == module['component_id'])
        if module['kind'] in {'INCOMER', 'BREAKER'}:
            component.poles = 3
        for role in ('L2', 'L3'):
            for port in phase_port:
                cloned = {**port, 'terminal_id': port['terminal_id']+role, 'role': role}
                module['ports'].append(cloned)
                component.terminals.append(dict(id=cloned['terminal_id'], x=0, y=0, z=0))
                base = next(c for c in body['capacities'] if c['component_id'] == component.id and c['terminal_id'] == port['terminal_id'])
                body['capacities'].append({**base, 'terminal_id': cloned['terminal_id']})
            if module['kind'] == 'PHASE_BAR':
                body['equivalences'].append(dict(id='bar-'+role, members=[('bar', 'BI'+role), ('bar', 'BO'+role)], evidence_id='fixture'))
    intent = DBFunctionalIntent.model_validate(body)
    cem, _ = build_db_cem('P', 'DB-P', components, intent)
    assert check_db_rules(cem, intent).status == 'MET'
    assert len(cem.connections) == 16
    branch = next(c for net in cem.nets for c in net.connections if c.from_component == 'bar' and c.from_terminal == 'BO')
    branch.from_terminal = 'BOL2'
    sync(cem)
    result = check_db_rules(cem, intent)
    assert result.status == 'VIOLATED'
    assert any(i.code == 'PHASE_DOMAIN_CONFLICT' for i in result.issues)


def test_per_conductor_sections_preserve_connection_identity_and_clamp_checks():
    components, intent = functional_fixture()
    original, _ = build_db_cem('P', 'DB-P', components, intent)
    key = original.connections[0].id
    body = intent.model_dump(mode='json')
    body['conductor_overrides'] = [dict(connection_id=key, material='COPPER', section_mm2=10, evidence_id='fixture')]
    edited_intent = DBFunctionalIntent.model_validate(body)
    edited, _ = build_db_cem('P', 'DB-P', components, edited_intent)
    assert {c.id for c in edited.connections} == {c.id for c in original.connections}
    assert check_db_rules(edited, edited_intent).status == 'VIOLATED'
