"""Bounded, text-only OpenRouter Decisions client; never an operation executor."""
import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sqlite3
from time import monotonic
from typing import Annotated, Literal
from uuid import UUID

import httpx
from pydantic import Field, TypeAdapter, model_validator

from app.ai.contracts import ProviderLimits, ProviderUnavailableError
from app.ai.provider import MAX_BODY, NANO_USD, PilotLedger, Usage, redact, strict_json
from app.models.identity import ContractModel

MODEL = 'perplexity/pplx-decider-flash-v1.3:free'
# The free routing slug reports this underlying snapshot in Decisions responses.
# Pin the observed snapshot explicitly; a new snapshot needs compatibility/eval.
MODEL_VERSION = 'perplexity/pplx-decider-flash-v1.3-20261112'
ENDPOINT = 'https://openrouter.ai/api/alpha/decisions'
ADAPTER_VERSION = 'openrouter-decisions-v1'
Text = Annotated[str, Field(min_length=1, max_length=4000)]
Key = Annotated[str, Field(pattern=r'^[A-Za-z0-9_-]{1,64}$')]
Probability = Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)]


class DecisionQuestion(ContractModel):
    type: Literal['noul', 'choice', 'score']
    instructions: Text
    criteria: dict[Key, Text] | list[Text]

    @model_validator(mode='after')
    def valid_criteria(self):
        if not 2 <= len(self.criteria) <= 50:
            raise ValueError('Bounded criteria are required.')
        if self.type == 'score':
            if not isinstance(self.criteria, list) or len(self.criteria) > 10:
                raise ValueError('Scores require an ordered rubric of 2–10 entries.')
        elif not isinstance(self.criteria, dict):
            raise ValueError('Choices require named criteria.')
        elif self.type == 'noul' and set(self.criteria) != {'true', 'false'}:
            raise ValueError('Noul requires true and false criteria.')
        return self


class DecisionRequest(ContractModel):
    # Trusted backend callers provide the questions. Retrieved text goes only in
    # state. No media URLs, filesystem paths, tools or arbitrary uploads here.
    state: Annotated[str, Field(min_length=1, max_length=8000)]
    questions: dict[Key, DecisionQuestion] = Field(min_length=1, max_length=20)


class NoulAnswer(ContractModel):
    type: Literal['noul']
    noul: Probability
    confidence: Probability | None = None


class ChoiceAnswer(ContractModel):
    type: Literal['choice']
    choice: Key
    probabilities: dict[Key, Probability] | None = None
    confidence: Probability | None = None


class ScoreAnswer(ContractModel):
    type: Literal['score']
    score: Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
    probabilities: dict[Key, Probability] | None = None
    legend: dict[Key, Text] | None = None
    confidence: Probability | None = None


Answer = Annotated[NoulAnswer | ChoiceAnswer | ScoreAnswer, Field(discriminator='type')]
ANSWERS = TypeAdapter(dict[Key, Answer])


class DecisionResult(ContractModel):
    schema_version: Literal['1.0.0'] = '1.0.0'
    request_id: UUID
    model: Literal['perplexity/pplx-decider-flash-v1.3:free'] = MODEL
    model_version: Literal['perplexity/pplx-decider-flash-v1.3:free',
                           'perplexity/pplx-decider-flash-v1.3-20261112']
    answers: dict[Key, Answer]
    input_tokens: int = Field(strict=True, ge=0)
    output_tokens: int = Field(strict=True, ge=0)
    cost_usd: Literal[0] = 0
    persisted: Literal[False] = False
    authority: Literal['ADVISORY_ONLY'] = 'ADVISORY_ONLY'


@dataclass(frozen=True)
class OpenRouterSettings:
    model: str
    api_key: str = field(repr=False)

    def __post_init__(self):
        if self.model != MODEL or not re.fullmatch(r'[A-Za-z0-9_.-]{1,512}', self.api_key):
            raise ProviderUnavailableError('PROVIDER_UNAVAILABLE')

    @classmethod
    def load(cls):
        return cls(os.getenv('OPENROUTER_MODEL', ''), os.getenv('OPENROUTER_API_KEY', ''))


