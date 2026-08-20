"""Migrations must be safe to run repeatedly."""

from __future__ import annotations

import asyncio

from alembic import command
from sqlalchemy import inspect

from mediaflow.core.config import Settings
from mediaflow.db.migrate import alembic_config
from mediaflow.db.session import Database

EXPECTED_TABLES = {
    "sources",
    "news_items",
    "opportunities",
    "packages",
    "artifacts",
    "artifact_versions",
    "jobs",
    "ai_runs",
}

# Deliberately cut from the architecture; they must not reappear.
FORBIDDEN_TABLES = {"stories", "story_features", "scoring_profiles", "predictions", "publications"}


async def test_upgrade_head_is_idempotent_and_creates_the_eight_tables(
    settings: Settings,
) -> None:
    config = alembic_config()
    config.set_main_option("sqlalchemy.url", settings.database_url)

    def upgrade() -> None:
        command.upgrade(config, "head")

    # Run twice: the API applies migrations on every boot.
    await asyncio.to_thread(upgrade)
    await asyncio.to_thread(upgrade)

    database = Database.from_settings(settings)
    try:
        async with database.engine.connect() as connection:
            tables = await connection.run_sync(lambda sync: set(inspect(sync).get_table_names()))
    finally:
        await database.dispose()

    assert tables >= EXPECTED_TABLES
    assert not tables & FORBIDDEN_TABLES
