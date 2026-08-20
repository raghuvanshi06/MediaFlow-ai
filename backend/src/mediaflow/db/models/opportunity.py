"""Scored content opportunities.

Every value on this table is produced by the deterministic scoring engine.
No LLM writes a number here — see docs/architecture.md section 2.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, Float, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mediaflow.db.base import Base, IDMixin, TimestampMixin
from mediaflow.db.models.enums import CompetitionVerdict, OpportunityStatus, enum_column
from mediaflow.db.types import ULIDType, UTCDateTime

if TYPE_CHECKING:
    from mediaflow.db.models.news_item import NewsItem
    from mediaflow.db.models.package import Package


class Opportunity(IDMixin, TimestampMixin, Base):
    __tablename__ = "opportunities"
    __table_args__ = (
        # One authoritative row per news item.
        UniqueConstraint("news_item_id", name="uq_opportunities_news_item"),
        Index("ix_opportunities_ranking", "opportunity_score", "computed_at"),
        Index("ix_opportunities_status", "status"),
    )

    news_item_id: Mapped[str] = mapped_column(
        ULIDType, ForeignKey("news_items.id", ondelete="CASCADE"), nullable=False
    )
    #: Which weighting produced this score, so any score can be reproduced.
    profile_version: Mapped[str] = mapped_column(String(64), nullable=False)

    opportunity_score: Mapped[float] = mapped_column(Float, nullable=False)
    subscriber_score: Mapped[float] = mapped_column(Float, nullable=False)
    urgency: Mapped[float] = mapped_column(Float, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    competition: Mapped[float] = mapped_column(Float, nullable=False)
    competition_verdict: Mapped[CompetitionVerdict] = mapped_column(
        enum_column(CompetitionVerdict), nullable=False
    )
    viral_probability: Mapped[float] = mapped_column(Float, nullable=False)

    # Estimates carry a band, never a bare point value. See docs/architecture.md
    # "Honesty about predictions".
    predicted_views_p10: Mapped[int] = mapped_column(Integer, nullable=False)
    predicted_views_p50: Mapped[int] = mapped_column(Integer, nullable=False)
    predicted_views_p90: Mapped[int] = mapped_column(Integer, nullable=False)
    # Every estimate carries a band. The p50 columns keep their original
    # names so nothing that already reads them breaks.
    predicted_subscribers_p10: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False
    )
    predicted_subscribers: Mapped[int] = mapped_column(Integer, nullable=False)
    predicted_subscribers_p90: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False
    )
    predicted_ctr_p10: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    predicted_ctr: Mapped[float] = mapped_column(Float, nullable=False)
    predicted_ctr_p90: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    predicted_watch_time_p10: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False
    )
    predicted_watch_time_sec: Mapped[int] = mapped_column(Integer, nullable=False)
    predicted_watch_time_p90: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False
    )

    upload_window_start: Mapped[datetime | None] = mapped_column(UTCDateTime)
    upload_window_end: Mapped[datetime | None] = mapped_column(UTCDateTime)

    #: Humanised contributing factors, ordered by absolute contribution.
    reasons: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    #: Frozen AI-extracted feature snapshot the score was computed from.
    features: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    status: Mapped[OpportunityStatus] = mapped_column(
        enum_column(OpportunityStatus), default=OpportunityStatus.NEW, nullable=False
    )
    computed_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    news_item: Mapped[NewsItem] = relationship(back_populates="opportunities")
    packages: Mapped[list[Package]] = relationship(back_populates="opportunity")
