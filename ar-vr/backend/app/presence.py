"""Real-time neighbourhood presence.

This is a single-process WebSocket hub that synchronises the coarse position,
facing direction, current room and avatar palette of signed-in users. It is
deliberately limited: it does not grant editing rights, share private homes or
persist movement between sessions. Every value is validated and clamped before
it is broadcast, so one client cannot corrupt or flood another client's world.
"""
from __future__ import annotations

import asyncio
import json
import math
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

MAX_MESSAGE_BYTES = 4096
MAX_DISPLAY_NAME = 48
MAX_ROOM_ID = 96
MAX_CHAT_CHARS = 280
WORLD_LIMIT = 1000.0
MIN_POSITION_Y = -5.0
MAX_POSITION_Y = 200.0
MAX_YAW = math.pi * 4
AVATAR_TYPES = frozenset({"human", "elf", "cat", "dog"})
EMOTES = frozenset({"wave", "dance", "bow", "clap", "cheer", "laugh"})
MAX_PLAYERS = 64
# Public spaces are shared by scope name. Private homes use "home:<host_user_id>" and require server-side session validation.
ALLOWED_SCOPES = frozenset({"mall"})

# ── Shared activities ────────────────────────────────────────────────────────
# Small, server-authoritative cooperative activities. The server owns state and
# membership so a client cannot fabricate a completed shared activity.
ACTIVITY_TYPES = frozenset({"dance_circle", "fountain_photo", "high_five", "outfit_swaps", "decorating_together", "co_shopping"})
ACTIVITY_MIN_PARTICIPANTS = 2
ACTIVITY_JOIN_RADIUS = 8.0
MAX_ACTIVE_ACTIVITIES = 24
ACTIVITY_TTL_SECONDS = 180.0
MAX_ACTIVITY_ID = 64

# Home movement scopes: private homes use "home:<host_user_id>" and require
# server-side session validation. These are shared within a single host's
# private instance and are not broadcast beyond the home scope.
ALLOWED_HOME_SCOPES = frozenset({"home:"})  # prefix-only; full path validated in sanitize_scope

# Home movement scopes: private homes use "home:<host_user_id>" and require
# server-side session validation. These are shared within a single host's
# private instance and are not broadcast beyond the home scope.
ALLOWED_HOME_SCOPES = frozenset({"home:"})  # prefix-only; full path validated in sanitize_scope


def _finite(value: Any) -> Optional[float]:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _clean_text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()[:limit]


def sanitize_avatar(raw: Any) -> Dict[str, Any]:
    """Only the palette and body type are shared; nothing biometric is exposed."""
    avatar = raw if isinstance(raw, dict) else {}
    avatar_type = avatar.get("type")
    if avatar_type not in AVATAR_TYPES:
        avatar_type = "human"
    primary = _finite(avatar.get("primary"))
    secondary = _finite(avatar.get("secondary"))
    return {
        "type": avatar_type,
        "primary": int(_clamp(primary, 0, 0xFFFFFF)) if primary is not None else 0x6C5CE7,
        "secondary": int(_clamp(secondary, 0, 0xFFFFFF)) if secondary is not None else 0xA29BFE,
    }


def sanitize_scope(raw: Any) -> Optional[str]:
    scope = _clean_text(raw, 96)
    if scope in ALLOWED_SCOPES:
        return scope
    if scope.startswith("home:"):
        host = scope[5:].strip()
        if host and len(host) <= 64 and all(ch.isalnum() or ch in "-_" for ch in host):
            return f"home:{host}"
    return None


