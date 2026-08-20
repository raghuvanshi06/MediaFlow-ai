"""AI run persistence and provider selection."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from mediaflow.ai.ledger import AIRunLedger, prompt_hash
from mediaflow.ai.providers.fake import FakeProvider
from mediaflow.ai.providers.gemini import GeminiProvider
from mediaflow.ai.registry import build_provider
from mediaflow.ai.types import AIRequest
from mediaflow.core.config import ModelRole, Settings
from mediaflow.core.errors import (
    AIInvalidOutputError,
    AIQuotaExceededError,
    AITimeoutError,
    ConfigurationError,
)
from mediaflow.db.models import AIRun, AIRunStatus
from mediaflow.db.session import Database

SECRET_KEY = "AIzaSy-this-must-never-be-persisted"


async def _record_one(database: Database, settings: Settings) -> AIRun:
    provider = FakeProvider(settings=settings)
    request = AIRequest(
        prompt="Explain the story.",
        role=ModelRole.QUALITY,
        system_prompt="You are a producer.",
        agent_name="research",
        job_id="01JOBID0000000000000000000",
    )
    response = await provider.generate(request)

    async with database.session_factory() as session:
        ledger = AIRunLedger(session, settings)
        run = await ledger.record_success(request, response, parsed={"summary": "ok"})
        await session.commit()
        return run


async def test_a_successful_call_is_recorded_with_usage_and_latency(
    database: Database, settings: Settings
) -> None:
    run = await _record_one(database, settings)

    async with database.session_factory() as session:
        stored = (await session.execute(select(AIRun))).scalar_one()

    assert stored.id == run.id
    assert stored.agent_name == "research"
    assert stored.provider == "fake"
    assert stored.model == "gemini-3.1-flash-lite"
    assert stored.model_role == ModelRole.QUALITY.value
    assert stored.status is AIRunStatus.SUCCESS
    assert stored.attempt_count == 1
    assert stored.repair_count == 0
    assert stored.input_tokens and stored.output_tokens
    assert stored.latency_ms is not None
    assert stored.job_id == "01JOBID0000000000000000000"
    assert stored.response_parsed == {"summary": "ok"}


async def test_prompts_and_secrets_are_never_persisted(
    database: Database, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """The ledger stores a fingerprint, not the prompt, and never a key."""
    settings = Settings(
        gemini_api_key=SECRET_KEY,
        database_url="sqlite+aiosqlite:///:memory:",
    )
    provider = FakeProvider(settings=settings)
    request = AIRequest(
        prompt="A very long confidential prompt about the story.",
        system_prompt="System instructions here.",
        agent_name="research",
    )
    response = await provider.generate(request)

    async with database.session_factory() as session:
        ledger = AIRunLedger(session, settings)
        await ledger.record_success(request, response)
        await session.commit()

    async with database.session_factory() as session:
        stored = (await session.execute(select(AIRun))).scalar_one()

    serialised = repr(stored.request_payload) + str(stored.prompt_hash)
    assert SECRET_KEY not in serialised
    assert request.prompt not in serialised
    assert request.system_prompt is not None
    assert request.system_prompt not in serialised
    # Only shape and parameters, plus a hash that identifies repeat calls.
    assert stored.request_payload == {
        "agent": "research",
        "role": "fast",
        "prompt_chars": len(request.prompt),
        "system_prompt_chars": len(request.system_prompt),
        "temperature": request.temperature,
        "max_output_tokens": None,
        "grounding": False,
    }
    assert stored.prompt_hash == prompt_hash(request)


async def test_raw_response_capture_is_configurable(database: Database) -> None:
    settings = Settings(ai_log_raw_responses=False)
    provider = FakeProvider(settings=settings)
    request = AIRequest(prompt="x", agent_name="demo")
    response = await provider.generate(request)

    async with database.session_factory() as session:
        ledger = AIRunLedger(session, settings)
        run = await ledger.record_success(request, response)
        await session.commit()

    assert run.response_raw is None


async def test_oversized_responses_are_truncated_rather_than_bloating_the_table(
    database: Database, settings: Settings
) -> None:
    from mediaflow.ai.ledger import MAX_RAW_RESPONSE_CHARS

    provider = FakeProvider(settings=settings)
    provider.set_response("y" * (MAX_RAW_RESPONSE_CHARS + 5_000), agent_name="demo")
    request = AIRequest(prompt="x", agent_name="demo")
    response = await provider.generate(request)

    async with database.session_factory() as session:
        run = await AIRunLedger(session, settings).record_success(request, response)
        await session.commit()

    assert run.response_raw is not None
    assert run.response_raw.endswith("[truncated]")
    assert len(run.response_raw) < MAX_RAW_RESPONSE_CHARS + 100


@pytest.mark.parametrize(
    ("error", "expected_status", "expected_code"),
    [
        (AIQuotaExceededError("quota gone"), AIRunStatus.ERROR, "AI_QUOTA_EXCEEDED"),
        (AITimeoutError("timed out"), AIRunStatus.TIMEOUT, "AI_TIMEOUT"),
        (
            AIInvalidOutputError("bad json"),
            AIRunStatus.VALIDATION_FAILED,
            "AI_INVALID_OUTPUT",
        ),
    ],
)
async def test_failures_are_recorded_too_never_left_as_gaps(
    database: Database,
    settings: Settings,
    error: Exception,
    expected_status: AIRunStatus,
    expected_code: str,
) -> None:
    request = AIRequest(prompt="x", agent_name="demo")

    async with database.session_factory() as session:
        run = await AIRunLedger(session, settings).record_failure(
            request,
            error,
            provider="gemini",
            model="gemini-3.1-flash-lite",
            attempts=3,
            latency_ms=120,
        )
        await session.commit()

    assert run.status is expected_status
    assert run.error_code == expected_code
    assert run.attempt_count == 3
    assert run.latency_ms == 120


async def test_runs_can_be_listed_and_fetched(database: Database, settings: Settings) -> None:
    run = await _record_one(database, settings)

    async with database.session_factory() as session:
        ledger = AIRunLedger(session, settings)
        assert [r.id for r in await ledger.list_runs()] == [run.id]
        assert [r.id for r in await ledger.list_runs(agent="research")] == [run.id]
        assert await ledger.list_runs(agent="nobody") == []
        fetched = await ledger.get_run(run.id)
        assert fetched is not None and fetched.id == run.id


# --- provider selection -----------------------------------------------------


def test_configuration_selects_the_provider() -> None:
    assert isinstance(build_provider(Settings(ai_provider="fake")), FakeProvider)
    assert isinstance(
        build_provider(Settings(ai_provider="gemini", gemini_api_key="k")), GeminiProvider
    )


def test_gemini_is_built_even_without_a_key_so_the_application_still_boots() -> None:
    provider = build_provider(Settings(ai_provider="gemini", gemini_api_key=""))
    assert isinstance(provider, GeminiProvider)


def test_an_unknown_provider_fails_at_configuration_time() -> None:
    settings = Settings(ai_provider="gemini").model_copy(update={"ai_provider": "nope"})
    with pytest.raises(ConfigurationError, match="Unknown AI_PROVIDER"):
        build_provider(settings)


# --- API surface ------------------------------------------------------------


async def test_provider_endpoint_reports_the_running_configuration(
    client: AsyncClient,
) -> None:
    body = (await client.get("/api/v1/ai/provider")).json()
    assert body["provider"] == "fake"
    assert set(body["models"]) == {"fast", "quality", "creative", "grounded"}
    assert body["api_key_configured"] is False


async def test_ai_runs_endpoints_expose_the_ledger(
    client: AsyncClient, database: Database, settings: Settings
) -> None:
    run = await _record_one(database, settings)

    listed = (await client.get("/api/v1/ai/runs")).json()
    assert [item["id"] for item in listed["items"]] == [run.id]

    detail = (await client.get(f"/api/v1/ai/runs/{run.id}")).json()
    assert detail["agent_name"] == "research"
    assert detail["prompt_hash"]
    assert "prompt" not in detail

    missing = await client.get("/api/v1/ai/runs/01MISSING000000000000000000")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NOT_FOUND"
