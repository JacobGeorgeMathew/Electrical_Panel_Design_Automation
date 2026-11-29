"""Revision-bound BOM CSV and structured parts schedules.

Input is the detached, integrity-checked result of RevisionReader.read. Never
query live catalogs, regenerate a BOM, or use workspace geometry here. Render
bytes on demand; these downloads do not publish a new revision or artifact.
"""
from copy import deepcopy
import csv
import io
import json
import math

from app.persistence.assets import content_hash
from app.persistence.repositories import PersistenceError


MAX_ROWS = 10_000
MAX_BYTES = 16 * 1024 * 1024
CSV_FIELDS = (
    'revision_id', 'revision_no', 'snapshot_sha256', 'bom_sha256',
    'cem_state', 'physical_validation_status', 'engineering_approval',
    'component_id', 'catalog_id', 'name', 'category', 'quantity', 'unit',
    'cut_length_mm', 'component_version_id', 'product_version_id',
    'catalog_evidence_status', 'provenance_json', 'stored_bom_row_json',
)


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False)


def _invalid():
    return PersistenceError('BOM_EXPORT_INVALID',
        'Saved BOM data is invalid or exceeds document export limits.', 409)


def parts_schedule(design):
    """Keep one engineering row per saved BOM row; never aggregate by name/code.

    Catalog evidence is copied from frozen CEM/PDM references and publication
    pins. An absent version is INCOMPLETE, never resolved using today's catalog.
    CAD primitives are display representations, not additional orderable parts.
    Physical checks do not constitute engineering or manufacturing approval.
    """
    if design.get('bom') is None or design.get('output_manifest') is None:
        raise PersistenceError('REVISION_OUTPUT_MISSING',
            'This revision has no frozen BOM output. Explicit conversion is required.', 409)
    try:
        if len(_json(design).encode('utf-8')) > MAX_BYTES:
            raise _invalid()
        bom = design['bom']
        primitives = (design.get('cad') or {}).get('primitives', [])
        if not isinstance(bom, list) or len(bom) + len(primitives) > MAX_ROWS:
            raise _invalid()
        manifest = design['manifest']
        bom_hash = design['output_manifest']['outputs']['BOM']['sha256']
        if content_hash(bom) != bom_hash:
            raise _invalid()
        sources = {}
        for path, values in [('CEM.components', design['cem']['components'])] + [
            ('PDM.' + kind, design['pdm'].get(kind, []))
            for kind in ('accessories', 'ducts', 'rails')
        ]:
            for value in values:
                if value['id'] in sources:
                    raise _invalid()
                sources[value['id']] = (path, value)
        rows, seen = [], set()
        for stored in bom:
            key = stored['component_id']
            quantity = stored['quantity']
            if (not isinstance(key, str) or not key or key in seen
                    or type(quantity) not in (int, float)
                    or not math.isfinite(quantity) or quantity <= 0):
                raise _invalid()
            seen.add(key)
            path, source = sources.get(key, ('BOM', {}))
            code = stored.get('catalog_id')
            if source.get('catalog_id', code) != code:
                raise _invalid()
            pins = (manifest.get('component_versions', {}) if path == 'CEM.components'
                    else manifest.get('hardware_component_versions', {}))
            pin = pins.get(key if path == 'CEM.components' else code)
            version = source.get('component_version_id') or stored.get('component_version_id') or pin
            if any(v and v != version for v in (pin, source.get('component_version_id'),
                                                stored.get('component_version_id'))):
                raise _invalid()
            product_pin = manifest.get('product_versions', {}).get(key)
            product = source.get('product_version_id') or product_pin
            if product_pin and product_pin != product:
                raise _invalid()
            rows.append(dict(stored_bom_row=deepcopy(stored),
                component_version_id=version, product_version_id=product,
                catalog_evidence_status='PINNED' if version else 'INCOMPLETE',
                provenance={'snapshot': 'BOM', 'component_id': key, 'reference': path,
                    'engineering_contract': deepcopy(source.get('engineering_contract'))}))
        status = dict(cem_state=design['cem'].get('state', 'UNKNOWN'),
            physical_validation_status='VIOLATIONS' if design['validation_errors'] else 'NO_RECORDED_VIOLATIONS',
            validation_errors=deepcopy(design['validation_errors']),
            validation_policy=deepcopy(design['pdm'].get('validation_policy')),
            engineering_approval='NOT_ESTABLISHED_BY_EXPORT')
        return dict(schema_version='1.0.0', revision_id=design['revision_id'],
            revision_no=design['revision_no'], snapshot_sha256=design['snapshot_sha256'],
            output_manifest_sha256=design['output_manifest_sha256'], bom_sha256=bom_hash,
            publication_pins=deepcopy(manifest), status=status, engineering_bom=rows,
            display_only_parts=[{'source': 'CAD.primitives', 'part': deepcopy(part),
                                 'procurement_status': 'EXCLUDED_DISPLAY_REPRESENTATION'}
                                for part in primitives],
            limitations='Prototype DB schedule; no manufacturing or standards certification. '
                         'Display representations are excluded from engineering BOM quantities.')
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError, RecursionError):
        raise _invalid() from None


def _cell(value):
    if value is None:
        return ''
    text = str(value)
    # Quoting alone does not prevent spreadsheet formula evaluation. Check past
    # leading whitespace/control characters; retain the original text after '.
    leading = text.lstrip(''.join(chr(i) for i in range(33)) + '\ufeff')
    if leading.startswith(('=', '+', '-', '@')) or text.startswith(('\t', '\r', '\n')):
        return "'" + text
    return text


def bom_csv(design):
    """UTF-8 RFC-style CSV, with spreadsheet-safe text and deterministic columns.

    stored_bom_row_json preserves all original fields, including ratings and IDs;
    apostrophe escaping applies only to rendered CSV cells, not the JSON schedule.
    No totals row is added: quantities and stable row order equal the saved BOM.
    """
    schedule = parts_schedule(design)
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS, lineterminator='\r\n')
    writer.writeheader()
    for row in schedule['engineering_bom']:
        stored = row['stored_bom_row']
        values = {field: schedule.get(field, '') for field in CSV_FIELDS}
        values.update({field: schedule['status'][field] for field in (
            'cem_state', 'physical_validation_status', 'engineering_approval')})
        values.update({field: stored.get(field, '') for field in (
            'component_id', 'catalog_id', 'name', 'category', 'quantity', 'unit', 'cut_length_mm')})
        values.update({field: row[field] for field in (
            'component_version_id', 'product_version_id', 'catalog_evidence_status')})
        values.update(provenance_json=_json(row['provenance']), stored_bom_row_json=_json(stored))
        writer.writerow({field: _cell(value) for field, value in values.items()})
    result = stream.getvalue().encode('utf-8')
    if len(result) > MAX_BYTES:
        raise _invalid()
    return result
