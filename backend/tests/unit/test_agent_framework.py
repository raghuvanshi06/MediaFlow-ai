"""The agent execution framework: schemas, prompts, runner and repair loop."""

from __future__ import annotations

import pytest
from sqlalchemy import select
from tests.fixtures.agent_outputs import INVALID_OUTPUTS, VALID_OUTPUTS

from mediaflow.agents import AgentContext, AgentRequest, AgentRunner, get_agent, list_agents
from mediaflow.agents.base import MAX_REPAIR_ATTEMPTS_CEILING, AgentDefinition
from mediaflow.agents.schemas.opportunity import OpportunityInput
from mediaflow.agents.schemas.research import ResearchInput, ResearchOutput
from mediaflow.agents.schemas.script import ScriptInput
from mediaflow.agents.schemas.seo import SEOInput
from mediaflow.agents.schemas.thumbnail import ThumbnailInput
from mediaflow.agents.schemas.upload_recommendation import UploadRecommendationInput
from mediaflow.ai.ledger import AIRunLedger
from mediaflow.ai.prompts import PromptLibrary
from mediaflow.ai.providers.fake import FakeProvider
from mediaflow.core.config import ModelRole, Settings
from mediaflow.core.errors import (
    AIAuthError,
    AIInvalidOutputError,
    AIQuotaExceededError,
    AIRateLimitedError,
    NotFoundError,
)
from mediaflow.db.models import AIRun, AIRunStatus
from mediaflow.db.session import Database

INPUTS = {
    "research": ResearchInput(headline="Regulator opens inquiry"),
    "opportunity": OpportunityInput(headline="Regulator opens inquiry"),
    "script": ScriptInput(headline="Regulator opens inquiry"),
    "thumbnail": ThumbnailInput(headline="Regulator opens inquiry"),
    "seo": SEOInput(headline="Regulator opens inquiry"),
    "upload_recommendation": UploadRecommendationInput(
        headline="Regulator opens inquiry", timezone="Asia/Kolkata"
    ),
}


@pytest.fixture
def runner_factory(settings: Settings, database: Database, ai_provider: FakeProvider):
    """Builds a runner sharing one session, so the ledger can be inspected."""

    def build(session):
        return AgentRunner(
            provider=ai_provider,
            ledger=AIRunLedger(session, settings),
            settings=settings,
        )

    return build


# --- registry ---------------------------------------------------------------


def test_all_six_agents_are_registered() -> None:
    assert [d.name for d in list_agents()] == [
        "opportunity",
        "research",
        "script",
        "seo",
        "thumbnail",
        "upload_recommendation",
    ]


def test_agents_use_the_documented_roles() -> None:
    expected = {
        "research": ModelRole.GROUNDED,
        "opportunity": ModelRole.FAST,
        "script": ModelRole.CREATIVE,
        "thumbnail": ModelRole.CREATIVE,
        "seo": ModelRole.FAST,
        "upload_recommendation": ModelRole.FAST,
    }
    for name, role in expected.items():
        assert get_agent(name).role is role


def test_unknown_agent_raises_the_documented_error() -> None:
    with pytest.raises(NotFoundError, match="Unknown agent"):
        get_agent("nonexistent")


def test_repair_attempts_are_bounded_by_construction() -> None:
    definition = get_agent("research")
    with pytest.raises(ValueError, match="max_repair_attempts"):
        AgentDefinition(
            name="bad",
            description="",
            role=ModelRole.FAST,
            system_prompt="",
            prompt_template="research",
            input_schema=ResearchInput,
            output_schema=ResearchOutput,
            version="1.0.0",
            max_repair_attempts=99,
        )
    assert definition.max_repair_attempts <= MAX_REPAIR_ATTEMPTS_CEILING


# --- prompts ----------------------------------------------------------------


def test_every_agent_has_a_template_and_the_repair_template_exists() -> None:
    library = PromptLibrary()
    for definition in list_agents():
        assert definition.prompt_template in library.available
    assert "_repair" in library.available


