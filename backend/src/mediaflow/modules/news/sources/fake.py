"""Deterministic in-memory news source.

Every normal test runs against this. No key, no socket, same output every
run. Also selectable in production via ``NEWS_PROVIDER=fake`` to exercise the
whole ingestion path offline.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from mediaflow.db.models.enums import SourceKind
from mediaflow.modules.news.types import FetchQuery, RawStory

SOURCE_NAME = "fake"

#: Fixed instant so fixtures never depend on the wall clock.
_EPOCH = datetime(2026, 8, 19, 9, 0, tzinfo=UTC)


def sample_stories(count: int = 3) -> list[RawStory]:
    """A small, well-formed batch."""
    return [
        RawStory(
            external_id=f"https://example.test/story-{index}",
            title=f"Regulator opens inquiry number {index}",
            summary=f"A formal inquiry has been opened into matter {index}.",
            content=f"Full text for story {index}.",
            author="Staff Reporter",
            source_name="Example Wire",
            url=f"https://example.test/story-{index}?utm_source=feed",
            image_url=f"https://example.test/img-{index}.jpg",
            published_at=_EPOCH - timedelta(hours=index),
            raw={"provider": "fake", "index": index},
        )
        for index in range(1, count + 1)
    ]


@dataclass
class FakeNewsSource:
    """A scriptable news source.

    ``batches`` are returned in order, one per fetch, falling back to
    ``stories`` once exhausted. ``fail_with`` raises instead, so provider
    failures are as testable as successes.
    """

    stories: list[RawStory] = field(default_factory=lambda: sample_stories())
    batches: deque[list[RawStory]] = field(default_factory=deque)
    fail_with: deque[Exception] = field(default_factory=deque)
    configured: bool = True
    #: Every query received, in order, for assertions.
    calls: list[FetchQuery] = field(default_factory=list)

    @property
    def name(self) -> str:
        return SOURCE_NAME

    @property
    def kind(self) -> SourceKind:
        return SourceKind.MANUAL

    def is_configured(self) -> bool:
        return self.configured

    def queue_batch(self, stories: list[RawStory]) -> None:
        self.batches.append(stories)

    def queue_failure(self, error: Exception, *, times: int = 1) -> None:
        for _ in range(times):
            self.fail_with.append(error)

    async def fetch(self, query: FetchQuery) -> list[RawStory]:
        self.calls.append(query)
        if self.fail_with:
            raise self.fail_with.popleft()
        stories = self.batches.popleft() if self.batches else list(self.stories)
        return stories[: query.page_size]

    async def close(self) -> None:
        return None
