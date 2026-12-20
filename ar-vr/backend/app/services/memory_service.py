"""ORVYNE Memories: one personal timeline over the systems that own history.

This module is read-only with respect to every source. It aggregates the
authenticated user's own activity, gallery captures, Galleria purchases, pet
care, Luna reminders and progression into a single ordered feed, and stores
small user-chosen favourites separately.

Nothing is inferred or fabricated: every entry corresponds to a real row that
already exists for that user, and every query is scoped by ``user_id``.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy.orm import Session

from ...app import database

MAX_LIMIT = 100
DEFAULT_LIMIT = 40
MAX_SNAPSHOT_BYTES = 2000

MEMORY_SOURCES = ("activity", "capture", "purchase", "pet", "reminder", "achievement")

ACTIVITY_TITLES = {
    "pet_adopted": "Adopted a companion",
    "pet_cared": "Cared for a companion",
    "npc_conversation": "Chatted with a neighbour",
    "luna_reminder_created": "Set a reminder",
    "luna_chat": "Talked with Luna",
    "furniture_placed": "Placed furniture",
    "capture_saved": "Saved a photo",
    "outfit_saved": "Saved an outfit",
    "craft_completed": "Crafted an item",
    "venue_visited": "Visited a venue",
}

PET_ACTION_TITLES = {
    "adopt": "joined your home",
    "feed": "was fed",
    "play": "played with you",
    "groom": "was groomed",
    "rest": "took a nap",
    "walk": "went for a walk",
    "train": "trained with you",
}


def _iso_utc(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _parse_before(before: Optional[str]) -> Optional[datetime]:
    if not before:
        return None
    # Query strings often turn the '+' of a UTC offset into a space.
    raw = str(before).strip().replace(" ", "+")
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return parsed
    return parsed.astimezone(timezone.utc).replace(tzinfo=None)


def _entry(
    memory_id: str,
    source: str,
    title: str,
    at: Optional[datetime],
    detail: Optional[Dict[str, Any]] = None,
    ref: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    return {
        "memory_id": memory_id,
        "source": source,
        "title": title,
        "at": _iso_utc(at),
        "detail": detail or {},
        "ref": ref or {},
    }


def _sort_key(entry: Dict[str, Any]) -> str:
    return str(entry.get("at") or "")


def _wanted(sources: Optional[Iterable[str]]) -> set[str]:
    requested = {str(source).strip().lower() for source in (sources or []) if str(source).strip()}
    valid = requested & set(MEMORY_SOURCES)
    return valid or set(MEMORY_SOURCES)


def _query(db: Session, model: Any, user_column: Any, user_id: str, before: Optional[datetime]):
    query = db.query(model).filter(user_column == user_id)
    if before is not None and hasattr(model, "created_at"):
        query = query.filter(model.created_at < before)
    return query


def collect_memories(
    db: Session,
    user_id: str,
    sources: Optional[Iterable[str]] = None,
    limit: int = DEFAULT_LIMIT,
    before: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Merge the user's own history into one newest-first feed."""
    wanted = _wanted(sources)
    capped = max(1, min(int(limit or DEFAULT_LIMIT), MAX_LIMIT))
    before_dt = _parse_before(before)
    per_source = capped
    entries: List[Dict[str, Any]] = []

    if "activity" in wanted:
        rows = _query(db, database.ActivityEvents, database.ActivityEvents.user_id, user_id, before_dt) \
            .order_by(database.ActivityEvents.created_at.desc(), database.ActivityEvents.id.desc()).limit(per_source).all()
        for row in rows:
            entries.append(_entry(
                f"activity:{row.event_id}", "activity",
                ACTIVITY_TITLES.get(row.kind, row.kind.replace("_", " ").capitalize()),
                row.created_at, detail=row.detail if isinstance(row.detail, dict) else {}, ref={"kind": row.kind},
            ))

    if "capture" in wanted:
        rows = _query(db, database.Captures, database.Captures.user_id, user_id, before_dt) \
            .order_by(database.Captures.created_at.desc()).limit(per_source).all()
        for row in rows:
            entries.append(_entry(
                f"capture:{row.capture_id}", "capture", f"Captured “{row.name}”",
                row.created_at, detail={"room_id": row.room_id}, ref={"capture_id": row.capture_id},
            ))

    if "purchase" in wanted:
        rows = _query(db, database.MallOrders, database.MallOrders.user_id, user_id, before_dt) \
            .order_by(database.MallOrders.created_at.desc()).limit(per_source).all()
        for row in rows:
            entries.append(_entry(
                f"purchase:{row.id}", "purchase", "Galleria purchase",
                row.created_at,
                detail={"total": row.total, "currency": row.currency, "store_id": row.store_id, "status": row.status},
                ref={"order_id": row.id},
            ))

    if "pet" in wanted:
        pet_names = {
            row.pet_id: row.name
            for row in db.query(database.Pets).filter(database.Pets.user_id == user_id).all()
        }
        rows = _query(db, database.PetEvents, database.PetEvents.user_id, user_id, before_dt) \
            .order_by(database.PetEvents.created_at.desc()).limit(per_source).all()
        for row in rows:
            name = pet_names.get(row.pet_id, "Your pet")
            verb = PET_ACTION_TITLES.get(row.action, row.action.replace("_", " "))
            entries.append(_entry(
                f"pet:{row.id}", "pet", f"{name} {verb}", row.created_at,
                detail=row.detail if isinstance(row.detail, dict) else {}, ref={"pet_id": row.pet_id, "action": row.action},
            ))

    if "reminder" in wanted:
        rows = _query(db, database.LunaReminders, database.LunaReminders.user_id, user_id, before_dt) \
            .order_by(database.LunaReminders.created_at.desc()).limit(per_source).all()
        for row in rows:
            entries.append(_entry(
                f"reminder:{row.reminder_id}", "reminder", f"Reminder: {row.text}",
                row.created_at,
                detail={"due_at": _iso_utc(row.due_at), "completed_at": _iso_utc(row.completed_at)},
                ref={"reminder_id": row.reminder_id},
            ))

    if "achievement" in wanted:
        rows = _query(db, database.ProgressionEvent, database.ProgressionEvent.user_id, user_id, before_dt) \
            .filter(database.ProgressionEvent.xp_awarded > 0) \
            .order_by(database.ProgressionEvent.created_at.desc()).limit(per_source).all()
        for row in rows:
            entries.append(_entry(
                f"achievement:{row.dedupe_key}", "achievement", f"Earned {row.xp_awarded} XP in {row.pillar}",
                row.created_at,
                detail={"pillar": row.pillar, "source_kind": row.source_kind},
                ref={"dedupe_key": row.dedupe_key},
            ))

    entries.sort(key=_sort_key, reverse=True)
    return entries[:capped]


