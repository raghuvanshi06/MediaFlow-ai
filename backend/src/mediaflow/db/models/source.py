"""Configured news feeds."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Float, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mediaflow.db.base import Base, IDMixin, TimestampMixin
from mediaflow.db.models.enums import SourceKind, SourceStatus, enum_column
from mediaflow.db.types import UTCDateTime

if TYPE_CHECKING:
    from mediaflow.db.models.news_item import NewsItem


class Source(IDMixin, TimestampMixin, Base):
    __tablename__ = "sources"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[SourceKind] = mapped_column(enum_column(SourceKind), nullable=False)
    url: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(64), index=True)

    #: Trust multiplier consumed by the deterministic scoring engine.
    weight: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    last_fetched_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_status: Mapped[SourceStatus | None] = mapped_column(enum_column(SourceStatus))
    last_error: Mapped[str | None] = mapped_column(Text)

    news_items: Mapped[list[NewsItem]] = relationship(
        back_populates="source", cascade="all, delete-orphan"
    )
