"""Domain enumerations.

Declared once here and shared by the ORM models and the API schemas, so a
status string can never drift between the database and the wire.
"""

from __future__ import annotations

from enum import StrEnum

from sqlalchemy import Enum as SAEnum


def enum_column(enum_type: type[StrEnum]) -> SAEnum:
    """Store an enum as TEXT with a CHECK constraint, as the data model specifies.

    ``values_callable`` persists the member *value* rather than its name, so
    the database is readable and matches what the API emits.
    """
    return SAEnum(
        enum_type,
        native_enum=False,
        validate_strings=True,
        values_callable=lambda enum: [member.value for member in enum],
    )


class SourceKind(StrEnum):
    RSS = "rss"
    NEWSAPI = "newsapi"
    MANUAL = "manual"


class SourceStatus(StrEnum):
    OK = "ok"
    ERROR = "error"
    RATE_LIMITED = "rate_limited"


class OpportunityStatus(StrEnum):
    NEW = "new"
    SHORTLISTED = "shortlisted"
    GENERATING = "generating"
    PACKAGED = "packaged"
    DISMISSED = "dismissed"
    EXPIRED = "expired"


class CompetitionVerdict(StrEnum):
    WIDE_OPEN = "wide_open"
    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"
    SATURATED = "saturated"


class PackageFormat(StrEnum):
    YOUTUBE_LONG = "youtube_long"
    YOUTUBE_SHORT = "youtube_short"
    REEL = "reel"


class PackageStatus(StrEnum):
    """Exactly the states the frontend displays while a package generates."""

    QUEUED = "queued"
    RESEARCHING = "researching"
    ANALYZING_OPPORTUNITY = "analyzing_opportunity"
    WRITING_SCRIPT = "writing_script"
    CREATING_THUMBNAIL = "creating_thumbnail"
    GENERATING_SEO = "generating_seo"
    CALCULATING_UPLOAD_TIME = "calculating_upload_time"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


class ArtifactKind(StrEnum):
    """One per package section.

    Future capabilities (transcript, captions, voiceover, b-roll, edit plan)
    are added here as new members with no schema migration.
    """

    RESEARCH = "research"
    OPPORTUNITY = "opportunity"
    SCRIPT = "script"
    THUMBNAIL = "thumbnail"
    SEO = "seo"
    UPLOAD_TIME = "upload_time"


class ArtifactStatus(StrEnum):
    PENDING = "pending"
    GENERATING = "generating"
    READY = "ready"
    FAILED = "failed"


class ArtifactSource(StrEnum):
    AI = "ai"
    USER = "user"


class JobType(StrEnum):
    INGEST_NEWS = "ingest_news"
    SCORE_OPPORTUNITIES = "score_opportunities"
    GENERATE_PACKAGE = "generate_package"
    REGENERATE_ARTIFACT = "regenerate_artifact"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AIRunStatus(StrEnum):
    SUCCESS = "success"
    REPAIRED = "repaired"
    VALIDATION_FAILED = "validation_failed"
    ERROR = "error"
    TIMEOUT = "timeout"
