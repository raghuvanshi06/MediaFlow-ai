"""Shared fixtures.

Every test runs against a throwaway SQLite file and never touches the
development database. No test in this repository calls a real AI provider.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from mediaflow.ai.providers.fake import FakeProvider
from mediaflow.core.config import Settings
from mediaflow.db.models import Base
from mediaflow.db.session import Database
from mediaflow.main import create_app
from mediaflow.modules.news.router import get_news_source
from mediaflow.modules.news.sources.fake import FakeNewsSource


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Isolated settings: temp database, fake provider, no secrets required."""
    return Settings(
        app_env="development",
        log_level="WARNING",
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'test.db').as_posix()}",
        ai_provider="fake",
        news_provider="fake",
        news_api_key="",
    )


@pytest.fixture
async def database(settings: Settings) -> AsyncIterator[Database]:
    """Schema built from the models directly.

    Migrations are exercised separately; unit tests should not pay Alembic's
    cost on every run.
    """
    db = Database.from_settings(settings)
    async with db.engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    yield db
    await db.dispose()


@pytest.fixture
def ai_provider(settings: Settings) -> FakeProvider:
    """The provider every test uses. Never reaches the network."""
    return FakeProvider(settings=settings)


@pytest.fixture
def news_source() -> FakeNewsSource:
    """The news source every test uses. Never reaches the network."""
    return FakeNewsSource()


@pytest.fixture
async def client(
    settings: Settings,
    database: Database,
    ai_provider: FakeProvider,
    news_source: FakeNewsSource,
) -> AsyncIterator[AsyncClient]:
    """An HTTP client bound to the app, bypassing lifespan.

    The lifespan runs migrations and builds the provider; here the schema
    already exists and the fixtures own both.
    """
    app = create_app(settings)
    app.state.database = database
    app.state.ai_provider = ai_provider
    # One dependency override is all it takes to swap the source.
    app.dependency_overrides[get_news_source] = lambda: news_source
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http_client:
        yield http_client
