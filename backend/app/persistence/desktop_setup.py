"""Packaged setup for an operator-provisioned PostgreSQL database and two logins."""

import argparse
from dataclasses import replace
import fcntl
import getpass
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

from alembic.script import ScriptDirectory
from sqlalchemy import event, inspect, select, text
from sqlalchemy.exc import SQLAlchemyError

from app.persistence import models as m
from app.persistence.assets import AssetStore, AssetUnavailable
from app.persistence.audit import audit_assets, audit_revisions
from app.persistence.database import Database
from app.persistence.desktop_profile import (
    DesktopProfile, PROFILE_QUERY, SCHEMA_HEAD, SetupError, database_binding,
    postgres_url, private_json, private_write,
)
from app.persistence.desktop_roles import grant_runtime, verify_grants, verify_role
from app.persistence.import_legacy import import_legacy
from app.persistence.manage import alembic_config, initialize
from app.persistence.repositories import CatalogRepository, PersistenceError
from app.persistence.schema_tools import verify_baseline


SETUP_LOCK = 0x50414E454C


def readiness(database, profile, *, prepared=False):
    profile.check_assets()
    try:
        with database.sessions() as session:
            conn = session.connection()
            binding = database_binding(conn)
            if not binding:
                raise SetupError('DATABASE_SETUP_INCOMPLETE')
            if binding['profile_id'] != profile.identity:
                raise SetupError('DATABASE_PROFILE_MISMATCH')
            if not prepared and binding['ready_schema'] != SCHEMA_HEAD:
                raise SetupError('DATABASE_SETUP_INCOMPLETE')
            if not inspect(conn).has_table('alembic_version') or conn.scalar(
                    text('SELECT version_num FROM public.alembic_version')) != SCHEMA_HEAD:
                raise SetupError('DATABASE_SCHEMA_INCOMPATIBLE')
            if conn.scalar(text('SELECT current_user')) != profile.url.username:
                raise SetupError('RUNTIME_ROLE_UNSAFE')
            verify_grants(conn, profile.url.username)
            catalog = CatalogRepository(session, AssetStore(profile.assets))
            template = catalog.template('DB', resolve_capabilities=False)
            if (not template['questions'] or not catalog.electrical_templates(template['archetype_version_id'])
                    or not any(rule['code'] == 'DB_CONSTRAINT_POLICY' for rule in catalog.rules())):
                raise SetupError('CATALOG_SETUP_INCOMPLETE')
            preview = session.execute(select(m.cad_assets).where(
                m.cad_assets.c.generator_version == '1', m.cad_assets.c.asset_role == 'PREVIEW',
                m.cad_assets.c.generation_status == 'READY').order_by(m.cad_assets.c.id).limit(1)).mappings().first()
            if not preview:
                raise SetupError('CATALOG_SETUP_INCOMPLETE')
            catalog.assets.verified_path(preview['storage_key'], preview['sha256'], preview['byte_size'])
    except PersistenceError:
        raise SetupError('CATALOG_SETUP_INCOMPLETE') from None
    except AssetUnavailable:
        raise SetupError('ASSET_INTEGRITY_FAILED') from None
    except SQLAlchemyError:
        raise SetupError('DATABASE_UNAVAILABLE') from None


def protect_database(database, profile):
    """Recheck identity whenever the pool opens a connection after an outage."""
    @event.listens_for(database.engine, 'connect')
    def verify(connection, _record):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('public.desktop_profile_binding')")
                if not cursor.fetchone()[0]:
                    raise SetupError('DATABASE_SETUP_INCOMPLETE')
                cursor.execute(PROFILE_QUERY)
                binding = cursor.fetchone()
            connection.rollback()
            if binding is None:
                raise SetupError('DATABASE_SETUP_INCOMPLETE')
            if binding[0] != profile.identity:
                raise SetupError('DATABASE_PROFILE_MISMATCH')
        except BaseException:
            connection.close()
            raise


