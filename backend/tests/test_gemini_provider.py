import asyncio
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import sqlite3
from uuid import uuid4

import httpx
import pytest
from pydantic import TypeAdapter

from app.ai.contracts import ProviderLimits, ProviderUnavailableError, RequirementQuestion
from app.ai.gemini import (
    API_ROOT, LEDGER_FILE, MODEL, GeminiPilotAuthorization, GeminiProvider, GeminiQuotaLedger,
    GeminiSettings, gemini_payload, minimal_payload, retry_after,
)
from app.ai.gemini_smoke import _clarification_checks
from app.ai.service import AssistantService, configured_provider

OUTPUT = TypeAdapter(RequirementQuestion)
PROMPT = 'Synthetic DB fixture with missing nominal voltage in V.'
KEY = 'AQ.' + 'fake-canary-' + 'a' * 23
ANSWER = json.dumps({
    'requirement_id': 'nominal_voltage', 'reason': 'missing',
    'expected_unit': 'V', 'question': 'What is the nominal voltage?',
})


def envelope(answer=ANSWER):
    return {
        'modelVersion': MODEL,
        'usageMetadata': {'promptTokenCount': 150, 'candidatesTokenCount': 45,
                          'thoughtsTokenCount': 5, 'totalTokenCount': 200},
        'candidates': [{'finishReason': 'STOP', 'content': {
            'role': 'model', 'parts': [{'text': answer, 'thoughtSignature': 'ignored'}],
        }}],
    }


def policy(prompt=PROMPT, redactions=()):
    payload = gemini_payload(prompt, OUTPUT, ProviderLimits(), redactions)
    return GeminiPilotAuthorization('offline synthetic fixture', MODEL,
                                    frozenset({sha256(payload).hexdigest()}), redactions)


def fixture(tmp_path, reply, *, settings=None, ledger=None, authorization=None):
    requests = []

    async def send(request):
        requests.append(request)
        return await reply(request)

    ledger = ledger or GeminiQuotaLedger(tmp_path)
    service = AssistantService(GeminiProvider(settings or GeminiSettings(api_key=KEY),
                               authorization or policy(), ledger, transport=httpx.MockTransport(send)))
    return service, requests, ledger


async def generate(service, prompt=PROMPT):
    return await service.generate(request_id=uuid4(), session_id=uuid4(), task_text=prompt, output=OUTPUT)


async def success(_):
    return httpx.Response(200, json=envelope())


@pytest.mark.parametrize(('question', 'reason', 'expected_unit', 'passes'), [
    ('What unit did the author use for the entry 18?', 'ambiguous_unit', 'A', True),
    ('Did the author mean amps?', 'ambiguous_unit', 'A', True),
    ('Can you confirm the feeder current?', 'ambiguous_unit', 'A', False),
    ('Can you confirm a value?', 'ambiguous_unit', 'A', False),
    ('Is the feeder rated for 32 A?', 'ambiguous_unit', 'A', False),
    ('What unit did the author use?', 'missing', 'A', False),
    ('What unit did the author use?', 'ambiguous_unit', 'unknown', False),
])
def test_ambiguous_smoke_checks_require_source_clarification(question, reason, expected_unit, passes):
    proposal = RequirementQuestion(requirement_id='feeder_current', question=question,
                                   reason=reason, expected_unit=expected_unit)
    assert all(_clarification_checks(proposal, 'ambiguous').values()) is passes


def test_env_selects_exact_model_defaults_and_keeps_key_private(monkeypatch, tmp_path):
    monkeypatch.setenv('AI_PROVIDER', 'gemini')
    monkeypatch.setenv('GEMINI_API_KEY', KEY)
    monkeypatch.setenv('GEMINI_MODEL', MODEL)
    for name in ('GEMINI_RPM', 'GEMINI_TPM', 'GEMINI_RPD'):
        monkeypatch.delenv(name, raising=False)
    provider = configured_provider(policy(), tmp_path)
    assert (provider.settings.model, provider.settings.rpm, provider.settings.tpm,
            provider.settings.rpd) == (MODEL, 5, 250_000, 20)
    assert KEY not in repr(provider.settings)
    monkeypatch.setenv('GEMINI_RPM', '15')
    monkeypatch.setenv('GEMINI_RPD', '500')
    monkeypatch.setenv('GEMINI_MODEL', 'gemini-3.5-flash-lite')
    effective = configured_provider(policy(), tmp_path).settings
    assert (effective.model, effective.rpm, effective.tpm, effective.rpd) == (
        'gemini-3.5-flash-lite', 5, 250_000, 20,
    )
    monkeypatch.setenv('GEMINI_RPM', '0')
    with pytest.raises(ProviderUnavailableError):
        configured_provider(policy(), tmp_path)
    monkeypatch.setenv('GEMINI_RPM', '5')
    monkeypatch.delenv('GEMINI_MODEL')
    with pytest.raises(ProviderUnavailableError):
        configured_provider(policy(), tmp_path)
    monkeypatch.setenv('AI_PROVIDER', 'openai')
    with pytest.raises(ProviderUnavailableError):
        configured_provider(policy(), tmp_path)


