"""News ingestion, normalisation, deduplication and persistence.

Deterministic end to end: no AI runs during ingestion.
"""

from mediaflow.modules.news.registry import build_news_source
from mediaflow.modules.news.repository import NewsRepository
from mediaflow.modules.news.service import NewsIngestionService
from mediaflow.modules.news.types import FetchQuery, IngestionResult, RawStory

__all__ = [
    "FetchQuery",
    "IngestionResult",
    "NewsIngestionService",
    "NewsRepository",
    "RawStory",
    "build_news_source",
]
