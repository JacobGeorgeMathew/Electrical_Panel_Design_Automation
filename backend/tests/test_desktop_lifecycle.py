"""Opt-in real AppImage/X11 lifecycle tests on an isolated profile and display."""
from contextlib import contextmanager
from datetime import timedelta
import fcntl
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
from threading import Thread
import time
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import create_engine, func, select, text, update

from app.persistence import models as tables
from app.persistence.jobs import JobRepository
from app.services.project_service import ProjectService
from tests.test_desktop_setup import close_x11_window, db_command, desktop_case
from tests.test_native_cad import seed_native_revision


TITLE = '^electrical-panel-design-software$'
PORT = ('127.0.0.1', 8731)


def until(condition, seconds=30):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = condition()
        if result:
            return result
        time.sleep(.08)
    pytest.fail(f'Desktop lifecycle deadline expired in {condition.__name__}')


def ready():
    try:
        return httpx.get('http://127.0.0.1:8731/ready', timeout=.5, trust_env=False)
    except httpx.TransportError:
        return None


def port_free():
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind(PORT)
        except OSError:
            return False
    return True


def lock_free(profile):
    with (profile/'desktop.lock').open('r+') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
    return True


def proc_field(pid, field):
    try:
        for line in Path(f'/proc/{pid}/status').read_text().splitlines():
            name, _, value = line.partition(':')
            if name == field:
                return value.strip()
    except FileNotFoundError:
        pass
    return None


def process_gone(pid):
    return proc_field(pid, 'State') is None


def children(pid):
    result = set()
    for task in Path(f'/proc/{pid}/task').glob('*/children'):
        try:
            result.update(int(value) for value in task.read_text().split())
        except FileNotFoundError:
            pass
    return result


def descendants(pid):
    remaining = children(pid)
    result = set()
    while remaining:
        child = remaining.pop()
        result.add(child)
        remaining.update(children(child) - result)
    return result


def window_of(pid):
    result = subprocess.run(['xdotool', 'search', '--all', '--onlyvisible', '--pid', str(pid),
                             '--name', TITLE], capture_output=True, text=True)
    return result.stdout.splitlines()[0] if result.returncode == 0 else None


class Desktop:
    def __init__(self, process, log):
        self.process, self.log = process, log

    def marker(self, pattern):
        return until(lambda: re.search(pattern, self.log.read_text(errors='replace')))

    def owned(self):
        supervisor = int(self.marker(r'supervisor started pid=(\d+)')[1])
        bootloader = int(self.marker(r'backend started pid=(\d+)')[1])
        api = int(self.marker(r'Started server process \[(\d+)\]')[1])
        desktop = int(proc_field(supervisor, 'PPid'))
        assert bootloader in children(supervisor)
        assert api == bootloader or api in descendants(bootloader)
        return desktop, supervisor, bootloader, api

    def close(self, pid):
        close_x11_window(until(lambda: window_of(pid)))
        assert self.process.wait(timeout=155) == 0


@pytest.fixture
def pilot(tmp_path):
    configured = os.environ.get('PANEL_PART2C_APPIMAGE')
    if not configured or not os.environ.get('DISPLAY'):
        pytest.skip('Set PANEL_PART2C_APPIMAGE and use an isolated X11 display.')
    assert port_free(), 'The pilot listener must be free before this test.'
    appimage = Path(configured).resolve()
    assert appimage.is_file()
    extracted = os.environ.get('PANEL_PART2C_EXTRACTED')
    app_run = Path(extracted).resolve().parents[1]/'AppRun' if extracted else None

    @contextmanager
    def launch(name, *, data_home=None, binary=None):
        data_home = data_home or tmp_path / name
        env = {key: os.environ[key] for key in ('PATH', 'LANG', 'LC_ALL', 'HOME', 'DISPLAY', 'XAUTHORITY',
               'DBUS_SESSION_BUS_ADDRESS', 'PANEL_NATIVE_RUNTIME') if key in os.environ}
        if 'PANEL_NATIVE_RUNTIME' in env:
            env['PANEL_NATIVE_RUNTIME'] = str(Path(env['PANEL_NATIVE_RUNTIME']).resolve())
        extraction = tmp_path/f'{name}-extraction'
        extraction.mkdir(mode=0o700)
        env.update(XDG_DATA_HOME=str(data_home), XDG_CONFIG_HOME=str(tmp_path/f'{name}-config'),
                   XDG_CACHE_HOME=str(tmp_path/f'{name}-cache'), XDG_STATE_HOME=str(tmp_path/f'{name}-state'),
                   TMPDIR=str(extraction), GDK_BACKEND='x11')
        # Use the exact extracted AppRun for parallel launches. Separate cold
        # extraction and competing AppImage caches obscure the startup timing.
        command = [str(binary or app_run)] if binary or app_run else [str(appimage), '--appimage-extract-and-run']
        logfile = tmp_path/f'{name}.log'
        with logfile.open('wb') as stream, subprocess.Popen(command, cwd=tmp_path, env=env,
                stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT, start_new_session=True) as process:
            try:
                yield Desktop(process, logfile)
            finally:
                if process.poll() is None:
                    # The test alone owns this outer launch group. The detached
                    # supervisor receives EOF and observes its own descendants.
                    os.killpg(process.pid, signal.SIGTERM)
                    process.wait(timeout=155)
    return launch


