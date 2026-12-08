"""Injectable assistant service. It returns advisory data or a public failure."""
import asyncio
import os
from pathlib import Path
from typing import TypeVar
from uuid import UUID

from pydantic import TypeAdapter

from app.ai.context import DocumentContext
from app.ai.contracts import AssistantUnavailable, ProviderLimits, ProviderUnavailableError
from app.ai.gemini import GeminiPilotAuthorization, GeminiProvider, GeminiQuotaLedger, GeminiSettings
from app.ai.provider import Provider

T = TypeVar('T')


def configured_provider(authorization: GeminiPilotAuthorization, directory: Path) -> GeminiProvider:
    if os.getenv('AI_PROVIDER') != 'gemini':
        raise ProviderUnavailableError('PROVIDER_UNAVAILABLE')
    return GeminiProvider(GeminiSettings.load(), authorization, GeminiQuotaLedger(directory))


class AssistantService:
    def __init__(self, provider: Provider):
        self._provider = provider

    @classmethod
    def from_environment(cls, authorization: GeminiPilotAuthorization, directory: Path):
        return cls(configured_provider(authorization, directory))

    async def generate_from_context(self, *, request_id: UUID, session_id: UUID,
                                    context: DocumentContext, output: TypeAdapter[T],
                                    limits: ProviderLimits | None = None) -> T | AssistantUnavailable:
        """Send only the projection; keep its citation registry inside the backend."""
        return await self.generate(request_id=request_id, session_id=session_id,
                                   task_text=context.data_json, output=output, limits=limits)

    async def generate(self, *, request_id: UUID, session_id: UUID, task_text: str,
                       output: TypeAdapter[T], limits: ProviderLimits | None = None
                       ) -> T | AssistantUnavailable:
        limits = limits or ProviderLimits()
        try:
            return await asyncio.wait_for(self._provider.generate(
                request_id=request_id, session_id=session_id, task_text=task_text,
                output=output, limits=limits,
            ), timeout=limits.deadline_ms / 1000)
        except ProviderUnavailableError as error:
            return AssistantUnavailable(request_id=request_id, code=error.code)
        except asyncio.TimeoutError:
            return AssistantUnavailable(request_id=request_id, code='TIMEOUT')
        except asyncio.CancelledError:
            return AssistantUnavailable(request_id=request_id, code='CANCELLED')
        except Exception:
            return AssistantUnavailable(request_id=request_id, code='PROVIDER_UNAVAILABLE')
