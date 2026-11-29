"""Trusted native launcher. All kernel work stays in a bounded child process.

The deployment config selects the supplied runtime; requests cannot select code,
executables, paths, resource budgets or Python expressions.
"""
import hashlib
import json
import logging
import os
from pathlib import Path
import subprocess
import tempfile
import re
import time

from app.jobs.worker import Budget, WorkerFailure, run_bounded
from app.models.cad_document import KernelPin
from app.services.design_errors import DesignError

ARCHIVE = 'FreeCAD_1.0.2-conda-Linux-x86_64-py311.AppImage'
PINNED_FILES = {
    ARCHIVE: KernelPin().archive_sha256,
    'squashfs-root/AppRun': '494eae855763bd526099415b9fa9128c6d2240bf079b9cc4428d2fcfc882d8c1',
    'squashfs-root/usr/bin/freecadcmd': '7f642d5b0acc4d3dce8259cb5f82c444e6dc9aaa99ca191d543b5dd01e9002d0',
}


def runtime_launcher():
    configured = os.environ.get('PANEL_NATIVE_RUNTIME')
    if not configured:
        raise WorkerFailure('NATIVE_RUNTIME_MISSING')
    root = Path(configured)
    try:
        for name, expected in PINNED_FILES.items():
            with (root / name).open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != expected:
                    raise WorkerFailure('NATIVE_RUNTIME_PIN_MISMATCH')
        launcher = root / 'squashfs-root/AppRun'
        if not launcher.is_absolute() or not os.access(launcher, os.X_OK):
            raise WorkerFailure('NATIVE_RUNTIME_MISSING')
        return launcher
    except OSError:
        raise WorkerFailure('NATIVE_RUNTIME_MISSING') from None


def native_execute(request: dict, step_bytes: bytes | None = None):
    """Call only inside run_bounded (including the durable CAD job worker).

    Native descendants inherit its CPU/AS/file limits and process group. The
    parent cancellation/deadline kills and reaps the complete group. A process
    exiting zero without a validated response is still a failed operation.
    """
    if request.get('operation') == 'assembly':
        from app.models.cad_document import AssemblyInput
        assembly = AssemblyInput.model_validate(request['assembly'])
        validate_sweep_domain(assembly)
        request = dict(operation='assembly', kernel=assembly.kernel.model_dump(), assembly=assembly.model_dump(mode='json'))
    elif request.get('operation') == 'import':
        from app.geometry.step_import import validate_step_input, ImportAlignment
        alignment = ImportAlignment.model_validate(request['alignment'])
        digest = validate_step_input(step_bytes, alignment)
        request = dict(operation='import', kernel=KernelPin().model_dump(), source_sha256=digest,
                       origin_mm=alignment.origin_mm)
    elif request.get('operation') == 'reopen':
        if not isinstance(step_bytes, bytes) or not 1 <= len(step_bytes) <= 32*1024**2:
            raise WorkerFailure('STEP_FILE_LIMIT')
        request = dict(operation='reopen', kernel=KernelPin().model_dump())
    elif request.get('operation') != 'probe':
        raise WorkerFailure('NATIVE_INPUT_INVALID')
    launcher = runtime_launcher()
    # Do not inherit database URLs, tokens, Python paths or user preferences.
    env = {k: os.environ[k] for k in ('PATH', 'LANG', 'LC_ALL', 'TZ') if k in os.environ}
    env['QT_QPA_PLATFORM'] = 'offscreen'
    entry = Path(__file__).with_name('native_entry.py')
    with tempfile.TemporaryDirectory(prefix='panel-native-') as directory:
        scratch = Path(directory)
        env.update(PANEL_NATIVE_DIRECTORY=directory, HOME=directory,
                   XDG_CONFIG_HOME=directory, XDG_CACHE_HOME=directory,
                   TMPDIR=directory, USER='panel-worker', LOGNAME='panel-worker')
        (scratch / 'request.json').write_text(json.dumps(request, allow_nan=False))
        if step_bytes is not None:
            (scratch / 'input.step').write_bytes(step_bytes)
        try:
            started = time.perf_counter()
            # The supervisor owns the process group; never start a detached one.
            with (scratch/'stderr.log').open('wb') as errors:
                process = subprocess.run([str(launcher), 'freecadcmd', '--user-cfg', str(scratch/'user.cfg'),
                    '--system-cfg', str(scratch/'system.cfg'), str(entry)], cwd=scratch, env=env,
                    stdout=subprocess.DEVNULL, stderr=errors, timeout=90)
        except subprocess.TimeoutExpired:
            raise WorkerFailure('NATIVE_TIMEOUT') from None
        except OSError:
            raise WorkerFailure('NATIVE_LAUNCH_FAILED') from None
        if process.returncode:
            diagnostic = (scratch/'stderr.log').read_bytes()[:4096].decode('utf-8', errors='replace')
            diagnostic = re.sub(r'/[^\s\x00\'\"<>]+', '<path>', diagnostic)
            logging.getLogger(__name__).warning('Native startup exit=%s diagnostic=%s', process.returncode, diagnostic)
            sizes={name:(scratch/name).stat().st_size for name in ('model.step','preview.json') if (scratch/name).is_file()}
            logging.getLogger(__name__).warning('Native output sizes=%s',sizes)
            raise WorkerFailure('NATIVE_CRASHED')
        result = scratch / 'response.json'
        if not result.is_file() or result.stat().st_size > 16*1024**2:
            raise WorkerFailure('NATIVE_OUTPUT_INVALID')
        try:
            response = json.loads(result.read_text())
            response.update(process_wall_ms=(time.perf_counter()-started)*1000, process_exit_code=process.returncode)
            if response.get('error'):
                logging.getLogger(__name__).warning('Native stage=%s exception=%s feature=%s',
                    re.sub('[^a-z-]', '', str(response.get('stage', '')))[:32],
                    re.sub('[^A-Za-z]', '', str(response.get('exception', '')))[:32],
                    re.sub('[^0-9a-f]', '', str(response.get('feature', '')))[:16])
                raise WorkerFailure('NATIVE_GEOMETRY_FAILED')
            if response['kernel'] != KernelPin().model_dump():
                raise WorkerFailure('NATIVE_RUNTIME_PIN_MISMATCH')
            if request['operation'] == 'assembly':
                validate_assembly_response(assembly, response)
            elif request['operation'] == 'import':
                from app.geometry.step_import import validate_import_response
                validate_import_response(response, digest)
            output = {}
            for name in ('model.step', 'preview.json'):
                path = scratch / name
                if path.exists():
                    if path.is_symlink() or path.stat().st_size > 32*1024**2:
                        raise WorkerFailure('NATIVE_OUTPUT_LIMIT')
                    output[name] = path.read_bytes()
            return dict(report=response, files=output)
        except (ValueError, KeyError, TypeError, OSError):
            raise WorkerFailure('NATIVE_OUTPUT_INVALID') from None


