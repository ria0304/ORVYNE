"""Fashion events, invitations and calendars."""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from sqlalchemy.orm import Session

from ... import database
from ..common import FashionSystemError, bounded_int, clean_text, enum_value, utcnow
from .support import _day, _iso, _new_id

EVENT_KINDS: Tuple[str, ...] = (
    "fashion_week", "designer_launch", "collection_launch", "exhibition",
    "award_ceremony", "showcase", "competition", "auction", "sale",
    "charity", "party", "networking", "workshop", "education",
)


def _event_payload(row: database.FashionEvent) -> Dict[str, Any]:
    return {
        "event_id": row.event_id, "kind": row.kind, "title": row.title,
        "description": row.description, "host_id": row.host_id,
        "host_kind": row.host_kind, "venue_id": row.venue_id,
        "starts_day": int(row.starts_day or 0), "ends_day": int(row.ends_day or 0),
        "capacity": int(row.capacity or 0), "invitations": list(row.invitations or []),
        "status": row.status, "rewards": dict(row.rewards or {}),
        "results": dict(row.results or {}), "created_at": _iso(row.created_at),
    }


def _event_row(db: Session, event_id: str) -> database.FashionEvent:
    row = db.query(database.FashionEvent).filter_by(event_id=clean_text(event_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Fashion event not found")
    return row


def create_event(
    db: Session,
    user_id: str,
    *,
    kind: Any = "showcase",
    title: Any = "",
    description: Any = "",
    venue_id: Any = "",
    starts_day: Any = 0,
    ends_day: Any = 0,
    capacity: Any = 50,
    rewards: Any = None,
    host_kind: Any = "player",
) -> Dict[str, Any]:
    start = _day(starts_day)
    end = max(start, _day(ends_day))
    row = database.FashionEvent(
        event_id=_new_id("evt"),
        kind=enum_value(kind, EVENT_KINDS, "kind", "showcase"),
        title=clean_text(title, 120) or "Fashion event",
        description=clean_text(description, 500),
        host_id=user_id,
        host_kind=enum_value(host_kind, ("player", "npc"), "host_kind", "player"),
        venue_id=clean_text(venue_id, 80),
        starts_day=start,
        ends_day=end,
        capacity=bounded_int(capacity, 50, 1, 500),
        rewards=rewards if isinstance(rewards, dict) else {},
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _event_payload(row)


def invite_to_event(db: Session, user_id: str, event_id: str, invitee_ids: Any) -> Dict[str, Any]:
    row = _event_row(db, event_id)
    if row.host_id != user_id:
        raise FashionSystemError(403, "Only the host can invite players.")
    if not isinstance(invitee_ids, list):
        raise FashionSystemError(422, "invitee_ids must be a list")
    invitations = list(row.invitations or [])
    for raw in invitee_ids[: int(row.capacity or 0) * 2]:
        invitee = clean_text(raw, 64)
        if invitee and invitee not in invitations and invitee != row.host_id:
            if db.query(database.Account).filter_by(id=invitee).first() is None:
                continue
            invitations.append(invitee)
    row.invitations = invitations
    db.commit()
    db.refresh(row)
    return _event_payload(row)


def register_for_event(db: Session, user_id: str, event_id: str) -> Dict[str, Any]:
    row = _event_row(db, event_id)
    if row.status not in ("scheduled", "live"):
        raise FashionSystemError(409, "That event is closed.")
    if row.invitations and user_id not in row.invitations:
        raise FashionSystemError(403, "That event is invitation only.")
    existing = db.query(database.FashionEventAttendance).filter_by(event_id=row.event_id, user_id=user_id).first()
    if existing is not None:
        return {"event_id": row.event_id, "status": existing.status, "seat": existing.seat}
    taken = db.query(database.FashionEventAttendance).filter_by(event_id=row.event_id).count()
    if taken >= int(row.capacity or 0):
        raise FashionSystemError(409, "That event is full.")
    attendance = database.FashionEventAttendance(
        event_id=row.event_id, user_id=user_id, status="registered",
        seat=f"general-{taken + 1}",
    )
    db.add(attendance)
    db.commit()
    return {"event_id": row.event_id, "status": "registered", "seat": attendance.seat}


def attend_event(db: Session, user_id: str, event_id: str, day: Any = 0) -> Dict[str, Any]:
    row = _event_row(db, event_id)
    today = _day(day)
    if not (int(row.starts_day or 0) <= today <= int(row.ends_day or 0)):
        raise FashionSystemError(409, "That event is not on today.")
    attendance = db.query(database.FashionEventAttendance).filter_by(event_id=row.event_id, user_id=user_id).first()
    if attendance is None:
        raise FashionSystemError(403, "Register for the event first.")
    attendance.status = "attended"
    attendance.score = {"day": today, "checked_in_at": _iso(utcnow())}
    row.status = "live" if row.status == "scheduled" else row.status
    db.commit()
    return {"event_id": row.event_id, "status": "attended", "seat": attendance.seat}


def close_event(db: Session, user_id: str, event_id: str) -> Dict[str, Any]:
    row = _event_row(db, event_id)
    if row.host_id != user_id:
        raise FashionSystemError(403, "Only the host can close the event.")
    attendees = db.query(database.FashionEventAttendance).filter_by(event_id=row.event_id, status="attended").all()
    row.status = "completed"
    row.results = {
        "attended": len(attendees),
        "attendee_ids": [entry.user_id for entry in attendees],
        "closed_at": _iso(utcnow()),
    }
    progress_rows = {
        entry.user_id: db.query(database.FashionProgress).filter_by(user_id=entry.user_id).first()
        for entry in attendees
    }
    for attendee_id, progress in progress_rows.items():
        if progress is None:
            progress = database.FashionProgress(user_id=attendee_id)
            db.add(progress)
        milestones = list(progress.milestones or [])
        milestones.append({"kind": "event", "event_id": row.event_id, "at": _iso(utcnow())})
        progress.milestones = milestones[-100:]
    db.commit()
    return _event_payload(row)


def event_calendar(db: Session, from_day: Any = 0, to_day: Any = 7) -> Dict[str, Any]:
    start, end = _day(from_day), _day(to_day)
    rows = (
        db.query(database.FashionEvent)
        .filter(database.FashionEvent.ends_day >= start, database.FashionEvent.starts_day <= max(start, end))
        .order_by(database.FashionEvent.starts_day.asc())
        .all()
    )
    by_kind: Dict[str, int] = {}
    for row in rows:
        by_kind[row.kind] = by_kind.get(row.kind, 0) + 1
    return {
        "events": [_event_payload(row) for row in rows],
        "by_kind": by_kind,
        "window": {"from": start, "to": max(start, end)},
    }


def event_history(db: Session, user_id: str) -> List[Dict[str, Any]]:
    rows = (
        db.query(database.FashionEventAttendance)
        .filter_by(user_id=user_id)
        .order_by(database.FashionEventAttendance.created_at.desc())
        .limit(100)
        .all()
    )
    return [
        {"event_id": row.event_id, "status": row.status, "seat": row.seat, "score": dict(row.score or {}), "at": _iso(row.created_at)}
        for row in rows
    ]