def test_packaged_profile_lock_collision_and_rapid_relaunch(pilot, tmp_path):
    profile = tmp_path/'same'/'com.jacob.panelstudio'
    with pilot('first', data_home=profile.parent) as first, pilot('second', data_home=profile.parent) as second:
        first_log = lambda: first.log.read_text(errors='replace') + second.log.read_text(errors='replace')
        until(lambda: 'PROFILE_ALREADY_OPEN' in first_log() and 'backend started pid=' in first_log())
        assert first_log().count('backend started pid=') == 1
        winner = first if 'backend started pid=' in first.log.read_text(errors='replace') else second
        desktop, supervisor, bootloader, api = winner.owned()
        response = until(ready)
        assert response.status_code == 503 and response.json()['code'] == 'PROFILE_REQUIRED'
        assert re.fullmatch(r'[0-9a-f]{64}', response.headers['X-Panel-Desktop'])
        assert not lock_free(profile)
        proof = response.headers['X-Panel-Desktop']
        with pilot('different') as different:
            different.marker('BACKEND_PORT_COLLISION')
            assert 'backend started' not in different.log.read_text(errors='replace')
        winner.close(desktop)
        assert all(process_gone(pid) for pid in (desktop, supervisor, bootloader, api))
        assert port_free() and lock_free(profile)
    with pilot('relaunch', data_home=profile.parent) as relaunched:
        desktop, *_ = relaunched.owned()
        assert until(ready).headers['X-Panel-Desktop'] != proof
        relaunched.close(desktop)
    assert port_free() and (profile/'desktop.lock').is_file()


def test_packaged_collision_sends_no_requests_to_an_unrelated_server(pilot):
    requests = []

    class Pretender(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"READY"}')

    with ThreadingHTTPServer(PORT, Pretender) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            with pilot('collision') as desktop:
                desktop.marker('BACKEND_PORT_COLLISION')
                time.sleep(.5)
                assert requests == [] and thread.is_alive()
        finally:
            server.shutdown()
            thread.join()


def test_packaged_development_backend_collision(pilot, tmp_path):
    env = dict(os.environ, PANEL_LOCAL_MODE='development', PANEL_DATA_DIR=str(tmp_path/'dev'))
    for name in ('DATABASE_URL', 'PANEL_DATABASE_URL'):
        env.pop(name, None)
    with (tmp_path/'dev.log').open('wb') as log, subprocess.Popen([sys.executable, '-m', 'uvicorn',
            'app.main:app', '--host', PORT[0], '--port', str(PORT[1])], env=env, stdout=log, stderr=log) as dev:
        try:
            assert 'X-Panel-Desktop' not in until(ready).headers
            with pilot('dev-collision') as desktop:
                desktop.marker('BACKEND_PORT_COLLISION')
                assert dev.poll() is None
        finally:
            dev.terminate()
            dev.wait(timeout=10)


def test_missing_sidecar_releases_acquired_resources(pilot, tmp_path):
    extracted = os.environ.get('PANEL_PART2C_EXTRACTED')
    if not extracted:
        pytest.skip('Set PANEL_PART2C_EXTRACTED to the final AppImage executable directory.')
    executable = Path(extracted).resolve()/'app'
    standalone = tmp_path/executable.name
    shutil.copy2(executable, standalone)
    profile = tmp_path/'no-sidecar'/'com.jacob.panelstudio'
    with pilot('no-sidecar', binary=standalone) as desktop:
        desktop.marker('BACKEND_START_FAILED')
        assert port_free() and lock_free(profile)
    with pilot('retry-start', data_home=profile.parent) as desktop:
        pid, *_ = desktop.owned()
        assert until(ready).json()['code'] == 'PROFILE_REQUIRED'
        desktop.close(pid)
    assert port_free() and lock_free(profile)


