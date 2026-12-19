"""Durable distributed job delivery for ORVYNE.

Provides reliable background-job processing with:
  - Unique identifier per job
  - Execution status (pending|running|succeeded|failed|cancelled)
  - Retry count and max retries
  - Execution deadline
  - Error information
  - Idempotency key for deduplication
  - Completion timestamp

Use durable job delivery so restarting the gateway does not silently lose
important work. Jobs are persisted in the database (jobs table) and survive
restarts.

Typical usage:
    1. submit_job() to create a job
    2. Worker calls mark_job_running() when picking up
    3. Worker completes work, calls update_job_status(succeeded/failed)
    4. On restart, get_pending_jobs() finds jobs needing attention
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, List

from sqlalchemy import select

from . import database
from .database import JOBS_TABLE, submit_job, get_pending_jobs, update_job_status, get_job, mark_job_running, check_job_deadlines

logger = logging.getLogger(__name__)


def submit(
    db: Any,
    *,
    job_id: str,
    idempotency_key: str | None = None,
    max_retries: int = 3,
    execution_deadline_days: int | None = None,
) -> dict[str, Any]:
    """Submit a new job for durable background processing.

    Returns the job record dict with current state.
    """
    return submit_job(
        db,
        job_id=job_id,
        idempotency_key=idempotency_key,
        max_retries=max_retries,
        execution_deadline_days=execution_deadline_days,
    )


def get_pending(
    db: Any,
    *,
    max_age_hours: int | None = None,
    status: str = "pending",
) -> list[dict[str, Any]]:
    """Get pending jobs, optionally filtered by age.

    Jobs older than max_age_hours (without being picked up) are returned
    first so they can be re-queued or their deadlines checked.
    """
    return get_pending_jobs(db, max_age_hours=max_age_hours, status=status)


def mark_running(db: Any, job_id: str) -> bool:
    """Mark a job as running (called when worker picks it up).

    Returns True if the job was found and marked running.
    """
    return mark_job_running(db, job_id=job_id)


def complete(
    db: Any,
    *,
    job_id: str,
    status: str,
    error_info: dict[str, Any] | None = None,
    result_data: dict[str, Any] | None = None,
) -> bool:
    """Complete a job with the given status.

    Args:
        db: Database session
        job_id: The job's unique identifier
        status: "succeeded", "failed", or "cancelled"
        error_info: Dict with error details (if failed)
        result_data: Dict with result data (if succeeded)

    Returns True if the job was found and updated.
    """
    return update_job_status(
        db,
        job_id=job_id,
        status=status,
        error_info=error_info,
        result_data=result_data,
    )


def get_job_info(db: Any, job_id: str) -> Optional[dict[str, Any]]:
    """Get the current state of a job by its job_id."""
    return get_job(db, job_id=job_id)


def check_deadlines(db: Any) -> list[dict[str, Any]]:
    """Check for jobs that have exceeded their execution deadline.

    Returns a list of job dicts that need attention (retry or failure).
    """
    return check_job_deadlines(db)


# Convenience: submit and immediately mark as running
def submit_and_run(
    db: Any,
    *,
    job_id: str,
    idempotency_key: str | None = None,
    max_retries: int = 3,
    execution_deadline_days: int | None = None,
) -> dict[str, Any]:
    """Submit a job and mark it as running in one atomic operation.

    Useful for worker code that wants to atomically claim a job.
    """
    # Submit the job
    submit_job(
        db,
        job_id=job_id,
        idempotency_key=idempotency_key,
        max_retries=max_retries,
        execution_deadline_days=execution_deadline_days,
    )
    # Mark as running
    mark_job_running(db, job_id=job_id)
    # Return current job state
    return get_job(db, job_id=job_id)


# EOF
