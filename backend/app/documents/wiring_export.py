"""Deterministic schedules over detached, verified RevisionReader outputs.

No catalog lookup, routing, sizing, approval workflow or asset write occurs here.
PDM.construction.wiring_export may carry previously recorded allowance decisions;
exporting those records never authenticates their reviewer or releases a cut list.
"""
from copy import deepcopy
import csv
import io
import math

from app.documents.bom_export import _cell, _json
from app.persistence.assets import content_hash
from app.persistence.repositories import PersistenceError


MAX_ROWS = 10_000
MAX_BYTES = 16 * 1024 * 1024
SPEC_FIELDS = ('wire_class', 'conductor_material', 'cross_section_mm2',
    'insulation_type', 'insulation_diameter_mm', 'minimum_bend_radius_mm',
    'conductor_class', 'termination', 'design_current_a', 'conductor_catalog')
CSV_FIELDS = ('revision_id', 'revision_no', 'snapshot_sha256', 'cem_sha256',
    'pdm_sha256', 'connection_id', 'route_id', 'net_id', 'from_component',
    'from_terminal', 'to_component', 'to_terminal', 'wire_class',
    'conductor_material', 'cross_section_mm2', 'insulation_type',
    'insulation_diameter_mm', 'minimum_bend_radius_mm', 'conductor_class',
    'termination', 'design_current_a', 'routed_length_mm',
    'preview_centerline_length_mm', 'approved_cut_allowance_mm',
    'provisional_cut_length_mm', 'length_status', 'manufacturing_ready',
    'blockers_json', 'allowance_record_json', 'conductor_catalog_json',
    'route_evidence_json')


def _invalid():
    return PersistenceError('WIRING_EXPORT_INVALID',
        'Saved wiring data is invalid, ambiguous or exceeds document export limits.', 409)


def _index(rows):
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise _invalid()
    result = {}
    for row in rows:
        key = row['id']
        if not isinstance(key, str) or not key.strip() or key in result:
            raise _invalid()
        result[key] = row
    return result


def _number(value, *, zero=False):
    return (type(value) in (int, float) and math.isfinite(value)
            and (value >= 0 if zero else value > 0))


def allowance_basis_sha256(connection, route):
    """Bind a decision to exact frozen endpoints, specification and route data.

    Kept outside the PDM digest to avoid a circular hash. Changing either source
    requires a new human decision, never an automatic allowance reapplication.
    """
    return content_hash({'connection': connection, 'route': route})


def _allowance(record, connection, route):
    if record is None:
        return None, 'CUT_ALLOWANCE_MISSING'
    fields = {'connection_id', 'route_id', 'basis_sha256', 'basis',
              'allowance_mm', 'status', 'approved_by', 'decision_id', 'reference'}
    if (not isinstance(record, dict) or set(record) != fields
            or record['connection_id'] != connection['id']
            or record['route_id'] != route['id']
            or record['basis'] != 'ROUTED_POLYLINE_MM'
            or record['status'] != 'APPROVED'
            or record['basis_sha256'] != allowance_basis_sha256(connection, route)
            or not _number(record['allowance_mm'], zero=True)
            or not all(isinstance(record[k], str) and record[k].strip()
                       for k in ('approved_by', 'decision_id', 'reference'))):
        return None, 'CUT_ALLOWANCE_NOT_APPROVED_FOR_SAVED_WIRE'
    return record['allowance_mm'], None


