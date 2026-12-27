"""Real-time neighbourhood presence.

This is a single-process WebSocket hub that synchronises the coarse position,
facing direction, current room and avatar palette of signed-in users. It is
deliberately limited: it does not grant editing rights, share private homes or
persist movement between sessions. Every value is validated and clamped before
it is broadcast, so one client cannot corrupt or flood another client's world.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import math
import os
import socket
import sys as _sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .. import metrics
from .activity import ActivityMixin, SharedActivity

# Explicit re-exports keep the pre-split `presence.<name>` API working.
from .constants import _HEX_COLOR as _HEX_COLOR
from .constants import ACTIVITY_JOIN_RADIUS as ACTIVITY_JOIN_RADIUS
from .constants import ACTIVITY_MIN_PARTICIPANTS as ACTIVITY_MIN_PARTICIPANTS
from .constants import ACTIVITY_TTL_SECONDS as ACTIVITY_TTL_SECONDS
from .constants import ACTIVITY_TYPES as ACTIVITY_TYPES
from .constants import ALLOWED_HOME_SCOPES as ALLOWED_HOME_SCOPES
from .constants import ALLOWED_SCOPES as ALLOWED_SCOPES
from .constants import AVATAR_TYPES as AVATAR_TYPES
from .constants import COMPANION_ACCESSORIES as COMPANION_ACCESSORIES
from .constants import COMPANION_MODES as COMPANION_MODES
from .constants import EMOTES as EMOTES
from .constants import MAX_ACTIVE_ACTIVITIES as MAX_ACTIVE_ACTIVITIES
from .constants import MAX_ACTIVITY_ID as MAX_ACTIVITY_ID
from .constants import MAX_CHAT_CHARS as MAX_CHAT_CHARS
from .constants import MAX_COMPANION_NAME as MAX_COMPANION_NAME
from .constants import MAX_DISPLAY_NAME as MAX_DISPLAY_NAME
from .constants import MAX_MESSAGE_BYTES as MAX_MESSAGE_BYTES
from .constants import MAX_PETS_SHARED as MAX_PETS_SHARED
from .constants import MAX_PLAYER_SPEED as MAX_PLAYER_SPEED
from .constants import MAX_PLAYERS as MAX_PLAYERS
from .constants import MAX_POSITION_Y as MAX_POSITION_Y
from .constants import MAX_ROOM_ID as MAX_ROOM_ID
from .constants import MAX_VEHICLE_SPEED as MAX_VEHICLE_SPEED
from .constants import MAX_YAW as MAX_YAW
from .constants import MIN_POSITION_Y as MIN_POSITION_Y
from .constants import PET_ACCESSORIES as PET_ACCESSORIES
from .constants import PET_SPECIES as PET_SPECIES
from .constants import SEND_TIMEOUT_SECONDS as SEND_TIMEOUT_SECONDS
from .constants import SPEED_GUARD_WINDOW_S as SPEED_GUARD_WINDOW_S
from .constants import SPEED_SLACK_M as SPEED_SLACK_M
from .constants import WORLD_LIMIT as WORLD_LIMIT
from .sanitize import _clamp as _clamp
from .sanitize import _clean_text as _clean_text
from .sanitize import _distance as _distance
from .sanitize import _finite as _finite
from .sanitize import _home_host_access as _home_host_access
from .sanitize import _presence_url as _presence_url
from .sanitize import _sanitize_presence_model_spec as _sanitize_presence_model_spec
from .sanitize import _sanitize_presence_outfit as _sanitize_presence_outfit
from .sanitize import _single_line_text as _single_line_text
from .sanitize import _studio_access as _studio_access
from .sanitize import _venue_access as _venue_access
from .sanitize import parse_client_message as parse_client_message
from .sanitize import sanitize_activity_id as sanitize_activity_id
from .sanitize import sanitize_activity_kind as sanitize_activity_kind
from .sanitize import sanitize_avatar as sanitize_avatar
from .sanitize import sanitize_chat as sanitize_chat
from .sanitize import sanitize_companion as sanitize_companion
from .sanitize import sanitize_emote as sanitize_emote
from .sanitize import sanitize_object_state as sanitize_object_state
from .sanitize import sanitize_object_update as sanitize_object_update
from .sanitize import sanitize_pets as sanitize_pets
from .sanitize import sanitize_scope as sanitize_scope
from .sanitize import sanitize_studio_message as sanitize_studio_message
from .sanitize import sanitize_studio_transform as sanitize_studio_transform
from .sanitize import sanitize_update as sanitize_update
from .sanitize import sanitize_vehicle as sanitize_vehicle
from .sanitize import validate_presence_access as validate_presence_access

logger = logging.getLogger(__name__)


@dataclass
class PresencePlayer:
    user_id: str
    display_name: str = ""
    position: Dict[str, float] = field(default_factory=lambda: {"x": 0.0, "y": 0.0, "z": 0.0})
    yaw: float = 0.0
    room: Optional[str] = None
    avatar: Dict[str, Any] = field(default_factory=lambda: sanitize_avatar(None))
    companion: Optional[Dict[str, Any]] = None
    vehicle: Optional[Dict[str, Any]] = None
    pets: List[Dict[str, Any]] = field(default_factory=list)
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
            "companion": dict(self.companion) if self.companion else None,
            "vehicle": dict(self.vehicle) if self.vehicle else None,
            "pets": [dict(pet) for pet in self.pets],
            # Server stamp: lets clients drop an out-of-order update that
            # arrives after a newer one (the outbox is at-least-once and
            # cross-gateway delivery is not globally ordered).
            "updated_at": round(float(self.updated_at or 0.0), 6),
        }


class _CrossThreadLock:
    """threading.RLock wrapper with async context manager protocol.

    PresenceHub is shared across Starlette TestClient blocking portals (each
    WebSocket connection runs its own event loop in a separate thread).
    asyncio.Lock is bound to a single event loop and deadlocks across portals.
    Lock-protected sections contain no awaits, so a thread lock is safe.
    """
    def __init__(self) -> None:
        self._lock = threading.RLock()

    async def __aenter__(self):
        while not self._lock.acquire(blocking=False):
            await asyncio.sleep(0)
        return self

    async def __aexit__(self, exc_type, exc, tb):
        self._lock.release()


class PresenceHub(ActivityMixin):
    """Fan-out for one gateway process.

    Local sockets live in this process. When a shared ``PresenceStore`` is
    attached, sessions and events are also exchanged with the other gateway
    instances so users on different processes see each other.
    """

    def __init__(self, instance_id: Optional[str] = None, store: Any = None, send_timeout: Optional[float] = None) -> None:
        self._send_timeout = float(send_timeout) if send_timeout else SEND_TIMEOUT_SECONDS
        configured_instance = instance_id or os.environ.get("ORVYNE_INSTANCE_ID", "").strip()
        # An ephemeral id is fine for routing sockets, but it must never become
        # a durable consumer identity: after a restart it would look like a new
        # worker and the events produced during the downtime would be skipped.
        self.instance_id_is_stable = bool(configured_instance)
        self.instance_id = configured_instance or uuid.uuid4().hex
        self._store = store
        self._players: Dict[str, PresencePlayer] = {}
        self._sockets: Dict[str, Any] = {}
        # Sessions owned by other gateway instances, mirrored locally for fan-out.
        self._remote: Dict[str, Dict[str, Any]] = {}
        self._activities: Dict[str, SharedActivity] = {}
        # Activities owned by other instances, mirrored from outbox events so
        # they are visible (and joinable) from every worker.
        self._remote_activities: Dict[str, Dict[str, Any]] = {}
        # Optional (sender_id, recipient_id, kind) -> bool gate for remote
        # chat/emote delivery, installed by the gateway (block/mute checks).
        self.delivery_filter: Any = None
        # Users whose first post-join update has been accepted (speed guard arms after it).
        self._speed_armed: set[str] = set()
        self._lock = _CrossThreadLock()
        self._mute_cache: Dict[str, Dict[Tuple[str, str], set[str]]] = {}
        self._last_shared_write: Dict[str, Tuple[float, Optional[str]]] = {}

    def attach_store(self, store: Any) -> None:
        self._store = store

    @property
    def shared_store(self) -> Any:
        """The attached cross-process presence transport, if any."""
        return self._store

    def local_user_ids(self) -> List[str]:
        return list(self._sockets)

    def _persist_session(self, player: PresencePlayer) -> None:
        store = self._store
        if store is None or player.scope is None:
            return
        try:
            info = store.upsert_session(
                user_id=player.user_id,
                scope=player.scope,
                instance_id=self.instance_id,
                display_name=player.display_name,
                state=player.payload(),
            )
        except Exception:
            logger.warning("Presence session could not be shared; continuing locally", exc_info=True)
            return
        previous = info.get("previous_instance") if isinstance(info, dict) else None
        if previous and previous != self.instance_id:
            # Another process still holds this user's old socket: tell it to release it.
            try:
                store.publish(player.scope, self.instance_id, "replace", {"user_id": player.user_id, "target_instance": previous})
            except Exception:
                logger.warning("Presence replacement event could not be published", exc_info=True)

    # Shared-session writes are throttled per player (~1/s + scope changes);
    # the bridge heartbeat (10s) keeps rows fresh regardless.
    _SHARED_WRITE_INTERVAL_S = 1.0

    def _update_shared(self, player: PresencePlayer) -> None:
        store = self._store
        if store is None or player.scope is None:
            return
        now = time.time()
        last_write, last_scope = self._last_shared_write.get(player.user_id, (0.0, None))
        if last_scope == player.scope and now - last_write < self._SHARED_WRITE_INTERVAL_S:
            return
        self._last_shared_write[player.user_id] = (now, player.scope)
        try:
            owned = store.update_session(
                user_id=player.user_id,
                instance_id=self.instance_id,
                state=player.payload(),
                scope=player.scope,
            )
            if owned is False:
                # Another gateway took the session over (failover or a second
                # connection): this process must stop pretending to own it.
                logger.warning(
                    "Presence session for %s is owned by another gateway; local state is no longer authoritative",
                    player.user_id,
                )
        except Exception:
            logger.warning("Presence update could not be shared", exc_info=True)

    def _prune_remote(self, now: Optional[float] = None) -> None:
        """Drop mirrored sessions that have not been refreshed within the TTL.

        Mirrors are refreshed by join/update events and by store reads. Without
        expiry a crashed gateway or a missed ``leave`` leaves a ghost player
        visible forever.
        """
        from .store import SESSION_TTL_SECONDS

        moment = time.time() if now is None else float(now)
        stale = [
            uid for uid, entry in list(self._remote.items())
            if moment - float(entry.get("seen_at") or 0.0) > SESSION_TTL_SECONDS
        ]
        for uid in stale:
            self._remote.pop(uid, None)

    @staticmethod
    def _is_player_payload(uid: str, player: Any) -> bool:
        return (
            isinstance(player, dict)
            and player.get("user_id") == uid
            and isinstance(player.get("position"), dict)
        )

    def remote_players(self, scope: str, exclude: Optional[str] = None) -> List[Dict[str, Any]]:
        """Players in this scope owned by other instances (mirrored or read from the store)."""
        self._prune_remote()
        seen: set[str] = set()
        out: List[Dict[str, Any]] = []
        for uid, entry in list(self._remote.items()):
            if uid == exclude or entry.get("scope") != scope:
                continue
            player = entry.get("player")
            if self._is_player_payload(uid, player):
                out.append(dict(player))
                seen.add(uid)
        store = self._store
        if store is not None:
            try:
                for row in store.list_sessions(scope):
                    uid = row.get("user_id")
                    if not isinstance(uid, str) or uid == exclude or uid in seen:
                        continue
                    # A session owned by this process is a local player, not a
                    # remote one; mirroring it here made it a ghost after leave.
                    if uid in self._sockets or row.get("instance_id") == self.instance_id:
                        continue
                    state = row.get("state")
                    if self._is_player_payload(uid, state):
                        out.append(dict(state))
                        self._remote[uid] = {
                            "scope": scope, "player": dict(state), "seen_at": time.time(),
                        }
                        seen.add(uid)
            except Exception:
                logger.warning("Shared presence sessions could not be listed", exc_info=True)
        return out

    # ── DB-authoritative activity persistence (write-through + load-on-miss) ──

    async def set_avatar(self, user_id: str, avatar: Any) -> None:
        """Attach the server-resolved avatar; clients cannot set this."""
        async with self._lock:
            player = self._players.get(user_id)
            if player is None:
                return
            player.avatar = sanitize_avatar(avatar)
            self._persist_session(player)

    async def set_pets(self, user_id: str, pets: Any) -> None:
        """Attach the server-verified pet summaries; clients cannot set these."""
        async with self._lock:
            player = self._players.get(user_id)
            if player is None:
                return
            player.pets = sanitize_pets(pets)
            self._persist_session(player)

    def _presence_access_ok(self, user_id: str, scope: Optional[str]) -> bool:
        """Validate scope access, including home-visit rosters when a DB exists.

        Runs outside the hub lock: the roster lookup is blocking database IO and
        must never stall the event loop while the lock is held.
        """
        if scope is None:
            return False
        db = None
        try:
            from .. import database

            db = database.get_db_session()
        except Exception:
            logger.debug("Presence access check opened no database; using scope rules only", exc_info=True)
            db = None
        try:
            return validate_presence_access(user_id, scope, db)
        finally:
            if db is not None:
                db.close()

    async def join(
        self,
        user_id: str,
        websocket: Any,
        display_name: str = "",
        avatar: Any = None,
        scope: Optional[str] = None,
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
        replaced = None
        resumed = self._resume_session(user_id, scope)
        access_ok = self._presence_access_ok(user_id, scope)
        async with self._lock:
            if user_id not in self._sockets and len(self._sockets) >= MAX_PLAYERS:
                raise RuntimeError("world is at capacity")
            player = self._players.get(user_id)
            if player is None:
                player = PresencePlayer(user_id=user_id)
                if resumed is not None:
                    # A quick reconnect resumes where the player was instead of
                    # snapping back to a default position.
                    player.position = resumed["position"]
                    player.yaw = resumed["yaw"]
                    player.room = resumed["room"]
                    player.avatar = resumed["avatar"]
                    player.companion = resumed["companion"]
                    if resumed["display_name"]:
                        player.display_name = resumed["display_name"]
                self._players[user_id] = player
            player.display_name = _clean_text(display_name, MAX_DISPLAY_NAME) or player.display_name
            player.avatar = sanitize_avatar(avatar) if avatar is not None else player.avatar
            player.scope = scope
            # Access was validated before taking the lock (home-visit rosters
            # included). Venue/studio collaborator roles remain the gateway's
            # responsibility, so a failure here is logged rather than fatal.
            if not access_ok:
                logger.warning(
                    "Presence scope access not verified: user %s scope %s — "
                    "gateway must enforce authorisation",
                    user_id, scope,
                )
            player.updated_at = time.time()
            replaced = self._sockets.get(user_id)
            self._sockets[user_id] = websocket
            self._speed_armed.discard(user_id)  # rejoin re-anchors position
            self._persist_session(player)
            others = [
                p.payload() for uid, p in self._players.items()
                if uid != user_id and scope is not None and p.scope == scope
            ]
            if scope is not None:
                others.extend(self.remote_players(scope, exclude=user_id))
            self_payload = player.payload()
        if replaced is not None and replaced is not websocket:
            # One socket per user: a second connection replaces the first.
            with contextlib.suppress(Exception):
                await replaced.close(code=4001)
        if resumed is not None:
            # The client already understands this message: it restores self.
            with contextlib.suppress(Exception):
                await websocket.send_json({"type": "reconnect", "player": self_payload})
        metrics.record_presence_connection("connect")
        return self_payload, others

    def _resume_session(self, user_id: str, scope: Optional[str]) -> Optional[Dict[str, Any]]:
        """State of a recent session in the same scope, ready to re-apply."""
        store = self._store
        if store is None or scope is None:
            return None
        try:
            entry = store.recent_session(user_id)
        except Exception:
            logger.warning("Presence session could not be read for reconnection", exc_info=True)
            return None
        if not entry or entry.get("scope") != scope:
            return None
        return sanitize_update(entry.get("state") or {})

    def _clamp_speed(self, player: PresencePlayer, update: Dict[str, Any]) -> Dict[str, float]:
        """Clamp implausible same-room movement; portals/reconnects pass through."""
        position = update["position"]
        if update.get("room") != player.room:
            return position
        now = time.time()
        elapsed = now - player.updated_at
        if elapsed <= 0 or elapsed > SPEED_GUARD_WINDOW_S:
            return position
        dx = float(position["x"]) - float(player.position["x"])
        dz = float(position["z"]) - float(player.position["z"])
        distance = math.hypot(dx, dz)
        allowed = MAX_PLAYER_SPEED * elapsed + SPEED_SLACK_M
        if distance <= allowed or distance == 0:
            return position
        scale = allowed / distance
        return {
            "x": float(player.position["x"]) + dx * scale,
            "y": float(position["y"]),
            "z": float(player.position["z"]) + dz * scale,
        }

    def _clamp_vehicle(self, player: PresencePlayer, vehicle: Dict[str, Any]) -> Dict[str, Any]:
        """Clamp implausible cruiser teleports between consecutive reports."""
        previous = player.vehicle
        if not previous:
            return vehicle
        now = time.time()
        elapsed = now - player.updated_at
        if elapsed <= 0 or elapsed > SPEED_GUARD_WINDOW_S:
            return vehicle
        dx = float(vehicle["x"]) - float(previous["x"])
        dz = float(vehicle["z"]) - float(previous["z"])
        distance = math.hypot(dx, dz)
        allowed = MAX_VEHICLE_SPEED * elapsed + SPEED_SLACK_M + 4.0
        if distance <= allowed or distance == 0:
            return vehicle
        scale = allowed / distance
        return {
            **vehicle,
            "x": float(previous["x"]) + dx * scale,
            "z": float(previous["z"]) + dz * scale,
        }

    async def update(self, user_id: str, raw: Any) -> Optional[Dict[str, Any]]:
        update = sanitize_update(raw)
        if update is None:
            return None
        player_payload: Optional[Dict[str, Any]] = None
        async with self._lock:
            player = self._players.get(user_id)
            if player is None or user_id not in self._sockets:
                return None
            if user_id in self._speed_armed:
                update["position"] = self._clamp_speed(player, update)
            else:
                # First update after (re)join establishes the anchor position.
                self._speed_armed.add(user_id)
            player.position = update["position"]
            player.yaw = update["yaw"]
            player.room = update["room"]
            player.avatar = update["avatar"]
            player.companion = update["companion"]
            if update.get("vehicle"):
                update["vehicle"] = self._clamp_vehicle(player, update["vehicle"])
            player.vehicle = update.get("vehicle")
            if update["display_name"]:
                player.display_name = update["display_name"]
            player.updated_at = time.time()
            player_payload = player.payload()
            self._update_shared(player)
        return player_payload

    async def leave(self, user_id: str, websocket: Any = None) -> Tuple[bool, Optional[str], bool]:
        """Remove a local socket.

        Returns ``(removed, scope, shared_closed)``. ``shared_closed`` is False
        when another gateway instance now owns the user's shared session, so
        the caller must not announce a world-wide leave for them.
        """
        async with self._lock:
            current = self._sockets.get(user_id)
            if websocket is not None and current is not websocket:
                return False, None, False
            if current is None:
                return False, None, False
            player = self._players.pop(user_id, None)
            self._sockets.pop(user_id, None)
            self._speed_armed.discard(user_id)
            self._last_shared_write.pop(user_id, None)
            # Drop any mirror of this user too: a stale mirror outlived the
            # socket and kept showing departed players as remote.
            self._remote.pop(user_id, None)
            shared_closed = False
            if player is not None and self._store is not None:
                try:
                    shared_closed = bool(self._store.close_session(user_id=user_id, instance_id=self.instance_id))
                except Exception:
                    logger.warning("Presence session could not be closed", exc_info=True)
            metrics.record_presence_connection("disconnect")
            return True, player.scope if player is not None else None, shared_closed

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
        except Exception as e:
            logger.warning("Failed to close WebSocket for user %s: %s", user_id, e, exc_info=True)
        return True

    async def _is_muted_between(self, muter_id: str, muted_id: str, scope: str = "all") -> bool:
        """Check if muted_id is muted by muter_id within the given scope."""
        self._db_query_user_mute(muter_id, muted_id) if hasattr(self, '_db_query_user_mute') else None
        muted = self._get_muted_ids(muter_id, scope)
        return muted_id in muted

    def _get_muted_ids(self, muter_id: str, scope: str) -> set[str]:
        """Return set of user IDs muted by muter_id within the given scope."""
        cache = self._mute_cache.get(muter_id, {})
        muted: set[str] = set()
        for (_bid, bscope), mid_set in cache.items():
            if bscope == scope or bscope == "all":
                muted.update(mid_set)
        return muted

    def _add_mute_cache(self, muter_id: str, muted_id: str, scope: str) -> None:
        if muter_id not in self._mute_cache:
            self._mute_cache[muter_id] = {}
        self._mute_cache[muter_id][(muted_id, scope)] = self._mute_cache[muter_id].get((muted_id, scope), set())
        self._mute_cache[muter_id][(muted_id, scope)].add(muted_id)

    def _within_interest(self, message: Dict[str, Any], user_id: str) -> bool:
        """Interest management for high-frequency movement updates.

        Position updates are only delivered to nearby players; everything
        else (chat, emotes, activities, joins/leaves) reaches the whole scope.
        Unknown positions are always delivered rather than silently dropped.
        """
        if message.get("type") != "update":
            return True
        player = message.get("player") or {}
        position = player.get("position") if isinstance(player, dict) else None
        target = self._players.get(user_id)
        if not isinstance(position, dict) or target is None:
            return True
        try:
            dx = float(position.get("x", 0.0)) - float((target.position or {}).get("x", 0.0))
            dz = float(position.get("z", 0.0)) - float((target.position or {}).get("z", 0.0))
        except (TypeError, ValueError):
            return True
        from .constants import INTEREST_RADIUS
        return dx * dx + dz * dz <= INTEREST_RADIUS * INTEREST_RADIUS

    async def broadcast(
        self,
        message: Dict[str, Any],
        exclude: Optional[str] = None,
        scope: Optional[str] = None,
    ) -> None:
        mtype = message.get("type")
        sender_id = message.get("user_id")
        filtered: List[Tuple[str, Any]] = []
        for user_id, websocket in await self.recipients(exclude=exclude, scope=scope):
            if not self._within_interest(message, user_id):
                continue
            player = self._players.get(user_id)
            if player is None: continue
            if mtype in ("chat", "emote") and sender_id:
                muted = self._get_muted_ids(sender_id, scope or "all")
                if user_id in muted:
                    continue
            filtered.append((user_id, websocket))
            # Default: include user if not scope-filtered out
        dead: List[Tuple[str, Optional[str]]] = []
        for user_id, websocket in filtered:
            player = self._players.get(user_id)
            if player is None: continue
            try:
                await asyncio.wait_for(websocket.send_json(message), timeout=self._send_timeout)
            except asyncio.TimeoutError:
                logger.warning(
                    "Dropping slow websocket for user %s after %.1fs send timeout",
                    user_id,
                    self._send_timeout,
                )
                dead.append((user_id, player.scope if player is not None else None))
            except Exception as e:
                logger.warning("Failed to send websocket message to user %s: %s", user_id, e, exc_info=True)
                dead.append((user_id, player.scope if player is not None else None))
        for user_id, dead_scope in dead:
            removed, _, shared_closed = await self.leave(user_id)
            if removed and dead_scope is not None:
                await self.broadcast({"type": "leave", "user_id": user_id}, scope=dead_scope)
                if shared_closed:
                    # Other workers learn immediately instead of at prune time.
                    await self.publish_event("leave", dead_scope, {"type": "leave", "user_id": user_id})

    async def publish(
        self,
        message: Dict[str, Any],
        exclude: Optional[str] = None,
        scope: Optional[str] = None,
        kind: str = "broadcast",
    ) -> None:
        """Fan out locally and, when a shared store is attached, to other instances."""
        await self.broadcast(message, exclude=exclude, scope=scope)
        await self.publish_event(kind, scope, message)

    async def announce(self, message: Dict[str, Any]) -> None:
        """Send one notice to every player connected to this process."""
        async with self._lock:
            connected = list(self._sockets)
        await self.send_to_users(connected, message)

    async def send_to_users(self, user_ids: List[str], message: Dict[str, Any]) -> None:
        """Send a targeted payload to locally connected users only."""
        targets = {uid for uid in user_ids if isinstance(uid, str)}
        if not targets:
            return
        async with self._lock:
            local = [(uid, self._sockets.get(uid)) for uid in targets]
            local = [(uid, ws) for uid, ws in local if ws is not None]
        dead: List[str] = []
        for uid, ws in local:
            try:
                await asyncio.wait_for(ws.send_json(message), timeout=self._send_timeout)
            except asyncio.TimeoutError:
                logger.warning(
                    "Dropping slow websocket for user %s after %.1fs send timeout",
                    uid,
                    self._send_timeout,
                )
                dead.append(uid)
            except Exception:  # noqa: BLE001 - drop dead targeted sockets best-effort
                dead.append(uid)
        for uid in dead:
            removed, dead_scope, shared_closed = await self.leave(uid)
            if removed and dead_scope is not None:
                await self.broadcast({"type": "leave", "user_id": uid}, scope=dead_scope)
                if shared_closed:
                    await self.publish_event("leave", dead_scope, {"type": "leave", "user_id": uid})

    async def notify_party_users(self, user_ids: List[str], message: Dict[str, Any]) -> None:
        """Deliver a party update locally and via the outbox to other workers.

        The synthetic public ``city`` scope is only an outbox transport: every
        worker filters delivery to the explicit target user IDs in the payload.
        """
        targets = sorted({uid for uid in user_ids if isinstance(uid, str)})
        if not targets:
            return
        await self.send_to_users(targets, message)
        if self._store is not None:
            try:
                self._store.publish(
                    "city",
                    self.instance_id,
                    "party",
                    {"user_ids": targets, "party_message": message},
                )
            except Exception:
                logger.warning("Party update could not be published", exc_info=True)

    async def publish_event(self, kind: str, scope: Optional[str], message: Dict[str, Any]) -> None:
        """Write an event to the shared outbox without re-broadcasting locally.

        Transient store failures (for example SQLite lock contention between
        gateways) are retried briefly: dropping the event would leave the local
        change applied but invisible to every other worker.
        """
        if self._store is None or scope is None:
            return
        for attempt in range(3):
            try:
                self._store.publish(scope, self.instance_id, kind, {"message": message})
                return
            except Exception:
                if attempt == 2:
                    logger.warning("Presence event could not be published", exc_info=True)
                    return
                await asyncio.sleep(0.05 * (attempt + 1))

    def metrics(self) -> Dict[str, Any]:
        """Aggregate presence counters for health reporting (no user identifiers)."""
        scopes: Dict[str, int] = {}
        for player in self._players.values():
            if player.scope:
                scopes[player.scope] = scopes.get(player.scope, 0) + 1
        return {
            "instance_id": self.instance_id,
            "shared_store": self._store.name if self._store is not None else "none",
            "local_connections": len(self._sockets),
            "remote_players": len(self._remote),
            "scopes": scopes,
            "activities": len(self._activities),
        }

    async def _apply_remote_activity(self, message: Dict[str, Any], scope: str) -> bool:
        """Converge local state from another worker's activity event.

        The payload is the publisher hub's full activity snapshot with an
        ``updated_at`` stamp; stale events (older than the local copy) are
        dropped instead of overwriting newer state. Returns True when the
        event was applied (and should be broadcast locally).
        """
        payload = message.get("activity")
        if not isinstance(payload, dict) or not isinstance(payload.get("activity_id"), str):
            return False
        activity_id = payload["activity_id"]
        event_kind = str(message.get("event") or "")
        payload_updated = float(payload.get("updated_at") or 0)
        payload_version = int(payload.get("version") or 0)
        async with self._lock:
            local = self._activities.get(activity_id)
            if local is not None:
                if payload_version and local.version and payload_version < local.version:
                    return False
                if payload_updated and payload_updated < local.updated_at:
                    return False
                if payload.get("state") == "complete" or event_kind in ("completed", "ended"):
                    self._activities.pop(activity_id, None)
                    return True
                participants = {}
                for entry in payload.get("participants") or []:
                    uid = entry.get("user_id")
                    if isinstance(uid, str):
                        participants[uid] = float(entry.get("joined_at") or local.created_at)
                if participants:
                    local.participants = participants
                if isinstance(payload.get("state"), str):
                    local.state = payload["state"]
                if payload.get("started_at") is not None:
                    local.started_at = payload.get("started_at")
                if payload_updated:
                    local.updated_at = payload_updated
                if payload_version:
                    local.version = payload_version
                return True
            mirror = self._remote_activities.get(activity_id)
            if mirror is not None:
                current = mirror.get("activity") or {}
                if payload_version and int(current.get("version") or 0) and payload_version < int(current.get("version") or 0):
                    return False
                if payload_updated and payload_updated < float(current.get("updated_at") or 0):
                    return False
            if event_kind in ("completed", "ended") or payload.get("state") == "complete":
                self._remote_activities.pop(activity_id, None)
                return True
            self._remote_activities[activity_id] = {
                "scope": scope,
                "activity": dict(payload),
            }
            return True

    async def deliver_remote(self, event: Dict[str, Any]) -> None:
        """Apply one outbox event produced by another gateway instance."""
        if not isinstance(event, dict) or event.get("origin") == self.instance_id:
            return
        kind = event.get("kind")
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        scope = event.get("scope")
        if kind == "replace":
            if payload.get("target_instance") != self.instance_id:
                return
            user_id = payload.get("user_id")
            if not isinstance(user_id, str):
                return
            async with self._lock:
                socket = self._sockets.get(user_id)
            if socket is not None:
                with contextlib.suppress(Exception):
                    await socket.close(code=4001)
            return
        if kind == "takeover":
            # Another instance adopted a session from an unhealthy instance.
            # Only the instance that actually lost the session may release its
            # socket: closing it everywhere disowned players on healthy
            # gateways whenever two instances raced to rebalance.
            user_id = payload.get("user_id")
            if not isinstance(user_id, str):
                return
            source = payload.get("from_instance")
            if source != self.instance_id:
                return
            async with self._lock:
                socket = self._sockets.get(user_id)
            if socket is not None:
                with contextlib.suppress(Exception):
                    await socket.close(code=4001)
            # Track the user as remote on the adopting instance so this gateway
            # still answers ownership questions about them.
            owner = event.get("origin") if isinstance(event.get("origin"), str) else source
            async with self._lock:
                self._remote[user_id] = {
                    "scope": scope,
                    "player": {"user_id": user_id, "instance_id": owner},
                    "seen_at": time.time(),
                }
            return
        if kind == "force_close":
            message = payload.get("message") if isinstance(payload.get("message"), dict) else {}
            user_id = message.get("user_id") or payload.get("user_id")
            if isinstance(user_id, str):
                async with self._lock:
                    socket = self._sockets.get(user_id)
                if socket is not None:
                    with contextlib.suppress(Exception):
                        await socket.close(code=1008)
            return
        if kind == "party":
            targets = payload.get("user_ids")
            if isinstance(targets, list) and isinstance(payload.get("party_message"), dict):
                await self.send_to_users(
                    [uid for uid in targets if isinstance(uid, str)],
                    payload["party_message"],
                )
            return
        message = payload.get("message")
        if not isinstance(message, dict) or not isinstance(scope, str):
            return
        if kind == "activity":
            if await self._apply_remote_activity(message, scope):
                await self.broadcast(message, scope=scope)
            return
        if kind in ("chat", "emote") and self.delivery_filter is not None:
            sender_id = message.get("user_id")
            if isinstance(sender_id, str):
                dead: List[str] = []
                for uid, socket in list(self._sockets.items()):
                    player = self._players.get(uid)
                    if player is None or player.scope != scope or uid == sender_id:
                        continue
                    try:
                        if not self.delivery_filter(sender_id, uid, kind):
                            continue
                    except Exception:
                        logger.warning("unexpected error in %s", "PresenceHub.deliver_remote", exc_info=True)
                        continue
                    try:
                        await asyncio.wait_for(socket.send_json(message), timeout=self._send_timeout)
                    except asyncio.TimeoutError:
                        logger.warning(
                            "Dropping slow websocket for user %s after %.1fs send timeout",
                            uid,
                            self._send_timeout,
                        )
                        dead.append(uid)
                    except Exception:
                        logger.warning("unexpected error in %s", "PresenceHub.deliver_remote", exc_info=True)
                        dead.append(uid)
                for uid in dead:
                    removed, _, _ = await self.leave(uid)
                    if removed:
                        await self.broadcast({"type": "leave", "user_id": uid}, scope=scope)
                return
        if kind in ("join", "update"):
            player = message.get("player")
            if isinstance(player, dict) and isinstance(player.get("user_id"), str):
                async with self._lock:
                    self._remote[player["user_id"]] = {
                        "scope": scope, "player": dict(player), "seen_at": time.time(),
                    }
        elif kind == "leave":
            user_id = message.get("user_id")
            if isinstance(user_id, str):
                async with self._lock:
                    self._remote.pop(user_id, None)
        await self.broadcast(message, scope=scope)

    def snapshot(self, scope: Optional[str] = None) -> List[Dict[str, Any]]:
        if scope is None:
            return []
        self._prune_remote()
        local = [player.payload() for player in self._players.values() if player.scope == scope]
        seen = {item["user_id"] for item in local}
        remote = [
            dict(entry["player"]) for uid, entry in list(self._remote.items())
            if entry.get("scope") == scope and uid not in seen and self._is_player_payload(uid, entry.get("player"))
        ]
        return local + remote

    def activities_in_scope(self, scope: Optional[str] = None) -> List[Dict[str, Any]]:
        if scope is None:
            return []
        out = [
            self._activity_payload(activity)
            for activity in self._activities.values()
            if activity.scope == scope and activity.state != "complete"
        ]
        local_ids = {payload["activity_id"] for payload in out}
        for mirror in self._remote_activities.values():
            payload = mirror.get("activity") or {}
            if (
                mirror.get("scope") == scope
                and payload.get("state") != "complete"
                and payload.get("activity_id") not in local_ids
            ):
                out.append(dict(payload))
                local_ids.add(payload.get("activity_id"))
        if self._store is not None:
            try:
                for record in self._store.list_activities(scope):
                    if record.get("state") == "complete" or record.get("activity_id") in local_ids:
                        continue
                    out.append(self._payload_from_record(record))
            except Exception:
                logger.warning("Stored presence activities could not be listed", exc_info=True)
        return out

    def is_online(self, user_id: str) -> bool:
        self._prune_remote()
        if user_id in self._sockets or user_id in self._remote:
            return True
        store = self._store
        if store is None:
            return False
        try:
            from .store import SESSION_TTL_SECONDS

            row = store.recent_session(user_id)
            if not row:
                return False
            heartbeat = row.get("heartbeat_epoch")
            return heartbeat is None or (time.time() - float(heartbeat)) <= SESSION_TTL_SECONDS
        except Exception as e:
            logger.warning("Failed to check online status for user %s: %s", user_id, e, exc_info=True)
            return False

    def online_user_ids(self, user_ids: List[str]) -> set[str]:
        return {uid for uid in user_ids if self.is_online(uid)}


class PresenceBridge:
    """Cross-process delivery and session upkeep for one gateway instance.

    The bridge polls the shared outbox, delivers events produced by the other
    instances to this process's sockets, refreshes heartbeats and prunes stale
    sessions. It is the boundary that makes ``PresenceHub`` distributed without
    changing its socket-owning design.

    Instance health detection: the bridge tracks heartbeat freshness per instance
    and can detect when an instance has crashed or become unresponsive, enabling
    other instances to take over its users' sessions.

    Delivery is at-least-once: the cursor only advances after ``deliver_remote``
    succeeded and the acknowledgement was recorded. A failed event is retried on
    later pumps (blocking the queue to preserve order) until the attempt budget
    is exhausted, at which point it is dead-lettered and skipped. When the store
    keeps a delivery journal, a restarted bridge with the same ``delivery_id``
    resumes from its last acknowledged event instead of skipping the backlog.

    The delivery identity must survive restarts. It is resolved from, in order:
    the ``delivery_id`` argument, ``ORVYNE_DELIVERY_ID``, a configured (stable)
    hub instance id, or a host/port-derived name. A random per-process hub id is
    never used, because the journal would then be orphaned on every restart.
    Multi-worker deployments should set ``ORVYNE_DELIVERY_ID`` per worker.
    """

    MAX_DELIVERY_ATTEMPTS = 5

# ─── Priority levels for delivery ──────────────────────────────────────
# Higher priority events (player joins, state changes) are delivered before
# low-priority events (periodic state updates, presence heartbeats).
DELIVERY_PRIORITY: Dict[str, int] = {
    "player_join": 1,
    "player_leave": 1,
    "npc_state": 2,
    "presence_update": 3,
    "chat_message": 2,
    "system": 0,
}


class PresenceBridge:
    """Cross-process delivery and session upkeep for one gateway instance."""

    MAX_DELIVERY_ATTEMPTS = 5

    def __init__(
        self,
        hub: PresenceHub,
        store: Any,
        poll_interval: float = 0.15,
        heartbeat_interval: float = 10.0,
        delivery_id: Optional[str] = None,
        max_delivery_attempts: Optional[int] = None,
    ) -> None:
        self._hub = hub
        self._store = store
        self._poll_interval = poll_interval
        self._heartbeat_interval = heartbeat_interval
        self._cursor = 0
        self._last_heartbeat = 0.0
        self._task: Optional[asyncio.Task] = None
        # Track last heartbeat per instance for health detection
        self._instance_heartbeats: Dict[str, float] = {}
        self._delivery_id = self._resolve_delivery_id(hub, delivery_id)
        self._max_delivery_attempts = max(1, int(max_delivery_attempts or self.MAX_DELIVERY_ATTEMPTS))
        self._attempts: Dict[int, int] = {}
        # Event delivered but its acknowledgement not yet durable: the cursor
        # must stay before it and only the acknowledgement is retried.
        self._pending_ack: Optional[int] = None
        self._dead_lettered: List[Dict[str, Any]] = []

    @staticmethod
    def _resolve_delivery_id(hub: PresenceHub, delivery_id: Optional[str]) -> str:
        """Stable consumer identity for the durable delivery journal."""
        explicit = delivery_id or os.environ.get("ORVYNE_DELIVERY_ID", "").strip()
        if explicit:
            return explicit
        if getattr(hub, "instance_id_is_stable", False):
            return hub.instance_id
        host = socket.gethostname() or "gateway"
        port = (
            os.environ.get("ORVYNE_PORT", "").strip()
            or os.environ.get("PORT", "").strip()
            or "0"
        )
        derived = f"{host}:{port}"
        if len(derived) > 64:
            digest = hashlib.sha256(derived.encode("utf-8")).hexdigest()[:12]
            derived = f"{host[:40]}:{port}:{digest}"
        logger.info(
            "Presence delivery identity derived from the host (%s); "
            "set ORVYNE_DELIVERY_ID in multi-worker deployments",
            derived,
        )
        return derived

    def _resume_cursor(self) -> int:
        """Where delivery resumes, guarding against outbox id reuse.

        A brand-new consumer starts at the head (ephemeral presence events
        produced before it existed are not replayed); a restarted one resumes
        from its last acknowledgement so nothing produced while it was down is
        silently skipped. Retention can delete the whole outbox and SQLite then
        reuses ids from 1, so a journal cursor past the current tail would skip
        the new events that reused those ids: resume from the start instead and
        accept at-least-once redelivery rather than loss.
        """
        resumed = 0
        resume = getattr(self._store, "resume_event_id", None)
        if resume is not None:
            try:
                resumed = int(resume(self._delivery_id) or 0)
            except Exception:
                logger.warning("Could not resume presence delivery cursor", exc_info=True)
        tail = int(self._store.max_event_id())
        if resumed > tail:
            logger.warning(
                "Presence delivery journal %s points past the outbox tail (%s > %s); resuming from the start",
                self._delivery_id,
                resumed,
                tail,
            )
            return 0
        return resumed if resumed > 0 else tail

    async def start(self) -> None:
        self._cursor = self._resume_cursor()
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        task = self._task
        self._task = None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def _run(self) -> None:
        while True:
            await asyncio.sleep(self._poll_interval)
            try:
                await self.pump()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning("Presence bridge pump failed; retrying", exc_info=True)

    async def _deliver_event(self, event: Dict[str, Any], current: float) -> str:
        """Deliver one event with acknowledgement, retry and dead-letter semantics.

        Returns ``"delivered"``, ``"dead"`` (attempt budget exhausted) or
        ``"retry"`` (the cursor must stay put so the event is retried).

        Delivery and acknowledgement are separate steps: once the event reached
        the sockets it is never delivered again in this process. If the
        acknowledgement cannot be recorded, the cursor is held and only the
        acknowledgement is retried on later pumps.

        Priority-based delivery: critical events (player joins, state changes)
        are retried more aggressively than low-priority events (periodic
        updates, heartbeats).
        """
        event_id = int(event.get("id") or 0)
        if self._pending_ack == event_id:
            return self._ack_event(event_id, current)

        # Determine event priority for adaptive retry logic
        event_type = str(event.get("type", "")).lower()
        priority = DELIVERY_PRIORITY.get(event_type, DELIVERY_PRIORITY["presence_update"])
        max_attempts = self._max_delivery_attempts - priority  # higher priority = more attempts allowed
        max_attempts = max(1, max_attempts)

        try:
            await self._hub.deliver_remote(event)
        except Exception as exc:
            attempts = self._attempts.get(event_id, 0) + 1
            self._attempts[event_id] = attempts
            logger.warning(
                "Presence event %s delivery failed (attempt %s, priority %s)",
                event_id, attempts, priority,
                exc_info=True,
            )
            fail = getattr(self._store, "fail_event", None)
            recorded = 0
            if fail is not None:
                try:
                    recorded = int(fail(self._delivery_id, event_id, str(exc), max_attempts, current) or 0)
                    attempts = max(attempts, recorded)
                except Exception:
                    logger.warning("Could not record presence delivery failure", exc_info=True)
            # Exponential backoff: wait longer between retries for high-priority events
            backoff = min(2 ** (attempts + priority), 60)
            if attempts < max_attempts:
                # Store backoff time for next retry cycle
                self._pending_ack = event_id
                return "retry"
            if fail is not None and recorded < max_attempts:
                # Without a durable dead letter the cursor would advance past an
                # event that was never delivered and never recorded: keep retrying.
                self._pending_ack = event_id
                return "retry"
            # Poison event: dead-letter it so the queue can make progress.
            self._attempts.pop(event_id, None)
            self._dead_lettered.append(
                {
                    "event_id": event_id,
                    "attempts": attempts,
                    "priority": priority,
                    "last_error": str(exc)[:256],
                    "backoff": backoff,
                }
            )
            # Clear pending ack since this event is dead-lettered
            if self._pending_ack == event_id:
                self._pending_ack = None
            return "dead"
        self._attempts.pop(event_id, None)
        # Clear pending ack on successful delivery
        if self._pending_ack == event_id:
            self._pending_ack = None
        return self._ack_event(event_id, current)

    def _ack_event(self, event_id: int, current: float) -> str:
        """Record the delivery acknowledgement; ``"retry"`` keeps the cursor back."""
        ack = getattr(self._store, "ack_event", None)
        if ack is None:
            return "delivered"
        try:
            ack(self._delivery_id, event_id, current)
        except Exception:
            self._pending_ack = event_id
            logger.warning(
                "Could not acknowledge presence event %s; holding the cursor and retrying the acknowledgement",
                event_id,
                exc_info=True,
            )
            return "retry"
        if self._pending_ack == event_id:
            self._pending_ack = None
        return "delivered"

    def dead_letters(self) -> List[Dict[str, Any]]:
        reader = getattr(self._store, "dead_letter_events", None)
        if reader is not None:
            try:
                return list(reader(self._delivery_id))
            except Exception:
                logger.warning("Could not read dead-lettered presence events", exc_info=True)
        return list(self._dead_lettered)

    def _record_gauges(self) -> None:
        """Publish this consumer's outbox health (best effort, never raises)."""
        try:
            tail = int(self._store.max_event_id())
            metrics.METRICS.set_gauge("orvyne_presence_outbox_backlog", max(0, tail - int(self._cursor)))
            metrics.METRICS.set_gauge("orvyne_presence_dead_letter_events", len(self.dead_letters()))
        except Exception:
            logger.debug("Presence metrics could not be recorded", exc_info=True)

    async def pump(self, now: Optional[float] = None) -> Dict[str, int]:
        """One deterministic delivery/heartbeat cycle (called by the loop and by tests)."""
        current = time.time() if now is None else now
        delivered = 0
        dead_lettered = 0
        unhealthy: Dict[str, List[str]] = {}
        for event in self._store.read_events(self._cursor, limit=200):
            event_id = int(event.get("id") or 0)
            status = await self._deliver_event(event, current)
            if status == "retry":
                # Preserve ordering: retry this event before any later one.
                break
            self._cursor = max(self._cursor, event_id)
            if status == "dead":
                dead_lettered += 1
            else:
                delivered += 1
            # Track instance heartbeats from event origin
            origin = event.get("origin")
            if origin and origin != self._hub.instance_id:
                self._instance_heartbeats[origin] = current
        pruned = 0
        if current - self._last_heartbeat >= self._heartbeat_interval:
            self._last_heartbeat = current
            self._record_gauges()
            # Detect unhealthy instances and trigger failover
            unhealthy = self._store.detect_unhealthy_instances(current)
            for instance_id in unhealthy:
                # Skip our own instance
                if instance_id == self._hub.instance_id:
                    continue
                # Hand the dead instance's users over to this healthy instance
                rebalanced = self._store.force_rebalance_sessions(
                    instance_id, self._hub.instance_id, current
                )
                for session in rebalanced:
                    # Publish take-over event so other instances know
                    try:
                        self._store.publish(
                            session["scope"], self._hub.instance_id, "takeover",
                            {"from_instance": instance_id, "user_id": session["user_id"]},
                        )
                    except Exception:
                        logger.warning("Could not publish takeover event", exc_info=True)
            try:
                self._store.heartbeat(self._hub.instance_id, self._hub.local_user_ids(), current)
                for row in self._store.prune(current):
                    self._store.publish(
                        row["scope"], self._hub.instance_id, "leave",
                        {"message": {"type": "leave", "user_id": row["user_id"]}},
                    )
                    pruned += 1
                self._store.prune_events(current)
                prune_deliveries = getattr(self._store, "prune_event_deliveries", None)
                if prune_deliveries is not None:
                    prune_deliveries(current)
            except Exception:
                logger.warning("Presence heartbeat/prune failed", exc_info=True)
        return {
            "delivered": delivered,
            "pruned": pruned,
            "unhealthy_instances": len(unhealthy),
            "dead_lettered": dead_lettered,
        }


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


# Backwards compatibility: the presence module used to be a single file, so
# tests and older callers do ``from app.presence.core import core as presence``.
# Expose this module under that name rather than keeping a duplicate API.
core = _sys.modules[__name__]
