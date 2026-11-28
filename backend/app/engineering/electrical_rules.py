"""DB ERC: grounded/phase continuity, clamp occupancy and protection-path checks.

Permanent copper groups and device transfer paths are different edge sets.
This checker never merges phase and neutral, or treats PE as a breaker path.
"""
from collections import Counter, defaultdict
from typing import Literal

import networkx as nx

from app.engineering.functional import DBFunctionalIntent
from app.engineering.methods import _digest
from app.engineering.rules import RegistryRecord
from app.models.cem import CanonicalEngineeringModel
from app.services.electrical_consistency import (
    ElectricalDomain, TerminalEquivalence, project_legacy_connectivity,
)


class ERCIssue(RegistryRecord):
    code: str
    status: Literal['FAIL', 'UNRESOLVED']
    object_ids: tuple[str, ...]
    source_ids: tuple[str, ...] = ('D02',)
    requirement_ids: tuple[str, ...]
    message: str


class ERCReport(RegistryRecord):
    algorithm_version: Literal['db-erc-1'] = 'db-erc-1'
    rule_version: Literal['db-terminal-path-rules-1'] = 'db-terminal-path-rules-1'
    input_sha256: str
    status: Literal['MET', 'VIOLATED', 'UNRESOLVED']
    review_status: Literal['PENDING_QUALIFIED_REVIEW'] = 'PENDING_QUALIFIED_REVIEW'
    issues: tuple[ERCIssue, ...]
    checked_connection_ids: tuple[str, ...]
    # These are topological checks; full trip/energy/disconnection uses M03.
    protected_feeder_ids: tuple[str, ...]


