"""Packaged operator commands for the pinned optional FreeCAD runtime."""

import argparse
import fcntl
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from app.geometry.native_capability import probe_runtime, status_for
from app.geometry.native_runtime import (INSTALL_PREFIX, data_directory, extract_verified_archive,
                                         inspect_tree, resolve_runtime, safe_directory, seal_tree)
from app.jobs.worker import WorkerFailure


def install(archive, directory):
    store = directory / 'native-cad'
    store.mkdir(mode=0o700, parents=True, exist_ok=True)
    safe_directory(store)
    descriptor = os.open(store / 'install.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor) as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise WorkerFailure('NATIVE_INSTALL_BUSY') from None
        with TemporaryDirectory(prefix='.staging-', dir=store) as work:
            staging = Path(work)
            installation = staging / (INSTALL_PREFIX + uuid4().hex)
            installation.mkdir(mode=0o700)
            extracted = extract_verified_archive(archive, staging)
            root = extracted.replace(installation / 'squashfs-root')
            seal_tree(root)
            fingerprint = inspect_tree(root, content=True)
            report = probe_runtime(root / 'AppRun')['report']
            if inspect_tree(root) != fingerprint:
                raise WorkerFailure('NATIVE_RUNTIME_DAMAGED')
            fd = os.open(installation / 'integrity.json', os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                json.dump({'fingerprint': fingerprint}, stream)
                stream.flush()
                os.fsync(stream.fileno())
            installation.rename(store / installation.name)
            # Publish a verified generation in one rename. A failed probe leaves
            # the existing active generation available.
            activation = staging / 'active'
            activation.symlink_to(installation.name)
            activation.replace(store / 'active')
            fd = os.open(store, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            return report


def main(argv):
    parser = argparse.ArgumentParser(prog='PanelFlow cad', description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    provision = commands.add_parser('install', help='Install the official pinned FreeCAD archive.')
    provision.add_argument('archive', type=Path)
    verify = commands.add_parser('verify', help='Check the installed runtime and independently reopen a STEP probe.')
    for command in (provision, verify):
        command.add_argument('--data-dir', type=Path, help='Override the desktop data root for an isolated installation.')
    args = parser.parse_args(argv)
    try:
        directory = args.data_dir.resolve() if args.data_dir else data_directory()
        if args.action == 'install':
            report = install(args.archive.resolve(), directory)
        else:
            launcher, _ = resolve_runtime(directory=directory, force=True)
            report = probe_runtime(launcher)['report']
        print(json.dumps(dict(status_for('NATIVE_READY'), probe=report), sort_keys=True))
        return 0
    except WorkerFailure as exc:
        status = status_for(exc.code)
    except KeyboardInterrupt:
        status = status_for('NATIVE_PROBE_FAILED')
    except (OSError, ValueError):
        status = status_for('NATIVE_RUNTIME_DAMAGED')
    print(json.dumps(status, sort_keys=True))
    return 1
