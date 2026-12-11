"""Execute trusted server callables in killable, resource-bounded processes.

This is a resource boundary, not a sandbox for user code. Never accept callable
names, Python source or native command lines from an HTTP request.
"""
from dataclasses import dataclass
import multiprocessing
from multiprocessing.connection import wait
import os
from pathlib import Path
import pickle
import signal
import tempfile
from threading import BoundedSemaphore, Lock
import time

from app.services.design_errors import DesignError
from app.observability import CONTEXT, correlation, traced


class WorkerFailure(DesignError):
    def __init__(self, code):
        super().__init__(code, 'Bounded workload did not complete.')


@dataclass(frozen=True)
class Budget:
    wall_seconds: float = 120
    cpu_seconds: int = 90
    memory_bytes: int = 2 * 1024**3
    output_bytes: int = 32 * 1024**2

    def __post_init__(self):
        if (not 0 < self.wall_seconds <= 3600 or not 1 <= self.cpu_seconds <= 3600
                or not 128 * 1024**2 <= self.memory_bytes <= 8 * 1024**3
                or not 1 <= self.output_bytes <= 128 * 1024**2):
            raise ValueError('Invalid worker resource budget.')


_slots = BoundedSemaphore(2)
_process_lock = Lock()


def _child(call, args, path, budget, context):
    CONTEXT.set(context)
    try:
        # Spawn avoids inheriting database sessions, locks and request threads.
        # Unsupported platforms fail closed rather than run without limits.
        import resource
        os.setsid()
        # Any native scratch lives inside the worker's own result directory.
        # The parent can remove it after signalling the group even after SIGKILL.
        tempfile.tempdir = str(Path(path).parent)
        for key, limit in ((resource.RLIMIT_CPU, budget.cpu_seconds),
                           (resource.RLIMIT_AS, budget.memory_bytes),
                           (resource.RLIMIT_FSIZE, budget.output_bytes),
                           (resource.RLIMIT_NOFILE, 64), (resource.RLIMIT_CORE, 0)):
            resource.setrlimit(key, (limit, limit))
        try:
            value = ('ok', call(*args))
        except DesignError as exc:
            value = ('engineering', exc.as_dict())
        except Exception:
            value = ('failed', None)
        with open(path, 'wb') as stream:
            pickle.dump(value, stream, protocol=5)
    except BaseException:
        os._exit(1)


def reap_worker(process, *, completed=False):
    # multiprocessing can reap a finished child when starting another one.
    # Serialize startup with signalling, and only signal while the kernel
    # confirms this PID is still our waitable child.
    with _process_lock:
        try:
            state = os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
        except ChildProcessError:
            return
        if completed and state is None:
            # The sentinel can close briefly before the child finishes exiting.
            deadline = time.monotonic() + 2
            while state is None and time.monotonic() < deadline:
                time.sleep(.01)
                state = os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            # The child may not have created its session yet.
            if state is None:
                os.kill(process.pid, signal.SIGKILL)
                if not wait([process.sentinel], timeout=2):
                    raise WorkerFailure('WORKER_CLEANUP_TIMEOUT')
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        process.join(timeout=2)
        if process.exitcode is None:
            raise WorkerFailure('WORKER_CLEANUP_TIMEOUT')


@traced('worker', lambda *args, **kwargs: {})
def run_bounded(call, *args, budget=None, cancelled=lambda: False):
    """No database transaction may surround this call; callbacks use short ones.

    Poll cancellation/lease ownership while running. All exit paths kill the
    process group (including trusted native descendants) and reap the child.
    """
    budget = budget or Budget()
    if not _slots.acquire(blocking=False):
        raise WorkerFailure('WORKER_BUSY')
    process = None
    scratch = None
    try:
        if cancelled():
            raise WorkerFailure('JOB_CANCELLED')
        if len(pickle.dumps(args, protocol=5)) > budget.output_bytes:
            raise WorkerFailure('WORKER_INPUT_LIMIT')
        scratch = tempfile.TemporaryDirectory(prefix='panel-worker-')
        path = Path(scratch.name) / 'result'
        process = multiprocessing.get_context('spawn').Process(
            target=_child, args=(call, args, str(path), budget, correlation()))
        started = time.monotonic()
        with _process_lock:
            process.start()
        while not wait([process.sentinel], timeout=.05):
            if cancelled():
                raise WorkerFailure('JOB_CANCELLED')
            if time.monotonic() - started >= budget.wall_seconds:
                raise WorkerFailure('WORKER_TIMEOUT')
        # Polling exitcode reaps the PID, so it must follow group cleanup.
        exited = process
        process = None
        reap_worker(exited, completed=True)
        exitcode = exited.exitcode
        exited.close()
        if cancelled():
            raise WorkerFailure('JOB_CANCELLED')
        if time.monotonic() - started >= budget.wall_seconds:
            raise WorkerFailure('WORKER_TIMEOUT')
        if exitcode != 0 or not path.is_file():
            raise WorkerFailure('WORKER_CRASHED')
        if path.stat().st_size > budget.output_bytes:
            raise WorkerFailure('WORKER_OUTPUT_LIMIT')
        # Only this trusted child can write this private temporary file.
        with path.open('rb') as stream:
            status, value = pickle.load(stream)
        if status == 'engineering':
            error = value['error']
            raise DesignError(error['code'], error['message'],
                              errors=error.get('errors'), details=error.get('details'))
        if status != 'ok':
            raise WorkerFailure('WORKER_FAILED')
        return value
    finally:
        try:
            if process is not None and process.pid:
                reap_worker(process)
                process.close()
            if scratch is not None:
                scratch.cleanup()
        finally:
            _slots.release()


def export_cad(inputs):
    from app.persistence.assets import primitive_glb
    from app.models.pdm import PhysicalDesignModel
    from app.services.cad_engine import CADEngine, FREECAD_SCRIPT_VERSION
    if inputs['format'] == 'GLB':
        return primitive_glb(inputs['cad']['primitives'], generator_version='3')
    if inputs['format'] == 'PY':
        if inputs.get('script_generator_version') != FREECAD_SCRIPT_VERSION:
            raise WorkerFailure('GENERATOR_VERSION_UNAVAILABLE')
        return CADEngine().export_freecad_script(PhysicalDesignModel(**inputs['pdm'])).encode()
    if inputs['format'] == 'STEP':
        from app.geometry.step_export import export_assembly_bounded_input
        return export_assembly_bounded_input(inputs['assembly'])
    raise WorkerFailure('INVALID_JOB_INPUT')


def execute_stage(name, inputs):
    from app.services.stages.adapters import ADAPTERS
    binding = ADAPTERS[name]
    return binding.execute(binding.inputs.model_validate(inputs)).model_dump(mode='json')
