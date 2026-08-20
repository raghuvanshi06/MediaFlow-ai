"""News endpoints.

Reads the persisted, normalised view. The provider credential never appears
in any response: the frontend only ever sees stories.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from mediaflow.api.deps import SessionDep, SettingsDep
from mediaflow.api.placeholders import phase_pending
from mediaflow.core.errors import NotFoundError
from mediaflow.db.models import NewsItem
from mediaflow.modules.news.registry import build_news_source
from mediaflow.modules.news.repository import NewsRepository
from mediaflow.modules.news.service import NewsIngestionService
from mediaflow.modules.news.sources.base import NewsSource
from mediaflow.modules.news.types import MAX_PAGE_SIZE, FetchQuery, IngestionResult
from mediaflow.modules.opportunity.service import OpportunityService

router = APIRouter(tags=["news"])

MAX_LIMIT = 100


def get_news_source(settings: SettingsDep) -> NewsSource:
    """Built per request; adapters are cheap and hold no cross-request state."""
    return build_news_source(settings)


NewsSourceDep = Annotated[NewsSource, Depends(get_news_source)]


class NewsItemResponse(BaseModel):
    """The public shape of a news item. Internal columns stay internal."""

    id: str
    title: str
    summary: str | None
    source: str
    source_url: str
    published_at: datetime
    image_url: str | None
    author: str | None
    category: str | None
    language: str
    #: Derived, not stored: the model has no lifecycle column in V1.
    status: str
    #: How many outlets are carrying this story, from the ingestion cluster.
    source_count: int
    #: Total ingested items in the cluster.
    mention_count: int
    created_at: datetime

    @classmethod
    def of(cls, item: NewsItem, source_name: str) -> NewsItemResponse:
        return cls(
            id=item.id,
            title=item.title,
            summary=item.summary,
            source=source_name,
            source_url=item.url,
            published_at=item.published_at,
            image_url=item.image_url,
            author=item.author,
            category=item.category,
            language=item.language,
            status="archived" if item.deleted_at else "active",
            source_count=item.source_count,
            mention_count=item.mention_count,
            created_at=item.created_at,
        )


class NewsListResponse(BaseModel):
    items: list[NewsItemResponse]
    total: int
    limit: int
    offset: int


class SourceResponse(BaseModel):
    id: str
    name: str
    kind: str
    category: str | None
    enabled: bool
    last_fetched_at: datetime | None
    last_status: str | None


class SourceListResponse(BaseModel):
    items: list[SourceResponse]


class IngestRequest(BaseModel):
    """Bounded ingestion parameters. No unbounded request is possible."""

    model_config = ConfigDict(extra="forbid")

    query: str | None = Field(default=None, max_length=200)
    country: str | None = Field(default=None, min_length=2, max_length=2)
    language: str | None = Field(default=None, min_length=2, max_length=5)
    category: str | None = Field(default=None, max_length=40)
    page_size: int = Field(default=25, ge=1, le=MAX_PAGE_SIZE)

    def to_fetch_query(self) -> FetchQuery:
        return FetchQuery(
            query=self.query,
            country=self.country,
            language=self.language,
            category=self.category,
            page_size=self.page_size,
        )


async def _resolve_source_names(
    repository: NewsRepository, items: list[NewsItem]
) -> dict[str, str]:
    """One lookup for the whole page rather than one per row."""
    sources = {source.id: source.name for source in await repository.list_sources()}
    return {item.id: sources.get(item.source_id, "unknown") for item in items}


@router.get("/news", response_model=NewsListResponse)
async def list_news(
    session: SessionDep,
    limit: int = Query(default=50, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    source: str | None = Query(default=None, max_length=200),
    search: str | None = Query(default=None, max_length=200),
    published_after: datetime | None = None,
    published_before: datetime | None = None,
) -> NewsListResponse:
    """Persisted news, newest publication first."""
    repository = NewsRepository(session)
    items, total = await repository.list_items(
        limit=limit,
        offset=offset,
        source=source,
        search=search,
        published_after=published_after,
        published_before=published_before,
    )
    names = await _resolve_source_names(repository, items)
    return NewsListResponse(
        items=[NewsItemResponse.of(item, names[item.id]) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/news/{news_id}", response_model=NewsItemResponse)
async def get_news_item(news_id: str, session: SessionDep) -> NewsItemResponse:
    repository = NewsRepository(session)
    item = await repository.get(news_id)
    if item is None:
        raise NotFoundError(f"News item {news_id} was not found.")
    names = await _resolve_source_names(repository, [item])
    return NewsItemResponse.of(item, names[item.id])


@router.post("/news/ingest", response_model=IngestionResult)
async def ingest_news(
    session: SessionDep,
    settings: SettingsDep,
    source: NewsSourceDep,
    body: IngestRequest | None = None,
) -> IngestionResult:
    """Fetch, normalise, deduplicate and persist.

    Synchronous in V1: a bounded page against one provider completes well
    inside a request. Moving it behind the job queue is a Phase 10 change to
    this handler alone.
    """
    request = body or IngestRequest()
    service = NewsIngestionService(session, settings, source)
    try:
        result = await service.ingest(request.to_fetch_query())
    finally:
        await source.close()

    # Scoring is deterministic arithmetic over rows we already hold, so it
    # runs inline. New coverage changes breadth and competition for every
    # member of a cluster, which is why whole clusters are rescored.
    if result.inserted_ids:
        await _rescore_affected(session, settings, result.inserted_ids)
    return result


async def _rescore_affected(
    session: SessionDep, settings: SettingsDep, inserted_ids: list[str]
) -> None:
    repository = NewsRepository(session)
    opportunities = OpportunityService(session, settings)

    seen_clusters: set[str] = set()
    for news_id in inserted_ids:
        item = await repository.get(news_id)
        if item is None:  # pragma: no cover - just inserted
            continue
        if item.cluster_key and item.cluster_key not in seen_clusters:
            seen_clusters.add(item.cluster_key)
            await opportunities.recalculate_for_cluster(item.cluster_key)
        elif not item.cluster_key:
            await opportunities.recalculate(item)


@router.get("/sources", response_model=SourceListResponse)
async def list_sources(session: SessionDep) -> SourceListResponse:
    """Outlets seen so far. Created automatically during ingestion."""
    sources = await NewsRepository(session).list_sources()
    return SourceListResponse(
        items=[
            SourceResponse(
                id=source.id,
                name=source.name,
                kind=source.kind.value,
                category=source.category,
                enabled=source.enabled,
                last_fetched_at=source.last_fetched_at,
                last_status=source.last_status.value if source.last_status else None,
            )
            for source in sources
        ]
    )


# Manual source management is only needed once RSS-style feeds arrive; NewsAPI
# outlets are created automatically during ingestion.
_SOURCE_ADMIN_PHASE = "a later phase (manual feed management)"


@router.post("/sources", status_code=201, response_model=None)
async def create_source(payload: dict[str, object]) -> None:
    phase_pending("Creating a source manually", _SOURCE_ADMIN_PHASE)


@router.patch("/sources/{source_id}", response_model=None)
async def update_source(source_id: str, payload: dict[str, object]) -> None:
    phase_pending("Updating a source", _SOURCE_ADMIN_PHASE)


@router.delete("/sources/{source_id}", status_code=204, response_model=None)
async def delete_source(source_id: str) -> None:
    phase_pending("Deleting a source", _SOURCE_ADMIN_PHASE)
