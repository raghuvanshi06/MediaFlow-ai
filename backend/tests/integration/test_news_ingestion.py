"""Ingestion service and persistence: deduplication, clustering, failures."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from mediaflow.core.config import Settings
from mediaflow.core.errors import NewsSourceNotConfiguredError, NewsSourceUnavailableError
from mediaflow.db.models import NewsItem, Source, SourceStatus
from mediaflow.db.session import Database
from mediaflow.modules.news.service import NewsIngestionService
from mediaflow.modules.news.sources.fake import FakeNewsSource
from mediaflow.modules.news.types import FetchQuery, RawStory

PUBLISHED = datetime(2026, 8, 19, 9, 0, tzinfo=UTC)


def story(
    *,
    title: str = "Regulator opens inquiry",
    url: str = "https://example.test/story",
    source_name: str = "Example Wire",
    external_id: str | None = None,
    published_at: datetime | None = PUBLISHED,
    **extra: object,
) -> RawStory:
    return RawStory(
        external_id=external_id,
        title=title,
        url=url,
        source_name=source_name,
        published_at=published_at,
        **extra,
    )


async def ingest(
    database: Database,
    settings: Settings,
    stories: list[RawStory],
    *,
    source: FakeNewsSource | None = None,
):
    feed = source or FakeNewsSource(stories=stories)
    if source is not None:
        feed.queue_batch(stories)
    async with database.session_factory() as session:
        result = await NewsIngestionService(session, settings, feed).ingest(
            FetchQuery(page_size=100)
        )
        await session.commit()
    return result


async def stored_items(database: Database) -> list[NewsItem]:
    async with database.session_factory() as session:
        return list(
            (await session.execute(select(NewsItem).order_by(NewsItem.title)))
            .scalars()
            .all()
        )


# --- happy path -------------------------------------------------------------


async def test_a_clean_batch_is_persisted_with_statistics(
    database: Database, settings: Settings
) -> None:
    result = await ingest(
        database,
        settings,
        [
            story(title="Story one", url="https://example.test/one"),
            story(title="Story two", url="https://example.test/two"),
        ],
    )

    assert (result.fetched, result.normalized, result.inserted) == (2, 2, 2)
    assert (result.duplicates, result.failed) == (0, 0)
    assert len(result.inserted_ids) == 2
    assert len(await stored_items(database)) == 2


async def test_outlets_become_sources_automatically(
    database: Database, settings: Settings
) -> None:
    await ingest(
        database,
        settings,
        [
            story(url="https://a.test/1", source_name="Example Wire"),
            story(title="Другое", url="https://b.test/1", source_name="Other Wire"),
        ],
    )

    async with database.session_factory() as session:
        sources = list((await session.execute(select(Source))).scalars().all())

    assert {source.name for source in sources} == {"Example Wire", "Other Wire"}
    assert all(source.last_status is SourceStatus.OK for source in sources)
    assert all(source.last_fetched_at is not None for source in sources)


async def test_tracking_parameters_do_not_create_a_second_row(
    database: Database, settings: Settings
) -> None:
    result = await ingest(
        database,
        settings,
        [
            story(url="https://example.test/story"),
            story(url="https://example.test/story?utm_source=newsletter"),
        ],
    )
    assert result.inserted == 1
    assert result.duplicates == 1


# --- deduplication ----------------------------------------------------------


async def test_reingesting_the_same_batch_inserts_nothing_new(
    database: Database, settings: Settings
) -> None:
    stories = [story(url="https://example.test/one"), story(
        title="Second", url="https://example.test/two"
    )]
    first = await ingest(database, settings, stories)
    second = await ingest(database, settings, stories)

    assert first.inserted == 2
    assert (second.inserted, second.duplicates) == (0, 2)
    assert len(await stored_items(database)) == 2


async def test_a_matching_external_id_is_a_duplicate_even_at_a_new_url(
    database: Database, settings: Settings
) -> None:
    """The strongest identity signal wins over a changed URL."""
    await ingest(database, settings, [story(external_id="wire-42")])
    result = await ingest(
        database,
        settings,
        [
            story(
                external_id="wire-42",
                url="https://example.test/story-moved",
                title="Regulator opens inquiry, updated",
            )
        ],
    )
    assert (result.inserted, result.duplicates) == (0, 1)


async def test_headline_variations_from_one_outlet_are_deduplicated(
    database: Database, settings: Settings
) -> None:
    await ingest(database, settings, [story(title="Regulator opens inquiry")])
    result = await ingest(
        database,
        settings,
        [story(title="REGULATOR OPENS AN INQUIRY!", url="https://example.test/other")],
    )
    assert (result.inserted, result.duplicates) == (0, 1)


async def test_the_same_story_from_a_different_outlet_is_kept_and_clustered(
    database: Database, settings: Settings
) -> None:
    """A second outlet is corroboration, not a duplicate.

    Both rows are kept and share a cluster key, which is what later lets
    trend detection see how widely a story is being carried.
    """
    await ingest(database, settings, [story(source_name="Example Wire")])
    result = await ingest(
        database,
        settings,
        [
            story(
                source_name="Other Wire",
                url="https://other.test/story",
                title="Regulator opens inquiry",
            )
        ],
    )

    assert result.inserted == 1
    items = await stored_items(database)
    assert len(items) == 2
    assert items[0].cluster_key is not None
    assert items[0].cluster_key == items[1].cluster_key
    assert {item.source_count for item in items} == {2}
    assert {item.mention_count for item in items} == {2}


async def test_genuinely_different_stories_are_all_kept(
    database: Database, settings: Settings
) -> None:
    result = await ingest(
        database,
        settings,
        [
            story(title="Regulator opens inquiry", url="https://example.test/1"),
            story(title="Steel tariffs raised sharply", url="https://example.test/2"),
            story(title="Central bank holds rates", url="https://example.test/3"),
        ],
    )
    assert result.inserted == 3
    assert result.duplicates == 0


async def test_duplicates_inside_a_single_response_are_collapsed(
    database: Database, settings: Settings
) -> None:
    result = await ingest(
        database,
        settings,
        [story(url="https://example.test/one"), story(url="https://example.test/one")],
    )
    assert (result.inserted, result.duplicates) == (1, 1)


async def test_an_old_story_with_the_same_headline_is_not_treated_as_a_duplicate(
    database: Database, settings: Settings
) -> None:
    """Outside the clustering window, reused wording is a different story."""
    await ingest(
        database,
        settings,
        [story(url="https://example.test/old", published_at=PUBLISHED - timedelta(days=400))],
    )
    result = await ingest(
        database, settings, [story(url="https://example.test/new", source_name="Other Wire")]
    )
    assert result.inserted == 1


# --- failures ---------------------------------------------------------------


async def test_unusable_stories_are_counted_and_explained_not_dropped_silently(
    database: Database, settings: Settings
) -> None:
    result = await ingest(
        database,
        settings,
        [
            story(),
            story(title="[Removed]", url="https://example.test/removed"),
            story(title="No link", url=None),
        ],
    )

    assert (result.inserted, result.failed) == (1, 2)
    reasons = {rejection.reason for rejection in result.rejections}
    assert reasons == {"missing_or_placeholder_title", "missing_or_invalid_url"}


async def test_a_partial_batch_still_persists_the_good_rows(
    database: Database, settings: Settings
) -> None:
    result = await ingest(
        database,
        settings,
        [
            story(title="Good one", url="https://example.test/1"),
            story(title="", url="https://example.test/2"),
            story(title="Good two", url="https://example.test/3"),
        ],
    )
    assert result.inserted == 2
    assert result.failed == 1
    assert len(await stored_items(database)) == 2


async def test_an_empty_response_is_a_clean_no_op(
    database: Database, settings: Settings
) -> None:
    result = await ingest(database, settings, [])
    assert (result.fetched, result.inserted, result.failed) == (0, 0, 0)
    assert await stored_items(database) == []


async def test_a_source_failure_surfaces_and_persists_nothing(
    database: Database, settings: Settings
) -> None:
    source = FakeNewsSource()
    source.queue_failure(NewsSourceUnavailableError("provider down"))

    async with database.session_factory() as session:
        with pytest.raises(NewsSourceUnavailableError):
            await NewsIngestionService(session, settings, source).ingest(FetchQuery())
        await session.rollback()

    assert await stored_items(database) == []


async def test_an_unconfigured_source_fails_before_fetching(
    database: Database, settings: Settings
) -> None:
    source = FakeNewsSource(configured=False)
    source.queue_failure(NewsSourceNotConfiguredError("no key"))

    async with database.session_factory() as session:
        with pytest.raises(NewsSourceNotConfiguredError) as caught:
            await NewsIngestionService(session, settings, source).ingest(FetchQuery())

    assert caught.value.retryable is False


async def test_missing_publication_times_are_recorded_as_substituted(
    database: Database, settings: Settings
) -> None:
    await ingest(database, settings, [story(published_at=None)])
    items = await stored_items(database)
    assert items[0].raw["_normalization"]["published_at_missing"] is True
    assert items[0].published_at is not None


async def test_foreign_keys_link_items_to_their_source(
    database: Database, settings: Settings
) -> None:
    await ingest(database, settings, [story()])
    async with database.session_factory() as session:
        item = (await session.execute(select(NewsItem))).scalar_one()
        source = await session.get(Source, item.source_id)
    assert source is not None
    assert source.name == "Example Wire"