def test_prompt_rendering_is_deterministic() -> None:
    library = PromptLibrary()
    context = {"inputs": None, "input_json": "{}", "schema_name": "ResearchOutput"}
    assert library.render("research", context) == library.render("research", context)


def test_prompt_fingerprint_identifies_the_template_source() -> None:
    library = PromptLibrary()
    assert library.source_hash("research") != library.source_hash("seo")


def test_a_missing_prompt_variable_fails_loudly() -> None:
    """StrictUndefined, so a template never silently renders a blank section."""
    library = PromptLibrary()
    with pytest.raises(Exception, match=r"undefined|input_json"):
        library.render("research", {})


# --- successful execution ---------------------------------------------------


@pytest.mark.parametrize("agent_name", list(VALID_OUTPUTS))
async def test_every_agent_runs_end_to_end_on_the_fake_provider(
    agent_name: str, database: Database, ai_provider: FakeProvider, runner_factory
) -> None:
    ai_provider.set_structured_response(VALID_OUTPUTS[agent_name], agent_name=agent_name)
    definition = get_agent(agent_name)

    async with database.session_factory() as session:
        result = await runner_factory(session).run(
            AgentRequest(definition=definition, inputs=INPUTS[agent_name])
        )
        await session.commit()

    assert isinstance(result.output, definition.output_schema)
    assert result.agent == agent_name
    assert result.version == definition.version
    assert result.provider == "fake"
    assert result.model == "gemini-3.1-flash-lite"
    assert result.repair_attempts == 0
    assert len(result.ai_run_ids) == 1


async def test_the_agent_never_sees_the_provider_implementation(
    database: Database, ai_provider: FakeProvider, runner_factory
) -> None:
    """Agents are data; swapping the provider changes nothing about them."""
    ai_provider.set_structured_response(VALID_OUTPUTS["seo"], agent_name="seo")
    async with database.session_factory() as session:
        result = await runner_factory(session).run(
            AgentRequest(definition=get_agent("seo"), inputs=INPUTS["seo"])
        )
        await session.commit()

    call = ai_provider.calls[-1]
    assert call.agent_name == "seo"
    assert call.role is ModelRole.FAST
    assert call.system_prompt is not None
    assert result.role is ModelRole.FAST


async def test_context_flows_into_the_ledger(
    database: Database, ai_provider: FakeProvider, runner_factory
) -> None:
    ai_provider.set_structured_response(VALID_OUTPUTS["seo"], agent_name="seo")
    async with database.session_factory() as session:
        await runner_factory(session).run(
            AgentRequest(
                definition=get_agent("seo"),
                inputs=INPUTS["seo"],
                context=AgentContext(job_id="01JOB00000000000000000000"),
            )
        )
        await session.commit()
        stored = (await session.execute(select(AIRun))).scalar_one()

    assert stored.job_id == "01JOB00000000000000000000"


# --- repair loop ------------------------------------------------------------


async def test_invalid_output_is_repaired_and_the_run_succeeds(
    database: Database, ai_provider: FakeProvider, runner_factory
) -> None:
    ai_provider.set_structured_sequence(
        [INVALID_OUTPUTS["research"], VALID_OUTPUTS["research"]], agent_name="research"
    )

    async with database.session_factory() as session:
        result = await runner_factory(session).run(
            AgentRequest(definition=get_agent("research"), inputs=INPUTS["research"])
        )
        await session.commit()
        runs = (await session.execute(select(AIRun).order_by(AIRun.created_at))).scalars().all()

    assert result.repair_attempts == 1
    assert len(result.ai_run_ids) == 2
    # Both the rejection and the correction are on the ledger.
    assert [run.status for run in runs] == [
        AIRunStatus.VALIDATION_FAILED,
        AIRunStatus.REPAIRED,
    ]
    assert runs[1].repair_count == 1