def sanitize_update(raw: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    position = raw.get("position")
    if not isinstance(position, dict):
        return None
    x = _finite(position.get("x"))
    y = _finite(position.get("y"))
    z = _finite(position.get("z"))
    if x is None or y is None or z is None:
        return None
    yaw = _finite(raw.get("yaw")) or 0.0
    room = raw.get("room")
    return {
        "position": {
            "x": _clamp(x, -WORLD_LIMIT, WORLD_LIMIT),
            "y": _clamp(y, MIN_POSITION_Y, MAX_POSITION_Y),
            "z": _clamp(z, -WORLD_LIMIT, WORLD_LIMIT),
        },
        "yaw": _clamp(yaw, -MAX_YAW, MAX_YAW),
        "room": _clean_text(room, MAX_ROOM_ID) or None,
        "display_name": _clean_text(raw.get("display_name"), MAX_DISPLAY_NAME),
        "avatar": sanitize_avatar(raw.get("avatar")),
    }


def _single_line_text(value: Any, limit: int) -> str:
    """Keep chat to one readable line and strip control characters."""
    text = _clean_text(value, limit)
    return " ".join("".join(ch if ch.isprintable() else " " for ch in text).split())


def sanitize_chat(raw: Any) -> Optional[str]:
    """Return safe, bounded chat text or None when there is nothing to send."""
    text = _single_line_text(raw, MAX_CHAT_CHARS)
    return text or None


def sanitize_emote(raw: Any) -> Optional[str]:
    emote = _clean_text(raw, 32).lower()
    return emote if emote in EMOTES else None


def sanitize_activity_kind(raw: Any) -> Optional[str]:
    kind = _clean_text(raw, 32).lower()
    return kind if kind in ACTIVITY_TYPES else None


def sanitize_activity_id(raw: Any) -> Optional[str]:
    value = _clean_text(raw, MAX_ACTIVITY_ID)
    if not value or len(value) > MAX_ACTIVITY_ID:
        return None
    if not all(ch.isalnum() or ch in "-_" for ch in value):
        return None
    return value


def _distance(a: Dict[str, float], b: Dict[str, float]) -> float:
    return math.sqrt(
        (a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2 + (a["z"] - b["z"]) ** 2
    )


def parse_client_message(text: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_MESSAGE_BYTES:
        return None
    try:
        message = json.loads(text)
    except (TypeError, ValueError):
        return None
    return message if isinstance(message, dict) else None


@dataclass
class PresencePlayer:
    user_id: str
    display_name: str = ""
    position: Dict[str, float] = field(default_factory=lambda: {"x": 0.0, "y": 0.0, "z": 0.0})
    yaw: float = 0.0
    room: Optional[str] = None
    avatar: Dict[str, Any] = field(default_factory=lambda: sanitize_avatar(None))
    scope: Optional[str] = None
    updated_at: float = field(default_factory=time.time)

    def payload(self) -> Dict[str, Any]:
        return {
            "user_id": self.user_id,
            "display_name": self.display_name,
            "position": dict(self.position),
            "yaw": self.yaw,
            "room": self.room,
            "avatar": dict(self.avatar),
        }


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

    @property
    def min_participants(self) -> int:
        return ACTIVITY_MIN_PARTICIPANTS


class PresenceHub:
    """In-memory, single-process fan-out. Sockets are keyed by authenticated user."""

    def __init__(self) -> None:
        self._players: Dict[str, PresencePlayer] = {}
        self._sockets: Dict[str, Any] = {}
        self._activities: Dict[str, SharedActivity] = {}
        self._lock = asyncio.Lock()

    def _activity_payload(self, activity: SharedActivity) -> Dict[str, Any]:
        participants = []
        for uid, joined_at in activity.participants.items():
            player = self._players.get(uid)
            participants.append({
                "user_id": uid,
                "display_name": (player.display_name if player else "") or "Neighbour",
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
        }

    def _prune_activities(self, now: float) -> None:
        expired = [
            aid for aid, activity in self._activities.items()
            if now - activity.created_at > ACTIVITY_TTL_SECONDS
        ]
        for aid in expired:
            self._activities.pop(aid, None)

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
            existing = self._activity_for_user(user_id, scope)
            if existing is not None:
                if existing.kind == safe_kind:
                    return self._activity_payload(existing), "existing"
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
            activity = self._activities.get(safe_id)
            if activity is None:
                return None, "not_found"
            player = self._players.get(user_id)
            if player is None or user_id not in self._sockets or player.scope != activity.scope:
                return None, "not_in_scope"
            if activity.state == "complete":
                return None, "completed"
            if user_id in activity.participants:
                return self._activity_payload(activity), "already_joined"
            others = [
                self._players[uid] for uid in activity.participants
                if uid in self._players
            ]
            if not any(_distance(player.position, other.position) <= ACTIVITY_JOIN_RADIUS for other in others):
                return None, "too_far"
            if len(activity.participants) >= MAX_PLAYERS:
                return None, "activity_full"
            activity.participants[user_id] = now
            if activity.state == "lobby" and len(activity.participants) >= activity.min_participants:
                activity.state = "active"
                activity.started_at = now
            return self._activity_payload(activity), None

    async def leave_activity(
        self, user_id: str, activity_id: str
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        safe_id = sanitize_activity_id(activity_id)
        if safe_id is None:
            return None, "invalid_activity"
        async with self._lock:
            activity = self._activities.get(safe_id)
            if activity is None or user_id not in activity.participants:
                return None, "not_found"
            if activity.host_user_id == user_id:
                self._activities.pop(safe_id, None)
                return self._activity_payload(activity), "ended"
            activity.participants.pop(user_id, None)
            if activity.state == "active" and len(activity.participants) < activity.min_participants:
                activity.state = "lobby"
                activity.started_at = None
            return self._activity_payload(activity), "left"

    async def finish_activity(
        self, user_id: str, activity_id: str
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str], bool]:
        safe_id = sanitize_activity_id(activity_id)
        if safe_id is None:
            return None, "invalid_activity", False
        async with self._lock:
            activity = self._activities.get(safe_id)
            if activity is None:
                return None, "not_found", False
            if user_id not in activity.participants:
                return None, "not_a_participant", False
            if activity.state != "active":
                return None, "not_active", False
            if len(activity.participants) < activity.min_participants:
                return None, "needs_participants", False
            activity.state = "complete"
            activity.completed_at = time.time()
            payload = self._activity_payload(activity)
            self._activities.pop(safe_id, None)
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
                    updates.append((activity.scope, payload, "ended"))
                    continue
                activity.participants.pop(user_id, None)
                if activity.state == "active" and len(activity.participants) < activity.min_participants:
                    activity.state = "lobby"
                    activity.started_at = None
                updates.append((activity.scope, self._activity_payload(activity), "left"))
            return updates

    async def join(
        self,
        user_id: str,
        websocket: Any,
        display_name: str = "",
        avatar: Any = None,
        scope: Optional[str] = None,
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
        async with self._lock:
            if user_id not in self._sockets and len(self._sockets) >= MAX_PLAYERS:
                raise RuntimeError("world is at capacity")
            player = self._players.get(user_id)
            if player is None:
                player = PresencePlayer(user_id=user_id)
                self._players[user_id] = player
            player.display_name = _clean_text(display_name, MAX_DISPLAY_NAME) or player.display_name
            player.avatar = sanitize_avatar(avatar) if avatar is not None else player.avatar
            player.scope = scope
            player.updated_at = time.time()
            self._sockets[user_id] = websocket
            others = [
                p.payload() for uid, p in self._players.items()
                if uid != user_id and scope is not None and p.scope == scope
            ]
            return player.payload(), others

    async def update(self, user_id: str, raw: Any) -> Optional[Dict[str, Any]]:
        update = sanitize_update(raw)
        if update is None:
            return None
        async with self._lock:
            player = self._players.get(user_id)
            if player is None or user_id not in self._sockets:
                return None
            player.position = update["position"]
            player.yaw = update["yaw"]
            player.room = update["room"]
            player.avatar = update["avatar"]
            if update["display_name"]:
                player.display_name = update["display_name"]
            player.updated_at = time.time()
            return player.payload()

    async def leave(self, user_id: str, websocket: Any = None) -> Tuple[bool, Optional[str]]:
        async with self._lock:
            current = self._sockets.get(user_id)
            if websocket is not None and current is not websocket:
                return False, None
            if current is None:
                return False, None
            player = self._players.pop(user_id, None)
            self._sockets.pop(user_id, None)
            return True, player.scope if player is not None else None

    async def recipients(
        self,
        exclude: Optional[str] = None,
        scope: Optional[str] = None,
    ) -> List[Tuple[str, Any]]:
        async with self._lock:
            if scope is None:
                return []
            return [
                (uid, ws) for uid, ws in self._sockets.items()
                if uid != exclude and (player := self._players.get(uid)) is not None and player.scope == scope
            ]

    async def close_user(self, user_id: str, code: int = 1008, scope: Optional[str] = None) -> bool:
        async with self._lock:
            ws = self._sockets.get(user_id)
            player = self._players.get(user_id)
            if ws is None or (scope is not None and (player is None or player.scope != scope)):
                return False
        try:
            await ws.close(code=code)
        except Exception:
            pass
        return True

    async def _is_muted_between(self, muter_id: str, muted_id: str, scope: str = "all") -> bool:
        """Check if muted_id is muted by muter_id within the given scope."""
        q = self._db_query_user_mute(muter_id, muted_id) if hasattr(self, '_db_query_user_mute') else None
        # In-memory check: look up user_mutes stored per-scope
        if scope == "all":
            for (bid, bscope), _ in self._mute_cache.get(muter_id, {}).items():
                if bscope == "all" or bscope == scope:
                    if muted_id in self._mute_cache.get(muter_id, {}).get((bid, bscope), set()):
                        return True
        else:
            mutes = self._mute_cache.get(muter_id, {})
            for (bid, bscope), muted_set in mutes.items():
                if bid == muted_id and (bscope == scope or bscope == "all"):
                    return True
        return False

# In-memory mute cache: {muter_id: { (blocked_id, scope): set_of_muted_ids }}
self._mute_cache: Dict[str, Dict[Tuple[str, str], set[str]]] = {}

def _get_muted_ids(muter_id: str, scope: str) -> set[str]:
    """Return set of user IDs muted by muter_id within the given scope."""
    cache = _mute_cache.get(muter_id, {})
    muted: set[str] = set()
    for (bid, bscope), mid_set in cache.items():
        if bscope == scope or bscope == "all":
            muted.update(mid_set)
    return muted

def _add_mute_cache(self, muter_id: str, muted_id: str, scope: str) -> None:
        if muter_id not in self._mute_cache:
            self._mute_cache[muter_id] = {}
        self._mute_cache[muter_id][(muted_id, scope)] = self._mute_cache[muter_id].get((muted_id, scope), set())
        self._mute_cache[muter_id][(muted_id, scope)].add(muted_id)

def broadcast(
        self,
        message: Dict[str, Any],
        exclude: Optional[str] = None,
        scope: Optional[str] = None,
    ) -> None:
        mtype = message.get("type")
        sender_id = message.get("user_id")
        filtered: List[Tuple[str, Any]] = []
        for user_id, websocket in recipients:
            player = self._players.get(user_id)
            if player is None: continue
            if mtype in ("chat", "emote") and sender_id:
                muted = _get_muted_ids(sender_id, scope or "all")
                if user_id in muted:
                    continue
            filtered.append((user_id, websocket))
            # Default: include user if not scope-filtered out
        dead: List[Tuple[str, Optional[str]]] = []
        for user_id, websocket in filtered:
            player = self._players.get(user_id)
            if player is None: continue
            try:
                await websocket.send_json(message)
            except Exception:
                dead.append((user_id, player.scope if player is not None else None))
        for user_id, dead_scope in dead:
            removed, _ = await self.leave(user_id)
            if removed and dead_scope is not None:
                await self.broadcast({"type": "leave", "user_id": user_id}, scope=dead_scope)

        def snapshot(self, scope: Optional[str] = None) -> List[Dict[str, Any]]:
            return [
            player.payload() for player in self._players.values()
            if scope is not None and player.scope == scope
        ]

    def activities_in_scope(self, scope: Optional[str] = None) -> List[Dict[str, Any]]:
        if scope is None:
            return []
            return [
            self._activity_payload(activity)
            for activity in self._activities.values()
            if activity.scope == scope and activity.state != "complete"
        ]

    def is_online(self, user_id: str) -> bool:
        return user_id in self._sockets

    def online_user_ids(self, user_ids: List[str]) -> set[str]:
        return {uid for uid in user_ids if uid in self._sockets}


_hub: Optional[PresenceHub] = None


def get_presence_hub() -> PresenceHub:
    global _hub
    if _hub is None:
        _hub = PresenceHub()
    return _hub


def reset_presence_hub() -> None:
    """Test helper: drop all local presence state."""
    global _hub
    _hub = PresenceHub()
