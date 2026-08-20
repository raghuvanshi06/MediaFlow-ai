"""Job handlers for package generation and single-artifact regeneration."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from mediaflow.ai.provider import AIProvider
from mediaflow.core.config import Settings
from mediaflow.core.errors import NotFoundError, ValidationError
from mediaflow.core.logging import get_logger
from mediaflow.db.models import ArtifactKind, ArtifactStatus, Job
from mediaflow.jobs.queue import DatabaseJobQueue
from mediaflow.modules.packages.pipeline import PackagePipeline
from mediaflow.modules.packages.repository import PackageRepository

logger = get_logger(__name__)


async def generate_package(
    job: Job,
    session: AsyncSession,
    settings: Settings,
    provider: AIProvider,
    queue: DatabaseJobQueue,
) -> dict[str, Any]:
    """Run the full six-stage pipeline for one package."""
    package_id = job.payload.get("package_id")
    if not isinstance(package_id, str):
        raise ValidationError("generate_package job payload is missing package_id.")

    repository = PackageRepository(session)
    package = await repository.get(package_id)
    if package is None:
        raise NotFoundError(f"Package {package_id} was not found.")

    async def report(progress: float, stage: str) -> None:
        await queue.update_progress(job, progress=progress, stage=stage)

    pipeline = PackagePipeline(session, settings, provider, on_progress=report)
    outcomes = await pipeline.run(package, job_id=job.id)

    return {
        "package_id": package.id,
        "status": package.status.value,
        "stages": [
            {
                "kind": outcome.kind.value,
                "status": outcome.status.value,
                "reused": outcome.reused,
                "error_code": outcome.error_code,
            }
            for outcome in outcomes
        ],
    }


async def regenerate_artifact(
    job: Job,
    session: AsyncSession,
    settings: Settings,
    provider: AIProvider,
    queue: DatabaseJobQueue,
) -> dict[str, Any]:
    """Regenerate exactly one artifact, as a new version.

    Nothing else in the package is touched, and the previous version stays
    queryable.
    """
    package_id = job.payload.get("package_id")
    kind_value = job.payload.get("kind")
    if not isinstance(package_id, str) or not isinstance(kind_value, str):
        raise ValidationError(
            "regenerate_artifact job payload must contain package_id and kind."
        )

    try:
        kind = ArtifactKind(kind_value)
    except ValueError as error:
        raise ValidationError(f"Unknown artifact kind {kind_value!r}.") from error

    repository = PackageRepository(session)
    package = await repository.get(package_id)
    if package is None:
        raise NotFoundError(f"Package {package_id} was not found.")

    await queue.update_progress(job, progress=0.1, stage=f"regenerating_{kind.value}")

    pipeline = PackagePipeline(session, settings, provider)
    outcome = await pipeline.run_single(package, kind, job_id=job.id)

    artifact = await repository.get_artifact(package_id, kind)
    version = await repository.current_version(artifact) if artifact else None

    return {
        "package_id": package_id,
        "kind": kind.value,
        "status": outcome.status.value,
        "version": version.version if version else None,
        "error_code": outcome.error_code,
        "succeeded": outcome.status is ArtifactStatus.READY,
    }
