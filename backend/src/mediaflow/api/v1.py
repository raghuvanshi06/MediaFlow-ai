"""Aggregation of every /api/v1 router."""

from __future__ import annotations

from fastapi import APIRouter

from mediaflow.agents.router import router as agents_router
from mediaflow.ai.router import router as ai_router
from mediaflow.jobs.router import router as jobs_router
from mediaflow.modules.dashboard.router import router as dashboard_router
from mediaflow.modules.news.router import router as news_router
from mediaflow.modules.opportunity.router import router as opportunity_router
from mediaflow.modules.packages.router import router as packages_router
from mediaflow.modules.system.router import router as system_router

api_router = APIRouter(prefix="/api/v1")

api_router.include_router(system_router)
api_router.include_router(news_router)
api_router.include_router(opportunity_router)
api_router.include_router(dashboard_router)
api_router.include_router(packages_router)
api_router.include_router(jobs_router)
api_router.include_router(ai_router)
api_router.include_router(agents_router)