@pytest.mark.parametrize('target', ['desktop', 'sidecar'])
def test_packaged_crash_keeps_ownership_through_cleanup(pilot, tmp_path, target):
    profile = tmp_path/target/'com.jacob.panelstudio'
    with pilot(target) as running:
        desktop, supervisor, bootloader, api = running.owned()
        initial = until(ready).headers['X-Panel-Desktop']
        os.kill(desktop if target == 'desktop' else bootloader, signal.SIGKILL)
        running.marker('owned process tree exited')
        assert process_gone(bootloader) and process_gone(api)
        if target == 'sidecar':
            assert not port_free() and not lock_free(profile)
            running.close(desktop)
    until(port_free)
    assert lock_free(profile)
    with pilot('after-crash', data_home=profile.parent) as running:
        desktop, *_ = running.owned()
        assert until(ready).headers['X-Panel-Desktop'] != initial
        running.close(desktop)


def test_packaged_unresponsive_sidecar_is_forced_at_deadline(pilot, tmp_path):
    if os.environ.get('PANEL_PART2C_FORCE_SHUTDOWN') != '1':
        pytest.skip('Set PANEL_PART2C_FORCE_SHUTDOWN=1 for the real 140-second timeout.')
    profile = tmp_path/'refusal'/'com.jacob.panelstudio'
    with pilot('refusal') as running:
        desktop, supervisor, bootloader, api = running.owned()
        until(ready)
        os.kill(bootloader, signal.SIGSTOP)
        os.kill(api, signal.SIGSTOP)
        try:
            started = time.monotonic()
            running.close(desktop)
            assert 139 <= time.monotonic() - started < 153
            running.marker('backend shutdown deadline')
            running.marker('owned process tree exited')
            assert all(process_gone(pid) for pid in (supervisor, bootloader, api))
            assert port_free() and lock_free(profile)
        finally:
            # Rescue only the exact owned, stopped children if a test assertion fails.
            if proc_field(api, 'PPid') == str(bootloader):
                os.kill(api, signal.SIGCONT)
            if proc_field(bootloader, 'PPid') == str(supervisor):
                os.kill(bootloader, signal.SIGCONT)


def job_state(database, job_id):
    with database.sessions() as session:
        return JobRepository(session).get(job_id)


def artifact_row(database, job):
    with database.sessions() as session:
        return session.execute(select(tables.generated_artifacts).where(
            tables.generated_artifacts.c.id == job['id'])).mappings().one()


def artifact_hash(service, row):
    return hashlib.sha256(service.assets.verified_path(
        row['storage_key'], row['sha256'], row['byte_size']).read_bytes()).hexdigest()


def expire(database, job):
    with database.sessions.begin() as session:
        session.execute(update(tables.jobs).where(tables.jobs.c.id == job['id'],
            tables.jobs.c.lease_token == job['lease_token']).values(
                lease_expires_at=func.clock_timestamp()-timedelta(seconds=1)))


def step_worker(supervisor):
    return next((pid for pid in descendants(supervisor) if proc_field(pid, 'Name') == 'freecadcmd'), None)


def configured_profile(case):
    from app.main import create_app
    from app.security.local_session import LocalSession
    from tests.local_client import LocalClient
    from tests.test_postgres import create
    db_command(case, 'setup', appimage=True)
    database = case[4]
    app = create_app(database, local_session=LocalSession(mode='development'))
    with LocalClient(app) as client:
        app.state.cad_executor.shutdown()
        return create(client)


def ready_profile():
    response = ready()
    return response is not None and response.status_code == 200 and 'X-Panel-Desktop' in response.headers


def assert_completed(database, service, job, *, solids):
    assert job['state'] == 'SUCCEEDED' and job['lease_owner'] is None and job['lease_token'] is None
    row = artifact_row(database, job)
    assert row['generation_status'] == 'READY'
    assert artifact_hash(service, row) == row['sha256'] == job['result']['sha256']
    import json
    proof = next(artifact for artifact in service.load_revision(str(job['project_id']),
        str(job['revision_id']))['artifacts'] if artifact['type'] == 'NATIVE_VERIFICATION')
    with database.sessions() as session:
        proof_row = session.execute(select(tables.generated_artifacts).where(
            tables.generated_artifacts.c.id == proof['id'])).mappings().one()
    report = json.loads(service.assets.verified_path(proof_row['storage_key'], proof_row['sha256'],
                                                     proof_row['byte_size']).read_bytes())
    assert report['reopen']['solid_count'] == solids and report['reopen']['valid']
    assert report['geometry_quality'] == 'PASS' and report['reopen']['pid'] != report['export']['pid']
    return row


