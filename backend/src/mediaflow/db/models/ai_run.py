"""Audit ledger: one row per model call attempt.

Cost per package, failure rate per prompt version and p95 latency per agent
are all plain SQL over this table.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from mediaflow.core.clock import utcnow
from mediaflow.db.base import Base, IDMixin
from mediaflow.db.models.enums import AIRunStatus, enum_column
from mediaflow.db.types import UTCDateTime


class AIRun(IDMixin, Base):
    __tablename__ = "ai_runs"
    __table_args__ = (
        Index("ix_ai_runs_created_at", "created_at"),
        Index("ix_ai_runs_agent_status", "agent_name", "status"),
    )

    agent_name: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    model_role: Mapped[str] = mapped_column(String(32), nullable=False)
    #: Makes an output change traceable to the prompt change that caused it.
    prompt_hash: Mapped[str | None] = mapped_column(String(64))

    request_payload: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    #: Written BEFORE parsing is attempted, so malformed output stays inspectable.
    response_raw: Mapped[str | None] = mapped_column(Text)
    response_parsed: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    status: Mapped[AIRunStatus] = mapped_column(enum_column(AIRunStatus), nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    repair_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)

    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)

    job_id: Mapped[str | None] = mapped_column(String(26))
    correlation_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
