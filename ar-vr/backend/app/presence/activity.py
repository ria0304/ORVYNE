"""Shared-activity lifecycle for the presence hub (extracted from presence.py).

``ActivityMixin`` owns creating, joining, leaving, finishing and pruning
server-owned shared activities; ``PresenceHub`` inherits it. ``SharedActivity``
lives here too and is re-exported from presence.py.
"""
from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .constants import (
    ACTIVITY_JOIN_RADIUS,
    ACTIVITY_MIN_PARTICIPANTS,
    ACTIVITY_TTL_SECONDS,
    MAX_ACTIVE_ACTIVITIES,
    MAX_PLAYERS,
)
from .sanitize import _distance, sanitize_activity_id, sanitize_activity_kind

logger = logging.getLogger(__name__)


class ActivityMixin:
    # Attributes supplied by PresenceHub; declared here so the mixin type-checks.
    _store: Any
    _activities: Dict[str, SharedActivity]
    _remote_activities: Dict[str, Any]
    _players: Dict[str, Any]
    _remote: Dict[str, Any]
    _sockets: Dict[str, Any]
    _lock: Any

    def _activity_record(self, activity: SharedActivity) -> Dict[str, Any]:
        return {
            "activity_id": activity.activity_id,
            "kind": activity.kind,
            "scope": activity.scope,
            "host_user_id": activity.host_user_id,
            "state": activity.state,
            "participants": dict(activity.participants),
            "created_epoch": activity.created_at,
            "started_epoch": activity.started_at,
            "completed_epoch": activity.completed_at,
            "updated_epoch": activity.updated_at,
            "version": activity.version,
        }

    def _persist_activity(self, activity: SharedActivity) -> bool:
        """Write-through with CAS. Returns False on conflict (stored truth
        has been reloaded into ``_activities``; callers may retry their
        idempotent mutation once against the reloaded copy)."""
        if self._store is None:
            return True
        try:
            new_version = self._store.upsert_activity(
                self._activity_record(activity),
                expected_version=activity.version or None,
            )
        except Exception:
            logger.warning("Presence activity could not be persisted", exc_info=True)
            return True
        if new_version is None:
            logger.info("Presence activity %s version conflict; reloading from store", activity.activity_id)
            self._activities.pop(activity.activity_id, None)
            self._load_activity(activity.activity_id)
            return False
        activity.version = int(new_version)
        return True

    def _persist_with_retry(self, activity: SharedActivity, reapply) -> SharedActivity:
        """Persist, reloading stored truth on CAS conflict and re-applying
        the idempotent mutation up to 2 more times. ``reapply`` returns
        False when the mutation no longer applies to the reloaded copy."""
        current = activity
        for _attempt in range(3):
            if self._persist_activity(current):
                return current
            reloaded = self._activities.get(current.activity_id)
            if reloaded is None:
                return current
            if not reapply(reloaded):
                return reloaded
            current = reloaded
        return current

    def _delete_stored_activity(self, activity_id: str) -> None:
        if self._store is None:
            return
        try:
            self._store.delete_activity(activity_id)
        except Exception:
            logger.warning("Presence activity could not be deleted from store", exc_info=True)

    def _load_activity(self, activity_id: str) -> Optional[SharedActivity]:
        local = self._activities.get(activity_id)
        if self._store is None:
            return local
        try:
            record = self._store.get_activity(activity_id)
        except Exception:
            logger.warning("Presence activity could not be loaded from store", exc_info=True)
            return local
        if not record or record.get("state") == "complete":
            return local
        record_updated = float(record.get("updated_epoch") or 0)
        record_version = int(record.get("version") or 0)
        if local is not None and local.updated_at >= record_updated and local.version >= record_version:
            return local
        activity = SharedActivity(
            activity_id=str(record.get("activity_id") or activity_id),
            kind=str(record.get("kind") or ""),
            scope=str(record.get("scope") or ""),
            host_user_id=str(record.get("host_user_id") or ""),
            participants={
                str(uid): float(ts or record.get("created_epoch") or 0)
                for uid, ts in (record.get("participants") or {}).items()
            },
            state=str(record.get("state") or "lobby"),
            created_at=float(record.get("created_epoch") or time.time()),
            started_at=record.get("started_epoch"),
            completed_at=record.get("completed_epoch"),
            updated_at=record_updated or time.time(),
            version=record_version,
        )
        self._activities[activity.activity_id] = activity
        return activity

    def _stored_activity_for_user(self, user_id: str, scope: str) -> Optional[SharedActivity]:
        if self._store is None:
            return None
        try:
            records = self._store.list_activities(scope)
        except Exception as e:
            logger.warning("Failed to list activities for scope %s: %s", scope, e, exc_info=True)
            return None
        for record in records:
            if user_id in (record.get("participants") or {}):
                return self._load_activity(str(record.get("activity_id") or ""))
        return None

    def _payload_from_record(self, record: Dict[str, Any]) -> Dict[str, Any]:
        participants = []
        for uid, joined_at in (record.get("participants") or {}).items():
            local = self._players.get(str(uid))
            remote = (self._remote.get(str(uid)) or {}).get("player") or {}
            participants.append({
                "user_id": str(uid),
                "display_name": (local.display_name if local else "") or str(remote.get("display_name") or "") or "Neighbour",
                "joined_at": float(joined_at or 0),
            })
        return {
            "activity_id": record.get("activity_id"),
            "kind": record.get("kind"),
            "host_user_id": record.get("host_user_id"),
            "state": record.get("state"),
            "participants": participants,
            "min_participants": ACTIVITY_MIN_PARTICIPANTS,
            "created_at": float(record.get("created_epoch") or 0),
            "started_at": record.get("started_epoch"),
            "completed_at": record.get("completed_epoch"),
            "updated_at": float(record.get("updated_epoch") or 0),
            "version": int(record.get("version") or 0),
        }

    def _activity_payload(self, activity: SharedActivity) -> Dict[str, Any]:
        participants = []
        for uid, joined_at in activity.participants.items():
            player = self._players.get(uid)
            remote = (self._remote.get(uid) or {}).get("player") or {}
            participants.append({
                "user_id": uid,
                "display_name": (player.display_name if player else "") or str(remote.get("display_name") or "") or "Neighbour",
                "joined_at": joined_at,
            })
        return {
            "activity_id": activity.activity_id,
            "kind": activity.kind,
            "host_user_id": activity.host_user_id,
            "state": activity.state,
            "participants": participants,
            "min_participants": activity.min_participants,
            "created_at": activity.created_at,
            "started_at": activity.started_at,
            "completed_at": activity.completed_at,
            "updated_at": activity.updated_at,
            "version": activity.version,
        }

    def _join_remote_activity(
        self, user_id: str, mirror: Dict[str, Any], now: float
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """Join an activity owned by another worker, mutating its mirror.

        The resulting event is published by the caller; the owning worker
        applies it to its authoritative copy on receipt.
        """
        payload = mirror.get("activity") or {}
        player = self._players.get(user_id)
        if player is None or user_id not in self._sockets or player.scope != mirror.get("scope"):
            return None, "not_in_scope"
        if payload.get("state") == "complete":
            return None, "completed"
        participants = payload.get("participants") or []
        if any(p.get("user_id") == user_id for p in participants):
            return dict(payload), "already_joined"

        def _position_of(uid: str) -> Optional[Dict[str, Any]]:
            local = self._players.get(uid)
            if local is not None:
                return local.position
            entry = self._remote.get(uid) or {}
            remote_player = entry.get("player") or {}
            pos = remote_player.get("position")
            return pos if isinstance(pos, dict) else None

        near = False
        for participant in participants:
            pos = _position_of(str(participant.get("user_id") or ""))
            if pos is not None and _distance(player.position, pos) <= ACTIVITY_JOIN_RADIUS:
                near = True
                break
        if participants and not near:
            return None, "too_far"
        if len(participants) >= MAX_PLAYERS:
            return None, "activity_full"
        participants.append({
            "user_id": user_id,
            "display_name": player.display_name or "Neighbour",
            "joined_at": now,
        })
        payload["participants"] = participants
        if payload.get("state") == "lobby" and len(participants) >= int(payload.get("min_participants") or 2):
            payload["state"] = "active"
            payload["started_at"] = now
        payload["updated_at"] = now
        if self._store is not None:
            try:
                new_version = self._store.upsert_activity({
                    "activity_id": payload.get("activity_id"),
                    "kind": payload.get("kind"), "scope": mirror.get("scope"),
                    "host_user_id": payload.get("host_user_id"), "state": payload.get("state"),
                    "participants": {str(p.get("user_id")): float(p.get("joined_at") or now) for p in participants},
                    "created_epoch": float(payload.get("created_at") or now),
                    "started_epoch": payload.get("started_at"),
                    "completed_epoch": payload.get("completed_at"),
                    "updated_epoch": payload.get("updated_at") or now,
                }, expected_version=int(payload.get("version") or 0) or None)
                for _attempt in range(3):
                    if new_version is not None:
                        payload["version"] = int(new_version)
                        break
                    # CAS conflict: reload stored truth and re-apply the join.
                    fresh = self._store.get_activity(str(payload.get("activity_id") or ""))
                    if fresh is None or fresh.get("state") == "complete":
                        break
                    payload = self._payload_from_record(fresh)
                    current = payload.get("participants") or []
                    if any(p.get("user_id") == user_id for p in current):
                        break
                    current.append({
                        "user_id": user_id,
                        "display_name": player.display_name or "Neighbour",
                        "joined_at": now,
                    })
                    payload["participants"] = current
                    if payload.get("state") == "lobby" and len(current) >= int(payload.get("min_participants") or 2):
                        payload["state"] = "active"
                        payload["started_at"] = now
                    payload["updated_at"] = now
                    new_version = self._store.upsert_activity({
                        "activity_id": payload.get("activity_id"),
                        "kind": payload.get("kind"), "scope": mirror.get("scope"),
                        "host_user_id": payload.get("host_user_id"), "state": payload.get("state"),
                        "participants": {str(p.get("user_id")): float(p.get("joined_at") or now) for p in current},
                        "created_epoch": float(payload.get("created_at") or now),
                        "started_epoch": payload.get("started_at"),
                        "completed_epoch": payload.get("completed_at"),
                        "updated_epoch": now,
                    }, expected_version=int(fresh.get("version") or 0) or None)
                mirror["activity"] = dict(payload)
            except Exception:
                logger.warning("Mirrored presence activity could not be persisted", exc_info=True)
        return dict(payload), None

    def _prune_activities(self, now: float) -> None:
        expired = [
            aid for aid, activity in self._activities.items()
            if now - activity.created_at > ACTIVITY_TTL_SECONDS
        ]
        for aid in expired:
            self._activities.pop(aid, None)
        if self._store is not None:
            try:
                self._store.prune_activities(now - ACTIVITY_TTL_SECONDS)
            except Exception:
                logger.warning("Presence activity prune failed", exc_info=True)

    def _activity_for_user(self, user_id: str, scope: str) -> Optional[SharedActivity]:
        for activity in self._activities.values():
            if activity.scope == scope and user_id in activity.participants and activity.state != "complete":
                return activity
        return None

    async def start_activity(
        self, user_id: str, kind: str, scope: str
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        safe_kind = sanitize_activity_kind(kind)
        if safe_kind is None:
            return None, "invalid_kind"
        async with self._lock:
            now = time.time()
            self._prune_activities(now)
            player = self._players.get(user_id)
            if player is None or user_id not in self._sockets or player.scope != scope:
                return None, "not_in_scope"
            existing = self._activity_for_user(user_id, scope) or self._stored_activity_for_user(user_id, scope)
            if existing is not None:
                if existing.kind == safe_kind:
                    return self._activity_payload(existing), "existing"
                return None, "already_active"
            for mirror in self._remote_activities.values():
                payload = mirror.get("activity") or {}
                if mirror.get("scope") == scope and any(
                    p.get("user_id") == user_id for p in payload.get("participants") or []
                ):
                    if payload.get("kind") == safe_kind:
                        return dict(payload), "existing"
                    return None, "already_active"
            if sum(1 for a in self._activities.values() if a.scope == scope and a.state != "complete") >= MAX_ACTIVE_ACTIVITIES:
                return None, "too_many_activities"
            activity = SharedActivity(
                activity_id=uuid.uuid4().hex,
                kind=safe_kind,
                scope=scope,
                host_user_id=user_id,
                participants={user_id: now},
                created_at=now,
            )
            self._activities[activity.activity_id] = activity
            self._persist_activity(activity)
            return self._activity_payload(activity), None

    async def join_activity(
        self, user_id: str, activity_id: str
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        safe_id = sanitize_activity_id(activity_id)
        if safe_id is None:
            return None, "invalid_activity"
        async with self._lock:
            now = time.time()
            self._prune_activities(now)
            activity = self._activities.get(safe_id) or self._load_activity(safe_id)
            if activity is None:
                mirror = self._remote_activities.get(safe_id)
                if mirror is None:
                    return None, "not_found"
                return self._join_remote_activity(user_id, mirror, now)
            player = self._players.get(user_id)
            if player is None or user_id not in self._sockets or player.scope != activity.scope:
                return None, "not_in_scope"
            if activity.state == "complete":
                return None, "completed"
            if user_id in activity.participants:
                return self._activity_payload(activity), "already_joined"
            other_positions: List[Dict[str, float]] = []
            for uid in activity.participants:
                local = self._players.get(uid)
                if local is not None:
                    other_positions.append(local.position)
                    continue
                remote = (self._remote.get(uid) or {}).get("player") or {}
                pos = remote.get("position")
                if isinstance(pos, dict):
                    other_positions.append(pos)
            if not any(_distance(player.position, pos) <= ACTIVITY_JOIN_RADIUS for pos in other_positions):
                return None, "too_far"
            if len(activity.participants) >= MAX_PLAYERS:
                return None, "activity_full"
            activity.participants[user_id] = now
            if activity.state == "lobby" and len(activity.participants) >= activity.min_participants:
                activity.state = "active"
                activity.started_at = now
            activity.updated_at = now

            def _reapply_join(target: SharedActivity) -> bool:
                if target.state == "complete" or user_id in target.participants:
                    return False
                target.participants[user_id] = now
                if target.state == "lobby" and len(target.participants) >= target.min_participants:
                    target.state = "active"
                    target.started_at = now
                target.updated_at = time.time()
                return True

            activity = self._persist_with_retry(activity, _reapply_join)
            return self._activity_payload(activity), None

    async def leave_activity(
        self, user_id: str, activity_id: str
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        safe_id = sanitize_activity_id(activity_id)
        if safe_id is None:
            return None, "invalid_activity"
        async with self._lock:
            activity = self._activities.get(safe_id) or self._load_activity(safe_id)
            if activity is None:
                mirror = self._remote_activities.get(safe_id)
                if mirror is None:
                    return None, "not_found"
                payload = mirror.get("activity") or {}
                participants = payload.get("participants") or []
                if not any(p.get("user_id") == user_id for p in participants):
                    return None, "not_found"
                if payload.get("host_user_id") == user_id:
                    self._remote_activities.pop(safe_id, None)
                    self._delete_stored_activity(safe_id)
                    return dict(payload), "ended"
                payload["participants"] = [
                    p for p in participants if p.get("user_id") != user_id
                ]
                if payload.get("state") == "active" and len(payload["participants"]) < int(payload.get("min_participants") or 2):
                    payload["state"] = "lobby"
                    payload["started_at"] = None
                return dict(payload), "left"
            if user_id not in activity.participants:
                return None, "not_found"
            if activity.host_user_id == user_id:
                self._activities.pop(safe_id, None)
                self._delete_stored_activity(safe_id)
                return self._activity_payload(activity), "ended"
            activity.participants.pop(user_id, None)
            if activity.state == "active" and len(activity.participants) < activity.min_participants:
                activity.state = "lobby"
                activity.started_at = None
            activity.updated_at = time.time()

            def _reapply_leave(target: SharedActivity) -> bool:
                if user_id not in target.participants:
                    return False
                target.participants.pop(user_id, None)
                if target.state == "active" and len(target.participants) < target.min_participants:
                    target.state = "lobby"
                    target.started_at = None
                target.updated_at = time.time()
                return True

            activity = self._persist_with_retry(activity, _reapply_leave)
            return self._activity_payload(activity), "left"

    async def finish_activity(
        self, user_id: str, activity_id: str
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str], bool]:
        safe_id = sanitize_activity_id(activity_id)
        if safe_id is None:
            return None, "invalid_activity", False
        async with self._lock:
            activity = self._activities.get(safe_id) or self._load_activity(safe_id)
            if activity is None:
                mirror = self._remote_activities.get(safe_id)
                if mirror is None:
                    return None, "not_found", False
                payload = mirror.get("activity") or {}
                participants = payload.get("participants") or []
                if not any(p.get("user_id") == user_id for p in participants):
                    return None, "not_a_participant", False
                if payload.get("state") != "active":
                    return None, "not_active", False
                if len(participants) < int(payload.get("min_participants") or 2):
                    return None, "needs_participants", False
                payload = dict(payload)
                payload["state"] = "complete"
                payload["completed_at"] = time.time()
                payload["updated_at"] = payload["completed_at"]
                self._remote_activities.pop(safe_id, None)
                self._delete_stored_activity(safe_id)
                return payload, None, True
            # Refresh from the store first: a concurrent join/leave on another
            # worker may have changed participants since our copy was loaded.
            refreshed = self._load_activity(safe_id)
            if refreshed is not None:
                activity = refreshed
            if user_id not in activity.participants:
                return None, "not_a_participant", False
            if activity.state != "active":
                return None, "not_active", False
            if len(activity.participants) < activity.min_participants:
                return None, "needs_participants", False
            activity.state = "complete"
            activity.completed_at = time.time()
            activity.updated_at = activity.completed_at
            if not self._persist_activity(activity):
                # Another worker completed (or advanced) this activity first:
                # exactly one finisher wins, so rewards and broadcasts fire once.
                return None, "not_active", False
            payload = self._activity_payload(activity)
            self._activities.pop(safe_id, None)
            self._delete_stored_activity(safe_id)
            return payload, None, True

    async def detach_user_activities(self, user_id: str) -> List[Tuple[str, Dict[str, Any], str]]:
        """Remove a disconnecting user from activities and return broadcasts to send."""
        async with self._lock:
            updates: List[Tuple[str, Dict[str, Any], str]] = []
            for aid, activity in list(self._activities.items()):
                if user_id not in activity.participants:
                    continue
                if activity.host_user_id == user_id:
                    payload = self._activity_payload(activity)
                    self._activities.pop(aid, None)
                    self._delete_stored_activity(aid)
                    updates.append((activity.scope, payload, "ended"))
                    continue
                activity.participants.pop(user_id, None)
                if activity.state == "active" and len(activity.participants) < activity.min_participants:
                    activity.state = "lobby"
                    activity.started_at = None
                activity.updated_at = time.time()

                def _reapply_detach(target: SharedActivity) -> bool:
                    if user_id not in target.participants:
                        return False
                    target.participants.pop(user_id, None)
                    if target.state == "active" and len(target.participants) < target.min_participants:
                        target.state = "lobby"
                        target.started_at = None
                    target.updated_at = time.time()
                    return True

                activity = self._persist_with_retry(activity, _reapply_detach)
                updates.append((activity.scope, self._activity_payload(activity), "left"))
            for aid, mirror in list(self._remote_activities.items()):
                payload = mirror.get("activity") or {}
                participants = payload.get("participants") or []
                if not any(p.get("user_id") == user_id for p in participants):
                    continue
                if payload.get("host_user_id") == user_id:
                    self._remote_activities.pop(aid, None)
                    updates.append((str(mirror.get("scope") or ""), dict(payload), "ended"))
                    continue
                payload = dict(payload)
                payload["participants"] = [
                    p for p in participants if p.get("user_id") != user_id
                ]
                if payload.get("state") == "active" and len(payload["participants"]) < int(payload.get("min_participants") or 2):
                    payload["state"] = "lobby"
                    payload["started_at"] = None
                mirror["activity"] = payload
                updates.append((str(mirror.get("scope") or ""), dict(payload), "left"))
            return updates



@dataclass
class SharedActivity:
    """Server-owned cooperative activity shared by nearby users in one scope."""

    activity_id: str
    kind: str
    scope: str
    host_user_id: str
    participants: Dict[str, float] = field(default_factory=dict)
    state: str = "lobby"
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    completed_at: Optional[float] = None
    # Last-mutation wall-clock stamp for cross-worker convergence: stale
    # events (older than the local copy) never overwrite newer state.
    updated_at: float = field(default_factory=time.time)
    # Store optimistic-concurrency version (0 = never persisted).
    version: int = 0

    @property
    def min_participants(self) -> int:
        return ACTIVITY_MIN_PARTICIPANTS


