"""Persistence foundation: relationships, cascades, and UTC handling."""

from __future__ import annotations

from datetime import datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, StatementError

from mediaflow.core.clock import utcnow
from mediaflow.db.models import (
    Artifact,
    ArtifactKind,
    ArtifactVersion,
    NewsItem,
    Package,
    Source,
    SourceKind,
)
from mediaflow.db.session import Database


def _news_item(source: Source, url_hash: str = "hash-1") -> NewsItem:
    now = utcnow()
    return NewsItem(
        source=source,
        url="https://example.test/a",
        canonical_url="https://example.test/a",
        url_hash=url_hash,
        title="A headline",
        published_at=now,
        ingested_at=now,
        title_fingerprint="fp-1",
    )


async def test_duplicate_urls_from_one_source_are_rejected(database: Database) -> None:
    """The primary deduplication guarantee, enforced by the database itself."""
    async with database.session_factory() as session:
        source = Source(name="Feed", kind=SourceKind.RSS, url="https://example.test/rss")
        session.add_all([source, _news_item(source), _news_item(source)])
        with pytest.raises(IntegrityError):
            await session.commit()


async def test_deleting_a_package_cascades_to_artifacts_and_versions(database: Database) -> None:
    async with database.session_factory() as session:
        package = Package(headline="Something happened")
        artifact = Artifact(package=package, kind=ArtifactKind.RESEARCH)
        artifact.versions.append(
            ArtifactVersion(version=1, payload={"summary": "x"}, schema_version="1")
        )
        session.add(package)
        await session.commit()

        await session.delete(package)
        await session.commit()

        assert (await session.execute(select(Artifact))).scalars().all() == []
        assert (await session.execute(select(ArtifactVersion))).scalars().all() == []


async def test_timestamps_come_back_as_utc_aware(database: Database) -> None:
    async with database.session_factory() as session:
        source = Source(name="Feed", kind=SourceKind.RSS)
        session.add(source)
        await session.commit()
        session.expire_all()
        stored = (await session.execute(select(Source))).scalar_one()
        assert stored.created_at.tzinfo is not None
        assert stored.created_at.utcoffset().total_seconds() == 0


async def test_naive_datetimes_are_rejected_rather_than_silently_stored(
    database: Database,
) -> None:
    async with database.session_factory() as session:
        source = Source(name="Feed", kind=SourceKind.RSS)
        item = _news_item(source)
        item.published_at = datetime(2026, 1, 1)
        session.add_all([source, item])
        # SQLAlchemy wraps the bind-parameter failure, but the write is
        # still rejected rather than silently stored without a timezone.
        with pytest.raises(StatementError, match="naive datetime rejected"):
            await session.commit()


async def test_ids_are_assigned_automatically(database: Database) -> None:
    async with database.session_factory() as session:
        source = Source(name="Feed", kind=SourceKind.RSS)
        session.add(source)
        await session.commit()
        assert len(source.id) == 26
