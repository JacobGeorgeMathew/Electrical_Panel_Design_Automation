"""Part 2A acceptance against the AppImage-extracted backend and owned databases."""

from contextlib import contextmanager
import ctypes as C
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import time
from uuid import uuid4

import httpx
import pytest
from alembic import command
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError

from app.persistence.config import Settings
from app.persistence.database import Database
from app.persistence.manage import alembic_config, initialize
from app.services.project_service import ProjectService
from tests.historical_publication import seed_historical_revision
from tests.test_postgres import VALUES, checked, create


@pytest.fixture
def desktop_case(tmp_path):
    if os.environ.get('PANEL_PART2A_TESTS') != '1':
        pytest.skip('Run only against the explicitly enabled isolated Part 2A PostgreSQL server.')
    owner = Settings.load().url
    admin = create_engine(owner.set(database='postgres'), isolation_level='AUTOCOMMIT', hide_parameters=True)
    suffix = uuid4().hex
    database_name, login, owner_role = (f'panel_setup_{suffix}', f'panel_runtime_{suffix}',
                                       f'panel_owner_{suffix}')
    profile = tmp_path / 'xdg-data' / 'com.jacob.panelstudio'
    profile.parent.mkdir(mode=0o700)
    try:
        with admin.connect() as conn:
            conn.exec_driver_sql(f'CREATE ROLE {login} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE')
            conn.exec_driver_sql(f'CREATE ROLE {owner_role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE')
            conn.exec_driver_sql(f'CREATE DATABASE {database_name} OWNER {owner_role}')
        owner = owner.set(database=database_name, username=owner_role, password=None)
        transport = {key.lower().removeprefix('pg'): os.environ[key] for key in ('PGHOST', 'PGPORT')
                     if key in os.environ}
        owner = owner.update_query_dict(transport)
        runtime = owner.set(username=login, password=None)
        settings = replace(Settings.load(), url=owner, asset_root=profile / 'assets')
        connection_file = tmp_path / 'connections.json'
        connection_file.touch(mode=0o600)
        connection_file.write_text(json.dumps({'owner_url': owner.render_as_string(hide_password=False),
                                               'runtime_url': runtime.render_as_string(hide_password=False)}))
        binary = os.environ.get('PANEL_PART2A_SIDECAR')
        command = [str(Path(binary).resolve())] if binary else [sys.executable, str(
            Path(__file__).resolve().parents[1] / 'desktop_main.py')]
        environment = {key: os.environ[key] for key in ('HOME', 'LANG', 'LC_ALL', 'PATH', 'TMPDIR') if key in os.environ}
        environment['PANEL_LOCAL_MODE'] = 'development'
        native = os.environ.get('PANEL_NATIVE_RUNTIME')
        if native:
            environment['PANEL_NATIVE_RUNTIME'] = native
        owner_db = Database(settings)
        try:
            yield command, environment, profile, connection_file, owner_db, runtime
        finally:
            owner_db.close()
    finally:
        with admin.connect() as conn:
            conn.exec_driver_sql(f'DROP DATABASE IF EXISTS {database_name} WITH (FORCE)')
            conn.exec_driver_sql(f'DROP ROLE IF EXISTS {login}')
            conn.exec_driver_sql(f'DROP ROLE IF EXISTS {owner_role}')
        admin.dispose()


def command_for(case, action, *extra, appimage=False):
    command, _, profile, credentials, _, _ = case
    if appimage:
        command = [str(Path(os.environ['PANEL_PART2A_APPIMAGE']).resolve()), '--appimage-extract-and-run']
    args = [*command, 'db', action, '--data-dir', str(profile), *extra]
    if action == 'setup':
        args += ['--connection-file', str(credentials)]
    return args


