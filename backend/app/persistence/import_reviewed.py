"""Explicit bounded catalog import; approval authenticity remains a human boundary.

No built-in approved data or automatic legacy promotion. The caller supplies a
packet and source files after engineering and data-rights review.
"""
import hashlib
from pathlib import Path
from typing import Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import Field, model_validator
from sqlalchemy import func, insert, select, text

from app.models.catalog_engineering import CatalogReview, CatalogValue, EngineeringCatalogContract, Length
from app.models.identity import ContractModel, StableID, unique_ids
from app.persistence import models as m
from app.persistence.assets import content_hash
from app.persistence.repositories import CatalogRepository, PersistenceError, serial


class CatalogGeometry(ContractModel):
    width: Length
    height: Length
    depth: Length


class CatalogRecord(ContractModel):
    code: StableID
    name: StableID
    category: StableID
    component_kind: Literal['ELECTRICAL', 'MECHANICAL']
    version_no: int = Field(ge=1, strict=True)
    geometry: CatalogValue[CatalogGeometry] = Field(default_factory=CatalogValue[CatalogGeometry])
    engineering_contract: EngineeringCatalogContract
    runtime_role: Literal['DEVICE','ENCLOSURE','HARDWARE','CONDUCTOR'] | None = Field(default=None,exclude_if=lambda v:v is None)

    @model_validator(mode='after')
    def geometry_evidence(self):
        sources = {source.id: source for source in self.engineering_contract.evidence}
        for ref in self.geometry.evidence_ids:
            if ref not in sources or (self.geometry.state == 'REVIEWED' and sources[ref].review is None):
                raise ValueError('Geometry requires matching source evidence and review state.')
        if self.runtime_role=='ENCLOSURE' and self.category!='ENCLOSURE':
            raise ValueError('Enclosure runtime role requires ENCLOSURE category.')
        geometry=self.geometry.value;contract=self.engineering_contract
        if geometry is not None and contract.enclosure is not None and contract.enclosure.value is not None:
            frame=contract.enclosure.value
            if (frame.mounting_plate_offset_x+frame.mounting_plate_width>geometry.width.value
                    or frame.mounting_plate_offset_y+frame.mounting_plate_height>geometry.height.value
                    or frame.mounting_plate_offset_z>=geometry.depth.value or any(z.z_max>geometry.depth.value for z in frame.zones)):
                raise ValueError('Reviewed mounting plate frame exceeds its enclosure.')
        if geometry is not None and contract.duct is not None and contract.duct.value is not None and contract.duct.value.wall_mm is not None:
            section=contract.duct.value
            if (section.internal_width_mm>min(geometry.width.value,geometry.height.value)-2*section.wall_mm
                    or section.internal_depth_mm>geometry.depth.value-2*section.wall_mm):
                raise ValueError('Reviewed duct section exceeds its physical interior.')
        return self

    @property
    def key(self):
        return f'{self.code}@{self.version_no}'


class CatalogApproval(ContractModel):
    engineering_review: CatalogReview
    data_rights_review: CatalogReview
    # Hashes cover normalized CatalogRecord JSON, including missing/unverified states.
    record_sha256: dict[StableID, str] = Field(min_length=1)


class ReviewedCatalogSample(ContractModel):
    schema_version: Literal['1.0.0'] = '1.0.0'
    sample_id: StableID
    approval: CatalogApproval | None = None
    source_files: dict[StableID, str] = Field(min_length=1)
    records: list[CatalogRecord] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def bounded_manifest(self):
        unique_ids((record.code for record in self.records), 'records.code')
        sources = {}
        for record in self.records:
            for source in record.engineering_contract.evidence:
                if source.id in sources and sources[source.id] != source:
                    raise ValueError('Source IDs must identify identical evidence throughout a sample.')
                sources[source.id] = source
        if set(self.source_files) != set(sources):
            raise ValueError('Source files must match the exact evidence inventory.')
        if self.approval is not None:
            expected = {record.key: content_hash(record.model_dump(mode='json')) for record in self.records}
            if self.approval.record_sha256 != expected:
                raise ValueError('Approval must bind the exact record inventory and normalized hashes.')
        return self


def invalid_packet():
    return PersistenceError('INVALID_REVIEWED_CATALOG',
                            'Catalog sample schema, approval or source verification failed.')