def snapshot_for(entry: Dict[str, Any]) -> Dict[str, Any]:
    """A bounded, validated copy of one timeline entry for favourites."""
    detail: Dict[str, Any] = {}
    for key, value in (entry.get("detail") or {}).items():
        if not isinstance(key, str):
            continue
        if value is None or isinstance(value, (int, float, bool)):
            detail[key[:40]] = value
        elif isinstance(value, str):
            detail[key[:40]] = value[:120]
    return {
        "source": str(entry.get("source") or "activity")[:20],
        "title": str(entry.get("title") or "")[:120],
        "at": str(entry.get("at") or "")[:40],
        "detail": detail,
    }


def add_favourite(db: Session, user_id: str, memory_id: str, snapshot: Dict[str, Any]) -> Dict[str, Any]:
    bounded = snapshot_for(snapshot)
    size = len(json.dumps(bounded, sort_keys=True))
    if size > MAX_SNAPSHOT_BYTES:
        raise ValueError("Memory snapshot is too large")
    row = db.query(database.MemoryFavourites).filter_by(user_id=user_id, memory_id=memory_id).first()
    if row is None:
        row = database.MemoryFavourites(user_id=user_id, memory_id=memory_id, snapshot=bounded)
        db.add(row)
    else:
        row.snapshot = bounded
    db.commit()
    db.refresh(row)
    return {"memory_id": row.memory_id, "snapshot": row.snapshot, "created_at": _iso_utc(row.created_at)}


def list_favourites(db: Session, user_id: str) -> List[Dict[str, Any]]:
    rows = db.query(database.MemoryFavourites).filter_by(user_id=user_id) \
        .order_by(database.MemoryFavourites.created_at.desc()).all()
    return [
        {"memory_id": row.memory_id, "snapshot": row.snapshot, "created_at": _iso_utc(row.created_at)}
        for row in rows
    ]


def remove_favourite(db: Session, user_id: str, memory_id: str) -> bool:
    row = db.query(database.MemoryFavourites).filter_by(user_id=user_id, memory_id=memory_id).first()
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True
