"""Private desktop profile and its matching PostgreSQL and filesystem identities."""

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile, TemporaryFile
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import URL, make_url

from app.persistence.config import Settings


SCHEMA_HEAD = '0010_desktop_profile'
PROFILE_VERSION = 1
PROFILE_QUERY = """
    SELECT profile_id::text AS profile_id, ready_schema
    FROM public.desktop_profile_binding WHERE singleton
"""


class SetupError(RuntimeError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def postgres_url(raw):
    try:
        url = make_url(raw.strip())
        if (url.get_backend_name() not in {'postgresql', 'postgres'}
                or not url.username or url.database in {None, '', 'postgres', 'template0', 'template1'}):
            raise ValueError
        return url.set(drivername='postgresql+psycopg')
    except Exception:
        raise SetupError('DATABASE_CONFIGURATION_INVALID') from None


def private_json(path):
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, 'r', encoding='utf-8') as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise SetupError('PROFILE_PERMISSIONS_INVALID')
            return json.loads(stream.read(16385))
    except FileNotFoundError:
        raise SetupError('PROFILE_REQUIRED') from None
    except (OSError, ValueError):
        raise SetupError('PROFILE_INVALID') from None


def private_write(path, contents):
    with NamedTemporaryFile(mode='w', dir=path.parent, delete=False, encoding='utf-8') as stream:
        temporary = Path(stream.name)
        try:
            stream.write(contents)
            stream.flush()
            os.fsync(stream.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


@dataclass(frozen=True)
class DesktopProfile:
    directory: Path
    identity: str
    url: URL = field(repr=False)

    @property
    def assets(self):
        return self.directory / 'assets'

    @property
    def marker(self):
        return self.assets / '.panelstudio-profile'

    def settings(self):
        return Settings(url=self.url, asset_root=self.assets)

    @classmethod
    def load(cls, directory):
        directory = directory.resolve()
        record = private_json(directory / 'profile.json')
        try:
            identity = str(UUID(record['profile_id']))
            if (record['version'] != PROFILE_VERSION or record['schema'] != SCHEMA_HEAD
                    or record['asset_root'] != str(directory / 'assets')):
                raise ValueError
            return cls(directory, identity, postgres_url(record['database_url']))
        except (KeyError, TypeError, ValueError):
            raise SetupError('PROFILE_INVALID') from None

    def save(self):
        record = {'version': PROFILE_VERSION, 'schema': SCHEMA_HEAD, 'profile_id': self.identity,
                  'asset_root': str(self.assets), 'database_url': self.url.render_as_string(hide_password=False)}
        private_write(self.directory / 'profile.json', json.dumps(record, indent=2) + '\n')

    def check_assets(self):
        try:
            info = self.assets.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise SetupError('ASSET_ROOT_PERMISSIONS_INVALID')
            if private_json(self.marker) != self.identity:
                raise SetupError('ASSET_PROFILE_MISMATCH')
            with TemporaryFile(dir=self.assets):
                pass
        except FileNotFoundError:
            raise SetupError('ASSET_ROOT_UNAVAILABLE') from None
        except OSError:
            raise SetupError('ASSET_ROOT_UNAVAILABLE') from None
        except SetupError as exc:
            if exc.code == 'PROFILE_REQUIRED':
                raise SetupError('ASSET_PROFILE_MISMATCH') from None
            raise


def database_binding(connection):
    if not connection.scalar(text("SELECT to_regclass('public.desktop_profile_binding')")):
        return {}
    return connection.execute(text(PROFILE_QUERY)).mappings().first() or {}