def test_native_step_drains_and_crashed_step_retries_without_overwriting(pilot, desktop_case):
    if not os.environ.get('PANEL_NATIVE_RUNTIME'):
        pytest.skip('Set PANEL_NATIVE_RUNTIME to the verified reference extraction.')
    project = configured_profile(desktop_case)
    profile = desktop_case[2]
    database = desktop_case[4]
    service = ProjectService(database, executor=object())
    historical = seed_native_revision(service, project['id'], project['lock_version'], 4)
    current = seed_native_revision(service, project['id'], historical['lock_version'], 5)
    prior = service.queue_native_artifact(project['id'], historical, current['lock_version'])
    with pilot('native-drain', data_home=profile.parent) as running:
        desktop, supervisor, bootloader, api = running.owned()
        until(ready_profile)
        worker = until(lambda: step_worker(supervisor), seconds=45)
        assert job_state(database, prior['id'])['state'] == 'RUNNING'
        running.close(desktop)
        assert all(process_gone(pid) for pid in (worker, supervisor, bootloader, api))
        assert port_free() and lock_free(profile)
    verified = assert_completed(database, service, job_state(database, prior['id']), solids=896)
    digest = verified['sha256']

    pending = service.queue_native_artifact(project['id'], current, current['lock_version'])
    with pilot('native-crash', data_home=profile.parent) as crashing:
        desktop, supervisor, bootloader, api = crashing.owned()
        worker = until(lambda: step_worker(supervisor), seconds=45)
        old = job_state(database, pending['id'])
        assert old['state'] == 'RUNNING' and old['lease_token']
        os.kill(bootloader, signal.SIGKILL)
        crashing.marker('owned process tree exited')
        assert all(process_gone(pid) for pid in (worker, bootloader, api))
        assert not port_free() and not lock_free(profile)
        assert job_state(database, pending['id'])['lease_token'] == old['lease_token']
        partial = artifact_row(database, old)
        assert partial['generation_status'] == 'PENDING' and partial['storage_key'] is None
        assert artifact_hash(service, verified) == digest
        crashing.close(desktop)
    until(port_free)
    expire(database, old)

    with pilot('native-recovery', data_home=profile.parent) as restarted:
        desktop, supervisor, bootloader, api = restarted.owned()
        worker = until(lambda: step_worker(supervisor), seconds=45)
        new = job_state(database, pending['id'])
        assert new['state'] == 'RUNNING' and new['attempts'] == 2 and new['lease_token'] != old['lease_token']
        restarted.close(desktop)
        assert all(process_gone(pid) for pid in (worker, bootloader, api))
        assert port_free() and lock_free(profile)
    assert_completed(database, service, job_state(database, pending['id']), solids=908)
    assert artifact_hash(service, verified) == digest


def test_packaged_native_worker_crash_keeps_the_backend_available(pilot, desktop_case):
    if not os.environ.get('PANEL_NATIVE_RUNTIME'):
        pytest.skip('Set PANEL_NATIVE_RUNTIME to the verified reference extraction.')
    project = configured_profile(desktop_case)
    profile, database = desktop_case[2], desktop_case[4]
    service = ProjectService(database, executor=object())
    revision = seed_native_revision(service, project['id'], project['lock_version'], 4)
    original_preview = next(item for item in revision['artifacts'] if item['file_format'] == 'GLB')
    job = service.queue_native_artifact(project['id'], revision, revision['lock_version'])
    with pilot('native-orphan', data_home=profile.parent) as running:
        desktop, supervisor, bootloader, api = running.owned()
        initial = until(ready).headers['X-Panel-Desktop']
        native = until(lambda: step_worker(supervisor), seconds=45)
        parent = int(proc_field(native, 'PPid'))
        assert {parent, native} <= descendants(supervisor)
        assert parent not in (supervisor, bootloader, api)
        assert job_state(database, job['id'])['state'] == 'RUNNING'
        os.kill(parent, signal.SIGKILL)
        failed = until(lambda: row if (row := job_state(database, job['id']))['state'] == 'FAILED' else None)
        until(lambda: process_gone(native))
        assert failed['lease_token'] is None and failed['attempts'] == 1
        partial = artifact_row(database, failed)
        assert partial['generation_status'] == 'FAILED' and partial['storage_key'] is None
        assert until(ready).headers['X-Panel-Desktop'] == initial
        preview = httpx.get(f'http://127.0.0.1:8731{original_preview["url"]}', trust_env=False)
        assert hashlib.sha256(preview.content).hexdigest() == original_preview['sha256']
        running.close(desktop)