def test_structured_response_privacy_and_accounting(tmp_path):
    prompt = PROMPT + f' Private Site {KEY} test@example.net {uuid4()}'
    service, calls, ledger = fixture(tmp_path, success,
                                     authorization=policy(prompt, ('Private Site',)))
    document = tmp_path / 'document.json'
    document.write_bytes(b'{"sequence":4,"voltage":null}')
    result = asyncio.run(generate(service, prompt))
    assert result == OUTPUT.validate_json(ANSWER)
    request, = calls
    assert str(request.url) == f'{API_ROOT}/{MODEL}:generateContent'
    assert request.headers['x-goog-api-key'] == KEY
    body = json.loads(request.content)
    assert body['contents'][0]['parts'] == [{'text': PROMPT + ' [redacted]' * 4}]
    assert set(body) == {'systemInstruction', 'contents', 'generationConfig'}
    config = body['generationConfig']
    assert config['maxOutputTokens'] == 2000
    assert 'candidateCount' not in config
    assert config['responseFormat']['text']['mimeType'] == 'APPLICATION_JSON'
    assert config['responseFormat']['text']['schema']['additionalProperties'] is False
    assert KEY.encode() not in request.content
    with sqlite3.connect(ledger.directory / LEDGER_FILE) as db:
        assert db.execute('SELECT model_version, tokens, input_tokens, output_tokens, outcome '
                          'FROM gemini_requests').fetchone() == (MODEL, 200, 150, 50, 'OK')
    assert KEY.encode() not in (ledger.directory / LEDGER_FILE).read_bytes()
    assert document.read_bytes() == b'{"sequence":4,"voltage":null}'


@pytest.mark.parametrize(('case', 'code'), [
    ('429', 'RATE_LIMITED'), ('quota-rpc', 'RATE_LIMITED'), ('404', 'PROVIDER_UNAVAILABLE'),
    ('503', 'PROVIDER_UNAVAILABLE'), ('redirect', 'PROVIDER_UNAVAILABLE'),
    ('timeout', 'TIMEOUT'), ('json', 'INVALID_OUTPUT'), ('coercion', 'INVALID_OUTPUT'),
    ('duplicate', 'INVALID_OUTPUT'), ('oversized', 'INVALID_OUTPUT'), ('echoed-key', 'INVALID_OUTPUT'),
    ('tool', 'INVALID_OUTPUT'), ('finish', 'INVALID_OUTPUT'), ('model', 'INVALID_OUTPUT'),
    ('token-limit', 'BUDGET_EXCEEDED'),
])
def test_errors_are_sanitized_and_never_retried(tmp_path, case, code):
    async def reply(request):
        data = envelope()
        if case in {'429', '404', '503', 'redirect', 'quota-rpc'}:
            status = {'redirect': 307, 'quota-rpc': 403}.get(case, int(case) if case.isnumeric() else 0)
            rpc = 'RESOURCE_EXHAUSTED' if case == 'quota-rpc' else 'NOT_FOUND'
            return httpx.Response(status, json={'error': {'status': rpc, 'message': KEY}},
                                  headers={'location': 'https://example.invalid'})
        if case == 'timeout':
            raise httpx.ReadTimeout(KEY, request=request)
        if case == 'json':
            return httpx.Response(200, content=b'{')
        if case == 'oversized':
            return httpx.Response(200, content=b'x' * 32769)
        if case == 'coercion':
            data = envelope(ANSWER.replace('"V"', '1'))
        if case == 'duplicate':
            data = envelope(ANSWER.replace('{', '{"reason":"conflicting",', 1))
        if case == 'echoed-key':
            data = envelope(ANSWER.replace('What is the nominal voltage?', KEY))
        if case == 'tool':
            data['candidates'][0]['content']['parts'].append({'functionCall': {'name': 'write'}})
        if case == 'finish':
            data['candidates'][0]['finishReason'] = 'MAX_TOKENS'
        if case == 'model':
            data['modelVersion'] = 'gemini-other-model'
        if case == 'token-limit':
            data['usageMetadata'].update(promptTokenCount=12001, totalTokenCount=12051)
        return httpx.Response(200, json=data)

    service, calls, _ = fixture(tmp_path, reply)
    result = asyncio.run(generate(service))
    assert result.code == code
    assert KEY not in result.model_dump_json()
    assert len(calls) == 1


