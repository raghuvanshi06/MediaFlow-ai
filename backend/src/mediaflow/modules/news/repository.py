"""Database access for news.

All SQL lives here. Services never build queries, which is what keeps the
PostgreSQL migration path described in decisions/0001 a connection-string
change.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Select, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from mediaflow.core.clock import utcnow
from mediaflow.db.models import NewsItem, Source, SourceKind, SourceStatus
from mediaflow.modules.news.types import NormalizedStory

#: How far back a cross-source headline match still counts as the same story.
CLUSTER_WINDOW_HOURS = 72


class NewsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # --- sources ------------------------------------------------------------

    async def get_or_create_source(
        self, name: str, kind: SourceKind, *, category: str | None = None
    ) -> Source:
        """Resolve an outlet to a Source row, creating it on first sight.

        Single user, single worker, so a query-then-create is safe here.
        """
        existing = (
            await self._session.execute(
                select(Source).where(Source.name == name, Source.kind == kind)
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        source = Source(name=name, kind=kind, category=category)
        self._session.add(source)
        await self._session.flush()
        return source

    async def mark_source_fetched(
        self, source: Source, status: SourceStatus, error: str | None = None
    ) -> None:
        source.last_fetched_at = utcnow()
        source.last_status = status
        source.last_error = error[:1000] if error else None

    async def list_sources(self) -> list[Source]:
        result = await self._session.execute(select(Source).order_by(Source.name))
        return list(result.scalars().all())

    # --- duplicate detection ------------------------------------------------

    async def find_by_external_id(self, source_id: str, external_id: str) -> NewsItem | None:
        result = await self._session.execute(
            select(NewsItem).where(
                NewsItem.source_id == source_id, NewsItem.external_id == external_id
            )
        )
        return result.scalar_one_or_none()

    async def find_by_url_hash(self, source_id: str, url_hash: str) -> NewsItem | None:
        result = await self._session.execute(
            select(NewsItem).where(
                NewsItem.source_id == source_id, NewsItem.url_hash == url_hash
            )
        )
        return result.scalar_one_or_none()

    async def find_by_fingerprint(
        self, fingerprint: str, *, since: datetime, source_id: str | None = None
    ) -> NewsItem | None:
        """Find a recent story with the same headline fingerprint.

        Scoped to a time window so an unrelated story reusing the same words
        years later is not treated as a duplicate.
        """
        statement = select(NewsItem).where(
            NewsItem.title_fingerprint == fingerprint,
            NewsItem.published_at >= since,
        )
        if source_id is not None:
            statement = statement.where(NewsItem.source_id == source_id)
        result = await self._session.execute(
            statement.order_by(NewsItem.published_at).limit(1)
        )
        return result.scalar_one_or_none()

    # --- writes -------------------------------------------------------------

    def add_item(
        self, story: NormalizedStory, source: Source, *, cluster_key: str | None
    ) -> NewsItem:
        item = NewsItem(
            source_id=source.id,
            external_id=story.external_id,
            url=story.url,
            canonical_url=story.canonical_url,
            url_hash=story.url_hash,
            title=story.title,
            summary=story.summary,
            content=story.content,
            author=story.author,
            image_url=story.image_url,
            language=story.language,
            category=story.category or source.category,
            published_at=story.published_at,
            ingested_at=utcnow(),
            title_fingerprint=story.title_fingerprint,
            cluster_key=cluster_key,
            raw=story.raw,
        )
        self._session.add(item)
        return item

    async def bump_cluster(self, cluster_key: str) -> None:
        """Keep mention and source counts on a cluster current.

        These feed trend detection later; maintaining them at ingestion is
        cheaper than recomputing over the whole table.
        """
        members = list(
            (
                await self._session.execute(
                    select(NewsItem).where(NewsItem.cluster_key == cluster_key)
                )
            )
            .scalars()
            .all()
        )
        if not members:
            return
        mention_count = len(members)
        source_count = len({member.source_id for member in members})
        for member in members:
            member.mention_count = mention_count
            member.source_count = source_count

    # --- reads --------------------------------------------------------------

    def _visible(self) -> Select[tuple[NewsItem]]:
        return select(NewsItem).where(NewsItem.deleted_at.is_(None))

    async def get(self, news_id: str) -> NewsItem | None:
        result = await self._session.execute(
            self._visible().where(NewsItem.id == news_id)
        )
        return result.scalar_one_or_none()

    async def list_items(
        self,
        *,
        limit: int,
        offset: int,
        source: str | None = None,
        search: str | None = None,
        published_after: datetime | None = None,
        published_before: datetime | None = None,
    ) -> tuple[list[NewsItem], int]:
        statement = self._visible()

        if source:
            statement = statement.join(Source).where(Source.name == source)
        if search:
            # LIKE is sufficient at this scale; FTS5 arrives with the volume
            # that justifies it.
            pattern = f"%{search.strip()}%"
            statement = statement.where(
                or_(NewsItem.title.ilike(pattern), NewsItem.summary.ilike(pattern))
            )
        if published_after:
            statement = statement.where(NewsItem.published_at >= published_after)
        if published_before:
            statement = statement.where(NewsItem.published_at <= published_before)

        total = (
            await self._session.execute(
                select(func.count()).select_from(statement.subquery())
            )
        ).scalar_one()

        result = await self._session.execute(
            statement.order_by(desc(NewsItem.published_at), desc(NewsItem.id))
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all()), int(total)

    async def count(self) -> int:
        result = await self._session.execute(select(func.count()).select_from(NewsItem))
        return int(result.scalar_one())
