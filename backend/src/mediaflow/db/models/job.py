"""In-process, database-backed job queue.

No Redis, no Celery. One user, one worker; the database is the queue.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Float, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from mediaflow.db.base import Base, IDMixin, TimestampMixin
from mediaflow.db.models.enums import JobStatus, JobType, enum_column
from mediaflow.db.types import UTCDateTime


class Job(IDMixin, TimestampMixin, Base):
    __tablename__ = "jobs"
    __table_args__ = (
        # The claim query.
        Index("ix_jobs_claim", "status", "scheduled_for", "priority"),
    )

    type: Mapped[JobType] = mapped_column(enum_column(JobType), nullable=False)
    status: Mapped[JobStatus] = mapped_column(
        enum_column(JobStatus), default=JobStatus.QUEUED, nullable=False
    )
    priority: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    progress: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    progress_note: Mapped[str | None] = mapped_column(Text)
    #: Mirrors the package status the frontend displays while generating.
    stage: Mapped[str | None] = mapped_column(String(64))

    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    error: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    scheduled_for: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    #: With JOB_LOCK_TIMEOUT_S, lets a crashed worker's jobs be reclaimed.
    locked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    locked_by: Mapped[str | None] = mapped_column(String(64))
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    #: Stops a double-click from spending tokens twice.
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True)
    correlation_id: Mapped[str | None] = mapped_column(String(64))
