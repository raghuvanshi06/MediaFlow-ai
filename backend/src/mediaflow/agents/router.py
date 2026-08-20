"""Agent execution endpoints.

Each agent gets its own typed endpoint so the OpenAPI schema carries real
input and output shapes, which is what the frontend types are generated from.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from mediaflow.agents.base import (
    AgentContext,
    AgentDefinition,
    AgentRequest,
    AgentResult,
    AgentRunner,
)
from mediaflow.agents.registry import get_agent, list_agents
from mediaflow.agents.schemas.opportunity import OpportunityInput, OpportunityOutput
from mediaflow.agents.schemas.research import ResearchInput, ResearchOutput
from mediaflow.agents.schemas.script import ScriptInput, ScriptOutput
from mediaflow.agents.schemas.seo import SEOInput, SEOOutput
from mediaflow.agents.schemas.thumbnail import ThumbnailInput, ThumbnailOutput
from mediaflow.agents.schemas.upload_recommendation import (
    UploadRecommendationInput,
    UploadRecommendationOutput,
)
from mediaflow.ai.ledger import AIRunLedger
from mediaflow.ai.provider import AIProvider
from mediaflow.api.deps import get_ai_ledger, get_ai_provider, get_settings_dep
from mediaflow.core.config import Settings

router = APIRouter(prefix="/agents", tags=["agents"])


def get_agent_runner(
    provider: Annotated[AIProvider, Depends(get_ai_provider)],
    ledger: Annotated[AIRunLedger, Depends(get_ai_ledger)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> AgentRunner:
    return AgentRunner(provider=provider, ledger=ledger, settings=settings)


RunnerDep = Annotated[AgentRunner, Depends(get_agent_runner)]


class AgentInfo(BaseModel):
    """Describes an agent. Never exposes its prompt."""

    name: str
    description: str
    role: str
    version: str
    output_schema: str
    max_repair_attempts: int


class AgentListResponse(BaseModel):
    items: list[AgentInfo]


class RunMeta(BaseModel):
    """How a run went, for the workspace and for debugging."""

    agent: str
    version: str
    provider: str
    model: str
    role: str
    transport_attempts: int
    repair_attempts: int
    latency_ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    ai_run_ids: list[str] = Field(default_factory=list)


class AgentRunResponse[T: BaseModel](BaseModel):
    meta: RunMeta
    output: T


class RunOptions(BaseModel):
    """Per-call overrides. Still bounded by the agent definition."""

    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_repair_attempts: int | None = Field(default=None, ge=0, le=3)
    job_id: str | None = None
    package_id: str | None = None


def _info(definition: AgentDefinition[Any, Any]) -> AgentInfo:
    return AgentInfo(
        name=definition.name,
        description=definition.description,
        role=definition.role.value,
        version=definition.version,
        output_schema=definition.output_schema.__name__,
        max_repair_attempts=definition.max_repair_attempts,
    )


def _meta(result: AgentResult[Any]) -> RunMeta:
    return RunMeta(
        agent=result.agent,
        version=result.version,
        provider=result.provider,
        model=result.model,
        role=result.role.value,
        transport_attempts=result.transport_attempts,
        repair_attempts=result.repair_attempts,
        latency_ms=result.latency_ms,
        input_tokens=result.usage.input_tokens,
        output_tokens=result.usage.output_tokens,
        ai_run_ids=result.ai_run_ids,
    )


async def _execute[TIn: BaseModel, TOut: BaseModel](
    runner: AgentRunner,
    agent_name: str,
    inputs: TIn,
    options: RunOptions | None,
) -> AgentRunResponse[TOut]:
    """One path for every agent endpoint, so behaviour cannot drift."""
    options = options or RunOptions()
    result: AgentResult[TOut] = await runner.run(
        AgentRequest(
            definition=get_agent(agent_name),
            inputs=inputs,
            context=AgentContext(job_id=options.job_id, package_id=options.package_id),
            temperature=options.temperature,
            max_repair_attempts=options.max_repair_attempts,
        )
    )
    return AgentRunResponse(meta=_meta(result), output=result.output)


# --- request bodies ---------------------------------------------------------


class ResearchRunRequest(BaseModel):
    inputs: ResearchInput
    options: RunOptions | None = None


class OpportunityRunRequest(BaseModel):
    inputs: OpportunityInput
    options: RunOptions | None = None


class ScriptRunRequest(BaseModel):
    inputs: ScriptInput
    options: RunOptions | None = None


class ThumbnailRunRequest(BaseModel):
    inputs: ThumbnailInput
    options: RunOptions | None = None


class SEORunRequest(BaseModel):
    inputs: SEOInput
    options: RunOptions | None = None


class UploadRecommendationRunRequest(BaseModel):
    inputs: UploadRecommendationInput
    options: RunOptions | None = None


# --- endpoints --------------------------------------------------------------


@router.get("", response_model=AgentListResponse)
async def list_available_agents() -> AgentListResponse:
    return AgentListResponse(items=[_info(definition) for definition in list_agents()])


@router.post("/research", response_model=AgentRunResponse[ResearchOutput])
async def run_research(
    body: ResearchRunRequest, runner: RunnerDep
) -> AgentRunResponse[ResearchOutput]:
    return await _execute(runner, "research", body.inputs, body.options)


@router.post("/opportunity", response_model=AgentRunResponse[OpportunityOutput])
async def run_opportunity(
    body: OpportunityRunRequest, runner: RunnerDep
) -> AgentRunResponse[OpportunityOutput]:
    return await _execute(runner, "opportunity", body.inputs, body.options)


@router.post("/script", response_model=AgentRunResponse[ScriptOutput])
async def run_script(
    body: ScriptRunRequest, runner: RunnerDep
) -> AgentRunResponse[ScriptOutput]:
    return await _execute(runner, "script", body.inputs, body.options)


@router.post("/thumbnail", response_model=AgentRunResponse[ThumbnailOutput])
async def run_thumbnail(
    body: ThumbnailRunRequest, runner: RunnerDep
) -> AgentRunResponse[ThumbnailOutput]:
    return await _execute(runner, "thumbnail", body.inputs, body.options)


@router.post("/seo", response_model=AgentRunResponse[SEOOutput])
async def run_seo(body: SEORunRequest, runner: RunnerDep) -> AgentRunResponse[SEOOutput]:
    return await _execute(runner, "seo", body.inputs, body.options)


@router.post(
    "/upload-recommendation",
    response_model=AgentRunResponse[UploadRecommendationOutput],
)
async def run_upload_recommendation(
    body: UploadRecommendationRunRequest, runner: RunnerDep
) -> AgentRunResponse[UploadRecommendationOutput]:
    return await _execute(runner, "upload_recommendation", body.inputs, body.options)
