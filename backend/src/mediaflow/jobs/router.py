"""Job endpoints.

Read-only plus cancel. The frontend polls a job while a package generates.
"""

from __future__ import annotations

from fastapi import APIRouter, Query
from pydantic import BaseModel

from mediaflow.api.deps import SessionDep, SettingsDep
from mediaflow.core.errors import ConflictError, NotFoundError
from mediaflow.db.models import Job, JobStatus, JobType
from mediaflow.jobs.queue import DatabaseJobQueue
from mediaflow.modules.packages.schemas import JobStatusResponse

router = APIRouter(prefix="/jobs", tags=["jobs"])

#: Job statuses that can no longer change.
_FINISHED = frozenset({JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.CANCELLED})

#: Hoisted so the defaults are not calls in a signature.
STATUS_FILTER = Query(default=None, alias="status")
TYPE_FILTER = Query(default=None, alias="type")


class JobListResponse(BaseModel):
    items: list[JobStatusResponse]


def _to_response(job: Job) -> JobStatusResponse:
    return JobStatusResponse(
        id=job.id,
        type=job.type.value,
        status=job.status.value,
        stage=job.stage,
        progress=job.progress,
        progress_note=job.progress_note,
        attempts=job.attempts,
        max_attempts=job.max_attempts,
        error=job.error,
        result=job.result,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
    )


@router.get("", response_model=JobListResponse)
async def list_jobs(
    session: SessionDep,
    settings: SettingsDep,
    job_status: JobStatus | None = STATUS_FILTER,
    job_type: JobType | None = TYPE_FILTER,
    limit: int = Query(default=50, ge=1, le=200),
) -> JobListResponse:
    queue = DatabaseJobQueue(session, lock_timeout_s=settings.job_lock_timeout_s)
    jobs = await queue.list_jobs(status=job_status, job_type=job_type, limit=limit)
    return JobListResponse(items=[_to_response(job) for job in jobs])


@router.get("/{job_id}", response_model=JobStatusResponse)
async def get_job(job_id: str, session: SessionDep, settings: SettingsDep) -> JobStatusResponse:
    """A failed job stays inspectable: its error and attempts are kept."""
    queue = DatabaseJobQueue(session, lock_timeout_s=settings.job_lock_timeout_s)
    job = await queue.get(job_id)
    if job is None:
        raise NotFoundError(f"Job {job_id} was not found.")
    return _to_response(job)


@router.post("/{job_id}/cancel", response_model=JobStatusResponse)
async def cancel_job(
    job_id: str, session: SessionDep, settings: SettingsDep
) -> JobStatusResponse:
    queue = DatabaseJobQueue(session, lock_timeout_s=settings.job_lock_timeout_s)
    job = await queue.get(job_id)
    if job is None:
        raise NotFoundError(f"Job {job_id} was not found.")
    if job.status in _FINISHED:
        raise ConflictError(f"Job {job_id} has already finished ({job.status.value}).")
    await queue.cancel(job)
    return _to_response(job)