def db_command(case, action, *extra, error=None, appimage=False):
    _, env, profile, _, _, _ = case
    result = subprocess.run(command_for(case, action, *extra, appimage=appimage), cwd=profile.parent, env=env,
                            capture_output=True, text=True, timeout=90)
    assert result.returncode == (1 if error else 0), (result.stdout, result.stderr)
    output = json.loads(result.stdout.splitlines()[-1])
    assert output['status'] == ('NOT_READY' if error else 'READY'), output
    if error:
        assert output['code'] == error, output
    return output


@contextmanager
def sidecar(case):
    command, env, profile, _, _, _ = case
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
    args = [*command, '--data-dir', str(profile), '--profile-required', '--exit-on-stdin-close', '--port', str(port)]
    with subprocess.Popen(args, cwd=profile.parent, env=env, stdin=subprocess.PIPE,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
        try:
            with httpx.Client(base_url=f'http://127.0.0.1:{port}', headers={'Origin': 'http://localhost:3000'},
                              timeout=5) as api:
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    assert process.poll() is None, 'Sidecar exited before health became available.'
                    try:
                        if api.get('/health').status_code == 200:
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(.1)
                else:
                    pytest.fail('Sidecar health timed out.')
                bootstrap = api.post('/api/local-session', headers={'X-Panel-Bootstrap': '1'})
                api.headers['X-Panel-Session'] = checked(bootstrap)['token']
                yield api
        finally:
            process.stdin.close()
            try:
                assert process.wait(timeout=15) == 0
            except subprocess.TimeoutExpired:
                process.kill()
                pytest.fail('Sidecar failed to exit cleanly after stdin EOF.')


def test_blank_setup_runtime_save_and_reopen(desktop_case):
    case = desktop_case
    db_command(case, 'status', error='PROFILE_REQUIRED')
    with sidecar(case) as api:
        assert checked(api.get('/ready'), 503)['code'] == 'PROFILE_REQUIRED'
        assert checked(api.get('/api/projects'), 503)['error']['code'] == 'PROFILE_REQUIRED'
    initial = db_command(case, 'setup')
    db_command(case, 'status')
    db_command(case, 'verify')
    runtime = create_engine(case[-1], hide_parameters=True)
    try:
        with runtime.connect() as conn:
            assert conn.scalar(text('SELECT count(*) FROM projects')) == 0
        with pytest.raises(ProgrammingError, match='permission denied'), runtime.begin() as conn:
            conn.execute(text('UPDATE component_versions SET specification = specification'))
        with pytest.raises(ProgrammingError, match='permission denied'), runtime.begin() as conn:
            conn.execute(text('UPDATE desktop_profile_binding SET ready_schema = ready_schema'))
    finally:
        runtime.dispose()
    with sidecar(case) as api:
        assert checked(api.get('/ready'))['status'] == 'READY'
        project = create(api)
        key = project['id']
        project = checked(api.put(f'/api/projects/{key}/answers', json={
            'expected_version': project['lock_version'], 'answers': VALUES}))
        # Keep the established synthetic publication scenario and its production artifact path.
        test_writer = Database(replace(case[-2].settings, url=case[-1]))
        try:
            design = seed_historical_revision(ProjectService(test_writer), key, expected_version=project['lock_version'])
        finally:
            test_writer.close()
        preview = next(item for item in design['artifacts'] if item['file_format'] == 'GLB')
        artifact = api.get(preview['url'])
        assert artifact.status_code == 200
        assert hashlib.sha256(artifact.content).hexdigest() == preview['sha256']
        catalog = checked(api.get('/api/components/MCB_16A_1P_10KA'))
        assert catalog['cad_models'][0]['assets'][0]['status'] == 'READY'
        working = checked(api.post('/api/projects', json={
            'name': 'Restricted-role recompute', 'requirements': {'num_feeders': 5}}), 201)
        document_path = f"/api/v1/projects/{working['id']}/document"
        document = checked(api.get(document_path))['document']
        design_path = f"/api/projects/{working['id']}/design"
        job_path = design_path + '/recompute/jobs'
        submitted = checked(api.post(job_path, headers={'Idempotency-Key': str(uuid4())}, json={
            'document_id': document['document_id'], 'expected_version': document['lock_version'],
            'expected_document_sequence': document['document_sequence']}), 202)
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            job = checked(api.get(f"{job_path}/{submitted['id']}"))
            if job['state'] in {'SUCCEEDED', 'FAILED', 'CANCELLED'}:
                break
            time.sleep(.25)
        assert job['state'] == 'SUCCEEDED', job
        checked(api.post(design_path + '/generation-proposal/accept', json=job['result']['response']['batch'],
                         headers={'Idempotency-Key': str(uuid4())}))
        accepted = checked(api.get(document_path))
        document = accepted['document']
        saved = checked(api.put(document_path, json={
            'document_id': document['document_id'], 'expected_version': document['lock_version'],
            'expected_document_sequence': document['document_sequence'],
            'requirements': accepted['snapshots']['requirements'], 'configuration': document['configuration']}))
    assert db_command(case, 'setup')['profile_id'] == initial['profile_id']
    with sidecar(case) as api:
        reopened = checked(api.get(f'/api/projects/{key}/design'))
        assert reopened['revision_id'] == design['revision_id'] and reopened['pdm'] == design['pdm']
        assert api.get(preview['url']).content == artifact.content
        assert checked(api.get(document_path))['content_sha256'] == saved['content_sha256']
    db_command(case, 'verify')


def test_partially_initialized_setup(desktop_case):
    owner = desktop_case[-2]
    command.upgrade(alembic_config(owner.settings.url), '0008_jobs')
    db_command(desktop_case, 'setup')
    db_command(desktop_case, 'verify')


def test_frozen_baseline_and_explicit_demo_import(desktop_case):
    owner = desktop_case[-2]
    baseline = Path(__file__).resolve().parents[1] / 'migrations/versions/0001_baseline.sql'
    with owner.engine.begin() as conn:
        conn.exec_driver_sql(baseline.read_text())
    db_command(desktop_case, 'setup', '--sample-projects')
    with owner.engine.connect() as conn:
        assert conn.scalar(text('SELECT count(*) FROM projects')) > 0
    db_command(desktop_case, 'verify')


def test_unsupported_newer_schema(desktop_case):
    initialize(desktop_case[-2])
    with desktop_case[-2].engine.begin() as conn:
        conn.execute(text("UPDATE alembic_version SET version_num='9999_future'"))
    db_command(desktop_case, 'setup', error='DATABASE_SCHEMA_INCOMPATIBLE')
    assert not (desktop_case[2] / 'profile.json').exists()
    with desktop_case[-2].engine.connect() as conn:
        assert conn.scalar(text('SELECT version_num FROM alembic_version')) == '9999_future'


def test_interrupted_setup_can_retry(desktop_case):
    case = desktop_case
    initialize(case[-2])
    with case[-2].engine.begin() as conn:
        conn.execute(text('LOCK TABLE public.components IN ACCESS EXCLUSIVE MODE'))
        # A catalog read blocks after setup has paired the database and asset root.
        with subprocess.Popen(command_for(case, 'setup'), cwd=case[2].parent, env=case[1],
                              start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as job:
            try:
                deadline = time.monotonic() + 25
                with case[-2].engine.connect().execution_options(isolation_level='AUTOCOMMIT') as observer:
                    while time.monotonic() < deadline:
                        assert job.poll() is None, 'Setup exited before reaching the interruption point.'
                        if observer.scalar(text('''SELECT EXISTS (SELECT FROM pg_stat_activity
                            WHERE datname = current_database() AND wait_event_type = 'Lock'
                            AND query ILIKE '%components%')''')):
                            break
                        time.sleep(.05)
                    else:
                        pytest.fail('Setup did not reach the blocked catalog operation.')
                db_command(case, 'status', error='DATABASE_SETUP_INCOMPLETE')
            finally:
                if job.poll() is None:
                    os.killpg(job.pid, signal.SIGKILL)
                    job.wait(timeout=10)
    db_command(case, 'setup')
    db_command(case, 'verify')


def test_asset_profile_mismatch_blocks_startup(desktop_case):
    db_command(desktop_case, 'setup')
    (desktop_case[2] / 'assets' / '.panelstudio-profile').write_text(json.dumps(str(uuid4())))
    db_command(desktop_case, 'status', error='ASSET_PROFILE_MISMATCH')
    with sidecar(desktop_case) as api:
        assert checked(api.get('/ready'), 503)['code'] == 'ASSET_PROFILE_MISMATCH'


def test_database_profile_mismatch_blocks_startup(desktop_case):
    db_command(desktop_case, 'setup')
    with desktop_case[-2].engine.begin() as owner:
        owner.execute(text('UPDATE desktop_profile_binding SET profile_id = :profile_id'),
                      {'profile_id': uuid4()})
    db_command(desktop_case, 'status', error='DATABASE_PROFILE_MISMATCH')
    with sidecar(desktop_case) as api:
        assert checked(api.get('/ready'), 503)['code'] == 'DATABASE_PROFILE_MISMATCH'


def test_restricted_profile_native_catalog_import(desktop_case):
    if not os.environ.get('PANEL_NATIVE_RUNTIME'):
        pytest.skip('The separately provisioned pinned FreeCAD runtime is required.')
    from app.geometry.native_worker import NativeKernel
    from tests.test_native_cad import coupon

    db_command(desktop_case, 'setup')
    with desktop_case[-2].engine.connect() as owner:
        model = owner.scalar(text("SELECT id FROM cad_models WHERE code = 'PROTO_MCB_16A_1P_10KA'"))
    assert model is not None
    step = NativeKernel().assembly(coupon())['files']['model.step']
    with sidecar(desktop_case) as api:
        result = checked(api.post(f'/api/catalog/cad-models/{model}/step', content=step,
                                  params={'origin_x': 0, 'origin_y': 0, 'origin_z': 0,
                                          'alignment_confirmed': 'true'}), 201)
        assert result['status'] == 'DRAFT'
    db_command(desktop_case, 'verify')


def test_appimage_cli_dispatch(desktop_case):
    if not os.environ.get('PANEL_PART2A_APPIMAGE'):
        pytest.skip('Set PANEL_PART2A_APPIMAGE to exercise the final AppImage entry point.')
    db_command(desktop_case, 'status', error='PROFILE_REQUIRED', appimage=True)
    setup = db_command(desktop_case, 'setup', appimage=True)
    assert db_command(desktop_case, 'verify', appimage=True)['profile_id'] == setup['profile_id']


def close_x11_window(window):
    """Send the normal close protocol directly on the isolated Xvfb display."""
    class ClientMessage(C.Structure):
        _fields_ = [('kind', C.c_int), ('serial', C.c_ulong), ('send_event', C.c_int),
                    ('display', C.c_void_p), ('window', C.c_ulong), ('message_type', C.c_ulong),
                    ('format', C.c_int), ('data', C.c_long * 5)]

    class XEvent(C.Union):
        _fields_ = [('client', ClientMessage), ('padding', C.c_long * 24)]

    xlib = C.CDLL('libX11.so.6')
    xlib.XOpenDisplay.argtypes = [C.c_char_p]
    xlib.XOpenDisplay.restype = C.c_void_p
    xlib.XInternAtom.argtypes = [C.c_void_p, C.c_char_p, C.c_int]
    xlib.XInternAtom.restype = C.c_ulong
    xlib.XSendEvent.argtypes = [C.c_void_p, C.c_ulong, C.c_int, C.c_long, C.POINTER(XEvent)]
    xlib.XCloseDisplay.argtypes = [C.c_void_p]
    display = xlib.XOpenDisplay(None)
    assert display
    try:
        event = XEvent()
        event.client = ClientMessage(kind=33, display=display, window=int(window), format=32,
                                     message_type=xlib.XInternAtom(display, b'WM_PROTOCOLS', 0))
        event.client.data[0] = xlib.XInternAtom(display, b'WM_DELETE_WINDOW', 0)
        assert xlib.XSendEvent(display, int(window), 0, 0, C.byref(event)) != 0
    finally:
        xlib.XCloseDisplay(display)


def test_appimage_gui_first_launch(desktop_case, tmp_path):
    if os.environ.get('PANEL_PART2A_GUI') != '1':
        pytest.skip('Run only in an isolated X11 display with PANEL_PART2A_GUI=1.')
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(('127.0.0.1', 8731))  # Require the desktop's loopback endpoint to be free.
    case = desktop_case
    environment = dict(case[1], XDG_DATA_HOME=str(case[2].parent),
                       XDG_CONFIG_HOME=str(tmp_path / 'xdg-config'), XDG_CACHE_HOME=str(tmp_path / 'xdg-cache'),
                       XDG_STATE_HOME=str(tmp_path / 'xdg-state'), GDK_BACKEND='x11')
    environment.update({key: os.environ[key] for key in ('DISPLAY', 'XAUTHORITY', 'DBUS_SESSION_BUS_ADDRESS')
                        if key in os.environ})
    appimage = Path(os.environ['PANEL_PART2A_APPIMAGE']).resolve()
    for label, status, code, text_fragment in [('first-launch', 503, 'PROFILE_REQUIRED', r'database\s+setup'),
                                               ('configured', 200, None, r'electrical\s+panel\s+projects')]:
        if label == 'configured':
            db_command(case, 'setup', appimage=True)
        with (tmp_path / f'{label}.log').open('wb') as log, subprocess.Popen(
            [str(appimage), '--appimage-extract-and-run'], cwd=tmp_path, env=environment,
            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
        ) as process:
            try:
                deadline = time.monotonic() + 35
                screenshot = tmp_path / f'{label}.png'
                window = None
                while time.monotonic() < deadline:
                    assert process.poll() is None, f'AppImage exited early. See {label}.log.'
                    try:
                        ready = httpx.get('http://127.0.0.1:8731/ready', timeout=2, trust_env=False)
                    except httpx.TransportError:
                        time.sleep(.25)
                        continue
                    assert ready.status_code == status, ready.text
                    assert ready.json()['code'] == code
                    result = subprocess.run(['xdotool', 'search', '--onlyvisible', '--name',
                                             '^electrical-panel-design-software$'], capture_output=True, text=True)
                    if result.returncode == 0:
                        detected = result.stdout.splitlines()[0]
                        if window != detected:
                            window = detected
                            subprocess.run(['xdotool', 'windowsize', window, '1024', '768'], check=True)
                            time.sleep(.35)
                        subprocess.run(['import', '-window', window, str(screenshot)], check=True)
                        language = os.environ.get('PANEL_PART2A_OCR_LANGUAGE', 'eng')
                        visible_text = subprocess.check_output(['tesseract', str(screenshot), 'stdout', '-l', language],
                                                               env=dict(os.environ, OMP_THREAD_LIMIT='1'),
                                                               stderr=subprocess.DEVNULL, text=True, timeout=5)
                        if re.search(text_fragment, visible_text, re.IGNORECASE):
                            break
                    time.sleep(.25)
                else:
                    pytest.fail(f'Expected {label} WebKit screen. See the trial screenshot and log.')
                close_x11_window(window)
                assert process.wait(timeout=20) == 0
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGTERM)
                    process.wait(timeout=10)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            with socket.socket() as probe:
                if probe.connect_ex(('127.0.0.1', 8731)) != 0:
                    break
            time.sleep(.1)
        else:
            pytest.fail('Desktop sidecar still listening after close.')
