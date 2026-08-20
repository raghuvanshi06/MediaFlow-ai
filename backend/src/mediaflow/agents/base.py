"""The agent execution framework.

One runner drives every agent. Nothing about a specific agent appears here:
an agent is data (an ``AgentDefinition``), not a subclass.

Flow, once per run:

    render prompt -> provider.generate_structured -> validate
      -> on invalid output: bounded repair with corrective feedback
      -> record every attempt in the AI run ledger
      -> typed AgentResult

Transport retry (rate limits, timeouts, 5xx) is handled inside the provider
and is a different mechanism from the repair loop here. That separation is
deliberate: re-sending an identical prompt cannot fix malformed output.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from mediaflow.ai.ledger import AIRunLedger
from mediaflow.ai.prompts.loader import PromptLibrary
from mediaflow.ai.provider import AIProvider
from mediaflow.ai.types import AIRequest, TokenUsage
from mediaflow.core.config import ModelRole, Settings
from mediaflow.core.errors import AIInvalidOutputError, MediaFlowError
from mediaflow.core.logging import get_logger

logger = get_logger(__name__)

#: Bounded by construction. An agent may lower this, never remove it.
DEFAULT_MAX_REPAIR_ATTEMPTS = 2
MAX_REPAIR_ATTEMPTS_CEILING = 3

#: How much of the rejected output is echoed back to the model. Enough to
#: correct, small enough not to double the cost of every repair.
MAX_ECHOED_OUTPUT_CHARS = 4000


@dataclass(frozen=True, slots=True)
class AgentContext:
    """Where a run came from. Flows into the ledger for correlation."""

    job_id: str | None = None
    package_id: str | None = None


@dataclass(frozen=True, slots=True)
class AgentDefinition[TIn: BaseModel, TOut: BaseModel]:
    """An agent, expressed entirely as data."""

    name: str
    description: str
    role: ModelRole
    system_prompt: str
    prompt_template: str
    input_schema: type[TIn]
    output_schema: type[TOut]
    version: str
    temperature: float = 0.7
    max_repair_attempts: int = DEFAULT_MAX_REPAIR_ATTEMPTS
    max_output_tokens: int | None = None
    #: Only the research agent needs live grounding, and only when enabled.
    requires_grounding: bool = False

    def __post_init__(self) -> None:
        if not 0 <= self.max_repair_attempts <= MAX_REPAIR_ATTEMPTS_CEILING:
            raise ValueError(
                f"{self.name}: max_repair_attempts must be between 0 and "
                f"{MAX_REPAIR_ATTEMPTS_CEILING}"
            )


@dataclass(frozen=True, slots=True)
class AgentRequest[TIn: BaseModel]:
    """One execution of one agent."""

    definition: AgentDefinition[TIn, Any]
    inputs: TIn
    context: AgentContext = field(default_factory=AgentContext)
    #: Per-call overrides, both still bounded by the definition.
    temperature: float | None = None
    max_repair_attempts: int | None = None

    def resolved_repair_attempts(self) -> int:
        requested = (
            self.definition.max_repair_attempts
            if self.max_repair_attempts is None
            else self.max_repair_attempts
        )
        return max(0, min(requested, MAX_REPAIR_ATTEMPTS_CEILING))


@dataclass(frozen=True, slots=True)
class AgentResult[TOut: BaseModel]:
    """A completed run, with everything needed to audit how it went."""

    agent: str
    version: str
    output: TOut
    provider: str
    model: str
    role: ModelRole
    #: Transport attempts made by the final, successful call.
    transport_attempts: int
    #: How many corrective passes were needed. 0 means first-time valid.
    repair_attempts: int
    latency_ms: int
    usage: TokenUsage
    #: Ledger rows for this run, oldest first, including failed attempts.
    ai_run_ids: list[str]

    @property
    def payload(self) -> dict[str, Any]:
        return self.output.model_dump(mode="json")


def _describe_validation_failure(error: AIInvalidOutputError) -> str:
    """Turn a validation failure into instructions a model can act on."""
    details = error.details or {}
    errors = details.get("errors")
    if not errors:
        return f"- {error.message}"

    lines: list[str] = []
    for item in errors if isinstance(errors, list) else []:
        if not isinstance(item, dict):
            continue
        location = ".".join(str(part) for part in item.get("loc", ())) or "(root)"
        lines.append(f"- field `{location}`: {item.get('msg', 'invalid')}")
    return "\n".join(lines) or f"- {error.message}"


class AgentRunner:
    """Executes any agent against any provider.

    Holds no agent-specific knowledge and no mutable state between runs.
    """

    def __init__(
        self,
        provider: AIProvider,
        ledger: AIRunLedger,
        settings: Settings,
        prompts: PromptLibrary | None = None,
    ) -> None:
        self._provider = provider
        self._ledger = ledger
        self._settings = settings
        self._prompts = prompts or PromptLibrary()

    async def run[TIn: BaseModel, TOut: BaseModel](
        self, request: AgentRequest[TIn]
    ) -> AgentResult[TOut]:
        definition = request.definition
        max_repairs = request.resolved_repair_attempts()

        task_prompt = self._render_task(request)
        ai_request = self._build_ai_request(request, task_prompt)
        model = self._provider.model_for(ai_request)
        run_ids: list[str] = []

        prompt = task_prompt
        last_failure: AIInvalidOutputError | None = None

        for repair_attempt in range(max_repairs + 1):
            attempt_request = (
                ai_request if repair_attempt == 0 else self._with_prompt(ai_request, prompt)
            )
            try:
                result = await self._provider.generate_structured(
                    attempt_request, definition.output_schema
                )
            except AIInvalidOutputError as error:
                # Output-shaped failure: recoverable by asking again *with
                # feedback*. Never by the transport retry.
                run = await self._ledger.record_failure(
                    attempt_request,
                    error,
                    provider=self._provider.name,
                    model=model,
                    raw_text=self._raw_output(error),
                )
                await self._ledger.persist()
                run_ids.append(run.id)
                last_failure = error

                if repair_attempt >= max_repairs:
                    break

                logger.warning(
                    "agent.repair.attempt",
                    agent=definition.name,
                    attempt=repair_attempt + 1,
                    of=max_repairs,
                )
                prompt = self._render_repair(request, task_prompt, error)
                continue

            except MediaFlowError as error:
                # Provider-shaped failure (quota, auth, rate limit, safety).
                # Already retried or deliberately not; recorded and surfaced.
                run = await self._ledger.record_failure(
                    attempt_request,
                    error,
                    provider=self._provider.name,
                    model=model,
                )
                await self._ledger.persist()
                run_ids.append(run.id)
                logger.warning(
                    "agent.provider_failure",
                    agent=definition.name,
                    error_code=error.code.value,
                    retryable=error.retryable,
                )
                raise

            run = await self._ledger.record_success(
                attempt_request,
                result.response,
                parsed=result.payload,
                repair_count=repair_attempt,
            )
            run_ids.append(run.id)
            logger.info(
                "agent.completed",
                agent=definition.name,
                version=definition.version,
                repair_attempts=repair_attempt,
                latency_ms=result.response.latency_ms,
            )
            return AgentResult(
                agent=definition.name,
                version=definition.version,
                output=result.value,
                provider=result.response.provider,
                model=result.response.model,
                role=result.response.role,
                transport_attempts=result.response.attempts,
                repair_attempts=repair_attempt,
                latency_ms=result.response.latency_ms,
                usage=result.response.usage,
                ai_run_ids=run_ids,
            )

        # Repairs exhausted. Fail with a typed error naming the limit, rather
        # than looping or returning something unvalidated.
        last_errors = (last_failure.details or {}).get("errors") if last_failure else None
        raise AIInvalidOutputError(
            f"{definition.name} did not return valid {definition.output_schema.__name__} "
            f"after {max_repairs} repair attempt(s).",
            details={
                "agent": definition.name,
                "repair_attempts": max_repairs,
                "ai_run_ids": run_ids,
                "last_errors": last_errors,
            },
        ) from last_failure

    # --- prompt construction -----------------------------------------------

    def _render_task(self, request: AgentRequest[Any]) -> str:
        return self._prompts.render(
            request.definition.prompt_template,
            {
                "inputs": request.inputs,
                "input_json": request.inputs.model_dump_json(indent=2, exclude_none=True),
                "schema_name": request.definition.output_schema.__name__,
            },
        )

    def _render_repair(
        self, request: AgentRequest[Any], task_prompt: str, error: AIInvalidOutputError
    ) -> str:
        """Corrective feedback: the original task, what came back, what was wrong."""
        return self._prompts.render(
            "_repair",
            {
                "task_prompt": task_prompt,
                "schema_name": request.definition.output_schema.__name__,
                "previous_output": self._raw_output(error) or "(no output captured)",
                "validation_errors": _describe_validation_failure(error),
            },
        )

    def _build_ai_request(self, request: AgentRequest[Any], prompt: str) -> AIRequest:
        definition = request.definition
        return AIRequest(
            prompt=prompt,
            role=definition.role,
            system_prompt=definition.system_prompt,
            agent_name=definition.name,
            temperature=(
                definition.temperature if request.temperature is None else request.temperature
            ),
            max_output_tokens=definition.max_output_tokens,
            enable_grounding=definition.requires_grounding,
            job_id=request.context.job_id,
        )

    @staticmethod
    def _with_prompt(base: AIRequest, prompt: str) -> AIRequest:
        return AIRequest(
            prompt=prompt,
            role=base.role,
            system_prompt=base.system_prompt,
            agent_name=base.agent_name,
            temperature=base.temperature,
            max_output_tokens=base.max_output_tokens,
            timeout_s=base.timeout_s,
            enable_grounding=base.enable_grounding,
            job_id=base.job_id,
        )

    @staticmethod
    def _raw_output(error: AIInvalidOutputError) -> str | None:
        details = error.details or {}
        raw = details.get("raw_output")
        if isinstance(raw, str):
            return raw[:MAX_ECHOED_OUTPUT_CHARS]
        errors = details.get("errors")
        return json.dumps(errors)[:MAX_ECHOED_OUTPUT_CHARS] if errors else None
