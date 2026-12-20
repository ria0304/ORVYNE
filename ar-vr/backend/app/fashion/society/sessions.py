"""Multiplayer fashion sessions."""
from __future__ import annotations

from typing import Any, Dict, Tuple

from sqlalchemy.orm import Session

from ... import database
from ..common import (
    MAX_SESSIONS_PARTICIPANTS,
    FashionSystemError,
    bounded_int,
    clean_text,
    enum_value,
    utcnow,
)
from .support import _day, _iso, _new_id

SESSION_KINDS: Tuple[str, ...] = ("styling", "photoshoot", "show_floor", "shopping", "design", "runway")


def _session_payload(row: database.FashionSession) -> Dict[str, Any]:
    return {
        "session_id": row.session_id, "kind": row.kind, "host_id": row.host_id,
        "participants": list(row.participants or []), "state": dict(row.state or {}),
        "status": row.status, "revision": int(row.revision or 1),
        "expires_day": int(row.expires_day or 0), "updated_at": _iso(row.updated_at),
    }


def _session_row(db: Session, session_id: str) -> database.FashionSession:
    row = db.query(database.FashionSession).filter_by(session_id=clean_text(session_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Fashion session not found")
    return row


def create_session(
    db: Session,
    user_id: str,
    *,
    kind: Any = "styling",
    state: Any = None,
    day: Any = 0,
    expires_day: Any = 0,
) -> Dict[str, Any]:
    row = database.FashionSession(
        session_id=_new_id("ses"),
        kind=enum_value(kind, SESSION_KINDS, "kind", "styling"),
        host_id=user_id,
        participants=[{"user_id": user_id, "role": "host", "joined_at": _iso(utcnow())}],
        state=state if isinstance(state, dict) else {},
        expires_day=max(_day(day), _day(expires_day)),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _session_payload(row)


def join_session(db: Session, user_id: str, session_id: str) -> Dict[str, Any]:
    row = _session_row(db, session_id)
    if row.status != "open":
        raise FashionSystemError(409, "That session is closed.")
    participants = list(row.participants or [])
    if any(entry.get("user_id") == user_id for entry in participants):
        return _session_payload(row)
    if len(participants) >= MAX_SESSIONS_PARTICIPANTS:
        raise FashionSystemError(409, "That session is full.")
    participants.append({"user_id": user_id, "role": "collaborator", "joined_at": _iso(utcnow())})
    row.participants = participants
    row.revision = int(row.revision or 1) + 1
    db.commit()
    db.refresh(row)
    return _session_payload(row)


def update_session(
    db: Session,
    user_id: str,
    session_id: str,
    *,
    state: Any,
    revision: Any,
) -> Dict[str, Any]:
    row = _session_row(db, session_id)
    if row.status != "open":
        raise FashionSystemError(409, "That session is closed.")
    if user_id not in {entry.get("user_id") for entry in (row.participants or [])}:
        raise FashionSystemError(403, "Join the session before editing it.")
    expected = bounded_int(revision, 0, 0, 1_000_000)
    if expected != int(row.revision or 1):
        raise FashionSystemError(409, f"The session moved on (revision {row.revision}); refresh before saving.")
    if not isinstance(state, dict):
        raise FashionSystemError(422, "state must be an object")
    row.state = state
    row.revision = int(row.revision or 1) + 1
    db.commit()
    db.refresh(row)
    return _session_payload(row)


def leave_session(db: Session, user_id: str, session_id: str) -> Dict[str, Any]:
    row = _session_row(db, session_id)
    participants = [entry for entry in (row.participants or []) if entry.get("user_id") != user_id]
    if len(participants) == len(row.participants or []):
        raise FashionSystemError(404, "You are not in that session.")
    if not participants:
        row.status = "closed"
    row.participants = participants
    row.revision = int(row.revision or 1) + 1
    db.commit()
    db.refresh(row)
    return _session_payload(row)


def session_state(db: Session, session_id: str) -> Dict[str, Any]:
    """Reconnect recovery: the latest committed state and revision."""
    return _session_payload(_session_row(db, session_id))


def close_session(db: Session, user_id: str, session_id: str) -> Dict[str, Any]:
    row = _session_row(db, session_id)
    if row.host_id != user_id:
        raise FashionSystemError(403, "Only the host can close the session.")
    row.status = "closed"
    row.revision = int(row.revision or 1) + 1
    db.commit()
    db.refresh(row)
    return _session_payload(row)


def invite_to_session(db: Session, user_id: str, session_id: str, invitee_id: str) -> Dict[str, Any]:
    row = _session_row(db, session_id)
    if row.host_id != user_id:
        raise FashionSystemError(403, "Only the host can invite players.")
    invitee = clean_text(invitee_id, 64)
    if not invitee or invitee == user_id:
        raise FashionSystemError(422, "Choose another player to invite.")
    if db.query(database.Account).filter_by(id=invitee).first() is None:
        raise FashionSystemError(404, "That player does not exist.")
    state = dict(row.state or {})
    invited = list(state.get("invited") or [])
    if invitee not in invited:
        invited.append(invitee)
    state["invited"] = invited[-MAX_SESSIONS_PARTICIPANTS * 2:]
    row.state = state
    row.revision = int(row.revision or 1) + 1
    db.commit()
    db.refresh(row)
    return _session_payload(row)


def session_activity(
    db: Session,
    user_id: str,
    session_id: str,
    activity: Any,
    payload: Any = None,
) -> Dict[str, Any]:
    """Log a group activity (styling pass, photoshoot pose, shopping stop)."""
    row = _session_row(db, session_id)
    if row.status != "open":
        raise FashionSystemError(409, "That session is closed.")
    if user_id not in {entry.get("user_id") for entry in (row.participants or [])}:
        raise FashionSystemError(403, "Join the session before acting in it.")
    label = clean_text(activity, 40)
    if not label:
        raise FashionSystemError(422, "Name the activity.")
    state = dict(row.state or {})
    activities = list(state.get("activities") or [])
    activities.append({
        "activity": label, "by": user_id, "at": _iso(utcnow()),
        "payload": payload if isinstance(payload, dict) else {},
    })
    state["activities"] = activities[-100:]
    row.state = state
    row.revision = int(row.revision or 1) + 1
    db.commit()
    db.refresh(row)
    return _session_payload(row)


def moderate_session(
    db: Session,
    user_id: str,
    session_id: str,
    target_user_id: str,
    action: Any = "mute",
) -> Dict[str, Any]:
    """Host moderation for a multiplayer fashion event."""
    row = _session_row(db, session_id)
    if row.host_id != user_id:
        raise FashionSystemError(403, "Only the host can moderate the session.")
    target = clean_text(target_user_id, 64)
    if target == user_id:
        raise FashionSystemError(422, "You cannot moderate yourself.")
    verdict = enum_value(action, ("mute", "unmute", "kick", "warn"), "action", "mute")
    participants = list(row.participants or [])
    entry = next((item for item in participants if item.get("user_id") == target), None)
    if verdict == "kick":
        if entry is None:
            raise FashionSystemError(404, "That player is not in the session.")
        row.participants = [item for item in participants if item.get("user_id") != target]
    else:
        if entry is None:
            raise FashionSystemError(404, "That player is not in the session.")
        entry["moderation"] = "muted" if verdict == "mute" else ("warned" if verdict == "warn" else "")
        row.participants = participants
    state = dict(row.state or {})
    log = list(state.get("moderation") or [])
    log.append({"by": user_id, "target": target, "action": verdict, "at": _iso(utcnow())})
    state["moderation"] = log[-50:]
    row.state = state
    row.revision = int(row.revision or 1) + 1
    db.commit()
    db.refresh(row)
    return _session_payload(row)
