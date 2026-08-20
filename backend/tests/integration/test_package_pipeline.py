"""Package orchestration: pipeline, jobs, artifacts, idempotency, failure."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from tests.fixtures.agent_outputs import INVALID_OUTPUTS, VALID_OUTPUTS

from mediaflow.ai.providers.fake import FakeProvider
from mediaflow.core.config import Settings
from mediaflow.core.errors import (
    AIInvalidOutputError,
    AIQuotaExceededError,
    AIRateLimitedError,
    NotFoundError,
    ValidationError,
)
from mediaflow.db.models import (
    AIRun,
    Artifact,
    ArtifactKind,
    ArtifactStatus,
    ArtifactVersion,
    JobStatus,
    NewsItem,
    Package,
    PackageStatus,
    Source,
    SourceKind,
)
from mediaflow.db.session import Database
from mediaflow.jobs.worker import JobWorker
from mediaflow.modules.packages.repository import PackageRepository
from mediaflow.modules.packages.schemas import CreatePackageRequest
from mediaflow.modules.packages.service import PackageService

ALL_KINDS = [
    ArtifactKind.RESEARCH,
    ArtifactKind.OPPORTUNITY,
    ArtifactKind.SCRIPT,
    ArtifactKind.THUMBNAIL,
    ArtifactKind.SEO,
    ArtifactKind.UPLOAD_TIME,
]

#: Pipeline stage order, as the agents are actually invoked.
EXPECTED_ORDER = [
    "research",
    "opportunity",
    "script",
    "thumbnail",
    "seo",
    "upload_recommendation",
]

#: A well-formed ULID that is not in the database.
MISSING_ID = "0" * 26


@pytest.fixture
def ready_provider(ai_provider: FakeProvider) -> FakeProvider:
    """Every agent returns valid output."""
    for agent_name, payload in VALID_OUTPUTS.items():
        ai_provider.set_structured_response(payload, agent_name=agent_name)
    return ai_provider


@pytest.fixture
def worker(
    database: Database, settings: Settings, ready_provider: FakeProvider
) -> JobWorker:
    return JobWorker(database, settings, ready_provider)


async def seed_news_item(database: Database) -> NewsItem:
    async with database.session_factory() as session:
        source = Source(name="Example Wire", kind=SourceKind.NEWSAPI, category="policy")
        item = NewsItem(
            source=source,
            url="https://example.test/story",
            canonical_url="https://example.test/story",
            url_hash="hash-1",
            title="Regulator opens inquiry into chip export licensing",
            summary="A formal inquiry covers 18 months of export licences.",
            published_at=datetime(2026, 8, 19, 9, 0, tzinfo=UTC),
            ingested_at=datetime(2026, 8, 19, 9, 5, tzinfo=UTC),
            title_fingerprint="fp-1",
            category="policy",
        )
        session.add(item)
        await session.commit()
        await session.refresh(item)
        return item


async def create_package(
    database: Database, settings: Settings, **kwargs: object
) -> tuple[str, str]:
    async with database.session_factory() as session:
        service = PackageService(session, settings)
        package, job, _ = await service.create(CreatePackageRequest(**kwargs))
        await session.commit()
        return package.id, job.id


async def load_package(database: Database, package_id: str) -> Package:
    async with database.session_factory() as session:
        package = await PackageRepository(session).get(package_id)
        assert package is not None
        return package


# --- creation ---------------------------------------------------------------


async def test_a_package_can_be_created_from_a_news_item(
    database: Database, settings: Settings
) -> None:
    item = await seed_news_item(database)
    package_id, job_id = await create_package(database, settings, news_item_id=item.id)

    package = await load_package(database, package_id)
    assert package.headline == item.title
    assert package.news_item_id == item.id
    assert package.job_id == job_id
    assert package.status is PackageStatus.QUEUED


async def test_a_package_can_be_created_from_a_manual_headline(
    database: Database, settings: Settings
) -> None:
    package_id, _ = await create_package(
        database, settings, headline="A headline typed by hand"
    )
    package = await load_package(database, package_id)
    assert package.headline == "A headline typed by hand"
    assert package.news_item_id is None


async def test_creation_requires_a_news_item_or_a_headline(
    database: Database, settings: Settings
) -> None:
    async with database.session_factory() as session:
        with pytest.raises(ValidationError, match="news_item_id or headline"):
            await PackageService(session, settings).create(CreatePackageRequest())


async def test_creating_from_an_unknown_news_item_fails_before_any_work(
    database: Database, settings: Settings, ai_provider: FakeProvider
) -> None:
    async with database.session_factory() as session:
        with pytest.raises(NotFoundError):
            await PackageService(session, settings).create(
                CreatePackageRequest(news_item_id=MISSING_ID)
            )
    assert ai_provider.calls == []  # no quota spent


# --- the full pipeline ------------------------------------------------------


async def test_the_full_pipeline_runs_every_stage_in_order(
    database: Database, settings: Settings, ready_provider: FakeProvider, worker: JobWorker
) -> None:
    item = await seed_news_item(database)
    package_id, _ = await create_package(database, settings, news_item_id=item.id)

    job = await worker.run_once()

    assert job is not None
    assert job.status is JobStatus.SUCCEEDED
    assert [call.agent_name for call in ready_provider.calls] == EXPECTED_ORDER

    package = await load_package(database, package_id)
    assert package.status is PackageStatus.COMPLETED


async def test_every_agent_is_invoked_exactly_once_on_a_first_run(
    database: Database, settings: Settings, ready_provider: FakeProvider, worker: JobWorker
) -> None:
    await create_package(database, settings, headline="A headline")
    await worker.run_once()

    invocations = [call.agent_name for call in ready_provider.calls]
    assert sorted(invocations) == sorted(EXPECTED_ORDER)
    assert len(invocations) == len(set(invocations))


async def test_all_six_artifacts_are_persisted_with_a_version(
    database: Database, settings: Settings, worker: JobWorker
) -> None:
    await create_package(database, settings, headline="A headline")
    await worker.run_once()

    async with database.session_factory() as session:
        artifacts = list((await session.execute(select(Artifact))).scalars().all())
        versions = list((await session.execute(select(ArtifactVersion))).scalars().all())

    assert {artifact.kind for artifact in artifacts} == set(ALL_KINDS)
    assert all(artifact.status is ArtifactStatus.READY for artifact in artifacts)
    assert all(artifact.current_version_id is not None for artifact in artifacts)
    assert len(versions) == 6
    assert all(version.version == 1 for version in versions)


async def test_artifact_payloads_are_the_validated_agent_output(
    database: Database, settings: Settings, worker: JobWorker
) -> None:
    package_id, _ = await create_package(database, settings, headline="A headline")
    await worker.run_once()

    async with database.session_factory() as session:
        repository = PackageRepository(session)
        artifact = await repository.get_artifact(package_id, ArtifactKind.SEO)
        assert artifact is not None
        version = await repository.current_version(artifact)

    assert version is not None
    assert version.payload["title"] == VALID_OUTPUTS["seo"]["title"]


# --- provenance -------------------------------------------------------------


async def test_every_artifact_version_records_its_provenance(
    database: Database, settings: Settings, worker: JobWorker
) -> None:
    """package -> job -> agent -> AI run -> artifact version must be traceable."""
    _, job_id = await create_package(database, settings, headline="A headline")
    await worker.run_once()

    async with database.session_factory() as session:
        versions = list((await session.execute(select(ArtifactVersion))).scalars().all())
        runs = {run.id: run for run in (await session.execute(select(AIRun))).scalars().all()}

    for version in versions:
        assert version.agent_name
        assert version.schema_version
        assert version.ai_run_id is not None
        run = runs[version.ai_run_id]
        assert run.provider == "fake"
        assert run.model == "gemini-3.1-flash-lite"
        assert run.job_id == job_id
        # A prompt is never stored, only its fingerprint.
        assert run.prompt_hash
        assert "You are part of MediaFlow AI" not in str(run.request_payload)


# --- idempotency ------------------------------------------------------------


async def test_enqueuing_the_same_work_twice_returns_the_same_job(
    database: Database, settings: Settings
) -> None:
    """The idempotency key is what stops a double-clicked button paying twice."""
    from mediaflow.db.models import JobType

    package_id, job_id = await create_package(database, settings, headline="A headline")

    async with database.session_factory() as session:
        service = PackageService(session, settings)
        duplicate = await service.queue.enqueue(
            JobType.GENERATE_PACKAGE,
            {"package_id": package_id},
            idempotency_key=f"generate_package:{package_id}",
        )
        await session.commit()

    assert duplicate.id == job_id


async def test_a_completed_stage_is_reused_rather_than_regenerated(
    database: Database, settings: Settings, ready_provider: FakeProvider, worker: JobWorker
) -> None:
    """Re-running a finished pipeline must not spend quota again."""
    package_id, _ = await create_package(database, settings, headline="A headline")
    await worker.run_once()
    first_pass = len(ready_provider.calls)

    # Queue the same work again and run it.
    async with database.session_factory() as session:
        service = PackageService(session, settings)
        from mediaflow.db.models import JobType

        await service.queue.enqueue(
            JobType.GENERATE_PACKAGE,
            {"package_id": package_id},
            idempotency_key=f"generate_package:{package_id}:rerun",
        )
        await session.commit()

    job = await worker.run_once()

    assert job is not None and job.status is JobStatus.SUCCEEDED
    assert len(ready_provider.calls) == first_pass  # no new model calls
    assert all(stage["reused"] for stage in job.result["stages"])

    async with database.session_factory() as session:
        versions = list((await session.execute(select(ArtifactVersion))).scalars().all())
    assert len(versions) == 6  # no duplicate versions created


async def test_regeneration_adds_a_version_and_keeps_the_old_one(
    database: Database, settings: Settings, ready_provider: FakeProvider, worker: JobWorker
) -> None:
    package_id, _ = await create_package(database, settings, headline="A headline")
    await worker.run_once()

    async with database.session_factory() as session:
        service = PackageService(session, settings)
        await service.regenerate(package_id, ArtifactKind.THUMBNAIL)
        await session.commit()

    job = await worker.run_once()
    assert job is not None and job.status is JobStatus.SUCCEEDED

    async with database.session_factory() as session:
        repository = PackageRepository(session)
        artifact = await repository.get_artifact(package_id, ArtifactKind.THUMBNAIL)
        assert artifact is not None
        versions = await repository.list_versions(artifact.id)
        current = await repository.current_version(artifact)

    assert [version.version for version in versions] == [1, 2]
    assert current is not None and current.version == 2
    # History is preserved, not overwritten.
    assert versions[0].payload == VALID_OUTPUTS["thumbnail"]


async def test_regenerating_one_section_leaves_the_others_untouched(
    database: Database, settings: Settings, ready_provider: FakeProvider, worker: JobWorker
) -> None:
    package_id, _ = await create_package(database, settings, headline="A headline")
    await worker.run_once()
    ready_provider.calls.clear()

    async with database.session_factory() as session:
        service = PackageService(session, settings)
        await service.regenerate(package_id, ArtifactKind.SEO)
        await session.commit()
    await worker.run_once()

    assert [call.agent_name for call in ready_provider.calls] == ["seo"]

    async with database.session_factory() as session:
        versions = list((await session.execute(select(ArtifactVersion))).scalars().all())
    assert len(versions) == 7  # six originals plus one new SEO version


# --- failure handling -------------------------------------------------------


async def test_a_research_failure_fails_the_package_and_stops_the_pipeline(
    database: Database, settings: Settings, ready_provider: FakeProvider, worker: JobWorker
) -> None:
    ready_provider.queue_failure(
        AIQuotaExceededError("Gemini quota has been exceeded."),
        agent_name="research",
        times=1,
    )
    package_id, _ = await create_package(database, settings, headline="A headline")
    await worker.run_once()

    package = await load_package(database, package_id)
    assert package.status is PackageStatus.FAILED
    # Nothing downstream was attempted.
    assert [call.agent_name for call in ready_provider.calls] == ["research"]

    async with database.session_factory() as session:
        artifact = await PackageRepository(session).get_artifact(
            package_id, ArtifactKind.RESEARCH
        )
    assert artifact is not None
    assert artifact.status is ArtifactStatus.FAILED
    assert artifact.error["code"] == "AI_QUOTA_EXCEEDED"
    assert artifact.error["retryable"] is False


@pytest.mark.parametrize(
    ("agent_name", "kind"),
    [
        ("opportunity", ArtifactKind.OPPORTUNITY),
        ("script", ArtifactKind.SCRIPT),
        ("thumbnail", ArtifactKind.THUMBNAIL),
        ("seo", ArtifactKind.SEO),
        ("upload_recommendation", ArtifactKind.UPLOAD_TIME),
    ],
)
async def test_a_downstream_failure_yields_a_partial_package(
    database: Database,
    settings: Settings,
    ready_provider: FakeProvider,
    worker: JobWorker,
    agent_name: str,
    kind: ArtifactKind,
) -> None:
    """Earlier artifacts survive; the remaining stages still run."""
    ready_provider.queue_failure(
        AIQuotaExceededError("quota gone"), agent_name=agent_name, times=1
    )
    package_id, _ = await create_package(database, settings, headline="A headline")
    await worker.run_once()

    package = await load_package(database, package_id)
    assert package.status is PackageStatus.PARTIAL

    async with database.session_factory() as session:
        repository = PackageRepository(session)
        failed = await repository.get_artifact(package_id, kind)
        research = await repository.get_artifact(package_id, ArtifactKind.RESEARCH)

    assert failed is not None and failed.status is ArtifactStatus.FAILED
    assert research is not None and research.status is ArtifactStatus.READY
    assert research.current_version_id is not None


async def test_a_failed_stage_never_becomes_a_fake_successful_artifact(
    database: Database, settings: Settings, ready_provider: FakeProvider, worker: JobWorker
) -> None:
    ready_provider.queue_failure(AIQuotaExceededError("quota"), agent_name="script", times=1)
    package_id, _ = await create_package(database, settings, headline="A headline")
    await worker.run_once()

    async with database.session_factory() as session:
        repository = PackageRepository(session)
        artifact = await repository.get_artifact(package_id, ArtifactKind.SCRIPT)
        assert artifact is not None
        version = await repository.current_version(artifact)

    assert artifact.current_version_id is None
    assert version is None


async def test_malformed_output_is_repaired_by_the_existing_mechanism(
    database: Database, settings: Settings, ready_provider: FakeProvider, worker: JobWorker
) -> None:
    ready_provider.set_structured_sequence(
        [INVALID_OUTPUTS["seo"], VALID_OUTPUTS["seo"]], agent_name="seo"
    )
    package_id, _ = await create_package(database, settings, headline="A headline")
    await worker.run_once()

    package = await load_package(database, package_id)
    assert package.status is PackageStatus.COMPLETED

    async with database.session_factory() as session:
        runs = list(
            (await session.execute(select(AIRun).where(AIRun.agent_name == "seo")))
            .scalars()
            .all()
        )
    assert len(runs) == 2  # the rejection and the correction are both on the ledger


async def test_unrepairable_output_fails_that_stage_only(
    database: Database, settings: Settings, ready_provider: FakeProvider, worker: JobWorker
) -> None:
    ready_provider.set_structured_response(INVALID_OUTPUTS["thumbnail"], agent_name="thumbnail")
    package_id, _ = await create_package(database, settings, headline="A headline")
    await worker.run_once()

    package = await load_package(database, package_id)
    assert package.status is PackageStatus.PARTIAL

    async with database.session_factory() as session:
        artifact = await PackageRepository(session).get_artifact(
            package_id, ArtifactKind.THUMBNAIL
        )
    assert artifact is not None
    assert artifact.error["code"] == AIInvalidOutputError("x").code.value


async def test_a_retryable_provider_failure_leaves_the_stage_recoverable(
    database: Database, settings: Settings, ready_provider: FakeProvider, worker: JobWorker
) -> None:
    """The stage fails this run, then succeeds when the pipeline is re-run."""
    ready_provider.queue_failure(AIRateLimitedError("429"), agent_name="seo", times=1)
    package_id, _ = await create_package(database, settings, headline="A headline")
    await worker.run_once()

    async with database.session_factory() as session:
        artifact = await PackageRepository(session).get_artifact(package_id, ArtifactKind.SEO)
        assert artifact is not None
        assert artifact.status is ArtifactStatus.FAILED
        assert artifact.error["retryable"] is True

        from mediaflow.db.models import JobType

        service = PackageService(session, settings)
        await service.queue.enqueue(
            JobType.GENERATE_PACKAGE,
            {"package_id": package_id},
            idempotency_key=f"retry:{package_id}",
        )
        await session.commit()

    await worker.run_once()

    async with database.session_factory() as session:
        repository = PackageRepository(session)
        artifact = await repository.get_artifact(package_id, ArtifactKind.SEO)
        assert artifact is not None
        assert artifact.status is ArtifactStatus.READY

    package = await load_package(database, package_id)
    assert package.status is PackageStatus.COMPLETED


async def test_a_job_stays_inspectable_after_a_handler_failure(
    database: Database, settings: Settings, worker: JobWorker
) -> None:
    async with database.session_factory() as session:
        from mediaflow.db.models import JobType

        service = PackageService(session, settings)
        job = await service.queue.enqueue(
            JobType.GENERATE_PACKAGE, {"package_id": MISSING_ID}
        )
        await session.commit()
        job_id = job.id

    await worker.run_once()

    async with database.session_factory() as session:
        from mediaflow.jobs.queue import DatabaseJobQueue

        failed = await DatabaseJobQueue(session).get(job_id)

    assert failed is not None
    assert failed.status is JobStatus.FAILED
    assert failed.error["code"] == "NOT_FOUND"
    assert failed.attempts >= 1
    assert "Traceback" not in str(failed.error)


# --- persistence ------------------------------------------------------------


async def test_everything_survives_a_new_database_connection(
    database: Database, settings: Settings, worker: JobWorker
) -> None:
    """Nothing is held in memory: a fresh session sees the whole package."""
    package_id, job_id = await create_package(database, settings, headline="A headline")
    await worker.run_once()

    async with database.session_factory() as session:
        service = PackageService(session, settings)
        workspace = await service.workspace(package_id)

    assert workspace.status is PackageStatus.COMPLETED
    assert workspace.id == package_id
    assert len(workspace.artifacts) == 6
    assert workspace.job is not None and workspace.job.id == job_id
    assert workspace.research is not None
    assert workspace.analysis is not None
    assert workspace.script is not None
    assert workspace.thumbnail is not None
    assert workspace.seo is not None
    assert workspace.upload_time is not None