def load_reviewed_sample(packet_path):
    """Verify the complete packet before opening any write transaction.

    Only local files contained within the packet directory are accepted. Hashing
    proves byte identity, not the authority/authenticity of supplied review text.
    """
    try:
        path = Path(packet_path).resolve(strict=True)
        sample = ReviewedCatalogSample.model_validate_json(path.read_bytes())
        if sample.approval is None:
            raise invalid_packet()
        sources = {source.id: source for record in sample.records
                   for source in record.engineering_contract.evidence}
        for key, filename in sample.source_files.items():
            relative = Path(filename)
            source_path = (path.parent / relative).resolve(strict=True)
            source = sources[key]
            if (relative.is_absolute() or not source_path.is_relative_to(path.parent)
                    or source.kind == 'LEGACY_NOMINAL'
                    or not all((source.locator, source.source_sha256, source.usage_permission_reference))
                    or hashlib.sha256(source_path.read_bytes()).hexdigest() != source.source_sha256):
                raise invalid_packet()
        return sample
    except (OSError, ValueError, TypeError):
        raise invalid_packet() from None


def stable(key):
    return uuid5(NAMESPACE_URL, 'panelflow:reviewed-catalog-v1:' + key)


def _version_values(sample, record, component_id):
    geometry = record.geometry.value
    version_id=stable('version:' + sample.sample_id + ':' + record.key)
    values=dict(id=version_id,
                component_id=component_id, version_no=record.version_no, status='PUBLISHED',
                width_mm=geometry.width.value if geometry else None,
                height_mm=geometry.height.value if geometry else None,
                depth_mm=geometry.depth.value if geometry else None,
                engineering_contract=record.engineering_contract.model_dump(mode='json'),
                specification={'import_source': 'reviewed-catalog-v1', 'sample_id': sample.sample_id,
                               'record_sha256': content_hash(record.model_dump(mode='json')),
                               'geometry': record.geometry.model_dump(mode='json')})
    spec=values['specification'];contract=record.engineering_contract
    if record.runtime_role is not None:spec['runtime_role']=record.runtime_role
    if record.runtime_role in ('DEVICE','CONDUCTOR'):spec['engine_component']=True
    if record.runtime_role=='ENCLOSURE' and contract.enclosure is not None and contract.enclosure.state=='REVIEWED' and record.geometry.state=='REVIEWED':
        frame=contract.enclosure.value
        if (frame.mounting_plate_offset_x+frame.mounting_plate_width>geometry.width.value
                or frame.mounting_plate_offset_y+frame.mounting_plate_height>geometry.height.value
                or frame.mounting_plate_offset_z>=geometry.depth.value):
            raise ValueError('Reviewed mounting plate frame exceeds its enclosure.')
        spec.update(frame.model_dump(exclude={'unit'}))
    if record.runtime_role=='HARDWARE' and record.category=='WIRE_DUCT' and contract.duct is not None and contract.duct.state=='REVIEWED' and record.geometry.state=='REVIEWED':
        from app.models.pdm import DuctCapacityContract
        section=contract.duct.value
        if section.wall_mm is not None:
            if (section.internal_width_mm>min(geometry.width.value,geometry.height.value)-2*section.wall_mm
                    or section.internal_depth_mm>geometry.depth.value-2*section.wall_mm):
                raise ValueError('Reviewed duct section exceeds its physical interior.')
            capacity=DuctCapacityContract(component_version_id=str(version_id),section=contract.duct,evidence=contract.evidence)
            spec['hardware_component']=True
            spec['parameters']=dict(wall_mm=section.wall_mm,max_fill_pct=section.maximum_fill_pct,
                capacity_contract=capacity.model_dump(mode='json'))
    return values


def _children(record):
    # Keep conditional ratings in the contract; do not flatten them into universal
    # terminal/current/thermal permissions. Missing positions remain SQL NULL.
    terminals = []
    for terminal in record.engineering_contract.terminals or []:
        position = terminal.position.value
        terminals.append(dict(code=terminal.id, terminal_kind='UNSPECIFIED',
                              coordinate_mm={axis: getattr(position, axis) for axis in ('x', 'y', 'z')}
                              if position else None))
    mounting = record.engineering_contract.mounting
    mounts = [dict(mounting_code=item.code, mounting_parameters=item.model_dump(mode='json'))
              for item in (mounting.permitted_mountings.value or [])] if mounting else []
    return terminals, mounts


