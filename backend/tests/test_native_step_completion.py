"""P5 attempt-02 investigation regressions; no production policy override."""
import pytest

from app.services.wire_geometry import circular_centerline
from tests.fixtures.cad_reference.spike import load_reference
from tests.native_step_completion_support import wire_summary
import os


def test_qualified_coupon_has_positive_inner_sweep_radius():
    _,pdm=load_reference()
    summary=wire_summary(pdm.routes[0].model_dump(mode='json'))
    assert summary['recorded_minimum_bend_mm']==pytest.approx(6)
    assert summary['sampled_minimum_radius_mm']==pytest.approx(6,abs=1e-7)
    assert summary['wire_radius_mm']==1.5 and summary['native_supported']


def test_short_transition_explains_existing_legacy_preview_native_gap():
    # A 4 mm transition permits 0.45*4 = 1.8 mm preview fillets. A wire
    # radius of 3 mm cannot have a positive inner radius at those bends.
    polyline=[(20,20,20),(120,20,20),(120,24,20),(220,24,20)]
    _,radii=circular_centerline(polyline)
    assert radii==pytest.approx([1.8,1.8])
    assert all(radius<3 for radius in radii)
    # The existing explicit-minimum path already fails closed; do not weaken it.
    with pytest.raises(ValueError,match='cannot fit'):
        circular_centerline(polyline,minimum_radius=3.03)


def test_bend_repair_keeps_endpoints_and_cannot_bypass_obstacles():
    from app.algorithms.duct_routing import DuctRouter
    router=DuctRouter()
    points=[(20,20,70),(20,50,70),(50,50,70),(50,50,46),(60,50,46),
            (60,80,46),(70,80,46),(70,80,50),(100,80,50)]
    def fits(candidate):
        _,radii=circular_centerline(candidate)
        return all(r>=3.03-1e-7 for r in radii)
    result=router._fit_transition_bends(points,3.03,lambda p:True,fits)
    assert result[0]==points[0] and result[-1]==points[-1] and fits(result)
    assert all(sum(abs(a[k]-b[k])>1e-7 for k in range(3))==1 for a,b in zip(result,result[1:]))
    with pytest.raises(ValueError,match='No obstacle-clear'):
        router._fit_transition_bends(points,3.03,lambda p:False,fits)
    assert router._fit_transition_bends([(0,0,0),(1,0,0)],3.03,lambda p:True,lambda p:True)==[(0,0,0),(1,0,0)]


def test_legacy_wire_validation_rejects_negative_inner_bend():
    from app.models.pdm import Waypoint3D
    from app.services.wire_geometry import build_wire_geometry
    _,pdm=load_reference();route=pdm.routes[0].model_copy(deep=True)
    route.wire_diameter_mm=6;route.minimum_bend_radius_mm=None
    route.waypoints=[Waypoint3D(x=x,y=y,z=30) for x,y in [(110,120),(140,120),(140,124),(160,124),(160,220)]]
    with pytest.raises(ValueError,match='positive inner'):
        build_wire_geometry(route,pdm)


@pytest.mark.parametrize('declared', [.1, 8])
def test_declared_bend_limit_never_reduces_geometric_floor(declared):
    from app.services.wire_geometry import build_wire_geometry
    _,pdm=load_reference();route=pdm.routes[0].model_copy(deep=True)
    route.minimum_bend_radius_mm=declared
    geometry=build_wire_geometry(route,pdm)
    assert min(geometry.bend_radii_mm)==pytest.approx(max(declared,route.wire_diameter_mm/2+.03))


def test_native_single_feature_instance_does_not_rename_identity():
    if not os.environ.get('PANEL_NATIVE_RUNTIME'):pytest.skip('Pinned kernel required')
    from tests.test_native_cad import coupon
    from app.geometry.step_export import export_assembly
    import json
    assembly=coupon()
    instance=assembly.instances[0].model_copy(update={'feature_id':assembly.instances[0].object_id})
    result=export_assembly(assembly.model_copy(update={'instances':(instance,)}))
    occurrence=json.loads(result['verification'])['reopen']['occurrences'][0]
    assert occurrence['feature_id']==instance.feature_id
    assert occurrence['parents']==[instance.object_id]


