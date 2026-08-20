"""Database-backed job queue.

No Redis, no broker: one user, one worker, and the ``jobs`` table is the
queue. The protocol below is the swap seam described in the architecture —
replacing it with Redis later means one new implementation and no change to
any handler.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from mediaflow.core.clock import utcnow
from mediaflow.core.ids import new_id
from mediaflow.core.logging import get_correlation_id, get_logger
from mediaflow.db.models import Job, JobStatus, JobType

logger = get_logger(__name__)

#: Backoff between attempts of the same job. Bounded and deliberately coarse.
RETRY_BACKOFF_SECONDS = (5, 30, 120)


class JobQueue(Protocol):
    """What a queue must provide. Handlers depend on this, not on SQLite."""

    async def enqueue(
        self,
        job_type: JobType,
        payload: dict[str, Any],
        *,
        idempotency_key: str | None = None,
        max_attempts: int | None = None,
    ) -> Job: ...

    async def claim(self, worker_id: str) -> Job | None: ...

    async def get(self, job_id: str) -> Job | None: ...


class DatabaseJobQueue:
    """The V1 queue. Claim is a single UPDATE guarded by the lock columns."""

    def __init__(self, session: AsyncSession, *, lock_timeout_s: int = 900) -> None:
        self._session = session
        self._lock_timeout_s = lock_timeout_s

    async def enqueue(
        self,
        job_type: JobType,
        payload: dict[str, Any],
        *,
        idempotency_key: str | None = None,
        max_attempts: int | None = None,
    ) -> Job:
        """Queue a job, or return the existing one for the same key.

        The idempotency key is what stops a double-clicked Generate button
        from spending quota twice.
        """
        if idempotency_key:
            existing = await self.find_by_idempotency_key(idempotency_key)
            if existing is not None:
                logger.info(
                    "job.enqueue.deduplicated",
                    job_id=existing.id,
                    idempotency_key=idempotency_key,
                )
                return existing

        job = Job(
            id=new_id(),
            type=job_type,
            status=JobStatus.QUEUED,
            payload=payload,
            scheduled_for=utcnow(),
            max_attempts=max_attempts if max_attempts is not None else 3,
            idempotency_key=idempotency_key,
            correlation_id=get_correlation_id(),
        )
        self._session.add(job)
        try:
            await self._session.flush()
        except IntegrityError:
            # Lost a race on the unique key; the winner's job is the answer.
            await self._session.rollback()
            if idempotency_key:
                existing = await self.find_by_idempotency_key(idempotency_key)
                if existing is not None:
                    return existing
            raise

        logger.info("job.enqueued", job_id=job.id, job_type=job_type.value)
        return job

    async def find_by_idempotency_key(self, key: str) -> Job | None:
        result = await self._session.execute(
            select(Job).where(Job.idempotency_key == key)
        )
        return result.scalar_one_or_none()

    async def claim(self, worker_id: str) -> Job | None:
        """Take the next runnable job, or None.

        Also reclaims jobs whose worker died mid-run: a lock older than
        ``JOB_LOCK_TIMEOUT_S`` is treated as abandoned rather than leaving the
        job stuck in RUNNING forever.
        """
        now = utcnow()
        stale_before = now - timedelta(seconds=self._lock_timeout_s)

        runnable = select(Job).where(
            Job.status == JobStatus.QUEUED, Job.scheduled_for <= now
        )
        abandoned = select(Job).where(
            Job.status == JobStatus.RUNNING, Job.locked_at < stale_before
        )

        for statement in (runnable, abandoned):
            result = await self._session.execute(
                statement.order_by(Job.priority.desc(), Job.scheduled_for).limit(1)
            )
            job = result.scalar_one_or_none()
            if job is None:
                continue
            if job.status is JobStatus.RUNNING:
                logger.warning("job.reclaimed", job_id=job.id, previous_worker=job.locked_by)
            job.status = JobStatus.RUNNING
            job.locked_at = now
            job.locked_by = worker_id
            job.started_at = job.started_at or now
            job.attempts += 1
            await self._session.flush()
            return job

        return None

    async def mark_succeeded(self, job: Job, result: dict[str, Any] | None = None) -> None:
        job.status = JobStatus.SUCCEEDED
        job.result = result
        job.progress = 1.0
        job.finished_at = utcnow()
        job.locked_at = None
        job.locked_by = None
        job.error = None
        await self._session.flush()

    async def mark_failed(
        self, job: Job, error: dict[str, Any], *, retryable: bool
    ) -> None:
        """Fail a job, scheduling a retry only when one could plausibly help.

        A non-retryable failure — an exhausted quota, a bad key — is left
        FAILED immediately rather than burning the remaining attempts.
        """
        job.error = error
        job.locked_at = None
        job.locked_by = None

        if retryable and job.attempts < job.max_attempts:
            index = min(job.attempts - 1, len(RETRY_BACKOFF_SECONDS) - 1)
            job.status = JobStatus.QUEUED
            job.scheduled_for = utcnow() + timedelta(seconds=RETRY_BACKOFF_SECONDS[index])
            logger.warning(
                "job.retry_scheduled",
                job_id=job.id,
                attempt=job.attempts,
                of=job.max_attempts,
            )
        else:
            job.status = JobStatus.FAILED
            job.finished_at = utcnow()
            logger.error(
                "job.failed",
                job_id=job.id,
                attempts=job.attempts,
                error_code=error.get("code"),
            )
        await self._session.flush()

    async def update_progress(
        self, job: Job, *, progress: float, stage: str, note: str | None = None
    ) -> None:
        job.progress = max(0.0, min(1.0, progress))
        job.stage = stage
        job.progress_note = note
        await self._session.flush()

    async def cancel(self, job: Job) -> None:
        job.status = JobStatus.CANCELLED
        job.finished_at = utcnow()
        job.locked_at = None
        job.locked_by = None
        await self._session.flush()

    async def get(self, job_id: str) -> Job | None:
        return await self._session.get(Job, job_id)

    async def list_jobs(
        self,
        *,
        status: JobStatus | None = None,
        job_type: JobType | None = None,
        limit: int = 50,
    ) -> list[Job]:
        statement = select(Job).order_by(Job.created_at.desc()).limit(limit)
        if status is not None:
            statement = statement.where(Job.status == status)
        if job_type is not None:
            statement = statement.where(Job.type == job_type)
        result = await self._session.execute(statement)
        return list(result.scalars().all())

    async def count_pending(self) -> int:
        result = await self._session.execute(
            select(Job).where(Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]))
        )
        return len(list(result.scalars().all()))
