"""Contract and native boundary regressions for the bounded P5 adapter."""
import pytest
import os
from pydantic import ValidationError

from app.models.cad_document import AssemblyInput, GeometryInstance, BoxFeature, Placement
from app.geometry.kernel import PrimitiveAdapter


def coupon():
    return AssemblyInput(pdm_id='PDM', revision_id='REV', pdm_sha256='a'*64, instances=(
        GeometryInstance(feature_id='PDM-C1-BODY', object_id='PDM-C1', pdm_id='PDM', parent_id='PDM',
                         cem_component_id='C1', model_version='component-model-version-1',
                         feature=BoxFeature(dimensions_mm=(20, 40, 30)),
                         placement=Placement(centre_mm=(90, 120, 30))),))


def test_assembly_contract_identity_and_fast_adapter():
    assembly = coupon()
    assert AssemblyInput.model_validate_json(assembly.model_dump_json()) == assembly
    instance = assembly.instances[0]
    assert (instance.object_id, instance.pdm_id, instance.model_version) == ('PDM-C1', 'PDM', 'component-model-version-1')
    assert PrimitiveAdapter().preview(assembly).startswith(b'glTF')


@pytest.mark.parametrize('field,value', [('script', 'import os'), ('mesh', [1, 2, 3]), ('units', 'm'), ('axes', 'frontend')])
def test_assembly_rejects_non_authoritative_inputs(field, value):
    with pytest.raises(ValidationError):
        AssemblyInput.model_validate(coupon().model_dump() | {field: value})


def test_assembly_rejects_nonfinite_bad_quaternion_and_dangling_ids():
    for data in ({'centre_mm': (float('nan'), 0, 0)}, {'quaternion_xyzw': (0, 0, 0, 0)}):
        with pytest.raises(ValidationError):
            Placement(**data)
    raw = coupon().model_dump()
    raw['instances'][0]['dependencies'] = ['missing-feature']
    with pytest.raises(ValidationError):
        AssemblyInput.model_validate(raw)


def test_native_missing_runtime_is_redacted(monkeypatch):
    from app.geometry.native_worker import NativeKernel
    from app.jobs.worker import WorkerFailure
    monkeypatch.delenv('PANEL_NATIVE_RUNTIME', raising=False)
    with pytest.raises(WorkerFailure) as error:
        NativeKernel().probe()
    assert error.value.code == 'NATIVE_RUNTIME_MISSING'
    assert '/tmp' not in str(error.value) and 'postgres' not in str(error.value)


def test_native_cancellation_is_not_a_partial_output():
    from app.geometry.native_worker import NativeKernel
    from app.jobs.worker import WorkerFailure
    with pytest.raises(WorkerFailure) as error:
        NativeKernel().execute({}, cancelled=lambda: True)
    assert error.value.code == 'JOB_CANCELLED'


def test_native_probe_uses_supplied_pinned_runtime():
    if not os.environ.get('PANEL_NATIVE_RUNTIME'):
        pytest.skip('Pinned kernel not requested')
    from app.geometry.native_worker import NativeKernel
    from app.jobs.worker import WorkerFailure
    try:
        result = NativeKernel().probe()
    except WorkerFailure as error:
        pytest.fail(error.code)
    assert result['report']['valid'] is True


@pytest.mark.parametrize('failure,code', [('crash', 'NATIVE_CRASHED'), ('timeout', 'NATIVE_TIMEOUT'),
                                       ('missing', 'NATIVE_OUTPUT_INVALID'), ('bad', 'NATIVE_OUTPUT_INVALID')])
def test_native_failure_and_environment_boundary(monkeypatch, failure, code):
    import subprocess
    from pathlib import Path
    from types import SimpleNamespace
    from app.geometry import native_worker
    from app.jobs.worker import WorkerFailure
    monkeypatch.setattr(native_worker, 'runtime_launcher', lambda: Path('/trusted/AppRun'))
    monkeypatch.setenv('DATABASE_URL', 'postgresql://private-credential')

    def launch(*args, **kwargs):
        assert 'DATABASE_URL' not in kwargs['env']
        assert 'PANEL_NATIVE_RUNTIME' not in kwargs['env']
        if failure == 'timeout':
            raise subprocess.TimeoutExpired('redacted', 90)
        if failure == 'bad':
            (kwargs['cwd']/'response.json').write_text('{broken')
        return SimpleNamespace(returncode=5 if failure == 'crash' else 0)

    monkeypatch.setattr(native_worker.subprocess, 'run', launch)
    with pytest.raises(WorkerFailure) as error:
        native_worker.native_execute({'operation': 'probe'})
    assert error.value.code == code
    assert 'private' not in str(error.value.as_dict())


