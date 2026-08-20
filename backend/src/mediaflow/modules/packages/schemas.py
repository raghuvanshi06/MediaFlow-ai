"""API contracts for packages.

The workspace response is typed per artifact kind rather than returning loose
JSON, so the frontend gets real shapes and a backend change breaks its build.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from mediaflow.agents.schemas.opportunity import OpportunityOutput
from mediaflow.agents.schemas.research import ResearchOutput
from mediaflow.agents.schemas.script import ScriptOutput
from mediaflow.agents.schemas.seo import SEOOutput
from mediaflow.agents.schemas.thumbnail import ThumbnailOutput
from mediaflow.agents.schemas.upload_recommendation import UploadRecommendationOutput
from mediaflow.db.models import (
    Artifact,
    ArtifactKind,
    ArtifactVersion,
    Package,
    PackageFormat,
    PackageStatus,
)
from mediaflow.modules.opportunity.schemas import OpportunityRead

MAX_HEADLINE_CHARS = 500


class CreatePackageRequest(BaseModel):
    """Create from a news item, or from a headline typed by hand."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    news_item_id: str | None = Field(default=None, max_length=26)
    headline: str | None = Field(default=None, min_length=1, max_length=MAX_HEADLINE_CHARS)
    format: PackageFormat = PackageFormat.YOUTUBE_LONG
    notes: str | None = Field(default=None, max_length=2000)
    #: A news item already packaged returns its existing package rather than
    #: a duplicate. Set this to build a fresh one anyway.
    force_regenerate: bool = False


class UpdatePackageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    headline: str | None = Field(default=None, min_length=1, max_length=MAX_HEADLINE_CHARS)
    notes: str | None = Field(default=None, max_length=2000)
    starred: bool | None = None


class RegenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ArtifactProvenance(BaseModel):
    """Where an artifact version came from.

    Enough to trace package -> job -> agent -> AI run -> raw model output.
    Never includes the prompt.
    """

    version: int
    source: str
    agent_name: str | None
    agent_version: str | None
    ai_run_id: str | None
    created_at: datetime


class ArtifactResponse(BaseModel):
    kind: ArtifactKind
    status: str
    error: dict[str, Any] | None
    provenance: ArtifactProvenance | None
    version_count: int
    updated_at: datetime

    @classmethod
    def of(
        cls, artifact: Artifact, current: ArtifactVersion | None
    ) -> ArtifactResponse:
        return cls(
            kind=artifact.kind,
            status=artifact.status.value,
            error=artifact.error,
            provenance=(
                ArtifactProvenance(
                    version=current.version,
                    source=current.source.value,
                    agent_name=current.agent_name,
                    agent_version=current.schema_version,
                    ai_run_id=current.ai_run_id,
                    created_at=current.created_at,
                )
                if current
                else None
            ),
            version_count=len(artifact.versions),
            updated_at=artifact.updated_at,
        )


class ArtifactVersionResponse(BaseModel):
    version: int
    source: str
    agent_name: str | None
    ai_run_id: str | None
    payload: dict[str, Any]
    created_at: datetime

    @classmethod
    def of(cls, version: ArtifactVersion) -> ArtifactVersionResponse:
        return cls(
            version=version.version,
            source=version.source.value,
            agent_name=version.agent_name,
            ai_run_id=version.ai_run_id,
            payload=version.payload,
            created_at=version.created_at,
        )


class PackageSummary(BaseModel):
    """The history-row shape."""

    id: str
    headline: str
    format: PackageFormat
    status: PackageStatus
    starred: bool
    news_item_id: str | None
    job_id: str | None
    notes: str | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, package: Package) -> PackageSummary:
        return cls(
            id=package.id,
            headline=package.headline,
            format=package.format,
            status=package.status,
            starred=package.starred,
            news_item_id=package.news_item_id,
            job_id=package.job_id,
            notes=package.notes,
            created_at=package.created_at,
            updated_at=package.updated_at,
        )


class PackageListResponse(BaseModel):
    items: list[PackageSummary]
    total: int
    limit: int
    offset: int


class PackageCreatedResponse(BaseModel):
    """202: the package exists immediately so the workspace can be opened."""

    package_id: str
    job_id: str
    status: PackageStatus
    #: True when an existing package was returned instead of a new one.
    reused: bool = False


class JobStatusResponse(BaseModel):
    id: str
    type: str
    status: str
    stage: str | None
    progress: float
    progress_note: str | None
    attempts: int
    max_attempts: int
    error: dict[str, Any] | None
    result: dict[str, Any] | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class PackageStatusResponse(BaseModel):
    """Lightweight polling shape for a generating package."""

    package_id: str
    status: PackageStatus
    job: JobStatusResponse | None
    artifacts: list[ArtifactResponse]


class WorkspaceResponse(BaseModel):
    """One flat payload the workspace renders from.

    Sections sit at the top level so the frontend reads ``workspace.research``
    rather than digging through a wrapper. A section is ``null`` when it has
    not been generated, or when its stage failed.
    """

    id: str
    headline: str
    format: PackageFormat
    status: PackageStatus
    starred: bool
    news_item_id: str | None
    notes: str | None
    created_at: datetime
    updated_at: datetime

    #: Generation state: the job driving it and per-section status.
    job: JobStatusResponse | None
    artifacts: list[ArtifactResponse]

    #: The authoritative scores from the deterministic engine. This is what
    #: the UI should show as "the numbers"; ``analysis`` below explains them.
    opportunity: OpportunityRead | None = None

    research: ResearchOutput | None = None
    #: The opportunity *agent* output. Advisory reasoning, never the source of
    #: a persisted score — see docs/agents.md.
    analysis: OpportunityOutput | None = None
    script: ScriptOutput | None = None
    thumbnail: ThumbnailOutput | None = None
    seo: SEOOutput | None = None
    upload_time: UploadRecommendationOutput | None = None


#: Artifact kind -> the workspace field it populates. ``opportunity`` is
#: surfaced as ``analysis`` to keep the workspace contract readable.
SECTION_FIELDS: dict[ArtifactKind, str] = {
    ArtifactKind.RESEARCH: "research",
    ArtifactKind.OPPORTUNITY: "analysis",
    ArtifactKind.SCRIPT: "script",
    ArtifactKind.THUMBNAIL: "thumbnail",
    ArtifactKind.SEO: "seo",
    ArtifactKind.UPLOAD_TIME: "upload_time",
}

#: Maps an artifact kind to the schema its payload validates against.
SECTION_SCHEMAS: dict[ArtifactKind, type[BaseModel]] = {
    ArtifactKind.RESEARCH: ResearchOutput,
    ArtifactKind.OPPORTUNITY: OpportunityOutput,
    ArtifactKind.SCRIPT: ScriptOutput,
    ArtifactKind.THUMBNAIL: ThumbnailOutput,
    ArtifactKind.SEO: SEOOutput,
    ArtifactKind.UPLOAD_TIME: UploadRecommendationOutput,
}
