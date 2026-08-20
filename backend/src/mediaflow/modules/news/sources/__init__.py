"""News source adapters.

Only ``newsapi.py`` knows NewsAPI exists. Nothing above this package does.
"""

from mediaflow.modules.news.sources.base import NewsSource
from mediaflow.modules.news.sources.fake import FakeNewsSource
from mediaflow.modules.news.sources.newsapi import NewsAPIAdapter

__all__ = ["FakeNewsSource", "NewsAPIAdapter", "NewsSource"]
