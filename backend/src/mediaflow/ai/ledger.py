"""AI run ledger.

One row per model call, successful or not. Cost per package, failure rate per
agent and p95 latency are all plain SQL over this table.

Deliberately *not* recorded: the API key, the system prompt, or the user
prompt. The prompt is summarised by a hash and a character count, which is
enough to tell whether two calls were identical without storing the text or
risking a secret leaking into the database.
"""

from __future__ import annotations

import hashlib
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from mediaflow.ai.types import AIRequest, AIResponse
from mediaflow.core.config import Settings
from mediaflow.core.errors import MediaFlowError
from mediaflow.core.logging import get_correlation_id, get_logger
from mediaflow.db.models import AIRun, AIRunStatus

logger = get_logger(__name__)

#: Raw responses are kept for debugging but capped, so one runaway generation
#: cannot bloat the database.
MAX_RAW_RESPONSE_CHARS = 20_000


def prompt_hash(request: AIRequest) -> str:
    """Stable fingerprint of the prompt, stored instead of the prompt."""
    material = f"{request.system_prompt or ''}\n{request.prompt}"
    return hashlib.sha256(material.encode()).hexdigest()[:32]


def _request_metadata(request: AIRequest) -> dict[str, Any]:
    """Shape and parameters only. Never prompt text, never secrets."""
    return {
        "agent": request.agent_name,
        "role": request.role.value,
        "prompt_chars": len(request.prompt),
        "system_prompt_chars": len(request.system_prompt or ""),
        "temperature": request.temperature,
        "max_output_tokens": request.max_output_tokens,
        "grounding": request.enable_grounding,
    }


class AIRunLedger:
    """Persists AI invocations.

    Takes a session rather than owning one, so a run can be recorded inside
    the same transaction as the artifact it produced.
    """

    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._session = session
        self._settings = settings

    async def record_success(
        self,
        request: AIRequest,
        response: AIResponse,
        *,
        parsed: dict[str, Any] | None = None,
        repair_count: int = 0,
    ) -> AIRun:
        status = AIRunStatus.REPAIRED if repair_count else AIRunStatus.SUCCESS
        return await self._insert(
            request,
            provider=response.provider,
            model=response.model,
            status=status,
            response=response,
            parsed=parsed,
            repair_count=repair_count,
        )

    async def persist(self) -> None:
        """Commit the ledger rows written so far.

        Used after recording a failure: the audit row has to survive the
        rollback of the operation that failed, otherwise the one call anyone
        actually wants to inspect is the one that leaves no trace.
        """
        await self._session.commit()

    async def record_failure(
        self,
        request: AIRequest,
        error: Exception,
        *,
        provider: str,
        model: str,
        attempts: int = 1,
        latency_ms: int | None = None,
        raw_text: str | None = None,
    ) -> AIRun:
        """Record a failed call. Failures are ledger entries too, never gaps."""
        status = self._status_for(error)
        code = error.code.value if isinstance(error, MediaFlowError) else "INTERNAL_ERROR"
        return await self._insert(
            request,
            provider=provider,
            model=model,
            status=status,
            attempts=attempts,
            latency_ms=latency_ms,
            raw_text=raw_text,
            error_code=code,
            error_message=str(error)[:2000],
        )

    @staticmethod
    def _status_for(error: Exception) -> AIRunStatus:
        from mediaflow.core.errors import AIInvalidOutputError, AITimeoutError

        if isinstance(error, AITimeoutError):
            return AIRunStatus.TIMEOUT
        if isinstance(error, AIInvalidOutputError):
            return AIRunStatus.VALIDATION_FAILED
        return AIRunStatus.ERROR

    async def _insert(
        self,
        request: AIRequest,
        *,
        provider: str,
        model: str,
        status: AIRunStatus,
        response: AIResponse | None = None,
        parsed: dict[str, Any] | None = None,
        attempts: int | None = None,
        latency_ms: int | None = None,
        raw_text: str | None = None,
        repair_count: int = 0,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> AIRun:
        text = raw_text if response is None else response.text
        run = AIRun(
            agent_name=request.agent_name,
            provider=provider,
            model=model,
            model_role=request.role.value,
            prompt_hash=prompt_hash(request),
            request_payload=_request_metadata(request),
            response_raw=self._raw_for_storage(text),
            response_parsed=parsed,
            status=status,
            attempt_count=attempts if attempts is not None else (
                response.attempts if response else 1
            ),
            repair_count=repair_count,
            error_code=error_code,
            error_message=error_message,
            input_tokens=response.usage.input_tokens if response else None,
            output_tokens=response.usage.output_tokens if response else None,
            latency_ms=response.latency_ms if response else latency_ms,
            job_id=request.job_id,
            correlation_id=get_correlation_id(),
        )
        self._session.add(run)
        await self._session.flush()
        logger.info(
            "ai.run.recorded",
            ai_run_id=run.id,
            agent=run.agent_name,
            model=run.model,
            status=run.status.value,
            attempts=run.attempt_count,
            latency_ms=run.latency_ms,
        )
        return run

    def _raw_for_storage(self, text: str | None) -> str | None:
        if text is None or not self._settings.ai_log_raw_responses:
            return None
        if len(text) <= MAX_RAW_RESPONSE_CHARS:
            return text
        return text[:MAX_RAW_RESPONSE_CHARS] + "\n...[truncated]"

    # --- reads --------------------------------------------------------------

    async def list_runs(
        self, *, agent: str | None = None, limit: int = 50
    ) -> list[AIRun]:
        statement = select(AIRun).order_by(desc(AIRun.created_at)).limit(limit)
        if agent:
            statement = statement.where(AIRun.agent_name == agent)
        return list((await self._session.execute(statement)).scalars().all())

    async def get_run(self, run_id: str) -> AIRun | None:
        return await self._session.get(AIRun, run_id)
