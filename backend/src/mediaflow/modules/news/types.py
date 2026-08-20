"""Provider-agnostic ingestion types.

``RawStory`` is deliberately permissive: a source returns whatever it has, and
normalisation is the single place that decides what is usable. Keeping the
tolerance here means no provider quirk leaks past the adapter layer.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from mediaflow.db.models.enums import SourceKind

#: A hard ceiling regardless of what a caller asks for.
MAX_PAGE_SIZE = 100


class FetchQuery(BaseModel):
    """What to ask a source for. Every field is bounded."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str | None = Field(default=None, max_length=200)
    country: str | None = Field(default=None, min_length=2, max_length=2)
    language: str | None = Field(default=None, min_length=2, max_length=5)
    category: str | None = Field(default=None, max_length=40)
    page_size: int = Field(default=25, ge=1, le=MAX_PAGE_SIZE)


class RawStory(BaseModel):
    """One story as a source returned it. Nothing here is trusted yet."""

    model_config = ConfigDict(extra="ignore")

    external_id: str | None = None
    title: str | None = None
    summary: str | None = None
    content: str | None = None
    author: str | None = None
    source_name: str | None = None
    url: str | None = None
    image_url: str | None = None
    published_at: datetime | None = None
    language: str | None = None
    category: str | None = None
    #: The provider payload, kept so ingestion can be reprocessed later.
    raw: dict[str, Any] = Field(default_factory=dict)


class NormalizedStory(BaseModel):
    """A story that passed normalisation and is safe to persist."""

    model_config = ConfigDict(extra="forbid")

    external_id: str | None
    title: str
    summary: str | None
    content: str | None
    author: str | None
    source_name: str
    url: str
    canonical_url: str
    url_hash: str
    title_fingerprint: str
    image_url: str | None
    published_at: datetime
    language: str
    category: str | None
    raw: dict[str, Any]


class RejectedStory(BaseModel):
    """A story normalisation refused, with the reason.

    Rejections are counted and reported rather than silently dropped.
    """

    reason: str
    title: str | None = None
    url: str | None = None


class IngestionResult(BaseModel):
    """What one ingestion run did."""

    source: str
    kind: SourceKind
    fetched: int = 0
    normalized: int = 0
    inserted: int = 0
    duplicates: int = 0
    failed: int = 0
    #: Bounded so one bad feed cannot produce an unbounded response.
    rejections: list[RejectedStory] = Field(default_factory=list, max_length=20)
    inserted_ids: list[str] = Field(default_factory=list)
    duration_ms: int = 0
