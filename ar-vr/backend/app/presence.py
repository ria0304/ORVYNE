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


class PresenceHub:
    """In-memory, single-process fan-out. Sockets are keyed by authenticated user."""

    def __init__(self) -> None:
        self._players: Dict[str, PresencePlayer] = {}
        self._sockets: Dict[str, Any] = {}
        self._lock = asyncio.Lock()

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

    async def broadcast(
        self,
        message: Dict[str, Any],
        exclude: Optional[str] = None,
        scope: Optional[str] = None,
    ) -> None:
        recipients = await self.recipients(exclude=exclude, scope=scope)
        dead: List[Tuple[str, Optional[str]]] = []
        for user_id, websocket in recipients:
            try:
                await websocket.send_json(message)
            except Exception:
                player = self._players.get(user_id)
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
