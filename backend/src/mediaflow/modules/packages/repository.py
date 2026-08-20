"""Database access for packages, artifacts and versions.

Artifact versions are append-only. Nothing here updates a payload in place,
which is what keeps history intact when an artifact is regenerated.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from mediaflow.core.clock import utcnow
from mediaflow.db.models import (
    Artifact,
    ArtifactKind,
    ArtifactSource,
    ArtifactStatus,
    ArtifactVersion,
    NewsItem,
    Package,
    PackageFormat,
    PackageStatus,
)


class PackageRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # --- packages -----------------------------------------------------------

    async def create(
        self,
        *,
        headline: str,
        package_format: PackageFormat,
        news_item_id: str | None = None,
        notes: str | None = None,
    ) -> Package:
        package = Package(
            headline=headline,
            format=package_format,
            news_item_id=news_item_id,
            notes=notes,
            status=PackageStatus.QUEUED,
        )
        self._session.add(package)
        await self._session.flush()
        return package

    async def get(self, package_id: str, *, include_deleted: bool = False) -> Package | None:
        statement = (
            select(Package)
            .where(Package.id == package_id)
            .options(selectinload(Package.artifacts).selectinload(Artifact.versions))
        )
        if not include_deleted:
            statement = statement.where(Package.deleted_at.is_(None))
        return (await self._session.execute(statement)).scalar_one_or_none()

    async def list_packages(
        self,
        *,
        limit: int,
        offset: int,
        search: str | None = None,
        status: PackageStatus | None = None,
        starred: bool | None = None,
    ) -> tuple[list[Package], int]:
        statement = select(Package).where(Package.deleted_at.is_(None))
        if search:
            pattern = f"%{search.strip()}%"
            statement = statement.where(
                or_(Package.headline.ilike(pattern), Package.notes.ilike(pattern))
            )
        if status is not None:
            statement = statement.where(Package.status == status)
        if starred is not None:
            statement = statement.where(Package.starred.is_(starred))

        total = (
            await self._session.execute(
                select(func.count()).select_from(statement.subquery())
            )
        ).scalar_one()

        result = await self._session.execute(
            statement.order_by(desc(Package.created_at)).limit(limit).offset(offset)
        )
        return list(result.scalars().all()), int(total)

    async def find_by_news_item(self, news_item_id: str) -> Package | None:
        """The most recent live package built from this news item.

        Used to answer a repeat create request with the existing package
        rather than a duplicate.
        """
        result = await self._session.execute(
            select(Package)
            .where(
                Package.news_item_id == news_item_id,
                Package.deleted_at.is_(None),
            )
            .order_by(desc(Package.created_at))
            .limit(1)
            .options(selectinload(Package.artifacts).selectinload(Artifact.versions))
        )
        return result.scalar_one_or_none()

    async def soft_delete(self, package: Package) -> None:
        """Soft delete, so a completed package is never actually lost."""
        package.deleted_at = utcnow()
        await self._session.flush()

    async def get_news_item(self, news_item_id: str) -> NewsItem | None:
        return await self._session.get(NewsItem, news_item_id)

    # --- artifacts ----------------------------------------------------------

    async def get_artifact(self, package_id: str, kind: ArtifactKind) -> Artifact | None:
        result = await self._session.execute(
            select(Artifact)
            .where(Artifact.package_id == package_id, Artifact.kind == kind)
            .options(selectinload(Artifact.versions))
        )
        return result.scalar_one_or_none()

    async def get_or_create_artifact(
        self, package_id: str, kind: ArtifactKind
    ) -> Artifact:
        existing = await self.get_artifact(package_id, kind)
        if existing is not None:
            return existing
        artifact = Artifact(package_id=package_id, kind=kind, status=ArtifactStatus.PENDING)
        self._session.add(artifact)
        await self._session.flush()
        return artifact

    async def current_version(self, artifact: Artifact) -> ArtifactVersion | None:
        if artifact.current_version_id is None:
            return None
        return await self._session.get(ArtifactVersion, artifact.current_version_id)

    async def next_version_number(self, artifact_id: str) -> int:
        result = await self._session.execute(
            select(func.max(ArtifactVersion.version)).where(
                ArtifactVersion.artifact_id == artifact_id
            )
        )
        return int(result.scalar_one_or_none() or 0) + 1

    async def add_version(
        self,
        artifact: Artifact,
        *,
        payload: dict[str, Any],
        schema_version: str,
        source: ArtifactSource,
        agent_name: str | None = None,
        ai_run_id: str | None = None,
    ) -> ArtifactVersion:
        """Append a version and point the artifact at it.

        Previous versions are never touched: regenerating or editing adds
        history rather than replacing it.
        """
        version = ArtifactVersion(
            artifact_id=artifact.id,
            version=await self.next_version_number(artifact.id),
            payload=payload,
            schema_version=schema_version,
            source=source,
            agent_name=agent_name,
            ai_run_id=ai_run_id,
        )
        self._session.add(version)
        await self._session.flush()

        artifact.current_version_id = version.id
        artifact.status = ArtifactStatus.READY
        artifact.error = None
        await self._session.flush()
        return version

    async def mark_artifact_failed(
        self, artifact: Artifact, error: dict[str, Any]
    ) -> None:
        """Record a stage failure without discarding earlier versions."""
        artifact.status = ArtifactStatus.FAILED
        artifact.error = error
        await self._session.flush()

    async def mark_artifact_generating(self, artifact: Artifact) -> None:
        artifact.status = ArtifactStatus.GENERATING
        await self._session.flush()

    async def list_versions(self, artifact_id: str) -> list[ArtifactVersion]:
        result = await self._session.execute(
            select(ArtifactVersion)
            .where(ArtifactVersion.artifact_id == artifact_id)
            .order_by(ArtifactVersion.version)
        )
        return list(result.scalars().all())
