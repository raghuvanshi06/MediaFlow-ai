"""Time access, funnelled through one function so it can be frozen in tests."""

from __future__ import annotations

from datetime import UTC, datetime


def utcnow() -> datetime:
    """Current time, always timezone-aware UTC.

    Every timestamp in the system is stored in UTC; local time is a
    presentation concern handled at the edges.
    """
    return datetime.now(UTC)
