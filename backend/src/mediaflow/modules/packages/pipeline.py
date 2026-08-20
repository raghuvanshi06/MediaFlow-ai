"""Package generation pipeline.

Six stages, declared as data and run in order. The orchestrator knows nothing
about Gemini: it builds typed inputs, calls ``AgentRunner``, and persists what
comes back.

Two rules shape the failure behaviour:

* **Research is the root.** Every later stage reads from it, so if research
  fails the package fails and nothing downstream is attempted.
* **Everything after research is isolated.** A failed stage records its own
  error, earlier artifacts stay untouched, and the remaining stages still run
  using whatever upstream data exists. The package ends ``partial`` rather
  than losing a good research pass to a downstream hiccup.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from mediaflow.agents.base import AgentContext, AgentRequest, AgentResult, AgentRunner
from mediaflow.agents.registry import get_agent
from mediaflow.agents.schemas.opportunity import ChannelContext, OpportunityInput
from mediaflow.agents.schemas.research import ResearchInput
from mediaflow.agents.schemas.script import ScriptInput
from mediaflow.agents.schemas.seo import SEOInput
from mediaflow.agents.schemas.thumbnail import ThumbnailInput
from mediaflow.agents.schemas.upload_recommendation import UploadRecommendationInput
from mediaflow.ai.ledger import AIRunLedger
from mediaflow.ai.provider import AIProvider
from mediaflow.core.clock import utcnow
from mediaflow.core.config import Settings
from mediaflow.core.errors import MediaFlowError
from mediaflow.core.logging import get_logger
from mediaflow.db.models import (
    ArtifactKind,
    ArtifactSource,
    ArtifactStatus,
    NewsItem,
    Package,
    PackageStatus,
)
from mediaflow.modules.packages.repository import PackageRepository

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class StageOutcome:
    kind: ArtifactKind
    status: ArtifactStatus
    reused: bool = False
    error_code: str | None = None
    ai_run_ids: tuple[str, ...] = ()


@dataclass
class PipelineState:
    """What the stages have produced so far.

    Later stages read from here rather than re-querying, and every field is
    optional so a failed stage degrades the next one instead of stopping it.
    """

    package: Package
    news_item: NewsItem | None = None
    research: dict[str, Any] | None = None
    opportunity: dict[str, Any] | None = None
    script: dict[str, Any] | None = None
    seo: dict[str, Any] | None = None

    @property
    def headline(self) -> str:
        return self.package.headline

    @property
    def summary(self) -> str | None:
        if self.research:
            summary = self.research.get("summary")
            if isinstance(summary, str):
                return summary
        return self.news_item.summary if self.news_item else None

    @property
    def key_facts(self) -> list[str]:
        facts = (self.research or {}).get("key_facts")
        return [fact for fact in facts if isinstance(fact, str)] if isinstance(facts, list) else []

    @property
    def hook(self) -> str | None:
        hook = (self.script or {}).get("hook")
        if isinstance(hook, dict):
            text = hook.get("text")
            if isinstance(text, str):
                return text
        return None

    @property
    def urgency(self) -> float | None:
        urgency = (self.opportunity or {}).get("urgency")
        return float(urgency) if isinstance(urgency, int | float) else None

    @property
    def category(self) -> str | None:
        return self.news_item.category if self.news_item else None


@dataclass(frozen=True, slots=True)
class Stage:
    """One pipeline step, expressed as data."""

    kind: ArtifactKind
    agent: str
    running_status: PackageStatus
    build_inputs: Callable[[PipelineState, Settings], BaseModel]
    #: Failing this stage aborts the run. Only research qualifies.
    is_required: bool = False


def _research_inputs(state: PipelineState, _settings: Settings) -> ResearchInput:
    item = state.news_item
    return ResearchInput(
        headline=state.headline,
        summary=item.summary if item else None,
        source_name=None,
        source_url=item.url if item else None,
        published_at=item.published_at if item else None,
        category=item.category if item else None,
    )


def _opportunity_inputs(state: PipelineState, settings: Settings) -> OpportunityInput:
    item = state.news_item
    hours_since = None
    if item is not None:
        hours_since = max(0.0, (utcnow() - item.published_at).total_seconds() / 3600)
    return OpportunityInput(
        headline=state.headline,
        summary=state.summary,
        category=state.category,
        hours_since_published=hours_since,
        source_count=item.source_count if item else None,
        format=state.package.format.value,
        # Estimates are anchored to the configured channel baselines rather
        # than left for the model to guess at.
        channel=ChannelContext(
            baseline_views=settings.channel_baseline_views,
            baseline_ctr=settings.channel_baseline_ctr,
            baseline_avg_view_duration_sec=settings.channel_baseline_avd_sec,
        ),
    )


def _script_inputs(state: PipelineState, _settings: Settings) -> ScriptInput:
    return ScriptInput(
        headline=state.headline,
        summary=state.summary,
        key_facts=state.key_facts[:15],
        format=state.package.format.value,
    )


def _thumbnail_inputs(state: PipelineState, _settings: Settings) -> ThumbnailInput:
    return ThumbnailInput(
        headline=state.headline,
        summary=state.summary,
        hook=state.hook,
        format=state.package.format.value,
    )


def _seo_inputs(state: PipelineState, _settings: Settings) -> SEOInput:
    return SEOInput(
        headline=state.headline,
        summary=state.summary,
        hook=state.hook,
        key_facts=state.key_facts[:15],
        format=state.package.format.value,
    )


def _upload_inputs(state: PipelineState, settings: Settings) -> UploadRecommendationInput:
    return UploadRecommendationInput(
        headline=state.headline,
        category=state.category,
        urgency=state.urgency,
        format=state.package.format.value,
        timezone=settings.timezone,
        # No audience profile exists yet; the agent says so in its output.
        audience=None,
    )


#: The pipeline, in execution order.
STAGES: tuple[Stage, ...] = (
    Stage(
        kind=ArtifactKind.RESEARCH,
        agent="research",
        running_status=PackageStatus.RESEARCHING,
        build_inputs=_research_inputs,
        is_required=True,
    ),
    Stage(
        kind=ArtifactKind.OPPORTUNITY,
        agent="opportunity",
        running_status=PackageStatus.ANALYZING_OPPORTUNITY,
        build_inputs=_opportunity_inputs,
    ),
    Stage(
        kind=ArtifactKind.SCRIPT,
        agent="script",
        running_status=PackageStatus.WRITING_SCRIPT,
        build_inputs=_script_inputs,
    ),
    Stage(
        kind=ArtifactKind.THUMBNAIL,
        agent="thumbnail",
        running_status=PackageStatus.CREATING_THUMBNAIL,
        build_inputs=_thumbnail_inputs,
    ),
    Stage(
        kind=ArtifactKind.SEO,
        agent="seo",
        running_status=PackageStatus.GENERATING_SEO,
        build_inputs=_seo_inputs,
    ),
    Stage(
        kind=ArtifactKind.UPLOAD_TIME,
        agent="upload_recommendation",
        running_status=PackageStatus.CALCULATING_UPLOAD_TIME,
        build_inputs=_upload_inputs,
    ),
)

STATE_SETTERS: dict[ArtifactKind, str] = {
    ArtifactKind.RESEARCH: "research",
    ArtifactKind.OPPORTUNITY: "opportunity",
    ArtifactKind.SCRIPT: "script",
    ArtifactKind.SEO: "seo",
}


class PackagePipeline:
    """Runs the six stages for one package."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        provider: AIProvider,
        *,
        on_progress: Callable[[float, str], Any] | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._repository = PackageRepository(session)
        self._runner = AgentRunner(
            provider=provider,
            ledger=AIRunLedger(session, settings),
            settings=settings,
        )
        self._on_progress = on_progress

    async def run(self, package: Package, *, job_id: str | None = None) -> list[StageOutcome]:
        state = PipelineState(package=package)
        if package.news_item_id:
            state.news_item = await self._repository.get_news_item(package.news_item_id)

        outcomes: list[StageOutcome] = []

        for index, stage in enumerate(STAGES):
            await self._set_status(package, stage.running_status)
            await self._report_progress(index / len(STAGES), stage.running_status.value)

            outcome = await self._run_stage(stage, state, job_id=job_id)
            outcomes.append(outcome)

            if outcome.status is ArtifactStatus.FAILED and stage.is_required:
                # Nothing downstream can run without research.
                logger.error(
                    "package.pipeline.aborted",
                    package_id=package.id,
                    stage=stage.kind.value,
                    reason="required stage failed",
                )
                await self._set_status(package, PackageStatus.FAILED)
                return outcomes

        await self._set_status(package, self._final_status(outcomes))
        await self._report_progress(1.0, package.status.value)
        return outcomes

    async def run_single(
        self, package: Package, kind: ArtifactKind, *, job_id: str | None = None
    ) -> StageOutcome:
        """Regenerate one artifact, leaving every other artifact untouched."""
        stage = next(candidate for candidate in STAGES if candidate.kind is kind)

        state = PipelineState(package=package)
        if package.news_item_id:
            state.news_item = await self._repository.get_news_item(package.news_item_id)
        await self._load_existing_state(package, state, skip=kind)

        return await self._run_stage(stage, state, job_id=job_id, force=True)

    # --- internals ----------------------------------------------------------

    async def _run_stage(
        self,
        stage: Stage,
        state: PipelineState,
        *,
        job_id: str | None,
        force: bool = False,
    ) -> StageOutcome:
        package = state.package
        artifact = await self._repository.get_or_create_artifact(package.id, stage.kind)

        if not force and artifact.status is ArtifactStatus.READY:
            # Already done on an earlier attempt: reuse it rather than paying
            # for the same generation twice.
            version = await self._repository.current_version(artifact)
            if version is not None:
                self._remember(state, stage.kind, version.payload)
                logger.info(
                    "package.stage.reused", package_id=package.id, stage=stage.kind.value
                )
                return StageOutcome(kind=stage.kind, status=ArtifactStatus.READY, reused=True)

        await self._repository.mark_artifact_generating(artifact)
        definition = get_agent(stage.agent)
        inputs = stage.build_inputs(state, self._settings)

        try:
            result: AgentResult[BaseModel] = await self._runner.run(
                AgentRequest(
                    definition=definition,
                    inputs=inputs,
                    context=AgentContext(job_id=job_id, package_id=package.id),
                )
            )
        except MediaFlowError as error:
            # Never turned into a fake successful artifact: the failure is
            # recorded on the artifact and surfaced.
            await self._repository.mark_artifact_failed(
                artifact,
                {
                    "code": error.code.value,
                    "message": error.message,
                    "retryable": error.retryable,
                    "agent": stage.agent,
                    "failed_at": utcnow().isoformat(),
                },
            )
            logger.warning(
                "package.stage.failed",
                package_id=package.id,
                stage=stage.kind.value,
                error_code=error.code.value,
            )
            return StageOutcome(
                kind=stage.kind, status=ArtifactStatus.FAILED, error_code=error.code.value
            )

        await self._repository.add_version(
            artifact,
            payload=result.payload,
            schema_version=result.version,
            source=ArtifactSource.AI,
            agent_name=result.agent,
            # The provenance link: artifact version -> AI run -> raw output.
            ai_run_id=result.ai_run_ids[-1] if result.ai_run_ids else None,
        )
        self._remember(state, stage.kind, result.payload)

        logger.info(
            "package.stage.completed",
            package_id=package.id,
            stage=stage.kind.value,
            repair_attempts=result.repair_attempts,
            model=result.model,
        )
        return StageOutcome(
            kind=stage.kind,
            status=ArtifactStatus.READY,
            ai_run_ids=tuple(result.ai_run_ids),
        )

    async def _load_existing_state(
        self, package: Package, state: PipelineState, *, skip: ArtifactKind
    ) -> None:
        """Rebuild upstream context from persisted artifacts."""
        for kind, attribute in STATE_SETTERS.items():
            if kind is skip:
                continue
            artifact = await self._repository.get_artifact(package.id, kind)
            if artifact is None or artifact.status is not ArtifactStatus.READY:
                continue
            version = await self._repository.current_version(artifact)
            if version is not None:
                setattr(state, attribute, version.payload)

    @staticmethod
    def _remember(state: PipelineState, kind: ArtifactKind, payload: dict[str, Any]) -> None:
        attribute = STATE_SETTERS.get(kind)
        if attribute is not None:
            setattr(state, attribute, payload)

    @staticmethod
    def _final_status(outcomes: list[StageOutcome]) -> PackageStatus:
        if all(outcome.status is ArtifactStatus.READY for outcome in outcomes):
            return PackageStatus.COMPLETED
        if any(outcome.status is ArtifactStatus.READY for outcome in outcomes):
            return PackageStatus.PARTIAL
        return PackageStatus.FAILED

    async def _set_status(self, package: Package, status: PackageStatus) -> None:
        package.status = status
        await self._session.flush()

    async def _report_progress(self, progress: float, stage: str) -> None:
        if self._on_progress is not None:
            await self._on_progress(progress, stage)
