"""Text-only Gemini Developer API transport for approved synthetic requests."""
import asyncio
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
import json
import os
from pathlib import Path
from random import uniform
import re
import sqlite3
from time import monotonic
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from pydantic import TypeAdapter

from app.ai.contracts import ProviderLimits, ProviderUnavailableError
from app.ai.provider import (
    INSTRUCTIONS, MAX_BODY, T, check_object_schema, open_private_ledger, redact, strict_json,
)
from app.observability import emit

MODEL = 'gemini-4-hydrogen'
API_ROOT = 'https://generativelanguage.googleapis.com/v1beta/models'
ADAPTER_VERSION = 'gemini-generate-content-v1'
LEDGER_FILE = 'gemini-usage.sqlite3'
MODEL_ID = re.compile(r'gemini-[a-z0-9]+(?:[.-][a-z0-9]+)*', re.ASCII)
GOOGLE_STATUS = frozenset({
    'INVALID_ARGUMENT', 'FAILED_PRECONDITION', 'UNAUTHENTICATED', 'PERMISSION_DENIED',
    'NOT_FOUND', 'RESOURCE_EXHAUSTED', 'INTERNAL', 'UNAVAILABLE', 'DEADLINE_EXCEEDED',
})
MAX_ATTEMPTS = 3
RETRYABLE_HTTP = {500, 502, 503}
DIAGNOSTIC_HEADERS = {
    'date', 'retry-after', 'content-type', 'content-encoding', 'server', 'server-timing',
    'x-request-id', 'x-goog-request-id', 'x-google-request-id', 'x-guploader-uploadid',
    'x-gemini-service-tier', 'x-cloud-trace-context', 'via',
}