def test_durable_native_missing_runtime_cannot_publish(api, postgres_database, monkeypatch):
    from app.jobs.worker import WorkerFailure
    from app.jobs.runner import JobRunner, signature
    from app.persistence import models as m
    from app.persistence.jobs import JobRepository
    from sqlalchemy import select, update
    from tests.test_job_worker import queued
    from app.persistence.assets import canonical_json
    api.app.state.cad_executor.shutdown()
    service, runner, old, _, revision = queued(postgres_database, api)
    # Enqueue a distinct controlled native intent through the existing durable
    # repository. The selected runtime is server config, never job input.
    inputs = dict(old['inputs'], format='STEP', assembly=coupon().model_dump(mode='json'))
    intent = dict(format='STEP', generator_version='native-panel-1')
    with postgres_database.sessions.begin() as session:
        new = JobRepository(session).enqueue(execution_key=old['execution_key']+'-native',
            project_id=old['project_id'], document_id=old['document_id'], base_sequence=old['base_sequence'],
            kind=old['kind'], input_signature=signature(inputs, intent), inputs=inputs,
            artifact_intent=intent, revision_id=old['revision_id'])
        job = JobRepository(session).claim(runner.owner, job_id=new['id'], lease_seconds=30)
    monkeypatch.delenv('PANEL_NATIVE_RUNTIME', raising=False)
    assert runner.execute_job(job) is None
    with postgres_database.sessions() as session:
        row = JobRepository(session).get(job['id'])
        assert row['state'] == 'FAILED'
        assert 'NATIVE_RUNTIME_MISSING' in str(row['error'])
    # The helper's separate GLB claim must not expire into another test's queue.
    runner.fail(old,'JOB_CANCELLED')
    assert canonical_json(service.load_revision(str(old['project_id']))['pdm']) == canonical_json(revision['pdm'])


def reference_assembly():
    from tests.fixtures.cad_reference.spike import load_reference
    from app.geometry.panel_features import panel_assembly
    _, pdm = load_reference()
    pdm.components[0].cad_model_version_id = 'synthetic-box-v1'
    return panel_assembly(pdm, 'reference-revision', model_versions={'PDM-COUPON': 'synthetic-box-v1'})


def test_panel_feature_ids_dependencies_and_pins_are_stable():
    assembly = reference_assembly()
    assert reference_assembly() == assembly
    assert len(assembly.instances) == 42
    component = next(i for i in assembly.instances if i.feature_id == 'PDM-COUPON-BODY')
    assert component.dependencies == ('CAD-BACKPLATE',)
    assert component.object_id == 'PDM-COUPON' and component.model_version == 'synthetic-box-v1'
    from app.geometry.panel_features import panel_assembly
    from tests.fixtures.cad_reference.spike import load_reference
    from app.services.design_errors import DesignError
    _, pdm = load_reference()
    with pytest.raises(DesignError) as error:
        panel_assembly(pdm, 'REV', model_versions={})
    assert error.value.code == 'CAD_MODEL_PIN_MISSING'
    pdm.components[0].geometry = [dict(type='PYTHON', id='untrusted')]
    with pytest.raises((DesignError, KeyError, ValueError)):
        panel_assembly(pdm, 'REV', model_versions={})


def test_native_panel_feature_bounds_and_validity():
    if not os.environ.get('PANEL_NATIVE_RUNTIME'):
        pytest.skip('Pinned kernel not requested')
    from app.geometry.native_worker import NativeKernel
    from tests.fixtures.cad_reference.spike import load_reference
    output = NativeKernel().assembly(reference_assembly())
    report = output['report']
    assert report['solid_count'] == 42 and report['valid']
    expected = load_reference()[0]['independent_expectations']
    assert report['bounds_mm'] == pytest.approx(expected['assembly_bounds_mm'], abs=.05)
    by_id = {i['feature_id']: i for i in report['instances']}
    for feature, bounds in [('CAD-BACKPLATE', 'backplate_bounds_mm'),
                            ('PDM-COUPON-BODY', 'mounted_part_bounds_mm'),
                            ('CAD-ROUTE-CONN-REFERENCE', 'wire_bounds_mm')]:
        assert by_id[feature]['bounds_mm'] == pytest.approx(expected[bounds], abs=.05)
    assert output['files']['model.step'].startswith(b'ISO-10303-21;')


