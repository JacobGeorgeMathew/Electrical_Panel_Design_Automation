import asyncio
from hashlib import sha256
import json
import sqlite3
from uuid import uuid4

import httpx
import pytest
from pydantic import TypeAdapter

from app.ai.contracts import AssistantUnavailable, ProviderLimits
from app.ai.provider import (
    ADAPTER_VERSION, ENDPOINT, MAX_BODY, MODEL, OpenAIResponsesProvider,
    PilotAuthorization, PilotLedger, response_payload,
)
from app.ai.service import AssistantService
from app.models.identity import ContractModel


class Advisory(ContractModel):
    question: str
    needed: bool


OUTPUT = TypeAdapter(Advisory)
PROMPT = 'Synthetic distribution board fixture. Ask for the missing nominal voltage, in V.'
ANSWER = '{"question":"What is the nominal voltage in V?","needed":true}'
FAKE_KEY = 'sk-fake-testing-only-101'


class Body(httpx.AsyncByteStream):
    def __init__(self, value):
        self.value = value

    async def __aiter__(self):
        yield self.value


def completed(answer=ANSWER, input_tokens=180, output_tokens=22):
    return {
        'status': 'completed', 'model': MODEL, 'service_tier': 'default',
        'usage': {'input_tokens': input_tokens, 'output_tokens': output_tokens},
        'output': [{'type': 'reasoning'}, {'type': 'message', 'role': 'assistant',
                    'content': [{'type': 'output_text', 'text': answer}]}],
    }


@pytest.fixture
def documents(tmp_path):
    path = tmp_path / 'untouched-document.json'
    original = b'{"document_id":"private-document","working_sequence":9,"projection":{"voltage":230}}'
    path.write_bytes(original)
    yield path
    assert path.read_bytes() == original


def service_for(monkeypatch, tmp_path, send, *, limits=None, approved=PROMPT, terms=(),
                with_key=True):
    limits = limits or ProviderLimits()
    if with_key:
        monkeypatch.setenv('PANEL_AI_API_KEY', FAKE_KEY)
    else:
        monkeypatch.delenv('PANEL_AI_API_KEY', raising=False)
    payload = response_payload(approved, OUTPUT, limits, terms)
    policy = PilotAuthorization('synthetic-test-authorization',
                                frozenset({sha256(payload).hexdigest()}), 750, 4500, terms)
    ledger = PilotLedger(tmp_path / 'assistant-accounting')
    provider = OpenAIResponsesProvider(policy, ledger, transport=httpx.MockTransport(send))
    return AssistantService(provider), ledger


def invoke(service, *, limits=None, prompt=PROMPT, session_id=None, request_id=None):
    return asyncio.run(service.generate(request_id=request_id or uuid4(),
                                       session_id=session_id or uuid4(), task_text=prompt,
                                       output=OUTPUT, limits=limits))


def ledger_row(ledger):
    with sqlite3.connect(ledger.directory / 'usage.sqlite3') as db:
        return db.execute('''
            SELECT charge, provider, model, adapter_version, schema_version,
                   input_tokens, output_tokens, outcome
            FROM reservations
        ''').fetchone()


def test_redacted_request_and_verified_usage(monkeypatch, tmp_path, documents):
    request_id, session_id = uuid4(), uuid4()
    prompt = PROMPT + f' Acme Site test@example.com {request_id} password=not-real {FAKE_KEY}'
    calls = []

    async def send(request):
        calls.append(request)
        assert str(request.url) == ENDPOINT
        assert request.headers['authorization'] == 'Bearer ' + FAKE_KEY
        assert request.headers['accept-encoding'] == 'identity'
        raw = request.content.decode()
        assert all(value not in raw for value in (
            'Acme Site', 'test@example.com', 'not-real', FAKE_KEY, str(request_id), str(session_id),
        ))
        body = json.loads(raw)
        assert body['input'] == PROMPT + ' [redacted] [redacted] [redacted] [redacted] [redacted]'
        assert body['store'] is False and body['background'] is False
        assert body['service_tier'] == 'default' and body['prompt_cache_retention'] == 'in_memory'
        assert not {'tools', 'conversation', 'previous_response_id'} & body.keys()
        assert body['text']['format']['strict'] is True
        assert body['max_output_tokens'] == 2000
        return httpx.Response(200, stream=Body(json.dumps(completed()).encode()))

    service, ledger = service_for(monkeypatch, tmp_path, send, approved=prompt,
                                  terms=('acme site',))
    assert invoke(service, prompt=prompt, request_id=request_id, session_id=session_id) == (
        Advisory(question='What is the nominal voltage in V?', needed=True))
    assert len(calls) == 1
    assert ledger_row(ledger) == (180 * 750 + 22 * 4500, 'openai', MODEL, ADAPTER_VERSION,
                                  '1.0.0', 180, 22, 'OK')
    assert FAKE_KEY.encode() not in (ledger.directory / 'usage.sqlite3').read_bytes()


