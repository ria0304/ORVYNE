"""Durable world history, snapshots and version reconciliation.

The living world needs memory that survives crashes and multiple gateways.
Rather than writing history synchronously in every request, producers
*enqueue* an outbox job (the durable ``jobs`` table) and the worker applies it:

    producer ──enqueue──▶ jobs table ──worker──▶ world_state_history
                                          ├──▶ world_state_versions (CAS bump)
                                          └──▶ world_snapshots

Enqueue keys are content-addressed (``history:<user>:<type>:<digest>``), so a
retried request or a replayed job never duplicates a record. Version bumps use
compare-and-swap on ``world_states.world_state_version``, so two gateways can
never silently lose a change. Snapshots are checksummed and pruned per key.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import delete, update

from .. import database
from ..job_worker import register_handler

logger = logging.getLogger(__name__)

HISTORY_JOB = "world_history_write"
SNAPSHOT_JOB = "world_snapshot"

HISTORY_RETENTION_DAYS = int(os.getenv("ORVYNE_WORLD_HISTORY_DAYS", "30"))
MAX_SNAPSHOTS_PER_KEY = int(os.getenv("ORVYNE_WORLD_SNAPSHOTS_PER_KEY", "24"))
MAX_VERSION_ROWS = int(os.getenv("ORVYNE_WORLD_VERSION_ROWS", "5000"))


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


# ── Outbox producers ────────────────────────────────────────────────────────


def enqueue_job(
    db: Any,
    *,
    job_type: str,
    payload: Dict[str, Any],
    idempotency_key: str,
    max_retries: int = 5,
) -> Dict[str, Any]:
    """Insert an outbox job in the caller's transaction without committing.

    A savepoint makes a duplicate idempotency key a no-op instead of an error
    that poisons the caller's session. The caller's own commit persists the
    job atomically together with whatever state it was recording.
    """
    from sqlalchemy.exc import IntegrityError

    job_id = uuid.uuid4().hex
    try:
        with db.begin_nested():
            db.execute(
                database.JOBS_TABLE.insert().values(
                    job_id=job_id,
                    status="pending",
                    retry_count=0,
                    max_retries=max_retries,
                    idempotency_key=idempotency_key,
                    job_type=job_type,
                    payload=payload,
                    created_at=_now(),
                )
            )
    except IntegrityError:
        return {"job_id": None, "job_type": job_type, "deduped": True}
    return {
        "job_id": job_id,
        "job_type": job_type,
        "payload": payload,
        "idempotency_key": idempotency_key,
        "deduped": False,
    }


def enqueue_world_change(
    db: Any,
    user_id: str,
    change_type: str,
    new_state: Dict[str, Any],
    previous_state: Optional[Dict[str, Any]] = None,
    *,
    changed_by: str = "system",
    reason: Optional[str] = None,
) -> Dict[str, Any]:
    """Enqueue one world-state change for durable recording (idempotent)."""
    payload = {
        "user_id": user_id or "",
        "change_type": change_type,
        "new_state": new_state,
        "previous_state": previous_state,
        "changed_by": changed_by,
        "reason": reason,
    }
    idempotency_key = f"history:{user_id}:{change_type}:{_digest(payload)[:20]}"
    # Carry the content key with the payload so worker retries can recognise a
    # record that was committed before the job was marked succeeded.
    payload["dedupe_key"] = idempotency_key
    return enqueue_job(
        db,
        job_type=HISTORY_JOB,
        payload=payload,
        idempotency_key=idempotency_key,
    )


def enqueue_snapshot(
    db: Any,
    user_id: str,
    state_key: str,
    state_data: Dict[str, Any],
    *,
    snapshot_type: str = "periodic",
) -> Dict[str, Any]:
    """Enqueue a snapshot of one world-state slice (idempotent per content)."""
    payload = {
        "user_id": user_id or "",
        "state_key": state_key,
        "state_data": state_data,
        "snapshot_type": snapshot_type,
    }
    return enqueue_job(
        db,
        job_type=SNAPSHOT_JOB,
        payload=payload,
        idempotency_key=f"snapshot:{user_id}:{state_key}:{_digest(state_data)[:20]}",
    )


# ── Workers ────────────────────────────────────────────────────────────────


def _bump_version(
    db: Any,
    user_id: str,
    state_key: str,
    state_hash: str,
    source_event: Optional[str] = None,
    attempts: int = 8,
) -> int:
    """CAS-increment ``world_states.world_state_version``; record the version."""
    for _ in range(attempts):
        row = db.query(database.WorldStates).filter_by(user_id=user_id).first()
        if row is None:
            # The world row may not exist yet (history recorded before first
            # visit); create it so versioning starts from a stable baseline.
            row = database.WorldStates(user_id=user_id)
            db.add(row)
            db.flush()
        expected = int(row.world_state_version or 0)
        result = db.execute(
            update(database.WorldStates)
            .where(
                database.WorldStates.id == row.id,
                database.WorldStates.world_state_version == expected,
            )
            .values(world_state_version=expected + 1)
        )
        if int(result.rowcount or 0) == 1:
            db.add(
                database.WorldStateVersions(
                    user_id=user_id,
                    version=expected + 1,
                    state_key=state_key,
                    state_hash=state_hash,
                    source_event=source_event,
                    occurred_at=_now(),
                    resolved_at=_now(),
                    resolution="newer_wins",
                )
            )
            # The caller commits the version together with its history record.
            return expected + 1
        db.rollback()
    raise RuntimeError(f"Concurrent world-state update for {user_id}/{state_key}")


@register_handler(HISTORY_JOB)
def handle_world_history_write(db: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Apply one outbox history record. Idempotent: the job key dedupes."""
    user_id = str(payload.get("user_id") or "")
    change_type = str(payload.get("change_type") or "unknown")
    new_state = payload.get("new_state") or {}
    if not user_id:
        raise RuntimeError("world_history_write requires user_id")

    dedupe_key = str(payload.get("dedupe_key") or "") or None
    if dedupe_key:
        existing = db.query(database.WorldStateHistory).filter_by(dedupe_key=dedupe_key).first()
        if existing is not None:
            world = db.query(database.WorldStates).filter_by(user_id=user_id).first()
            version = int(world.world_state_version or 0) if world else 0
            return {
                "user_id": user_id,
                "change_type": change_type,
                "version": version,
                "deduped": True,
            }

    state_hash = _digest(new_state)
    version = _bump_version(db, user_id, change_type, state_hash, source_event=change_type)

    db.add(
        database.WorldStateHistory(
            user_id=user_id,
            change_type=change_type,
            previous_state=payload.get("previous_state"),
            new_state=new_state,
            changed_by=str(payload.get("changed_by") or "system")[:255],
            changed_at=_now(),
            reason=(payload.get("reason") or None),
            dedupe_key=dedupe_key,
        )
    )
    from sqlalchemy.exc import IntegrityError

    try:
        # One commit makes the version bump and the history row atomic.
        db.commit()
    except IntegrityError:
        # A concurrent retry of the same outbox record won the unique key.
        db.rollback()
        return {"user_id": user_id, "change_type": change_type, "deduped": True}
    return {"user_id": user_id, "change_type": change_type, "version": version}


