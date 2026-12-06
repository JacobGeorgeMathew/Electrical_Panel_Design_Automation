"""An independent STEP round trip for the optional native CAD capability."""

import json
from threading import Lock
import time

from app.geometry.native_runtime import resolve_runtime
from app.geometry.step_export import export_assembly_bounded_input
from app.jobs.worker import Budget, WorkerFailure, run_bounded
from app.models.cad_document import AssemblyInput, BoxFeature, GeometryInstance, Placement


def probe_fixture():
    return AssemblyInput(pdm_id='NATIVE-PROBE', revision_id='NATIVE-PROBE', pdm_sha256='0' * 64, instances=(
        GeometryInstance(feature_id='NATIVE-PROBE-SOLID', object_id='NATIVE-PROBE-INSTANCE', pdm_id='NATIVE-PROBE',
                         parent_id='NATIVE-PROBE', model_version='native-probe-v1',
                         feature=BoxFeature(dimensions_mm=(20, 30, 40)),
                         placement=Placement(centre_mm=(10, 15, 20))),))


def probe_roundtrip(launcher):
    assembly = probe_fixture()
    output = export_assembly_bounded_input(assembly.model_dump(mode='json'), launcher=launcher)
    report = json.loads(output['verification'])
    reopened = report['reopen']
    if (reopened['solid_count'] != 1 or abs(reopened['volume_mm3'] - 24000) > .024
            or any(abs(a-b) > assembly.tolerance.bounds_mm for a, b in zip(
                reopened['bounds_mm'], (0, 0, 0, 20, 30, 40), strict=True))
            or not output['preview'].startswith(b'glTF')):
        raise WorkerFailure('NATIVE_PROBE_FAILED')
    return {'report': {'valid': True, 'kernel': report['kernel'], 'units': reopened['units'],
                       'solid_count': reopened['solid_count'], 'bounds_mm': reopened['bounds_mm'],
                       'volume_mm3': reopened['volume_mm3'], 'step_sha256': report['step_sha256'],
                       'export_pid': report['export']['pid'], 'reopen_pid': reopened['pid']}}


def probe_runtime(launcher):
    return run_bounded(probe_roundtrip, launcher, budget=Budget(wall_seconds=40, cpu_seconds=25))


STATUS = {
    'NATIVE_READY': ('AVAILABLE', 'Native STEP export is available.', ''),
    'NATIVE_RUNTIME_MISSING': ('UNAVAILABLE', 'The pinned FreeCAD runtime is missing.',
                               'Run the PanelFlow AppImage with cad install and the official FreeCAD archive.'),
    'NATIVE_RUNTIME_DAMAGED': ('DAMAGED', 'FreeCAD runtime files or permissions failed verification.',
                               'Reinstall from the official pinned archive, then verify native CAD.'),
    'NATIVE_ARCHIVE_CHECKSUM': ('DAMAGED', 'The archive SHA-256 does not match the approved FreeCAD release.',
                               'Download the official asset and verify its SHA-256 before retrying.'),
    'NATIVE_ARCHIVE_UNREADABLE': ('DAMAGED', 'The archive could not be read or staged.',
                                 'Check the archive permissions and free space, then retry installation.'),
    'NATIVE_ARCHIVE_EXTRACTION_FAILED': ('DAMAGED', 'The archive could not be extracted.',
                                         'Check free space and reinstall from the official pinned archive.'),
    'NATIVE_RUNTIME_UNSUPPORTED': ('UNSUPPORTED', 'Native CAD requires the approved Linux x86_64 FreeCAD build.',
                                    'Use FreeCAD 1.0.2 with OCCT 7.8.1 and bundled Python 3.11.'),
    'NATIVE_DEPENDENCY_MISSING': ('DEPENDENCY_MISSING', 'A required FreeCAD library or module could not load.',
                                 'Reinstall the pinned runtime and check the documented host libraries.'),
    'NATIVE_PROBE_FAILED': ('PROBE_FAILED', 'The native offscreen STEP verification did not complete.',
                            'Run cad verify to retry the native export and reopen check.'),
    'NATIVE_INSTALL_BUSY': ('PROBE_FAILED', 'Another native runtime installation is in progress.',
                            'Wait for installation to finish, then verify native CAD.'),
    'WORKER_BUSY': ('PROBE_FAILED', 'The native worker is busy.', 'Retry verification when the active jobs finish.'),
}


def status_for(code):
    code = 'NATIVE_RUNTIME_DAMAGED' if code == 'NATIVE_RUNTIME_PIN_MISMATCH' else code
    code = code if code in STATUS else 'NATIVE_PROBE_FAILED'
    status, message, action = STATUS[code]
    return {'status': status, 'code': code, 'message': message, 'action': action}


_lock = Lock()
_result = None


def capability(*, force=False):
    """Share one bounded probe for a verified runtime identity across requests."""
    global _result
    with _lock:
        try:
            launcher, fingerprint = resolve_runtime(force=force)
        except WorkerFailure as exc:
            _result = None
            return status_for(exc.code)
        token = launcher, fingerprint
        if not force and _result and _result[0] == token and time.monotonic() < _result[1]:
            return dict(_result[2])
        try:
            probe_runtime(launcher)
            result = status_for('NATIVE_READY')
        except WorkerFailure as exc:
            result = status_for(exc.code)
        # Busy workers are transient. Recheck host dependencies periodically.
        _result = token, time.monotonic() + (300 if result['status'] == 'AVAILABLE' else 5), result
        return dict(result)


def require_available():
    from app.persistence.repositories import PersistenceError
    result = capability()
    if result['status'] != 'AVAILABLE':
        raise PersistenceError(result['code'], f"{result['message']} {result['action']}", 503)
