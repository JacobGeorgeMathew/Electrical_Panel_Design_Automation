"""Verification, failure reporting, and staged runtime activation."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.geometry import native_capability as caps, native_management as management, native_runtime as runtime, native_worker
from app.jobs.worker import WorkerFailure


def elf(machine=62, *, appimage=True):
    header = bytearray(64)
    header[:7] = b'\x7fELF\x02\x01\x01'
    if appimage:
        header[8:11] = b'AI\x02'
    header[18:20] = machine.to_bytes(2, 'little')
    return bytes(header)


@pytest.fixture
def tree(tmp_path, monkeypatch):
    root = tmp_path / 'pristine'
    (root / 'usr/bin').mkdir(parents=True)
    (root / 'usr/lib').mkdir()
    (root / 'AppRun').write_text('trusted fixture')
    (root / 'usr/bin/freecadcmd').write_bytes(elf(appimage=False))
    for name in runtime.REQUIRED_EXECUTABLES:
        (root/name).chmod(0o700)
    (root / 'usr/lib/Part.so').write_bytes(b'known library')
    (root / 'usr/lib/libPart.so').symlink_to('Part.so')
    reference = runtime.build_manifest(root)
    monkeypatch.setattr(runtime, 'manifest', lambda: ('test-release', reference['entries']))
    return root


def error_code(call):
    with pytest.raises(WorkerFailure) as error:
        call()
    assert str(error.value) == 'Bounded workload did not complete.'
    return error.value.code


@pytest.mark.parametrize('case, expected', [
    ('checksum', 'NATIVE_ARCHIVE_CHECKSUM'), ('damaged', 'NATIVE_RUNTIME_DAMAGED'),
    ('wrong architecture', 'NATIVE_RUNTIME_UNSUPPORTED'),
])
def test_unverified_or_invalid_archive_never_executes(case, expected, tmp_path, monkeypatch):
    source = tmp_path / 'input.AppImage'
    payload = elf(machine=183 if case == 'wrong architecture' else 62, appimage=case != 'damaged')
    source.write_bytes(payload)
    monkeypatch.setattr(runtime, 'ARCHIVE_SIZE', len(payload))
    if case != 'checksum':
        monkeypatch.setattr(runtime, 'ARCHIVE_SHA256', hashlib.sha256(payload).hexdigest())
    stage = tmp_path / 'stage'
    stage.mkdir()
    monkeypatch.setattr(runtime.subprocess, 'run', lambda *a, **k: pytest.fail('Executed an invalid archive'))
    assert error_code(lambda: runtime.extract_verified_archive(source, stage)) == expected


@pytest.mark.parametrize('case, expected', [
    ('incomplete', 'NATIVE_RUNTIME_DAMAGED'), ('missing executable', 'NATIVE_RUNTIME_DAMAGED'),
    ('wrong architecture', 'NATIVE_RUNTIME_UNSUPPORTED'), ('missing library', 'NATIVE_DEPENDENCY_MISSING'),
    ('permissions', 'NATIVE_RUNTIME_DAMAGED'), ('modified', 'NATIVE_RUNTIME_DAMAGED'),
    ('bad symlink', 'NATIVE_RUNTIME_DAMAGED'), ('extra bytecode', 'NATIVE_RUNTIME_DAMAGED'),
])
def test_extracted_tree_failures(tree, case, expected):
    assert runtime.inspect_tree(tree, content=True)
    if case == 'incomplete':
        (tree/'usr/lib/libPart.so').unlink()
        (tree/'usr/lib/Part.so').unlink()
        (tree/'usr/lib').rmdir()
        (tree/'AppRun').unlink()
    elif case == 'missing executable':
        (tree/'usr/bin/freecadcmd').unlink()
    elif case == 'wrong architecture':
        (tree/'usr/bin/freecadcmd').write_bytes(elf(machine=183, appimage=False))
    elif case == 'missing library':
        (tree/'usr/lib/Part.so').unlink()
    elif case == 'permissions':
        (tree/'AppRun').chmod(0o600)
    elif case == 'modified':
        (tree/'usr/lib/Part.so').write_bytes(b'other library')
    elif case == 'bad symlink':
        (tree/'usr/lib/libPart.so').unlink()
        (tree/'usr/lib/libPart.so').symlink_to('/outside-root')
    else:
        (tree/'usr/extra.pyc').touch()
    assert error_code(lambda: runtime.inspect_tree(tree, content=True)) == expected


@pytest.mark.parametrize('failure, expected', [
    ('version', 'UNSUPPORTED'), ('dependency', 'DEPENDENCY_MISSING'), ('offscreen', 'PROBE_FAILED'),
])
def test_capability_classifies_native_failures_without_exposing_details(monkeypatch, failure, expected):
    secret = 'postgresql://credential@private.example/example'

    def launch(*args, **kwargs):
        assert 'DATABASE_URL' not in kwargs['env']
        assert kwargs['env']['QT_QPA_PLATFORM'] == 'offscreen'
        if failure == 'version':
            (kwargs['cwd']/'response.json').write_text(json.dumps({'error': 'NATIVE_RUNTIME_UNSUPPORTED'}))
            return SimpleNamespace(returncode=0)
        cause = 'error while loading shared libraries' if failure == 'dependency' else 'Qt offscreen initialization failed'
        kwargs['stderr'].write(f'{cause}: /private/local/path {secret}'.encode())
        return SimpleNamespace(returncode=1)

    monkeypatch.setenv('DATABASE_URL', secret)
    monkeypatch.setattr(native_worker.subprocess, 'run', launch)
    code = error_code(lambda: native_worker.native_execute({'operation':'probe'}, launcher=Path('/trusted/AppRun')))
    result = caps.status_for(code)
    assert result['status'] == expected and result['action']
    assert secret not in str(result) and '/private' not in str(result)


@pytest.mark.parametrize('failure', ['assembly', 'reopen'])
def test_probe_rejects_failed_export_or_independent_reopen(monkeypatch, failure):
    calls = []

    def native(request, step_bytes=None, *, launcher=None):
        calls.append(request['operation'])
        if request['operation'] == failure:
            raise WorkerFailure('NATIVE_OUTPUT_INVALID')
        return {'files': {'model.step': b'test STEP bytes'}}

    monkeypatch.setattr(native_worker, 'native_execute', native)
    assert caps.status_for(error_code(lambda: caps.probe_roundtrip(Path('/trusted/AppRun'))))['status'] == 'PROBE_FAILED'
    assert calls == (['assembly'] if failure == 'assembly' else ['assembly', 'reopen'])


def test_install_activation_survives_interruption_and_retries(tree, tmp_path, monkeypatch):
    import shutil

    directory = tmp_path / 'profile'
    calls = []

    def extract(archive, staging):
        return shutil.copytree(tree, staging/'squashfs-root', symlinks=True)

    def probe(launcher):
        calls.append(launcher)
        if len(calls) == 2:
            raise KeyboardInterrupt
        return {'report': {'valid': True}}

    monkeypatch.setattr(management, 'extract_verified_archive', extract)
    monkeypatch.setattr(management, 'probe_runtime', probe)
    assert error_code(lambda: runtime.resolve_runtime(directory=directory)) == 'NATIVE_RUNTIME_MISSING'
    assert management.install(Path('test-archive'), directory)['valid']
    old, _ = runtime.resolve_runtime(directory=directory)
    with pytest.raises(KeyboardInterrupt):
        management.install(Path('test-archive'), directory)
    assert runtime.resolve_runtime(directory=directory)[0] == old
    assert management.install(Path('test-archive'), directory)['valid']
    new, _ = runtime.resolve_runtime(directory=directory, force=True)
    assert old.is_file() and new != old
    assert not list((directory/'native-cad').glob('.staging-*'))


def test_managed_receipt_skips_rehash_then_rechecks_modified_file(tree, tmp_path, monkeypatch):
    import shutil
    monkeypatch.setattr(management, 'extract_verified_archive', lambda _, stage: shutil.copytree(
        tree, stage/'squashfs-root', symlinks=True))
    monkeypatch.setattr(management, 'probe_runtime', lambda _: {'report': {'valid': True}})
    directory = tmp_path/'profile'
    management.install(Path('test-archive'), directory)
    file_hash = runtime.file_hash
    monkeypatch.setattr(runtime, 'file_hash', lambda _: pytest.fail('Unchanged runtime was rehashed'))
    launcher, _ = runtime.resolve_runtime(directory=directory)
    monkeypatch.setattr(runtime, 'file_hash', file_hash)
    library = launcher.parent/'usr/lib/Part.so'
    library.chmod(0o600)
    library.write_bytes(b'altered bytes')
    assert error_code(lambda: runtime.resolve_runtime(directory=directory)) == 'NATIVE_RUNTIME_DAMAGED'


def test_capability_reuses_probe_refreshes_changed_runtime_and_enforces_backend(monkeypatch):
    from app.persistence.repositories import PersistenceError
    probes = []
    selection = ['first']
    monkeypatch.setattr(caps, '_result', None)
    monkeypatch.setattr(caps, 'resolve_runtime', lambda **kwargs: (Path('/trusted/AppRun'), selection[0]))
    monkeypatch.setattr(caps, 'probe_runtime', probes.append)
    assert caps.capability()['status'] == 'AVAILABLE'
    assert caps.capability()['status'] == 'AVAILABLE'
    assert len(probes) == 1
    selection[0] = 'second'
    caps.require_available()
    assert len(probes) == 2
    caps.capability(force=True)
    assert len(probes) == 3

    def missing(**kwargs):
        raise WorkerFailure('NATIVE_RUNTIME_MISSING')

    monkeypatch.setattr(caps, 'resolve_runtime', missing)
    with pytest.raises(PersistenceError) as failure:
        caps.require_available()
    assert failure.value.code == 'NATIVE_RUNTIME_MISSING' and failure.value.status == 503
