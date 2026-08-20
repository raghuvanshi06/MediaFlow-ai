"""The source abstraction.

Everything above this layer works in ``RawStory`` objects. No provider name,
URL shape or response quirk appears anywhere else in the application, so a
second provider is one new file here and nothing else.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from mediaflow.db.models.enums import SourceKind
from mediaflow.modules.news.types import FetchQuery, RawStory


@runtime_checkable
class NewsSource(Protocol):
    """Fetches a batch of stories from somewhere external."""

    @property
    def name(self) -> str:
        """Stable adapter identifier, recorded on ingestion results."""
        ...

    @property
    def kind(self) -> SourceKind:
        """How rows ingested through this adapter are classified."""
        ...

    def is_configured(self) -> bool:
        """Whether this source can actually run right now.

        Checked before fetching so a missing credential produces a clear
        configuration error instead of a failed HTTP call.
        """
        ...

    async def fetch(self, query: FetchQuery) -> list[RawStory]: ...

    async def close(self) -> None:
        """Release any transport resources."""
        ...
