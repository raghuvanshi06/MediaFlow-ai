"""Package API: creation, workspace, status, artifacts, history, security."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from tests.fixtures.agent_outputs import VALID_OUTPUTS

from mediaflow.ai.providers.fake import FakeProvider
from mediaflow.core.config import Settings
from mediaflow.core.errors import AIQuotaExceededError
from mediaflow.db.session import Database
from mediaflow.jobs.worker import JobWorker

MISSING_ID = "0" * 26


@pytest.fixture
def ready_provider(ai_provider: FakeProvider) -> FakeProvider:
    for agent_name, payload in VALID_OUTPUTS.items():
        ai_provider.set_structured_response(payload, agent_name=agent_name)
    return ai_provider


@pytest.fixture
def worker(
    database: Database, settings: Settings, ready_provider: FakeProvider
) -> JobWorker:
    return JobWorker(database, settings, ready_provider)


async def create(client: AsyncClient, **body: object) -> dict:
    response = await client.post("/api/v1/packages", json=body or {"headline": "A headline"})
    assert response.status_code == 202, response.text
    return response.json()


# --- creation ---------------------------------------------------------------


async def test_creation_returns_the_package_and_its_job(client: AsyncClient) -> None:
    body = await create(client, headline="Regulator opens inquiry")
    assert body["package_id"]
    assert body["job_id"]
    assert body["status"] == "queued"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"headline": ""},
        {"headline": "A headline", "unknown_field": 1},
        {"headline": "A headline", "format": "not-a-format"},
        {"headline": "x" * 600},
    ],
)
async def test_invalid_creation_requests_are_rejected_without_spending_quota(
    client: AsyncClient, ai_provider: FakeProvider, payload: dict[str, object]
) -> None:
    response = await client.post("/api/v1/packages", json=payload)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert ai_provider.calls == []


async def test_creating_from_an_unknown_news_item_is_a_404(client: AsyncClient) -> None:
    response = await client.post("/api/v1/packages", json={"news_item_id": MISSING_ID})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


# --- workspace --------------------------------------------------------------


async def test_the_workspace_payload_carries_every_typed_section(
    client: AsyncClient, worker: JobWorker
) -> None:
    created = await create(client, headline="Regulator opens inquiry")
    await worker.run_once()

    body = (await client.get(f"/api/v1/packages/{created['package_id']}")).json()

    assert body["id"] == created["package_id"]
    assert body["headline"] == "Regulator opens inquiry"
    assert body["status"] == "completed"
    assert body["job"]["status"] == "succeeded"
    assert len(body["artifacts"]) == 6

    assert body["research"]["key_facts"]
    assert body["analysis"]["opportunity_score"] == 68.0
    assert body["script"]["hook"]["text"]
    assert body["thumbnail"]["colors"]
    assert body["seo"]["title"]
    assert body["upload_time"]["recommended_time"]


async def test_every_artifact_reports_its_provenance(
    client: AsyncClient, worker: JobWorker
) -> None:
    created = await create(client)
    await worker.run_once()

    body = (await client.get(f"/api/v1/packages/{created['package_id']}")).json()
    for artifact in body["artifacts"]:
        assert artifact["status"] == "ready"
        provenance = artifact["provenance"]
        assert provenance["version"] == 1
        assert provenance["source"] == "ai"
        assert provenance["agent_name"]
        assert provenance["ai_run_id"]


async def test_the_status_endpoint_is_a_lighter_polling_shape(
    client: AsyncClient, worker: JobWorker
) -> None:
    created = await create(client)

    before = (await client.get(f"/api/v1/packages/{created['package_id']}/status")).json()
    assert before["status"] == "queued"
    assert before["job"]["status"] == "queued"
    assert "sections" not in before

    await worker.run_once()

    after = (await client.get(f"/api/v1/packages/{created['package_id']}/status")).json()
    assert after["status"] == "completed"
    assert after["job"]["progress"] == 1.0


async def test_an_unknown_package_returns_the_structured_envelope(
    client: AsyncClient,
) -> None:
    response = await client.get(f"/api/v1/packages/{MISSING_ID}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
    assert "Traceback" not in response.text


# --- artifacts --------------------------------------------------------------


async def test_artifacts_can_be_listed_and_fetched_individually(
    client: AsyncClient, worker: JobWorker
) -> None:
    created = await create(client)
    await worker.run_once()
    package_id = created["package_id"]

    listed = (await client.get(f"/api/v1/packages/{package_id}/artifacts")).json()
    assert {item["kind"] for item in listed} == {
        "research",
        "opportunity",
        "script",
        "thumbnail",
        "seo",
        "upload_time",
    }

    seo = (await client.get(f"/api/v1/packages/{package_id}/artifacts/seo")).json()
    assert seo["version"] == 1
    assert seo["source"] == "ai"
    assert seo["payload"]["title"] == VALID_OUTPUTS["seo"]["title"]


async def test_a_user_edit_becomes_a_new_version_and_keeps_the_original(
    client: AsyncClient, worker: JobWorker
) -> None:
    created = await create(client)
    await worker.run_once()
    package_id = created["package_id"]

    edited = {**VALID_OUTPUTS["seo"], "title": "A title I wrote myself"}
    response = await client.put(
        f"/api/v1/packages/{package_id}/artifacts/seo", json=edited
    )

    assert response.status_code == 200
    assert response.json()["version"] == 2
    assert response.json()["source"] == "user"

    versions = (
        await client.get(f"/api/v1/packages/{package_id}/artifacts/seo/versions")
    ).json()
    assert [version["version"] for version in versions] == [1, 2]
    assert versions[0]["payload"]["title"] == VALID_OUTPUTS["seo"]["title"]


async def test_an_invalid_edit_is_rejected(client: AsyncClient, worker: JobWorker) -> None:
    created = await create(client)
    await worker.run_once()
    response = await client.put(
        f"/api/v1/packages/{created['package_id']}/artifacts/seo",
        json={"title": "Missing every other field"},
    )
    assert response.status_code == 400


async def test_regeneration_queues_a_job_for_one_section_only(
    client: AsyncClient, worker: JobWorker, ready_provider: FakeProvider
) -> None:
    created = await create(client)
    await worker.run_once()
    package_id = created["package_id"]
    ready_provider.calls.clear()

    response = await client.post(
        f"/api/v1/packages/{package_id}/artifacts/thumbnail/regenerate"
    )
    assert response.status_code == 202
    await worker.run_once()

    assert [call.agent_name for call in ready_provider.calls] == ["thumbnail"]
    versions = (
        await client.get(f"/api/v1/packages/{package_id}/artifacts/thumbnail/versions")
    ).json()
    assert len(versions) == 2


# --- history ----------------------------------------------------------------


async def test_packages_are_listed_newest_first_and_remain_retrievable(
    client: AsyncClient, worker: JobWorker
) -> None:
    first = await create(client, headline="Older story")
    await worker.run_once()
    second = await create(client, headline="Newer story")
    await worker.run_once()

    listing = (await client.get("/api/v1/packages")).json()
    assert [item["id"] for item in listing["items"]] == [
        second["package_id"],
        first["package_id"],
    ]
    assert listing["total"] == 2
    assert all(item["status"] == "completed" for item in listing["items"])

    # A completed package stays fully retrievable afterwards.
    reopened = (await client.get(f"/api/v1/packages/{first['package_id']}")).json()
    assert reopened["research"] is not None


async def test_history_supports_search_and_starring(
    client: AsyncClient, worker: JobWorker
) -> None:
    created = await create(client, headline="Regulator opens inquiry")
    await create(client, headline="Steel tariffs raised")

    found = (await client.get("/api/v1/packages?q=tariffs")).json()
    assert [item["headline"] for item in found["items"]] == ["Steel tariffs raised"]

    await client.patch(
        f"/api/v1/packages/{created['package_id']}", json={"starred": True}
    )
    starred = (await client.get("/api/v1/packages?starred=true")).json()
    assert [item["id"] for item in starred["items"]] == [created["package_id"]]


async def test_deletion_is_soft_so_a_package_is_never_actually_lost(
    client: AsyncClient, worker: JobWorker, database: Database
) -> None:
    created = await create(client)
    await worker.run_once()
    package_id = created["package_id"]

    assert (await client.delete(f"/api/v1/packages/{package_id}")).status_code == 204
    assert (await client.get(f"/api/v1/packages/{package_id}")).status_code == 404
    assert (await client.get("/api/v1/packages")).json()["total"] == 0

    from mediaflow.modules.packages.repository import PackageRepository

    async with database.session_factory() as session:
        still_there = await PackageRepository(session).get(package_id, include_deleted=True)
    assert still_there is not None
    assert len(still_there.artifacts) == 6


# --- jobs -------------------------------------------------------------------


async def test_a_job_can_be_inspected_through_the_api(
    client: AsyncClient, worker: JobWorker
) -> None:
    created = await create(client)
    await worker.run_once()

    job = (await client.get(f"/api/v1/jobs/{created['job_id']}")).json()
    assert job["status"] == "succeeded"
    assert job["type"] == "generate_package"
    assert job["progress"] == 1.0
    assert len(job["result"]["stages"]) == 6


async def test_a_failed_job_remains_inspectable_with_its_error(
    client: AsyncClient, worker: JobWorker, ready_provider: FakeProvider
) -> None:
    ready_provider.queue_failure(
        AIQuotaExceededError("Gemini quota has been exceeded."),
        agent_name="research",
        times=1,
    )
    created = await create(client)
    await worker.run_once()

    package = (await client.get(f"/api/v1/packages/{created['package_id']}")).json()
    assert package["status"] == "failed"

    research = next(
        artifact for artifact in package["artifacts"] if artifact["kind"] == "research"
    )
    assert research["status"] == "failed"
    assert research["error"]["code"] == "AI_QUOTA_EXCEEDED"
    assert research["error"]["retryable"] is False


async def test_a_queued_job_can_be_cancelled(client: AsyncClient) -> None:
    created = await create(client)
    cancelled = await client.post(f"/api/v1/jobs/{created['job_id']}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    again = await client.post(f"/api/v1/jobs/{created['job_id']}/cancel")
    assert again.status_code == 409


# --- security ---------------------------------------------------------------


async def test_no_package_response_exposes_a_prompt_or_a_credential(
    client: AsyncClient, worker: JobWorker
) -> None:
    created = await create(client)
    await worker.run_once()
    package_id = created["package_id"]

    for path in (
        f"/api/v1/packages/{package_id}",
        f"/api/v1/packages/{package_id}/artifacts",
        f"/api/v1/packages/{package_id}/artifacts/seo",
        f"/api/v1/jobs/{created['job_id']}",
    ):
        text = (await client.get(path)).text
        assert "You are part of MediaFlow AI" not in text
        assert "system_prompt" not in text
        assert "prompt_template" not in text
        assert "gemini_api_key" not in text


# --- duplicate handling -----------------------------------------------------


async def seed_news_item(database: Database) -> str:
    from datetime import UTC, datetime

    from mediaflow.db.models import NewsItem, Source, SourceKind

    async with database.session_factory() as session:
        item = NewsItem(
            source=Source(name="Example Wire", kind=SourceKind.NEWSAPI),
            url="https://example.test/story",
            canonical_url="https://example.test/story",
            url_hash="hash-1",
            title="Regulator opens inquiry into chip export licensing",
            summary="A formal inquiry covers 18 months of export licences.",
            published_at=datetime(2026, 8, 19, 9, 0, tzinfo=UTC),
            ingested_at=datetime(2026, 8, 19, 9, 5, tzinfo=UTC),
            title_fingerprint="fp-1",
        )
        session.add(item)
        await session.commit()
        return item.id


async def test_a_news_item_is_not_packaged_twice_by_accident(
    client: AsyncClient, database: Database, worker: JobWorker
) -> None:
    """The second request returns the existing package, not a duplicate."""
    news_item_id = await seed_news_item(database)

    first = await create(client, news_item_id=news_item_id)
    await worker.run_once()
    second = await create(client, news_item_id=news_item_id)

    assert first["reused"] is False
    assert second["reused"] is True
    assert second["package_id"] == first["package_id"]
    assert (await client.get("/api/v1/packages")).json()["total"] == 1


async def test_force_regenerate_builds_a_second_package(
    client: AsyncClient, database: Database, worker: JobWorker
) -> None:
    news_item_id = await seed_news_item(database)

    first = await create(client, news_item_id=news_item_id)
    await worker.run_once()
    second = await create(client, news_item_id=news_item_id, force_regenerate=True)
    await worker.run_once()

    assert second["reused"] is False
    assert second["package_id"] != first["package_id"]

    listing = (await client.get("/api/v1/packages")).json()
    assert listing["total"] == 2
    # The original survives untouched.
    original = (await client.get(f"/api/v1/packages/{first['package_id']}")).json()
    assert original["status"] == "completed"


async def test_a_package_created_from_a_news_item_uses_its_headline(
    client: AsyncClient, database: Database
) -> None:
    news_item_id = await seed_news_item(database)
    created = await create(client, news_item_id=news_item_id)

    body = (await client.get(f"/api/v1/packages/{created['package_id']}")).json()
    assert body["headline"] == "Regulator opens inquiry into chip export licensing"
    assert body["news_item_id"] == news_item_id


async def test_a_deleted_package_does_not_block_a_new_one(
    client: AsyncClient, database: Database, worker: JobWorker
) -> None:
    news_item_id = await seed_news_item(database)

    first = await create(client, news_item_id=news_item_id)
    await worker.run_once()
    await client.delete(f"/api/v1/packages/{first['package_id']}")

    second = await create(client, news_item_id=news_item_id)
    assert second["reused"] is False
    assert second["package_id"] != first["package_id"]
