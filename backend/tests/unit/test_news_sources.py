"""Source adapters: NewsAPI against a mocked transport, and the fake source.

Nothing here opens a socket or needs NEWS_API_KEY.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from mediaflow.core.config import Settings
from mediaflow.core.errors import (
    NewsInvalidResponseError,
    NewsSourceNotConfiguredError,
    NewsSourceUnavailableError,
)
from mediaflow.db.models.enums import SourceKind
from mediaflow.modules.news.registry import build_news_source
from mediaflow.modules.news.sources.fake import FakeNewsSource, sample_stories
from mediaflow.modules.news.sources.newsapi import NewsAPIAdapter
from mediaflow.modules.news.types import FetchQuery

API_KEY = "test-news-key-never-real"

ARTICLE: dict[str, Any] = {
    "source": {"id": "example-wire", "name": "Example Wire"},
    "author": "Staff Reporter",
    "title": "Regulator opens inquiry",
    "description": "A formal inquiry has been opened.",
    "url": "https://example.test/story",
    "urlToImage": "https://example.test/img.jpg",
    "publishedAt": "2026-08-19T09:00:00Z",
    "content": "Full text.",
}


def settings(**overrides: Any) -> Settings:
    return Settings(news_api_key=API_KEY, news_provider="newsapi", **overrides)


def adapter_with(handler: Any, **setting_overrides: Any) -> NewsAPIAdapter:
    """Wire the adapter to a mock transport. No network is reachable."""
    config = settings(**setting_overrides)
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url=config.news_api_base_url,
    )
    return NewsAPIAdapter(config, client=client)


def ok_response(articles: list[dict[str, Any]] | None = None) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "status": "ok",
                "totalResults": len(articles or [ARTICLE]),
                "articles": articles if articles is not None else [ARTICLE],
            },
        )

    return handler


# --- success ----------------------------------------------------------------


async def test_a_successful_response_maps_to_raw_stories() -> None:
    adapter = adapter_with(ok_response())
    stories = await adapter.fetch(FetchQuery())

    assert len(stories) == 1
    story = stories[0]
    assert story.title == "Regulator opens inquiry"
    assert story.source_name == "Example Wire"
    assert story.url == "https://example.test/story"
    assert story.image_url == "https://example.test/img.jpg"
    assert story.published_at is not None
    # NewsAPI has no article id, so the URL is the stable identity.
    assert story.external_id == "https://example.test/story"
    assert story.raw["title"] == ARTICLE["title"]
    await adapter.close()


async def test_the_key_is_sent_as_a_header_never_in_the_url() -> None:
    """A logged URL must never carry the credential."""
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        return httpx.Response(200, json={"status": "ok", "articles": []})

    adapter = adapter_with(handler)
    await adapter.fetch(FetchQuery())

    assert API_KEY not in captured["url"]
    assert captured["headers"]["x-api-key"] == API_KEY
    await adapter.close()


async def test_a_search_query_uses_everything_and_a_plain_fetch_uses_top_headlines() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(200, json={"status": "ok", "articles": []})

    adapter = adapter_with(handler)
    await adapter.fetch(FetchQuery(query="chip exports"))
    await adapter.fetch(FetchQuery(country="gb"))

    assert seen[0].endswith("/everything")
    assert seen[1].endswith("/top-headlines")
    await adapter.close()


async def test_page_size_is_capped_by_configuration() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["page_size"] = request.url.params.get("pageSize")
        return httpx.Response(200, json={"status": "ok", "articles": []})

    adapter = adapter_with(handler, news_max_items_per_source=10)
    await adapter.fetch(FetchQuery(page_size=100))

    assert captured["page_size"] == "10"
    await adapter.close()


# --- failures ---------------------------------------------------------------


async def test_a_missing_key_fails_before_any_request_is_made() -> None:
    adapter = NewsAPIAdapter(Settings(news_api_key="", news_provider="newsapi"))
    with pytest.raises(NewsSourceNotConfiguredError, match="NEWS_API_KEY"):
        await adapter.fetch(FetchQuery())


async def test_a_timeout_is_reported_as_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow", request=request)

    with pytest.raises(NewsSourceUnavailableError, match="timed out"):
        await adapter_with(handler).fetch(FetchQuery())


async def test_a_transport_error_is_reported_as_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(NewsSourceUnavailableError, match="could not be reached"):
        await adapter_with(handler).fetch(FetchQuery())


@pytest.mark.parametrize("status", [401, 403])
async def test_credential_rejection_is_a_configuration_error(status: int) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"message": "Your API key is invalid."})

    with pytest.raises(NewsSourceNotConfiguredError) as caught:
        await adapter_with(handler).fetch(FetchQuery())
    assert caught.value.retryable is False


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_provider_side_failures_are_retryable(status: int) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"message": "try later"})

    with pytest.raises(NewsSourceUnavailableError) as caught:
        await adapter_with(handler).fetch(FetchQuery())
    assert caught.value.retryable is True


async def test_a_client_error_is_reported_as_an_invalid_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"message": "sources param is invalid"})

    with pytest.raises(NewsInvalidResponseError):
        await adapter_with(handler).fetch(FetchQuery())


async def test_a_non_json_body_is_reported_not_swallowed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>not json</html>")

    with pytest.raises(NewsInvalidResponseError, match="non-JSON"):
        await adapter_with(handler).fetch(FetchQuery())


@pytest.mark.parametrize(
    "body",
    [
        {"status": "error", "message": "rateLimited"},
        {"status": "ok"},
        {"status": "ok", "articles": "not-a-list"},
        [1, 2, 3],
    ],
)
async def test_malformed_payload_shapes_are_rejected(body: Any) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=body)

    with pytest.raises(NewsInvalidResponseError):
        await adapter_with(handler).fetch(FetchQuery())


async def test_one_malformed_article_does_not_lose_the_rest_of_the_batch() -> None:
    adapter = adapter_with(ok_response(["not-an-object", ARTICLE]))
    stories = await adapter.fetch(FetchQuery())
    assert len(stories) == 1
    await adapter.close()


async def test_an_unparsable_timestamp_keeps_the_story() -> None:
    adapter = adapter_with(ok_response([{**ARTICLE, "publishedAt": "yesterday"}]))
    stories = await adapter.fetch(FetchQuery())
    assert stories[0].published_at is None  # normalisation records the substitution
    await adapter.close()


async def test_no_error_message_ever_echoes_the_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"message": f"key {API_KEY} is invalid"})

    with pytest.raises(NewsSourceNotConfiguredError) as caught:
        await adapter_with(handler).fetch(FetchQuery())
    # The adapter writes its own message rather than relaying the provider's.
    assert API_KEY not in str(caught.value)
    assert API_KEY not in str(caught.value.details)


# --- fake source and selection ----------------------------------------------


async def test_the_fake_source_is_deterministic_and_offline() -> None:
    source = FakeNewsSource()
    first = await source.fetch(FetchQuery())
    second = await source.fetch(FetchQuery())
    assert [s.title for s in first] == [s.title for s in second]
    assert source.kind is SourceKind.MANUAL


async def test_the_fake_source_can_script_batches_and_failures() -> None:
    source = FakeNewsSource()
    source.queue_failure(NewsSourceUnavailableError("down"))
    source.queue_batch(sample_stories(2))

    with pytest.raises(NewsSourceUnavailableError):
        await source.fetch(FetchQuery())
    assert len(await source.fetch(FetchQuery())) == 2


async def test_the_fake_source_respects_page_size() -> None:
    source = FakeNewsSource(stories=sample_stories(5))
    assert len(await source.fetch(FetchQuery(page_size=2))) == 2


def test_configuration_selects_the_source() -> None:
    assert isinstance(build_news_source(Settings(news_provider="fake")), FakeNewsSource)
    assert isinstance(
        build_news_source(Settings(news_provider="newsapi", news_api_key="k")),
        NewsAPIAdapter,
    )


def test_newsapi_is_built_without_a_key_so_the_application_still_boots() -> None:
    source = build_news_source(Settings(news_provider="newsapi", news_api_key=""))
    assert isinstance(source, NewsAPIAdapter)
    assert source.is_configured() is False
