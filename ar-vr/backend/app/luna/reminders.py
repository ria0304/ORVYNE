"""Luna's personal reminders.

A reminder belongs to exactly one ORVYNE user. The gateway validates and
stores it; the browser parses natural phrasing and announces due reminders
through Luna's existing speech channel. No AI provider is required to create,
list, complete or deliver a reminder.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from ...app import database

MAX_TEXT_LENGTH = 200
MAX_AHEAD_DAYS = 365


class ReminderError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _clean_text(raw: str) -> str:
    text = " ".join((raw or "").split())
    if not text:
        raise ReminderError(422, "Reminder text must contain at least one visible character")
    return text[:MAX_TEXT_LENGTH]


def _iso_utc(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    return _naive_utc(value).replace(tzinfo=timezone.utc).isoformat()


def serialize_reminder(row: database.LunaReminders, now: Optional[datetime] = None) -> Dict[str, Any]:
    current = _now() if now is None else now
    due = _naive_utc(row.due_at)
    completed = _naive_utc(row.completed_at) if row.completed_at else None
    return {
        "reminder_id": row.reminder_id,
        "text": row.text,
        "due_at": _iso_utc(due),
        "completed_at": _iso_utc(completed),
        "created_at": _iso_utc(row.created_at),
        "overdue": completed is None and due <= current,
    }


def create(db: Session, user_id: str, text: str, due_at: datetime) -> Dict[str, Any]:
    cleaned = _clean_text(text)
    now = _now()
    due = _naive_utc(due_at)
    if due <= now:
        raise ReminderError(422, "A reminder must be due in the future")
    if due > now + timedelta(days=MAX_AHEAD_DAYS):
        raise ReminderError(422, f"A reminder can be at most {MAX_AHEAD_DAYS} days ahead")

    row = database.LunaReminders(
        user_id=user_id,
        reminder_id=f"rem_{uuid.uuid4().hex[:16]}",
        text=cleaned,
        due_at=due,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return serialize_reminder(row, now)


def list_reminders(db: Session, user_id: str, include_completed: bool = False) -> list[Dict[str, Any]]:
    query = db.query(database.LunaReminders).filter_by(user_id=user_id)
    if not include_completed:
        query = query.filter(database.LunaReminders.completed_at.is_(None))
    rows = query.order_by(database.LunaReminders.due_at.asc()).all()
    now = _now()
    return [serialize_reminder(row, now) for row in rows]


def _get(db: Session, user_id: str, reminder_id: str) -> database.LunaReminders:
    row = db.query(database.LunaReminders).filter_by(user_id=user_id, reminder_id=reminder_id).first()
    if row is None:
        # 404 rather than 403 so another user's reminder ids are not confirmed.
        raise ReminderError(404, "Reminder not found")
    return row


def complete(db: Session, user_id: str, reminder_id: str) -> Dict[str, Any]:
    row = _get(db, user_id, reminder_id)
    if row.completed_at is None:
        row.completed_at = _now()
        db.commit()
        db.refresh(row)
    return serialize_reminder(row)


def delete(db: Session, user_id: str, reminder_id: str) -> Dict[str, Any]:
    row = _get(db, user_id, reminder_id)
    db.delete(row)
    db.commit()
    return {"deleted": True, "reminder_id": reminder_id}
