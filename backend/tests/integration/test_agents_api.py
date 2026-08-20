"""Agent execution endpoints."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from tests.fixtures.agent_outputs import INVALID_OUTPUTS, VALID_OUTPUTS

from mediaflow.ai.providers.fake import FakeProvider
from mediaflow.core.errors import AIQuotaExceededError

#: endpoint path -> (agent name, minimal valid request body)
ENDPOINTS: dict[str, tuple[str, dict[str, object]]] = {
    "research": ("research", {"headline": "Regulator opens inquiry"}),
    "opportunity": ("opportunity", {"headline": "Regulator opens inquiry"}),
    "script": ("script", {"headline": "Regulator opens inquiry"}),
    "thumbnail": ("thumbnail", {"headline": "Regulator opens inquiry"}),
    "seo": ("seo", {"headline": "Regulator opens inquiry"}),
    "upload-recommendation": (
        "upload_recommendation",
        {"headline": "Regulator opens inquiry", "timezone": "Asia/Kolkata"},
    ),
}


async def test_agent_listing_reports_versions_without_leaking_prompts(
    client: AsyncClient,
) -> None:
    response = await client.get("/api/v1/agents")
    assert response.status_code == 200
    body = response.json()

    assert {item["name"] for item in body["items"]} == {
        "research",
        "opportunity",
        "script",
        "thumbnail",
        "seo",
        "upload_recommendation",
    }
    for item in body["items"]:
        assert item["version"]
        assert item["role"] in {"fast", "quality", "creative", "grounded"}
        # Prompts are internal; the API must never hand them out.
        assert "system_prompt" not in item
        assert "prompt_template" not in item


@pytest.mark.parametrize(("path", "spec"), list(ENDPOINTS.items()))
async def test_every_agent_endpoint_returns_a_typed_result(
    client: AsyncClient,
    ai_provider: FakeProvider,
    path: str,
    spec: tuple[str, dict[str, object]],
) -> None:
    agent_name, inputs = spec
    ai_provider.set_structured_response(VALID_OUTPUTS[agent_name], agent_name=agent_name)

    response = await client.post(f"/api/v1/agents/{path}", json={"inputs": inputs})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["meta"]["agent"] == agent_name
    assert body["meta"]["repair_attempts"] == 0
    assert body["meta"]["provider"] == "fake"
    assert body["meta"]["ai_run_ids"]
    assert body["output"]


async def test_the_response_carries_the_real_agent_output(
    client: AsyncClient, ai_provider: FakeProvider
) -> None:
    ai_provider.set_structured_response(VALID_OUTPUTS["seo"], agent_name="seo")
    body = (
        await client.post(
            "/api/v1/agents/seo", json={"inputs": {"headline": "Regulator opens inquiry"}}
        )
    ).json()
    assert body["output"]["title"] == VALID_OUTPUTS["seo"]["title"]
    assert len(body["output"]["tags"]) >= 5


async def test_repair_is_reported_in_the_response_metadata(
    client: AsyncClient, ai_provider: FakeProvider
) -> None:
    ai_provider.set_structured_sequence(
        [INVALID_OUTPUTS["seo"], VALID_OUTPUTS["seo"]], agent_name="seo"
    )
    body = (
        await client.post(
            "/api/v1/agents/seo", json={"inputs": {"headline": "Regulator opens inquiry"}}
        )
    ).json()
    assert body["meta"]["repair_attempts"] == 1
    assert len(body["meta"]["ai_run_ids"]) == 2


async def test_exhausted_repairs_return_the_structured_error_envelope(
    client: AsyncClient, ai_provider: FakeProvider
) -> None:
    ai_provider.set_structured_response(INVALID_OUTPUTS["script"], agent_name="script")

    response = await client.post(
        "/api/v1/agents/script", json={"inputs": {"headline": "Regulator opens inquiry"}}
    )

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "AI_INVALID_OUTPUT"
    assert error["correlation_id"]
    assert "Traceback" not in response.text


async def test_quota_exhaustion_returns_a_non_retryable_error(
    client: AsyncClient, ai_provider: FakeProvider
) -> None:
    ai_provider.queue_failure(
        AIQuotaExceededError("Gemini quota has been exceeded."), agent_name="seo", times=3
    )

    response = await client.post(
        "/api/v1/agents/seo", json={"inputs": {"headline": "Regulator opens inquiry"}}
    )

    assert response.status_code == 429
    error = response.json()["error"]
    assert error["code"] == "AI_QUOTA_EXCEEDED"
    assert error["retryable"] is False


async def test_bad_input_is_rejected_before_any_model_call(
    client: AsyncClient, ai_provider: FakeProvider
) -> None:
    response = await client.post("/api/v1/agents/seo", json={"inputs": {"headline": ""}})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert ai_provider.calls == []  # no quota spent on an invalid request


async def test_unknown_fields_are_rejected(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/agents/seo",
        json={"inputs": {"headline": "A story", "not_a_field": "x"}},
    )
    assert response.status_code == 400


async def test_agent_runs_are_visible_in_the_ledger_endpoint(
    client: AsyncClient, ai_provider: FakeProvider
) -> None:
    ai_provider.set_structured_response(VALID_OUTPUTS["thumbnail"], agent_name="thumbnail")
    run = await client.post(
        "/api/v1/agents/thumbnail", json={"inputs": {"headline": "Regulator opens inquiry"}}
    )
    run_id = run.json()["meta"]["ai_run_ids"][0]

    detail = (await client.get(f"/api/v1/ai/runs/{run_id}")).json()
    assert detail["agent_name"] == "thumbnail"
    assert detail["status"] == "success"
    # The ledger keeps a fingerprint, never the prompt itself.
    assert detail["prompt_hash"]
    assert "Design a thumbnail concept" not in str(detail)


async def test_the_openapi_schema_exposes_agent_contracts(client: AsyncClient) -> None:
    schema = (await client.get("/openapi.json")).json()
    for path in ENDPOINTS:
        assert f"/api/v1/agents/{path}" in schema["paths"]
    assert "/api/v1/agents" in schema["paths"]