def setup_under_lock(owner, runtime, profile, *, sample_projects, adopt_existing, new_profile):
    with owner.engine.connect() as conn, runtime.engine.connect() as login:
        if not conn.scalar(text('SELECT pg_try_advisory_lock(:key)'), {'key': SETUP_LOCK}):
            raise SetupError('DATABASE_SETUP_BUSY')
        try:
            if login.scalar(text('SELECT pg_try_advisory_xact_lock(:key)'), {'key': SETUP_LOCK}):
                raise SetupError('DATABASE_ENDPOINT_MISMATCH')
            if login.scalar(text('SELECT current_user')) != profile.url.username:
                raise SetupError('RUNTIME_ROLE_UNSAFE')
            verify_role(conn, profile.url.username)
            owner_is_database_owner = conn.scalar(text('''
                SELECT datdba = (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = current_user)
                FROM pg_catalog.pg_database WHERE datname = current_database()
            '''))
            if not owner_is_database_owner:
                raise SetupError('SETUP_OWNER_REQUIRED')
            inspector = inspect(conn)
            stored = []
            if inspector.has_table('alembic_version', schema='public'):
                known = {item.revision for item in ScriptDirectory.from_config(alembic_config(owner.settings.url)).walk_revisions()}
                stored = conn.scalars(text('SELECT version_num FROM public.alembic_version')).all()
                if len(stored) != 1 or stored[0] not in known:
                    raise SetupError('DATABASE_SCHEMA_INCOMPATIBLE')
            elif inspector.get_table_names(schema='public'):
                try:
                    verify_baseline(owner.engine)
                except RuntimeError:
                    raise SetupError('DATABASE_SCHEMA_INCOMPATIBLE') from None
            existing = database_binding(conn).get('profile_id')
            if existing is not None and existing != profile.identity:
                raise SetupError('DATABASE_PROFILE_MISMATCH')
            if (existing is None and inspector.has_table('projects', schema='public')
                    and conn.scalar(text('SELECT EXISTS (SELECT FROM public.projects)'))):
                if not adopt_existing:
                    raise SetupError('EXISTING_PROJECTS_REQUIRE_ADOPTION')
                if stored not in ([SCHEMA_HEAD], ['0009_engineering_catalog']) or audit_assets(owner)['missing_or_corrupt']:
                    raise SetupError('EXISTING_PROFILE_VERIFICATION_REQUIRED')
            if new_profile:
                profile.assets.mkdir(mode=0o700, exist_ok=True)
                if profile.assets.is_symlink() or profile.marker.is_symlink() or profile.marker.exists():
                    raise SetupError('ASSET_PROFILE_MISMATCH')
                if profile.assets.stat().st_mode & 0o077 or profile.assets.stat().st_uid != os.getuid():
                    raise SetupError('ASSET_ROOT_PERMISSIONS_INVALID')
                profile.save()
            if not profile.marker.exists() and existing is None:
                private_write(profile.marker, json.dumps(profile.identity) + '\n')
            profile.check_assets()
            conn.commit()
            login.rollback()

            initialize(owner)
            if existing is None:
                conn.execute(text('INSERT INTO public.desktop_profile_binding (profile_id) VALUES (:profile_id)'),
                             {'profile_id': profile.identity})
            quote = conn.dialect.identifier_preparer.quote_identifier
            conn.exec_driver_sql(f'GRANT SELECT ON public.desktop_profile_binding TO {quote(profile.url.username)}')
            conn.commit()
            import_legacy(owner, include_sample_projects=sample_projects)
            with owner.engine.begin() as grants:
                grant_runtime(grants, profile.url.username)
                verify_grants(grants, profile.url.username)
            readiness(runtime, profile, prepared=True)
            if audit_assets(runtime)['missing_or_corrupt']:
                raise SetupError('ASSET_INTEGRITY_FAILED')
            conn.execute(text('''UPDATE public.desktop_profile_binding SET ready_schema = :schema
                                 WHERE singleton AND profile_id = :profile_id'''),
                         {'schema': SCHEMA_HEAD, 'profile_id': profile.identity})
            conn.commit()
        finally:
            conn.rollback()
            conn.execute(text('SELECT pg_advisory_unlock(:key)'), {'key': SETUP_LOCK})
            conn.commit()