def retry_after(value: str | None, now: datetime) -> float:
    if not value:
        return 0
    if re.fullmatch(r'[0-9]{1,12}', value):
        return float(value)
    try:
        date = parsedate_to_datetime(value)
        return max(0, (date - now).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return 0


def sanitize_diagnostic(value, key: str):
    if isinstance(value, dict):
        return {
            redact(name, (key,)): (
                '[redacted]' if re.search(r'authorization|credential|api.?key|secret|cookie', name, re.I)
                else sanitize_diagnostic(item, key)
            )
            for name, item in value.items()
        }
    if isinstance(value, list):
        return [sanitize_diagnostic(item, key) for item in value]
    if isinstance(value, str):
        return redact(value, (key,))
    return value


@dataclass(frozen=True)
class GeminiSettings:
    model: str = MODEL
    rpm: int = 5
    tpm: int = 250_000
    rpd: int = 20
    api_key: str = field(default='', repr=False)

    def __post_init__(self):
        if (len(self.model) > 100 or not MODEL_ID.fullmatch(self.model)
                or not re.fullmatch(r'[A-Za-z0-9_.-]{1,512}', self.api_key)
                or any(type(value) is not int or not 1 <= value <= ceiling
                       for value, ceiling in ((self.rpm, 5), (self.tpm, 250_000), (self.rpd, 20)))):
            raise ProviderUnavailableError('PROVIDER_UNAVAILABLE')

    @classmethod
    def load(cls):
        try:
            return cls(model=os.getenv('GEMINI_MODEL', ''), api_key=os.getenv('GEMINI_API_KEY', ''),
                       rpm=min(5, int(os.getenv('GEMINI_RPM', '5'))),
                       tpm=min(250_000, int(os.getenv('GEMINI_TPM', '250000'))),
                       rpd=min(20, int(os.getenv('GEMINI_RPD', '20'))))
        except ValueError:
            raise ProviderUnavailableError('PROVIDER_UNAVAILABLE') from None


@dataclass(frozen=True)
class GeminiPilotAuthorization:
    decision_reference: str
    model: str
    approved_payload_digests: frozenset[str]
    redactions: tuple[str, ...] = field(default=(), repr=False)

    def __post_init__(self):
        if (not self.decision_reference.strip() or not MODEL_ID.fullmatch(self.model)
                or not self.approved_payload_digests
                or any(not re.fullmatch(r'[0-9a-f]{64}', value)
                       for value in self.approved_payload_digests)):
            raise ValueError('Invalid Gemini pilot authorization.')


def gemini_payload(task_text: str, output: TypeAdapter, limits: ProviderLimits,
                   redactions: tuple[str, ...] = ()) -> bytes:
    if not task_text.strip() or len(task_text.encode()) > 65536:
        raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
    schema = output.json_schema()
    if schema.get('type') != 'object':
        raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
    check_object_schema(schema)
    return json.dumps({
        'systemInstruction': {'parts': [{'text': INSTRUCTIONS}]},
        'contents': [{'role': 'user', 'parts': [{'text': redact(task_text, redactions)}]}],
        'generationConfig': {
            'maxOutputTokens': limits.output_tokens,
            'responseFormat': {'text': {'mimeType': 'APPLICATION_JSON', 'schema': schema}},
        },
    }, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def minimal_payload(limits: ProviderLimits) -> bytes:
    return json.dumps({
        'contents': [{'role': 'user', 'parts': [{'text': 'Respond with exactly OK.'}]}],
        'generationConfig': {'maxOutputTokens': limits.output_tokens},
    }, separators=(',', ':')).encode()


@dataclass(frozen=True)
class GeminiUsage:
    input_tokens: int
    output_tokens: int  # Includes any thinking tokens.


class GeminiQuotaLedger:
    """One backend data directory shares quotas across processes, sessions and keys."""

    def __init__(self, directory: Path, *, clock: Callable[[], datetime] | None = None):
        self.directory = directory
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        try:
            self._pacific = ZoneInfo('America/Los_Angeles')
        except ZoneInfoNotFoundError:
            raise ProviderUnavailableError('PROVIDER_UNAVAILABLE') from None

    def reserve(self, request_id: UUID, digest: str, settings: GeminiSettings, tokens: int):
        if tokens > settings.tpm:
            raise ProviderUnavailableError('BUDGET_EXCEEDED')
        with closing(open_private_ledger(self.directory, LEDGER_FILE)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            now = self._clock()
            stamp = now.timestamp()
            day = now.astimezone(self._pacific).date().isoformat()
            db.execute('''
                CREATE TABLE IF NOT EXISTS gemini_requests (
                    request_id TEXT PRIMARY KEY, started REAL NOT NULL, day TEXT NOT NULL,
                    digest TEXT NOT NULL, model TEXT NOT NULL, adapter_version TEXT NOT NULL,
                    schema_version TEXT NOT NULL, tokens INTEGER NOT NULL,
                    model_version TEXT, input_tokens INTEGER, output_tokens INTEGER,
                    elapsed_ms INTEGER, outcome TEXT
                )
            ''')
            db.execute('DELETE FROM gemini_requests WHERE started < ?', (stamp - 30 * 86400,))
            daily, minute, reserved = db.execute('''
                SELECT COUNT(CASE WHEN day=? THEN 1 END),
                       COUNT(CASE WHEN started>? THEN 1 END),
                       COALESCE(SUM(CASE WHEN started>? THEN tokens END), 0)
                FROM gemini_requests
            ''', (day, stamp - 60, stamp - 60)).fetchone()
            if daily >= settings.rpd or minute >= settings.rpm:
                raise ProviderUnavailableError('RATE_LIMITED')
            if reserved + tokens > settings.tpm:
                raise ProviderUnavailableError('BUDGET_EXCEEDED')
            try:
                db.execute('''
                    INSERT INTO gemini_requests
                        (request_id, started, day, digest, model, adapter_version, schema_version, tokens)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ''', (str(request_id), stamp, day, digest, settings.model, ADAPTER_VERSION, '1.0.0', tokens))
            except sqlite3.IntegrityError:
                raise ProviderUnavailableError('RATE_LIMITED') from None

    def finish(self, request_id: UUID, usage: GeminiUsage | None, model_version: str | None,
               elapsed_ms: int, outcome: str):
        with closing(open_private_ledger(self.directory, LEDGER_FILE)) as db, db:
            counts = (usage.input_tokens, usage.output_tokens) if usage else (None, None)
            db.execute('''
                UPDATE gemini_requests SET tokens=COALESCE(?, tokens), model_version=?, input_tokens=?,
                    output_tokens=?, elapsed_ms=?, outcome=?
                WHERE request_id=? AND outcome IS NULL
            ''', (sum(counts) if usage else None, model_version, *counts, elapsed_ms, outcome, str(request_id)))


class GeminiAPIError(ProviderUnavailableError):
    """Expose a bounded, redacted verification record without a raw response."""

    def __init__(self, status: int, rpc_status: str | None, diagnostic: dict,
                 retry_delay: float, has_result: bool):
        self.status = status
        self.rpc_status = rpc_status if rpc_status in GOOGLE_STATUS else None
        self.diagnostic = diagnostic
        self.retry_delay = retry_delay
        self.retryable = (status in RETRYABLE_HTTP and self.rpc_status in {'INTERNAL', 'UNAVAILABLE'}
                          and not has_result)
        super().__init__('RATE_LIMITED' if status == 429 or self.rpc_status == 'RESOURCE_EXHAUSTED'
                         else 'TIMEOUT' if status in {408, 504} else 'PROVIDER_UNAVAILABLE')


class GeminiProvider:
    def __init__(self, settings: GeminiSettings, authorization: GeminiPilotAuthorization,
                 ledger: GeminiQuotaLedger, *, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self._authorization = authorization
        self._ledger = ledger
        self._transport = transport

    async def generate(self, *, request_id: UUID, session_id: UUID, task_text: str,
                       output: TypeAdapter[T], limits: ProviderLimits, retry: bool = True) -> T:
        policy = self._authorization
        settings = self.settings
        key = settings.api_key
        payload = gemini_payload(task_text, output, limits, (*policy.redactions, key))
        if len(payload) + 1024 > limits.input_tokens:
            raise ProviderUnavailableError('BUDGET_EXCEEDED')
        digest = sha256(payload).hexdigest()
        if settings.model != policy.model or digest not in policy.approved_payload_digests:
            raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
        answer, _ = await self._run(request_id, payload, digest, limits, output, retry=retry)
        return answer

    async def check_model(self, request_id: UUID, *, retry: bool = True):
        """Read only the configured model metadata, charging one request to local quota."""
        if self.settings.model != self._authorization.model:
            raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
        _, evidence = await self._run(
            request_id, None, sha256(self.settings.model.encode()).hexdigest(), ProviderLimits(), None,
            retry=retry,
        )
        return evidence

    async def check_minimal(self, request_id: UUID, *, retry: bool = True):
        limits = ProviderLimits()
        payload = minimal_payload(limits)
        digest = sha256(payload).hexdigest()
        if (self.settings.model != self._authorization.model
                or digest not in self._authorization.approved_payload_digests):
            raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
        _, evidence = await self._run(request_id, payload, digest, limits, None, minimal=True, retry=retry)
        return evidence

    async def _run(self, request_id, payload, digest, limits, output, *, minimal=False, retry=True):
        end = monotonic() + limits.deadline_ms / 1000
        attempts = MAX_ATTEMPTS if retry else 1
        for attempt in range(attempts):
            attempt_id = request_id if attempt == 0 else uuid5(request_id, f'gemini-retry-{attempt}')
            try:
                return await self._attempt(attempt_id, payload, digest, limits, output, end, minimal)
            except GeminiAPIError as exc:
                # A timeout or an ambiguous gateway timeout may have completed generation.
                # Retry only explicit transient server rejections, never transport failures.
                if attempt == attempts - 1 or not exc.retryable:
                    raise
                delay = max(exc.retry_delay, uniform(0, 2 ** attempt))
                if monotonic() + delay >= end:
                    raise
                await asyncio.sleep(delay)

    async def _attempt(self, request_id, payload, digest, limits, output, end, minimal):
        token_ceiling = limits.input_tokens + limits.output_tokens
        try:
            await asyncio.to_thread(self._ledger.reserve, request_id, digest, self.settings,
                                    token_ceiling if payload is not None else 0)
        except (OSError, sqlite3.Error):
            raise ProviderUnavailableError('PROVIDER_UNAVAILABLE') from None

        usage = version = None
        outcome = 'PROVIDER_UNAVAILABLE'
        started = monotonic()
        try:
            remaining = end - monotonic()
            if remaining <= 0:
                raise ProviderUnavailableError('TIMEOUT')
            envelope, evidence = await asyncio.wait_for(self._send(payload, remaining), remaining)
            if payload is None:
                evidence['model_name_matches'] = envelope.get('name') == f'models/{self.settings.model}'
                methods = envelope.get('supportedGenerationMethods', [])
                evidence['supports_generate_content'] = isinstance(methods, list) and 'generateContent' in methods
                outcome = 'OK'
                return None, evidence
            reported_version = envelope.get('modelVersion')
            if isinstance(reported_version, str) and re.fullmatch(
                re.escape(self.settings.model) + r'(?:[-.][a-zA-Z0-9.]{1,40})?', reported_version,
            ) and self.settings.api_key not in reported_version:
                version = reported_version
            usage = self._read_usage(envelope)
            if reported_version is not None and version is None:
                raise ProviderUnavailableError('INVALID_OUTPUT')
            if usage.input_tokens > limits.input_tokens or usage.output_tokens > limits.output_tokens:
                raise ProviderUnavailableError('BUDGET_EXCEEDED')
            answer = self._decode(envelope, output, self.settings.api_key)
            evidence['usage'] = {'input_tokens': usage.input_tokens, 'output_tokens': usage.output_tokens}
            evidence['model_version'] = version
            if minimal and answer.strip() != 'OK':
                raise ProviderUnavailableError('INVALID_OUTPUT')
            outcome = 'OK'
            return answer, evidence
        except ProviderUnavailableError as exc:
            outcome = exc.code
            if isinstance(exc, GeminiAPIError):
                exc.diagnostic['local_attempt_id'] = str(request_id)
                emit('diagnostic', status='failed', code=f'GEMINI_HTTP_{exc.status}',
                     elapsed_ms=exc.diagnostic['elapsed_ms'], request_id=request_id)
            raise
        except (asyncio.TimeoutError, httpx.TimeoutException):
            outcome = 'TIMEOUT'
            raise ProviderUnavailableError('TIMEOUT') from None
        except asyncio.CancelledError:
            outcome = 'CANCELLED'
            raise
        except (httpx.HTTPError, OSError):
            raise ProviderUnavailableError('PROVIDER_UNAVAILABLE') from None
        finally:
            try:
                await asyncio.to_thread(self._ledger.finish, request_id, usage, version,
                                        round((monotonic() - started) * 1000), outcome)
            except (OSError, sqlite3.Error):
                raise ProviderUnavailableError('PROVIDER_UNAVAILABLE') from None

    async def _send(self, payload: bytes | None, deadline: float) -> tuple[dict, dict]:
        key = self.settings.api_key
        headers = {'x-goog-api-key': key, 'content-type': 'application/json',
                   'accept-encoding': 'identity'}
        endpoint = f'{API_ROOT}/{self.settings.model}'
        if payload is not None:
            endpoint += ':generateContent'
        started = monotonic()
        async with httpx.AsyncClient(transport=self._transport, trust_env=False,
                                     follow_redirects=False, timeout=deadline) as client:
            async with client.stream('POST' if payload is not None else 'GET', endpoint,
                                     headers=headers, content=payload) as response:
                data = await self._read_body(response)
                now = datetime.now(timezone.utc)
                evidence = {
                    'timestamp_utc': now.isoformat(), 'http_status': response.status_code,
                    'elapsed_ms': round((monotonic() - started) * 1000),
                    'headers': {
                        name: (value if ('request-id' in name or name == 'x-guploader-uploadid')
                               and key not in value and re.fullmatch(r'[A-Za-z0-9_.:-]{1,250}', value)
                               and not value.startswith(('AIza', 'AQ.', 'sk-'))
                               else redact(value, (key,)))
                        for name, value in response.headers.items() if name in DIAGNOSTIC_HEADERS
                    },
                }
                if response.status_code != 200:
                    error = data.get('error') if data else None
                    status = error.get('status') if isinstance(error, dict) else None
                    evidence['error_body'] = sanitize_diagnostic(data, key)
                    raise GeminiAPIError(
                        response.status_code, status if isinstance(status, str) else None, evidence,
                        retry_after(response.headers.get('retry-after'), now),
                        bool(data and ('candidates' in data or 'usageMetadata' in data)),
                    )
                if data is None:
                    raise ProviderUnavailableError('INVALID_OUTPUT')
                return data, evidence

    @staticmethod
    async def _read_body(response: httpx.Response) -> dict | None:
        if response.headers.get('content-encoding', 'identity').lower() != 'identity':
            return None
        body = bytearray()
        async for chunk in response.aiter_bytes(chunk_size=4096):
            if len(body) + len(chunk) > MAX_BODY:
                return None
            body.extend(chunk)
        try:
            data = strict_json(bytes(body))
            return data if isinstance(data, dict) else None
        except (ValueError, RecursionError):
            return None

    @staticmethod
    def _read_usage(envelope: dict) -> GeminiUsage:
        usage = envelope.get('usageMetadata')
        if not isinstance(usage, dict):
            raise ProviderUnavailableError('INVALID_OUTPUT')
        prompt = usage.get('promptTokenCount')
        visible = usage.get('candidatesTokenCount', 0)
        thoughts = usage.get('thoughtsTokenCount', 0)
        total = usage.get('totalTokenCount')
        if (any(type(value) is not int or not 0 <= value <= 10_000_000
                for value in (prompt, visible, thoughts, total))
                or prompt + visible + thoughts != total):
            raise ProviderUnavailableError('INVALID_OUTPUT')
        return GeminiUsage(prompt, visible + thoughts)

    @staticmethod
    def _decode(envelope: dict, output: TypeAdapter[T] | None, key: str) -> T | str:
        try:
            candidate, = envelope['candidates']
            if candidate['finishReason'] != 'STOP' or candidate['content']['role'] != 'model':
                raise ValueError('Incomplete response.')
            parts = candidate['content']['parts']
            if not parts or any(not isinstance(part.get('text'), str)
                                or set(part) - {'text', 'thoughtSignature'} for part in parts):
                raise ValueError('Expected text parts only.')
            raw = ''.join(part['text'] for part in parts)
            if output is None:
                if key in raw:
                    raise ValueError('Unexpected secret in response.')
                return raw
            if key in json.dumps(strict_json(raw), ensure_ascii=True):
                raise ValueError('Unexpected secret in response.')
            return output.validate_json(raw, strict=True)
        except (AttributeError, ValueError, TypeError, KeyError, RecursionError):
            raise ProviderUnavailableError('INVALID_OUTPUT') from None
