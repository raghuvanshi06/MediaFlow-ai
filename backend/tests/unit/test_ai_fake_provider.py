"""FakeProvider: determinism, normalisation, and role resolution."""

from __future__ import annotations

import pytest
from pydantic import BaseModel, Field

from mediaflow.ai.providers.fake import FakeProvider
from mediaflow.ai.types import AICapability, AIRequest
from mediaflow.core.config import ModelRole, Settings
from mediaflow.core.errors import AIInvalidOutputError, AIRateLimitedError


class DemoSchema(BaseModel):
    """Stands in for a real agent schema without depending on one."""

    headline: str
    facts: list[str] = Field(min_length=1)
    score: int = Field(ge=0, le=100)


VALID_PAYLOAD = {"headline": "A thing happened", "facts": ["one", "two"], "score": 71}
INVALID_PAYLOAD = {"headline": "A thing happened", "facts": [], "score": 900}


@pytest.fixture
def provider(settings: Settings) -> FakeProvider:
    return FakeProvider(settings=settings)


async def test_generate_returns_a_normalised_response(provider: FakeProvider) -> None:
    request = AIRequest(prompt="Summarise this.", agent_name="demo")
    response = await provider.generate(request)

    assert response.provider == "fake"
    assert response.role is ModelRole.FAST
    assert response.finish_reason == "STOP"
    assert response.attempts == 1
    assert response.text


async def test_output_is_deterministic_for_identical_requests(
    provider: FakeProvider,
) -> None:
    request = AIRequest(prompt="Same prompt", agent_name="demo")
    first = await provider.generate(request)
    second = await provider.generate(request)
    assert first.text == second.text


async def test_different_prompts_produce_different_output(provider: FakeProvider) -> None:
    a = await provider.generate(AIRequest(prompt="one", agent_name="demo"))
    b = await provider.generate(AIRequest(prompt="two", agent_name="demo"))
    assert a.text != b.text


async def test_usage_metadata_is_populated(provider: FakeProvider) -> None:
    response = await provider.generate(AIRequest(prompt="x" * 400, agent_name="demo"))
    usage = response.usage
    assert usage.input_tokens is not None and usage.input_tokens > 0
    assert usage.output_tokens is not None and usage.output_tokens > 0
    assert usage.total_tokens is not None
    assert not usage.is_empty


async def test_model_role_resolves_through_settings(provider: FakeProvider) -> None:
    """The provider never names a model; Settings decides."""
    for role in ModelRole:
        request = AIRequest(prompt="x", role=role, agent_name="demo")
        response = await provider.generate(request)
        assert response.model == provider.settings.model_for_role(role)  # type: ignore[union-attr]
        assert response.model == "gemini-3.1-flash-lite"


async def test_a_changed_role_model_flows_through_without_touching_the_caller() -> None:
    settings = Settings(model_role_creative="some-future-model")
    provider = FakeProvider(settings=settings)
    response = await provider.generate(
        AIRequest(prompt="x", role=ModelRole.CREATIVE, agent_name="demo")
    )
    assert response.model == "some-future-model"


async def test_structured_output_validates_against_the_schema(
    provider: FakeProvider,
) -> None:
    provider.set_structured_response(VALID_PAYLOAD, agent_name="demo")
    result = await provider.generate_structured(
        AIRequest(prompt="x", agent_name="demo"), DemoSchema
    )
    assert isinstance(result.value, DemoSchema)
    assert result.value.score == 71
    assert result.payload == VALID_PAYLOAD
    assert result.response.text  # raw text is always captured


async def test_schema_violating_output_is_rejected(provider: FakeProvider) -> None:
    provider.set_structured_response(INVALID_PAYLOAD, agent_name="demo")
    with pytest.raises(AIInvalidOutputError) as caught:
        await provider.generate_structured(
            AIRequest(prompt="x", agent_name="demo"), DemoSchema
        )
    assert caught.value.details is not None
    assert caught.value.details["agent"] == "demo"


async def test_missing_fixture_fails_loudly_rather_than_returning_nothing(
    provider: FakeProvider,
) -> None:
    with pytest.raises(AIInvalidOutputError, match="no structured response registered"):
        await provider.generate_structured(
            AIRequest(prompt="x", agent_name="unregistered"), DemoSchema
        )


async def test_failures_can_be_scripted_for_retry_tests(provider: FakeProvider) -> None:
    provider.queue_failure(AIRateLimitedError("429"), agent_name="demo", times=2)
    request = AIRequest(prompt="x", agent_name="demo")

    with pytest.raises(AIRateLimitedError):
        await provider.generate(request)
    with pytest.raises(AIRateLimitedError):
        await provider.generate(request)

    assert (await provider.generate(request)).text  # queue drained


async def test_requests_are_recorded_for_assertions(provider: FakeProvider) -> None:
    await provider.generate(AIRequest(prompt="first", agent_name="demo"))
    await provider.generate(AIRequest(prompt="second", agent_name="demo"))
    assert [call.prompt for call in provider.calls] == ["first", "second"]


def test_capabilities_are_declared(provider: FakeProvider) -> None:
    assert provider.supports(AICapability.STRUCTURED_OUTPUT)
    assert provider.supports(AICapability.TEXT)


async def test_no_api_key_is_required(tmp_path_factory: pytest.TempPathFactory) -> None:
    """The test suite must never depend on GEMINI_API_KEY."""
    settings = Settings(gemini_api_key="", ai_provider="fake")
    provider = FakeProvider(settings=settings)
    assert (await provider.generate(AIRequest(prompt="x", agent_name="demo"))).text