def test_unapproved_payload_or_model_has_no_egress(tmp_path):
    service, calls, _ = fixture(tmp_path, success)
    assert asyncio.run(generate(service, 'Real company data')).code == 'CONTEXT_UNAVAILABLE'
    different = GeminiSettings(model='gemini-other-model', api_key=KEY)
    alternate, alternate_calls, _ = fixture(tmp_path, success, settings=different)
    assert asyncio.run(generate(alternate)).code == 'CONTEXT_UNAVAILABLE'
    assert not calls and not alternate_calls
    assert not (tmp_path / LEDGER_FILE).exists()


def test_rpm_is_atomic_and_survives_provider_recreation(tmp_path):
    service, calls, _ = fixture(tmp_path, success)

    async def compete():
        return await asyncio.gather(*(generate(service) for _ in range(8)))

    results = asyncio.run(compete())
    assert len(calls) == 5
    assert sum(getattr(result, 'code', None) == 'RATE_LIMITED' for result in results) == 3
    shared, new_calls, _ = fixture(tmp_path, success)
    assert asyncio.run(generate(shared)).code == 'RATE_LIMITED'
    assert not new_calls


def test_daily_count_uses_pacific_midnight_and_rolling_rpm(tmp_path):
    now = datetime(2026, 12, 8, 7, 50, tzinfo=timezone.utc)
    ledger = GeminiQuotaLedger(tmp_path, clock=lambda: now)
    service, calls, _ = fixture(tmp_path, success, ledger=ledger)

    async def daily():
        nonlocal now
        for _ in range(4):
            for _ in range(5):
                assert isinstance(await generate(service), RequirementQuestion)
            now += timedelta(seconds=60)
        assert (await generate(service)).code == 'RATE_LIMITED'
        now = datetime(2026, 12, 8, 8, 0, tzinfo=timezone.utc)
        assert isinstance(await generate(service), RequirementQuestion)

    asyncio.run(daily())
    assert len(calls) == 21


def test_token_quota_holds_uncertain_usage_until_the_window_expires(tmp_path):
    now = datetime(2026, 12, 8, tzinfo=timezone.utc)
    ledger = GeminiQuotaLedger(tmp_path, clock=lambda: now)
    settings = GeminiSettings(api_key=KEY, tpm=14_500)

    async def failed(_):
        return httpx.Response(503)

    service, calls, _ = fixture(tmp_path, failed, settings=settings, ledger=ledger)
    assert asyncio.run(generate(service)).code == 'PROVIDER_UNAVAILABLE'
    now += timedelta(seconds=59)
    assert asyncio.run(generate(service)).code == 'BUDGET_EXCEEDED'
    assert len(calls) == 1
    now += timedelta(seconds=1)
    assert asyncio.run(generate(service)).code == 'PROVIDER_UNAVAILABLE'
    assert len(calls) == 2


def test_transient_retry_reserves_every_attempt_and_deduplicates_logical_id(tmp_path, monkeypatch):
    import app.ai.gemini as gemini

    calls = 0
    delays = []

    async def reply(_):
        nonlocal calls
        calls += 1
        if calls < 3:
            return httpx.Response(503, json={'error': {'status': 'UNAVAILABLE', 'message': KEY}},
                                  headers={'Retry-After': '2'} if calls == 1 else {})
        return httpx.Response(200, json=envelope())

    async def sleep(seconds):
        delays.append(seconds)

    monkeypatch.setattr(gemini.asyncio, 'sleep', sleep)
    monkeypatch.setattr(gemini, 'uniform', lambda low, high: high / 2)
    service, requests, ledger = fixture(tmp_path, reply)
    request_id = uuid4()

    async def run():
        for expected in (None, 'RATE_LIMITED'):
            result = await service.generate(request_id=request_id, session_id=uuid4(),
                                            task_text=PROMPT, output=OUTPUT)
            assert getattr(result, 'code', None) == expected

    asyncio.run(run())
    assert delays == [2, 1]
    assert len(requests) == 3
    assert len({request.content for request in requests}) == 1
    with sqlite3.connect(ledger.directory / LEDGER_FILE) as db:
        assert db.execute('SELECT tokens, outcome FROM gemini_requests ORDER BY started').fetchall() == [
            (14000, 'PROVIDER_UNAVAILABLE'), (14000, 'PROVIDER_UNAVAILABLE'), (200, 'OK'),
        ]


