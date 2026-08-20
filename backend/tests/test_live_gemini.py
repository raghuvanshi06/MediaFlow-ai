"""Opt-in live Gemini smoke test.

Excluded from the default run by the `live` marker, so the normal suite never
consumes quota. Run it by hand after changing a prompt or a configured model:

    pytest -m live

Skips cleanly when GEMINI_API_KEY is absent, rather than failing.
"""

from __future__ import annotations

import pytest
from pydantic import BaseModel

from mediaflow.ai.providers.gemini import GeminiProvider
from mediaflow.ai.types import AIRequest
from mediaflow.core.config import ModelRole, Settings, get_settings

pytestmark = pytest.mark.live


class LiveProbe(BaseModel):
    """Small enough to cost almost nothing, strict enough to prove the path."""

    country: str
    capital: str
    population_millions: float


@pytest.fixture
def live_settings() -> Settings:
    settings = get_settings()
    if not settings.gemini_api_key.get_secret_value():
        pytest.skip("GEMINI_API_KEY is not configured; skipping live Gemini test.")
    return settings


async def test_live_text_generation(live_settings: Settings) -> None:
    provider = GeminiProvider(live_settings)
    response = await provider.generate(
        AIRequest(
            prompt="Reply with exactly the word: ready",
            role=ModelRole.FAST,
            agent_name="live_probe",
            temperature=0.0,
            max_output_tokens=16,
        )
    )

    assert response.text.strip()
    assert response.provider == "gemini"
    assert response.model == live_settings.model_for_role(ModelRole.FAST)
    assert response.latency_ms > 0
    await provider.close()


async def test_live_structured_output(live_settings: Settings) -> None:
    """Proves the configured model actually honours response_schema."""
    provider = GeminiProvider(live_settings)
    result = await provider.generate_structured(
        AIRequest(
            prompt="Give the capital of France and its population in millions.",
            role=ModelRole.FAST,
            agent_name="live_probe",
            temperature=0.0,
        ),
        LiveProbe,
    )

    assert isinstance(result.value, LiveProbe)
    assert result.value.capital
    assert result.response.usage.input_tokens is not None
    await provider.close()


async def test_live_agent_round_trip(live_settings: Settings) -> None:
    """Proves a real agent completes against the real model.

    Uses the cheapest agent and the smallest realistic input. If the model
    returns something the schema rejects, the repair loop runs, which is
    itself the thing worth verifying against the live API.
    """
    from mediaflow.agents import AgentRequest, AgentRunner, get_agent
    from mediaflow.agents.schemas.seo import SEOInput, SEOOutput
    from mediaflow.ai.ledger import AIRunLedger
    from mediaflow.db.models import Base
    from mediaflow.db.session import Database

    database = Database.from_settings(
        live_settings.model_copy(update={"database_url": "sqlite+aiosqlite:///:memory:"})
    )
    async with database.engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    provider = GeminiProvider(live_settings)
    try:
        async with database.session_factory() as session:
            runner = AgentRunner(
                provider=provider,
                ledger=AIRunLedger(session, live_settings),
                settings=live_settings,
            )
            result = await runner.run(
                AgentRequest(
                    definition=get_agent("seo"),
                    inputs=SEOInput(
                        headline="Regulator opens inquiry into chip export licensing",
                        summary="A formal inquiry covers 18 months of export licences.",
                    ),
                )
            )
            await session.commit()

        assert isinstance(result.output, SEOOutput)
        assert 5 <= len(result.output.tags) <= 15
        assert result.ai_run_ids
    finally:
        await provider.close()
        await database.dispose()
