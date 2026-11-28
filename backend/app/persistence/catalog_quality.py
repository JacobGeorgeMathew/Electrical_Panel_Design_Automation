"""Read-only, object-specific catalog completeness audit, not design approval."""
import math

from pydantic import ValidationError
from sqlalchemy import select

from app.models.catalog_engineering import CatalogValue, EngineeringCatalogContract
from app.models.identity import ContractModel
from app.persistence import models as m
from app.persistence.repositories import CatalogRepository, PersistenceError, serial


def audit_catalog_record(row, terminals=(), mounts=(), provenance=None):
    """Audit raw persisted values: never use runtime projections' numeric defaults."""
    findings = []

    def finding(path, state, message):
        findings.append({'component_code': row['code'], 'component_version_id': str(row['id']),
                         'version_no': row['version_no'], 'path': path,
                         'state': state, 'message': message})

    def traced(value, path):
        if isinstance(value, CatalogValue):
            if value.state != 'REVIEWED':
                finding(path, value.state, 'Value is missing.' if value.state == 'MISSING'
                        else 'Supplied value has not been reviewed.')
        elif isinstance(value, ContractModel):
            for name in type(value).model_fields:
                if name not in {'schema_version', 'evidence'}:
                    child = getattr(value, name)
                    # New physical sections are role-specific additions, not
                    # missing conductor/device data on every historical record.
                    if isinstance(value,EngineeringCatalogContract) and name in {'enclosure','duct'} and child is None:
                        continue
                    if child is None:
                        finding(f'{path}.{name}', 'MISSING', 'Section is unknown; applicability is not established.')
                    else:
                        traced(child, f'{path}.{name}')
        elif isinstance(value, list):
            for index, child in enumerate(value):
                traced(child, f'{path}[{getattr(child, "id", index)}]')

    for axis in ('width', 'height', 'depth'):
        value = row.get(axis + '_mm')
        if value is None:
            finding('geometry.' + axis, 'MISSING', 'Dimension is missing; no default was substituted.')
        elif not math.isfinite(float(value)) or value <= 0:
            finding('geometry.' + axis, 'INVALID', 'Dimension must be finite and positive in mm.')

    spec = row.get('specification') or {}
    if spec.get('import_source') == 'reviewed-catalog-v1':
        from app.persistence.import_reviewed import ReviewedCatalogSample, _version_values
        try:
            sample = ReviewedCatalogSample.model_validate(provenance)
            if sample.approval is None or sample.sample_id != spec.get('sample_id'):
                raise ValueError()
            record = next(item for item in sample.records
                          if item.code == row['code'] and item.version_no == row['version_no'])
            expected = _version_values(sample, record, row['component_id'])
            if any(serial(row.get(key)) != serial(value) for key, value in expected.items()):
                raise ValueError()
            traced(record.geometry, 'geometry')
        except (ValidationError, ValueError, TypeError, StopIteration):
            finding('provenance', 'INVALID', 'Reviewed import manifest or version binding is invalid.')
    else:
        for axis in ('width', 'height', 'depth'):
            if row.get(axis + '_mm') is not None:
                finding('geometry.' + axis, 'UNVERIFIED', 'Nominal dimension has no reviewed geometry evidence.')
        finding('provenance', 'UNVERIFIED', 'Version is outside the bounded reviewed import.')

    payload = row.get('engineering_contract')
    try:
        contract = EngineeringCatalogContract.model_validate(payload) if payload is not None else EngineeringCatalogContract()
        traced(contract, 'engineering_contract')
        role=spec.get('runtime_role')
        if role=='ENCLOSURE' and contract.enclosure is None:
            finding('engineering_contract.enclosure','MISSING','Runtime enclosure role requires reviewed cabinet frame and zone data.')
        if role=='HARDWARE' and row.get('category_code')=='WIRE_DUCT':
            if contract.duct is None:
                finding('engineering_contract.duct','MISSING','Runtime duct role requires reviewed section and segregation data.')
            elif contract.duct.value is not None and contract.duct.value.wall_mm is None:
                finding('engineering_contract.duct.value.wall_mm','MISSING','Runtime duct geometry requires explicit wall thickness.')
        if role=='DEVICE' and contract.mounting is not None:
            for option in contract.mounting.permitted_mountings.value or []:
                if option.geometry is None:
                    finding(f'engineering_contract.mounting[{option.code}].geometry','MISSING','Physical operations require explicit mounting datum and access geometry.')
                else:traced(option.geometry,f'engineering_contract.mounting[{option.code}].geometry')
        if contract.terminals is None:
            for terminal in sorted(terminals, key=lambda item: item['id']):
                for field in ('position', 'capacities'):
                    finding(f'engineering_contract.terminals[{terminal["id"]}].{field}', 'MISSING',
                            'Terminal has no versioned engineering evidence for this field.')
        CatalogRepository._engineering_contract(payload, terminals, mounts)
    except (ValidationError, ValueError, TypeError, PersistenceError):
        finding('engineering_contract', 'INVALID', 'Engineering evidence or exact-version child references are invalid.')
    return findings


def audit_catalog(database):
    """Read every published version, including historical pins, without writes."""
    with database.sessions() as session:
        rows = [dict(row) for row in session.execute(select(m.component_versions, m.components.c.code,m.components.c.category_code)
                .join(m.components, m.components.c.id == m.component_versions.c.component_id)
                .where(m.component_versions.c.status == 'PUBLISHED')
                .order_by(m.components.c.code, m.component_versions.c.version_no)).mappings()]
        terminals, mounts = {}, {}
        for row in session.execute(select(m.component_terminals)).mappings():
            terminals.setdefault(row['component_version_id'], []).append({'id': row['code']})
        for row in session.execute(select(m.component_mounting)).mappings():
            mounts.setdefault(row['component_version_id'], []).append(dict(row))
        provenance = {row['subject_key']: row['details'] for row in session.execute(select(m.provenance)
                      .where(m.provenance.c.subject_kind == 'CATALOG_SAMPLE')).mappings()}
    findings = []
    for row in rows:
        findings.extend(audit_catalog_record(row, terminals.get(row['id'], []), mounts.get(row['id'], []),
                        provenance.get((row['specification'] or {}).get('sample_id'))))
    return {'published_versions': len(rows),
            'incomplete_versions': len({item['component_version_id'] for item in findings}),
            'findings': findings}
