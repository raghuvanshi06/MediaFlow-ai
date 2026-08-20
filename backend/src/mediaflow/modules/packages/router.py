"""Package, artifact and workspace endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import ValidationError as PydanticValidationError

from mediaflow.api.deps import SessionDep, SettingsDep
from mediaflow.core.errors import NotFoundError, ValidationError
from mediaflow.db.models import ArtifactKind, ArtifactSource, PackageStatus
from mediaflow.modules.exporting.service import ExportService, parse_format
from mediaflow.modules.packages.schemas import (
    ArtifactResponse,
    ArtifactVersionResponse,
    CreatePackageRequest,
    PackageCreatedResponse,
    PackageListResponse,
    PackageStatusResponse,
    PackageSummary,
    RegenerateRequest,
    UpdatePackageRequest,
    WorkspaceResponse,
)
from mediaflow.modules.packages.service import PackageService

router = APIRouter(prefix="/packages", tags=["packages"])

MAX_LIMIT = 100

#: Hoisted so the default is not a call in a signature.
STATUS_FILTER = Query(default=None, alias="status")
EXPORT_FORMAT = Query(default="json", alias="format")


def get_package_service(session: SessionDep, settings: SettingsDep) -> PackageService:
    return PackageService(session, settings)


ServiceDep = Annotated[PackageService, Depends(get_package_service)]


@router.post(
    "", status_code=status.HTTP_202_ACCEPTED, response_model=PackageCreatedResponse
)
async def create_package(
    body: CreatePackageRequest, service: ServiceDep
) -> PackageCreatedResponse:
    """Create a package and queue its generation.

    Returns immediately so the workspace can be opened while it fills. The
    request is fully validated first, so an invalid body never spends quota.
    """
    package, job, reused = await service.create(body)
    return PackageCreatedResponse(
        package_id=package.id, job_id=job.id, status=package.status, reused=reused
    )


@router.get("", response_model=PackageListResponse)
async def list_packages(
    service: ServiceDep,
    limit: int = Query(default=50, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    q: str | None = Query(default=None, max_length=200),
    package_status: PackageStatus | None = STATUS_FILTER,
    starred: bool | None = None,
) -> PackageListResponse:
    """History: every package, newest first."""
    packages, total = await service.repository.list_packages(
        limit=limit, offset=offset, search=q, status=package_status, starred=starred
    )
    return PackageListResponse(
        items=[PackageSummary.of(package) for package in packages],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{package_id}", response_model=WorkspaceResponse)
async def get_package(package_id: str, service: ServiceDep) -> WorkspaceResponse:
    """The full workspace payload: package, job, artifacts and typed sections."""
    return await service.workspace(package_id)


@router.get("/{package_id}/status", response_model=PackageStatusResponse)
async def get_package_status(
    package_id: str, service: ServiceDep
) -> PackageStatusResponse:
    """Lightweight polling shape, without the section payloads."""
    workspace = await service.workspace(package_id)
    return PackageStatusResponse(
        package_id=workspace.id,
        status=workspace.status,
        job=workspace.job,
        artifacts=workspace.artifacts,
    )


@router.patch("/{package_id}", response_model=PackageSummary)
async def update_package(
    package_id: str, body: UpdatePackageRequest, service: ServiceDep
) -> PackageSummary:
    return PackageSummary.of(await service.update(package_id, body))


@router.delete("/{package_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_package(package_id: str, service: ServiceDep) -> Response:
    """Soft delete: a completed package is never actually destroyed."""
    await service.delete(package_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{package_id}/artifacts", response_model=list[ArtifactResponse])
async def list_artifacts(package_id: str, service: ServiceDep) -> list[ArtifactResponse]:
    return (await service.workspace(package_id)).artifacts


@router.get("/{package_id}/artifacts/{kind}", response_model=ArtifactVersionResponse)
async def get_artifact(
    package_id: str, kind: ArtifactKind, service: ServiceDep
) -> ArtifactVersionResponse:
    """The current version of one section."""
    artifact = await service.repository.get_artifact(package_id, kind)
    if artifact is None:
        raise NotFoundError(f"Package {package_id} has no {kind.value} artifact.")
    current = await service.repository.current_version(artifact)
    if current is None:
        raise NotFoundError(
            f"The {kind.value} artifact has not been generated successfully yet."
        )
    return ArtifactVersionResponse.of(current)


@router.get(
    "/{package_id}/artifacts/{kind}/versions",
    response_model=list[ArtifactVersionResponse],
)
async def list_artifact_versions(
    package_id: str, kind: ArtifactKind, service: ServiceDep
) -> list[ArtifactVersionResponse]:
    """Full history for one section, oldest first. Nothing is ever overwritten."""
    artifact = await service.repository.get_artifact(package_id, kind)
    if artifact is None:
        raise NotFoundError(f"Package {package_id} has no {kind.value} artifact.")
    versions = await service.repository.list_versions(artifact.id)
    return [ArtifactVersionResponse.of(version) for version in versions]


@router.put("/{package_id}/artifacts/{kind}", response_model=ArtifactVersionResponse)
async def update_artifact(
    package_id: str,
    kind: ArtifactKind,
    payload: dict[str, object],
    service: ServiceDep,
) -> ArtifactVersionResponse:
    """Save a user edit as a new version.

    The payload is validated against the section schema, so an edit cannot
    leave the workspace holding something it cannot render.
    """
    from mediaflow.modules.packages.schemas import SECTION_SCHEMAS

    artifact = await service.repository.get_artifact(package_id, kind)
    if artifact is None:
        raise NotFoundError(f"Package {package_id} has no {kind.value} artifact.")

    schema = SECTION_SCHEMAS[kind]
    try:
        validated = schema.model_validate(payload)
    except PydanticValidationError as error:
        raise ValidationError(
            f"The edited {kind.value} payload does not match its schema.",
            details={
                "errors": [
                    {
                        "location": [str(part) for part in item.get("loc", ())],
                        "message": item.get("msg"),
                    }
                    for item in error.errors(include_url=False)
                ]
            },
        ) from error

    version = await service.repository.add_version(
        artifact,
        payload=validated.model_dump(mode="json"),
        schema_version="user-edit",
        source=ArtifactSource.USER,
    )
    return ArtifactVersionResponse.of(version)


@router.post(
    "/{package_id}/artifacts/{kind}/regenerate",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=PackageCreatedResponse,
)
async def regenerate_artifact(
    package_id: str,
    kind: ArtifactKind,
    service: ServiceDep,
    body: RegenerateRequest | None = None,
) -> PackageCreatedResponse:
    """Regenerate one section only. Never re-runs the package."""
    job = await service.regenerate(package_id, kind)
    workspace = await service.workspace(package_id)
    return PackageCreatedResponse(
        package_id=package_id, job_id=job.id, status=workspace.status
    )


@router.get("/{package_id}/export", response_model=None)
async def export_package(
    package_id: str,
    service: ServiceDep,
    export_format: str = EXPORT_FORMAT,
) -> Response:
    """Download the whole package in one file.

    Renders what is already stored; no agent runs and no value is recomputed.
    """
    workspace = await service.workspace(package_id)
    result = ExportService().export(workspace, parse_format(export_format))
    return Response(
        content=result.content,
        media_type=result.media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{result.filename}"',
            "Content-Length": str(len(result.content)),
        },
    )
