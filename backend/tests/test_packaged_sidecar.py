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
def running_sidecar(database, directory):
    configured=os.environ.get('PANEL_PACKAGED_SIDECAR')
    if not configured:
        pytest.skip('Set PANEL_PACKAGED_SIDECAR to the newly built Linux sidecar')
    binary=Path(configured).resolve()
    assert binary.is_file()
    directory.mkdir()
    # Share only this fixture's managed assets, never the user's application data.
    (directory/'assets').symlink_to(database.settings.asset_root, target_is_directory=True)
    with socket.socket() as probe:
        probe.bind(('127.0.0.1',0))
        port=probe.getsockname()[1]
    env={k:v for k,v in os.environ.items() if k in (
        'PATH','LANG','LC_ALL','TZ','PGUSER','PGHOST','PGPORT','PGPASSWORD','PGPASSFILE','PANEL_NATIVE_RUNTIME')}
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


def test_packaged_sidecar_native_export_and_saved_reopen(api,postgres_database,tmp_path):
    if not os.environ.get('PANEL_PACKAGED_SIDECAR'):pytest.skip('Packaged sidecar not requested')
    if not os.environ.get('PANEL_NATIVE_RUNTIME'):pytest.skip('Pinned native runtime required')
    api.app.state.cad_executor.shutdown()
    project=create(api)
    service=ProjectService(postgres_database)
    saved=seed_native_revision(service,project['id'],project['lock_version'],4)
    with running_sidecar(postgres_database,tmp_path/'native') as (_,client):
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
