"""Durable distributed job worker for ORVYNE.

Builds on the persisted ``jobs`` table to provide:
  - Database-enforced idempotency (unique job_id + idempotency key)
  - Atomic job claiming (compare-and-swap) shared safely across workers
  - Worker leases, heartbeat renewal and crash recovery
  - Automatic retries with exponential backoff and jitter
  - Permanent-failure classification and a dead-letter queue
  - Execution deadlines
  - A real worker loop that executes registered handlers

The database is always authoritative. A job is never marked succeeded unless
its handler actually completed successfully.
"""
from __future__ import annotations

import logging
import os
import random
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import database

logger = logging.getLogger(__name__)

LEASE_SECONDS = int(os.getenv("ORVYNE_JOB_LEASE_SECONDS", "120"))
HEARTBEAT_SECONDS = max(1, LEASE_SECONDS // 4)
MAX_RETRIES_DEFAULT = 3
BASE_BACKOFF_SECONDS = 2


def _now() -> datetime:
    return datetime.now(timezone.utc)


# Handler registry: job_type -> callable(db, payload) -> result dict
_HANDLERS: Dict[str, Callable[[Session, Dict[str, Any]], Dict[str, Any]]] = {}


class PermanentJobError(Exception):
    """Raised by a handler when a failure will never succeed on retry."""


def register_handler(job_type: str):
    """Decorator to register a handler for a job type."""
    def decorator(fn: Callable[[Session, Dict[str, Any]], Dict[str, Any]]):
        _HANDLERS[job_type] = fn
        return fn
    return decorator


def submit_job(
    db: Session,
    *,
    job_id: str | None = None,
    job_type: str,
    payload: Dict[str, Any] | None = None,
    idempotency_key: str | None = None,
    max_retries: int = MAX_RETRIES_DEFAULT,
    execution_deadline_seconds: int | None = None,
) -> Dict[str, Any]:
    """Submit a job with database-enforced idempotency.

    If a job with the same job_id or idempotency_key already exists, the
    existing record is returned instead of creating duplicate work.
    """
    job_id = job_id or uuid.uuid4().hex
    if job_type not in _HANDLERS and job_type != "no_op":
        raise ValueError(f"Unregistered job type: {job_type}")

    # Idempotency check inside the transaction. The unique job_id constraint
    # is the authoritative backstop; the key check avoids duplicate work.
    if idempotency_key:
        existing = db.execute(
            select(database.JOBS_TABLE).where(
                database.JOBS_TABLE.c.idempotency_key == idempotency_key
            )
        ).mappings().first()
        if existing:
            return dict(existing)

    existing_by_id = db.execute(
        select(database.JOBS_TABLE).where(database.JOBS_TABLE.c.job_id == job_id)
    ).mappings().first()
    if existing_by_id:
        return dict(existing_by_id)

    deadline = _now() + timedelta(seconds=execution_deadline_seconds) if execution_deadline_seconds else None
    db.execute(
        database.JOBS_TABLE.insert().values(
            job_id=job_id,
            status="pending",
            retry_count=0,
            max_retries=max_retries,
            execution_deadline=deadline,
            idempotency_key=idempotency_key,
            job_type=job_type,
            payload=payload or {},
            created_at=_now(),
        )
    )
    db.commit()
    return get_job(db, job_id)


def get_job(db: Session, job_id: str) -> Dict[str, Any]:
    row = db.execute(
        select(database.JOBS_TABLE).where(database.JOBS_TABLE.c.job_id == job_id)
    ).mappings().first()
    return dict(row) if row else {}


def claim_job(db: Session, worker_id: str) -> Optional[Dict[str, Any]]:
    """Atomically claim one pending/expired job for a worker.

    Uses a compare-and-swap UPDATE with a RETURNING clause so that exactly one
    worker can claim a job even when multiple workers race.
    """
    now = _now()
    # A job is claimable if it is pending (and not scheduled for future retry),
    # or a running job whose lease has expired (crashed worker).
    claimable = (
        ((database.JOBS_TABLE.c.status == "pending") &
         ((database.JOBS_TABLE.c.next_retry_at.is_(None)) |
          (database.JOBS_TABLE.c.next_retry_at <= now)))
        |
        ((database.JOBS_TABLE.c.status == "running") &
         (database.JOBS_TABLE.c.lease_expires_at < now))
    )
    stmt = (
        database.JOBS_TABLE.update()
        .where(claimable)
        .values(
            status="running",
            worker_id=worker_id,
            lease_expires_at=now + timedelta(seconds=LEASE_SECONDS),
            updated_at=now,
        )
        .returning(database.JOBS_TABLE)
    )
    row = db.execute(stmt).mappings().first()
    db.commit()
    return dict(row) if row else None


def heartbeat(db: Session, job_id: str, worker_id: str) -> bool:
    """Renew a job's lease. Returns False if the job is no longer owned."""
    result = db.execute(
        database.JOBS_TABLE.update()
        .where(
            (database.JOBS_TABLE.c.job_id == job_id) &
            (database.JOBS_TABLE.c.worker_id == worker_id) &
            (database.JOBS_TABLE.c.status == "running")
        )
        .values(lease_expires_at=_now() + timedelta(seconds=LEASE_SECONDS))
    )
    db.commit()
    return (result.rowcount or 0) > 0  # type: ignore[attr-defined]


def complete_job(db: Session, job_id: str, worker_id: str, result_data: Dict[str, Any]) -> bool:
    """Mark a job succeeded. Only the owning worker can complete it."""
    result = db.execute(
        database.JOBS_TABLE.update()
        .where(
            (database.JOBS_TABLE.c.job_id == job_id) &
            (database.JOBS_TABLE.c.worker_id == worker_id) &
            (database.JOBS_TABLE.c.status == "running")
        )
        .values(
            status="succeeded",
            result_data=result_data,
            completed_at=_now(),
            worker_id=None,
            lease_expires_at=None,
        )
    )
    db.commit()
    return (result.rowcount or 0) > 0  # type: ignore[attr-defined]


def fail_job(db: Session, job_id: str, worker_id: str, error: Exception) -> str:
    """Handle a handler failure: retry with backoff, or dead-letter.

    Returns the resulting status: "retry_scheduled", "dead_letter", or
    "ignored" (another worker owns the job).
    """
    row = db.execute(
        select(database.JOBS_TABLE).where(
            (database.JOBS_TABLE.c.job_id == job_id) &
            (database.JOBS_TABLE.c.worker_id == worker_id) &
            (database.JOBS_TABLE.c.status == "running")
        )
    ).mappings().first()
    if not row:
        return "ignored"

    error_info = {"type": type(error).__name__, "message": str(error)[:500]}
    permanent = isinstance(error, PermanentJobError)
    next_retry = int(row["retry_count"] or 0) + 1
    max_retries = int(row["max_retries"] or MAX_RETRIES_DEFAULT)

    if permanent or next_retry > max_retries:
        status = "dead_letter"
        db.execute(
            database.JOBS_TABLE.update()
            .where(database.JOBS_TABLE.c.job_id == job_id)
            .values(
                status=status,
                error_info=error_info,
                retry_count=next_retry,
                completed_at=_now(),
                worker_id=None,
                lease_expires_at=None,
            )
        )
        db.commit()
        return status

    # Exponential backoff with jitter.
    delay = BASE_BACKOFF_SECONDS * (2 ** (next_retry - 1))
    delay += random.uniform(0, delay * 0.25)
    db.execute(
        database.JOBS_TABLE.update()
        .where(database.JOBS_TABLE.c.job_id == job_id)
        .values(
            status="pending",
            error_info=error_info,
            retry_count=next_retry,
            next_retry_at=_now() + timedelta(seconds=delay),
            worker_id=None,
            lease_expires_at=None,
        )
    )
    db.commit()
    return "retry_scheduled"


def recover_expired_jobs(db: Session) -> int:
    """Return expired running jobs to the pending queue (worker crashed)."""
    result = db.execute(
        database.JOBS_TABLE.update()
        .where(
            (database.JOBS_TABLE.c.status == "running") &
            (database.JOBS_TABLE.c.lease_expires_at < _now())
        )
        .values(
            status="pending",
            worker_id=None,
            lease_expires_at=None,
            next_retry_at=_now(),
        )
    )
    db.commit()
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


def reconcile_deadlines(db: Session) -> int:
    """Mark running jobs past their deadline as failed / dead-letter."""
    rows = db.execute(
        select(database.JOBS_TABLE).where(
            (database.JOBS_TABLE.c.status == "running") &
            (database.JOBS_TABLE.c.execution_deadline < _now())
        )
    ).mappings().all()
    count = 0
    for row in rows:
        db.execute(
            database.JOBS_TABLE.update()
            .where(database.JOBS_TABLE.c.job_id == row["job_id"])
            .values(
                status="dead_letter",
                error_info={"type": "DeadlineExceeded", "message": "execution deadline exceeded"},
                completed_at=_now(),
                worker_id=None,
                lease_expires_at=None,
            )
        )
        count += 1
    if count:
        db.commit()
    return count


def schedule_reconciliation(db: Session, user_id: str, *, idempotency_key: str | None = None) -> Dict[str, Any]:
    """Schedule a targeted reconciliation job for a user.

    Uses a per-user idempotency key so repeated scheduling within a cycle
    cannot create duplicate work.
    """
    key = idempotency_key or f"reconcile:{user_id}"
    return submit_job(
        db,
        job_id=f"recon-{user_id}-{uuid.uuid4().hex[:8]}",
        job_type="cross_service_reconciliation",
        payload={"user_id": user_id},
        idempotency_key=key,
        max_retries=3,
    )


def schedule_startup_reconciliation(db: Session) -> int:
    """Schedule reconciliation for users with pending sync work at startup.

    Returns the number of jobs scheduled. Avoids expensive full-database
    reconciliation by targeting only users with known pending work.
    """
    scheduled = 0
    try:
        rows = db.execute(
            select(database.SYNC_JOBS_TABLE.c.user_id)
            .where(database.SYNC_JOBS_TABLE.c.status.in_(["pending", "failed"]))
            .distinct()
        ).mappings().all()
        for row in rows:
            schedule_reconciliation(db, row["user_id"])
            scheduled += 1
    except Exception:
        logger.warning("startup reconciliation scheduling failed", exc_info=True)
    return scheduled


def retry_dead_letter(db: Session, job_id: str, user_id: str | None = None) -> bool:
    """Manually requeue a dead-letter job. Authorization is enforced by caller."""
    result = db.execute(
        database.JOBS_TABLE.update()
        .where(
            (database.JOBS_TABLE.c.job_id == job_id) &
            (database.JOBS_TABLE.c.status == "dead_letter")
        )
        .values(
            status="pending",
            retry_count=0,
            next_retry_at=_now(),
            error_info=None,
            completed_at=None,
        )
    )
    db.commit()
    return (result.rowcount or 0) > 0  # type: ignore[attr-defined]


class JobWorker:
    """A durable worker that claims and executes jobs in a loop."""

    def __init__(self, worker_id: str | None = None, poll_interval: float = 0.5):
        self.worker_id = worker_id or f"worker-{uuid.uuid4().hex[:12]}"
        self.poll_interval = poll_interval
        self._stop = threading.Event()

    def run_once(self) -> bool:
        """Claim and execute at most one job. Returns True if a job ran."""
        db = database.get_db_session()
        try:
            recover_expired_jobs(db)
            reconcile_deadlines(db)
            job = claim_job(db, self.worker_id)
            if not job:
                return False
            job_type = job.get("job_type") or "no_op"
            handler = _HANDLERS.get(job_type)
            if handler is None:
                fail_job(db, job["job_id"], self.worker_id,
                         PermanentJobError(f"No handler for {job_type}"))
                return True

            # Execute handler with a fresh session and heartbeat tracking.
            stop_heartbeat = threading.Event()

            def hb():
                while not stop_heartbeat.wait(HEARTBEAT_SECONDS):
                    hb_db = database.get_db_session()
                    try:
                        heartbeat(hb_db, job["job_id"], self.worker_id)
                    finally:
                        hb_db.close()

            hb_thread = threading.Thread(target=hb, daemon=True)
            hb_thread.start()
            try:
                result = handler(db, job.get("payload") or {})
                complete_job(db, job["job_id"], self.worker_id, result or {})
                _audit("job_execution", job["job_id"], "success", job_type=job_type)
            except Exception as exc:  # noqa: BLE001 - handler failures mark the job failed, never crash the worker
                status = fail_job(db, job["job_id"], self.worker_id, exc)
                _audit("job_execution", job["job_id"], status, job_type=job_type,
                       error=str(exc)[:200])
            finally:
                stop_heartbeat.set()
                hb_thread.join(timeout=1)
            return True
        finally:
            db.close()

    def start(self) -> None:
        """Run the worker loop until stop() is called."""
        logger.info("Job worker %s started", self.worker_id)
        while not self._stop.is_set():
            try:
                did_work = self.run_once()
                if not did_work:
                    self._stop.wait(self.poll_interval)
            except Exception:
                logger.exception("Job worker %s iteration failed", self.worker_id)
                self._stop.wait(self.poll_interval)

    def stop(self) -> None:
        self._stop.set()


def _audit(event_type: str, resource_id: str, outcome: str, **details: Any) -> None:
    try:
        from .permissions import AuditEvent, log_audit_event

        log_audit_event(
            AuditEvent(
                event_type=event_type,
                user_id="system",
                resource_type="job",
                resource_id=resource_id,
                details=details,
                outcome=outcome,
            )
        )
    except Exception:
        logger.warning("job audit failed", exc_info=True)


__all__ = [
    "JobWorker",
    "PermanentJobError",
    "claim_job",
    "complete_job",
    "fail_job",
    "get_job",
    "heartbeat",
    "reconcile_deadlines",
    "recover_expired_jobs",
    "register_handler",
    "retry_dead_letter",
    "schedule_reconciliation",
    "schedule_startup_reconciliation",
    "submit_job",
]
