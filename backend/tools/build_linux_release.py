"""Build and inspect the Arch x86_64 AppImage from the current checkout."""

import argparse
import fcntl
import hashlib
from importlib.metadata import distributions
import json
import os
from pathlib import Path
import platform
import shutil
import stat
import struct
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / 'backend'
FRONTEND = ROOT / 'frontend'
TAURI = FRONTEND / 'src-tauri'
TARGET = 'x86_64-unknown-linux-gnu'
STAGE = TAURI / 'binaries' / f'panel-backend-{TARGET}'
OUTPUT = TAURI / 'target' / 'p5-t11-part2c-lifecycle'
SOURCE_PATHS = (
    'backend/app', 'backend/migrations', 'backend/alembic.ini', 'backend/desktop_main.py',
    'backend/panel-backend.spec', 'backend/requirements.txt', 'backend/requirements-desktop.txt',
    'backend/tools/build_linux_release.py', 'backend/tools/build_freecad_manifest.py',
    'frontend/src', 'frontend/public', 'frontend/src-tauri/src',
    'frontend/src-tauri/tauri.conf.json', 'frontend/src-tauri/Cargo.toml', 'frontend/src-tauri/Cargo.lock',
    'frontend/src-tauri/build.rs', 'frontend/src-tauri/capabilities', 'frontend/src-tauri/icons',
    'frontend/package.json', 'frontend/package-lock.json', 'frontend/index.html', 'frontend/vite.config.ts',
    'frontend/tsconfig.json', 'frontend/postcss.config.js', 'frontend/tailwind.config.js',
)


def run(*args, cwd=ROOT, env=None, capture=False):
    return subprocess.run(args, cwd=cwd, env=env, check=True,
                          capture_output=capture, text=capture).stdout


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def identity():
    names = run('git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard',
                '--', *SOURCE_PATHS, capture=True).split('\0')
    digest = hashlib.sha256()
    for name in sorted(set(filter(None, names))):
        path = ROOT / name
        if path.is_file():
            digest.update(name.encode() + b'\0' + bytes.fromhex(sha256(path)))
    return {
        'source_revision': run('git', 'rev-parse', 'HEAD', capture=True).strip(),
        'source_sha256': digest.hexdigest(),
        'version': json.loads((TAURI / 'tauri.conf.json').read_text())['version'],
        'target': TARGET,
    }


def validate_binary(path):
    if not path.is_file() or path.stat().st_size < 64:
        raise ValueError('Sidecar is missing, empty, or truncated.')
    with path.open('rb') as stream:
        header = stream.read(64)
    if (header[:7] != b'\x7fELF\x02\x01\x01'
            or struct.unpack_from('<H', header, 18)[0] != 62):
        raise ValueError('Sidecar must be a Linux x86_64 ELF executable.')
    if not os.access(path, os.X_OK):
        raise ValueError('Sidecar is missing executable permission.')


def probe(path, expected, cwd):
    validate_binary(path)
    environment = {key: os.environ[key] for key in ('HOME', 'LANG', 'LC_ALL', 'TMPDIR') if key in os.environ}
    environment['PATH'] = os.defpath
    libs = run('ldd', path, cwd=cwd, env=environment, capture=True)
    if 'not found' in libs:
        raise ValueError('Sidecar has unresolved shared libraries.')
    for action in ('--build-info', '--self-test'):
        if json.loads(run(path, action, cwd=cwd, env=environment, capture=True)) != expected:
            raise ValueError('Sidecar build identity does not match the intended source.')


def payload_hash(path):
    # linuxdeploy updates the ELF RUNPATH. Compare the complete PyInstaller CArchive.
    from PyInstaller.archive.readers import CArchiveReader
    return hashlib.sha256(CArchiveReader(path).raw_pkg_data()).hexdigest()