def test_native_related_attachment_rolls_back_all_three_records(api,postgres_database):
    """Transaction/fencing test with controlled bytes; native proof is separate."""
    from sqlalchemy import event,select,func
    from app.persistence import models as m
    from app.persistence.assets import content_hash
    from tests.test_job_worker import queued
    api.app.state.cad_executor.shutdown()
    service,runner,job,file,revision=queued(postgres_database,api)
    related=[]
    for kind,fmt,extension,data in [('NATIVE_PREVIEW','GLB','glb',b'controlled-preview'),
                                   ('NATIVE_VERIFICATION','JSON','json',b'{"controlled":"metadata"}')]:
        related.append(dict(**service.assets.put(data,extension),artifact_type=kind,file_format=fmt,
            generator_name='transaction-test',generator_version='1',source_model_kind='PDM',
            source_model_sha256=content_hash(revision['pdm'])))
    inserts=0
    def fail_metadata(conn,cursor,statement,parameters,context,executemany):
        nonlocal inserts
        if statement.startswith('INSERT INTO generated_artifacts'):
            inserts+=1
            if inserts==2:raise RuntimeError('controlled attachment rollback')
    event.listen(postgres_database.engine,'before_cursor_execute',fail_metadata)
    try:
        with pytest.raises(RuntimeError,match='controlled attachment rollback'):
            runner.complete(job,file,related=related)
    finally:event.remove(postgres_database.engine,'before_cursor_execute',fail_metadata)
    with postgres_database.sessions() as session:
        main=session.execute(select(m.generated_artifacts).where(m.generated_artifacts.c.id==job['id'])).mappings().one()
        assert main['generation_status']=='PENDING' and main['storage_key'] is None
        assert session.scalar(select(func.count()).select_from(m.generated_artifacts).where(
            m.generated_artifacts.c.project_revision_id==job['revision_id'],
            m.generated_artifacts.c.artifact_type.in_(['NATIVE_PREVIEW','NATIVE_VERIFICATION'])))==0
    assert runner.complete(job,file,related=related) is True