def check_db_rules(cem: CanonicalEngineeringModel, intent: DBFunctionalIntent) -> ERCReport:
    cem = CanonicalEngineeringModel.model_validate(cem.model_dump(mode='python'))
    intent = DBFunctionalIntent.model_validate(intent.model_dump(mode='python'))
    domains = {(m.component_id, p.terminal_id): ElectricalDomain(supply_id=intent.supply_id, role=p.role)
               for m in intent.modules for p in m.ports}
    equivalences = tuple(TerminalEquivalence(id=e.id, members=tuple(e.members), evidence_id=e.evidence_id)
                         for e in intent.equivalences)
    projection = project_legacy_connectivity(cem, domains=domains, equivalences=equivalences)
    issues = [ERCIssue(code=i.code, status=i.status, object_ids=i.subject,
              requirement_ids=('terminal_identity', 'phase_assignment', 'permanent_group_evidence'), message=i.message)
              for i in projection.issues]

    def issue(code, ids, requirements, message, status='FAIL', sources=('D02',)):
        issues.append(ERCIssue(code=code, status=status, object_ids=tuple(ids),
            requirement_ids=tuple(requirements), source_ids=sources, message=message))

    by_component = {c.id: c for c in cem.components}
    by_module = {m.id: m for m in intent.modules}
    terminals = {(c.id, t['id']) for c in cem.components for t in c.terminals}
    for module in intent.modules:
        component = by_component.get(module.component_id)
        if not component or component.component_version_id != module.component_version_id:
            issue('MODULE_PIN_MISMATCH', (module.id,), ('catalog_version',), 'Module component/version differs from CEM.')
        for port in module.ports:
            if (module.component_id, port.terminal_id) not in terminals:
                issue('MODULE_TERMINAL_MISSING', (module.id, port.terminal_id), ('terminal_identity',), 'Module terminal is missing.')
    physical = nx.Graph()
    physical.add_nodes_from(terminals)
    incident = defaultdict(list)
    for connection in cem.connections:
        a, b = (connection.from_component, connection.from_terminal), (connection.to_component, connection.to_terminal)
        if a in terminals and b in terminals:
            physical.add_edge(a, b)
            incident[a].append(connection)
            incident[b].append(connection)
    for e in equivalences:
        if e.evidence_id and all(key in terminals for key in e.members):
            for key in e.members[1:]:
                physical.add_edge(e.members[0], key)
    capabilities = {(c.component_id, c.terminal_id): c for c in intent.capacities}
    for key in capabilities.keys() - terminals:
        issue('CAPACITY_TERMINAL_MISSING', key, ('terminal_identity',), 'Capacity evidence refers to an absent terminal.')
    for key, connections in sorted(incident.items()):
        capability = capabilities.get(key)
        if capability is None:
            issue('TERMINAL_CAPACITY_UNRESOLVED', key, ('terminal_configuration',), 'Exact clamp count/section/material configuration evidence is missing.', 'UNRESOLVED')
            continue
        if len(connections) > capability.max_conductors:
            issue('TERMINAL_OVERCAPACITY', key, ('terminal_configuration',), 'Physical conductor count exceeds this clamping-point configuration.', sources=(capability.evidence_id,))
        for connection in connections:
            if connection.cross_section_mm2 is None or connection.conductor_material is None:
                issue('CONDUCTOR_DATA_MISSING', (connection.id,), ('conductor_section',), 'Conductor material and section are required for clamp screening.', 'UNRESOLVED')
            elif connection.conductor_material != capability.material or not (
                capability.min_section_mm2 <= connection.cross_section_mm2 <= capability.max_section_mm2
            ):
                issue('TERMINAL_CONDUCTOR_MISMATCH', (*key, connection.id), ('terminal_configuration',),
                      'Conductor material/section is outside the exact terminal configuration.', sources=(capability.evidence_id,))

    # Transfers carry power through a switching/protective device. They must not
    # be in the equipotential graph or in a permanent-equivalence declaration.
    energized = physical.copy()
    transfer_edges = defaultdict(list)
    for module in intent.modules:
        if module.kind not in {'INCOMER', 'BREAKER'}:
            continue
        for role in ('L1', 'L2', 'L3'):
            line = [p for p in module.ports if p.role == role and p.side == 'LINE']
            load = [p for p in module.ports if p.role == role and p.side == 'LOAD']
            if len(line) == len(load) == 1:
                edge = ((module.component_id, line[0].terminal_id), (module.component_id, load[0].terminal_id))
                if all(key in terminals for key in edge):
                    energized.add_edge(*edge)
                    transfer_edges[module.id].append(edge)
    source = next(m for m in intent.modules if m.kind == 'SOURCE')
    incomer = next(m for m in intent.modules if m.kind == 'INCOMER')
    phase_roles = ('L1',) if intent.phases == 1 else ('L1', 'L2', 'L3')

    def endpoint(module, role, side):
        ports = [p for p in module.ports if p.role == role and p.side == side]
        return (module.component_id, ports[0].terminal_id) if len(ports) == 1 else None

    unknown = any(i.status == 'UNRESOLVED' for i in projection.issues)
    protected = []
    for feeder in intent.feeders:
        breaker, outlet = by_module[feeder.breaker_module_id], by_module[feeder.outlet_module_id]
        roles = phase_roles if feeder.phase_assignment == 'BALANCED_3P' else (feeder.phase_assignment,)
        before = len(issues)
        for role in roles:
            origin, target = endpoint(source, role, 'LOAD'), endpoint(outlet, role, 'LINE')
            if not origin or not target or origin not in energized or target not in energized or not nx.has_path(energized, origin, target):
                issue('DANGLING_PHASE_PATH', (feeder.id, role), ('phase_assignment', 'source_connectivity'),
                      'Feeder has no complete source-to-outlet phase path.', 'UNRESOLVED' if unknown else 'FAIL')
                continue
            for device in (incomer, breaker):
                without = energized.copy()
                without.remove_edges_from(edge for edge in transfer_edges[device.id] if not physical.has_edge(*edge))
                if not transfer_edges[device.id] or nx.has_path(without, origin, target):
                    issue('PROTECTION_PATH_BYPASS', (feeder.id, device.id, role), ('protection_path',),
                          'A source-to-outlet path bypasses the required protective device.')
        for role in ('PE', *(['N'] if feeder.neutral_required else [])):
            origin, target = endpoint(source, role, 'LOAD'), endpoint(outlet, role, 'LINE')
            if not origin or not target or origin not in physical or target not in physical or not nx.has_path(physical, origin, target):
                issue('GROUND_PATH_MISSING' if role == 'PE' else 'NEUTRAL_PATH_MISSING',
                      (feeder.id, role), ('protective_earth_continuity' if role == 'PE' else 'neutral_continuity',),
                      'A permanent source-to-outlet return/bonding path is missing.', 'UNRESOLVED' if unknown else 'FAIL')
        if len(issues) == before:
            protected.append(feeder.id)
    # No numeric rating/trip claim is derived from the graph. This status covers
    # only the enumerated structural checks; overall engineering stays pending.
    issues = sorted(issues, key=lambda i: (i.code, i.object_ids, i.status))
    status = 'VIOLATED' if any(i.status == 'FAIL' for i in issues) else 'UNRESOLVED' if issues else 'MET'
    return ERCReport(input_sha256=_digest(dict(cem=cem.model_dump(mode='json'), intent=intent.model_dump(mode='json'))),
        status=status, issues=tuple(issues), checked_connection_ids=tuple(sorted(c.id for c in cem.connections)),
        protected_feeder_ids=tuple(sorted(protected)))
