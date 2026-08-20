"""Gemini provider, built on the modern ``google-genai`` SDK.

This is the only module in the codebase that imports ``google.genai``.
Everything above it works in terms of ``AIRequest`` / ``AIResponse``.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from pydantic import BaseModel
from pydantic import ValidationError as PydanticValidationError

from mediaflow.ai.policies import RetryPolicy, retry_transport
from mediaflow.ai.types import (
    AICapability,
    AIRequest,
    AIResponse,
    StructuredResult,
    TokenUsage,
)
from mediaflow.core.config import Settings
from mediaflow.core.errors import (
    AIAuthError,
    AIInvalidOutputError,
    AIInvalidRequestError,
    AIProviderError,
    AIQuotaExceededError,
    AIRateLimitedError,
    AISafetyBlockedError,
    AITimeoutError,
    ConfigurationError,
)
from mediaflow.core.logging import get_logger

logger = get_logger(__name__)

PROVIDER_NAME = "gemini"

#: Finish reasons that mean the model refused rather than failed.
_BLOCKED_FINISH_REASONS = frozenset(
    {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "IMAGE_SAFETY", "RECITATION"}
)

#: Substrings that separate an exhausted quota from short-term rate limiting.
#: Both arrive as HTTP 429, but only one is worth retrying, so the message is
#: the only signal available to tell them apart.
_QUOTA_MARKERS = (
    "quota",
    "resource_exhausted",
    "resource has been exhausted",
    "billing",
    "free tier",
)


def _looks_like_quota_exhaustion(message: str) -> bool:
    lowered = message.lower()
    return any(marker in lowered for marker in _QUOTA_MARKERS)


def map_provider_error(error: Exception) -> Exception:
    """Translate an SDK exception into the project error taxonomy.

    Every branch decides one thing: may this be retried? Getting that wrong
    either burns quota or gives up on a recoverable blip.
    """
    if isinstance(error, TimeoutError | asyncio.TimeoutError):
        return AITimeoutError("Gemini request timed out.")

    if isinstance(error, genai_errors.APIError):
        status = error.code
        message = str(error.message or error)

        if status == 429:
            if _looks_like_quota_exhaustion(message):
                return AIQuotaExceededError(
                    "Gemini quota has been exceeded. Try again later or switch "
                    "the configured model.",
                    details={"provider_status": status},
                )
            return AIRateLimitedError(
                "Gemini is rate limiting requests. Retrying shortly.",
                details={"provider_status": status},
            )

        if status in (401, 403):
            return AIAuthError(
                "Gemini rejected the API key. Check GEMINI_API_KEY in the backend .env.",
                details={"provider_status": status},
            )

        if status in (400, 404, 405, 415):
            return AIInvalidRequestError(
                f"Gemini rejected the request ({status}). "
                "Check the configured model name and request parameters.",
                details={"provider_status": status},
            )

        if status == 504:
            return AITimeoutError("Gemini gateway timed out.")

        if status >= 500:
            return AIProviderError(
                f"Gemini is temporarily unavailable ({status}).",
                details={"provider_status": status},
            )

        return AIProviderError(
            f"Gemini returned an unexpected status ({status}).",
            details={"provider_status": status},
            retryable=False,
        )

    # Anything else is unexpected. It is surfaced, never swallowed, and is
    # not retried because the failure mode is unknown.
    return AIProviderError(
        f"Unexpected Gemini provider failure: {type(error).__name__}.",
        retryable=False,
    )


def _extract_usage(response: genai_types.GenerateContentResponse) -> TokenUsage:
    usage = response.usage_metadata
    if usage is None:
        return TokenUsage()
    return TokenUsage(
        input_tokens=usage.prompt_token_count,
        output_tokens=usage.candidates_token_count,
        total_tokens=usage.total_token_count,
    )


def _finish_reason(response: genai_types.GenerateContentResponse) -> str | None:
    if not response.candidates:
        return None
    reason = response.candidates[0].finish_reason
    return str(reason.value) if reason is not None else None


def _guard_blocked(response: genai_types.GenerateContentResponse) -> None:
    """Raise when the model refused, rather than returning empty text."""
    feedback = response.prompt_feedback
    if feedback is not None and feedback.block_reason is not None:
        raise AISafetyBlockedError(
            "Gemini blocked the prompt.",
            details={"block_reason": str(feedback.block_reason.value)},
        )

    reason = _finish_reason(response)
    if reason in _BLOCKED_FINISH_REASONS:
        raise AISafetyBlockedError(
            "Gemini blocked the response.", details={"finish_reason": reason}
        )


class GeminiProvider:
    """Configuration-driven Gemini access.

    The client is created lazily so the application boots without a key
    configured; the first actual call then fails clearly with
    CONFIGURATION_ERROR rather than the process refusing to start.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._policy = RetryPolicy.from_settings(settings.ai_max_retries)
        self._client: genai.Client | None = None
        self._semaphore = asyncio.Semaphore(settings.ai_max_concurrency)

    @property
    def name(self) -> str:
        return PROVIDER_NAME

    def model_for(self, request: AIRequest) -> str:
        return self._settings.model_for_role(request.role)

    def supports(self, capability: AICapability) -> bool:
        if capability is AICapability.GROUNDING:
            return self._settings.ai_enable_grounding
        return capability in (AICapability.TEXT, AICapability.STRUCTURED_OUTPUT)

    def _get_client(self) -> genai.Client:
        if self._client is None:
            api_key = self._settings.gemini_api_key.get_secret_value()
            if not api_key:
                raise ConfigurationError(
                    "GEMINI_API_KEY is not configured. Set it in the backend .env "
                    "before running AI generation."
                )
            self._client = genai.Client(api_key=api_key)
        return self._client

    def _build_config(
        self, request: AIRequest, schema: type[BaseModel] | None
    ) -> genai_types.GenerateContentConfig:
        timeout_s = request.timeout_s or self._settings.timeout_for_role(request.role)
        config = genai_types.GenerateContentConfig(
            temperature=request.temperature,
            max_output_tokens=request.max_output_tokens,
            system_instruction=request.system_prompt,
            # SDK timeouts are milliseconds. Always set: a hung call must
            # never hang a job.
            http_options=genai_types.HttpOptions(timeout=timeout_s * 1000),
        )
        if schema is not None:
            # Schema-constrained generation prevents most malformed output
            # rather than repairing it afterwards.
            config.response_mime_type = "application/json"
            config.response_schema = schema
        if request.enable_grounding and self.supports(AICapability.GROUNDING):
            config.tools = [genai_types.Tool(google_search=genai_types.GoogleSearch())]
        return config

    async def _call(
        self, request: AIRequest, schema: type[BaseModel] | None
    ) -> tuple[AIResponse, genai_types.GenerateContentResponse]:
        model = self.model_for(request)
        config = self._build_config(request, schema)
        attempts = 0
        started = time.perf_counter()

        async def once() -> genai_types.GenerateContentResponse:
            nonlocal attempts
            attempts += 1
            client = self._get_client()
            try:
                return await client.aio.models.generate_content(
                    model=model, contents=request.prompt, config=config
                )
            except Exception as error:
                mapped = map_provider_error(error)
                # Chained so the original SDK detail survives in the logs
                # while the caller only ever sees the typed error.
                raise mapped from error

        # One concurrent-call budget across the process, so a single package
        # generation cannot fan out and trip rate limits.
        async with self._semaphore:
            raw = await retry_transport(once, self._policy)

        latency_ms = int((time.perf_counter() - started) * 1000)
        _guard_blocked(raw)

        response = AIResponse(
            text=raw.text or "",
            provider=self.name,
            model=model,
            role=request.role,
            usage=_extract_usage(raw),
            latency_ms=latency_ms,
            finish_reason=_finish_reason(raw),
            attempts=attempts,
        )
        return response, raw

    async def generate(self, request: AIRequest) -> AIResponse:
        response, _ = await self._call(request, schema=None)
        if not response.text:
            raise AIInvalidOutputError(
                "Gemini returned an empty response.",
                details={"finish_reason": response.finish_reason},
            )
        return response

    async def generate_structured[T: BaseModel](
        self, request: AIRequest, schema: type[T]
    ) -> StructuredResult[T]:
        response, raw = await self._call(request, schema=schema)

        # The SDK parses on our behalf when a schema is supplied; the raw
        # text is still the authority if it does not.
        parsed: Any = raw.parsed
        if isinstance(parsed, schema):
            return StructuredResult(value=parsed, response=response)

        try:
            data = json.loads(response.text)
        except json.JSONDecodeError as error:
            raise AIInvalidOutputError(
                "Gemini returned output that is not valid JSON.",
                details={"agent": request.agent_name, "raw_output": response.text},
            ) from error

        try:
            value = schema.model_validate(data)
        except PydanticValidationError as error:
            # Reported as invalid output, not retried at transport level:
            # the repair loop owns this failure.
            raise AIInvalidOutputError(
                f"Gemini output did not match the {schema.__name__} schema.",
                details={
                    "agent": request.agent_name,
                    "errors": error.errors(include_url=False),
                    "raw_output": response.text,
                },
            ) from error

        return StructuredResult(value=value, response=response)

    async def close(self) -> None:
        # The SDK client holds no resources requiring explicit teardown.
        self._client = None