def build(sidecar_only):
    if sys.platform != 'linux' or platform.machine() != 'x86_64':
        raise ValueError('Build on an Arch Linux x86_64 host.')
    if platform.freedesktop_os_release().get('ID') != 'arch':
        raise ValueError('This release procedure is scoped to Arch Linux.')
    if os.environ.get('VITE_API_BASE') or any((FRONTEND / name).exists() for name in (
            '.env', '.env.local', '.env.production', '.env.production.local')):
        raise ValueError('Remove local Vite build overrides before creating the release candidate.')
    expected = identity()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    STAGE.parent.mkdir(parents=True, exist_ok=True)
    with (OUTPUT / 'build.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        build_locked(expected, sidecar_only)


def build_locked(expected, sidecar_only):
    epoch = run('git', 'show', '-s', '--format=%ct', 'HEAD', capture=True).strip()
    with tempfile.TemporaryDirectory(prefix='release-work-', dir=OUTPUT) as directory:
        work = Path(directory)
        manifest = work / 'panel-build.json'
        manifest.write_text(json.dumps(expected, sort_keys=True) + '\n')
        env = dict(os.environ, PANEL_BUILD_ID_FILE=str(manifest), PYTHONHASHSEED='0',
                   SOURCE_DATE_EPOCH=epoch, CARGO_TARGET_DIR=str(OUTPUT),
                   APPIMAGE_EXTRACT_AND_RUN='1')
        env.pop('TAURI_CONFIG', None)
        run(sys.executable, '-m', 'PyInstaller', '--noconfirm', '--distpath', work / 'dist',
            '--workpath', work / 'build', 'panel-backend.spec', cwd=BACKEND, env=env)
        sidecar = work / 'dist' / 'panel-backend'
        probe(sidecar, expected, work)
        if expected != identity():
            raise ValueError('Source changed during the release build.')
        staged = STAGE.with_suffix('.staging')
        shutil.copyfile(sidecar, staged)
        staged.chmod(stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR | stat.S_IRGRP | stat.S_IXGRP |
                     stat.S_IROTH | stat.S_IXOTH)
        staged.replace(STAGE)
        staged_sha = sha256(STAGE)
        if sidecar_only:
            print(json.dumps(dict(expected, sidecar_sha256=staged_sha), sort_keys=True))
            return

        env['PANEL_RELEASE_STAGE_SHA256'] = staged_sha
        command = ('npm', 'run', 'tauri', 'build', '--', '--bundles', 'appimage', '--', '--locked')
        bundle = OUTPUT / 'release' / 'bundle' / 'appimage'
        # Require this invocation to produce the candidate even when Cargo is warm.
        filename = f"electrical-panel-design-frontend_{expected['version']}_amd64.AppImage"
        candidate = bundle / filename
        if candidate.exists():
            retained = Path(tempfile.mkdtemp(prefix='previous-bundle-', dir=OUTPUT))
            for artifact in (candidate, candidate.with_suffix('.json'), candidate.with_suffix('.sha256')):
                if artifact.exists():
                    artifact.replace(retained / artifact.name)
        run(*command, cwd=FRONTEND, env=env)
        validate_binary(candidate)
        run(candidate, '--appimage-extract', cwd=work, capture=True)
        embedded = work / 'squashfs-root' / 'usr' / 'bin' / 'panel-backend'
        if payload_hash(embedded) != payload_hash(sidecar):
            raise ValueError('AppImage sidecar payload differs from the validated build.')
        probe(embedded, expected, work)
        if expected != identity():
            raise ValueError('Source changed during the release build.')
        metadata = dict(expected, appimage=filename, appimage_sha256=sha256(candidate),
                        sidecar_sha256=staged_sha, embedded_sidecar_sha256=sha256(embedded),
                        sidecar_payload_sha256=payload_hash(embedded), build_command=' '.join(command),
                        release_command='backend/.venv/bin/python backend/tools/build_linux_release.py',
                        python_packages={package.metadata['Name']: package.version for package in distributions()},
                        tools={name: run(*args, capture=True).strip() for name, args in {
                            'python': (sys.executable, '--version'),
                            'pyinstaller': (sys.executable, '-m', 'PyInstaller', '--version'),
                            'node': ('node', '--version'), 'npm': ('npm', '--version'),
                            'rustc': ('rustc', '--version'), 'cargo': ('cargo', '--version'),
                            'tauri_cli': (FRONTEND / 'node_modules/.bin/tauri', '--version'),
                            'glibc': ('getconf', 'GNU_LIBC_VERSION'),
                            'webkitgtk': ('pkg-config', '--modversion', 'webkit2gtk-4.1'),
                        }.items()})
        candidate.with_suffix('.json').write_text(json.dumps(metadata, indent=2, sort_keys=True) + '\n')
        candidate.with_suffix('.sha256').write_text(f"{metadata['appimage_sha256']}  {filename}\n")
        print(candidate)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check-stage', action='store_true')
    mode.add_argument('--sidecar-only', action='store_true')
    args = parser.parse_args()
    if args.check_stage:
        validate_binary(STAGE)
        if os.environ.get('PANEL_RELEASE_STAGE_SHA256') != sha256(STAGE):
            raise ValueError('Run backend/tools/build_linux_release.py to stage a verified fresh sidecar.')
        probe(STAGE, identity(), FRONTEND)
    else:
        build(args.sidecar_only)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f'Release build failed. {exc}')
