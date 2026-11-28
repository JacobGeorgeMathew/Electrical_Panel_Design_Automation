"""Explicit radial DB functional intent projected to CEM conductors and nets."""
from collections import defaultdict
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.engineering.methods import _digest
from app.engineering.rules import RegistryRecord
from app.models.cem import CanonicalEngineeringModel, ConnectionRef, NetRef, ComponentRef, CEMState, FunctionalModule
from app.models.electrical_graph import ElectricalGraphModel, ElectricalNode, ElectricalEdge
from app.models.identity import StableID, unique_ids, require_reference
from app.models.electrical_topology import ElectricalTopologyEvidence, TerminalDomainEvidence, PermanentGroupEvidence
from app.services.design_errors import DesignError

Role = Literal['L1', 'L2', 'L3', 'N', 'PE']


class ModulePort(RegistryRecord):
    terminal_id: StableID
    role: Role
    side: Literal['LINE', 'LOAD']
    circuit_id: StableID | None = None


class DBModule(RegistryRecord):
    id: StableID
    kind: Literal['SOURCE', 'INCOMER', 'PHASE_BAR', 'NEUTRAL_BAR', 'PE_BAR', 'BREAKER', 'OUTLET', 'SPD']
    component_id: StableID
    component_version_id: StableID
    ports: tuple[ModulePort, ...]

    @model_validator(mode='after')
    def unique_ports(self):
        unique_ids((p.terminal_id for p in self.ports), 'module.terminals')
        keys = [(p.role, p.side, p.circuit_id) for p in self.ports]
        if len(set(keys)) != len(keys):
            raise ValueError('Module role/side/circuit ports must be unique.')
        return self


class FeederIntent(RegistryRecord):
    id: StableID
    phase_assignment: Literal['L1', 'L2', 'L3', 'BALANCED_3P']
    breaker_module_id: StableID
    outlet_module_id: StableID
    neutral_required: bool = Field(strict=True)


class TerminalCapacity(RegistryRecord):
    component_id: StableID
    terminal_id: StableID
    configuration_id: StableID
    max_conductors: int = Field(ge=1, strict=True)
    min_section_mm2: float = Field(gt=0, strict=True)
    max_section_mm2: float = Field(gt=0, strict=True)
    material: Literal['COPPER', 'ALUMINIUM']
    evidence_id: StableID

    @model_validator(mode='after')
    def section_range(self):
        if self.max_section_mm2 < self.min_section_mm2:
            raise ValueError('Terminal section range is reversed.')
        return self


class ConductorAssignment(RegistryRecord):
    connection_id: StableID
    material: Literal['COPPER', 'ALUMINIUM']
    section_mm2: float = Field(gt=0, strict=True)
    evidence_id: StableID


class DBFunctionalIntent(RegistryRecord):
    schema_version: Literal['db-functional-1'] = 'db-functional-1'
    supply_id: StableID
    phases: Literal[1, 3]
    voltage_v: float = Field(gt=0, strict=True)
    modules: tuple[DBModule, ...]
    feeders: tuple[FeederIntent, ...] = Field(min_length=1)
    # Explicit installed permanent ties only. Breaker transfer paths are separate.
    equivalences: tuple[PermanentGroupEvidence, ...] = ()
    capacities: tuple[TerminalCapacity, ...] = ()
    conductor_material: Literal['COPPER', 'ALUMINIUM']
    conductor_section_mm2: float = Field(gt=0, strict=True)
    conductor_evidence_id: StableID
    conductor_overrides: tuple[ConductorAssignment, ...] = ()
    evidence_ids: tuple[StableID, ...] = Field(min_length=1)

    @field_validator('phases', mode='before')
    @classmethod
    def strict_phases(cls, value):
        if type(value) is not int:
            raise ValueError('Phase count must be an integer.')
        return value

    @model_validator(mode='after')
    def references(self):
        ids = unique_ids((m.id for m in self.modules), 'functional.modules')
        unique_ids((m.component_id for m in self.modules), 'functional.components')
        unique_ids((f.id for f in self.feeders), 'functional.feeders')
        unique_ids((e.id for e in self.equivalences), 'functional.equivalences')
        evidence = unique_ids(self.evidence_ids, 'functional.evidence')
        for f in self.feeders:
            require_reference(f.breaker_module_id, ids, 'functional.breaker')
            require_reference(f.outlet_module_id, ids, 'functional.outlet')
            if self.phases == 1 and f.phase_assignment != 'L1':
                raise ValueError('Single-phase DB feeders must use L1.')
            if f.phase_assignment != 'BALANCED_3P' and not f.neutral_required:
                raise ValueError('The supported single-phase LN feeder requires neutral continuity.')
        for kind in ('SOURCE', 'INCOMER', 'PHASE_BAR', 'NEUTRAL_BAR', 'PE_BAR'):
            if sum(m.kind == kind for m in self.modules) != 1:
                raise ValueError(f'Exactly one {kind} functional module is required.')
        if sum(m.kind == 'SPD' for m in self.modules) > 1:
            raise ValueError('At most one SPD module is supported.')
        unique_ids((c.connection_id for c in self.conductor_overrides), 'functional.conductors')
        for ref in [self.conductor_evidence_id, *(c.evidence_id for c in self.capacities),
                    *(c.evidence_id for c in self.conductor_overrides),
                    *(e.evidence_id for e in self.equivalences if e.evidence_id)]:
            require_reference(ref, evidence, 'functional.evidence')
        keys = [(c.component_id, c.terminal_id) for c in self.capacities]
        if len(set(keys)) != len(keys):
            raise ValueError('Terminal capacities must be unique.')
        if len({f.breaker_module_id for f in self.feeders}) != len(self.feeders) or len({f.outlet_module_id for f in self.feeders}) != len(self.feeders):
            raise ValueError('Each feeder needs its own breaker and outlet module.')
        if {m.id for m in self.modules if m.kind == 'BREAKER'} != {f.breaker_module_id for f in self.feeders} or (
            {m.id for m in self.modules if m.kind == 'OUTLET'} != {f.outlet_module_id for f in self.feeders}
        ):
            raise ValueError('Every breaker and outlet module must belong to a declared feeder.')
        return self


