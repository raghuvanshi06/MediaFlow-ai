"""Opportunity endpoints.

Every value served here comes from the deterministic engine. No model is
called on any of these paths.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from mediaflow.api.deps import SessionDep, SettingsDep
from mediaflow.core.clock import utcnow
from mediaflow.db.models import OpportunityStatus
from mediaflow.modules.opportunity.schemas import (
    OpportunityListResponse,
    OpportunityRead,
    RescoreRequest,
    RescoreResponse,
)
from mediaflow.modules.opportunity.service import OpportunityService

router = APIRouter(prefix="/opportunities", tags=["opportunities"])

MAX_LIMIT = 100

#: Hoisted so the defaults are not calls in a signature.
STATUS_FILTER = Query(default=None, alias="status")
CATEGORY_FILTER = Query(default=None, max_length=64)


def get_opportunity_service(
    session: SessionDep, settings: SettingsDep
) -> OpportunityService:
    return OpportunityService(session, settings)


ServiceDep = Annotated[OpportunityService, Depends(get_opportunity_service)]


@router.get("", response_model=OpportunityListResponse)
async def list_opportunities(
    service: ServiceDep,
    limit: int = Query(default=20, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    min_score: float | None = Query(default=None, ge=0, le=100),
    status: OpportunityStatus | None = STATUS_FILTER,
    category: str | None = CATEGORY_FILTER,
    include_expired: bool = False,
) -> OpportunityListResponse:
    """Ranked opportunities, highest scoring first."""
    items, total = await service.repository.list_ranked(
        limit=limit,
        offset=offset,
        status=status,
        min_score=min_score,
        category=category,
        include_expired=include_expired,
        now=utcnow(),
    )
    return OpportunityListResponse(
        items=[OpportunityRead.of(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/top", response_model=OpportunityListResponse)
async def top_opportunities(
    service: ServiceDep, limit: int = Query(default=10, ge=1, le=MAX_LIMIT)
) -> OpportunityListResponse:
    """The dashboard shortlist."""
    items, total = await service.repository.list_ranked(limit=limit, now=utcnow())
    return OpportunityListResponse(
        items=[OpportunityRead.of(item) for item in items],
        total=total,
        limit=limit,
        offset=0,
    )


@router.post("/rescore", response_model=RescoreResponse)
async def rescore(
    service: ServiceDep, body: RescoreRequest | None = None
) -> RescoreResponse:
    """Recompute every live opportunity.

    Synchronous and cheap: no model is involved, so this is arithmetic over
    rows the database already holds.
    """
    request = body or RescoreRequest()
    scored = await service.recalculate_all(limit=request.limit)
    return RescoreResponse(scored=scored, profile_version=service.profile_version)


@router.get("/{opportunity_id}", response_model=OpportunityRead)
async def get_opportunity(opportunity_id: str, service: ServiceDep) -> OpportunityRead:
    return OpportunityRead.of(await service.require(opportunity_id))


@router.post("/{opportunity_id}/dismiss", response_model=OpportunityRead)
async def dismiss_opportunity(
    opportunity_id: str, service: ServiceDep
) -> OpportunityRead:
    """Dismissing is sticky: a rescore updates numbers, never this decision."""
    return OpportunityRead.of(await service.dismiss(opportunity_id))
