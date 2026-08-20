"""Ingestion orchestration.

Fetch, normalise, deduplicate, persist, report. Deterministic throughout: no
AI runs here, and the only clock dependence is the recorded ingestion time.
"""

from __future__ import annotations

import time
from datetime import timedelta
from enum import StrEnum

from sqlalchemy.ext.asyncio import AsyncSession

from mediaflow.core.clock import utcnow
from mediaflow.core.config import Settings
from mediaflow.core.errors import MediaFlowError
from mediaflow.core.logging import get_logger
from mediaflow.db.models import NewsItem, Source, SourceStatus
from mediaflow.modules.news.normalize import normalize
from mediaflow.modules.news.repository import CLUSTER_WINDOW_HOURS, NewsRepository
from mediaflow.modules.news.sources.base import NewsSource
from mediaflow.modules.news.types import (
    FetchQuery,
    IngestionResult,
    NormalizedStory,
    RejectedStory,
)

logger = get_logger(__name__)

MAX_REPORTED_REJECTIONS = 20


class DuplicateReason(StrEnum):
    """Which identity signal matched. Recorded for debugging dedup behaviour."""

    EXTERNAL_ID = "external_id"
    URL = "url"
    HEADLINE = "headline"


class NewsIngestionService:
    """Runs one ingestion pass against one source."""

    def __init__(
        self, session: AsyncSession, settings: Settings, source: NewsSource
    ) -> None:
        self._session = session
        self._settings = settings
        self._source = source
        self._repository = NewsRepository(session)

    async def ingest(self, query: FetchQuery) -> IngestionResult:
        started = time.perf_counter()
        result = IngestionResult(source=self._source.name, kind=self._source.kind)

        # Source errors are already typed and safe to surface; a
        # configuration failure raises here, before anything is persisted.
        raw_stories = await self._source.fetch(query)
        result.fetched = len(raw_stories)

        seen_in_batch: set[str] = set()

        for raw in raw_stories:
            normalized = normalize(
                raw,
                default_language=self._settings.news_default_language,
                fallback_source_name=self._source.name,
            )
            if isinstance(normalized, RejectedStory):
                result.failed += 1
                self._record_rejection(result, normalized)
                continue

            result.normalized += 1

            # Providers do repeat items inside one response.
            if normalized.url_hash in seen_in_batch:
                result.duplicates += 1
                continue
            seen_in_batch.add(normalized.url_hash)

            try:
                inserted = await self._persist(normalized, result)
            except MediaFlowError:
                raise
            except Exception as error:
                # One bad row must not abandon the rest of the batch. The
                # savepoint below has already been rolled back.
                logger.exception(
                    "news.ingest.item_failed", title=normalized.title[:120]
                )
                result.failed += 1
                self._record_rejection(
                    result,
                    RejectedStory(
                        reason=f"persist_failed: {type(error).__name__}",
                        title=normalized.title,
                        url=normalized.url,
                    ),
                )
                continue

            if inserted is None:
                result.duplicates += 1
            else:
                result.inserted += 1
                result.inserted_ids.append(inserted.id)

        result.duration_ms = int((time.perf_counter() - started) * 1000)
        logger.info(
            "news.ingest.completed",
            source=result.source,
            fetched=result.fetched,
            inserted=result.inserted,
            duplicates=result.duplicates,
            failed=result.failed,
            duration_ms=result.duration_ms,
        )
        return result

    async def _persist(
        self, story: NormalizedStory, result: IngestionResult
    ) -> NewsItem | None:
        """Insert one story, or return None when it is a duplicate."""
        source = await self._repository.get_or_create_source(
            story.source_name, self._source.kind, category=story.category
        )

        duplicate = await self._find_duplicate(story, source)
        if duplicate is not None:
            return None

        cluster_key = await self._resolve_cluster(story)

        # A savepoint, so a constraint violation on one row does not poison
        # the transaction carrying the rest of the batch.
        async with self._session.begin_nested():
            item = self._repository.add_item(story, source, cluster_key=cluster_key)
            await self._session.flush()

        if cluster_key is not None:
            await self._repository.bump_cluster(cluster_key)

        await self._repository.mark_source_fetched(source, SourceStatus.OK)
        return item

    async def _find_duplicate(
        self, story: NormalizedStory, source: Source
    ) -> NewsItem | None:
        """Strongest identity signal first.

        External id, then canonical URL, then the headline fingerprint within
        the same outlet. A fingerprint match across *different* outlets is the
        same story reported twice, which is clustered rather than dropped.
        """
        if story.external_id:
            existing = await self._repository.find_by_external_id(
                source.id, story.external_id
            )
            if existing is not None:
                return existing

        existing = await self._repository.find_by_url_hash(source.id, story.url_hash)
        if existing is not None:
            return existing

        since = utcnow() - timedelta(hours=CLUSTER_WINDOW_HOURS)
        return await self._repository.find_by_fingerprint(
            story.title_fingerprint, since=since, source_id=source.id
        )

    async def _resolve_cluster(self, story: NormalizedStory) -> str | None:
        """Group the same story reported by different outlets.

        The cluster key is the fingerprint of the first member seen, so the
        grouping is stable and needs no separate table.
        """
        since = utcnow() - timedelta(hours=CLUSTER_WINDOW_HOURS)
        sibling = await self._repository.find_by_fingerprint(
            story.title_fingerprint, since=since
        )
        if sibling is None:
            return story.title_fingerprint
        if sibling.cluster_key is None:
            sibling.cluster_key = story.title_fingerprint
        return sibling.cluster_key

    @staticmethod
    def _record_rejection(result: IngestionResult, rejection: RejectedStory) -> None:
        if len(result.rejections) < MAX_REPORTED_REJECTIONS:
            result.rejections.append(rejection)
