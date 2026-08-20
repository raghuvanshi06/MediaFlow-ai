"""Engine and session lifecycle.

The engine is owned by the application, not by a module-level global, so
tests can build an isolated database without process-wide side effects.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from mediaflow.core.config import Settings


def _apply_sqlite_pragmas(dbapi_connection: Any, _record: Any) -> None:
    """WAL, enforced foreign keys, and a busy timeout.

    WAL is what allows the API to read while the worker writes. Foreign keys
    are off by default in SQLite, which would silently void every ON DELETE
    rule declared in the models.

    Only attached for SQLite URLs, and the aiosqlite driver exposes a
    synchronous cursor here, so no driver check is needed.
    """
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA synchronous=NORMAL")
    finally:
        cursor.close()


def create_engine(settings: Settings) -> AsyncEngine:
    engine = create_async_engine(
        settings.database_url,
        echo=settings.db_echo,
        pool_pre_ping=True,
        future=True,
    )
    if settings.database_url.startswith("sqlite"):
        event.listen(engine.sync_engine, "connect", _apply_sqlite_pragmas)
    return engine


@dataclass(slots=True)
class Database:
    """Owns the engine and session factory for one application instance."""

    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]

    @classmethod
    def from_settings(cls, settings: Settings) -> Database:
        engine = create_engine(settings)
        return cls(
            engine=engine,
            session_factory=async_sessionmaker(
                engine, expire_on_commit=False, autoflush=False
            ),
        )

    async def session(self) -> AsyncIterator[AsyncSession]:
        """Yield a request-scoped session as a unit of work.

        Commits when the request completes cleanly and rolls back on any
        error, so a handler never has to remember to commit and a failed
        request never leaves a partial write behind.
        """
        async with self.session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    async def check(self) -> bool:
        """Verify the database actually answers. Used by /system/status."""
        async with self.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        return True

    async def dispose(self) -> None:
        await self.engine.dispose()
