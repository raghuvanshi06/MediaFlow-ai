"""Source selection.

Mirrors the AI provider registry: one place decides which adapter runs, and
nothing constructs an adapter directly.
"""

from __future__ import annotations

from mediaflow.core.config import Settings
from mediaflow.core.errors import ConfigurationError
from mediaflow.core.logging import get_logger
from mediaflow.modules.news.sources.base import NewsSource
from mediaflow.modules.news.sources.fake import FakeNewsSource
from mediaflow.modules.news.sources.newsapi import NewsAPIAdapter

logger = get_logger(__name__)


def build_news_source(settings: Settings) -> NewsSource:
    """Construct the configured source.

    A missing key does not stop construction: the application still boots and
    the ingestion endpoint reports the configuration problem clearly.
    """
    if settings.news_provider == "fake":
        logger.warning("news.source.fake_selected", reason="NEWS_PROVIDER=fake")
        return FakeNewsSource()

    if settings.news_provider == "newsapi":
        adapter = NewsAPIAdapter(settings)
        if not adapter.is_configured():
            logger.warning("news.source.missing_api_key", provider="newsapi")
        return adapter

    raise ConfigurationError(f"Unknown NEWS_PROVIDER: {settings.news_provider!r}")