class NativeKernel:
    def execute(self, request, *, step_bytes=None, budget=None, cancelled=lambda: False):
        try:
            return run_bounded(native_execute, request, step_bytes, budget=budget or Budget(), cancelled=cancelled)
        except DesignError as error:
            raise WorkerFailure(error.code) from None

    def probe(self):
        return self.execute({'operation': 'probe', 'kernel': KernelPin().model_dump()})

    def assembly(self, assembly, **kwargs):
        return self.execute(dict(operation='assembly', kernel=assembly.kernel.model_dump(),
                                 assembly=assembly.model_dump(mode='json')), **kwargs)


def validate_assembly_response(assembly, report):
    import math
    try:
        def valid_shape(shape):
            return (shape['valid'] is True and type(shape['solid_count']) is int and shape['solid_count'] > 0
                    and math.isfinite(shape['volume_mm3']) and shape['volume_mm3'] > 0
                    and len(shape['bounds_mm']) == 6 and all(math.isfinite(x) for x in shape['bounds_mm'])
                    and all(shape['bounds_mm'][i] < shape['bounds_mm'][i+3] for i in range(3)))
        expected = {instance.feature_id: instance for instance in assembly.instances}
        actual = report['instances']
        if (not valid_shape(report) or report['solid_count'] != len(expected)
                or len(actual) != len(expected) or len(report['solids']) != len(expected)
                or not all(valid_shape(s) for s in report['solids'])
                or {item['feature_id'] for item in actual} != set(expected)):
            raise ValueError()
        for item in actual:
            source = expected[item['feature_id']]
            if (not valid_shape(item) or item['solid_count'] != 1
                    or item['object_id'] != source.object_id or item['model_version'] != source.model_version):
                raise ValueError()
            from app.geometry.kernel import expected_primitive_bounds
            bounds = expected_primitive_bounds(source)
            if bounds and any(abs(a-b) > assembly.tolerance.bounds_mm for a,b in zip(bounds,item['bounds_mm'])):
                raise ValueError()
            if source.feature.kind=='TUBE' and assembly.feature_version=='panel-features-2':
                if source.feature.segments:
                    length=sum(math.dist(s.start_mm,s.end_mm) if s.kind=='LINE' else
                        2*s.radius_mm*math.asin(min(1,math.dist(s.start_mm,s.end_mm)/(2*s.radius_mm)))
                        for s in source.feature.segments)
                else:
                    length=sum(math.dist(a,b) for a,b in zip(source.feature.points_mm,source.feature.points_mm[1:]))
                nominal=math.pi*source.feature.radius_mm**2*length
                if abs(item['volume_mm3']-nominal)>max(assembly.tolerance.volume_floor_mm3,
                        nominal*assembly.tolerance.volume_relative):
                    raise ValueError()
    except (ValueError, TypeError, KeyError):
        raise WorkerFailure('NATIVE_OUTPUT_INVALID') from None


def validate_sweep_domain(assembly):
    """Fail explicitly on sampled curvature that cannot carry the wire radius.

    Never refit a saved path, reduce its diameter, fuse away a self-intersection
    or reinterpret a saved engineering PASS as native shape validity.
    """
    import math
    for instance in assembly.instances:
        feature = instance.feature
        if feature.kind != 'TUBE':
            continue
        for a, b, c in zip(feature.points_mm, feature.points_mm[1:], feature.points_mm[2:]):
            u, v = [b[k]-a[k] for k in range(3)], [c[k]-b[k] for k in range(3)]
            cross = [u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0]]
            area2 = math.sqrt(sum(x*x for x in cross))
            if area2 <= 1e-9:
                continue
            radius = math.dist(a,b)*math.dist(b,c)*math.dist(a,c)/(2*area2)
            if radius <= feature.radius_mm+1e-7:
                raise WorkerFailure('NATIVE_SWEEP_UNSUPPORTED')
