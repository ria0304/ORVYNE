"""Live collaboration sessions for the ORVYNE creation studio.

Ephemeral presence for people editing the same creation at once: who is in the
session, where their cursor is and what they have selected. Presence is
published through the same shared presence store as world presence (database
by default, Redis when configured), so editors connected to different gateway
processes see each other. Entries expire automatically; the saved document
itself stays in the immutable version history (see creation_studio).

Saves are merged per object: a collaborator's change to an object you did not
touch is kept, while editing the same object from a stale base version is a
conflict you are told about instead of silently overwriting.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from . import creation_studio, database

logger = logging.getLogger(__name__)

# Presence older than this is dropped from the active-editor list.
SESSION_TTL_SECONDS = 30.0
MAX_LABEL = 60
MAX_SELECTION = 64


class CollabError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


_STORE: Any = None


def _presence_store() -> Any:
    """Durable shared store for collaboration rows (read directly by tests/ops)."""
    global _STORE
    if _STORE is None:
        from .presence.store import DatabasePresenceStore

        _STORE = DatabasePresenceStore()
    return _STORE


class _Sessions:
    """Creation-studio presence stored in the shared presence store.

    Each editor owns one presence-activity row whose participants map holds
    their cursor and selection. Because rows live in the shared store, an
    editor on gateway A is visible to an editor on gateway B; TTL filtering
    keeps crashed editors from lingering.
    """

    KIND = "creation_collab"

    @staticmethod
    def _scope(creation_id: str) -> str:
        return f"creation-collab:{creation_id}"

    @classmethod
    def _activity_id(cls, creation_id: str, user_id: str) -> str:
        return f"{cls._scope(creation_id)}:{user_id}"

    def heartbeat(
        self,
        creation_id: str,
        user_id: str,
        *,
        label: Optional[str] = None,
        cursor: Optional[Dict[str, Any]] = None,
        selection: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        store = _presence_store()
        activity_id = self._activity_id(creation_id, user_id)
        previous = store.get_activity(activity_id) or {}
        participants = dict(previous.get("participants") or {})
        entry = dict(participants.get(user_id) or {})
        if not entry:
            entry = {
                "user_id": user_id,
                "label": user_id,
                "cursor": None,
                "selection": [],
                "color": _member_color(user_id),
                "joined_at": time.time(),
            }
        if label is not None:
            entry["label"] = _clean(label, MAX_LABEL) or user_id
        if cursor is not None:
            entry["cursor"] = _cursor(cursor)
        if selection is not None:
            entry["selection"] = _selection(selection)
        entry["updated_at"] = time.time()
        participants[user_id] = entry
        _ISSUED.add(activity_id)
        store.upsert_activity({
            "activity_id": activity_id,
            "kind": self.KIND,
            "scope": self._scope(creation_id),
            "host_user_id": "",
            "state": "active",
            "participants": participants,
            "created_epoch": float(previous.get("created_epoch") or time.time()),
        })
        return self.peers(creation_id, user_id)

    def leave(self, creation_id: str, user_id: str) -> None:
        try:
            _presence_store().delete_activity(self._activity_id(creation_id, user_id))
        except Exception:
            logger.warning("Creation collaboration presence could not be removed", exc_info=True)

    def _live(self, creation_id: str) -> List[Dict[str, Any]]:
        now = time.time()
        editors: List[Dict[str, Any]] = []
        for record in _presence_store().list_activities(self._scope(creation_id)):
            for member in (record.get("participants") or {}).values():
                if not isinstance(member, dict) or not member.get("user_id"):
                    continue
                if now - float(member.get("updated_at") or 0.0) > SESSION_TTL_SECONDS:
                    continue
                editors.append(member)
        return editors

    def peers(self, creation_id: str, user_id: str) -> List[Dict[str, Any]]:
        return [
            {key: value for key, value in member.items() if key != "joined_at"}
            for member in self._live(creation_id) if member["user_id"] != user_id
        ]

    def active_editors(self, creation_id: str) -> List[Dict[str, Any]]:
        return [
            {"user_id": member["user_id"], "label": member["label"], "color": member["color"]}
            for member in self._live(creation_id)
        ]


_SESSIONS = _Sessions()
_ISSUED: set[str] = set()


def reset_sessions() -> None:
    """Clear creation collaboration presence issued by this process."""
    issued = sorted(_ISSUED)
    _ISSUED.clear()
    if not issued:
        return
    try:
        db = database.get_db_session()
        try:
            db.query(database.PresenceActivities).filter(
                database.PresenceActivities.activity_id.in_(issued)
            ).delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()
    except Exception:
        logger.debug("Creation collaboration presence reset skipped", exc_info=True)


def _clean(value: str, limit: int) -> str:
    return " ".join((value or "").split())[:limit]


def _member_color(user_id: str) -> str:
    palette = ("#60a5fa", "#f472b6", "#34d399", "#fbbf24", "#a78bfa", "#f87171", "#22d3ee", "#fb923c")
    return palette[int(uuid.uuid5(uuid.NAMESPACE_URL, user_id).int % len(palette))]


def _cursor(value: Any) -> Optional[Dict[str, float]]:
    if not isinstance(value, dict):
        return None
    out: Dict[str, float] = {}
    for axis in ("x", "y", "z"):
        number = value.get(axis, 0)
        if isinstance(number, bool) or not isinstance(number, (int, float)):
            raise CollabError(422, f"cursor.{axis} must be a number")
        out[axis] = float(number)
    return out


def _selection(value: Any) -> List[str]:
    if not isinstance(value, list):
        raise CollabError(422, "selection must be a list of object ids")
    cleaned = []
    for item in value[:MAX_SELECTION]:
        if not isinstance(item, str) or not item.strip():
            raise CollabError(422, "selection entries must be non-empty object ids")
        cleaned.append(item.strip()[:80])
    return cleaned


def _require_editor(db: Session, user_id: str, creation_id: str) -> None:
    row = creation_studio._creation_row(db, creation_id)
    creation_studio._require_role(db, row, user_id, ("owner", "editor"))


def join_session(
    db: Session,
    user_id: str,
    creation_id: str,
    *,
    label: Optional[str] = None,
    cursor: Optional[Dict[str, Any]] = None,
    selection: Optional[List[str]] = None,
) -> Dict[str, Any]:
    _require_editor(db, user_id, creation_id)
    peers = _SESSIONS.heartbeat(creation_id, user_id, label=label, cursor=cursor, selection=selection)
    return {"creation_id": creation_id, "self": user_id, "peers": peers, "active_editors": _SESSIONS.active_editors(creation_id)}


def heartbeat(
    db: Session,
    user_id: str,
    creation_id: str,
    *,
    cursor: Optional[Dict[str, Any]] = None,
    selection: Optional[List[str]] = None,
) -> Dict[str, Any]:
    _require_editor(db, user_id, creation_id)
    peers = _SESSIONS.heartbeat(creation_id, user_id, cursor=cursor, selection=selection)
    return {"creation_id": creation_id, "peers": peers, "active_editors": _SESSIONS.active_editors(creation_id)}


def leave_session(db: Session, user_id: str, creation_id: str) -> Dict[str, Any]:
    row = creation_studio._creation_row(db, creation_id)
    creation_studio._require_role(db, row, user_id, ("owner", "editor", "viewer"))
    _SESSIONS.leave(creation_id, user_id)
    return {"left": True, "creation_id": creation_id}


def active_editors(db: Session, user_id: str, creation_id: str) -> Dict[str, Any]:
    row = creation_studio._creation_row(db, creation_id)
    creation_studio._require_role(db, row, user_id, ("owner", "editor", "viewer"))
    return {"creation_id": creation_id, "active_editors": _SESSIONS.active_editors(creation_id)}


def _object_key(item: Any, occurrence: int = 0) -> str:
    if isinstance(item, dict) and item.get("id"):
        return str(item["id"])
    if isinstance(item, dict) and item.get("asset_id"):
        # Legacy scenes have no ids: match by asset + occurrence order so two
        # sofas in one room never collapse into a single merge key.
        return f"{item['asset_id']}#{occurrence}"
    return json.dumps(item, sort_keys=True, separators=(",", ":"))


def _index_objects(items: Any) -> Dict[str, Any]:
    indexed: Dict[str, Any] = {}
    counts: Dict[str, int] = {}
    for item in items or []:
        asset = str(item.get("asset_id") or "") if isinstance(item, dict) else ""
        occurrence = counts.get(asset, 0)
        counts[asset] = occurrence + 1
        indexed[_object_key(item, occurrence)] = item
    return indexed


def merge_scene(
    base: Dict[str, Any],
    local: Dict[str, Any],
    remote: Dict[str, Any],
) -> Dict[str, Any]:
    """Three-way merge of scene documents, object by object.

    Objects are matched by their stable id (legacy scenes: asset id plus
    occurrence order). A local edit wins over the base for objects the local
    document changed; a remote edit wins for objects only the remote document
    changed; the same object changed differently on both sides is reported as
    a conflict so the caller can reload rather than lose work.
    """
    base_objects = _index_objects(base.get("objects", []))
    local_objects = _index_objects(local.get("objects", []))
    remote_objects = _index_objects(remote.get("objects", []))
    keys = set(base_objects) | set(local_objects) | set(remote_objects)
    merged: List[Any] = []
    conflicts: List[str] = []
    for key in sorted(keys):
        base_item = base_objects.get(key)
        local_item = local_objects.get(key)
        remote_item = remote_objects.get(key)
        local_changed = local_item != base_item
        remote_changed = remote_item != base_item
        if local_changed and remote_changed and local_item != remote_item:
            conflicts.append(key)
            merged.append(local_item if local_item is not None else remote_item)
        elif local_changed:
            if local_item is not None:
                merged.append(local_item)
        elif remote_changed:
            if remote_item is not None:
                merged.append(remote_item)
        elif local_item is not None:
            merged.append(local_item)
    result = {key: value for key, value in remote.items() if key != "objects"}
    result["objects"] = merged
    return {"data": result, "conflicts": conflicts}