def test_complete_historical_db_native_step(api,postgres_database,monkeypatch):
    """Persisted prototype histories, not an engineering-approved Publish bypass."""
    if not os.environ.get('PANEL_NATIVE_RUNTIME'):
        pytest.skip('Pinned native runtime required')
    import json
    import hashlib
    import struct
    from uuid import UUID,uuid5,NAMESPACE_URL
    from sqlalchemy import select
    from app.persistence import models as m
    from app.persistence.assets import content_hash
    from app.services.project_service import ProjectService
    from app.jobs.runner import JobRunner
    from tests.test_native_cad import seed_native_revision
    from tests.test_postgres import create,checked
    api.app.state.cad_executor.shutdown()
    project=create(api)
    service=ProjectService(postgres_database,executor=object())
    a=seed_native_revision(service,project['id'],project['lock_version'],4)
    b=seed_native_revision(service,project['id'],a['lock_version'],5)
    originals={x['id']:api.get(x['url']).content for x in a['artifacts']}
    assert all(hashlib.sha256(originals[x['id']]).hexdigest()==x['sha256'] for x in a['artifacts'])
    ref=next(x for x in a['artifacts'] if x['type']=='CAD_ASSEMBLY')
    assembly=json.loads(originals[ref['id']])
    assert len(a['pdm']['components'])==13 and len(a['pdm']['routes'])==20
    assert len(b['pdm']['components'])==15 and len(b['pdm']['routes'])==22
    assert assembly['pdm_sha256']==content_hash(a['pdm'])!=content_hash(b['pdm'])
    for route in a['pdm']['routes']:
        assert route['geometry']['status']=='PASS'
        assert min(route['geometry']['bend_radii_mm'])>=route['wire_diameter_mm']/2+.03-1e-7
    from tests.native_step_completion_support import export_frozen_only
    from app.jobs import runner as runner_module
    monkeypatch.setattr(runner_module,'export_cad',export_frozen_only)
    from app.services.cad_engine import CADEngine
    monkeypatch.setattr(CADEngine,'generate_parametric_geometry',lambda *args:pytest.fail('Rebuilt export inputs'))
    evidence=os.environ.get('PANEL_STEP_COMPLETION_EVIDENCE')
    if evidence:
        from pathlib import Path
        base=Path(evidence).resolve();base.mkdir(parents=True,exist_ok=True)
        for number in range(1,1000):
            directory=base/('run-'+str(number).zfill(2))
            try:directory.mkdir(exist_ok=False);break
            except FileExistsError:continue
        else:raise RuntimeError('Evidence directory limit')
        monkeypatch.setenv('PANEL_STEP_COMPLETION_EVIDENCE',str(directory))
        (directory/'revision-a.json').write_text(json.dumps(a,indent=2))
        (directory/'revision-b.json').write_text(json.dumps(b,indent=2))
    request=dict(file_format='STEP',revision_id=a['revision_id'],expected_version=b['lock_version'])
    queued=checked(api.post('/api/projects/'+project['id']+'/cad-generation',json=request),202)
    runner=JobRunner(postgres_database)
    result=runner.run_once()
    status=checked(api.get('/api/projects/'+project['id']+'/cad-generation/'+queued['id']))
    if evidence:(directory/'status.json').write_text(json.dumps(status,indent=2))
    assert result is True,status
    assert status['status']=='READY'
    saved=service.load_revision(project['id'],a['revision_id'])
    verification=next(x for x in saved['artifacts'] if x['type']=='NATIVE_VERIFICATION')
    verification_bytes=api.get(verification['url']).content
    report=json.loads(verification_bytes)
    assert report['revision_id']==a['revision_id'] and report['geometry_quality']=='PASS'
    assert report['assembly_sha256']==ref['sha256']
    assert report['pdm_sha256']==content_hash(a['pdm'])
    assert report['export']['solid_count']==report['reopen']['solid_count']==len(assembly['instances'])
    assert len(report['reopen']['occurrences'])==len(assembly['instances'])
    assert report['export']['pid']!=report['reopen']['pid'] and report['units']=='mm'
    expected={i['feature_id']:i for i in assembly['instances']}
    assert {i['feature_id'] for i in report['identity_mapping']}==set(expected)
    owners={i['object_id'] for i in report['identity_mapping']}
    assert {c['id'] for c in a['pdm']['components']}<=owners
    assert not ({c['id'] for c in b['pdm']['components']}-{c['id'] for c in a['pdm']['components']}) & owners
    for component in a['pdm']['components']:
        assert all(i['model_version']==component['cad_model_version_id'] for i in assembly['instances'] if i['object_id']==component['id'])
    preview=next(x for x in saved['artifacts'] if x['type']=='NATIVE_PREVIEW')
    glb=api.get(preview['url']).content
    size=struct.unpack_from('<I',glb,12)[0];gltf=json.loads(glb[20:20+size])
    assert gltf['asset']['extras']['mm_to_render']==.001
    assert {n['extras']['feature_id'] for n in gltf['nodes']}==set(expected)
    stats={i['feature_id']:i for i in report['export']['instances']}
    for node in gltf['nodes']:
        feature=node['extras']['feature_id']
        assert node['extras']['object_id']==expected[feature]['object_id']
        accessor=gltf['accessors'][gltf['meshes'][node['mesh']]['primitives'][0]['attributes']['POSITION']]
        assert accessor['min']+accessor['max']==pytest.approx([v/1000 for v in stats[feature]['bounds_mm']],abs=.000101)
    ids={UUID(queued['id']),uuid5(NAMESPACE_URL,queued['id']+':NATIVE_PREVIEW'),uuid5(NAMESPACE_URL,queued['id']+':NATIVE_VERIFICATION')}
    with postgres_database.sessions() as session:
        attached=session.execute(select(m.generated_artifacts).where(m.generated_artifacts.c.id.in_(ids))).mappings().all()
    assert len(attached)==3 and all(r['generation_status']=='READY' and str(r['project_revision_id'])==a['revision_id'] for r in attached)
    for artifact in a['artifacts']:
        assert api.get(artifact['url']).content==originals[artifact['id']]
    assert service.load_revision(project['id'])['snapshot_sha256']==b['snapshot_sha256']
    repeated=checked(api.post('/api/projects/'+project['id']+'/cad-generation',json=request),202)
    assert repeated['id']==queued['id'] and repeated['status']=='READY'
    if evidence:
        (directory/'export.step').write_bytes(api.get(status['url']).content)
        (directory/'preview.glb').write_bytes(glb)
        (directory/'verification.json').write_bytes(verification_bytes)
        (directory/'source-assembly.json').write_bytes(originals[ref['id']])
        (directory/'result.json').write_text(json.dumps(dict(status='PASS',revision_a=a['revision_id'],revision_b=b['revision_id'],
            components_a=13,routes_a=20,components_b=15,routes_b=22,solids=report['export']['solid_count'],
            no_input_regeneration=True,atomic_attachment=True,idempotent_retry=True,original_bytes_preserved=True,
            hashes={x['type']:x['sha256'] for x in saved['artifacts']},original_hashes={x['type']:x['sha256'] for x in a['artifacts']}),indent=2))