@pytest.mark.parametrize(('status', 'rpc', 'retry', 'rpm', 'attempts', 'code'), [
    (503, 'UNAVAILABLE', '0', 5, 3, 'PROVIDER_UNAVAILABLE'),
    (500, 'INTERNAL', '0', 1, 1, 'RATE_LIMITED'),
    (502, 'UNAVAILABLE', '30', 5, 1, 'PROVIDER_UNAVAILABLE'),
    (504, 'DEADLINE_EXCEEDED', '0', 5, 1, 'TIMEOUT'),
    (429, 'RESOURCE_EXHAUSTED', '0', 5, 1, 'RATE_LIMITED'),
])
def test_retry_bounds_and_quota(tmp_path, monkeypatch, status, rpc, retry, rpm, attempts, code):
    monkeypatch.setattr('app.ai.gemini.uniform', lambda low, high: 0)

    async def reply(_):
        return httpx.Response(status, json={'error': {'status': rpc}}, headers={'Retry-After': retry})

    service, calls, _ = fixture(tmp_path, reply, settings=GeminiSettings(api_key=KEY, rpm=rpm))
    assert asyncio.run(generate(service)).code == code
    assert len(calls) == attempts


def test_retry_after_supports_http_date():
    now = datetime(2026, 12, 8, 5, 0, tzinfo=timezone.utc)
    assert retry_after('Tue, 08 Dec 2026 05:00:04 GMT', now) == 4
    assert retry_after('Tue, 08 Dec 2026 04:59:59 GMT', now) == 0
    assert retry_after('bad date', now) == 0


def test_complete_error_diagnostic_is_sanitized(tmp_path):
    from app.ai.gemini import GeminiAPIError

    async def reply(_):
        return httpx.Response(503, json={
            'error': {'status': 'UNAVAILABLE', 'message': 'High demand ' + KEY,
                      'details': [{'credential': KEY, 'reason': 'OVERLOADED'}]},
        }, headers={'x-request-id': '32153ec1-109a-4008-a0d5-7922ed5d0c14',
                    'set-cookie': KEY, 'retry-after': '120'})

    provider = GeminiProvider(GeminiSettings(api_key=KEY), policy(), GeminiQuotaLedger(tmp_path),
                              transport=httpx.MockTransport(reply))
    with pytest.raises(GeminiAPIError) as failed:
        asyncio.run(provider.generate(request_id=uuid4(), session_id=uuid4(), task_text=PROMPT,
                                      output=OUTPUT, limits=ProviderLimits()))
    detail = failed.value.diagnostic
    assert detail['headers']['x-request-id'] == '32153ec1-109a-4008-a0d5-7922ed5d0c14'
    assert detail['error_body']['error']['message'] == 'High demand [redacted]'
    assert detail['error_body']['error']['details'] == [{'credential': '[redacted]', 'reason': 'OVERLOADED'}]
    assert 'set-cookie' not in detail['headers'] and KEY not in json.dumps(detail)


def test_server_error_with_generation_evidence_is_not_retried(tmp_path):
    async def reply(_):
        return httpx.Response(503, json={
            'error': {'status': 'UNAVAILABLE'}, 'usageMetadata': {'totalTokenCount': 200},
        })

    service, calls, _ = fixture(tmp_path, reply)
    assert asyncio.run(generate(service)).code == 'PROVIDER_UNAVAILABLE'
    assert len(calls) == 1


def test_model_lookup_and_minimal_text_have_separate_quota_entries(tmp_path):
    payload = minimal_payload(ProviderLimits())
    authorization = GeminiPilotAuthorization('synthetic OK', MODEL,
                                              frozenset({sha256(payload).hexdigest()}))

    async def reply(request):
        if request.method == 'GET':
            assert str(request.url) == f'{API_ROOT}/{MODEL}'
            return httpx.Response(200, json={'name': f'models/{MODEL}',
                                           'supportedGenerationMethods': ['generateContent']})
        assert request.content == payload
        assert 'responseFormat' not in json.loads(payload)['generationConfig']
        return httpx.Response(200, json=envelope('OK'))

    provider = GeminiProvider(GeminiSettings(api_key=KEY), authorization, GeminiQuotaLedger(tmp_path),
                              transport=httpx.MockTransport(reply))
    assert asyncio.run(provider.check_model(uuid4()))['supports_generate_content']
    assert asyncio.run(provider.check_minimal(uuid4()))['usage'] == {
        'input_tokens': 150, 'output_tokens': 50,
    }
    with sqlite3.connect(tmp_path / LEDGER_FILE) as db:
        assert db.execute('SELECT tokens FROM gemini_requests ORDER BY started').fetchall() == [(0,), (200,)]

    async def unavailable(request):
        assert request.content == payload
        return httpx.Response(503, json={'error': {'status': 'UNAVAILABLE'}})

    provider = GeminiProvider(GeminiSettings(api_key=KEY), authorization, GeminiQuotaLedger(tmp_path),
                              transport=httpx.MockTransport(unavailable))
    with pytest.raises(ProviderUnavailableError):
        asyncio.run(provider.check_minimal(uuid4(), retry=False))
    with sqlite3.connect(tmp_path / LEDGER_FILE) as db:
        assert db.execute('SELECT tokens FROM gemini_requests ORDER BY started').fetchall() == [
            (0,), (200,), (14000,),
        ]
