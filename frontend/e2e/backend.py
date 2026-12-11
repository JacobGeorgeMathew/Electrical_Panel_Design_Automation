"""Disposable browser backend. Run with backend/.venv/bin/python, cwd backend/.

Never connects to the configured application database. Only maintenance metadata
and a newly allocated database are accessed; assets live in TemporaryDirectory.
The private seed route exists only in this process, never in app.main.
"""
from dataclasses import replace
import json
import logging
import os
from pathlib import Path
import re
import socket
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from uuid import uuid4


def seed_synthetic_rotation(db,base):
    """Run-owned synthetic catalog rows, never actual engineering approval."""
    from sqlalchemy import insert
    from app.models.document import SnapshotReference, snapshot_sha256
    from app.persistence import models as m
    from app.persistence.documents import DocumentRepository
    from tests.test_rotated_routing import routing_panel
    physical,electrical=routing_panel()
    component,part=electrical.components[0],physical.components[0]
    component_id,version_id=uuid4(),uuid4()
    code='SYNTHETIC-BROWSER-'+version_id.hex
    component.id='QF001';component.catalog_id=code;component.component_version_id=str(version_id)
    part.id='PDM-QF001';part.cem_component_id='QF001';part.zone_name='DIN'
    payload=component.engineering_contract.model_dump(mode='json')
    with db.sessions.begin() as session:
        session.execute(insert(m.components).values(id=component_id,code=code,name='Synthetic rotation test only',category_code='TEST',component_kind='PART'))
        session.execute(insert(m.component_versions).values(id=version_id,component_id=component_id,version_no=1,status='PUBLISHED',
            width_mm=20,height_mm=40,depth_mm=40,specification={'synthetic_browser_test':True},engineering_contract=payload))
        session.execute(insert(m.component_terminals).values(id=uuid4(),component_version_id=version_id,code='OUT',terminal_kind='POWER',coordinate_mm={'x':10,'y':40,'z':20}))
        session.execute(insert(m.component_mounting).values(id=uuid4(),component_version_id=version_id,mounting_code='PLATE',mounting_parameters={}))
    base.snapshots.cem.components=[component];base.snapshots.pdm.components=[part];base.snapshots.pdm.rails=[]
    base.document.pins.catalog_versions['component:QF001']=str(version_id)
    for kind in ('cem','pdm'):
        setattr(base.document.models,kind,SnapshotReference(sha256=snapshot_sha256(getattr(base.snapshots,kind))))
    with db.sessions.begin() as session:DocumentRepository(session).store(base)