def test_step_import_limits_units_and_alignment():
    from app.geometry.step_import import ImportAlignment, validate_step_input, MAX_STEP_BYTES, MAX_STEP_ENTITIES
    from app.jobs.worker import WorkerFailure
    with pytest.raises(ValidationError):
        ImportAlignment(origin_mm=(0, 0, 0), alignment_confirmed=False, origin_basis='human-confirmed')
    alignment = ImportAlignment(origin_mm=(0, 0, 0), alignment_confirmed=True, origin_basis='human-confirmed')
    for data in (b'garbage', b'x'*(MAX_STEP_BYTES+1),
                 b'ISO-10303-21; END-ISO-10303-21;',
                 b'ISO-10303-21; SI_UNIT($,.METRE.); END-ISO-10303-21;',
                 b'ISO-10303-21; '+b'#1=A();'*(MAX_STEP_ENTITIES+1)+b' END-ISO-10303-21;'):
        with pytest.raises(WorkerFailure):
            validate_step_input(data, alignment)


def test_native_step_import_retains_dimensions_and_mapping():
    if not os.environ.get('PANEL_NATIVE_RUNTIME'):
        pytest.skip('Pinned kernel not requested')
    import json
    from app.geometry.native_worker import NativeKernel
    from app.geometry.step_import import ImportAlignment, inspect_step
    data = NativeKernel().assembly(coupon())['files']['model.step']
    alignment = ImportAlignment(origin_mm=(80, 100, 15), alignment_confirmed=True, origin_basis='human-confirmed')
    result = inspect_step(data, alignment)
    assert result['report']['bounds_mm'] == pytest.approx([0, 0, 0, 20, 40, 30], abs=.05)
    assert result['report']['solid_count'] == 1 and result['report']['valid']
    meshes = json.loads(result['files']['preview.json'])
    assert meshes[0]['feature_id'] == result['report']['instances'][0]['feature_id']
    assert len(meshes[0]['vertices_mm']) > 0 and len(meshes[0]['triangles']) > 0


def test_step_import_failure_leaves_no_catalog_version(api, postgres_database):
    from sqlalchemy import select, func
    from app.persistence import models as m
    with postgres_database.sessions() as session:
        model = session.scalar(select(m.cad_models.c.id).limit(1))
        before = session.scalar(select(func.count()).select_from(m.cad_model_versions))
    response = api.post('/api/catalog/cad-models/'+str(model)+'/step?origin_x=0&origin_y=0&origin_z=0&alignment_confirmed=true',
                        content=b'malformed', headers={'Content-Type': 'application/step'})
    assert response.status_code == 422
    with postgres_database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(m.cad_model_versions)) == before


def test_native_catalog_import_is_a_new_draft(api, postgres_database):
    if not os.environ.get('PANEL_NATIVE_RUNTIME'):
        pytest.skip('Pinned kernel not requested')
    from sqlalchemy import select, func
    from app.persistence import models as m
    from app.geometry.native_worker import NativeKernel
    from app.persistence.assets import AssetStore
    data = NativeKernel().assembly(coupon())['files']['model.step']
    with postgres_database.sessions() as session:
        model_id = session.scalar(select(m.cad_models.c.id).limit(1))
        versions = session.scalar(select(func.count()).select_from(m.cad_model_versions))
        revisions = session.scalar(select(func.count()).select_from(m.project_revisions))
    url = '/api/catalog/cad-models/'+str(model_id)+'/step?origin_x=80&origin_y=100&origin_z=15'
    assert api.post(url, content=data).status_code == 422
    result = api.post(url+'&alignment_confirmed=true', content=data)
    assert result.status_code == 201, result.text
    assert result.json()['status'] == 'DRAFT'
    with postgres_database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(m.cad_model_versions)) == versions+1
        assert session.scalar(select(func.count()).select_from(m.project_revisions)) == revisions
        version = session.execute(select(m.cad_model_versions).where(
            m.cad_model_versions.c.id == __import__('uuid').UUID(result.json()['model_version_id']))).mappings().one()
    assert version['status'] == 'DRAFT'
    definition = version['feature_definition']
    assets = AssetStore(postgres_database.settings.asset_root)
    for ref in (definition['source'], definition['tessellation'], result.json()['metadata']):
        assert assets.verified_path(ref['storage_key'], ref['sha256'], ref['byte_size']).is_file()


