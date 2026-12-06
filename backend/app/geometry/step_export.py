"""Revision-bound native export and a fresh-process, STEP-only reader path."""
import hashlib
import json
import math
import logging

from app.jobs.worker import WorkerFailure, run_bounded, Budget
from app.models.cad_document import AssemblyInput
from app.persistence.assets import canonical_json, content_hash

VERSION = 'native-panel-step-2'


def compare_reopened(assembly, exported, reopened, step):
    stage='header'
    try:
        tolerance = assembly.tolerance
        def close(before, after):
            return len(before) == len(after) == 6 and all(
                math.isfinite(a) and math.isfinite(b) and abs(a-b) <= tolerance.bounds_mm for a,b in zip(before,after))
        if (reopened['valid'] is not True or reopened['units'] != 'mm'
                or exported['pid'] == reopened['pid']
                or exported['process_exit_code'] != 0 or reopened['process_exit_code'] != 0
                or reopened['source_sha256'] != hashlib.sha256(step).hexdigest()
                or reopened['solid_count'] != exported['solid_count']
                or len(reopened['solids']) != exported['solid_count']
                or not close(exported['bounds_mm'], reopened['bounds_mm'])):
            raise ValueError()
        stage='solids'
        # Native serialization perturbs coordinates below tolerance. Sorting
        # raw floating bounds can reorder separate parts sharing one plane.
        # Compare a multiset within the approved bounds/volume tolerances;
        # named occurrence checks below separately prove semantic identity.
        remaining=list(reopened['solids'])
        for a in exported['solids']:
            match=next((i for i,b in enumerate(remaining) if b['valid'] is True
                and close(a['bounds_mm'],b['bounds_mm']) and math.isfinite(b['volume_mm3'])
                and abs(a['volume_mm3']-b['volume_mm3'])<=max(tolerance.volume_floor_mm3,
                    a['volume_mm3']*tolerance.volume_relative)),None)
            if match is None:raise ValueError()
            remaining.pop(match)
        stage='identity'
        occurrences = reopened['occurrences']
        expected = {i.feature_id: i for i in assembly.instances}
        if len(occurrences) != len(expected) or {o['feature_id'] for o in occurrences} != set(expected):
            raise ValueError()
        exported_map = {i['feature_id']: i for i in exported['instances']}
        for occurrence in occurrences:
            stage='occurrence'
            instance = expected[occurrence['feature_id']]
            volume=exported_map[instance.feature_id]['volume_mm3']
            if (instance.object_id not in occurrence['parents'] or occurrence['valid'] is not True
                    or occurrence['solid_count'] != 1 or not close(
                        exported_map[instance.feature_id]['bounds_mm'], occurrence['bounds_mm'])
                    or not math.isfinite(occurrence['volume_mm3'])
                    or abs(volume-occurrence['volume_mm3']) > max(tolerance.volume_floor_mm3,volume*tolerance.volume_relative)):
                raise ValueError()
    except (KeyError, ValueError, TypeError):
        logging.getLogger(__name__).warning('STEP reopen mismatch stage=%s',stage)
        raise WorkerFailure('STEP_REOPEN_MISMATCH') from None


def export_assembly_bounded_input(raw, *, launcher=None):
    """Trusted worker callable: no database or output publication inside it."""
    from app.geometry.native_worker import native_execute
    from app.geometry.tessellation import native_glb
    assembly = AssemblyInput.model_validate(raw)
    output = native_execute(dict(operation='assembly', kernel=assembly.kernel.model_dump(),
                                 assembly=assembly.model_dump(mode='json')), launcher=launcher)
    step = output['files']['model.step']
    reopened = native_execute(dict(operation='reopen', kernel=assembly.kernel.model_dump()), step, launcher=launcher)
    compare_reopened(assembly, output['report'], reopened['report'], step)
    preview = native_glb(assembly, json.loads(output['files']['preview.json']))
    verification = dict(schema_version='step-verification-1', generator=VERSION,
        revision_id=assembly.revision_id, pdm_sha256=assembly.pdm_sha256,
        assembly_sha256=content_hash(assembly.model_dump(mode='json')),
        step_sha256=hashlib.sha256(step).hexdigest(), kernel=assembly.kernel.model_dump(),
        geometry_feature_version=assembly.feature_version,
        units='mm', render_units='m', tolerance=assembly.tolerance.model_dump(),
        export=output['report'], reopen=reopened['report'], identity_mapping=[
            dict(feature_id=i.feature_id, object_id=i.object_id, pdm_id=i.pdm_id,
                 cem_component_id=i.cem_component_id, model_version=i.model_version,
                 dependencies=i.dependencies,step_instance_label=(
                    'Instance:'+i.object_id if assembly.feature_version=='panel-features-2' else i.object_id),
                 **(dict(route_id=i.feature.route_id,conductor_id=i.feature.conductor_id,net_id=i.feature.net_id)
                    if i.feature.kind=='TUBE' else {})) for i in assembly.instances],
        geometry_quality='PASS', engineering_validation='SEPARATE')
    return dict(step=step, preview=preview, verification=canonical_json(verification))


def export_assembly(assembly, *, cancelled=lambda: False):
    return run_bounded(export_assembly_bounded_input, assembly.model_dump(mode='json'),
                       budget=Budget(wall_seconds=120, cpu_seconds=90), cancelled=cancelled)


def rebind_assembly(assembly, pdm, revision_id, original_pdm=None):
    """Rebind ownership only, using verified portable history; never remodel."""
    target_hash = content_hash(pdm)
    if assembly.pdm_sha256 != target_hash:
        if original_pdm is None or content_hash(original_pdm) != assembly.pdm_sha256:
            raise WorkerFailure('CAD_INPUT_HASH_MISMATCH')
        ownership = {'id', 'project_id', 'panel_id'}
        if (content_hash({k:v for k,v in pdm.items() if k not in ownership}) !=
                content_hash({k:v for k,v in original_pdm.items() if k not in ownership})):
            raise WorkerFailure('CAD_INPUT_HASH_MISMATCH')
    raw = assembly.model_dump(mode='json')
    for instance in raw['instances']:
        instance['pdm_id'] = pdm['id']
        if instance['parent_id'] == assembly.pdm_id:
            instance['parent_id'] = pdm['id']
    raw.update(pdm_id=pdm['id'], pdm_sha256=target_hash, revision_id=revision_id)
    return AssemblyInput.model_validate(raw)
