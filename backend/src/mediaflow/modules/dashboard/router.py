"""Dashboard endpoints.

A read-only aggregation across news, opportunities, packages and jobs. It owns
no data of its own and computes nothing — the ranking and every number come
from the opportunity engine.
"""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Query
from sqlalchemy import Select, func, select

from mediaflow.api.deps import SessionDep, SettingsDep
from mediaflow.core.clock import utcnow
from mediaflow.core.config import ModelRole
from mediaflow.db.models import (
    AIRun,
    AIRunStatus,
    Job,
    JobStatus,
    NewsItem,
    Opportunity,
    Package,
    PackageStatus,
)
from mediaflow.modules.opportunity.schemas import (
    AIHealth,
    DashboardCounts,
    DashboardFeed,
    DashboardFeedItem,
    DashboardStats,
    DashboardTotals,
    EstimateBand,
    OpportunityRead,
)
from mediaflow.modules.opportunity.service import OpportunityService

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

#: How many opportunities the totals are summed over. The dashboard reports
#: the shortlist it is actually showing, not the whole table.
TOTALS_SAMPLE = 10


@router.get("/feed", response_model=DashboardFeed)
async def dashboard_feed(
    session: SessionDep,
    settings: SettingsDep,
    limit: int = Query(default=20, ge=1, le=100),
    min_score: float | None = Query(default=None, ge=0, le=100),
) -> DashboardFeed:
    """Ranked opportunities, best first.

    Ordering is score, then urgency, then recency, then confidence, with the
    id as a final tie-break — so the same data always produces the same feed.
    """
    now = utcnow()
    service = OpportunityService(session, settings)
    items, total = await service.repository.list_ranked(
        limit=limit, min_score=min_score, now=now
    )
    return DashboardFeed(
        generated_at=now,
        items=[
            DashboardFeedItem(rank=index, opportunity=OpportunityRead.of(item))
            for index, item in enumerate(items, start=1)
        ],
        total=total,
    )


@router.get("/stats", response_model=DashboardStats)
async def dashboard_stats(session: SessionDep, settings: SettingsDep) -> DashboardStats:
    """Everything the dashboard header needs, in one round trip."""
    now = utcnow()
    since = now - timedelta(hours=24)
    service = OpportunityService(session, settings)

    async def count(statement: Select[tuple[int]]) -> int:
        result = await session.execute(statement)
        return int(result.scalar_one())

    news_items = await count(select(func.count()).select_from(NewsItem))
    opportunities = await count(select(func.count()).select_from(Opportunity))
    packages = await count(
        select(func.count()).select_from(Package).where(Package.deleted_at.is_(None))
    )
    packages_completed = await count(
        select(func.count())
        .select_from(Package)
        .where(Package.deleted_at.is_(None), Package.status == PackageStatus.COMPLETED)
    )
    jobs_queued = await count(
        select(func.count()).select_from(Job).where(Job.status == JobStatus.QUEUED)
    )
    jobs_running = await count(
        select(func.count()).select_from(Job).where(Job.status == JobStatus.RUNNING)
    )
    ai_runs = await count(
        select(func.count()).select_from(AIRun).where(AIRun.created_at >= since)
    )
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

    top, _ = await service.repository.list_ranked(limit=TOTALS_SAMPLE, now=now)
    average = (
        round(sum(item.opportunity_score for item in top) / len(top), 2) if top else 0.0
    )

    return DashboardStats(
        generated_at=now,
        profile_version=service.profile_version,
        counts=DashboardCounts(
            news_items=news_items,
            opportunities=opportunities,
            packages=packages,
            packages_completed=packages_completed,
            jobs_queued=jobs_queued,
            jobs_running=jobs_running,
        ),
        top_opportunity=OpportunityRead.of(top[0]) if top else None,
        average_opportunity_score=average,
        # Summed bands stay bands. Adding the expected values alone would
        # imply a precision none of the inputs have.
        totals=DashboardTotals(
            predicted_views=EstimateBand(
                low=sum(item.predicted_views_p10 for item in top),
                expected=sum(item.predicted_views_p50 for item in top),
                high=sum(item.predicted_views_p90 for item in top),
            ),
            predicted_subscribers=EstimateBand(
                low=sum(item.predicted_subscribers_p10 for item in top),
                expected=sum(item.predicted_subscribers for item in top),
                high=sum(item.predicted_subscribers_p90 for item in top),
            ),
        ),
        ai=AIHealth(
            provider=settings.ai_provider,
            models={role.value: settings.model_for_role(role) for role in ModelRole},
            api_key_configured=bool(settings.gemini_api_key.get_secret_value()),
            runs_24h=ai_runs,
            failures_24h=ai_failures,
        ),
    )
