"""Package service.

Owns creation, the workspace view, and enqueuing generation work. The router
stays thin and the pipeline stays unaware of HTTP.
"""

from __future__ import annotations

import hashlib
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from mediaflow.core.config import Settings
from mediaflow.core.errors import ConflictError, NotFoundError, ValidationError
from mediaflow.core.logging import get_logger
from mediaflow.db.models import (
    Artifact,
    ArtifactKind,
    ArtifactStatus,
    Job,
    JobType,
    Package,
    PackageStatus,
)
from mediaflow.jobs.queue import DatabaseJobQueue
from mediaflow.modules.opportunity.schemas import OpportunityRead
from mediaflow.modules.opportunity.service import OpportunityService
from mediaflow.modules.packages.repository import PackageRepository
from mediaflow.modules.packages.schemas import (
    SECTION_FIELDS,
    SECTION_SCHEMAS,
    ArtifactResponse,
    CreatePackageRequest,
    JobStatusResponse,
    UpdatePackageRequest,
    WorkspaceResponse,
)

logger = get_logger(__name__)

#: A package already past this point should not be silently re-run.
_TERMINAL_STATUSES = frozenset(
    {PackageStatus.COMPLETED, PackageStatus.PARTIAL, PackageStatus.FAILED}
)


class PackageService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._repository = PackageRepository(session)
        self._queue = DatabaseJobQueue(
            session, lock_timeout_s=settings.job_lock_timeout_s
        )

    async def create(self, request: CreatePackageRequest) -> tuple[Package, Job, bool]:
        """Create a package and queue its generation.

        Validation happens here, before anything is enqueued, so an invalid
        request never reaches an agent and never spends quota.

        Returns ``(package, job, reused)``. A news item that already has a
        package returns that package rather than building a second one, unless
        ``force_regenerate`` is set — packaging the same story twice by
        accident is the expensive mistake this prevents.
        """
        headline = request.headline
        news_item_id = request.news_item_id

        if news_item_id:
            news_item = await self._repository.get_news_item(news_item_id)
            if news_item is None:
                raise NotFoundError(f"News item {news_item_id} was not found.")
            headline = headline or news_item.title

            if not request.force_regenerate:
                existing = await self._repository.find_by_news_item(news_item_id)
                if existing is not None:
                    job = await self._existing_or_new_job(existing)
                    logger.info(
                        "package.create.reused",
                        package_id=existing.id,
                        news_item_id=news_item_id,
                    )
                    return existing, job, True
        elif not headline:
            raise ValidationError(
                "Provide either news_item_id or headline to create a package."
            )

        package = await self._repository.create(
            headline=headline,
            package_format=request.format,
            news_item_id=news_item_id,
            notes=request.notes,
        )

        job = await self._queue.enqueue(
            JobType.GENERATE_PACKAGE,
            {"package_id": package.id},
            idempotency_key=f"generate_package:{package.id}",
            max_attempts=self._settings.job_default_max_attempts,
        )
        package.job_id = job.id
        await self._session.flush()

        if news_item_id:
            # Keeps the opportunity feed honest about what has been acted on.
            await OpportunityService(self._session, self._settings).mark_packaged(
                news_item_id
            )

        logger.info(
            "package.created",
            package_id=package.id,
            job_id=job.id,
            from_news_item=bool(news_item_id),
        )
        return package, job, False

    async def _existing_or_new_job(self, package: Package) -> Job:
        """The job that produced a package, re-queued if it has gone missing."""
        if package.job_id:
            job = await self._queue.get(package.job_id)
            if job is not None:
                return job

        job = await self._queue.enqueue(
            JobType.GENERATE_PACKAGE,
            {"package_id": package.id},
            idempotency_key=f"generate_package:{package.id}",
            max_attempts=self._settings.job_default_max_attempts,
        )
        package.job_id = job.id
        await self._session.flush()
        return job

    async def regenerate(self, package_id: str, kind: ArtifactKind) -> Job:
        """Queue regeneration of one artifact.

        Deliberately scoped: nothing else in the package is re-run, and the
        existing version stays queryable as history.
        """
        package = await self._require(package_id)

        if package.status is PackageStatus.QUEUED and package.job_id:
            generating = await self._queue.get(package.job_id)
            if generating is not None and generating.status.value in ("queued", "running"):
                raise ConflictError(
                    "This package is still generating. Wait for it to finish before "
                    "regenerating a section."
                )

        # Keyed by the artifact's current version, so a double-click is one
        # job but a genuine second regeneration is a new one.
        artifact = await self._repository.get_artifact(package_id, kind)
        marker = artifact.current_version_id if artifact else "new"
        key = hashlib.sha256(
            f"regenerate:{package_id}:{kind.value}:{marker}".encode()
        ).hexdigest()[:64]

        job = await self._queue.enqueue(
            JobType.REGENERATE_ARTIFACT,
            {"package_id": package_id, "kind": kind.value},
            idempotency_key=key,
            max_attempts=self._settings.job_default_max_attempts,
        )
        logger.info(
            "package.regenerate_queued",
            package_id=package_id,
            kind=kind.value,
            job_id=job.id,
        )
        return job

    async def update(self, package_id: str, request: UpdatePackageRequest) -> Package:
        package = await self._require(package_id)
        if request.headline is not None:
            package.headline = request.headline
        if request.notes is not None:
            package.notes = request.notes
        if request.starred is not None:
            package.starred = request.starred
        await self._session.flush()
        return package

    async def delete(self, package_id: str) -> None:
        await self._repository.soft_delete(await self._require(package_id))

    # --- views --------------------------------------------------------------

    async def workspace(self, package_id: str) -> WorkspaceResponse:
        """Everything the workspace renders, in one round trip."""
        package = await self._require(package_id)
        artifacts = sorted(package.artifacts, key=lambda item: item.kind.value)

        sections: dict[str, Any] = {}
        artifact_responses: list[ArtifactResponse] = []

        for artifact in artifacts:
            current = await self._repository.current_version(artifact)
            artifact_responses.append(ArtifactResponse.of(artifact, current))
            if artifact.status is ArtifactStatus.READY and current is not None:
                self._attach_section(sections, artifact, current.payload)

        return WorkspaceResponse(
            id=package.id,
            headline=package.headline,
            format=package.format,
            status=package.status,
            starred=package.starred,
            news_item_id=package.news_item_id,
            notes=package.notes,
            created_at=package.created_at,
            updated_at=package.updated_at,
            job=await self._job_status(package),
            artifacts=artifact_responses,
            opportunity=await self._authoritative_opportunity(package),
            **sections,
        )

    async def _authoritative_opportunity(self, package: Package) -> OpportunityRead | None:
        """The engine's scores for the story this package came from.

        Read from the opportunities table, never from the advisory artifact.
        """
        if not package.news_item_id:
            return None
        service = OpportunityService(self._session, self._settings)
        opportunity = await service.repository.get_by_news_item(package.news_item_id)
        if opportunity is None:
            return None
        news_item = await self._repository.get_news_item(package.news_item_id)
        return OpportunityRead.of(opportunity, news_item)

    @staticmethod
    def _attach_section(
        sections: dict[str, Any], artifact: Artifact, payload: dict[str, Any]
    ) -> None:
        """Validate a stored payload back into its typed schema.

        A payload that no longer matches its schema is left absent rather than
        surfaced as something the frontend cannot render.
        """
        schema = SECTION_SCHEMAS.get(artifact.kind)
        field = SECTION_FIELDS.get(artifact.kind)
        if schema is None or field is None:  # pragma: no cover - every kind is mapped
            return
        try:
            sections[field] = schema.model_validate(payload)
        except ValueError:
            logger.warning(
                "package.section.payload_unreadable",
                artifact_id=artifact.id,
                kind=artifact.kind.value,
            )

    async def _job_status(self, package: Package) -> JobStatusResponse | None:
        if not package.job_id:
            return None
        job = await self._queue.get(package.job_id)
        if job is None:
            return None
        return JobStatusResponse(
            id=job.id,
            type=job.type.value,
            status=job.status.value,
            stage=job.stage,
            progress=job.progress,
            progress_note=job.progress_note,
            attempts=job.attempts,
            max_attempts=job.max_attempts,
            error=job.error,
            result=job.result,
            created_at=job.created_at,
            started_at=job.started_at,
            finished_at=job.finished_at,
        )

    async def _require(self, package_id: str) -> Package:
        package = await self._repository.get(package_id)
        if package is None:
            raise NotFoundError(f"Package {package_id} was not found.")
        return package

    @property
    def repository(self) -> PackageRepository:
        return self._repository

    @property
    def queue(self) -> DatabaseJobQueue:
        return self._queue

    @staticmethod
    def is_terminal(status: PackageStatus) -> bool:
        return status in _TERMINAL_STATUSES
