"""Content packages and their versioned artifacts.

The artifact/artifact-version split is the extensibility hinge: a new section
is a new ``ArtifactKind`` plus a Pydantic schema, with no migration. Versions
are immutable, which gives edit history, provenance, and
regenerate-and-compare for free.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from mediaflow.core.clock import utcnow
from mediaflow.db.base import Base, IDMixin, TimestampMixin
from mediaflow.db.models.enums import (
    ArtifactKind,
    ArtifactSource,
    ArtifactStatus,
    PackageFormat,
    PackageStatus,
    enum_column,
)
from mediaflow.db.types import ULIDType, UTCDateTime

if TYPE_CHECKING:
    from mediaflow.db.models.ai_run import AIRun
    from mediaflow.db.models.opportunity import Opportunity


class Package(IDMixin, TimestampMixin, Base):
    __tablename__ = "packages"
    __table_args__ = (
        Index("ix_packages_created_at", "created_at"),
        Index("ix_packages_status", "status"),
    )

    # Nullable so a package can be started from a manually entered headline.
    opportunity_id: Mapped[str | None] = mapped_column(
        ULIDType, ForeignKey("opportunities.id", ondelete="SET NULL")
    )
    news_item_id: Mapped[str | None] = mapped_column(
        ULIDType, ForeignKey("news_items.id", ondelete="SET NULL")
    )

    headline: Mapped[str] = mapped_column(Text, nullable=False)
    format: Mapped[PackageFormat] = mapped_column(
        enum_column(PackageFormat), default=PackageFormat.YOUTUBE_LONG, nullable=False
    )
    status: Mapped[PackageStatus] = mapped_column(
        enum_column(PackageStatus), default=PackageStatus.QUEUED, nullable=False
    )
    job_id: Mapped[str | None] = mapped_column(ULIDType, ForeignKey("jobs.id", ondelete="SET NULL"))

    starred: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    opportunity: Mapped[Opportunity | None] = relationship(back_populates="packages")
    artifacts: Mapped[list[Artifact]] = relationship(
        back_populates="package", cascade="all, delete-orphan"
    )


class Artifact(IDMixin, TimestampMixin, Base):
    """One section of a package. Holds status; content lives in versions."""

    __tablename__ = "artifacts"
    __table_args__ = (UniqueConstraint("package_id", "kind", name="uq_artifacts_package_kind"),)

    package_id: Mapped[str] = mapped_column(
        ULIDType, ForeignKey("packages.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[ArtifactKind] = mapped_column(enum_column(ArtifactKind), nullable=False)
    status: Mapped[ArtifactStatus] = mapped_column(
        enum_column(ArtifactStatus), default=ArtifactStatus.PENDING, nullable=False
    )
    current_version_id: Mapped[str | None] = mapped_column(ULIDType)

    #: Structured failure for this section alone. This is what makes a
    #: `partial` package usable and per-section retry possible.
    error: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    package: Mapped[Package] = relationship(back_populates="artifacts")
    versions: Mapped[list[ArtifactVersion]] = relationship(
        back_populates="artifact",
        cascade="all, delete-orphan",
        order_by="ArtifactVersion.version",
    )


class ArtifactVersion(IDMixin, Base):
    """Immutable. Never updated in place."""

    __tablename__ = "artifact_versions"
    __table_args__ = (
        UniqueConstraint("artifact_id", "version", name="uq_artifact_versions_artifact_version"),
    )

    artifact_id: Mapped[str] = mapped_column(
        ULIDType, ForeignKey("artifacts.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    schema_version: Mapped[str] = mapped_column(String(32), nullable=False)

    #: Distinguishes model output from the user's own edits.
    source: Mapped[ArtifactSource] = mapped_column(
        enum_column(ArtifactSource), default=ArtifactSource.AI, nullable=False
    )
    agent_name: Mapped[str | None] = mapped_column(String(64))
    ai_run_id: Mapped[str | None] = mapped_column(
        ULIDType, ForeignKey("ai_runs.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    artifact: Mapped[Artifact] = relationship(back_populates="versions")
    ai_run: Mapped[AIRun | None] = relationship()
