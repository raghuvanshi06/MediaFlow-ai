"""Ingested articles.

Deduplication and clustering metadata live on this table rather than in a
separate story table, per docs/data-model.md.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mediaflow.core.clock import utcnow
from mediaflow.db.base import Base, IDMixin
from mediaflow.db.types import ULIDType, UTCDateTime

if TYPE_CHECKING:
    from mediaflow.db.models.opportunity import Opportunity
    from mediaflow.db.models.source import Source


class NewsItem(IDMixin, Base):
    __tablename__ = "news_items"
    __table_args__ = (
        # Deduplication guarantees, strongest first. NULL external_ids do not
        # collide, so the constraint only binds providers that supply one.
        UniqueConstraint(
            "source_id", "external_id", name="uq_news_items_source_external_id"
        ),
        UniqueConstraint("source_id", "url_hash", name="uq_news_items_source_url"),
        Index("ix_news_items_published_at", "published_at"),
        Index("ix_news_items_cluster_key", "cluster_key"),
        Index("ix_news_items_trend", "trend_score", "published_at"),
    )

    source_id: Mapped[str] = mapped_column(
        ULIDType, ForeignKey("sources.id", ondelete="CASCADE"), nullable=False
    )
    #: The provider's own identifier, when it supplies one. The strongest
    #: deduplication signal available.
    external_id: Mapped[str | None] = mapped_column(String(200))

    url: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_url: Mapped[str] = mapped_column(Text, nullable=False)
    url_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    title: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    content: Mapped[str | None] = mapped_column(Text)
    author: Mapped[str | None] = mapped_column(String(200))
    image_url: Mapped[str | None] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(8), default="en", nullable=False)
    category: Mapped[str | None] = mapped_column(String(64), index=True)

    published_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)

    #: Normalised, sorted token hash. Catches cross-source reprints.
    title_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    #: Groups near-duplicates; the cluster head carries the aggregate counts.
    cluster_key: Mapped[str | None] = mapped_column(String(64))
    mention_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    source_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    freshness_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    trend_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    #: Original provider payload, retained so ingestion can be reprocessed.
    raw: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    source: Mapped[Source] = relationship(back_populates="news_items")
    opportunities: Mapped[list[Opportunity]] = relationship(
        back_populates="news_item", cascade="all, delete-orphan"
    )
