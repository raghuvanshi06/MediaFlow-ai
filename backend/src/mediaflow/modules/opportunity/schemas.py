"""API contracts for opportunities."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from mediaflow.db.models import CompetitionVerdict, NewsItem, Opportunity, OpportunityStatus
from mediaflow.modules.opportunity.engine import CompetitionBand


class EstimateBand(BaseModel):
    """Low / expected / high. The spread is the uncertainty."""

    low: float
    expected: float
    high: float


class OpportunityReason(BaseModel):
    factor: str
    direction: str
    contribution: float
    text: str


class UploadWindowResponse(BaseModel):
    """Both a machine window and the sentence a human reads."""

    start: datetime | None
    end: datetime | None
    label: str


class OpportunityRead(BaseModel):
    """One scored opportunity.

    Every number here is produced by the deterministic engine. The advisory
    opportunity *artifact* on a package is a separate thing and does not feed
    these values.
    """

    model_config = ConfigDict(from_attributes=True)

    id: str
    news_item_id: str
    headline: str
    category: str | None
    source: str | None
    published_at: datetime | None

    opportunity_score: float
    subscriber_score: float
    urgency: float
    confidence: float
    viral_chance: float

    competition: float
    #: The coarse verdict: LOW, MEDIUM or HIGH.
    competition_verdict: CompetitionBand
    #: The finer five-level value actually stored.
    competition_detail: CompetitionVerdict

    predicted_views: EstimateBand
    predicted_subscribers: EstimateBand
    predicted_ctr: EstimateBand
    predicted_watch_time: EstimateBand

    upload_window: UploadWindowResponse
    reasons: list[OpportunityReason]
    features: dict[str, Any]

    status: OpportunityStatus
    profile_version: str
    computed_at: datetime
    expires_at: datetime | None

    @classmethod
    def of(cls, opportunity: Opportunity, news_item: NewsItem | None = None) -> OpportunityRead:
        item = news_item or opportunity.news_item
        features = opportunity.features or {}
        detail = opportunity.competition_verdict
        band = features.get("competition_band")

        return cls(
            id=opportunity.id,
            news_item_id=opportunity.news_item_id,
            headline=item.title if item else "",
            category=item.category if item else None,
            source=None,
            published_at=item.published_at if item else None,
            opportunity_score=opportunity.opportunity_score,
            subscriber_score=opportunity.subscriber_score,
            urgency=opportunity.urgency,
            confidence=opportunity.confidence,
            viral_chance=opportunity.viral_probability,
            competition=opportunity.competition,
            competition_verdict=(
                CompetitionBand(band) if band else _fallback_band(detail)
            ),
            competition_detail=detail,
            predicted_views=EstimateBand(
                low=opportunity.predicted_views_p10,
                expected=opportunity.predicted_views_p50,
                high=opportunity.predicted_views_p90,
            ),
            predicted_subscribers=EstimateBand(
                low=opportunity.predicted_subscribers_p10,
                expected=opportunity.predicted_subscribers,
                high=opportunity.predicted_subscribers_p90,
            ),
            predicted_ctr=EstimateBand(
                low=opportunity.predicted_ctr_p10,
                expected=opportunity.predicted_ctr,
                high=opportunity.predicted_ctr_p90,
            ),
            predicted_watch_time=EstimateBand(
                low=opportunity.predicted_watch_time_p10,
                expected=opportunity.predicted_watch_time_sec,
                high=opportunity.predicted_watch_time_p90,
            ),
            upload_window=UploadWindowResponse(
                start=opportunity.upload_window_start,
                end=opportunity.upload_window_end,
                label=str(features.get("upload_window_label", "")),
            ),
            reasons=[OpportunityReason(**reason) for reason in opportunity.reasons],
            features=features,
            status=opportunity.status,
            profile_version=opportunity.profile_version,
            computed_at=opportunity.computed_at,
            expires_at=opportunity.expires_at,
        )


def _fallback_band(detail: CompetitionVerdict) -> CompetitionBand:
    """Used only for rows written before the band was stored."""
    from mediaflow.modules.opportunity.engine import _VERDICT_TO_BAND

    return _VERDICT_TO_BAND[detail]


class OpportunityListResponse(BaseModel):
    items: list[OpportunityRead]
    total: int
    limit: int
    offset: int


class RescoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limit: int = Field(default=200, ge=1, le=1000)


class RescoreResponse(BaseModel):
    scored: int
    profile_version: str


# --- dashboard ---------------------------------------------------------------


class DashboardCounts(BaseModel):
    news_items: int
    opportunities: int
    packages: int
    packages_completed: int
    jobs_queued: int
    jobs_running: int


class DashboardTotals(BaseModel):
    """Summed estimate bands across the surfaced opportunities.

    A band, not a forecast: the sum of ranges, carried as a range.
    """

    predicted_views: EstimateBand
    predicted_subscribers: EstimateBand


class AIHealth(BaseModel):
    provider: str
    models: dict[str, str]
    api_key_configured: bool
    runs_24h: int
    failures_24h: int


class DashboardStats(BaseModel):
    generated_at: datetime
    profile_version: str
    counts: DashboardCounts
    top_opportunity: OpportunityRead | None
    average_opportunity_score: float
    totals: DashboardTotals
    ai: AIHealth


class DashboardFeedItem(BaseModel):
    rank: int
    opportunity: OpportunityRead


class DashboardFeed(BaseModel):
    generated_at: datetime
    items: list[DashboardFeedItem]
    total: int