def _check_children(session, version_id, record):
    terminals, mounts = _children(record)
    for table, expected, fields, order in (
            (m.component_terminals, terminals, ('code', 'terminal_kind', 'coordinate_mm'), 'code'),
            (m.component_mounting, mounts, ('mounting_code', 'mounting_parameters'), 'mounting_code')):
        actual = [serial(dict(row)) for row in session.execute(select(*(table.c[key] for key in fields))
                  .where(table.c.component_version_id == version_id).order_by(table.c[order])).mappings()]
        if actual != sorted(expected, key=lambda row: row[order]):
            raise PersistenceError('REVIEWED_CATALOG_CONFLICT', 'Existing catalog version children differ.', 409)
    CatalogRepository._engineering_contract(record.engineering_contract.model_dump(mode='json'),
                                           [{'id': row['code']} for row in terminals], mounts)


def import_reviewed_catalog(database, packet_path):
    sample = load_reviewed_sample(packet_path)
    manifest = sample.model_dump(mode='json')
    provenance_id = stable('sample:' + sample.sample_id)
    created = 0
    with database.sessions.begin() as session:
        # Serialize this explicit administrative importer, including creation of
        # previously unknown component codes. Other writers still meet SQL uniques.
        session.execute(text("SELECT pg_advisory_xact_lock(749831208)"))
        prior = session.execute(select(m.provenance).where(m.provenance.c.id == provenance_id)).mappings().first()
        if prior and prior['details'] != manifest:
            raise PersistenceError('REVIEWED_CATALOG_CONFLICT',
                                   'Sample identity is already bound to different evidence; use a new sample/version.', 409)
        for record in sample.records:
            component = session.execute(select(m.components).where(m.components.c.code == record.code)).mappings().first()
            if component:
                if any(component[key] != value for key, value in (
                        ('name', record.name), ('category_code', record.category), ('component_kind', record.component_kind))):
                    raise PersistenceError('REVIEWED_CATALOG_CONFLICT', 'Component identity metadata differs.', 409)
                component_id = component['id']
            else:
                component_id = stable('component:' + record.code)
                session.execute(insert(m.components).values(id=component_id, code=record.code, name=record.name,
                                category_code=record.category, component_kind=record.component_kind))
            values = _version_values(sample, record, component_id)
            existing = session.execute(select(m.component_versions).where(
                m.component_versions.c.component_id == component_id,
                m.component_versions.c.version_no == record.version_no)).mappings().first()
            if existing:
                if not prior or any(serial(existing[key]) != value for key, value in values.items()
                                    if key not in {'id', 'component_id'}):
                    raise PersistenceError('REVIEWED_CATALOG_CONFLICT', 'Catalog version already exists with different evidence.', 409)
                if existing['id'] != values['id']:
                    raise PersistenceError('REVIEWED_CATALOG_CONFLICT', 'Catalog version identity differs.', 409)
                _check_children(session, existing['id'], record)
                continue
            latest = session.scalar(select(func.max(m.component_versions.c.version_no)).where(
                m.component_versions.c.component_id == component_id)) or 0
            if prior or record.version_no <= latest:
                raise PersistenceError('REVIEWED_CATALOG_CONFLICT', 'Import requires a new increasing catalog version.', 409)
            session.execute(insert(m.component_versions).values(**values))
            terminals, mounts = _children(record)
            for table, rows in ((m.component_terminals, terminals), (m.component_mounting, mounts)):
                for row in rows:
                    # Omitting unknown JSONB coordinates stores SQL NULL rather
                    # than JSON null (the historical schema requires an object).
                    session.execute(insert(table).values(component_version_id=values['id'],
                                    **{key: value for key, value in row.items() if value is not None}))
            _check_children(session, values['id'], record)
            created += 1
        if not prior:
            session.execute(insert(m.provenance).values(id=provenance_id, subject_kind='CATALOG_SAMPLE',
                            subject_key=sample.sample_id, source_kind='IMPORT', source_ref='reviewed-catalog-v1',
                            details=manifest))
    return {'sample_id': sample.sample_id, 'created_versions': created,
            'unchanged_versions': len(sample.records) - created}