@dataclass(frozen=True)
class OpenRouterPilotAuthorization:
    decision_reference: str
    approved_payload_digests: frozenset[str]
    model: str = MODEL
    redactions: tuple[str, ...] = field(default=(), repr=False)
    daily_request_limit: Literal[20, 25] = 20
    quota_extension_day: str | None = None
    quota_extension_reference: str | None = None

    def __post_init__(self):
        if (not self.decision_reference.strip() or self.model != MODEL
                or not self.approved_payload_digests
                or any(not re.fullmatch(r'[0-9a-f]{64}', value) for value in self.approved_payload_digests)):
            raise ValueError('Invalid OpenRouter pilot authorization.')
        if type(self.daily_request_limit) is not int or self.daily_request_limit not in (20, 25):
            raise ValueError('Unsupported request limit.')
        if self.daily_request_limit == 25 and (
                self.quota_extension_day != datetime.now(timezone.utc).date().isoformat()
                or not isinstance(self.quota_extension_reference, str)
                or not self.quota_extension_reference.strip()):
            raise ValueError('A recorded same-day quota extension is required.')


def decision_payload(request: DecisionRequest, redactions: tuple[str, ...] = ()) -> bytes:
    data = request.model_dump(mode='json')
    data['state'] = redact(data['state'], redactions)
    # Question keys are server-owned identity; redact free text, never rename IDs.
    for question in data['questions'].values():
        question['instructions'] = redact(question['instructions'], redactions)
        criteria = question['criteria']
        question['criteria'] = ({key: redact(value, redactions) for key, value in criteria.items()}
                                if isinstance(criteria, dict) else [redact(value, redactions) for value in criteria])
    return json.dumps(dict(model=MODEL, **data, provider={
        'allow_fallbacks': False, 'max_price': {'prompt': 0, 'completion': 0, 'request': 0},
    }), sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode()


class OpenRouterDecisionsProvider:
    def __init__(self, settings: OpenRouterSettings, authorization: OpenRouterPilotAuthorization,
                 directory: Path, *, transport: httpx.AsyncBaseTransport | None = None):
        self.settings, self._authorization, self._transport = settings, authorization, transport
        # Same installation ledger as the other monetary pilot adapter, so total
        # and per-session budgets do not reset when the provider changes.
        self._ledger = PilotLedger(directory, provider='openrouter', model=MODEL,
            adapter_version=ADAPTER_VERSION, request_limits=(5, authorization.daily_request_limit))

    async def generate(self, **kwargs):
        # Decisions cannot generate arbitrary assistant JSON/prose. Fail before
        # egress rather than disguising classification as a generated answer.
        raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')

    async def decide(self, *, request_id: UUID, session_id: UUID,
                     request: DecisionRequest, limits: ProviderLimits) -> DecisionResult:
        started = monotonic()
        if (self._authorization.daily_request_limit == 25
                and self._authorization.quota_extension_day != datetime.now(timezone.utc).date().isoformat()):
            raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
        payload = decision_payload(request, (*self._authorization.redactions, self.settings.api_key))
        if len(payload) > 65536 or len(payload) + 1024 > limits.input_tokens:
            raise ProviderUnavailableError('BUDGET_EXCEEDED')
        digest = sha256(payload).hexdigest()
        if digest not in self._authorization.approved_payload_digests:
            raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
        reservation = int(limits.max_cost_usd * NANO_USD)
        try:
            await asyncio.to_thread(self._ledger.reserve, request_id, session_id, digest, reservation)
        except (OSError, sqlite3.Error):
            raise ProviderUnavailableError('PROVIDER_UNAVAILABLE') from None
        usage = None
        outcome = 'PROVIDER_UNAVAILABLE'
        try:
            remaining = limits.deadline_ms / 1000 - (monotonic() - started)
            if remaining <= 0:
                raise ProviderUnavailableError('TIMEOUT')
            envelope = await asyncio.wait_for(self._send(payload, remaining), remaining)
            if envelope.get('model') not in {MODEL, MODEL_VERSION}:
                raise ProviderUnavailableError('INVALID_OUTPUT')
            usage = self._read_usage(envelope, limits)
            answers = self._decode(envelope, request)
            outcome = 'OK'
            return DecisionResult(request_id=request_id, answers=answers, model_version=envelope['model'],
                input_tokens=usage.input_tokens, output_tokens=usage.output_tokens)
        except ProviderUnavailableError as error:
            outcome = error.code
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
                await asyncio.to_thread(self._ledger.finish, request_id, usage,
                    round((monotonic() - started) * 1000), outcome)
            except (OSError, sqlite3.Error):
                raise ProviderUnavailableError('PROVIDER_UNAVAILABLE') from None

    async def _send(self, payload, deadline):
        headers = {'Authorization': 'Bearer ' + self.settings.api_key,
                   'Content-Type': 'application/json', 'Accept-Encoding': 'identity'}
        async with httpx.AsyncClient(transport=self._transport, trust_env=False,
                                     follow_redirects=False, timeout=deadline) as client:
            async with client.stream('POST', ENDPOINT, headers=headers, content=payload) as response:
                if response.status_code == 429:
                    raise ProviderUnavailableError('RATE_LIMITED')
                if response.status_code == 402:
                    raise ProviderUnavailableError('BUDGET_EXCEEDED')
                if response.status_code != 200:
                    raise ProviderUnavailableError('PROVIDER_UNAVAILABLE')
                if response.headers.get('content-encoding', 'identity').lower() != 'identity':
                    raise ProviderUnavailableError('INVALID_OUTPUT')
                body = bytearray()
                async for chunk in response.aiter_bytes(chunk_size=4096):
                    if len(body) + len(chunk) > MAX_BODY:
                        raise ProviderUnavailableError('INVALID_OUTPUT')
                    body.extend(chunk)
        try:
            value = strict_json(bytes(body))
            if not isinstance(value, dict) or self.settings.api_key in json.dumps(value):
                raise ValueError('Invalid envelope.')
            return value
        except (ValueError, RecursionError):
            raise ProviderUnavailableError('INVALID_OUTPUT') from None

    @staticmethod
    def _read_usage(envelope, limits):
        data = envelope.get('usage')
        if not isinstance(data, dict):
            raise ProviderUnavailableError('INVALID_OUTPUT')
        counts = data.get('input_tokens'), data.get('output_tokens')
        cost = data.get('cost')
        if (any(type(count) is not int or count < 0 for count in counts)
                or type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0):
            raise ProviderUnavailableError('INVALID_OUTPUT')
        if counts[0] > limits.input_tokens or counts[1] > limits.output_tokens or cost != 0:
            raise ProviderUnavailableError('BUDGET_EXCEEDED')
        return Usage(*counts, 0)

    @staticmethod
    def _decode(envelope, request):
        try:
            answers = ANSWERS.validate_python(envelope['answers'], strict=True)
            if set(answers) != set(request.questions):
                raise ValueError('Missing or unexpected question.')
            for key, answer in answers.items():
                question = request.questions[key]
                if answer.type != question.type:
                    raise ValueError('Answer type changed.')
                if isinstance(answer, NoulAnswer):
                    continue
                criteria = question.criteria
                allowed = set(criteria) if isinstance(criteria, dict) else {str(i) for i in range(len(criteria))}
                if isinstance(answer, ChoiceAnswer) and answer.choice not in allowed:
                    raise ValueError('Choice outside offered set.')
                if isinstance(answer, ScoreAnswer):
                    if answer.score > len(criteria) - 1:
                        raise ValueError('Score outside rubric.')
                    if answer.legend is not None and answer.legend != {str(i): value for i, value in enumerate(criteria)}:
                        raise ValueError('Changed rubric.')
                probabilities = answer.probabilities
                if probabilities is not None:
                    if set(probabilities) != allowed or not math.isclose(sum(probabilities.values()), 1, abs_tol=1e-5):
                        raise ValueError('Invalid probability distribution.')
                    if isinstance(answer, ChoiceAnswer):
                        if probabilities[answer.choice] < max(probabilities.values()):
                            raise ValueError('Choice contradicts distribution.')
                    elif not math.isclose(answer.score, sum(int(i) * p for i, p in probabilities.items()), abs_tol=1e-5):
                        raise ValueError('Score contradicts distribution.')
            return answers
        except (ValueError, TypeError, KeyError, RecursionError):
            raise ProviderUnavailableError('INVALID_OUTPUT') from None
