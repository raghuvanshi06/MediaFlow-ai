"""Opportunity scoring service.

Gathers the deterministic inputs, runs the engine, and upserts exactly one
authoritative row per news item. No model is called anywhere in this path.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from mediaflow.core.clock import utcnow
from mediaflow.core.config import Settings
from mediaflow.core.errors import NotFoundError
from mediaflow.core.logging import get_logger
from mediaflow.db.models import NewsItem, Opportunity, OpportunityStatus
from mediaflow.modules.opportunity.engine import (
    ChannelBaselines,
    OpportunityEngine,
    OpportunityScore,
)
from mediaflow.modules.opportunity.features import StorySignals, extract
from mediaflow.modules.opportunity.profile import get_profile
from mediaflow.modules.opportunity.repository import OpportunityRepository

logger = get_logger(__name__)

#: Statuses a recalculation must not overwrite. A dismissed story stays
#: dismissed, and a packaged one keeps its place in the workflow.
_STICKY_STATUSES = frozenset(
    {OpportunityStatus.DISMISSED, OpportunityStatus.PACKAGED, OpportunityStatus.SHORTLISTED}
)


class OpportunityService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._repository = OpportunityRepository(session)
        self._profile = get_profile(settings.active_scoring_profile)
        self._engine = OpportunityEngine(self._profile)

    @property
    def repository(self) -> OpportunityRepository:
        return self._repository

    @property
    def profile_version(self) -> str:
        """Recorded on every row, so a score can be traced to its weights."""
        return self._profile.version

    @property
    def baselines(self) -> ChannelBaselines:
        """The channel's own numbers, from configuration.

        Estimates are anchored to these rather than invented.
        """
        return ChannelBaselines(
            views=self._settings.channel_baseline_views,
            ctr=self._settings.channel_baseline_ctr,
            avg_view_duration_sec=self._settings.channel_baseline_avd_sec,
        )

    # --- scoring ------------------------------------------------------------

    async def score_news_item(
        self, item: NewsItem, *, now: datetime | None = None
    ) -> OpportunityScore:
        """Run the engine for one story without persisting anything."""
        moment = now or utcnow()
        source_count, mention_count, mean_weight = await self._repository.cluster_signals(
            item
        )
        recent_packages = await self._repository.recent_category_packages(
            item.category, self._profile.normalisers.saturation_package_window_days
        )

        signals = StorySignals(
            published_at=item.published_at,
            category=item.category,
            source_count=source_count,
            mention_count=mention_count,
            mean_source_weight=mean_weight,
            recent_category_packages=recent_packages,
        )
        features = extract(signals, self._profile, moment)
        return self._engine.score(features, self.baselines, moment)

    async def recalculate(
        self, item: NewsItem, *, now: datetime | None = None
    ) -> Opportunity:
        """Score a story and upsert its single authoritative row.

        Deterministic and idempotent: running it twice against the same data
        and clock leaves the same values, and never a second row.
        """
        score = await self.score_news_item(item, now=now)
        existing = await self._repository.get_by_news_item(item.id)

        if existing is None:
            opportunity = Opportunity(news_item_id=item.id, status=OpportunityStatus.NEW)
            self._session.add(opportunity)
        else:
            opportunity = existing

        _apply(opportunity, score)
        await self._session.flush()
        return opportunity

    async def recalculate_many(
        self, items: list[NewsItem], *, now: datetime | None = None
    ) -> list[Opportunity]:
        """Rescore a batch, sharing one clock so the run is self-consistent."""
        moment = now or utcnow()
        results = [await self.recalculate(item, now=moment) for item in items]
        logger.info("opportunity.recalculated", count=len(results))
        return results

    async def recalculate_for_cluster(
        self, cluster_key: str, *, now: datetime | None = None
    ) -> list[Opportunity]:
        """Rescore every member of a cluster.

        A new outlet joining changes breadth and competition for *all* of
        them, so they are recomputed together rather than drifting apart.
        """
        members = await self._repository.cluster_members(cluster_key)
        return await self.recalculate_many(members, now=now)

    async def recalculate_all(
        self, *, limit: int = 500, now: datetime | None = None
    ) -> int:
        items = await self._repository.scorable_news_items(limit=limit)
        return len(await self.recalculate_many(items, now=now))

    # --- reads and lifecycle -----------------------------------------------

    async def require(self, opportunity_id: str) -> Opportunity:
        opportunity = await self._repository.get(opportunity_id)
        if opportunity is None:
            raise NotFoundError(f"Opportunity {opportunity_id} was not found.")
        return opportunity

    async def dismiss(self, opportunity_id: str) -> Opportunity:
        opportunity = await self.require(opportunity_id)
        opportunity.status = OpportunityStatus.DISMISSED
        await self._session.flush()
        return opportunity

    async def mark_packaged(self, news_item_id: str) -> None:
        """Called when a package is created, so the feed reflects it."""
        opportunity = await self._repository.get_by_news_item(news_item_id)
        if opportunity is not None and opportunity.status not in (
            OpportunityStatus.DISMISSED,
        ):
            opportunity.status = OpportunityStatus.PACKAGED
            await self._session.flush()


def _apply(opportunity: Opportunity, score: OpportunityScore) -> None:
    """Copy an engine verdict onto its row.

    Status is preserved when the user has already acted on the opportunity;
    a rescore updates numbers, never decisions.
    """
    views_low, views_expected, views_high = score.predicted_views.as_ints()
    subs_low, subs_expected, subs_high = score.predicted_subscribers.as_ints()
    watch_low, watch_expected, watch_high = score.predicted_watch_time.as_ints()

    opportunity.profile_version = score.profile_version
    opportunity.opportunity_score = score.opportunity_score
    opportunity.subscriber_score = score.subscriber_score
    opportunity.urgency = score.urgency
    opportunity.confidence = score.confidence
    opportunity.competition = score.competition
    opportunity.competition_verdict = score.competition_verdict
    opportunity.viral_probability = score.viral_chance

    opportunity.predicted_views_p10 = views_low
    opportunity.predicted_views_p50 = views_expected
    opportunity.predicted_views_p90 = views_high
    opportunity.predicted_subscribers_p10 = subs_low
    opportunity.predicted_subscribers = subs_expected
    opportunity.predicted_subscribers_p90 = subs_high
    opportunity.predicted_ctr_p10 = round(score.predicted_ctr.low, 6)
    opportunity.predicted_ctr = round(score.predicted_ctr.expected, 6)
    opportunity.predicted_ctr_p90 = round(score.predicted_ctr.high, 6)
    opportunity.predicted_watch_time_p10 = watch_low
    opportunity.predicted_watch_time_sec = watch_expected
    opportunity.predicted_watch_time_p90 = watch_high

    opportunity.upload_window_start = score.upload_window.start
    opportunity.upload_window_end = score.upload_window.end
    opportunity.reasons = [reason.as_dict() for reason in score.reasons]
    opportunity.features = {
        **score.features.as_dict(),
        "upload_window_label": score.upload_window.label,
        "competition_band": score.competition_band.value,
    }
    opportunity.computed_at = score.computed_at
    opportunity.expires_at = score.expires_at

    if opportunity.status not in _STICKY_STATUSES:
        opportunity.status = OpportunityStatus.NEW
