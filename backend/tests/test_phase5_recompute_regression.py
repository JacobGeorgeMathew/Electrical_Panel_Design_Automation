"""The same default five-feeder input as real browser recompute acceptance."""
from uuid import uuid4
from threading import Event, Thread
import time


from app.jobs.runner import JobRunner
from app.jobs.worker import Budget, WorkerFailure
from app.services.document_service import DocumentService
from tests.test_postgres import checked
from tests.test_recompute_api import request_for
from tests.test_recompute_jobs import enqueue


def test_five_feeder_recompute_terminal_candidate(api, postgres_database):
    api.app.state.cad_executor.shutdown()
    project = checked(api.post('/api/projects', json={
        'name': 'Five feeder recompute regression', 'requirements': {'num_feeders': 5}}), 201)
    key = project['id']
    base = DocumentService(postgres_database).load(key)
    path = f'/api/projects/{key}/design/recompute/jobs'
    headers = {'Idempotency-Key': str(uuid4())}
    request = request_for(base)
    job = checked(api.post(path, json=request, headers=headers), 202)
    assert checked(api.post(path, json=request, headers=headers), 202)['id'] == job['id']
    assert JobRunner(postgres_database).run_once() is not None
    result = checked(api.get(path+'/'+job['id']))
    assert result['state'] == 'SUCCEEDED', result
    assert result['result']['response']['status'] == 'REVIEW_REQUIRED'
    assert result['result']['response']['batch']
    assert DocumentService(postgres_database).load(key) == base
    assert checked(api.get(f'/api/projects/{key}/revisions')) == []


def test_blocked_recompute_finalization_reaches_timeout_terminal_state(api, postgres_database, monkeypatch):
    import app.services.recompute as module
    key, base, path, _, job = enqueue(api, postgres_database)
    entered, release = Event(), Event()
    def blocked(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        raise WorkerFailure('CONTROLLED_DELAY')
    monkeypatch.setattr(module, 'recompute', blocked)
    runner = JobRunner(postgres_database, budget=Budget(wall_seconds=.15))
    thread = Thread(target=runner.run_once)
    thread.start()
    try:
        assert entered.wait(3)
        deadline = time.monotonic()+3
        while time.monotonic()<deadline:
            result = checked(api.get(path+'/'+job['id']))
            if result['state']=='FAILED':break
            time.sleep(.05)
        assert result['state']=='FAILED'
        assert result['error']['code']=='RECOMPUTE_TIMEOUT'
        assert DocumentService(postgres_database).load(key)==base
    finally:
        release.set()
        thread.join(5)
    assert not thread.is_alive()
    assert checked(api.get(path+'/'+job['id']))['error']['code']=='RECOMPUTE_TIMEOUT'


def test_recompute_exception_is_terminal_and_preserves_document(api, postgres_database, monkeypatch):
    import app.services.recompute as module
    key, base, path, _, job = enqueue(api, postgres_database)
    def broken(*args, **kwargs):
        raise RuntimeError('controlled finalization failure')
    monkeypatch.setattr(module, 'recompute', broken)
    assert JobRunner(postgres_database).run_once() is None
    result = checked(api.get(path+'/'+job['id']))
    assert result['state']=='FAILED' and result['error']['code']=='RECOMPUTE_FAILED'
    assert DocumentService(postgres_database).load(key)==base


def test_configured_consumer_recovers_when_database_becomes_available(api, postgres_database):
    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError
    from app.main import create_app
    from tests.local_client import LocalClient
    api.app.state.cad_executor.shutdown()
    available, queried=Event(), Event()
    def connection_gate(connection):
        if not available.is_set():
            raise OperationalError('unavailable',None,RuntimeError('controlled outage'))
    event.listen(postgres_database.engine,'engine_connect',connection_gate)
    def observed_query(conn,cursor,statement,parameters,context,executemany):
        if available.is_set() and 'FROM jobs' in statement:
            queried.set()
    event.listen(postgres_database.engine,'before_cursor_execute',observed_query)
    try:
        with LocalClient(create_app(postgres_database)) as client:
            assert client.get('/health').status_code==200
            assert client.get('/ready').status_code==503
            runner=client.app.state.cad_executor
            assert runner is not None and runner.thread.is_alive()
            available.set()
            assert client.get('/ready').status_code==200
            assert queried.wait(3), 'Original consumer did not resume queue reads after database recovery'
            # The original process/consumer remains running after recovery.
            assert client.app.state.cad_executor is runner and runner.thread.is_alive()
    finally:
        available.set()
        event.remove(postgres_database.engine,'engine_connect',connection_gate)
        event.remove(postgres_database.engine,'before_cursor_execute',observed_query)
