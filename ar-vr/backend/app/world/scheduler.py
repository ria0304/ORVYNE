"""Durable world scheduler: idempotent day ticks derived from the clock.

The world does not need a tick loop to *be* correct: its environment is a pure
function of (user, day, season) and is derived on read. The scheduler exists to
give the world a durable *record* of what happened while nobody was watching,
and to apply day-boundary effects (economic events, seasonal snapshots) even
across restarts.

Design:
  - One outbox job per user-day (``daytick:<user>:<day>``) is the idempotency
    unit, so a 30-day absence costs 30 jobs, not thousands of ticks.
  - Jobs are only enqueued for a bounded replay window, so long absences are
    summarised rather than replayed forever.
  - The handler is append-only: it records history through the history
    service (itself idempotent) and flips economy event activation flags.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List

from .. import database
from ..game import clock as game_clock
from ..job_worker import register_handler
from . import simulation as world_simulation

logger = logging.getLogger(__name__)

DAY_TICK_JOB = "world_day_tick"
SWEEP_JOB = "world_tick_sweep"

MAX_REPLAY_DAYS = 30
SWEEP_USER_LIMIT = int(__import__("os").getenv("ORVYNE_WORLD_SWEEP_USERS", "200"))


def day_summary(user_id: str, day: int) -> Dict[str, Any]:
    """Deterministic summary of one game day (pure; no database)."""
    day = max(0, int(day))
    season = world_simulation.season_for_day(day)
    weathers = [
        world_simulation.weather_for(user_id, day, segment * world_simulation.WEATHER_SEGMENT_HOURS + 3, season)
        for segment in range(24 // world_simulation.WEATHER_SEGMENT_HOURS)
    ]
    event = world_simulation.event_for(user_id, day, season)
    return {
        "user_id": user_id,
        "day": day,
        "season": season,
        "weather": weathers,
        "event": {"id": event.get("id"), "type": event.get("type"), "title": event.get("title")},
        "holiday": game_clock.get_holiday_name(season, day),
    }


def run_due_ticks(
    db: Any,
    user_id: str,
    day_index: int,
    *,
    max_replay_days: int = MAX_REPLAY_DAYS,
) -> Dict[str, Any]:
    """Enqueue idempotent day ticks for the replay window ending at ``day_index``.

    Inserts into the caller's transaction (no commit): the caller owns the
    commit, so ticks persist exactly when the surrounding world write does.
    """
    from . import history

    day = max(0, int(day_index))
    first = max(0, day - max(1, int(max_replay_days)) + 1)
    submitted = 0
    for d in range(first, day + 1):
        history.enqueue_job(
            db,
            job_type=DAY_TICK_JOB,
            payload=day_summary(user_id, d),
            idempotency_key=f"daytick:{user_id}:{d}",
            max_retries=3,
        )
        submitted += 1
    return {
        "user_id": user_id,
        "day": day,
        "first_day": first,
        "replay_days": day - first + 1,
        "ticks": submitted,
    }


def _activate_scheduled_events(db: Any, day: int) -> int:
    """Flip ``world_event_management.is_active`` for events scheduled on ``day``.

    Events are single-day unless their ``description``/metadata says otherwise;
    cancellations are respected. Idempotent: only real transitions are written.
    """
    changed = 0
    try:
        rows = db.query(database.WorldEventManagement).filter(
            database.WorldEventManagement.cancelled_at.is_(None)
        ).all()
    except Exception:  # table may be absent in minimal deployments
        logger.debug("scheduled world events unavailable", exc_info=True)
        return 0
    for row in rows:
        should_be_active = int(row.scheduled_day or 0) == int(day)
        if bool(row.is_active) != should_be_active:
            row.is_active = should_be_active
            changed += 1
    if changed:
        db.commit()
    return changed


@register_handler(DAY_TICK_JOB)
def handle_world_day_tick(db: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Apply one day's durable effects (idempotent through the history outbox)."""
    from . import history

    user_id = str(payload.get("user_id") or "")
    day = int(payload.get("day") or 0)
    if not user_id:
        raise RuntimeError("world_day_tick requires user_id")

    summary = {k: payload.get(k) for k in ("season", "weather", "event", "holiday")}
    history.enqueue_world_change(
        db, user_id, "day_tick", summary,
        changed_by="scheduler", reason=f"day {day}",
    )
    if day % world_simulation.SIM_DAYS_PER_SEASON == 0:
        # The day summary carries one weather per 6-hour segment, but the
        # world state stores a single weather string: a snapshot with the list
        # could never be restored (the restore path skips non-strings).
        snapshot_state = dict(summary)
        if isinstance(snapshot_state.get("weather"), list):
            segments = [str(entry) for entry in snapshot_state["weather"] if entry]
            snapshot_state["weather"] = segments[0] if segments else "clear"
        history.enqueue_snapshot(db, user_id, "environment", snapshot_state, snapshot_type="periodic")
    event_changes = _activate_scheduled_events(db, day)
    # Outbox enqueues no longer commit; the worker owns this session's commit.
    db.commit()
    return {"day": day, "scheduled_event_changes": event_changes}


@register_handler(SWEEP_JOB)
def handle_world_tick_sweep(db: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Worker entry point for a bounded offline-progression sweep."""
    return sweep_active_users(db, limit=int((payload or {}).get("limit") or SWEEP_USER_LIMIT))


def sweep_active_users(db: Any, *, limit: int = SWEEP_USER_LIMIT) -> Dict[str, Any]:
    """Enqueue day ticks for recently-active users (bounded batch).

    Uses presence sessions when available; otherwise the most recently
    updated world states. Exists so offline progression is recorded even if
    the user never opens the world.
    """
    now = datetime.now(timezone.utc)
    users: List[str] = []
    try:
        rows = (
            db.query(database.PresenceSessions.user_id)
            .filter(database.PresenceSessions.closed_epoch.is_(None))
            .order_by(database.PresenceSessions.heartbeat_epoch.desc())
            .limit(limit)
            .all()
        )
        users = [row[0] for row in rows if row[0]]
    except Exception:
        logger.debug("presence sweep unavailable", exc_info=True)
    if not users:
        rows = (
            db.query(database.WorldStates.user_id)
            .order_by(database.WorldStates.updated_at.desc())
            .limit(limit)
            .all()
        )
        users = [row[0] for row in rows if row[0]]

    processed = 0
    for user_id in dict.fromkeys(users):
        state = world_simulation.WorldSimulation(db, user_id).snapshot()
        run_due_ticks(db, user_id, int(state["day_index"]))
        db.commit()
        processed += 1
    return {"users": processed, "swept_at": now.isoformat()}


__all__ = [
    "DAY_TICK_JOB",
    "MAX_REPLAY_DAYS",
    "SWEEP_JOB",
    "day_summary",
    "handle_world_day_tick",
    "run_due_ticks",
    "sweep_active_users",
]