def build_db_cem(project_id: str, panel_id: str, components: list[ComponentRef], intent: DBFunctionalIntent):
    """No terminal-name, index, voltage or schematic inference creates a wire."""
    intent = DBFunctionalIntent.model_validate(intent.model_dump(mode='python'))
    components = sorted((ComponentRef.model_validate(c.model_dump(mode='python')) for c in components), key=lambda c: c.id)
    unique_ids((c.id for c in components), 'functional.component_ids')
    by_component = {c.id: c for c in components}
    by_module = {m.id: m for m in intent.modules}
    if set(by_component) != {m.component_id for m in intent.modules} or 'PANEL_ROOT' in by_component:
        raise DesignError('FUNCTIONAL_COMPONENT_MISMATCH', 'Functional modules must identify actual components, including the supply interface.')
    categories = {'INCOMER': {'MCCB', 'MCB'}, 'PHASE_BAR': {'BUSBAR'}, 'NEUTRAL_BAR': {'NEUTRAL_BAR'},
                  'PE_BAR': {'EARTH_BAR'}, 'BREAKER': {'MCB'}, 'OUTLET': {'TERMINAL'},
                  'SOURCE': {'TERMINAL', 'INLET'}, 'SPD': {'SPD'}}
    domains = []
    for module in intent.modules:
        component = by_component[module.component_id]
        if component.component_version_id != module.component_version_id or component.category not in categories[module.kind]:
            raise DesignError('FUNCTIONAL_PIN_MISMATCH', 'Module category/version differs from its supplied component.', {'module_id': module.id})
        terminals = unique_ids((t['id'] for t in component.terminals), 'functional.terminals')
        for port in module.ports:
            if port.terminal_id not in terminals:
                raise DesignError('FUNCTIONAL_TERMINAL_MISSING', 'Module references an absent catalog terminal.', {'module_id': module.id, 'terminal_id': port.terminal_id})
            domains.append(TerminalDomainEvidence(component_id=module.component_id, terminal_id=port.terminal_id,
                supply_id=intent.supply_id, role=port.role))

    def one(kind):
        return next(m for m in intent.modules if m.kind == kind)

    def port(module, role, side, circuit=None):
        candidates = [p for p in module.ports if p.role == role and p.side == side and p.circuit_id == circuit]
        if not candidates and circuit is not None:
            candidates = [p for p in module.ports if p.role == role and p.side == side and p.circuit_id is None]
        if len(candidates) != 1:
            raise DesignError('FUNCTIONAL_PORT_UNAVAILABLE', 'A functional module lacks an unambiguous role/side/circuit port.',
                              {'module_id': module.id, 'role': role, 'side': side})
        return candidates[0]

    source, incomer, bar, neutral, earth = [one(k) for k in ('SOURCE', 'INCOMER', 'PHASE_BAR', 'NEUTRAL_BAR', 'PE_BAR')]
    if by_component[incomer.component_id].poles != intent.phases:
        raise DesignError('FUNCTIONAL_PHASE_MISMATCH', 'Incomer pole count differs from the supply phase count.')
    grouped, edges = defaultdict(list), []
    overrides = {c.connection_id: c for c in intent.conductor_overrides}
    phase_roles = ('L1',) if intent.phases == 1 else ('L1', 'L2', 'L3')

    def connect(key, net_id, a, a_port, b, b_port, role):
        identity = 'CON:' + _digest([key, role])
        assignment = overrides.get(identity)
        conductor = ConnectionRef(id=identity, from_component=a.component_id, from_terminal=a_port.terminal_id,
            to_component=b.component_id, to_terminal=b_port.terminal_id, net_id=net_id,
            wire_class='NEUTRAL' if role == 'N' else 'PE' if role == 'PE' else 'POWER',
            conductor_material=assignment.material if assignment else intent.conductor_material,
            cross_section_mm2=assignment.section_mm2 if assignment else intent.conductor_section_mm2)
        grouped[net_id].append(conductor)
        edges.append(ElectricalEdge(source=a.component_id, target=b.component_id, relation='FEEDS',
            wire_class=conductor.wire_class, properties=dict(connection_id=identity, conductor_id=identity,
                net_ids=[net_id], from_terminal=a_port.terminal_id, to_terminal=b_port.terminal_id, role=role)))

    for role in phase_roles:
        connect('supply', f'NET:SUPPLY:{role}', source, port(source, role, 'LOAD'), incomer, port(incomer, role, 'LINE'), role)
        connect('main', f'NET:BUS:{role}', incomer, port(incomer, role, 'LOAD'), bar, port(bar, role, 'LINE'), role)
    for role, distribution in [('N', neutral), ('PE', earth)]:
        connect('supply:'+role, f'NET:BUS:{role}', source, port(source, role, 'LOAD'), distribution, port(distribution, role, 'LINE'), role)
    for feeder in sorted(intent.feeders, key=lambda f: f.id):
        breaker, outlet = by_module[feeder.breaker_module_id], by_module[feeder.outlet_module_id]
        if breaker.kind != 'BREAKER' or outlet.kind != 'OUTLET':
            raise DesignError('FUNCTIONAL_MODULE_KIND', 'Feeder intent requires breaker and outlet modules.')
        roles = phase_roles if feeder.phase_assignment == 'BALANCED_3P' else (feeder.phase_assignment,)
        if by_component[breaker.component_id].poles != len(roles):
            raise DesignError('FUNCTIONAL_PHASE_MISMATCH', 'Feeder phase intent and breaker pole count differ.')
        for role in roles:
            connect('feeder-in:'+feeder.id, f'NET:BUS:{role}', bar, port(bar, role, 'LOAD', feeder.id), breaker, port(breaker, role, 'LINE'), role)
            connect('feeder-out:'+feeder.id, 'NET:FDR:'+_digest([feeder.id, role]), breaker, port(breaker, role, 'LOAD'), outlet, port(outlet, role, 'LINE'), role)
        for role, distribution in [('PE', earth), *([('N', neutral)] if feeder.neutral_required else [])]:
            connect('feeder:'+feeder.id+':'+role, f'NET:BUS:{role}', distribution, port(distribution, role, 'LOAD', feeder.id), outlet, port(outlet, role, 'LINE'), role)
    for spd in (m for m in intent.modules if m.kind == 'SPD'):
        for role, distribution in [(r, bar) for r in phase_roles] + [('N', neutral), ('PE', earth)]:
            connect('spd:'+spd.id, f'NET:BUS:{role}', distribution, port(distribution, role, 'LOAD', spd.id), spd, port(spd, role, 'LINE'), role)
    phase_voltage = intent.voltage_v if intent.phases == 1 else intent.voltage_v/(3**0.5)
    nets = [NetRef(id=key, name=key, voltage_level=0 if cons[0].wire_class in {'NEUTRAL', 'PE'} else phase_voltage,
                  wire_class=cons[0].wire_class, connections=cons) for key, cons in sorted(grouped.items())]
    cem = CanonicalEngineeringModel(project_id=project_id, panel_id=panel_id, state=CEMState.COMPONENTS_SELECTED,
        components=components, nets=nets, connections=[c for n in nets for c in n.connections],
        modules=[FunctionalModule(id=m.id, name=m.kind, category=by_component[m.component_id].category,
                 assigned_component_id=m.component_id) for m in sorted(intent.modules, key=lambda m: m.id)],
        electrical_graph=ElectricalGraphModel(project_id=project_id,
            nodes=[ElectricalNode(id=c.id, name=c.name, type=c.category, category=c.category) for c in components], edges=edges))
    if set(overrides) - {c.id for c in cem.connections}:
        raise DesignError('CONDUCTOR_REFERENCE_MISSING', 'A conductor assignment references an absent connection.')
    evidence = ElectricalTopologyEvidence(domains=domains, equivalences=[e.model_copy(deep=True) for e in intent.equivalences])
    return cem, evidence
