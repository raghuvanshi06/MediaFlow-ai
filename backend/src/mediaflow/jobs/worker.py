"""The job worker.

Claims one job at a time, dispatches it to a handler, and records the result.
Runs either as an asyncio task inside the API process (``WORKER_MODE=inprocess``)
or as a separate entrypoint — the code is identical either way.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from mediaflow.ai.provider import AIProvider
from mediaflow.core.config import Settings
from mediaflow.core.ids import new_id
from mediaflow.core.logging import get_logger, set_correlation_id
from mediaflow.db.models import Job, JobType
from mediaflow.db.session import Database
from mediaflow.jobs.handlers.package import generate_package, regenerate_artifact
from mediaflow.jobs.queue import DatabaseJobQueue

logger = get_logger(__name__)

JobHandler = Callable[
    [Job, AsyncSession, Settings, AIProvider, DatabaseJobQueue],
    Awaitable[dict[str, Any]],
]

#: One place maps a job type to its handler. An unknown type fails loudly
#: rather than being skipped.
HANDLERS: dict[JobType, JobHandler] = {
    JobType.GENERATE_PACKAGE: generate_package,
    JobType.REGENERATE_ARTIFACT: regenerate_artifact,
}


class JobWorker:
    """Polls the jobs table and runs what it finds."""

    def __init__(
        self, database: Database, settings: Settings, provider: AIProvider
    ) -> None:
        self._database = database
        self._settings = settings
        self._provider = provider
        self._worker_id = f"worker-{new_id()[:8]}"
        self._task: asyncio.Task[None] | None = None
        self._stopping = asyncio.Event()

    @property
    def worker_id(self) -> str:
        return self._worker_id

    async def run_once(self) -> Job | None:
        """Claim and execute at most one job.

        The unit tests and the offline smoke test drive the pipeline through
        this rather than waiting on the polling loop.
        """
        async with self._database.session_factory() as session:
            queue = DatabaseJobQueue(
                session, lock_timeout_s=self._settings.job_lock_timeout_s
            )
            job = await queue.claim(self._worker_id)
            if job is None:
                return None
            # The claim is committed before the work starts, so a crash mid-job
            # leaves a reclaimable RUNNING row rather than a lost job.
            await session.commit()

        await self._execute(job.id)

        async with self._database.session_factory() as session:
            return await DatabaseJobQueue(session).get(job.id)

    async def _execute(self, job_id: str) -> None:
        async with self._database.session_factory() as session:
            queue = DatabaseJobQueue(
                session, lock_timeout_s=self._settings.job_lock_timeout_s
            )
            job = await queue.get(job_id)
            if job is None:  # pragma: no cover - claimed a moment ago
                logger.error("job.vanished", job_id=job_id)
                return

            set_correlation_id(job.correlation_id or job.id)
            handler = HANDLERS.get(job.type)

            if handler is None:
                await queue.mark_failed(
                    job,
                    {"code": "INTERNAL_ERROR", "message": f"No handler for {job.type.value}."},
                    retryable=False,
                )
                await session.commit()
                return

            # Captured before the handler runs: after a rollback the ORM
            # instance is expired, and reading it would need IO in a context
            # that no longer has any.
            job_type = job.type.value
            logger.info("job.started", job_id=job_id, job_type=job_type)

            try:
                result = await handler(job, session, self._settings, self._provider, queue)
            except Exception as error:
                # The worker is a boundary. Everything is logged in full and
                # written to the job, so a failure is inspectable afterwards
                # rather than vanishing with the task.
                await session.rollback()
                logger.exception("job.handler_failed", job_id=job_id, job_type=job_type)
                async with self._database.session_factory() as failure_session:
                    failure_queue = DatabaseJobQueue(failure_session)
                    failed_job = await failure_queue.get(job_id)
                    if failed_job is not None:
                        await failure_queue.mark_failed(
                            failed_job,
                            self._describe(error),
                            retryable=getattr(error, "retryable", False),
                        )
                        await failure_session.commit()
                return

            await queue.mark_succeeded(job, result)
            await session.commit()
            logger.info("job.succeeded", job_id=job_id, job_type=job_type)

    @staticmethod
    def _describe(error: Exception) -> dict[str, Any]:
        """Useful failure metadata, with no traceback and no secrets."""
        code = getattr(error, "code", None)
        code_value = getattr(code, "value", None)
        return {
            "code": code_value if isinstance(code_value, str) else "INTERNAL_ERROR",
            "message": str(error)[:1000],
            "error_type": type(error).__name__,
            "retryable": bool(getattr(error, "retryable", False)),
        }

    # --- lifecycle ----------------------------------------------------------

    async def _loop(self) -> None:
        interval = self._settings.worker_poll_interval_ms / 1000
        logger.info("worker.started", worker_id=self._worker_id)
        while not self._stopping.is_set():
            try:
                job = await self.run_once()
            except Exception:
                logger.exception("worker.iteration_failed", worker_id=self._worker_id)
                job = None
            if job is None:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._stopping.wait(), timeout=interval)
        logger.info("worker.stopped", worker_id=self._worker_id)

    def start(self) -> None:
        if self._task is None:
            self._stopping.clear()
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._stopping.set()
        if self._task is not None:
            with contextlib.suppress(asyncio.CancelledError, TimeoutError):
                await asyncio.wait_for(self._task, timeout=5)
            self._task = None
