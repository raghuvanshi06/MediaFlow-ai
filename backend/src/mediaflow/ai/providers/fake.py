"""Deterministic in-memory provider.

Every test in this repository runs against this. It needs no API key, opens
no socket, and returns the same output for the same input on every run.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel
from pydantic import ValidationError as PydanticValidationError

from mediaflow.ai.types import (
    AICapability,
    AIRequest,
    AIResponse,
    StructuredResult,
    TokenUsage,
)
from mediaflow.core.config import Settings
from mediaflow.core.errors import AIInvalidOutputError

PROVIDER_NAME = "fake"

#: Roughly four characters per token. Only needs to be stable, not accurate.
_CHARS_PER_TOKEN = 4


@dataclass
class FakeProvider:
    """A scriptable provider.

    Three ways to drive it, in precedence order:

    1. ``fail_with`` queues exceptions per agent, so a test can say
       "fail twice, then succeed" and assert the retry behaviour.
    2. ``responses`` / ``structured_responses`` return canned output.
    3. Otherwise a deterministic echo derived from a hash of the request.
    """

    settings: Settings | None = None
    responses: dict[str, str] = field(default_factory=dict)
    structured_responses: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: Consumed in order before falling back to ``structured_responses``,
    #: so a test can script "invalid, then valid" and exercise repair.
    structured_sequences: dict[str, deque[dict[str, Any]]] = field(
        default_factory=lambda: defaultdict(deque)
    )
    fail_with: dict[str, deque[Exception]] = field(
        default_factory=lambda: defaultdict(deque)
    )
    latency_ms: int = 7
    #: Every request received, in order, for assertions.
    calls: list[AIRequest] = field(default_factory=list)

    @property
    def name(self) -> str:
        return PROVIDER_NAME

    def model_for(self, request: AIRequest) -> str:
        if self.settings is not None:
            return self.settings.model_for_role(request.role)
        return f"fake-{request.role.value}"

    def supports(self, capability: AICapability) -> bool:
        return capability in (
            AICapability.TEXT,
            AICapability.STRUCTURED_OUTPUT,
            AICapability.GROUNDING,
        )

    # --- scripting helpers --------------------------------------------------

    def queue_failure(
        self, error: Exception, *, agent_name: str = "unknown", times: int = 1
    ) -> None:
        """Make the next ``times`` calls for an agent raise ``error``."""
        for _ in range(times):
            self.fail_with[agent_name].append(error)

    def set_response(self, text: str, *, agent_name: str = "unknown") -> None:
        self.responses[agent_name] = text

    def set_structured_response(
        self, payload: dict[str, Any], *, agent_name: str = "unknown"
    ) -> None:
        self.structured_responses[agent_name] = payload

    def set_structured_sequence(
        self, payloads: list[dict[str, Any]], *, agent_name: str = "unknown"
    ) -> None:
        """Queue successive structured responses for one agent."""
        self.structured_sequences[agent_name] = deque(payloads)

    # --- provider interface -------------------------------------------------

    def fingerprint(self, request: AIRequest) -> str:
        """Stable hash of everything that defines a request."""
        material = "|".join(
            [
                request.agent_name,
                request.role.value,
                request.system_prompt or "",
                request.prompt,
                f"{request.temperature:.3f}",
            ]
        )
        return hashlib.sha256(material.encode()).hexdigest()[:16]

    def _maybe_fail(self, request: AIRequest) -> None:
        queued = self.fail_with.get(request.agent_name)
        if queued:
            raise queued.popleft()

    def _build_response(self, request: AIRequest, text: str, attempts: int) -> AIResponse:
        return AIResponse(
            text=text,
            provider=self.name,
            model=self.model_for(request),
            role=request.role,
            usage=TokenUsage(
                input_tokens=max(1, request.prompt_chars() // _CHARS_PER_TOKEN),
                output_tokens=max(1, len(text) // _CHARS_PER_TOKEN),
                total_tokens=max(
                    2, (request.prompt_chars() + len(text)) // _CHARS_PER_TOKEN
                ),
            ),
            latency_ms=self.latency_ms,
            finish_reason="STOP",
            attempts=attempts,
        )

    async def generate(self, request: AIRequest) -> AIResponse:
        self.calls.append(request)
        self._maybe_fail(request)
        text = self.responses.get(
            request.agent_name, f"fake-response:{self.fingerprint(request)}"
        )
        return self._build_response(request, text, attempts=1)

    async def generate_structured[T: BaseModel](
        self, request: AIRequest, schema: type[T]
    ) -> StructuredResult[T]:
        self.calls.append(request)
        self._maybe_fail(request)

        queued = self.structured_sequences.get(request.agent_name)
        if queued:
            payload: dict[str, Any] | None = queued.popleft()
        else:
            payload = self.structured_responses.get(request.agent_name)
        if payload is None:
            raise AIInvalidOutputError(
                f"FakeProvider has no structured response registered for "
                f"agent {request.agent_name!r}. Register one with "
                f"set_structured_response().",
                details={"agent": request.agent_name, "schema": schema.__name__},
            )

        text = json.dumps(payload, sort_keys=True)
        try:
            value = schema.model_validate(payload)
        except PydanticValidationError as error:
            # Mirrors the real provider so schema-failure paths are testable.
            raise AIInvalidOutputError(
                f"Fake output did not match the {schema.__name__} schema.",
                details={
                    "agent": request.agent_name,
                    "errors": error.errors(include_url=False),
                    "raw_output": json.dumps(payload, sort_keys=True),
                },
            ) from error

        return StructuredResult(
            value=value, response=self._build_response(request, text, attempts=1)
        )

    async def close(self) -> None:
        return None
