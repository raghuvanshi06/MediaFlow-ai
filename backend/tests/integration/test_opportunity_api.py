"""Opportunity persistence, recalculation, ranking and the dashboard API."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from mediaflow.core.config import Settings
from mediaflow.db.models import (
    NewsItem,
    Opportunity,
    OpportunityStatus,
    Source,
    SourceKind,
)
from mediaflow.db.session import Database
from mediaflow.modules.opportunity.service import OpportunityService

NOW = datetime(2026, 8, 20, 12, 0, tzinfo=UTC)
MISSING_ID = "0" * 26


async def seed_story(
    database: Database,
    *,
    title: str = "Regulator opens inquiry",
    category: str = "technology",
    age_hours: float = 4.0,
    outlets: int = 1,
    mentions: int = 3,
    source_weight: float = 1.0,
    cluster_key: str | None = None,
) -> list[NewsItem]:
    """Create a story, optionally carried by several outlets in one cluster."""
    created: list[NewsItem] = []
    async with database.session_factory() as session:
        for index in range(outlets):
            source = Source(
                name=f"Outlet {index} {title[:12]}",
                kind=SourceKind.NEWSAPI,
                weight=source_weight,
            )
            item = NewsItem(
                source=source,
                url=f"https://example.test/{title[:8]}-{index}",
                canonical_url=f"https://example.test/{title[:8]}-{index}",
                url_hash=f"hash-{title[:8]}-{index}",
                title=title,
                summary="A formal inquiry has been opened.",
                published_at=NOW - timedelta(hours=age_hours),
                ingested_at=NOW,
                title_fingerprint=f"fp-{title[:8]}",
                cluster_key=cluster_key or f"cluster-{title[:8]}",
                category=category,
                mention_count=mentions,
                source_count=outlets,
            )
            session.add(item)
            created.append(item)
        await session.commit()
        for item in created:
            await session.refresh(item)
    return created


async def score_all(database: Database, settings: Settings, *, now: datetime = NOW) -> int:
    async with database.session_factory() as session:
        count = await OpportunityService(session, settings).recalculate_all(now=now)
        await session.commit()
        return count


async def opportunity_rows(database: Database) -> list[Opportunity]:
    async with database.session_factory() as session:
        result = await session.execute(select(Opportunity))
        return list(result.scalars().all())


# --- persistence ------------------------------------------------------------


async def test_scoring_persists_one_authoritative_row_per_news_item(
    database: Database, settings: Settings
) -> None:
    items = await seed_story(database, outlets=3)
    await score_all(database, settings)

    rows = await opportunity_rows(database)
    assert len(rows) == len(items)
    assert {row.news_item_id for row in rows} == {item.id for item in items}


async def test_rescoring_updates_in_place_and_never_duplicates(
    database: Database, settings: Settings
) -> None:
    await seed_story(database)
    await score_all(database, settings)
    await score_all(database, settings)
    await score_all(database, settings)

    async with database.session_factory() as session:
        total = (
            await session.execute(select(func.count()).select_from(Opportunity))
        ).scalar_one()
    assert total == 1


async def test_a_rerun_with_the_same_clock_produces_identical_values(
    database: Database, settings: Settings
) -> None:
    """The determinism guarantee, end to end through persistence."""
    await seed_story(database, outlets=2)
    await score_all(database, settings)
    first = {row.news_item_id: row.opportunity_score for row in await opportunity_rows(database)}

    await score_all(database, settings)
    second = {
        row.news_item_id: row.opportunity_score for row in await opportunity_rows(database)
    }
    assert first == second


async def test_every_persisted_row_carries_bands_reasons_and_a_window(
    database: Database, settings: Settings
) -> None:
    await seed_story(database)
    await score_all(database, settings)
    row = (await opportunity_rows(database))[0]

    assert row.predicted_views_p10 <= row.predicted_views_p50 <= row.predicted_views_p90
    assert (
        row.predicted_subscribers_p10
        <= row.predicted_subscribers
        <= row.predicted_subscribers_p90
    )
    assert row.predicted_ctr_p10 <= row.predicted_ctr <= row.predicted_ctr_p90
    assert (
        row.predicted_watch_time_p10
        <= row.predicted_watch_time_sec
        <= row.predicted_watch_time_p90
    )
    assert row.reasons
    assert row.upload_window_start is not None and row.upload_window_end is not None
    assert row.features["upload_window_label"]
    assert row.profile_version == "default_v1"


# --- recalculation ----------------------------------------------------------


async def test_a_new_outlet_changes_the_score_deterministically(
    database: Database, settings: Settings
) -> None:
    """More coverage changes breadth and competition for the whole cluster."""
    await seed_story(database, outlets=1, cluster_key="shared")
    await score_all(database, settings)
    before = (await opportunity_rows(database))[0].opportunity_score

    await seed_story(
        database, title="Regulator opens inquiry too", outlets=2, cluster_key="shared"
    )
    async with database.session_factory() as session:
        await OpportunityService(session, settings).recalculate_for_cluster(
            "shared", now=NOW
        )
        await session.commit()

    rows = await opportunity_rows(database)
    updated = next(row for row in rows if row.opportunity_score != before)
    assert updated.features["source_count"] == 3


async def test_a_dismissed_opportunity_stays_dismissed_across_a_rescore(
    database: Database, settings: Settings
) -> None:
    """A rescore updates numbers, never decisions."""
    await seed_story(database)
    await score_all(database, settings)
    row = (await opportunity_rows(database))[0]

    async with database.session_factory() as session:
        await OpportunityService(session, settings).dismiss(row.id)
        await session.commit()

    await score_all(database, settings, now=NOW + timedelta(hours=1))
    assert (await opportunity_rows(database))[0].status is OpportunityStatus.DISMISSED


async def test_creating_a_package_marks_the_opportunity_as_packaged(
    database: Database, settings: Settings
) -> None:
    items = await seed_story(database)
    await score_all(database, settings)

    from mediaflow.modules.packages.schemas import CreatePackageRequest
    from mediaflow.modules.packages.service import PackageService

    async with database.session_factory() as session:
        await PackageService(session, settings).create(
            CreatePackageRequest(news_item_id=items[0].id)
        )
        await session.commit()

    assert (await opportunity_rows(database))[0].status is OpportunityStatus.PACKAGED


# --- ranking ----------------------------------------------------------------


async def test_the_feed_is_ranked_by_score_and_is_stable(
    client: AsyncClient, database: Database, settings: Settings
) -> None:
    await seed_story(database, title="Fresh AI breakthrough", category="ai", age_hours=0.5)
    await seed_story(database, title="Old sports result", category="sports", age_hours=200)
    await seed_story(database, title="Mid finance story", category="finance", age_hours=8)
    await score_all(database, settings)

    first = (await client.get("/api/v1/dashboard/feed")).json()
    second = (await client.get("/api/v1/dashboard/feed")).json()

    scores = [item["opportunity"]["opportunity_score"] for item in first["items"]]
    assert scores == sorted(scores, reverse=True)
    assert first["items"][0]["opportunity"]["headline"] == "Fresh AI breakthrough"
    assert [item["rank"] for item in first["items"]] == [1, 2, 3]
    # Identical data must produce an identical order.
    assert [item["opportunity"]["id"] for item in first["items"]] == [
        item["opportunity"]["id"] for item in second["items"]
    ]


async def test_dismissed_opportunities_leave_the_feed(
    client: AsyncClient, database: Database, settings: Settings
) -> None:
    await seed_story(database)
    await score_all(database, settings)
    listed = (await client.get("/api/v1/opportunities")).json()
    target = listed["items"][0]["id"]

    await client.post(f"/api/v1/opportunities/{target}/dismiss")

    assert (await client.get("/api/v1/opportunities")).json()["total"] == 0


# --- API --------------------------------------------------------------------


async def test_the_list_endpoint_returns_the_full_scored_shape(
    client: AsyncClient, database: Database, settings: Settings
) -> None:
    await seed_story(database, outlets=2)
    await score_all(database, settings)

    body = (await client.get("/api/v1/opportunities?limit=20")).json()
    item = body["items"][0]

    for field in (
        "opportunity_score",
        "subscriber_score",
        "urgency",
        "confidence",
        "viral_chance",
    ):
        assert 0.0 <= item[field] <= 100.0

    assert item["competition_verdict"] in {"LOW", "MEDIUM", "HIGH"}
    assert item["competition_detail"] in {
        "wide_open",
        "low",
        "moderate",
        "high",
        "saturated",
    }
    for band in (
        "predicted_views",
        "predicted_subscribers",
        "predicted_ctr",
        "predicted_watch_time",
    ):
        assert item[band]["low"] <= item[band]["expected"] <= item[band]["high"]

    assert item["upload_window"]["start"] and item["upload_window"]["label"]
    assert item["reasons"]
    assert item["profile_version"] == "default_v1"


async def test_top_and_min_score_filters(
    client: AsyncClient, database: Database, settings: Settings
) -> None:
    await seed_story(database, title="Fresh AI breakthrough", category="ai", age_hours=0.5)
    await seed_story(database, title="Old sports result", category="sports", age_hours=300)
    await score_all(database, settings)

    top = (await client.get("/api/v1/opportunities/top?limit=1")).json()
    assert len(top["items"]) == 1

    filtered = (await client.get("/api/v1/opportunities?min_score=99")).json()
    assert filtered["total"] == 0


async def test_a_single_opportunity_can_be_fetched(
    client: AsyncClient, database: Database, settings: Settings
) -> None:
    await seed_story(database)
    await score_all(database, settings)
    listed = (await client.get("/api/v1/opportunities")).json()["items"][0]

    fetched = (await client.get(f"/api/v1/opportunities/{listed['id']}")).json()
    assert fetched["id"] == listed["id"]
    assert fetched["headline"] == "Regulator opens inquiry"


async def test_an_unknown_opportunity_uses_the_structured_envelope(
    client: AsyncClient,
) -> None:
    response = await client.get(f"/api/v1/opportunities/{MISSING_ID}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


async def test_rescore_endpoint_scores_everything_without_calling_a_model(
    client: AsyncClient, database: Database, settings: Settings, ai_provider
) -> None:
    await seed_story(database, outlets=2)

    body = (await client.post("/api/v1/opportunities/rescore", json={})).json()

    assert body["scored"] == 2
    assert body["profile_version"] == "default_v1"
    # The engine is arithmetic; nothing here may reach the provider.
    assert ai_provider.calls == []


@pytest.mark.parametrize(
    "payload", [{"limit": 0}, {"limit": 5000}, {"unknown_field": 1}]
)
async def test_rescore_rejects_invalid_parameters(
    client: AsyncClient, payload: dict[str, object]
) -> None:
    response = await client.post("/api/v1/opportunities/rescore", json=payload)
    assert response.status_code == 400


# --- dashboard --------------------------------------------------------------


async def test_dashboard_stats_summarises_the_whole_system(
    client: AsyncClient, database: Database, settings: Settings
) -> None:
    await seed_story(database, outlets=2)
    await score_all(database, settings)

    body = (await client.get("/api/v1/dashboard/stats")).json()

    assert body["counts"]["news_items"] == 2
    assert body["counts"]["opportunities"] == 2
    assert body["counts"]["packages"] == 0
    assert body["top_opportunity"] is not None
    assert 0 <= body["average_opportunity_score"] <= 100
    assert body["profile_version"] == "default_v1"
    assert body["ai"]["provider"] == "fake"
    # Summed estimates stay bands.
    totals = body["totals"]["predicted_views"]
    assert totals["low"] <= totals["expected"] <= totals["high"]


async def test_dashboard_stats_is_empty_but_valid_before_any_data(
    client: AsyncClient,
) -> None:
    body = (await client.get("/api/v1/dashboard/stats")).json()
    assert body["counts"]["opportunities"] == 0
    assert body["top_opportunity"] is None
    assert body["average_opportunity_score"] == 0.0


async def test_the_ingest_endpoint_scores_what_it_ingests(
    client: AsyncClient, news_source, ai_provider
) -> None:
    """Ingestion feeds the engine directly; no model is involved."""
    ingested = (await client.post("/api/v1/news/ingest", json={"page_size": 3})).json()
    assert ingested["inserted"] == 3

    feed = (await client.get("/api/v1/dashboard/feed")).json()
    assert feed["total"] == 3
    assert all(item["opportunity"]["opportunity_score"] >= 0 for item in feed["items"])
    assert ai_provider.calls == []


# --- workspace integration --------------------------------------------------


async def test_the_workspace_shows_engine_scores_beside_the_advisory_artifact(
    client: AsyncClient, database: Database, settings: Settings
) -> None:
    """Both coexist: the engine decides, the agent explains."""
    items = await seed_story(database)
    await score_all(database, settings)

    created = (
        await client.post("/api/v1/packages", json={"news_item_id": items[0].id})
    ).json()
    workspace = (await client.get(f"/api/v1/packages/{created['package_id']}")).json()

    assert workspace["opportunity"] is not None
    assert workspace["opportunity"]["profile_version"] == "default_v1"
    assert workspace["opportunity"]["competition_verdict"] in {"LOW", "MEDIUM", "HIGH"}
    # The advisory artifact has not been generated yet, and that is fine.
    assert workspace["analysis"] is None


async def test_a_manual_package_has_no_engine_opportunity(client: AsyncClient) -> None:
    created = (
        await client.post("/api/v1/packages", json={"headline": "Typed by hand"})
    ).json()
    workspace = (await client.get(f"/api/v1/packages/{created['package_id']}")).json()
    assert workspace["opportunity"] is None