def setup(directory, owner_url, runtime_url, *, sample_projects=False, adopt_existing=False):
    if owner_url.database != runtime_url.database or owner_url.username == runtime_url.username:
        raise SetupError('SEPARATE_DATABASE_ROLES_REQUIRED')
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = os.open(directory / 'setup.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(lock) as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SetupError('DATABASE_SETUP_BUSY') from None
        try:
            profile = DesktopProfile.load(directory)
            new_profile = False
        except SetupError as exc:
            if exc.code != 'PROFILE_REQUIRED':
                raise
            profile = DesktopProfile(directory, str(uuid4()), runtime_url)
            new_profile = True
        if profile.url != runtime_url:
            raise SetupError('PROFILE_CONNECTION_CHANGED')
        owner = Database(replace(profile.settings(), url=owner_url))
        runtime = Database(profile.settings())
        try:
            setup_under_lock(owner, runtime, profile, sample_projects=sample_projects,
                             adopt_existing=adopt_existing, new_profile=new_profile)
        finally:
            runtime.close()
            owner.close()
    return profile


def default_directory():
    data = Path(os.environ.get('XDG_DATA_HOME') or '')
    if not data.is_absolute():
        data = Path.home() / '.local' / 'share'
    return data / 'com.jacob.panelstudio'


def main(argv):
    parser = argparse.ArgumentParser(prog='PanelFlow db', description=__doc__)
    parser.add_argument('action', choices=['setup', 'status', 'verify'])
    parser.add_argument('--data-dir', type=Path, default=default_directory())
    parser.add_argument('--connection-file', type=Path, help='Private JSON with owner_url and runtime_url.')
    parser.add_argument('--sample-projects', action='store_true')
    parser.add_argument('--adopt-existing', action='store_true')
    args = parser.parse_args(argv)
    if args.action != 'setup' and (args.connection_file or args.sample_projects or args.adopt_existing):
        parser.error('Connection and import options apply to setup only.')
    try:
        directory = args.data_dir.resolve()
        if args.action == 'setup':
            if args.connection_file:
                connections = private_json(args.connection_file)
                owner_url, runtime_url = connections['owner_url'], connections['runtime_url']
            else:
                if not sys.stdin.isatty():
                    raise SetupError('SETUP_TERMINAL_REQUIRED')
                print('Use existing logins for the dedicated application database. Connection input is hidden.', file=sys.stderr)
                owner_url = getpass.getpass('Database owner connection URL: ')
                runtime_url = getpass.getpass('Runtime login connection URL: ')
            profile = setup(directory, postgres_url(owner_url), postgres_url(runtime_url),
                            sample_projects=args.sample_projects, adopt_existing=args.adopt_existing)
        else:
            profile = DesktopProfile.load(directory)
        outcome = {'status': 'READY', 'profile_id': profile.identity, 'schema': SCHEMA_HEAD}
        if args.action != 'setup':
            database = Database(profile.settings())
            try:
                readiness(database, profile)
                if args.action == 'verify':
                    assets, revisions = audit_assets(database), audit_revisions(database)
                    if assets['missing_or_corrupt'] or any(revisions[key] for key in (
                        'invalid_revisions', 'invalid_documents', 'invalid_document_snapshots',
                    )):
                        raise SetupError('PROFILE_INTEGRITY_FAILED')
                    outcome.update(assets=assets, revisions=revisions)
            finally:
                database.close()
        print(json.dumps(outcome, sort_keys=True))
        return 0
    except SetupError as exc:
        code = exc.code
    except KeyboardInterrupt:
        code = 'SETUP_INTERRUPTED'
    except SQLAlchemyError:
        code = 'DATABASE_SETUP_FAILED' if args.action == 'setup' else 'DATABASE_UNAVAILABLE'
    except Exception:
        # Driver, Alembic, filesystem, and input errors can contain private values.
        code = 'DATABASE_SETUP_FAILED' if args.action == 'setup' else 'PROFILE_VERIFICATION_FAILED'
    print(json.dumps({'status': 'NOT_READY', 'code': code}, sort_keys=True))
    return 1
