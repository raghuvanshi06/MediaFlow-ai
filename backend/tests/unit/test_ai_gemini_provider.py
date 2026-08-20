"""Gemini provider, exercised entirely against a mocked SDK client.

Nothing here opens a socket or needs GEMINI_API_KEY. The live smoke test is
marked `live` and excluded from the default run.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from pydantic import BaseModel

from mediaflow.ai.providers.gemini import GeminiProvider, map_provider_error
from mediaflow.ai.types import AICapability, AIRequest
from mediaflow.core.config import ModelRole, Settings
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


class DemoSchema(BaseModel):
    headline: str
    score: int


def api_error(status: int, message: str) -> genai_errors.APIError:
    return genai_errors.APIError(status, {"error": {"message": message}})


def sdk_response(
    text: str = "hello",
    finish: genai_types.FinishReason = genai_types.FinishReason.STOP,
) -> genai_types.GenerateContentResponse:
    return genai_types.GenerateContentResponse(
        candidates=[
            genai_types.Candidate(
                content=genai_types.Content(
                    parts=[genai_types.Part(text=text)], role="model"
                ),
                finish_reason=finish,
            )
        ],
        usage_metadata=genai_types.GenerateContentResponseUsageMetadata(
            prompt_token_count=11, candidates_token_count=5, total_token_count=16
        ),
    )


@pytest.fixture
def gemini_settings() -> Settings:
    return Settings(gemini_api_key="test-key-not-real", ai_max_retries=2)


@pytest.fixture
def provider(gemini_settings: Settings) -> GeminiProvider:
    return GeminiProvider(gemini_settings)


def attach_client(provider: GeminiProvider, side_effect: Any) -> AsyncMock:
    """Install a mocked SDK client. No network is ever reachable from here."""
    generate = AsyncMock(side_effect=side_effect)
    client = MagicMock()
    client.aio.models.generate_content = generate
    provider._client = client
    return generate


# --- error mapping ----------------------------------------------------------


def test_quota_exhaustion_maps_to_a_non_retryable_error() -> None:
    mapped = map_provider_error(api_error(429, "You exceeded your current quota"))
    assert isinstance(mapped, AIQuotaExceededError)
    assert mapped.retryable is False
    assert mapped.code.value == "AI_QUOTA_EXCEEDED"


def test_short_term_rate_limiting_maps_to_a_retryable_error() -> None:
    mapped = map_provider_error(api_error(429, "Too many requests, please slow down"))
    assert isinstance(mapped, AIRateLimitedError)
    assert mapped.retryable is True


@pytest.mark.parametrize("status", [401, 403])
def test_credential_failures_are_not_retryable(status: int) -> None:
    mapped = map_provider_error(api_error(status, "API key not valid"))
    assert isinstance(mapped, AIAuthError)
    assert mapped.retryable is False


@pytest.mark.parametrize("status", [400, 404])
def test_invalid_requests_and_unknown_models_are_not_retryable(status: int) -> None:
    mapped = map_provider_error(api_error(status, "model not found"))
    assert isinstance(mapped, AIInvalidRequestError)
    assert mapped.retryable is False


@pytest.mark.parametrize("status", [500, 502, 503])
def test_provider_side_failures_are_retryable(status: int) -> None:
    mapped = map_provider_error(api_error(status, "backend unavailable"))
    assert type(mapped) is AIProviderError
    assert mapped.retryable is True


def test_gateway_timeout_and_asyncio_timeout_both_map_to_timeout() -> None:
    assert isinstance(map_provider_error(api_error(504, "gateway timeout")), AITimeoutError)
    assert isinstance(map_provider_error(TimeoutError()), AITimeoutError)


def test_unknown_failures_surface_rather_than_being_swallowed() -> None:
    mapped = map_provider_error(RuntimeError("something odd"))
    assert isinstance(mapped, AIProviderError)
    assert mapped.retryable is False


# --- generation -------------------------------------------------------------


async def test_successful_generation_is_normalised(provider: GeminiProvider) -> None:
    attach_client(provider, [sdk_response("A generated answer")])

    response = await provider.generate(AIRequest(prompt="Q", agent_name="demo"))

    assert response.text == "A generated answer"
    assert response.provider == "gemini"
    assert response.model == "gemini-3.1-flash-lite"
    assert response.role is ModelRole.FAST
    assert response.usage.input_tokens == 11
    assert response.usage.output_tokens == 5
    assert response.usage.total_tokens == 16
    assert response.finish_reason == "STOP"
    assert response.attempts == 1
    assert response.latency_ms >= 0


async def test_the_configured_role_model_is_the_one_requested(
    provider: GeminiProvider,
) -> None:
    generate = attach_client(provider, [sdk_response()])
    await provider.generate(AIRequest(prompt="Q", role=ModelRole.QUALITY, agent_name="demo"))
    assert generate.await_args is not None
    assert generate.await_args.kwargs["model"] == "gemini-3.1-flash-lite"


async def test_a_transient_failure_is_retried_then_succeeds(
    provider: GeminiProvider,
) -> None:
    generate = attach_client(
        provider,
        [api_error(503, "backend unavailable"), sdk_response("recovered")],
    )
    provider._policy = provider._policy.__class__(
        max_attempts=3, initial_backoff_s=0.0, max_backoff_s=0.0, jitter_s=0.0
    )

    response = await provider.generate(AIRequest(prompt="Q", agent_name="demo"))

    assert response.text == "recovered"
    assert response.attempts == 2
    assert generate.await_count == 2


async def test_quota_exhaustion_is_called_exactly_once(provider: GeminiProvider) -> None:
    generate = attach_client(provider, api_error(429, "quota exceeded for this project"))

    with pytest.raises(AIQuotaExceededError):
        await provider.generate(AIRequest(prompt="Q", agent_name="demo"))

    assert generate.await_count == 1


async def test_an_invalid_key_is_called_exactly_once(provider: GeminiProvider) -> None:
    generate = attach_client(provider, api_error(401, "API key not valid"))

    with pytest.raises(AIAuthError):
        await provider.generate(AIRequest(prompt="Q", agent_name="demo"))

    assert generate.await_count == 1


async def test_a_safety_block_is_raised_rather_than_returning_empty_text(
    provider: GeminiProvider,
) -> None:
    attach_client(
        provider, [sdk_response("", finish=genai_types.FinishReason.PROHIBITED_CONTENT)]
    )
    with pytest.raises(AISafetyBlockedError):
        await provider.generate(AIRequest(prompt="Q", agent_name="demo"))


async def test_a_blocked_prompt_is_reported(provider: GeminiProvider) -> None:
    blocked = genai_types.GenerateContentResponse(
        prompt_feedback=genai_types.GenerateContentResponsePromptFeedback(
            block_reason=genai_types.BlockedReason.SAFETY
        )
    )
    attach_client(provider, [blocked])
    with pytest.raises(AISafetyBlockedError):
        await provider.generate(AIRequest(prompt="Q", agent_name="demo"))


async def test_empty_output_is_an_error_not_a_silent_success(
    provider: GeminiProvider,
) -> None:
    attach_client(provider, [sdk_response("")])
    with pytest.raises(AIInvalidOutputError):
        await provider.generate(AIRequest(prompt="Q", agent_name="demo"))


# --- structured output ------------------------------------------------------


async def test_structured_output_requests_a_schema_and_json_mime_type(
    provider: GeminiProvider,
) -> None:
    generate = attach_client(provider, [sdk_response('{"headline": "H", "score": 4}')])

    result = await provider.generate_structured(
        AIRequest(prompt="Q", agent_name="demo"), DemoSchema
    )

    config = generate.await_args.kwargs["config"]  # type: ignore[union-attr]
    assert config.response_mime_type == "application/json"
    assert config.response_schema is DemoSchema
    assert result.value.headline == "H"
    assert result.payload == {"headline": "H", "score": 4}


async def test_non_json_output_is_reported_as_invalid_output(
    provider: GeminiProvider,
) -> None:
    attach_client(provider, [sdk_response("not json at all")])
    with pytest.raises(AIInvalidOutputError, match="not valid JSON"):
        await provider.generate_structured(
            AIRequest(prompt="Q", agent_name="demo"), DemoSchema
        )


async def test_schema_violating_output_is_reported_and_not_retried(
    provider: GeminiProvider,
) -> None:
    generate = attach_client(provider, [sdk_response('{"headline": "H"}')])

    with pytest.raises(AIInvalidOutputError, match="did not match"):
        await provider.generate_structured(
            AIRequest(prompt="Q", agent_name="demo"), DemoSchema
        )

    # Re-sending the identical prompt would reproduce the same bad output.
    assert generate.await_count == 1


# --- configuration ----------------------------------------------------------


async def test_a_missing_api_key_fails_clearly_at_call_time() -> None:
    """Boot is allowed without a key; the first call must say why it cannot run."""
    provider = GeminiProvider(Settings(gemini_api_key=""))
    with pytest.raises(ConfigurationError, match="GEMINI_API_KEY"):
        await provider.generate(AIRequest(prompt="Q", agent_name="demo"))


def test_grounding_capability_follows_configuration() -> None:
    assert not GeminiProvider(Settings(ai_enable_grounding=False)).supports(
        AICapability.GROUNDING
    )
    assert GeminiProvider(Settings(ai_enable_grounding=True)).supports(
        AICapability.GROUNDING
    )


async def test_a_timeout_is_always_configured(provider: GeminiProvider) -> None:
    """A hung call must never hang a job."""
    generate = attach_client(provider, [sdk_response()])
    await provider.generate(AIRequest(prompt="Q", agent_name="demo"))
    config = generate.await_args.kwargs["config"]  # type: ignore[union-attr]
    assert config.http_options.timeout == 30 * 1000
