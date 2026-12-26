"""Dynamic world events: creation, scheduling, registration, attendance, rewards.

Two event stores exist:

* ``world_events`` -- popup / daily / weekly / monthly / seasonal / surprise
  events, created by players or the system.
* ``world_event_management`` -- scheduled single-day events, activated by the
  day tick (see ``create_scheduled_event``).

Every event is a durable fact: starting one records a world timeline entry,
a destination history change (when targeted) and a world notification; every
registration and reward is recorded in the event tables and the player
impact log.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ... import database
from ...job_worker import register_handler
from .. import player_progression
from . import core
from .core import new_id

logger = logging.getLogger(__name__)

WORLD_EVENTS_JOB = "living_world_event_tick"

DEFAULT_EVENT_REWARDS: tuple[Dict[str, Any], ...] = (
    {"type": "coins", "amount": 15},
    {"type": "xp", "amount": 20},
)


def _event_payload(row: Any) -> Dict[str, Any]:
    return {
        "event_id": row.event_id,
        "event_type": row.event_type,
        "title": row.title,
        "description": row.description,
        "season": row.season,
        "start_hour": row.start_hour,
        "duration_hours": row.duration_hours,
        "target_destination": row.target_destination,
        "max_participants": row.max_participants,
        "participant_count": row.participant_count,
        "is_running": bool(row.is_running),
        "event_data": row.event_data,
    }


def create_world_event(
    db: Session,
    *,
    user_id: str,
    event_type: str,
    title: str,
    description: Optional[str] = None,
    event_data: Optional[Dict[str, Any]] = None,
    start_hour: Optional[int] = None,
    duration_hours: Optional[int] = None,
    target_destination: Optional[str] = None,
    max_participants: Optional[int] = None,
    season: Optional[str] = None,
    day_index_within_season: Optional[int] = None,
) -> Dict[str, Any]:
    """Create a world event and return its payload."""
    if not title or not str(title).strip():
        raise ValueError("event title is required")
    event_id = new_id("world-event")
    row = database.WorldEvent(
        event_id=event_id,
        event_type=event_type,
        title=str(title)[:120],
        description=description,
        season=season,
        day_index_within_season=day_index_within_season,
        start_hour=int(start_hour if start_hour is not None else 8),
        duration_hours=int(duration_hours if duration_hours is not None else 8),
        target_destination=target_destination,
        max_participants=max_participants,
        is_running=(event_type in ("popup", "surprise")),
        event_data=event_data if event_data is not None else {"rewards": [dict(r) for r in DEFAULT_EVENT_REWARDS]},
    )
    db.add(row)
    db.flush()
    return _event_payload(row)


def list_world_events(db: Session, *, running_only: bool = False) -> List[Dict[str, Any]]:
    query = db.query(database.WorldEvent)
    if running_only:
        query = query.filter(database.WorldEvent.is_running.is_(True))
    rows = query.order_by(database.WorldEvent.created_at.desc()).all()
    return [_event_payload(row) for row in rows]


def get_world_event(db: Session, event_id: str) -> Optional[Any]:
    return db.query(database.WorldEvent).filter_by(event_id=event_id).first()


def create_scheduled_event(
    db: Session,
    *,
    user_id: str,
    title: str,
    description: Optional[str] = None,
    scheduled_day: int,
    target_destination: Optional[str] = None,
    max_participants: Optional[int] = None,
) -> Any:
    """Create a scheduled single-day event (activated on its day)."""
    event_id = new_id("world-event")
    row = database.WorldEventManagement(
        event_id=event_id,
        organizer_user_id=user_id,
        event_type="scheduled",
        title=str(title)[:120],
        description=description,
        scheduled_day=int(scheduled_day),
        target_destination=target_destination,
        max_participants=max_participants,
    )
    db.add(row)
    db.flush()
    return row


def activate_scheduled_events(db: Session, day: int) -> int:
    """Activate events scheduled for ``day`` and finish any left running."""
    day = int(day)
    changed = 0
    rows = db.query(database.WorldEventManagement).filter(
        database.WorldEventManagement.cancelled_at.is_(None)
    ).all()
    for row in rows:
        scheduled_day = int(row.scheduled_day or 0)
        event = db.query(database.WorldEvent).filter_by(event_id=row.event_id).first()
        if scheduled_day < day:
            row_changed = bool(row.is_active)
            running = bool(event is not None and event.is_running)
            if row.is_active:
                row.is_active = False
            if event is not None and running:
                event.is_running = False
                _record_event_side_effects(db, event, running=False, day_index=day)
            if row_changed or running:
                changed += 1
            continue
        if scheduled_day != day:
            continue
        row_changed = not bool(row.is_active)
        if row_changed:
            row.is_active = True
        if event is None:
            event = database.WorldEvent(
                event_id=row.event_id,
                event_type="scheduled",
                title=row.title,
                description=row.description,
                target_destination=row.target_destination,
                max_participants=row.max_participants,
                start_hour=int((row.scheduled_hour or 14)),
                duration_hours=1,
                is_running=False,
                event_data={"rewards": [dict(r) for r in DEFAULT_EVENT_REWARDS]},
            )
            db.add(event)
            db.flush()
        event_changed = not bool(event.is_running)
        if event_changed:
            event.is_running = True
            _record_event_side_effects(db, event, running=True, day_index=day)
        if row_changed or event_changed:
            changed += 1
    return changed


def _record_event_side_effects(db: Session, row: Any, *, running: bool, day_index: int) -> None:
    """Record destination/history/timeline/notification effects of an event."""
    if row.target_destination:
        core.record_destination_history(
            db,
            destination_id=row.target_destination,
            user_id=row.target_destination,
            change_type="event",
            new_state={"event": row.title, "active": bool(running)},
            changed_by=row.event_id,
            reason=f"world event {row.event_id}",
        )
    core.record_timeline(
        db,
        event_id=f"timeline:{row.event_id}",
        event_type="event",
        title=row.title,
        description=row.description,
        season=row.season,
        day_index=int(day_index),
        destination_id=row.target_destination,
        actor_user_id=row.event_id,
        metadata={"source": "world_event", "running": bool(running)},
    )
    core.create_world_notification(
        db,
        title=row.title,
        body=f"The world event “{row.title}” is now {'running' if running else 'finished'}.",
        kind="event",
        related_entity_type="event",
        related_entity_id=row.event_id,
    )


def set_world_event_running(db: Session, event_id: str, running: bool, *, day_index: int = 0) -> Any:
    """Set an event's running flag and record its world effects once."""
    row = db.query(database.WorldEvent).filter_by(event_id=event_id).first()
    if row is None:
        raise LookupError(f"unknown world event: {event_id}")
    if bool(row.is_running) == bool(running):
        return row
    row.is_running = bool(running)
    _record_event_side_effects(db, row, running=running, day_index=day_index)
    db.flush()
    return row


