"""Database access for opportunities."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import Select, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from mediaflow.db.models import (
    NewsItem,
    Opportunity,
    OpportunityStatus,
    Package,
    Source,
)


class OpportunityRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # --- inputs the engine needs -------------------------------------------

    async def cluster_signals(self, item: NewsItem) -> tuple[int, int, float]:
        """Outlets, mentions and mean source trust for a story's cluster.

        Read from the cluster rather than the single row, because a story
        carried by six outlets is a different opportunity from the same
        headline carried by one.
        """
        if item.cluster_key is None:
            source = await self._session.get(Source, item.source_id)
            weight = source.weight if source else 1.0
            return 1, max(1, item.mention_count), weight

        result = await self._session.execute(
            select(NewsItem.source_id)
            .where(NewsItem.cluster_key == item.cluster_key, NewsItem.deleted_at.is_(None))
        )
        source_ids = list(result.scalars().all())
        if not source_ids:  # pragma: no cover - the item itself always matches
            return 1, 1, 1.0

        distinct_ids = set(source_ids)
        weights = await self._session.execute(
            select(func.avg(Source.weight)).where(Source.id.in_(distinct_ids))
        )
        mean_weight = float(weights.scalar_one_or_none() or 1.0)
        return len(distinct_ids), len(source_ids), mean_weight

    async def recent_category_packages(self, category: str | None, window_days: int) -> int:
        """Packages already made in this category recently.

        Feeds the saturation penalty: the tenth video on the same subject in a
        week is worth less than the first.
        """
        if not category:
            return 0
        since = _utc_floor(window_days)
        result = await self._session.execute(
            select(func.count())
            .select_from(Package)
            .join(NewsItem, Package.news_item_id == NewsItem.id)
            .where(
                NewsItem.category == category,
                Package.deleted_at.is_(None),
                Package.created_at >= since,
            )
        )
        return int(result.scalar_one())

    # --- reads --------------------------------------------------------------

    async def get(self, opportunity_id: str) -> Opportunity | None:
        result = await self._session.execute(
            select(Opportunity)
            .where(Opportunity.id == opportunity_id)
            .options(selectinload(Opportunity.news_item))
        )
        return result.scalar_one_or_none()

    async def get_by_news_item(self, news_item_id: str) -> Opportunity | None:
        result = await self._session.execute(
            select(Opportunity).where(Opportunity.news_item_id == news_item_id)
        )
        return result.scalar_one_or_none()

    def _ranked(self) -> Select[tuple[Opportunity]]:
        """The canonical ordering, used by every list endpoint.

        Score first, then urgency, then recency, then source authority, with
        the id as a final tie-break so the order is completely stable across
        identical runs.
        """
        return (
            select(Opportunity)
            .join(NewsItem, Opportunity.news_item_id == NewsItem.id)
            .options(selectinload(Opportunity.news_item))
            .order_by(
                desc(Opportunity.opportunity_score),
                desc(Opportunity.urgency),
                desc(NewsItem.published_at),
                desc(Opportunity.confidence),
                Opportunity.id,
            )
        )

    async def list_ranked(
        self,
        *,
        limit: int,
        offset: int = 0,
        status: OpportunityStatus | None = None,
        min_score: float | None = None,
        category: str | None = None,
        include_expired: bool = False,
        now: datetime | None = None,
    ) -> tuple[list[Opportunity], int]:
        statement = self._ranked()
        if status is not None:
            statement = statement.where(Opportunity.status == status)
        else:
            statement = statement.where(Opportunity.status != OpportunityStatus.DISMISSED)
        if min_score is not None:
            statement = statement.where(Opportunity.opportunity_score >= min_score)
        if category:
            statement = statement.where(NewsItem.category == category)
        if not include_expired and now is not None:
            statement = statement.where(
                (Opportunity.expires_at.is_(None)) | (Opportunity.expires_at >= now)
            )

        total = (
            await self._session.execute(
                select(func.count()).select_from(statement.subquery())
            )
        ).scalar_one()

        result = await self._session.execute(statement.limit(limit).offset(offset))
        return list(result.scalars().unique().all()), int(total)

    async def scorable_news_items(self, *, limit: int = 500) -> list[NewsItem]:
        """Live news items, newest first, for a full rescore."""
        result = await self._session.execute(
            select(NewsItem)
            .where(NewsItem.deleted_at.is_(None))
            .order_by(desc(NewsItem.published_at))
            .limit(limit)
        )
        return list(result.scalars().all())

    async def cluster_members(self, cluster_key: str) -> list[NewsItem]:
        result = await self._session.execute(
            select(NewsItem).where(
                NewsItem.cluster_key == cluster_key, NewsItem.deleted_at.is_(None)
            )
        )
        return list(result.scalars().all())

    async def count(self) -> int:
        result = await self._session.execute(select(func.count()).select_from(Opportunity))
        return int(result.scalar_one())

    async def count_by_status(self) -> dict[str, int]:
        result = await self._session.execute(
            select(Opportunity.status, func.count()).group_by(Opportunity.status)
        )
        return {status.value: int(count) for status, count in result.all()}


def _utc_floor(window_days: int) -> datetime:
    from mediaflow.core.clock import utcnow

    return utcnow() - timedelta(days=window_days)
