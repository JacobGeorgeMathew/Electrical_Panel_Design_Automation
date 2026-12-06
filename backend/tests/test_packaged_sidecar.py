"""Opt-in real frozen Linux sidecar; fixture-owned DB/assets, no installer claim."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import time

import httpx
import pytest

from app.persistence.jobs import JobRepository
from app.services.project_service import ProjectService
from tests.test_native_cad import seed_native_revision
from tests.test_postgres import create


@contextmanager
def running_sidecar(database, directory, *, managed_runtime=False):
    configured=os.environ.get('PANEL_PACKAGED_SIDECAR')
    if not configured:
        pytest.skip('Set PANEL_PACKAGED_SIDECAR to the newly built Linux sidecar')
    binary=Path(configured).resolve()
    assert binary.is_file()
    directory.mkdir(exist_ok=managed_runtime)
    # Share only this fixture's managed assets, never the user's application data.
    (directory/'assets').symlink_to(database.settings.asset_root, target_is_directory=True)
    with socket.socket() as probe:
        probe.bind(('127.0.0.1',0))
        port=probe.getsockname()[1]
    env={k:v for k,v in os.environ.items() if k in (
        'PATH','LANG','LC_ALL','TZ','PGUSER','PGHOST','PGPORT','PGPASSWORD','PGPASSFILE','PANEL_NATIVE_RUNTIME')}
    if managed_runtime:
        env.pop('PANEL_NATIVE_RUNTIME', None)
    env.update(DATABASE_URL=database.settings.url.render_as_string(hide_password=False),
               PANEL_LOCAL_MODE='development')
    with (directory/'process.log').open('wb') as stream:
        process=subprocess.Popen([str(binary),'--port',str(port),'--data-dir',str(directory),
                                  '--exit-on-stdin-close'],stdin=subprocess.PIPE,stdout=stream,
                                 stderr=subprocess.STDOUT,env=env,start_new_session=True)
        try:
            with httpx.Client(base_url=f'http://127.0.0.1:{port}',headers={'Origin':'http://localhost:3000'},timeout=5) as client:
                deadline=time.monotonic()+30
                while time.monotonic()<deadline:
                    assert process.poll() is None, 'Packaged backend exited; inspect retained process.log'
                    try:
                        if client.get('/health').status_code==200:break
                    except httpx.TransportError:pass
                    time.sleep(.1)
                else:pytest.fail('Packaged backend health deadline exceeded')
                assert client.get('/ready').status_code==200
                bootstrap=client.post('/api/local-session',headers={'X-Panel-Bootstrap':'1'})
                assert bootstrap.status_code==200
                client.headers['X-Panel-Session']=bootstrap.json()['token']
                yield process,client
        finally:
            if process.stdin and not process.stdin.closed:process.stdin.close()
            try:process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill();process.wait()
                pytest.fail('Packaged backend failed graceful parent-pipe shutdown')
            assert process.returncode==0
            retain=os.environ.get('PANEL_SIDECAR_EVIDENCE')
            if retain:
                target=Path(retain)/directory.name
                target.mkdir(parents=True,exist_ok=False)
                (target/'process.log').write_bytes((directory/'process.log').read_bytes())
                (target/'binary-sha256.txt').write_text(hashlib.sha256(binary.read_bytes()).hexdigest())


def test_final_appimage_provisions_native_cad_and_enforces_capability(api, postgres_database, tmp_path):
    appimage = os.environ.get('PANEL_PART2B_APPIMAGE')
    archive = os.environ.get('PANEL_PART2B_FREECAD_ARCHIVE')
    if not appimage or not archive:
        pytest.skip('Set the final AppImage and official FreeCAD archive to verify managed native CAD.')
    api.app.state.cad_executor.shutdown()
    project = create(api)
    service = ProjectService(postgres_database)
    saved = seed_native_revision(service, project['id'], project['lock_version'], 4)
    head = seed_native_revision(service, project['id'], saved['lock_version'], 5)
    directory = tmp_path/'managed-profile'
    path = '/api/projects/'+project['id']
    request = dict(file_format='STEP', revision_id=saved['revision_id'], expected_version=head['lock_version'])
    with running_sidecar(postgres_database, directory, managed_runtime=True) as (_, client):
        missing = client.get('/api/cad/native-capability')
        assert missing.json()['status'] == 'UNAVAILABLE'
        refused = client.post(path+'/cad-generation', json=request)
        assert refused.status_code == 503 and refused.json()['error']['code'] == 'NATIVE_RUNTIME_MISSING'
        assert not any(item['type'] == 'NATIVE_STEP' for item in client.get(path+'/artifacts').json())
        glb = next(item for item in saved['artifacts'] if item['file_format'] == 'GLB')
        assert hashlib.sha256(client.get(glb['url']).content).hexdigest() == glb['sha256']

        for args in (['install', archive], ['verify']):
            invocation = subprocess.run([appimage, '--appimage-extract-and-run', 'cad', *args,
                                         '--data-dir', str(directory)], cwd=tmp_path,
                                        capture_output=True, text=True, timeout=250)
            assert invocation.returncode == 0, invocation.stdout + invocation.stderr
            report = json.loads(invocation.stdout)
            assert report['status'] == 'AVAILABLE'
            assert report['probe']['export_pid'] != report['probe']['reopen_pid']
            assert report['probe']['bounds_mm'] == [0, 0, 0, 20, 30, 40]
            assert report['probe']['volume_mm3'] == 24000 and report['probe']['units'] == 'mm'
        assert client.get('/api/cad/native-capability', timeout=65).json()['status'] == 'AVAILABLE'
        verified = client.post('/api/cad/native-capability/verify', timeout=65)
        assert verified.status_code == 200 and verified.json()['status'] == 'AVAILABLE'
        outputs = []
        for revision, expected_solids in ((saved, 896), (head, 908)):
            submitted = client.post(path+'/cad-generation', json=request | {'revision_id': revision['revision_id']})
            assert submitted.status_code == 202, submitted.text
            url = path+'/cad-generation/'+submitted.json()['id']
            deadline = time.monotonic()+120
            while time.monotonic() < deadline:
                artifact = client.get(url).json()
                if artifact['status'] != 'PENDING':
                    break
                time.sleep(.2)
            assert artifact['status'] == 'READY', artifact
            step = client.get(artifact['url']).content
            assert hashlib.sha256(step).hexdigest() == artifact['sha256']
            view = client.get(path+'/revisions/'+revision['revision_id']).json()
            proof = next(item for item in view['artifacts'] if item['type'] == 'NATIVE_VERIFICATION')
            report = client.get(proof['url']).json()
            assert report['geometry_quality'] == 'PASS' and report['units'] == 'mm'
            assert report['reopen']['valid'] and report['reopen']['solid_count'] == expected_solids
            assert len(report['reopen']['occurrences']) == expected_solids
            assert report['reopen']['pid'] != report['export']['pid']
            assert report['step_sha256'] == artifact['sha256']
            outputs.append((artifact['url'], step))

        # Alter only this disposable installation. An already saved STEP remains usable.
        command = directory/'native-cad/active/squashfs-root/usr/bin/freecadcmd'
        command.chmod(0o400)
        assert client.get('/api/cad/native-capability').json()['status'] == 'DAMAGED'
        assert client.post(path+'/cad-generation', json=request).status_code == 503
        for url, step in outputs:
            assert client.get(url).content == step


def test_packaged_sidecar_native_export_and_saved_reopen(api,postgres_database,tmp_path):
    if not os.environ.get('PANEL_PACKAGED_SIDECAR'):pytest.skip('Packaged sidecar not requested')
    if not os.environ.get('PANEL_NATIVE_RUNTIME'):pytest.skip('Pinned native runtime required')
    api.app.state.cad_executor.shutdown()
    project=create(api)
    service=ProjectService(postgres_database)
    saved=seed_native_revision(service,project['id'],project['lock_version'],4)
    with running_sidecar(postgres_database,tmp_path/'native') as (_,client):
        assert client.get('/api/cad/native-capability', timeout=65).json()['status']=='AVAILABLE'
        path='/api/projects/'+project['id']
        response=client.post(path+'/cad-generation',json=dict(file_format='STEP',
            revision_id=saved['revision_id'],expected_version=saved['lock_version']))
        assert response.status_code==202,response.text
        job=response.json()
        deadline=time.monotonic()+120
        while time.monotonic()<deadline:
            status=client.get(path+'/cad-generation/'+job['id']).json()
            if status['status'] in {'READY','FAILED'}:break
            time.sleep(.2)
        assert status['status']=='READY',status
        native=client.get(status['url'])
        assert native.status_code==200 and native.content.startswith(b'ISO-10303-21;')
        revision=client.get(path+'/revisions/'+saved['revision_id']).json()
        proof=next(a for a in revision['artifacts'] if a['type']=='NATIVE_VERIFICATION')
        report=client.get(proof['url']).json()
        assert report['geometry_quality']=='PASS' and report['reopen']['solid_count']==896
        assert report['export']['pid']!=report['reopen']['pid']
    with running_sidecar(postgres_database,tmp_path/'reopen') as (_,client):
        revision=client.get('/api/projects/'+project['id']+'/revisions/'+saved['revision_id'])
        assert revision.status_code==200 and revision.json()['snapshot_sha256']==saved['snapshot_sha256']


def test_packaged_parent_pipe_shutdown_ends_active_job(api,postgres_database,tmp_path):
    if not os.environ.get('PANEL_PACKAGED_SIDECAR'):pytest.skip('Packaged sidecar not requested')
    from app.services.document_service import DocumentService
    from tests.test_recompute_api import request_for
    api.app.state.cad_executor.shutdown()
    project=create(api)
    base=DocumentService(postgres_database).load(project['id'])
    with running_sidecar(postgres_database,tmp_path/'active-shutdown') as (process,client):
        response=client.post('/api/projects/'+project['id']+'/design/recompute/jobs',
            json=request_for(base),headers={'Idempotency-Key':'sidecar-shutdown'})
        assert response.status_code==202
        job=response.json()
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            state=client.get('/api/projects/'+project['id']+'/design/recompute/jobs/'+job['id']).json()
            if state['state']=='RUNNING':break
            time.sleep(.05)
        assert state['state']=='RUNNING'
        descendants=set()
        def collect(pid):
            # The queue thread spawns children; Linux exposes children per TID,
            # so inspecting only the main thread omits the actual workers.
            for path in Path(f'/proc/{pid}/task').glob('*/children'):
                try:children=path.read_text().split()
                except FileNotFoundError:continue
                for child in children:
                    child=int(child)
                    descendants.add(child)
                    collect(child)
        def worker_started():
            for pid in descendants:
                try:
                    if b'--multiprocessing-fork' in Path(f'/proc/{pid}/cmdline').read_bytes():return True
                except FileNotFoundError:pass
            return False
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            # A one-file PyInstaller bootloader has a server child; workers
            # descend from that child, not directly from Popen's outer PID.
            collect(process.pid)
            if worker_started():break
            time.sleep(.05)
        assert worker_started()
        process.stdin.close()
    deadline=time.monotonic()+3
    while time.monotonic()<deadline and any(Path(f'/proc/{pid}').exists() for pid in descendants):
        time.sleep(.05)
    assert not any(Path(f'/proc/{pid}').exists() for pid in descendants), 'Sidecar left an orphan worker/tracker'
    with postgres_database.sessions() as session:
        terminal=JobRepository(session).get(job['id'])
    assert terminal['state'] in {'FAILED','CANCELLED'}
    assert DocumentService(postgres_database).load(project['id'])==base
