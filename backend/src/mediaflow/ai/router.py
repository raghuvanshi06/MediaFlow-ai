"""AI run ledger endpoints.

Read-only and for debugging: when a generation looks wrong, these lead
straight to the model output that produced it.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Query
from pydantic import BaseModel

from mediaflow.api.deps import AILedgerDep, AIProviderDep, SettingsDep
from mediaflow.core.config import ModelRole
from mediaflow.core.errors import NotFoundError
from mediaflow.db.models import AIRun

router = APIRouter(prefix="/ai", tags=["ai"])


class AIRunSummary(BaseModel):
    id: str
    agent_name: str
    provider: str
    model: str
    model_role: str
    status: str
    attempt_count: int
    repair_count: int
    error_code: str | None
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int | None
    created_at: datetime

    @classmethod
    def of(cls, run: AIRun) -> AIRunSummary:
        return cls(
            id=run.id,
            agent_name=run.agent_name,
            provider=run.provider,
            model=run.model,
            model_role=run.model_role,
            status=run.status.value,
            attempt_count=run.attempt_count,
            repair_count=run.repair_count,
            error_code=run.error_code,
            input_tokens=run.input_tokens,
            output_tokens=run.output_tokens,
            latency_ms=run.latency_ms,
            created_at=run.created_at,
        )


class AIRunDetail(AIRunSummary):
    """Adds the raw model output. Never includes prompts or credentials."""

    prompt_hash: str | None
    request_payload: dict[str, object] | None
    response_raw: str | None
    error_message: str | None
    correlation_id: str | None


class AIRunListResponse(BaseModel):
    items: list[AIRunSummary]


class ProviderInfo(BaseModel):
    """What the running application would actually call."""

    provider: str
    models: dict[str, str]
    api_key_configured: bool
    grounding_enabled: bool
    max_retries: int
    max_concurrency: int


@router.get("/provider", response_model=ProviderInfo)
async def provider_info(provider: AIProviderDep, settings: SettingsDep) -> ProviderInfo:
    return ProviderInfo(
        provider=provider.name,
        models={role.value: settings.model_for_role(role) for role in ModelRole},
        api_key_configured=bool(settings.gemini_api_key.get_secret_value()),
        grounding_enabled=settings.ai_enable_grounding,
        max_retries=settings.ai_max_retries,
        max_concurrency=settings.ai_max_concurrency,
    )


@router.get("/runs", response_model=AIRunListResponse)
async def list_ai_runs(
    ledger: AILedgerDep,
    agent: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> AIRunListResponse:
    runs = await ledger.list_runs(agent=agent, limit=limit)
    return AIRunListResponse(items=[AIRunSummary.of(run) for run in runs])


@router.get("/runs/{run_id}", response_model=AIRunDetail)
async def get_ai_run(run_id: str, ledger: AILedgerDep) -> AIRunDetail:
    run = await ledger.get_run(run_id)
    if run is None:
        raise NotFoundError(f"AI run {run_id} was not found.")
    return AIRunDetail(
        **AIRunSummary.of(run).model_dump(),
        prompt_hash=run.prompt_hash,
        request_payload=run.request_payload,
        response_raw=run.response_raw,
        error_message=run.error_message,
        correlation_id=run.correlation_id,
    )