def test_tessellation_cache_key_includes_transform_model_and_quality():
    from app.geometry.tessellation import tessellation_key
    assembly = coupon()
    base = tessellation_key(assembly)
    assert tessellation_key(coupon()) == base
    for field, value in [('placement', Placement(centre_mm=(91,120,30))), ('model_version', 'model-2')]:
        instance = assembly.instances[0].model_copy(update={field: value})
        assert tessellation_key(assembly.model_copy(update={'instances': (instance,)})) != base
    assert tessellation_key(assembly.model_copy(update={'tolerance': assembly.tolerance.model_copy(update={'tessellation_mm': .2})})) != base


def test_native_glb_preserves_pdm_step_identity_and_metres(tmp_path):
    if not os.environ.get('PANEL_NATIVE_RUNTIME'):
        pytest.skip('Pinned kernel not requested')
    import json
    import struct
    from app.geometry.tessellation import TessellationCache
    from app.persistence.assets import AssetStore
    from unittest.mock import patch
    cache = TessellationCache(AssetStore(tmp_path/'assets'))
    assembly = reference_assembly()
    ref = cache.preview(assembly)
    data = cache.assets.verified_path(ref['storage_key'], ref['sha256'], ref['byte_size']).read_bytes()
    size = struct.unpack_from('<I', data, 12)[0]
    gltf = json.loads(data[20:20+size])
    assert gltf['asset']['extras']['mm_to_render'] == .001
    assert {n['extras']['feature_id'] for n in gltf['nodes']} == {i.feature_id for i in assembly.instances}
    nodes = {n['extras']['feature_id']: n for n in gltf['nodes']}
    component = nodes['PDM-COUPON-BODY']
    assert component['extras']['object_id'] == 'PDM-COUPON'
    accessor = gltf['accessors'][gltf['meshes'][component['mesh']]['primitives'][0]['attributes']['POSITION']]
    assert accessor['min'] == pytest.approx([.07,.11,.015], abs=1e-7)
    assert accessor['max'] == pytest.approx([.11,.13,.045], abs=1e-7)
    with patch('app.geometry.native_worker.NativeKernel.assembly', side_effect=AssertionError('cache miss')):
        assert cache.preview(assembly) == ref
    assert cache.assets.verified_path(ref['storage_key'], ref['sha256'], ref['byte_size']).read_bytes() == data


def test_native_step_independently_reopens_with_semantic_occurrences():
    if not os.environ.get('PANEL_NATIVE_RUNTIME'):
        pytest.skip('Pinned kernel not requested')
    from app.geometry.step_export import export_assembly
    import json
    output = export_assembly(reference_assembly())
    verification = json.loads(output['verification'])
    assert verification['geometry_quality'] == 'PASS'
    assert verification['reopen']['solid_count'] == 42
    assert len(verification['reopen']['occurrences']) == 42
    retain = os.environ.get('PANEL_NATIVE_QUALIFICATION_DIR')
    if retain:
        from pathlib import Path
        from app.persistence.assets import canonical_json
        directory = Path(retain).resolve()
        directory.mkdir(parents=True, exist_ok=False)
        for key, name in [('step','panel.step'), ('preview','panel.glb'), ('verification','verification.json')]:
            (directory/name).write_bytes(output[key])
        (directory/'assembly.json').write_bytes(canonical_json(reference_assembly().model_dump(mode='json')))


def test_portable_assembly_rebinding_changes_only_ownership():
    from app.geometry.step_export import rebind_assembly
    from app.persistence.assets import content_hash
    from app.jobs.worker import WorkerFailure
    original = dict(id='PDM', project_id='OLD', panel_id='PANEL', geometry=[1,2,3])
    assembly = coupon().model_copy(update={'pdm_sha256':content_hash(original)})
    destination = dict(original, id='PDM-NEW', project_id='NEW', panel_id='PANEL-NEW')
    rebound = rebind_assembly(assembly, destination, 'NEW-REV', original)
    assert rebound.instances[0].feature_id == assembly.instances[0].feature_id
    assert rebound.instances[0].parent_id == rebound.pdm_id == 'PDM-NEW'
    assert rebound.instances[0].feature == assembly.instances[0].feature
    with pytest.raises(WorkerFailure):
        rebind_assembly(assembly, dict(destination, geometry=[999]), 'NEW-REV', original)


def seed_native_revision(service, project_id, expected_version, feeders):
    """Low-level test publication, never an engineering approval bypass in HTTP."""
    from uuid import uuid4
    from app.persistence.revision_outputs import prepare_outputs
    from app.persistence.revisions import write_revision
    project, template, *_ = service._inputs(project_id)
    values = dict(project['requirements'], num_feeders=feeders)
    source, requirements, result, manifest = service.generate(project_id, values, expected_version, propose=True)
    rid = uuid4()
    files = service.generate_files(result, revision_id=str(rid))
    prepared = prepare_outputs(project, requirements, values, result, manifest, files, source,
                               service.assets, expected_version, revision_id=rid)
    with service.db.sessions.begin() as session:
        saved = write_revision(session, project, template, requirements, values, result, manifest,
                               files, expected_version, outputs=prepared)
    return service.load_revision(project_id, saved['revision_id'])