def wiring_schedule(design):
    """Return terminal, connection and provisional wire-cut schedules together.

    Every connection must have exactly one explicit conductor_id route. Net and
    ordered endpoint references must agree; guessing from names or route IDs is
    forbidden. The sole legacy virtual endpoint is PANEL_ROOT/EARTH_STUD and is
    always unresolved. Missing manufacturer/sizing/allowance data stays visible.
    All present lengths retain their saved values; no preview length substitutes
    for routed polyline length and no generic diameter becomes conductor sizing.
    """
    if design.get('output_manifest') is None:
        raise PersistenceError('REVISION_OUTPUT_MISSING',
            'This revision has no frozen output bundle. Explicit conversion is required.', 409)
    try:
        if len(_json(design).encode('utf-8')) > MAX_BYTES:
            raise _invalid()
        cem, pdm, bundle = (design[k] for k in ('cem', 'pdm', 'output_manifest'))
        hashes = {k: content_hash(design[k.lower()]) for k in ('CEM', 'PDM')}
        if (cem['panel_type'] != 'DB'
                or any(bundle['outputs'][k]['sha256'] != v for k, v in hashes.items())
                or content_hash(bundle) != design['output_manifest_sha256']
                or bundle['project_revision_id'] != design['revision_id']
                or design['manifest']['output_manifest_sha256'] != design['output_manifest_sha256']
                or content_hash(dict(cem=hashes['CEM'], pdm=hashes['PDM'],
                                     manifest=design['manifest'])) != design['snapshot_sha256']):
            raise _invalid()
        components, nets = _index(cem['components']), _index(cem['nets'])
        nested = [c for n in nets.values() for c in n['connections']]
        connections = _index(nested)
        if 'connections' in cem and _index(cem['connections']) != connections:
            raise _invalid()
        for net in nets.values():
            if any(c['net_id'] != net['id'] or c['wire_class'] != net['wire_class']
                   for c in net['connections']):
                raise _invalid()
        terminals = {}
        for component in components.values():
            if component['id'] == 'PANEL_ROOT':
                raise _invalid()
            for key, terminal in _index(component['terminals']).items():
                terminals[component['id'], key] = dict(component_id=component['id'],
                    terminal_id=key, stored_terminal=deepcopy(terminal),
                    component_version_id=component.get('component_version_id'),
                    engineering_contract=deepcopy(component.get('engineering_contract')),
                    connection_ids=[], route_ids=[], status='SAVED_TERMINAL')
        routes = _index(pdm['routes'])
        by_connection = {}
        for route in routes.values():
            key = route['conductor_id']
            if key not in connections or key in by_connection:
                raise _invalid()
            by_connection[key] = route
        if by_connection.keys() != connections.keys():
            raise _invalid()
        settings = pdm.get('construction', {}).get('wiring_export', {})
        if settings and (settings.get('schema_version') != '1.0.0'
                         or set(settings) != {'schema_version', 'cut_allowances'}):
            raise _invalid()
        allowances = {}
        for record in settings.get('cut_allowances', []):
            key = record['connection_id']
            if key not in connections or key in allowances:
                raise _invalid()
            allowances[key] = record
        rows = []
        for key, connection in sorted(connections.items()):
            route = by_connection[key]
            if connection['wire_class'] not in {'POWER', 'CONTROL', 'SIGNAL', 'PE', 'NEUTRAL'}:
                raise _invalid()
            if any(route[k] != connection[k] for k in ('net_id', 'wire_class',
                    'from_component', 'from_terminal', 'to_component', 'to_terminal')):
                raise _invalid()
            blockers = ['PROVISIONAL_GEOMETRY_LENGTH', 'MANUFACTURING_RELEASE_NOT_ESTABLISHED']
            for side in ('from', 'to'):
                endpoint = connection[side + '_component'], connection[side + '_terminal']
                if endpoint == ('PANEL_ROOT', 'EARTH_STUD'):
                    terminals.setdefault(endpoint, dict(component_id=endpoint[0],
                        terminal_id=endpoint[1], stored_terminal=None, component_version_id=None,
                        engineering_contract=None, connection_ids=[], route_ids=[],
                        status='UNRESOLVED_VIRTUAL_EARTH_ANCHOR'))
                    blockers.append('VIRTUAL_EARTH_ANCHOR')
                if endpoint not in terminals:
                    raise _invalid()
                terminal = terminals[endpoint]
                terminal['connection_ids'].append(key)
                terminal['route_ids'].append(route['id'])
                if not terminal['component_version_id'] or not terminal['engineering_contract']:
                    blockers.append(side.upper() + '_MANUFACTURER_TERMINAL_DETAILS_UNRESOLVED')
            if ((connection['from_component'], connection['from_terminal'])
                    == (connection['to_component'], connection['to_terminal'])):
                raise _invalid()
            spec = {field: deepcopy(connection.get(field)) for field in SPEC_FIELDS}
            for field in SPEC_FIELDS[1:8]:
                value = spec[field]
                valid = (_number(value) if field.endswith(('_mm', '_mm2')) else
                         isinstance(value, str) and bool(value.strip()))
                if not valid:
                    blockers.append('MISSING_OR_INVALID_' + field.upper())
            if not _number(spec['design_current_a'], zero=True):
                blockers.append('SIZING_CURRENT_UNRESOLVED')
            if not spec['conductor_catalog']:
                blockers.append('MANUFACTURER_CONDUCTOR_DETAILS_UNRESOLVED')
            # Presence alone does not establish applicability or reviewed sizing.
            blockers.append('SIZING_AND_MANUFACTURER_APPLICABILITY_NOT_ESTABLISHED_BY_EXPORT')
            if design['validation_errors'] or pdm.get('validation_results'):
                blockers.append('SAVED_PHYSICAL_VALIDATION_VIOLATIONS')
            routed = route.get('length_mm')
            if not _number(routed):
                routed = None
                blockers.append('ROUTED_LENGTH_MISSING_OR_INVALID')
            geometry = route.get('geometry')
            preview = None
            if geometry is not None:
                if geometry['route_id'] != route['id']:
                    raise _invalid()
                preview = geometry.get('centerline_length_mm')
                if not _number(preview):
                    preview = None
                    blockers.append('PREVIEW_LENGTH_MISSING_OR_INVALID')
            else:
                blockers.append('WIRE_GEOMETRY_MISSING')
            checks = deepcopy(route.get('validation_checks', []) + (geometry or {}).get('checks', []))
            if route.get('status') != 'PASS' or (geometry or {}).get('status') != 'PASS':
                blockers.append('ROUTE_OR_GEOMETRY_UNRESOLVED')
            if any(check.get('status') != 'PASS' for check in checks):
                blockers.append('SAVED_WIRE_CHECKS_UNRESOLVED_OR_FAILED')
            if route.get('dimension_source') != 'catalog':
                blockers.append('CONDUCTOR_DIMENSIONS_UNVERIFIED')
            allowance, issue = _allowance(allowances.get(key), connection, route)
            if issue:
                blockers.append(issue)
            cut = routed + allowance if routed is not None and allowance is not None else None
            if cut is not None and not math.isfinite(cut):
                raise _invalid()
            rows.append(dict(connection_id=key, route_id=route['id'], net_id=connection['net_id'],
                allowance_basis_sha256=allowance_basis_sha256(connection, route),
                **{k: connection[k] for k in ('from_component', 'from_terminal', 'to_component', 'to_terminal')},
                conductor_specification=spec, routed_length_mm=routed,
                preview_centerline_length_mm=preview, approved_cut_allowance_mm=allowance,
                provisional_cut_length_mm=cut, allowance_record=deepcopy(allowances.get(key)),
                length_status='PROVISIONAL_GEOMETRY', manufacturing_ready=False,
                blockers=blockers, stored_connection=deepcopy(connection),
                route_evidence=dict(dimension_source=route.get('dimension_source'),
                    wire_diameter_mm=route.get('wire_diameter_mm'),
                    status=route.get('status'), geometry_status=(geometry or {}).get('status'),
                    checks=checks)))
        if len(terminals) + len(rows) > MAX_ROWS:
            raise _invalid()
        result = dict(schema_version='1.0.0', revision_id=design['revision_id'],
            revision_no=design['revision_no'], snapshot_sha256=design['snapshot_sha256'],
            output_manifest_sha256=design['output_manifest_sha256'],
            cem_sha256=hashes['CEM'], pdm_sha256=hashes['PDM'],
            publication_pins=deepcopy(design['manifest']),
            validation_errors=deepcopy(design['validation_errors']),
            pdm_validation_results=deepcopy(pdm.get('validation_results', [])),
            validation_policy=deepcopy(pdm.get('validation_policy')),
            engineering_approval='NOT_ESTABLISHED_BY_EXPORT', manufacturing_ready=False,
            terminals=[v for k, v in sorted(terminals.items())], connections=rows,
            limitations='Prototype DB schedules. All geometry lengths and derived cut lengths '
                'are provisional; no manufacturing-ready cut list or standards certification. '
                'Recorded allowance decisions are not authenticated by this exporter.')
        if len(_json(result).encode('utf-8')) > MAX_BYTES:
            raise _invalid()
        return result
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError, RecursionError):
        raise _invalid() from None


def wire_cut_csv(design):
    """Spreadsheet-safe UTF-8 CSV, one row per supported connection/route pair."""
    schedule = wiring_schedule(design)
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS, lineterminator='\r\n')
    writer.writeheader()
    for row in schedule['connections']:
        values = {**schedule, **row, **row['conductor_specification']}
        for key in ('blockers', 'allowance_record', 'route_evidence'):
            values[key + '_json'] = _json(row[key])
        values['conductor_catalog_json'] = _json(row['conductor_specification']['conductor_catalog'])
        writer.writerow({k: _cell(values.get(k)) for k in CSV_FIELDS})
    result = stream.getvalue().encode('utf-8')
    if len(result) > MAX_BYTES:
        raise _invalid()
    return result
