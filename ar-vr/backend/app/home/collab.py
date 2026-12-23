"""Live co-building presence for a player's home build.

Ephemeral editing presence keyed by the host whose home is being built:
who is in the session, where their cursor is in the 10x8 plan and which
room/furniture ids they have selected. Presence is intentionally in-memory
and short-lived; the home document itself stays in HomeBuildState with its
base-revision conflict check.

Only the host and active ``collaborator`` visit-session guests may join.
Revoking the visit removes the ability to join or heartbeat.
"""

from __future__ import annotations

import time
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from .. import database, home_access
from ..auth import get_current_user
from . import build as home_build

router = APIRouter(prefix="/home/build", tags=["home-build"])

SESSION_TTL_SECONDS = 30.0
MAX_LABEL = 60
MAX_SELECTION = 64


class CollabError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class HomeCollabBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    host_user_id: Optional[str] = Field(default=None, max_length=64)
    label: Optional[str] = Field(default=None, max_length=MAX_LABEL)
    cursor: Optional[Dict[str, Any]] = None
    selection: Optional[List[str]] = None


def _clean(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _color(user_id: str) -> str:
    palette = ("#60a5fa", "#f472b6", "#34d399", "#fbbf24", "#a78bfa", "#f87171", "#22d3ee", "#fb923c")
    return palette[int(uuid.uuid5(uuid.NAMESPACE_URL, user_id).int % len(palette))]


def _cursor(value: Any) -> Optional[Dict[str, float]]:
    if not isinstance(value, dict):
        return None
    out: Dict[str, float] = {}
    for axis in ("x", "z"):
        number = value.get(axis, 0)
        if isinstance(number, bool) or not isinstance(number, (int, float)):
            raise CollabError(422, f"cursor.{axis} must be a number")
        out[axis] = round(max(0.0, min(10.0 if axis == "x" else 8.0, float(number))), 2)
    return out


def _selection(value: Any) -> List[str]:
    if not isinstance(value, list):
        raise CollabError(422, "selection must be a list of room/furniture ids")
    cleaned: List[str] = []
    for item in value[:MAX_SELECTION]:
        if not isinstance(item, str) or not item.strip():
            raise CollabError(422, "selection entries must be non-empty ids")
        cleaned.append(item.strip()[:80])
    return cleaned


class _Sessions:
    def __init__(self) -> None:
        # host_user_id -> user_id -> presence
        self.members: Dict[str, Dict[str, Dict[str, Any]]] = {}

    def _entry(self, host_user_id: str, user_id: str) -> Dict[str, Any]:
        members = self.members.setdefault(host_user_id, {})
        if user_id not in members:
            members[user_id] = {
                "user_id": user_id,
                "label": user_id,
                "cursor": None,
                "selection": [],
                "color": _color(user_id),
                "joined_at": time.time(),
                "updated_at": time.time(),
            }
        return members[user_id]

    def heartbeat(
        self,
        host_user_id: str,
        user_id: str,
        *,
        label: Optional[str] = None,
        cursor: Optional[Dict[str, Any]] = None,
        selection: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        entry = self._entry(host_user_id, user_id)
        if label is not None:
            entry["label"] = _clean(label, MAX_LABEL) or user_id
        if cursor is not None:
            entry["cursor"] = _cursor(cursor)
        if selection is not None:
            entry["selection"] = _selection(selection)
        entry["updated_at"] = time.time()
        return self.peers(host_user_id, user_id)

    def leave(self, host_user_id: str, user_id: str) -> None:
        members = self.members.get(host_user_id, {})
        members.pop(user_id, None)
        if not members:
            self.members.pop(host_user_id, None)

    def peers(self, host_user_id: str, user_id: str) -> List[Dict[str, Any]]:
        self._prune(host_user_id)
        members = self.members.get(host_user_id, {})
        return [
            {key: value for key, value in member.items() if key != "joined_at"}
            for member in members.values() if member["user_id"] != user_id
        ]

    def active_editors(self, host_user_id: str) -> List[Dict[str, Any]]:
        self._prune(host_user_id)
        return [
            {"user_id": member["user_id"], "label": member["label"], "color": member["color"]}
            for member in self.members.get(host_user_id, {}).values()
        ]

    def _prune(self, host_user_id: str) -> None:
        now = time.time()
        members = self.members.get(host_user_id, {})
        for stale in [key for key, value in members.items() if now - value["updated_at"] > SESSION_TTL_SECONDS]:
            members.pop(stale, None)
        if not members:
            self.members.pop(host_user_id, None)


_SESSIONS = _Sessions()


def reset_sessions() -> None:
    _SESSIONS.members.clear()


def _target_host(host_user_id: Optional[str], user_id: str) -> str:
    return (host_user_id or "").strip() or user_id


def _require_editor(db: Session, host_user_id: str, user_id: str) -> None:
    if host_user_id == user_id:
        return
    if home_build._blocked_between(db, host_user_id, user_id):
        raise CollabError(403, "You cannot edit this home.")
    session = home_build._active_visit_session(db, host_user_id, user_id)
    session_role = str(getattr(session, "role", "") or "") if session is not None else None
    if not home_access.can_edit(db, host_user_id, user_id, session_role):
        raise CollabError(403, "Only the host or an active collaborator can co-build this home.")


def _payload(host_user_id: str, user_id: str) -> Dict[str, Any]:
    return {
        "host_user_id": host_user_id,
        "self": user_id,
        "peers": _SESSIONS.peers(host_user_id, user_id),
        "active_editors": _SESSIONS.active_editors(host_user_id),
    }


def join_session(
    db: Session,
    user_id: str,
    host_user_id: Optional[str] = None,
    *,
    label: Optional[str] = None,
    cursor: Optional[Dict[str, Any]] = None,
    selection: Optional[List[str]] = None,
) -> Dict[str, Any]:
    host = _target_host(host_user_id, user_id)
    _require_editor(db, host, user_id)
    _SESSIONS.heartbeat(host, user_id, label=label, cursor=cursor, selection=selection)
    return _payload(host, user_id)


def heartbeat(
    db: Session,
    user_id: str,
    host_user_id: Optional[str] = None,
    *,
    cursor: Optional[Dict[str, Any]] = None,
    selection: Optional[List[str]] = None,
) -> Dict[str, Any]:
    host = _target_host(host_user_id, user_id)
    _require_editor(db, host, user_id)
    _SESSIONS.heartbeat(host, user_id, cursor=cursor, selection=selection)
    return _payload(host, user_id)


def leave_session(db: Session, user_id: str, host_user_id: Optional[str] = None) -> Dict[str, Any]:
    host = _target_host(host_user_id, user_id)
    _require_editor(db, host, user_id)
    _SESSIONS.leave(host, user_id)
    return {"left": True, "host_user_id": host}


def active_editors(db: Session, user_id: str, host_user_id: Optional[str] = None) -> Dict[str, Any]:
    host = _target_host(host_user_id, user_id)
    _require_editor(db, host, user_id)
    return {"host_user_id": host, "active_editors": _SESSIONS.active_editors(host)}


def _db():
    db = database.get_db_session()
    try:
        yield db
    finally:
        db.close()


def _handle(fn, *args, **kwargs):
    from fastapi import HTTPException

    try:
        return fn(*args, **kwargs)
    except CollabError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/collab/join", summary="Join live co-building presence for a home")
def home_collab_join(body: HomeCollabBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return _handle(
        join_session, db, auth_user_id, body.host_user_id,
        label=body.label, cursor=body.cursor, selection=body.selection,
    )


@router.post("/collab/heartbeat", summary="Publish cursor and selection to a home co-building session")
def home_collab_heartbeat(body: HomeCollabBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return _handle(
        heartbeat, db, auth_user_id, body.host_user_id,
        cursor=body.cursor, selection=body.selection,
    )


@router.delete("/collab", summary="Leave a home co-building session")
def home_collab_leave(host_user_id: Optional[str] = None, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return _handle(leave_session, db, auth_user_id, host_user_id)


@router.get("/collab/editors", summary="Active editors in a home co-building session")
def home_collab_editors(host_user_id: Optional[str] = None, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return _handle(active_editors, db, auth_user_id, host_user_id)
