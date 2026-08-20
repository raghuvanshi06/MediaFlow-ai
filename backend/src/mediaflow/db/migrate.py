"""Schema initialisation.

``alembic upgrade head`` is idempotent, so this is safe to run on every boot.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from alembic import command
from alembic.config import Config

from mediaflow.core.logging import get_logger

logger = get_logger(__name__)

# backend/src/mediaflow/db/migrate.py -> backend/
BACKEND_ROOT = Path(__file__).resolve().parents[3]
ALEMBIC_INI = BACKEND_ROOT / "alembic.ini"


def alembic_config() -> Config:
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    return config


def upgrade_to_head() -> None:
    """Apply outstanding migrations. Synchronous; see ``run_migrations``."""
    command.upgrade(alembic_config(), "head")


async def run_migrations() -> None:
    """Apply migrations from async code.

    Alembic's env.py opens its own event loop, so it must not run on the one
    already driving the application. A worker thread keeps the two separate.
    """
    logger.info("db.migrations.start")
    await asyncio.to_thread(upgrade_to_head)
    logger.info("db.migrations.complete")
