"""Dependency injection.

Routers depend on these rather than reaching for module-level globals, which
is what lets tests swap in an isolated database.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from mediaflow.ai.ledger import AIRunLedger
from mediaflow.ai.provider import AIProvider
from mediaflow.core.config import Settings
from mediaflow.db.session import Database


def get_settings_dep(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_database(request: Request) -> Database:
    database: Database = request.app.state.database
    return database


async def get_session(
    database: Annotated[Database, Depends(get_database)],
) -> AsyncIterator[AsyncSession]:
    async for session in database.session():
        yield session


def get_ai_provider(request: Request) -> AIProvider:
    """The provider built once at startup.

    Agents receive it through this dependency and never construct one, so a
    test can swap in FakeProvider by overriding a single dependency.
    """
    provider: AIProvider = request.app.state.ai_provider
    return provider


async def get_ai_ledger(
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> AIRunLedger:
    return AIRunLedger(session, settings)


SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
AIProviderDep = Annotated[AIProvider, Depends(get_ai_provider)]
AILedgerDep = Annotated[AIRunLedger, Depends(get_ai_ledger)]
DatabaseDep = Annotated[Database, Depends(get_database)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]