async def test_the_repair_prompt_carries_the_failure_back_to_the_model(
    database: Database, ai_provider: FakeProvider, runner_factory
) -> None:
    ai_provider.set_structured_sequence(
        [INVALID_OUTPUTS["seo"], VALID_OUTPUTS["seo"]], agent_name="seo"
    )

    async with database.session_factory() as session:
        await runner_factory(session).run(
            AgentRequest(definition=get_agent("seo"), inputs=INPUTS["seo"])
        )
        await session.commit()

    repair_prompt = ai_provider.calls[1].prompt
    assert "ORIGINAL TASK" in repair_prompt
    assert "YOUR PREVIOUS RESPONSE" in repair_prompt
    assert "WHY IT WAS REJECTED" in repair_prompt
    assert "field `tags`" in repair_prompt
    assert "Return ONLY the corrected" in repair_prompt


async def test_repairs_are_bounded_and_then_fail_with_a_typed_error(
    database: Database, ai_provider: FakeProvider, runner_factory
) -> None:
    """Never an infinite loop: exhausted repairs raise AI_INVALID_OUTPUT."""
    ai_provider.set_structured_response(INVALID_OUTPUTS["script"], agent_name="script")

    async with database.session_factory() as session:
        with pytest.raises(AIInvalidOutputError) as caught:
            await runner_factory(session).run(
                AgentRequest(definition=get_agent("script"), inputs=INPUTS["script"])
            )
        await session.commit()
        runs = (await session.execute(select(AIRun))).scalars().all()

    assert caught.value.code.value == "AI_INVALID_OUTPUT"
    details = caught.value.details or {}
    assert details["repair_attempts"] == 2
    # One initial attempt plus two repairs, every one recorded.
    assert len(runs) == 3
    assert all(run.status is AIRunStatus.VALIDATION_FAILED for run in runs)


async def test_repair_attempts_can_be_disabled_per_call(
    database: Database, ai_provider: FakeProvider, runner_factory
) -> None:
    ai_provider.set_structured_response(INVALID_OUTPUTS["thumbnail"], agent_name="thumbnail")

    async with database.session_factory() as session:
        with pytest.raises(AIInvalidOutputError):
            await runner_factory(session).run(
                AgentRequest(
                    definition=get_agent("thumbnail"),
                    inputs=INPUTS["thumbnail"],
                    max_repair_attempts=0,
                )
            )
        await session.commit()
        runs = (await session.execute(select(AIRun))).scalars().all()

    assert len(runs) == 1  # no repair was attempted


async def test_a_request_cannot_exceed_the_repair_ceiling() -> None:
    request = AgentRequest(
        definition=get_agent("seo"), inputs=INPUTS["seo"], max_repair_attempts=99
    )
    assert request.resolved_repair_attempts() == MAX_REPAIR_ATTEMPTS_CEILING


# --- provider failures ------------------------------------------------------


@pytest.mark.parametrize(
    "error",
    [
        AIQuotaExceededError("quota gone"),
        AIAuthError("bad key"),
        AIRateLimitedError("429"),
    ],
)
async def test_provider_failures_surface_and_are_not_repaired(
    error: Exception, database: Database, ai_provider: FakeProvider, runner_factory
) -> None:
    """A quota failure is not an output problem, so repair must not engage."""
    ai_provider.queue_failure(error, agent_name="opportunity", times=5)

    async with database.session_factory() as session:
        with pytest.raises(type(error)):
            await runner_factory(session).run(
                AgentRequest(
                    definition=get_agent("opportunity"), inputs=INPUTS["opportunity"]
                )
            )
        await session.commit()
        runs = (await session.execute(select(AIRun))).scalars().all()

    assert len(runs) == 1
    assert runs[0].status is AIRunStatus.ERROR
    assert runs[0].error_code == error.code.value  # type: ignore[attr-defined]


async def test_quota_exhaustion_stays_non_retryable_through_the_runner(
    database: Database, ai_provider: FakeProvider, runner_factory
) -> None:
    ai_provider.queue_failure(AIQuotaExceededError("quota gone"), agent_name="seo", times=3)

    async with database.session_factory() as session:
        with pytest.raises(AIQuotaExceededError) as caught:
            await runner_factory(session).run(
                AgentRequest(definition=get_agent("seo"), inputs=INPUTS["seo"])
            )
        await session.commit()

    assert caught.value.retryable is False
    assert len(ai_provider.calls) == 1
