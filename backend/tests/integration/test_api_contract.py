"""API contract: health, status, error envelope, and unbuilt endpoints."""

from __future__ import annotations

import pytest
from httpx import AsyncClient


async def test_health_reports_ok(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"]


async def test_every_response_carries_a_correlation_id(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health")
    assert response.headers["X-Request-Id"]


async def test_supplied_correlation_id_is_adopted(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health", headers={"X-Request-Id": "from-the-proxy"})
    assert response.headers["X-Request-Id"] == "from-the-proxy"


async def test_system_status_reports_database_and_ai_configuration(client: AsyncClient) -> None:
    response = await client.get("/api/v1/system/status")
    assert response.status_code == 200
    body = response.json()
    assert body["database"]["ok"] is True
    assert set(body["ai"]["models"]) == {"fast", "quality", "creative", "grounded"}
    assert body["jobs"] == {"queued": 0, "running": 0, "failed_24h": 0}
    assert body["content"]["news_items"] == 0
    assert body["content"]["last_ingest_at"] is None


async def test_system_config_is_redacted(client: AsyncClient) -> None:
    body = (await client.get("/api/v1/system/config")).json()
    assert body["gemini_api_key"] in (None, "***set***")
    assert body["internal_api_secret"] in (None, "***set***")


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/api/v1/sources"),
        ("patch", "/api/v1/sources/abc"),
        ("delete", "/api/v1/sources/abc"),
    ],
)
async def test_documented_but_unbuilt_endpoints_fail_loudly(
    client: AsyncClient, method: str, path: str
) -> None:
    """An unbuilt route must say so, never return an empty success.

    Endpoints left this list as their phase landed: /ai/runs in Phase 4,
    news in Phase 6, packages and jobs in Phase 10, opportunities in
    Phase 12, export in Phase 14 — each covered by its own test module.

    What remains is manual source management, which is only needed once
    RSS-style feeds arrive; NewsAPI outlets are created during ingestion.
    """
    # POST and PATCH validate a body first, so one is supplied; the point of
    # the test is the handler behind it, not request validation.
    call = getattr(client, method)
    response = (
        await call(path, json={"name": "Example", "kind": "rss"})
        if method in ("post", "patch")
        else await call(path)
    )

    assert response.status_code == 501
    error = response.json()["error"]
    assert error["code"] == "NOT_IMPLEMENTED"
    assert error["details"]["phase"]


async def test_unknown_route_returns_the_structured_envelope(client: AsyncClient) -> None:
    response = await client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


async def test_request_validation_failure_is_structured(client: AsyncClient) -> None:
    response = await client.post("/api/v1/sources", content=b"not json")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


async def test_openapi_schema_is_generated(client: AsyncClient) -> None:
    schema = (await client.get("/openapi.json")).json()
    assert "/api/v1/health" in schema["paths"]