def expire_world_event(db: Session, event_id: str, *, day_index: int = 0) -> Any:
    row = db.query(database.WorldEvent).filter_by(event_id=event_id).first()
    if row is None:
        raise LookupError(f"unknown world event: {event_id}")
    if bool(row.is_running):
        set_world_event_running(db, event_id, False, day_index=day_index)
    return row


def register_for_event(db: Session, user_id: str, event_id: str) -> Dict[str, Any]:
    """Register the user for a running world event (idempotent)."""
    event = get_world_event(db, event_id)
    if event is None:
        raise LookupError(f"unknown world event: {event_id}")
    existing = (
        db.query(database.WorldEventRegistration)
        .filter_by(event_id=event_id, user_id=user_id)
        .first()
    )
    if existing is not None:
        return {"registered": True, "replayed": True, "event": _event_payload(event)}
    if not bool(event.is_running):
        raise LookupError(f"event is not running: {event_id}")
    if event.max_participants is not None and int(event.participant_count or 0) >= int(event.max_participants):
        raise LookupError("event is full")
    registration = database.WorldEventRegistration(event_id=event_id, user_id=user_id)
    db.add(registration)
    db.flush()
    event.participant_count = int(event.participant_count or 0) + 1
    player_progression.record_progress_event(
        db,
        user_id=user_id,
        day=0,
        kind="event",
        title="Joined world event",
        details={"key": event_id, "skill": "social", "reputation_delta": 0.01, "influence_delta": 0.01},
    )
    core.record_player_impact(
        db, user_id=user_id, action_type="event_register", target_id=event_id,
        target_type="event", effect_on="reputation",
        effect_description=f"registered for world event {event_id}",
    )
    core.record_timeline(
        db,
        event_id=new_id("timeline"),
        event_type="player",
        title=f"Registered for “{event.title}”",
        day_index=0,
        actor_user_id=user_id,
    )
    db.flush()
    return {"registered": True, "replayed": False, "event": _event_payload(event)}


def set_event_registration_attendance(
    db: Session,
    user_id: str,
    event_id: str,
    *,
    attended: bool = True,
    quality: Optional[str] = None,
) -> None:
    row = (
        db.query(database.WorldEventRegistration)
        .filter_by(event_id=event_id, user_id=user_id)
        .first()
    )
    if row is None:
        raise LookupError(f"unknown registration for event {event_id} and user {user_id}")
    row.attended = bool(attended)
    if quality is not None:
        row.attendance_quality = quality


