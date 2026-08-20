"""Normalised request and response types for the AI provider layer.

These are the only shapes agents ever see. Nothing from ``google.genai``
crosses this boundary, which is what allows the provider to be swapped
without touching a single agent.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pydantic import BaseModel

from mediaflow.core.config import ModelRole


class AICapability(StrEnum):
    """Optional provider features an agent may require."""

    TEXT = "text"
    STRUCTURED_OUTPUT = "structured_output"
    GROUNDING = "grounding"


@dataclass(frozen=True, slots=True)
class AIRequest:
    """One model call, expressed in roles rather than model names."""

    prompt: str
    role: ModelRole = ModelRole.FAST
    system_prompt: str | None = None
    #: Identifies the caller in the run ledger. Agents set their own name.
    agent_name: str = "unknown"
    temperature: float = 0.7
    max_output_tokens: int | None = None
    #: Overrides the role timeout when a caller genuinely needs longer.
    timeout_s: int | None = None
    enable_grounding: bool = False
    #: Correlates the call with the job that triggered it.
    job_id: str | None = None

    def prompt_chars(self) -> int:
        return len(self.prompt) + len(self.system_prompt or "")


@dataclass(frozen=True, slots=True)
class TokenUsage:
    """Usage metadata, normalised across providers.

    Fields stay ``None`` when a provider does not report them, so an absent
    value is never confused with a genuine zero.
    """

    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None

    @property
    def is_empty(self) -> bool:
        return self.input_tokens is None and self.output_tokens is None


@dataclass(frozen=True, slots=True)
class AIResponse:
    """A completed model call.

    ``text`` is always the raw model output, captured before any parsing is
    attempted, so a malformed response remains inspectable.
    """

    text: str
    provider: str
    model: str
    role: ModelRole
    usage: TokenUsage = field(default_factory=TokenUsage)
    latency_ms: int = 0
    finish_reason: str | None = None
    #: Number of transport attempts made, including the successful one.
    attempts: int = 1


@dataclass(frozen=True, slots=True)
class StructuredResult[T: BaseModel]:
    """A response whose text was successfully validated against a schema."""

    value: T
    response: AIResponse

    @property
    def payload(self) -> dict[str, Any]:
        return self.value.model_dump(mode="json")