@register_handler(SNAPSHOT_JOB)
def handle_world_snapshot(db: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Store a checksummed snapshot unless it is identical to the latest."""
    user_id = str(payload.get("user_id") or "")
    state_key = str(payload.get("state_key") or "world")
    state_data = payload.get("state_data") or {}
    if not user_id:
        raise RuntimeError("world_snapshot requires user_id")

    checksum = _digest(state_data)
    latest = (
        db.query(database.WorldSnapshots)
        .filter_by(user_id=user_id, state_key=state_key)
        .order_by(database.WorldSnapshots.id.desc())
        .first()
    )
    if latest is not None and latest.checksum == checksum:
        return {"user_id": user_id, "state_key": state_key, "skipped": "unchanged"}

    db.add(
        database.WorldSnapshots(
            user_id=user_id,
            snapshot_type=str(payload.get("snapshot_type") or "periodic"),
            state_key=state_key,
            state_data=state_data,
            generated_at=_now(),
            checksum=checksum,
        )
    )
    db.commit()
    pruned = prune_snapshots(db, user_id=user_id, state_key=state_key)
    return {"user_id": user_id, "state_key": state_key, "checksum": checksum, "pruned": pruned}


# ── Queries ────────────────────────────────────────────────────────────────


def query_timeline(
    db: Any,
    user_id: str,
    *,
    limit: int = 50,
    change_type: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Most recent world changes for a user, newest first."""
    query = db.query(database.WorldStateHistory).filter_by(user_id=user_id)
    if change_type:
        query = query.filter_by(change_type=change_type)
    rows = query.order_by(database.WorldStateHistory.id.desc()).limit(max(1, min(500, limit))).all()
    return [
        {
            "change_type": row.change_type,
            "previous_state": row.previous_state,
            "new_state": row.new_state,
            "changed_by": row.changed_by,
            "changed_at": row.changed_at.isoformat() if row.changed_at else None,
            "reason": row.reason,
        }
        for row in rows
    ]


def latest_snapshot(db: Any, user_id: str, state_key: str) -> Optional[Dict[str, Any]]:
    row = (
        db.query(database.WorldSnapshots)
        .filter_by(user_id=user_id, state_key=state_key)
        .order_by(database.WorldSnapshots.id.desc())
        .first()
    )
    if row is None:
        return None
    return {
        "state_key": row.state_key,
        "state_data": row.state_data,
        "checksum": row.checksum,
        "generated_at": row.generated_at.isoformat() if row.generated_at else None,
        "snapshot_type": row.snapshot_type,
    }


# ── Retention and recovery ────────────────────────────────────────────────


def prune_snapshots(db: Any, *, user_id: Optional[str] = None, state_key: Optional[str] = None) -> int:
    """Keep only the newest ``MAX_SNAPSHOTS_PER_KEY`` snapshots per key."""
    query = db.query(database.WorldSnapshots)
    if user_id:
        query = query.filter_by(user_id=user_id)
    if state_key:
        query = query.filter_by(state_key=state_key)
    keys = {(row.user_id, row.state_key) for row in query.all()}
    removed = 0
    for owner, key in keys:
        ids = [
            row.id
            for row in db.query(database.WorldSnapshots)
            .filter_by(user_id=owner, state_key=key)
            .order_by(database.WorldSnapshots.id.desc())
            .all()
        ]
        stale = ids[MAX_SNAPSHOTS_PER_KEY:]
        if stale:
            db.execute(delete(database.WorldSnapshots).where(database.WorldSnapshots.id.in_(stale)))
            removed += len(stale)
    db.commit()
    return removed


def reconcile_on_startup(db: Any, *, keep_days: Optional[int] = None) -> Dict[str, Any]:
    """Recover and clean after restarts: prune old history, report conflicts.

    Safe to run on every gateway start and idempotent. Unresolved version rows
    indicate a process died between a CAS bump and its resolution marker; they
    are reported and closed as ``newer_wins`` because the CAS itself is atomic.
    """
    keep_days = HISTORY_RETENTION_DAYS if keep_days is None else max(1, int(keep_days))
    cutoff = _now() - timedelta(days=keep_days)

    removed_history = db.execute(
        delete(database.WorldStateHistory).where(database.WorldStateHistory.changed_at < cutoff)
    ).rowcount or 0

    unresolved_rows = (
        db.query(database.WorldStateVersions)
        .filter(database.WorldStateVersions.resolved_at.is_(None))
        .all()
    )
    for row in unresolved_rows:
        row.resolution = row.resolution or "newer_wins"
        row.resolved_at = _now()
    db.commit()

    total_versions = db.query(database.WorldStateVersions).count()
    removed_versions = 0
    if total_versions > MAX_VERSION_ROWS:
        stale_ids = [
            row.id
            for row in db.query(database.WorldStateVersions)
            .order_by(database.WorldStateVersions.id.asc())
            .limit(total_versions - MAX_VERSION_ROWS)
            .all()
        ]
        db.execute(delete(database.WorldStateVersions).where(database.WorldStateVersions.id.in_(stale_ids)))
        db.commit()
        removed_versions = len(stale_ids)

    removed_snapshots = prune_snapshots(db)
    result = {
        "history_removed": int(removed_history),
        "versions_closed": len(unresolved_rows),
        "versions_removed": removed_versions,
        "snapshots_removed": removed_snapshots,
        "retention_days": keep_days,
    }
    logger.info("World history reconciliation: %s", result)
    return result


# ── Offline summary ───────────────────────────────────────────────────────


def offline_summary(db: Any, user_id: str, *, since: Optional[datetime] = None, limit: int = 10) -> Dict[str, Any]:
    """'While you were away' digest from recorded world changes."""
    query = db.query(database.WorldStateHistory).filter_by(user_id=user_id)
    if since is not None:
        query = query.filter(database.WorldStateHistory.changed_at > since)
    rows = query.order_by(database.WorldStateHistory.id.desc()).limit(max(1, min(100, limit))).all()
    return {
        "since": since.isoformat() if since else None,
        "count": len(rows),
        "highlights": [
            {"change_type": row.change_type, "at": row.changed_at.isoformat() if row.changed_at else None,
             "reason": row.reason}
            for row in rows
        ],
    }


__all__ = [
    "HISTORY_JOB",
    "SNAPSHOT_JOB",
    "enqueue_job",
    "enqueue_snapshot",
    "enqueue_world_change",
    "handle_world_history_write",
    "handle_world_snapshot",
    "latest_snapshot",
    "offline_summary",
    "prune_snapshots",
    "query_timeline",
    "reconcile_on_startup",
]