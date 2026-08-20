"""SQLAlchemy ORM models. One module per aggregate.

Importing this package registers every model on ``Base.metadata``, which is
what Alembic autogeneration and ``create_all`` rely on.
"""

from mediaflow.db.base import Base
from mediaflow.db.models.ai_run import AIRun
from mediaflow.db.models.enums import (
    AIRunStatus,
    ArtifactKind,
    ArtifactSource,
    ArtifactStatus,
    CompetitionVerdict,
    JobStatus,
    JobType,
    OpportunityStatus,
    PackageFormat,
    PackageStatus,
    SourceKind,
    SourceStatus,
)
from mediaflow.db.models.job import Job
from mediaflow.db.models.news_item import NewsItem
from mediaflow.db.models.opportunity import Opportunity
from mediaflow.db.models.package import Artifact, ArtifactVersion, Package
from mediaflow.db.models.source import Source

__all__ = [
    "AIRun",
    "AIRunStatus",
    "Artifact",
    "ArtifactKind",
    "ArtifactSource",
    "ArtifactStatus",
    "ArtifactVersion",
    "Base",
    "CompetitionVerdict",
    "Job",
    "JobStatus",
    "JobType",
    "NewsItem",
    "Opportunity",
    "OpportunityStatus",
    "Package",
    "PackageFormat",
    "PackageStatus",
    "Source",
    "SourceKind",
    "SourceStatus",
]
