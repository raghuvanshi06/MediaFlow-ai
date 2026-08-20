"""Portable column types.

Nothing here is SQLite-specific, so the move to PostgreSQL described in
docs/decisions/0001-sqlite-for-v1.md remains a connection-string change.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, String, TypeDecorator
from sqlalchemy.engine import Dialect

from mediaflow.core.ids import ULID_LENGTH

ULIDType = String(ULID_LENGTH)


class UTCDateTime(TypeDecorator[datetime]):
    """A timestamp that is always timezone-aware UTC on the way in and out.

    SQLite discards timezone information, which otherwise leaks naive
    datetimes into the domain and makes comparisons silently wrong.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime rejected; all timestamps must be UTC-aware")
        return value.astimezone(UTC)

    def process_result_value(self, value: Any, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if not isinstance(value, datetime):  # pragma: no cover - defensive
            raise TypeError(f"expected datetime from database, got {type(value)!r}")
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