def test_packaged_database_outage_during_close(pilot, desktop_case):
    project = configured_profile(desktop_case)
    profile, database, runtime = desktop_case[2], desktop_case[4], desktop_case[5]
    saved = None
    interrupted = None
    if os.environ.get('PANEL_NATIVE_RUNTIME'):
        service = ProjectService(database, executor=object())
        saved = seed_native_revision(service, project['id'], project['lock_version'], 4)
        step = service.queue_native_artifact(project['id'], saved, saved['lock_version'])
    assert runtime.username.startswith('panel_')
    admin = create_engine(runtime.set(username=os.environ['PGUSER'], database='postgres'),
                          isolation_level='AUTOCOMMIT', hide_parameters=True)
    try:
        with admin.connect() as control, pilot('database-close', data_home=profile.parent) as running:
            try:
                desktop, supervisor, bootloader, api = running.owned()
                until(ready_profile)
                owned_worker = None
                if saved:
                    owned_worker = until(lambda: step_worker(supervisor), seconds=45)
                    interrupted = job_state(database, step['id'])
                    assert interrupted['state'] == 'RUNNING'
                control.exec_driver_sql(f'ALTER ROLE "{runtime.username}" NOLOGIN')
                control.execute(text('SELECT pg_terminate_backend(pid) FROM pg_stat_activity '
                    'WHERE datname=:database AND usename=:role'), {'database':runtime.database, 'role':runtime.username})
                until(lambda: (response := ready()) is not None and response.json()['code'] == 'DATABASE_UNAVAILABLE')
                running.close(desktop)
                assert all(process_gone(pid) for pid in (supervisor, bootloader, api))
                assert port_free() and lock_free(profile)
                if owned_worker:
                    assert process_gone(owned_worker)
                    assert artifact_row(database, interrupted)['storage_key'] is None
                    assert job_state(database, step['id'])['lease_token'] == interrupted['lease_token']
            finally:
                control.exec_driver_sql(f'ALTER ROLE "{runtime.username}" LOGIN')
        with database.sessions() as session:
            assert session.scalar(select(func.count()).select_from(tables.projects)) == 1
        if interrupted:
            expire(database, interrupted)
            with pilot('database-recovery', data_home=profile.parent) as running:
                desktop, supervisor, *_ = running.owned()
                until(lambda: step_worker(supervisor), seconds=45)
                running.close(desktop)
            completed = job_state(database, step['id'])
            assert completed['attempts'] == 2
            assert_completed(database, service, completed, solids=896)
    finally:
        admin.dispose()


def test_packaged_recompute_crash_leaves_the_document_and_retries_once(pilot, desktop_case):
    from app.models.recompute import RecomputeRequest
    from app.services.document_service import DocumentService
    from app.services.recompute_jobs import submit
    from tests.test_recompute_api import request_for
    project = configured_profile(desktop_case)
    profile, database = desktop_case[2], desktop_case[4]
    base = DocumentService(database).load(project['id'])
    job = submit(database, project['id'], RecomputeRequest.model_validate(request_for(base)), str(uuid4()))
    with pilot('recompute-crash', data_home=profile.parent) as running:
        desktop, supervisor, bootloader, api = running.owned()
        old = until(lambda: row if (row := job_state(database, job['id']))['state'] == 'RUNNING' else None)
        owned = descendants(supervisor)
        os.kill(bootloader, signal.SIGKILL)
        running.marker('owned process tree exited')
        assert all(process_gone(pid) for pid in owned)
        running.close(desktop)
    assert DocumentService(database).load(project['id']) == base
    assert job_state(database, job['id'])['lease_token'] == old['lease_token']
    expire(database, old)
    with pilot('recompute-retry', data_home=profile.parent) as restarted:
        desktop, *_ = restarted.owned()
        result = until(lambda: row if (row := job_state(database, job['id']))['state'] == 'SUCCEEDED' else None,
                       seconds=80)
        assert result['attempts'] == 2 and result['lease_token'] is None
        assert result['result']['response']['status'] == 'REVIEW_REQUIRED'
        restarted.close(desktop)
    assert DocumentService(database).load(project['id']) == base
    assert port_free() and lock_free(profile)
