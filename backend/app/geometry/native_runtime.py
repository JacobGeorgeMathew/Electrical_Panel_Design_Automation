"""Integrity and selection of the separately provisioned Linux CAD runtime."""

from functools import lru_cache
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import struct
import subprocess
import sys

from app.jobs.worker import WorkerFailure
from app.models.cad_document import KernelPin


ARCHIVE = 'FreeCAD_1.0.2-conda-Linux-x86_64-py311.AppImage'
ARCHIVE_SHA256 = KernelPin().archive_sha256
ARCHIVE_SIZE = 795892216
MANIFEST = Path(__file__).with_name('freecad-1.0.2-linux-x86_64.json.gz')
MANIFEST_SHA256 = '141d9c5bb3820aa34679a0043ec6f74bbec4e7234b2cd8b31585205593175e0b'
INSTALL_PREFIX = 'freecad-1.0.2-x86_64-'
INSTALL_NAME = re.compile(INSTALL_PREFIX + r'[0-9a-f]{32}')
REQUIRED_EXECUTABLES = ('AppRun', 'usr/bin/freecadcmd')


def file_hash(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def validate_architecture(path, *, appimage=False):
    with path.open('rb') as stream:
        header = stream.read(64)
    if len(header) != 64 or header[:4] != b'\x7fELF':
        raise WorkerFailure('NATIVE_RUNTIME_DAMAGED')
    if (header[4:7] != b'\x02\x01\x01' or struct.unpack_from('<H', header, 18)[0] != 62
            or sys.platform != 'linux' or platform.machine() != 'x86_64'):
        raise WorkerFailure('NATIVE_RUNTIME_UNSUPPORTED')
    if appimage and header[8:11] != b'AI\x02':
        raise WorkerFailure('NATIVE_RUNTIME_DAMAGED')


def extract_verified_archive(source, staging):
    """Execute only the private copy whose bytes match the approved archive."""
    archive = staging / ARCHIVE
    try:
        fd = os.open(source, os.O_RDONLY | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as stream, archive.open('xb') as copy:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise WorkerFailure('NATIVE_ARCHIVE_UNREADABLE')
            if os.fstat(stream.fileno()).st_size != ARCHIVE_SIZE:
                raise WorkerFailure('NATIVE_ARCHIVE_CHECKSUM')
            shutil.copyfileobj(stream, copy, length=1024**2)
        if file_hash(archive) != ARCHIVE_SHA256:
            raise WorkerFailure('NATIVE_ARCHIVE_CHECKSUM')
        validate_architecture(archive, appimage=True)
        archive.chmod(0o700)
        subprocess.run([str(archive), '--appimage-extract'], cwd=staging,
                       env={'PATH': os.defpath, 'HOME': str(staging), 'LC_ALL': 'C'},
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=180, check=True)
        root = staging / 'squashfs-root'
        if not stat.S_ISDIR(root.lstat().st_mode):
            raise WorkerFailure('NATIVE_RUNTIME_DAMAGED')
        return root
    except subprocess.SubprocessError:
        raise WorkerFailure('NATIVE_ARCHIVE_EXTRACTION_FAILED') from None
    except OSError:
        raise WorkerFailure('NATIVE_ARCHIVE_UNREADABLE') from None


def walk(root, directory=None):
    directory = root if directory is None else directory
    with os.scandir(directory) as entries:
        for entry in sorted(entries, key=lambda item: item.name):
            path = Path(entry.path)
            info = entry.stat(follow_symlinks=False)
            yield path.relative_to(root).as_posix(), path, info
            if stat.S_ISDIR(info.st_mode):
                yield from walk(root, path)


def runtime_entry(root, path, mode):
    if stat.S_ISLNK(mode):
        target = os.readlink(path)
        if Path(target).is_absolute() or not path.resolve().is_relative_to(root):
            raise WorkerFailure('NATIVE_RUNTIME_DAMAGED')
        return ['link', target]
    # Native programs run as the installation owner. Record owner execution and
    # reject special mode bits regardless of the user's extraction umask.
    permissions = mode & 0o7100
    if stat.S_ISDIR(mode):
        return ['directory', permissions]
    if stat.S_ISREG(mode):
        return ['file', permissions]
    raise WorkerFailure('NATIVE_RUNTIME_DAMAGED')


def build_manifest(root):
    entries = {}
    for name, path, info in walk(root):
        record = runtime_entry(root, path, info.st_mode)
        if record[0] == 'file':
            record.append(file_hash(path))
        entries[name] = record
    return {'archive_sha256': ARCHIVE_SHA256, 'entries': entries}


def seal_tree(root):
    """Keep embedded Python from writing bytecode into the verified tree."""
    for _, path, info in walk(root):
        if not stat.S_ISLNK(info.st_mode):
            path.chmod(0o400 | (info.st_mode & 0o100))
    root.chmod(0o500)


@lru_cache(maxsize=1)
def manifest():
    if file_hash(MANIFEST) != MANIFEST_SHA256:
        raise WorkerFailure('NATIVE_RUNTIME_DAMAGED')
    with gzip.open(MANIFEST, 'rt', encoding='utf-8') as stream:
        contents = json.load(stream)
    if contents['archive_sha256'] != ARCHIVE_SHA256:
        raise WorkerFailure('NATIVE_RUNTIME_DAMAGED')
    return MANIFEST_SHA256, contents['entries']


def inspect_tree(root, *, content=False):
    """Compare paths, link destinations, types and modes before executing any file."""
    try:
        if not stat.S_ISDIR(root.lstat().st_mode):
            raise WorkerFailure('NATIVE_RUNTIME_DAMAGED')
        for name in REQUIRED_EXECUTABLES:
            executable = root / name
            if not stat.S_ISREG(executable.lstat().st_mode) or not os.access(executable, os.X_OK):
                raise WorkerFailure('NATIVE_RUNTIME_DAMAGED')
        validate_architecture(root / REQUIRED_EXECUTABLES[1])
        version, expected = manifest()
        seen = set()
        fingerprint = hashlib.sha256(version.encode())
        for name, path, info in walk(root):
            record = runtime_entry(root, path, info.st_mode)
            reference = expected.get(name)
            if reference is None or record != reference[:len(record)]:
                raise WorkerFailure('NATIVE_RUNTIME_DAMAGED')
            if content and record[0] == 'file' and file_hash(path) != reference[2]:
                raise WorkerFailure('NATIVE_RUNTIME_DAMAGED')
            seen.add(name)
            fingerprint.update(repr((name, info.st_mode, info.st_dev, info.st_ino, info.st_size,
                                     info.st_mtime_ns, info.st_ctime_ns)).encode())
        if seen != expected.keys():
            missing = expected.keys() - seen
            if any(expected[name][0] != 'directory' and '.so' in Path(name).name for name in missing):
                raise WorkerFailure('NATIVE_DEPENDENCY_MISSING')
            raise WorkerFailure('NATIVE_RUNTIME_DAMAGED')
        return fingerprint.hexdigest()
    except (OSError, ValueError, RuntimeError):
        raise WorkerFailure('NATIVE_RUNTIME_DAMAGED') from None


def data_directory():
    if configured := os.environ.get('PANEL_DATA_DIR'):
        return Path(configured).resolve()
    path = Path(os.environ.get('XDG_DATA_HOME') or '')
    if not path.is_absolute():
        path = Path.home() / '.local' / 'share'
    return (path / 'com.jacob.panelstudio').resolve()


def safe_directory(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise WorkerFailure('NATIVE_RUNTIME_DAMAGED')


def read_record(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, encoding='utf-8') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise WorkerFailure('NATIVE_RUNTIME_DAMAGED')
        return json.loads(stream.read(4096))


def managed_root(directory):
    store = directory / 'native-cad'
    try:
        safe_directory(store)
        target = os.readlink(store / 'active')
    except FileNotFoundError:
        raise WorkerFailure('NATIVE_RUNTIME_MISSING') from None
    except OSError:
        raise WorkerFailure('NATIVE_RUNTIME_DAMAGED') from None
    if not INSTALL_NAME.fullmatch(target):
        raise WorkerFailure('NATIVE_RUNTIME_DAMAGED')
    root = store / target
    try:
        safe_directory(root)
    except OSError:
        raise WorkerFailure('NATIVE_RUNTIME_DAMAGED') from None
    return root


@lru_cache(maxsize=4)
def legacy_digest(root, fingerprint):
    return inspect_tree(root, content=True)


@lru_cache(maxsize=4)
def check_legacy_archive(archive, _modified):
    if file_hash(archive) != ARCHIVE_SHA256:
        raise WorkerFailure('NATIVE_RUNTIME_PIN_MISMATCH')


def resolve_legacy(path, *, force):
    if not path.is_absolute():
        raise WorkerFailure('NATIVE_RUNTIME_MISSING')
    archive = path / ARCHIVE
    try:
        info = archive.stat()
        check_legacy_archive(archive, (info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
    except OSError:
        raise WorkerFailure('NATIVE_RUNTIME_MISSING') from None
    root = path / 'squashfs-root'
    fingerprint = inspect_tree(root)
    checked = inspect_tree(root, content=True) if force else legacy_digest(root, fingerprint)
    if checked != fingerprint:
        raise WorkerFailure('NATIVE_RUNTIME_DAMAGED')
    return root / 'AppRun', fingerprint


def resolve_runtime(*, directory=None, force=False):
    """Select the launcher. A metadata-only scan normally checks a managed install."""
    try:
        installation = managed_root(data_directory() if directory is None else directory)
    except WorkerFailure as exc:
        override = os.environ.get('PANEL_NATIVE_RUNTIME') if directory is None else None
        if exc.code == 'NATIVE_RUNTIME_MISSING' and override:
            return resolve_legacy(Path(override), force=force)
        raise
    root = installation / 'squashfs-root'
    fingerprint = inspect_tree(root, content=force)
    try:
        receipt = read_record(installation / 'integrity.json')
        if receipt != {'fingerprint': fingerprint}:
            # Changed metadata may be benign. Verify the pinned bytes again.
            if not force and inspect_tree(root, content=True) != fingerprint:
                raise WorkerFailure('NATIVE_RUNTIME_DAMAGED')
    except (OSError, ValueError):
        raise WorkerFailure('NATIVE_RUNTIME_DAMAGED') from None
    return root / 'AppRun', fingerprint
