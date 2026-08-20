"""NewsAPI adapter.

The only module that knows NewsAPI exists. The key is sent as a header rather
than a query parameter so it cannot end up in a logged URL, and no error path
echoes it back.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx

from mediaflow.core.config import Settings
from mediaflow.core.errors import (
    NewsInvalidResponseError,
    NewsSourceNotConfiguredError,
    NewsSourceUnavailableError,
)
from mediaflow.core.logging import get_logger
from mediaflow.db.models.enums import SourceKind
from mediaflow.modules.news.types import FetchQuery, RawStory

logger = get_logger(__name__)

SOURCE_NAME = "newsapi"

#: NewsAPI rejects country and category on /everything, and rejects a free
#: query with no other filter on /top-headlines. Endpoint choice follows the
#: query rather than being fixed.
_TOP_HEADLINES = "top-headlines"
_EVERYTHING = "everything"

_RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})


class NewsAPIAdapter:
    """Fetches from NewsAPI over async HTTP with a bounded timeout."""

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings
        self._client = client
        self._owns_client = client is None

    @property
    def name(self) -> str:
        return SOURCE_NAME

    @property
    def kind(self) -> SourceKind:
        return SourceKind.NEWSAPI

    def is_configured(self) -> bool:
        return bool(self._settings.news_api_key.get_secret_value())

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self._settings.news_api_base_url.rstrip("/"),
                timeout=httpx.Timeout(self._settings.news_fetch_timeout_s),
            )
        return self._client

    def _build_request(self, query: FetchQuery) -> tuple[str, dict[str, Any]]:
        page_size = min(query.page_size, self._settings.news_max_items_per_source)
        if query.query:
            # A search term goes to /everything, which supports language but
            # not country or category.
            params: dict[str, Any] = {
                "q": query.query,
                "language": query.language or self._settings.news_default_language,
                "sortBy": "publishedAt",
                "pageSize": page_size,
            }
            return _EVERYTHING, params

        params = {
            "country": query.country or self._settings.news_default_country,
            "pageSize": page_size,
        }
        if query.category:
            params["category"] = query.category
        return _TOP_HEADLINES, params

    async def fetch(self, query: FetchQuery) -> list[RawStory]:
        if not self.is_configured():
            raise NewsSourceNotConfiguredError(
                "NEWS_API_KEY is not configured. Set it in the backend .env to "
                "ingest news, or set NEWS_PROVIDER=fake to run offline."
            )

        endpoint, params = self._build_request(query)
        try:
            response = await self._get_client().get(
                f"/{endpoint}",
                params=params,
                # Header, not a query parameter: a logged URL must never
                # carry the credential.
                headers={"X-Api-Key": self._settings.news_api_key.get_secret_value()},
            )
        except httpx.TimeoutException as error:
            raise NewsSourceUnavailableError(
                f"NewsAPI timed out after {self._settings.news_fetch_timeout_s}s."
            ) from error
        except httpx.HTTPError as error:
            # Chained, so the transport detail stays in the logs while the
            # caller only ever sees the typed error.
            raise NewsSourceUnavailableError("NewsAPI could not be reached.") from error

        self._guard_status(response)
        return self._parse(response)

    def _guard_status(self, response: httpx.Response) -> None:
        if response.is_success:
            return

        status = response.status_code
        # NewsAPI puts a human-readable reason in the body; it is safe to
        # surface because it never contains the key we sent in a header.
        detail = self._safe_detail(response)
        logger.warning("news.newsapi.error_status", status=status, detail=detail)

        if status in (401, 403):
            raise NewsSourceNotConfiguredError(
                "NewsAPI rejected the API key. Check NEWS_API_KEY in the backend .env.",
                details={"provider_status": status},
            )
        if status in _RETRYABLE_STATUSES:
            raise NewsSourceUnavailableError(
                f"NewsAPI is unavailable ({status}).", details={"provider_status": status}
            )
        raise NewsInvalidResponseError(
            f"NewsAPI rejected the request ({status}): {detail}",
            details={"provider_status": status},
        )

    @staticmethod
    def _safe_detail(response: httpx.Response) -> str:
        try:
            body = response.json()
        except ValueError:
            return response.reason_phrase or "unknown error"
        if isinstance(body, dict):
            return str(body.get("message") or body.get("code") or "unknown error")[:300]
        return "unknown error"

    def _parse(self, response: httpx.Response) -> list[RawStory]:
        try:
            body = response.json()
        except ValueError as error:
            raise NewsInvalidResponseError("NewsAPI returned a non-JSON body.") from error

        if not isinstance(body, dict):
            raise NewsInvalidResponseError("NewsAPI returned an unexpected payload shape.")
        if body.get("status") == "error":
            raise NewsInvalidResponseError(
                f"NewsAPI reported an error: {str(body.get('message', 'unknown'))[:300]}"
            )

        articles = body.get("articles")
        if not isinstance(articles, list):
            raise NewsInvalidResponseError("NewsAPI response contained no article list.")

        stories: list[RawStory] = []
        for article in articles:
            if not isinstance(article, dict):
                # One malformed entry does not invalidate the batch; it is
                # dropped here and shows up as a rejection downstream.
                logger.warning("news.newsapi.skipped_non_object_article")
                continue
            stories.append(self._to_raw_story(article))
        return stories

    def _to_raw_story(self, article: dict[str, Any]) -> RawStory:
        source = article.get("source")
        source_dict = source if isinstance(source, dict) else {}
        url = article.get("url")

        return RawStory(
            # NewsAPI has no article id, so the URL is the stable identity.
            external_id=str(url) if url else None,
            title=article.get("title"),
            summary=article.get("description"),
            content=article.get("content"),
            author=article.get("author"),
            source_name=source_dict.get("name"),
            url=str(url) if url else None,
            image_url=article.get("urlToImage"),
            published_at=self._parse_timestamp(article.get("publishedAt")),
            raw=article,
        )

    @staticmethod
    def _parse_timestamp(value: Any) -> datetime | None:
        if not isinstance(value, str):
            return None
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            # A bad timestamp is not a reason to lose the story; normalisation
            # records the substitution it makes.
            logger.warning("news.newsapi.unparsable_timestamp")
            return None

    async def close(self) -> None:
        if self._client is not None and self._owns_client:
            await self._client.aclose()
        self._client = None