def claim_world_event_reward(db: Session, user_id: str, event_id: str) -> Dict[str, Any]:
    """Claim the configured rewards for an event registration (idempotent)."""
    event = get_world_event(db, event_id)
    if event is None:
        raise LookupError(f"unknown world event: {event_id}")
    event_title = str(event.title)
    registration = (
        db.query(database.WorldEventRegistration)
        .filter_by(event_id=event_id, user_id=user_id)
        .first()
    )
    if registration is None:
        raise LookupError(f"not registered for event {event_id}")
    if registration.reward_claimed:
        return {"claimed": False, "replayed": True, "event": _event_payload(event)}
    rewards: list[dict[str, Any]] = [dict(r) for r in DEFAULT_EVENT_REWARDS]
    if isinstance(event.event_data, dict) and isinstance(event.event_data.get("rewards"), list):
        rewards = [dict(r) for r in event.event_data["rewards"] if isinstance(r, dict)]
    for reward in rewards:
        rtype = str(reward.get("type") or "coins")
        amount = max(0, int(reward.get("amount") or 0))
        dedupe = f"world-event-reward:{event_id}:{user_id}:{rtype}"
        if rtype == "xp":
            from ...services import progression_service

            progression_service.award_xp(
                db, user_id, "companion", amount,
                f"world_event:{event_id}", dedupe_key=dedupe,
            )
        else:
            from ... import mall

            mall.apply_credit_delta(
                db, user_id, amount=amount, kind="world_event_reward",
                description=f"World event reward: {event_title}",
                idempotency_key=dedupe, commit=False,
            )
        db.add(
            database.WorldEventReward(
                event_id=event_id,
                user_id=user_id,
                reward_type=rtype,
                reward_amount=amount,
                dedupe_key=dedupe,
            )
        )
    registration.reward_claimed = True
    registration.attended = True
    core.record_timeline(
        db,
        event_id=new_id("timeline"),
        event_type="player",
        title=f"Claimed world event reward for “{event_title}”",
        day_index=0,
        actor_user_id=user_id,
    )
    db.flush()
    return {"claimed": True, "replayed": False, "event": _event_payload(event)}


def list_event_registrations(db: Session, event_id: Optional[str] = None) -> List[Dict[str, Any]]:
    query = db.query(database.WorldEventRegistration)
    if event_id is not None:
        query = query.filter_by(event_id=event_id)
    return [
        {
            "event_id": row.event_id,
            "user_id": row.user_id,
            "attended": bool(row.attended),
            "reward_claimed": bool(row.reward_claimed),
            "attendance_quality": row.attendance_quality,
        }
        for row in query.all()
    ]


# ─── NPC reactions ───────────────────────────────────────────────────────────


def apply_event_reactions(db: Session, event: Any, *, now: Optional[float] = None) -> Dict[str, int]:
    """Let NPCs at the event's destination react (attend or skip)."""
    target = event.target_destination
    if not target or not bool(event.is_running):
        return {"applied": 0}
    if now is None:
        now = _current_game_time(db)
    applied = 0
    for state in db.query(database.NpcLifeState).all():
        if (state.current_place or "") != target:
            continue
        try:
            from ...npc import events as npc_events

            npc_events.consider_event(
                state,
                {"title": event.title, "place": target},
                now=now,
            )
            applied += 1
        except Exception:
            logger.debug("npc event reaction failed for %s", state.npc_id, exc_info=True)
            _fallback_reaction(state, event, now=now)
    return {"applied": applied}


def _fallback_reaction(state: Any, event: Any, *, now: float) -> None:
    """Record a minimal attend/skip decision for an NPC whose state is inert."""
    story = dict(state.story or {})
    rsvps = list(story.get("event_rsvps") or [])
    rsvps.append({"day": round(float(now), 3), "title": str(event.title), "attend": False})
    story["event_rsvps"] = rsvps[-10:]
    state.story = story


def _current_game_time(db: Session) -> float:
    try:
        from ...npc import runtime as npc_runtime

        return float(npc_runtime.world_game_time(db))
    except Exception:  # noqa: BLE001 - game time is best-effort
        return 0.0


@register_handler(WORLD_EVENTS_JOB)
def handle_world_event_tick(db: Session, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Day job: activate scheduled events, expire finished ones."""
    day = int((payload or {}).get("day") or 0)
    changed = activate_scheduled_events(db, day)
    running = db.query(database.WorldEvent).filter(database.WorldEvent.is_running.is_(True)).all()
    expired = 0
    for row in running:
        end_hour = float(row.start_hour or 0) + float(row.duration_hours or 0)
        if end_hour <= float(day) + 1:
            set_world_event_running(db, row.event_id, False, day_index=int(row.day_index_within_season or 0))
            expired += 1
    for row in db.query(database.WorldEvent).filter(database.WorldEvent.is_running.is_(True)).all():
        apply_event_reactions(db, row)
    db.flush()
    return {"day": day, "scheduled_event_changes": changed, "expired": expired}


__all__ = [
    "WORLD_EVENTS_JOB",
    "activate_scheduled_events",
    "apply_event_reactions",
    "claim_world_event_reward",
    "create_scheduled_event",
    "create_world_event",
    "expire_world_event",
    "get_world_event",
    "handle_world_event_tick",
    "list_event_registrations",
    "list_world_events",
    "register_for_event",
    "set_event_registration_attendance",
    "set_world_event_running",
]
