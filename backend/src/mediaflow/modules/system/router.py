"""Health and system status."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select

from mediaflow.api.deps import SessionDep, SettingsDep
from mediaflow.core.clock import utcnow
from mediaflow.core.config import ModelRole
from mediaflow.core.logging import get_logger
from mediaflow.db.models import AIRun, AIRunStatus, Job, JobStatus, NewsItem, Package

logger = get_logger(__name__)

router = APIRouter(tags=["system"])


class HealthResponse(BaseModel):
    status: str
    version: str


class DatabaseStatus(BaseModel):
    ok: bool
    url_scheme: str


class AIStatus(BaseModel):
    provider: str
    models: dict[str, str]
    api_key_configured: bool
    grounding_enabled: bool
    runs_24h: int
    failures_24h: int


class JobsStatus(BaseModel):
    queued: int
    running: int
    failed_24h: int


class ContentStatus(BaseModel):
    news_items: int
    packages: int
    last_ingest_at: datetime | None


class SystemStatusResponse(BaseModel):
    app_env: str
    timezone: str
    checked_at: datetime
    database: DatabaseStatus
    ai: AIStatus
    jobs: JobsStatus
    content: ContentStatus


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Liveness. Deliberately touches nothing, so it stays truthful under load."""
    from mediaflow import __version__

    return HealthResponse(status="ok", version=__version__)


@router.get("/system/status", response_model=SystemStatusResponse)
async def system_status(session: SessionDep, settings: SettingsDep) -> SystemStatusResponse:
    """Everything the dashboard's status panel needs, in one round trip."""
    now = utcnow()
    since = now - timedelta(hours=24)

    database_ok = True
    try:
        await session.execute(select(1))
    except Exception:
        # Reported, never hidden: the endpoint's job is to say what is broken.
        logger.exception("system.status.database_unreachable")
        database_ok = False

    async def count(statement: Any) -> int:
        result = await session.execute(statement)
        return int(result.scalar_one())

    queued = await count(
        select(func.count()).select_from(Job).where(Job.status == JobStatus.QUEUED)
    )
    running = await count(
        select(func.count()).select_from(Job).where(Job.status == JobStatus.RUNNING)
    )
    failed_jobs = await count(
        select(func.count())
        .select_from(Job)
        .where(Job.status == JobStatus.FAILED, Job.created_at >= since)
    )

    ai_runs = await count(select(func.count()).select_from(AIRun).where(AIRun.created_at >= since))
    ai_failures = await count(
        select(func.count())
        .select_from(AIRun)
        .where(
            AIRun.created_at >= since,
            AIRun.status.in_(
                [AIRunStatus.ERROR, AIRunStatus.TIMEOUT, AIRunStatus.VALIDATION_FAILED]
            ),
        )
    )

    news_count = await count(select(func.count()).select_from(NewsItem))
    package_count = await count(
        select(func.count()).select_from(Package).where(Package.deleted_at.is_(None))
    )
    last_ingest_result = await session.execute(select(func.max(NewsItem.ingested_at)))
    last_ingest = last_ingest_result.scalar_one_or_none()

    return SystemStatusResponse(
        app_env=settings.app_env,
        timezone=settings.timezone,
        checked_at=now,
        database=DatabaseStatus(
            ok=database_ok, url_scheme=settings.database_url.split(":", 1)[0]
        ),
        ai=AIStatus(
            provider=settings.ai_provider,
            models={role.value: settings.model_for_role(role) for role in ModelRole},
            api_key_configured=bool(settings.gemini_api_key.get_secret_value()),
            grounding_enabled=settings.ai_enable_grounding,
            runs_24h=ai_runs,
            failures_24h=ai_failures,
        ),
        jobs=JobsStatus(queued=queued, running=running, failed_24h=failed_jobs),
        content=ContentStatus(
            news_items=news_count, packages=package_count, last_ingest_at=last_ingest
        ),
    )


@router.get("/system/config")
async def system_config(settings: SettingsDep) -> dict[str, object]:
    """Effective configuration with every secret redacted."""
    return settings.redacted()