@pytest.mark.parametrize('rating', [100,250])
def test_native_revision_rejects_unsweepable_saved_wire_without_publication(monkeypatch, tmp_path, rating):
    """Frozen real v1 inputs remain rejected after the generator is repaired."""
    import json
    from pathlib import Path
    from app.geometry import native_worker
    from app.jobs.worker import WorkerFailure
    fixture=Path(__file__).parent/'fixtures/native_step_completion/unsupported-routes-v1.json'
    original=fixture.read_bytes()
    source=next(c['assembly'] for c in json.loads(original)['cases'] if c['rating']==rating)
    monkeypatch.setattr(native_worker,'runtime_launcher',lambda:pytest.fail('Unsupported input reached kernel'))
    with pytest.raises(WorkerFailure) as failure:
        native_worker.native_execute(dict(operation='assembly',assembly=source))
    assert failure.value.code=='NATIVE_SWEEP_UNSUPPORTED'
    assert fixture.read_bytes()==original and list(tmp_path.iterdir())==[]


def test_old_revision_without_native_input_is_not_regenerated(api, postgres_database):
    from app.services.project_service import ProjectService
    from app.persistence.repositories import PersistenceError
    from tests.test_postgres import create
    from tests.historical_publication import historical_design
    api.app.state.cad_executor.shutdown()
    project = create(api)
    revision = historical_design(api, project['id'])
    service = ProjectService(postgres_database, executor=object())
    with pytest.raises(PersistenceError) as error:
        service.queue_artifact(project['id'], 'STEP', revision['lock_version'])
    assert error.value.code == 'GENERATOR_VERSION_UNAVAILABLE'


def test_related_native_metadata_attaches_in_one_fenced_transaction(api, postgres_database):
    """Publication boundary only; controlled bytes do not claim native geometry."""
    from tests.test_job_worker import queued
    from sqlalchemy import select
    from app.persistence import models as m
    from app.persistence.assets import content_hash
    api.app.state.cad_executor.shutdown()
    service, runner, job, file, revision = queued(postgres_database,api)
    related=[dict(**service.assets.put(b'{"controlled":"publication-fixture"}','json'),
        artifact_type='NATIVE_VERIFICATION', file_format='JSON', generator_name='test-boundary',
        generator_version='1', source_model_kind='PDM', source_model_sha256=content_hash(revision['pdm']))]
    assert runner.complete(job,file,related=related) is True
    with postgres_database.sessions() as session:
        rows=session.execute(select(m.generated_artifacts).where(
            m.generated_artifacts.c.project_revision_id==job['revision_id'],
            m.generated_artifacts.c.artifact_type=='NATIVE_VERIFICATION')).mappings().all()
        assert len(rows)==1 and rows[0]['generation_status']=='READY'
        assert rows[0]['sha256']==related[0]['sha256']


def test_step_reader_must_retain_units_identity_bounds_and_volume():
    from copy import deepcopy
    import hashlib
    from app.geometry.step_export import compare_reopened
    from app.jobs.worker import WorkerFailure
    assembly=coupon()
    step=b'controlled-step-fixture'
    shape=dict(valid=True,solid_count=1,bounds_mm=[80,100,15,100,140,45],volume_mm3=24000)
    before=dict(shape,pid=10,process_exit_code=0,solids=[shape],instances=[dict(shape,feature_id='PDM-C1-BODY')])
    after=dict(shape,pid=20,process_exit_code=0,units='mm',source_sha256=hashlib.sha256(step).hexdigest(),
        solids=[shape],occurrences=[dict(shape,feature_id='PDM-C1-BODY',parents=['PDM-C1'])])
    compare_reopened(assembly,before,after,step)
    for mutate in (lambda r:r.update(units='m'), lambda r:r.update(pid=10),
                   lambda r:r['occurrences'][0].update(parents=['OTHER']),
                   lambda r:r['occurrences'][0].update(volume_mm3=1)):
        changed=deepcopy(after)
        mutate(changed)
        with pytest.raises(WorkerFailure) as error:
            compare_reopened(assembly,before,changed,step)
        assert error.value.code=='STEP_REOPEN_MISMATCH'


