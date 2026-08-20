"""News endpoints: listing, filtering, retrieval and ingestion."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient

from mediaflow.core.errors import NewsSourceNotConfiguredError, NewsSourceUnavailableError
from mediaflow.modules.news.sources.fake import FakeNewsSource
from mediaflow.modules.news.types import RawStory

NOW = datetime(2026, 8, 19, 9, 0, tzinfo=UTC)


def story(title: str, url: str, *, source_name: str = "Example Wire", hours_ago: int = 0):
    return RawStory(
        external_id=url,
        title=title,
        summary=f"Summary for {title}.",
        url=url,
        source_name=source_name,
        image_url="https://example.test/img.jpg",
        published_at=NOW - timedelta(hours=hours_ago),
    )


async def seed(client: AsyncClient, news_source: FakeNewsSource, stories: list[RawStory]):
    news_source.queue_batch(stories)
    response = await client.post("/api/v1/news/ingest", json={"page_size": 50})
    assert response.status_code == 200, response.text
    return response.json()


# --- ingestion --------------------------------------------------------------


async def test_ingest_returns_statistics(
    client: AsyncClient, news_source: FakeNewsSource
) -> None:
    body = await seed(
        client,
        news_source,
        [story("Story one", "https://example.test/1"), story("Story two", "https://example.test/2")],
    )

    assert body["fetched"] == 2
    assert body["normalized"] == 2
    assert body["inserted"] == 2
    assert body["duplicates"] == 0
    assert body["failed"] == 0
    assert body["duration_ms"] >= 0


async def test_reingesting_reports_duplicates_rather_than_inserting(
    client: AsyncClient, news_source: FakeNewsSource
) -> None:
    stories = [story("Story one", "https://example.test/1")]
    await seed(client, news_source, stories)
    body = await seed(client, news_source, stories)

    assert body["inserted"] == 0
    assert body["duplicates"] == 1


async def test_ingest_accepts_bounded_parameters(
    client: AsyncClient, news_source: FakeNewsSource
) -> None:
    news_source.queue_batch([story("One", "https://example.test/1")])
    response = await client.post(
        "/api/v1/news/ingest",
        json={"query": "chip exports", "language": "en", "page_size": 10},
    )
    assert response.status_code == 200
    assert news_source.calls[-1].query == "chip exports"
    assert news_source.calls[-1].page_size == 10


@pytest.mark.parametrize(
    "payload",
    [
        {"page_size": 0},
        {"page_size": 500},
        {"country": "usa"},
        {"query": "x" * 500},
        {"unknown_field": 1},
    ],
)
async def test_invalid_ingest_parameters_are_rejected(
    client: AsyncClient, payload: dict[str, object]
) -> None:
    response = await client.post("/api/v1/news/ingest", json=payload)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


async def test_a_missing_credential_returns_a_clear_configuration_error(
    client: AsyncClient, news_source: FakeNewsSource
) -> None:
    news_source.queue_failure(
        NewsSourceNotConfiguredError("NEWS_API_KEY is not configured.")
    )
    response = await client.post("/api/v1/news/ingest", json={})

    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "NEWS_SOURCE_NOT_CONFIGURED"
    assert error["retryable"] is False
    assert "NEWS_API_KEY" in error["message"]


async def test_a_provider_outage_returns_a_retryable_error(
    client: AsyncClient, news_source: FakeNewsSource
) -> None:
    news_source.queue_failure(NewsSourceUnavailableError("NewsAPI is unavailable (503)."))
    response = await client.post("/api/v1/news/ingest", json={})

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "NEWS_SOURCE_UNAVAILABLE"
    assert response.json()["error"]["retryable"] is True
    assert "Traceback" not in response.text


# --- listing ----------------------------------------------------------------


async def test_news_is_listed_newest_first(
    client: AsyncClient, news_source: FakeNewsSource
) -> None:
    await seed(
        client,
        news_source,
        [
            story("Oldest", "https://example.test/1", hours_ago=10),
            story("Newest", "https://example.test/2", hours_ago=0),
            story("Middle", "https://example.test/3", hours_ago=5),
        ],
    )

    body = (await client.get("/api/v1/news")).json()
    assert [item["title"] for item in body["items"]] == ["Newest", "Middle", "Oldest"]
    assert body["total"] == 3


async def test_the_response_exposes_useful_fields_and_no_internals(
    client: AsyncClient, news_source: FakeNewsSource
) -> None:
    await seed(client, news_source, [story("Story one", "https://example.test/1")])
    item = (await client.get("/api/v1/news")).json()["items"][0]

    assert set(item) == {
        "id",
        "title",
        "summary",
        "source",
        "source_url",
        "published_at",
        "image_url",
        "author",
        "category",
        "language",
        "status",
        "source_count",
        "mention_count",
        "created_at",
    }
    assert item["source"] == "Example Wire"
    assert item["status"] == "active"
    # Internal deduplication columns stay internal.
    assert "url_hash" not in item
    assert "title_fingerprint" not in item
    assert "raw" not in item


async def test_pagination_is_bounded_and_reported(
    client: AsyncClient, news_source: FakeNewsSource
) -> None:
    await seed(
        client,
        news_source,
        [story(f"Story {i}", f"https://example.test/{i}", hours_ago=i) for i in range(5)],
    )

    page = (await client.get("/api/v1/news?limit=2&offset=2")).json()
    assert len(page["items"]) == 2
    assert page["total"] == 5
    assert page["limit"] == 2
    assert page["offset"] == 2

    assert (await client.get("/api/v1/news?limit=500")).status_code == 400
    assert (await client.get("/api/v1/news?offset=-1")).status_code == 400


async def test_search_filters_on_title_and_summary(
    client: AsyncClient, news_source: FakeNewsSource
) -> None:
    await seed(
        client,
        news_source,
        [
            story("Regulator opens inquiry", "https://example.test/1"),
            story("Steel tariffs raised", "https://example.test/2"),
        ],
    )

    body = (await client.get("/api/v1/news?search=tariffs")).json()
    assert [item["title"] for item in body["items"]] == ["Steel tariffs raised"]
    assert (await client.get("/api/v1/news?search=nothing-matches")).json()["total"] == 0


async def test_filtering_by_source_and_date_window(
    client: AsyncClient, news_source: FakeNewsSource
) -> None:
    await seed(
        client,
        news_source,
        [
            story("From wire A", "https://a.test/1", source_name="Wire A", hours_ago=1),
            story("From wire B", "https://b.test/1", source_name="Wire B", hours_ago=20),
        ],
    )

    by_source = (await client.get("/api/v1/news?source=Wire%20A")).json()
    assert [item["title"] for item in by_source["items"]] == ["From wire A"]

    cutoff = (NOW - timedelta(hours=5)).isoformat()
    recent = (
        await client.get("/api/v1/news", params={"published_after": cutoff})
    ).json()
    assert [item["title"] for item in recent["items"]] == ["From wire A"]


# --- single item ------------------------------------------------------------


async def test_a_single_item_can_be_fetched(
    client: AsyncClient, news_source: FakeNewsSource
) -> None:
    await seed(client, news_source, [story("Story one", "https://example.test/1")])
    listed = (await client.get("/api/v1/news")).json()["items"][0]

    item = (await client.get(f"/api/v1/news/{listed['id']}")).json()
    assert item["id"] == listed["id"]
    assert item["title"] == "Story one"


async def test_an_unknown_item_returns_the_structured_envelope(client: AsyncClient) -> None:
    response = await client.get("/api/v1/news/01MISSING000000000000000000")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


# --- sources ----------------------------------------------------------------


async def test_sources_are_listed_after_ingestion(
    client: AsyncClient, news_source: FakeNewsSource
) -> None:
    await seed(
        client,
        news_source,
        [
            story("From wire A", "https://a.test/1", source_name="Wire A"),
            story("From wire B", "https://b.test/1", source_name="Wire B"),
        ],
    )

    body = (await client.get("/api/v1/sources")).json()
    assert {item["name"] for item in body["items"]} == {"Wire A", "Wire B"}
    assert all(item["last_status"] == "ok" for item in body["items"])


async def test_no_endpoint_exposes_provider_credentials(
    client: AsyncClient, news_source: FakeNewsSource
) -> None:
    await seed(client, news_source, [story("Story one", "https://example.test/1")])

    for path in ("/api/v1/news", "/api/v1/sources", "/api/v1/system/config"):
        text = (await client.get(path)).text
        assert "news_api_key" not in text or "***set***" in text
        assert "X-Api-Key" not in text
