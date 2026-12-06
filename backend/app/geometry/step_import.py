"""Bounded, explicit STEP ingestion. Verified results create new DRAFT versions.

No import edits a published model, CEM, PDM, or active component association.
Origin confirmation is always required; vendor geometry never chooses alignment.
"""
import hashlib
import math
import re
from typing import Literal
from uuid import uuid4

from sqlalchemy import insert, select, func

from app.models.cad_document import GeometryContract, Vector, KernelPin
from app.persistence import models as m
from app.persistence.assets import canonical_json
from app.persistence.repositories import PersistenceError, identifier
from app.jobs.worker import WorkerFailure, Budget

MAX_STEP_BYTES = 16*1024**2
MAX_STEP_ENTITIES = 100000


class ImportAlignment(GeometryContract):
    units: Literal['mm'] = 'mm'
    origin_mm: Vector
    alignment_confirmed: Literal[True]
    origin_basis: Literal['vendor-declared', 'human-confirmed']


def validate_step_input(data: bytes, alignment: ImportAlignment):
    if not isinstance(data, bytes) or not 1 <= len(data) <= MAX_STEP_BYTES:
        raise WorkerFailure('STEP_FILE_LIMIT')
    text = data.decode('ascii', errors='replace')
    if (not text.lstrip().startswith('ISO-10303-21;') or 'END-ISO-10303-21;' not in text
            or len(re.findall(r'#\s*\d+\s*=', text)) > MAX_STEP_ENTITIES):
        raise WorkerFailure('STEP_INPUT_INVALID')
    # Require explicit, unambiguous millimetre declarations. Other supported
    # STEP length-unit representations can be added only with native fixtures.
    units = re.findall(r'SI_UNIT\s*\(\s*([^,]+),\s*\.METRE\.\s*\)', text, re.I)
    if not units or any(unit.strip().upper() != '.MILLI.' for unit in units) or re.search(
            r'\b(?:CONVERSION_BASED_UNIT|EXTERNAL_SOURCE|EXTERNALLY_DEFINED_ITEM|DOCUMENT_FILE)\s*\(', text, re.I):
        raise WorkerFailure('STEP_UNITS_OR_REFERENCES_UNSUPPORTED')
    return hashlib.sha256(data).hexdigest()


def validate_import_response(response, digest):
    try:
        shapes = response['solids']
        if (response['source_sha256'] != digest or response['units'] != 'mm'
                or response['valid'] is not True or not 1 <= response['solid_count'] <= 1000
                or len(shapes) != response['solid_count'] or len(response['instances']) != len(shapes)):
            raise ValueError()
        for shape in [response, response['source'], *shapes]:
            if (shape['valid'] is not True or not math.isfinite(shape['volume_mm3']) or shape['volume_mm3'] <= 0
                    or len(shape['bounds_mm']) != 6 or not all(math.isfinite(v) and abs(v) <= 100000 for v in shape['bounds_mm'])):
                raise ValueError()
    except (ValueError, TypeError, KeyError):
        raise WorkerFailure('NATIVE_OUTPUT_INVALID') from None


def inspect_step(data: bytes, alignment: ImportAlignment, *, cancelled=lambda: False):
    from app.geometry.native_worker import NativeKernel
    validate_step_input(data, alignment)
    return NativeKernel().execute(dict(operation='import', kernel=KernelPin().model_dump(),
        alignment=alignment.model_dump(mode='json')), step_bytes=data,
        budget=Budget(wall_seconds=60, cpu_seconds=45), cancelled=cancelled)


def import_catalog_step(database, assets, model_id, data: bytes, alignment: ImportAlignment):
    # Detached native work and blob hashing precede every catalog write lock.
    with database.sessions() as session:
        if session.scalar(select(m.cad_models.c.id).where(m.cad_models.c.id == identifier(model_id))) is None:
            raise PersistenceError('CAD_MODEL_NOT_FOUND', 'Catalog model was not found.', 404)
    output = inspect_step(data, alignment)
    source = assets.put(data, 'step')
    preview = assets.put(output['files']['preview.json'], 'json')
    version_id = uuid4()
    definition = dict(kind='IMPORTED_STEP', source=source, tessellation=preview,
                      verification=output['report'], alignment=alignment.model_dump(mode='json'),
                      kernel=KernelPin().model_dump(), schema_version='step-model-1')
    metadata = assets.put(canonical_json(dict(version_id=str(version_id), **definition)), 'json')
    with database.sessions.begin() as session:
        # Serialize version allocation without granting UPDATE on catalog identities.
        lock_key = f'panelstudio:cad-model:{identifier(model_id)}'
        session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(lock_key, 0))))
        number = session.scalar(select(func.coalesce(func.max(m.cad_model_versions.c.version_no), 0)).where(
            m.cad_model_versions.c.cad_model_id == identifier(model_id))) + 1
        session.execute(insert(m.cad_model_versions).values(id=version_id, cad_model_id=identifier(model_id),
            version_no=number, status='DRAFT', generator_name='bounded-step-import', generator_version='step-model-1',
            coordinate_system=dict(length_unit='mm', handedness='right', origin_mm=alignment.origin_mm),
            feature_definition=definition, dependency_manifest=[KernelPin().model_dump()]))
        from sqlalchemy.dialects.postgresql import insert as pg_insert
        for role, ref, fmt in [('SOURCE_STEP', source, 'STEP'), ('TESSELLATION', preview, 'JSON')]:
            session.execute(pg_insert(m.cad_assets).values(id=uuid4(), cad_model_version_id=version_id,
                asset_role=role, file_format=fmt, **ref, generation_status='READY',
                generator_name='bounded-step-import', generator_version='step-model-1').on_conflict_do_nothing(
                    index_elements=[m.cad_assets.c.storage_backend, m.cad_assets.c.storage_key]))
        session.execute(insert(m.cad_assets).values(id=uuid4(), cad_model_version_id=version_id,
            asset_role='GEOMETRY_METADATA', file_format='JSON', **metadata, media_type='application/json',
            generation_status='READY', generator_name='bounded-step-import', generator_version='step-model-1'))
    return dict(model_version_id=str(version_id), version_no=number, status='DRAFT', metadata=metadata,
                verification=output['report'])