def main():
    # Stage subprocesses reimport this file under multiprocessing spawn.
    # Keep server and fixture imports out of their startup path.
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import URL
    import uvicorn

    from app.main import create_app
    from app.security.local_session import LocalSession
    from app.persistence.config import Settings
    from app.persistence.database import Database
    from app.persistence.import_legacy import import_legacy
    from app.persistence.manage import initialize

    print('E2E interpreter: ' + sys.executable, flush=True)
    print('E2E prefix: ' + sys.prefix, flush=True)
    expected = Path.cwd() / '.venv'
    if Path(sys.prefix).resolve() != expected.resolve():
        raise RuntimeError('Use backend/.venv/bin/python with backend/ as cwd.')
    # Same private configuration as conftest, or libpq PG* authentication as in
    # tools.run_ci_postgres. The placeholder database is never connected to.
    if os.environ.get('DATABASE_URL') or os.environ.get('PANEL_DATABASE_URL'):
        settings = Settings.load()
    else:
        settings = Settings(url=URL.create('postgresql+psycopg',
            username=os.getenv('PGUSER'), host=os.getenv('PGHOST'),
            port=int(os.environ['PGPORT']) if os.getenv('PGPORT') else None,
            database='panelflow_e2e_config_only'))
    name = 'panel_e2e_' + uuid4().hex
    assert re.fullmatch(r'panel_e2e_[a-f0-9]{32}', name)
    admin = create_engine(settings.url.set(database='postgres'),
                          isolation_level='AUTOCOMMIT', hide_parameters=True)
    created = False
    db = None
    try:
        with admin.connect() as conn:
            conn.exec_driver_sql(f'CREATE DATABASE "{name}"')
        created = True
        print('E2E allocated: ' + name, flush=True)
        with TemporaryDirectory(prefix='panelflow-e2e-') as storage:
            db = Database(replace(settings, url=settings.url.set(database=name),
                                  asset_root=Path(storage) / 'assets'))
            initialize(db)
            source = Path(__file__).resolve().parents[2] / 'docs/database/002_sample_data.sql'
            sql = re.sub(r'(?m)^(BEGIN|COMMIT);\s*$', '', source.read_text(encoding='utf-8'))
            with db.engine.begin() as conn:
                conn.exec_driver_sql(sql)
            import_legacy(db)
            origin = os.environ['PANEL_E2E_ORIGIN']
            if not re.fullmatch(r'http://127\.0\.0\.1:[0-9]{1,5}', origin):
                raise ValueError('Invalid private browser harness origin.')
            session = LocalSession(mode='development')
            # Only this private harness accepts its exact owned ephemeral origin.
            session.origins = frozenset({origin})
            os.environ['PANEL_DATA_DIR'] = storage
            app = create_app(db, local_session=session)
            # Optional retained, redacted lifecycle evidence for acceptance runs.
            # This changes diagnostics only, never worker execution or fixtures.
            diagnostic_dir = os.environ.get('PANEL_E2E_EVIDENCE_DIR')
            if diagnostic_dir:
                from app.observability import DiagnosticFormatter
                directory = Path(diagnostic_dir)
                directory.mkdir(parents=True, exist_ok=False)
                # Uvicorn may close/reopen handlers during logging setup. The
                # exclusive directory owns this run; append permits that reopen.
                handler = logging.FileHandler(directory/'execution.jsonl', mode='a')
                handler.setFormatter(DiagnosticFormatter())
                logging.getLogger('panel.execution').addHandler(handler)
                logging.getLogger('panel.execution').setLevel(logging.INFO)

            @app.post('/__e2e__/artifact-projects')
            def seed_artifacts():
                # Existing low-level historical fixture only, never production
                # publication permission or an engineering acceptance decision.
                from app.models.api import ProjectCreate
                from app.services.project_service import ProjectService
                from tests.test_native_cad import seed_native_revision
                from tests.test_postgres import VALUES
                service = ProjectService(db)
                project = service.create(ProjectCreate(name='Browser frozen outputs', requirements=VALUES))
                first = seed_native_revision(service, project['id'], project['lock_version'], 4)
                second = seed_native_revision(service, project['id'], first['lock_version'], 5)
                return {'projectId': project['id'], 'first': first['revision_id'],
                        'second': second['revision_id']}

            @app.post('/__e2e__/projects')
            def seed(electrical: bool = False, rotations: bool = False):
                from tests.test_operation_persistence import persisted_base
                # Reuse the qualified operation storage fixture: stable logical
                # IDs/nonzero offsets, fresh project/document IDs for each test.
                project_id, base = persisted_base(db)
                if rotations:seed_synthetic_rotation(db,base)
                if electrical:
                    from tests.test_schematic_operations import with_evidence
                    from app.models.document import SnapshotReference, snapshot_sha256
                    from app.persistence.documents import DocumentRepository
                    # Explicit endpoint roles qualify only this synthetic fixture.
                    # Production UI cannot infer supply/phase evidence from labels.
                    base = with_evidence(base)
                    third = base.snapshots.cem.components[-1].model_copy(deep=True)
                    third.id = 'PE002'
                    base.snapshots.cem.components.append(third)
                    symbol = base.snapshots.schematic.symbols[-1].model_copy(deep=True)
                    symbol.id, symbol.component_id, symbol.pins[0].id = 'symbol-3', 'PE002', 'pin-3'
                    dx, dy = 500 - symbol.position.x, 300 - symbol.position.y
                    symbol.position.x += dx
                    symbol.position.y += dy
                    for pin in symbol.pins:
                        pin.position.x += dx
                        pin.position.y += dy
                    base.snapshots.schematic.symbols.append(symbol)
                    base.document.configuration['electrical_topology']['domains'].append(
                        dict(component_id='PE002', terminal_id='MAIN_PE', supply_id='supply-1', role='PE'))
                    for kind in ('cem', 'pdm', 'schematic'):
                        setattr(base.document.models, kind, SnapshotReference(sha256=snapshot_sha256(getattr(base.snapshots, kind))))
                    with db.sessions.begin() as session:
                        DocumentRepository(session).store(base)
                return {'projectId': project_id}

            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))

                class HarnessServer(uvicorn.Server):
                    async def startup(self, sockets=None):
                        await super().startup(sockets=sockets)
                        if self.started:
                            print('E2E_READY ' + json.dumps({'port': sock.getsockname()[1]}), flush=True)

                server = HarnessServer(uvicorn.Config(app, log_level='warning', access_log=False))

                def stop_on_eof():
                    sys.stdin.buffer.read()
                    server.should_exit = True

                Thread(target=stop_on_eof, daemon=True).start()
                server.run(sockets=[sock])
    finally:
        try:
            if db is not None:
                db.close()
        finally:
            try:
                if created:
                    with admin.connect() as conn:
                        conn.exec_driver_sql(f'DROP DATABASE "{name}" WITH (FORCE)')
                        assert not conn.scalar(text('SELECT 1 FROM pg_database WHERE datname=:name'), {'name': name})
                    print('E2E database cleanup: PASS ' + name, flush=True)
            finally:
                admin.dispose()


if __name__ == '__main__':
    try:
        main()
    except Exception:
        # Driver exceptions can contain credentials/SQL. Do not forward them.
        print('E2E backend failed. Check backend interpreter, PostgreSQL access, CREATEDB and fixture setup/cleanup.', file=sys.stderr)
        raise SystemExit(1)