@pytest.mark.parametrize('failure', [
    'timeout', 'slow-response', 'rate-limit', 'malformed-envelope', 'malformed-answer',
    'unknown-field', 'coercion', 'duplicate-key', 'oversized', 'usage-exceeded',
    'refusal', 'redirect', 'tool-call', 'unexpected-tier',
])
def test_failure_is_sanitized_and_single_attempt(monkeypatch, tmp_path, documents, failure):
    expected, response = {
        'timeout': ('TIMEOUT', None),
        'slow-response': ('TIMEOUT', None),
        'rate-limit': ('RATE_LIMITED', b'rejected: private-provider-body'),
        'malformed-envelope': ('INVALID_OUTPUT', b'{"raw":"private-provider-body",'),
        'malformed-answer': ('INVALID_OUTPUT', completed('{"question":"private-provider-body",')),
        'unknown-field': ('INVALID_OUTPUT', completed('{"question":"x","needed":true,"tool":true}')),
        'coercion': ('INVALID_OUTPUT', completed('{"question":"x","needed":"true"}')),
        'duplicate-key': ('INVALID_OUTPUT', completed('{"question":"x","needed":true,"needed":false}')),
        'oversized': ('INVALID_OUTPUT', b'x' * (MAX_BODY + 1)),
        'usage-exceeded': ('BUDGET_EXCEEDED', completed(input_tokens=12001)),
        'refusal': ('INVALID_OUTPUT', {**completed(), 'output': [{'type': 'message',
                     'role': 'assistant', 'content': [{'type': 'refusal', 'refusal': 'private-provider-body'}]}]}),
        'redirect': ('PROVIDER_UNAVAILABLE', b'moved'),
        'tool-call': ('INVALID_OUTPUT', {**completed(), 'output': [{'type': 'function_call'}]}),
        'unexpected-tier': ('INVALID_OUTPUT', {**completed(), 'service_tier': 'priority'}),
    }[failure]
    attempts = 0

    async def send(request):
        nonlocal attempts
        attempts += 1
        if failure == 'timeout':
            raise httpx.ReadTimeout('private-provider-body', request=request)
        if failure == 'slow-response':
            await asyncio.sleep(0.5)
        status = {'rate-limit': 429, 'redirect': 307}.get(failure, 200)
        raw = response if isinstance(response, bytes) else json.dumps(response).encode()
        return httpx.Response(status, headers={'location': 'https://example.invalid/'}, stream=Body(raw))

    limits = ProviderLimits(deadline_ms=100) if failure == 'slow-response' else ProviderLimits()
    service, ledger = service_for(monkeypatch, tmp_path, send, limits=limits)
    result = invoke(service, limits=limits)
    assert isinstance(result, AssistantUnavailable)
    assert result.code == expected and result.persisted is False
    assert 'private-provider-body' not in result.model_dump_json()
    assert 'private-provider-body'.encode() not in (ledger.directory / 'usage.sqlite3').read_bytes()
    assert attempts == 1
    assert ledger_row(ledger)[-1] in {expected, 'CANCELLED'}
    if failure in {'timeout', 'slow-response', 'rate-limit', 'malformed-envelope',
                   'oversized', 'usage-exceeded', 'redirect', 'unexpected-tier'}:
        assert ledger_row(ledger)[0] == 12000 * 750 + 2000 * 4500


@pytest.mark.parametrize(('limits', 'with_key', 'prompt', 'expected'), [
    (ProviderLimits(input_tokens=100), True, PROMPT, 'BUDGET_EXCEEDED'),
    (ProviderLimits(max_cost_usd=0.001), True, PROMPT, 'BUDGET_EXCEEDED'),
    (ProviderLimits(), False, PROMPT, 'PROVIDER_UNAVAILABLE'),
    (ProviderLimits(), True, 'Unapproved private project', 'CONTEXT_UNAVAILABLE'),
])
def test_rejects_before_egress(monkeypatch, tmp_path, documents, limits, with_key, prompt, expected):
    attempts = []

    async def send(request):
        attempts.append(request)
        return httpx.Response(500)

    service, ledger = service_for(monkeypatch, tmp_path, send, limits=limits, with_key=with_key)
    assert invoke(service, prompt=prompt, limits=limits).code == expected
    assert attempts == []
    assert not ledger.directory.exists()


def test_persisted_session_budget_blocks_further_egress(monkeypatch, tmp_path, documents):
    attempts = []

    async def send(request):
        attempts.append(request)
        return httpx.Response(429)

    service, ledger = service_for(monkeypatch, tmp_path, send)
    session_id = uuid4()
    request_id = uuid4()
    ledger.reserve(request_id, session_id, '0' * 64, 991_000_000)
    service, _ = service_for(monkeypatch, tmp_path, send)
    assert invoke(service, session_id=session_id).code == 'BUDGET_EXCEEDED'
    assert invoke(service, session_id=session_id, request_id=request_id).code == 'BUDGET_EXCEEDED'
    assert attempts == []
    assert ledger_row(ledger)[0] == 991_000_000


def test_competing_attempts_reserve_atomically(monkeypatch, tmp_path, documents):
    calls = []

    async def send(request):
        calls.append(request)
        return httpx.Response(429)

    service, ledger = service_for(monkeypatch, tmp_path, send)
    session_id = uuid4()
    ledger.reserve(uuid4(), session_id, '0' * 64, 975_000_000)

    async def compete():
        return await asyncio.gather(*(service.generate(
            request_id=uuid4(), session_id=session_id, task_text=PROMPT, output=OUTPUT,
        ) for _ in range(2)))

    assert sorted(result.code for result in asyncio.run(compete())) == [
        'BUDGET_EXCEEDED', 'RATE_LIMITED']
    assert len(calls) == 1


def test_unavailable_accounting_blocks_egress(monkeypatch, tmp_path, documents):
    attempts = []

    async def send(request):
        attempts.append(request)
        return httpx.Response(500)

    service, ledger = service_for(monkeypatch, tmp_path, send)
    ledger.directory.mkdir()
    (ledger.directory / 'usage.sqlite3').mkdir()
    assert invoke(service).code == 'PROVIDER_UNAVAILABLE'
    assert attempts == []
