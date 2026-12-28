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

Enhanced monitoring: gauges for active workers, job queues, lease expiry
staleness, dead-letter counts, and deadline enforcement.
"""
from __future__ import annotations

import logging
import os
import random
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import database, metrics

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
    from sqlalchemy.exc import IntegrityError

    try:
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
    except IntegrityError:
        # A concurrent submission won the unique constraint race. Return the
        # existing job rather than surfacing an error or creating duplicates.
        db.rollback()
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
        raise
    return get_job(db, job_id)


def get_job(db: Session, job_id: str) -> Dict[str, Any]:
    row = db.execute(
        select(database.JOBS_TABLE).where(database.JOBS_TABLE.c.job_id == job_id)
    ).mappings().first()
    return dict(row) if row else {}


def _claimable_filter(now: datetime):
    """SQL predicate for jobs that may be claimed right now."""
    j = database.JOBS_TABLE.c
    return (
        ((j.status == "pending") &
         ((j.next_retry_at.is_(None)) | (j.next_retry_at <= now)))
        |
        ((j.status == "running") & (j.lease_expires_at < now))
    )


def _update_job_queue_metrics(db: Session) -> None:
    """Update job queue gauges based on current database state."""
    try:
        pending = int(
            db.execute(
                select(func.count())
                .select_from(database.JOBS_TABLE)
                .where(database.JOBS_TABLE.c.status == "pending")
            ).scalar()
            or 0
        )
        running = int(
            db.execute(
                select(func.count())
                .select_from(database.JOBS_TABLE)
                .where(database.JOBS_TABLE.c.status == "running")
            ).scalar()
            or 0
        )
        dead_letter = int(
            db.execute(
                select(func.count())
                .select_from(database.JOBS_TABLE)
                .where(database.JOBS_TABLE.c.status == "dead_letter")
            ).scalar()
            or 0
        )
        stale = int(
            db.execute(
                select(func.count())
                .select_from(database.JOBS_TABLE)
                .where(
                    database.JOBS_TABLE.c.status == "running",
                    database.JOBS_TABLE.c.lease_expires_at < datetime.now(timezone.utc),
                )
            ).scalar()
            or 0
        )
        metrics.METRICS.set_gauge("orvyne_job_queue_pending", pending)
        metrics.METRICS.set_gauge("orvyne_job_queue_running", running)
        metrics.METRICS.set_gauge("orvyne_job_queue_dead_letter", dead_letter)
        metrics.METRICS.set_gauge("orvyne_worker_active", 1 if (pending or running > 0) else 0)
        metrics.METRICS.set_gauge("orvyne_job_lease_stale", stale)
    except Exception:
        logger.debug("Job queue metrics could not be recorded", exc_info=True)


def claim_job(db: Session, worker_id: str, *, max_attempts: int = 5) -> Optional[Dict[str, Any]]:
    """Atomically claim exactly one job for a worker.

    A single UPDATE that updates every claimable row would mark many jobs
    running while returning only one — leaving the rest orphaned. Instead we:

    1. Select ONE candidate id (FOR UPDATE SKIP LOCKED on PostgreSQL, plain
       LIMIT 1 on SQLite), ordered oldest-first.
    2. Conditional UPDATE by primary key re-checking the claimable predicate,
       so concurrent workers cannot both claim the same row (the loser's
       UPDATE matches zero rows because the winner already changed status).

    Returns the exact row claimed, or None if no claimable job was available.
    """
    j = database.JOBS_TABLE.c
    for _ in range(max_attempts):
        now = _now()
        claimable = _claimable_filter(now)
        # Step 1: pick a single candidate id.
        candidate_query = (
            select(j.id)
            .where(claimable)
            .order_by(j.created_at.asc(), j.id.asc())
            .limit(1)
        )
        try:
            dialect = db.get_bind().dialect.name
        except Exception:  # noqa: BLE001 - dialect probing falls back to the configured engine
            dialect = database.engine.dialect.name
        if dialect == "postgresql":
            candidate_query = candidate_query.with_for_update(skip_locked=True)
        candidate_id = db.execute(candidate_query).scalar_one_or_none()
        if candidate_id is None:
            db.commit()
            return None
        # Step 2: conditional CAS update on exactly that id.
        stmt = (
            database.JOBS_TABLE.update()
            .where((j.id == candidate_id) & _claimable_filter(now))
            .values(
                status="running",
                worker_id=worker_id,
                lease_expires_at=now + timedelta(seconds=LEASE_SECONDS),
                claim_generation=j.claim_generation + 1,
                updated_at=now,
            )
            .returning(database.JOBS_TABLE)
        )
        row = db.execute(stmt).mappings().first()
        db.commit()
        if row is not None:
            return dict(row)
        # Another worker won this candidate; try the next one.
    return None


def heartbeat(db: Session, job_id: str, worker_id: str, *, claim_generation: int | None = None) -> bool:
    """Renew a job's lease. Returns False if the job is no longer owned.

    When claim_generation is provided, renewal only succeeds for the exact
    claim, so a stale worker cannot keep a job it no longer owns.
    """
    j = database.JOBS_TABLE.c
    conditions = (
        (j.job_id == job_id) & (j.worker_id == worker_id) & (j.status == "running")
    )
    if claim_generation is not None:
        conditions = conditions & (j.claim_generation == claim_generation)
    result = db.execute(
        database.JOBS_TABLE.update().where(conditions)
        .values(lease_expires_at=_now() + timedelta(seconds=LEASE_SECONDS))
    )
    db.commit()
    return (result.rowcount or 0) > 0  # type: ignore[attr-defined]


def complete_job(db: Session, job_id: str, worker_id: str, result_data: Dict[str, Any],
                 *, claim_generation: int | None = None) -> bool:
    """Mark a job succeeded. Only the owning worker of the active claim can
    complete it. A stale worker (lease expired / lost ownership) is rejected.
    """
    j = database.JOBS_TABLE.c
    conditions = (
        (j.job_id == job_id) & (j.worker_id == worker_id) & (j.status == "running")
    )
    if claim_generation is not None:
        conditions = conditions & (j.claim_generation == claim_generation)
    result = db.execute(
        database.JOBS_TABLE.update().where(conditions).values(
            status="succeeded",
            result_data=result_data,
            completed_at=_now(),
            worker_id=None,
            lease_expires_at=None,
        )
    )
    db.commit()
    return (result.rowcount or 0) > 0  # type: ignore[attr-defined]


def fail_job(db: Session, job_id: str, worker_id: str, error: Exception,
             *, claim_generation: int | None = None) -> str:
    """Handle a handler failure: retry with backoff, or dead-letter.

    Returns the resulting status: "retry_scheduled", "dead_letter", or
    "ignored" (another worker owns the job / stale claim).
    """
    j = database.JOBS_TABLE.c
    conditions = (
        (j.job_id == job_id) & (j.worker_id == worker_id) & (j.status == "running")
    )
    if claim_generation is not None:
        conditions = conditions & (j.claim_generation == claim_generation)
    row = db.execute(select(database.JOBS_TABLE).where(conditions)).mappings().first()
    if not row:
        return "ignored"

    error_info = {"type": type(error).__name__, "message": str(error)[:500]}
    permanent = isinstance(error, PermanentJobError)
    next_retry = int(row["retry_count"] or 0) + 1
    max_retries = int(row["max_retries"] or MAX_RETRIES_DEFAULT)

    # Use the same ownership conditions for the update so a concurrent
    # recovery/reclaim cannot be overwritten by this failure handling.
    if permanent or next_retry > max_retries:
        db.execute(
            database.JOBS_TABLE.update().where(conditions).values(
                status="dead_letter",
                error_info=error_info,
                retry_count=next_retry,
                completed_at=_now(),
                worker_id=None,
                lease_expires_at=None,
            )
        )
        db.commit()
        return "dead_letter"

    # Exponential backoff with jitter.
    delay = BASE_BACKOFF_SECONDS * (2 ** (next_retry - 1))
    delay += random.uniform(0, delay * 0.25)
    db.execute(
        database.JOBS_TABLE.update().where(conditions).values(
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
    """Return expired running jobs to the queue (worker crashed).

    Increments the retry count on recovery so a repeatedly crashing worker
    cannot loop forever; jobs exceeding max_retries are dead-lettered.
    """
    j = database.JOBS_TABLE.c
    now = _now()
    expired = (j.status == "running") & (j.lease_expires_at < now)
    # Dead-letter expired jobs that have exhausted their retries.
    db.execute(
        database.JOBS_TABLE.update().where(
            expired & (j.retry_count >= j.max_retries)
        ).values(
            status="dead_letter",
            error_info={"type": "WorkerCrash", "message": "lease expired; retry limit reached"},
            completed_at=now,
            worker_id=None,
            lease_expires_at=None,
        )
    )
    # Recover the rest, counting the crash as a retry attempt.
    result = db.execute(
        database.JOBS_TABLE.update().where(
            expired & (j.retry_count < j.max_retries)
        ).values(
            status="pending",
            worker_id=None,
            lease_expires_at=None,
            retry_count=j.retry_count + 1,
            next_retry_at=now,
            error_info={"type": "WorkerCrash", "message": "lease expired; recovered"},
        )
    )
    db.commit()
    metrics.METRICS.inc("orvyne_job_reconciliations_total", {"outcome": "crash_recovery"})
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


def reconcile_deadlines(db: Session) -> int:
    """Enforce execution deadlines across all non-terminal states.

    A deadline is the absolute time by which a job must have completed.
    Any job (pending, retry-scheduled or running) whose deadline has passed
    is terminal dead-letter; it can never remain pending/running forever.
    """
    j = database.JOBS_TABLE.c
    now = _now()
    result = db.execute(
        database.JOBS_TABLE.update()
        .where(
            j.status.in_(["pending", "running"]),
            j.execution_deadline.isnot(None),
            j.execution_deadline < now,
        )
        .values(
            status="dead_letter",
            error_info={
                "type": "DeadlineExceeded",
                "message": "execution deadline exceeded before completion",
            },
            completed_at=now,
            worker_id=None,
            lease_expires_at=None,
        )
    )
    db.commit()
    metrics.METRICS.inc("orvyne_job_reconciliations_total", {"outcome": "deadline_exceeded"})
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


def schedule_reconciliation(db: Session, user_id: str, *, idempotency_key: str | None = None) -> Dict[str, Any]:
    """Schedule a targeted reconciliation job for a user.

    Dedupes only against an *active* (pending/running) reconciliation job for
    the same user so completed/past jobs never block future legitimate runs.
    A unique idempotency key is still stored per scheduled job for DB-level
    traceability, but it is never reused across runs.
    """
    # Dedupe: do not create duplicate work while a reconciliation is already queued/running.
    active = db.execute(
        select(database.JOBS_TABLE.c.job_id).where(
            (database.JOBS_TABLE.c.job_type == "cross_service_reconciliation")
            & (database.JOBS_TABLE.c.status.in_(["pending", "running"]))
        )
    ).mappings().all()
    for row in active:
        existing = db.execute(
            select(database.JOBS_TABLE).where(database.JOBS_TABLE.c.job_id == row["job_id"])
        ).mappings().first()
        if existing and isinstance(existing.get("payload"), dict) and existing["payload"].get("user_id") == user_id:
            return dict(existing)

    key = idempotency_key or f"reconcile:{user_id}:{uuid.uuid4().hex}"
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


def list_dead_letters(db: Session, limit: int = 50) -> list[dict[str, Any]]:
    """Dead-lettered jobs, newest first, for operator inspection."""
    rows = db.execute(
        select(database.JOBS_TABLE)
        .where(database.JOBS_TABLE.c.status == "dead_letter")
        .order_by(database.JOBS_TABLE.c.updated_at.desc())
        .limit(max(1, min(int(limit), 200)))
    ).mappings().all()
    return [
        {
            "job_id": row["job_id"],
            "job_type": row["job_type"],
            "retry_count": int(row["retry_count"] or 0),
            "max_retries": int(row["max_retries"] or 0),
            "idempotency_key": row["idempotency_key"],
            "error_info": row["error_info"],
            "updated_at": str(row["updated_at"] or ""),
        }
        for row in rows
    ]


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
            try:
                _update_job_queue_metrics(db)
                pending = int(
                    db.execute(
                        select(func.count())
                        .select_from(database.JOBS_TABLE)
                        .where(database.JOBS_TABLE.c.status == "pending")
                    ).scalar()
                    or 0
                )
                metrics.METRICS.inc("orvyne_job_reconciliations_total", {"outcome": "pending_check"})
            except Exception:
                logger.debug("Job queue gauge could not be recorded", exc_info=True)
            recover_expired_jobs(db)
            reconcile_deadlines(db)
            job = claim_job(db, self.worker_id)
            if not job:
                return False
            job_id = job["job_id"]
            job_type = job.get("job_type") or "no_op"
            gen = int(job.get("claim_generation") or 0)
            handler = _HANDLERS.get(job_type)
            if handler is None:
                fail_job(db, job_id, self.worker_id,
                         PermanentJobError(f"No handler for {job_type}"), claim_generation=gen)
                return True

            # Execute handler with heartbeat tracking bound to our claim
            # generation so a stale worker cannot renew/complete a lost claim.
            stop_heartbeat = threading.Event()
            heartbeat_count = [0]

            def hb():
                while not stop_heartbeat.wait(HEARTBEAT_SECONDS):
                    hb_db = database.get_db_session()
                    try:
                        result = heartbeat(hb_db, job_id, self.worker_id, claim_generation=gen)
                        heartbeat_count[0] += 1
                        if result:
                            metrics.METRICS.inc("orvyne_job_heartbeats_total", {"outcome": "success"})
                        else:
                            metrics.METRICS.inc("orvyne_job_heartbeats_total", {"outcome": "stale_claim"})
                    except Exception:
                        metrics.METRICS.inc("orvyne_job_heartbeats_total", {"outcome": "heartbeat_error"})
                    finally:
                        hb_db.close()

            hb_thread = threading.Thread(target=hb, daemon=True)
            hb_thread.start()
            try:
                result = handler(db, job.get("payload") or {})
                completed = complete_job(db, job_id, self.worker_id, result or {}, claim_generation=gen)
                if completed:
                    metrics.METRICS.inc("orvyne_job_heartbeats_total", {"outcome": "handler_success"})
                    _audit("job_execution", job_id, "success", job_type=job_type)
                else:
                    metrics.METRICS.inc("orvyne_job_heartbeats_total", {"outcome": "handler_stale_rejected"})
                    _audit("job_execution", job_id, "stale_claim_rejected", job_type=job_type)
            except Exception as exc:  # noqa: BLE001 - handler failures mark the job failed, never crash the worker
                status = fail_job(db, job_id, self.worker_id, exc, claim_generation=gen)
                metrics.METRICS.inc("orvyne_job_heartbeats_total", {"outcome": f"handler_failed:{status}"})
                _audit("job_execution", job_id, status, job_type=job_type,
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


# ``npc_tick`` is owned by ``app.npc.runtime.handle_single_npc_tick``: it bases
# the advancement on the shared game clock and runs under a gateway lease.
# Registering a second handler here made the effective behaviour depend on
# import order, so this module deliberately does not register one.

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
