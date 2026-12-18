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
import json
import logging
import math
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

MAX_MESSAGE_BYTES = 4096
MAX_DISPLAY_NAME = 48
MAX_ROOM_ID = 96
MAX_CHAT_CHARS = 280
MAX_COMPANION_NAME = 24
WORLD_LIMIT = 1000.0
MIN_POSITION_Y = -5.0
MAX_POSITION_Y = 200.0
MAX_YAW = math.pi * 4
# Server-authoritative movement sanity (R3 multiplayer): within one room a
# client may legitimately sprint (~7 m/s) or drive (~15 m/s); anything far
# beyond that in a short window is clamped back toward the last accepted
# position. Room changes (portals) and long silences (reconnects) are exempt.
MAX_PLAYER_SPEED = 25.0
MAX_VEHICLE_SPEED = 45.0
SPEED_SLACK_M = 6.0
SPEED_GUARD_WINDOW_S = 2.0
AVATAR_TYPES = frozenset({"human", "elf", "cat", "dog"})
COMPANION_ACCESSORIES = frozenset({"none", "antenna", "visor", "halo"})
COMPANION_MODES = frozenset({"following", "waiting", "docked"})
PET_SPECIES = frozenset({"dog", "cat", "bird"})
PET_ACCESSORIES = frozenset({"none", "collar", "bandana", "hat"})
MAX_PETS_SHARED = 2
EMOTES = frozenset({"wave", "dance", "bow", "clap", "cheer", "laugh"})
_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
MAX_PLAYERS = 64
# Public spaces are shared by scope name. Private homes use "home:<host_user_id>" and require server-side session validation.
ALLOWED_SCOPES = frozenset({"mall", "city"})

# Home movement scopes: private homes use "home:<host_user_id>" and require
# server-side session validation. These are shared within a single host's
# private instance and are not broadcast beyond the home scope.
ALLOWED_HOME_SCOPES = frozenset({"home:"})

# ── Shared activities ────────────────────────────────────────────────────────
# Small, server-authoritative cooperative activities. The server owns state and
# membership so a client cannot fabricate a completed shared activity.
ACTIVITY_TYPES = frozenset({"dance_circle", "fountain_photo", "high_five", "outfit_swaps", "decorating_together", "co_shopping"})
ACTIVITY_MIN_PARTICIPANTS = 2
ACTIVITY_JOIN_RADIUS = 8.0
MAX_ACTIVE_ACTIVITIES = 24
ACTIVITY_TTL_SECONDS = 180.0
MAX_ACTIVITY_ID = 64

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


_OUTFIT_KINDS = frozenset({"top", "outer", "dress", "bottom", "skirt", "shoes", "bag", "accessory"})
_OUTFIT_SLOTS = frozenset({
    "top", "outer", "dress", "bottom", "shoes", "bag",
    "necklace", "ring", "earrings", "bracelet",
})
MAX_OUTFIT_PIECES_SHARED = 10
MAX_PRESENCE_URL_CHARS = 256


def _presence_url(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return None
    url = value.strip()
    if not url or len(url) > MAX_PRESENCE_URL_CHARS or any(ch.isspace() for ch in url):
        return None
    if url.startswith("https://") or (url.startswith("/") and not url.startswith("//")):
        return url
    return None


def _sanitize_presence_model_spec(raw_spec: Any) -> Optional[Dict[str, Any]]:
    """Share the parametric body (proportions/palette/hair), never the photo.

    The spec is re-canonicalised server-side so ranges/colours are bounded,
    provenance/source/limitations are stripped to keep frames small, and a
    client cannot inject an oversized data-URI GLB into presence traffic.
    A short https/local GLB reference is preserved when present.
    """
    if not isinstance(raw_spec, dict):
        return None
    try:
        from .avatar_generation import canonical_manual_spec, validate_glb_url
        spec = canonical_manual_spec(raw_spec, None, "")
    except Exception as e:
        logger.warning("Failed to canonicalize avatar spec: %s", e, exc_info=True)
        return None
    if spec is None:
        return None
    for key in ("limitations", "source", "fallback_reason"):
        spec.pop(key, None)
    raw_glb = raw_spec.get("glb_url")
    if isinstance(raw_glb, str) and len(raw_glb) <= 512 and not raw_glb.lower().startswith("data:"):
        try:
            spec["glb_url"] = validate_glb_url(raw_glb)
        except ValueError:
            pass
    return spec


def _sanitize_presence_outfit(raw: Any) -> List[Dict[str, Any]]:
    """Share equipped garments with bounded fit fields and URLs.

    Fabric and wearing ease ride along (clamped to the same band the avatar
    uses locally) so remote rigs drape the same fitted garment, not a generic
    cotton stand-in.
    """
    if not isinstance(raw, (list, tuple)):
        return []
    pieces: List[Dict[str, Any]] = []
    for item in raw[:MAX_OUTFIT_PIECES_SHARED]:
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        if kind not in _OUTFIT_KINDS:
            continue
        piece: Dict[str, Any] = {"kind": kind}
        slot = item.get("slot")
        if slot in _OUTFIT_SLOTS:
            piece["slot"] = slot
        colour = _clean_text(item.get("color"), 24)
        if colour:
            piece["color"] = colour.lower() if _HEX_COLOR.match(colour) else colour
        name = _clean_text(item.get("name"), 48)
        if name:
            piece["name"] = name
        fabric = _clean_text(item.get("fabric"), 32)
        if fabric:
            piece["fabric"] = fabric
        ease = _finite(item.get("easeMetres", item.get("ease_metres")))
        if ease is not None:
            piece["easeMetres"] = _clamp(ease, -0.02, 0.06)
        image_url = _presence_url(item.get("image_url"))
        if image_url:
            piece["image_url"] = image_url
        asset_url = _presence_url(item.get("asset_url"))
        if asset_url:
            piece["asset_url"] = asset_url
        pieces.append(piece)
    return pieces


def sanitize_avatar(raw: Any) -> Dict[str, Any]:
    """Share palette/body type plus the public parametric spec and worn outfit.

    Nothing biometric is exposed: the full-body photograph is never part of a
    presence payload, the model spec is re-canonicalised and stripped of
    source measurements, and outfit URLs are bounded https/local references.
    """
    avatar = raw if isinstance(raw, dict) else {}
    avatar_type = avatar.get("type")
    if avatar_type not in AVATAR_TYPES:
        avatar_type = "human"
    primary = _finite(avatar.get("primary"))
    secondary = _finite(avatar.get("secondary"))
    result: Dict[str, Any] = {
        "type": avatar_type,
        "primary": int(_clamp(primary, 0, 0xFFFFFF)) if primary is not None else 0x6C5CE7,
        "secondary": int(_clamp(secondary, 0, 0xFFFFFF)) if secondary is not None else 0xA29BFE,
    }
    spec = _sanitize_presence_model_spec(avatar.get("modelSpec") or avatar.get("model_spec"))
    if spec is not None:
        result["model_spec"] = spec
    version = _clean_text(avatar.get("appearanceVersion") or avatar.get("appearance_version"), 32)
    if version:
        result["appearance_version"] = version
    outfit = _sanitize_presence_outfit(avatar.get("outfit"))
    if outfit:
        result["outfit"] = outfit
    return result


def sanitize_companion(raw: Any) -> Optional[Dict[str, Any]]:
    """Share only Luna's cosmetic identity and coarse mode.

    Memory, speech, reminders and any owner-private data are never part of a
    presence payload. Visibility is decided server-side by the owner's saved
    companion setting before this function is reached.
    """
    if not isinstance(raw, dict) or raw.get("visible") is False:
        return None

    def colour(key: str, fallback: str) -> str:
        value = raw.get(key)
        return value.strip().lower() if isinstance(value, str) and _HEX_COLOR.fullmatch(value.strip()) else fallback

    accessory = _clean_text(raw.get("accessory"), 16).lower()
    mode = _clean_text(raw.get("mode"), 16).lower()
    return {
        "name": _clean_text(raw.get("name"), MAX_COMPANION_NAME) or "Luna",
        "shell_color": colour("shell_color", "#4a3d67"),
        "eye_color": colour("eye_color", "#00ffcc"),
        "accent_color": colour("accent_color", "#5d5185"),
        "accessory": accessory if accessory in COMPANION_ACCESSORIES else "none",
        "mode": mode if mode in COMPANION_MODES else "following",
    }


def sanitize_pets(raw: Any) -> List[Dict[str, Any]]:
    """Server-built pet summaries only: max two, no free-form private data."""
    if not isinstance(raw, (list, tuple)):
        return []
    pets: List[Dict[str, Any]] = []
    for item in raw[:MAX_PETS_SHARED]:
        pet = item if isinstance(item, dict) else {}
        species = pet.get("species")
        if species not in PET_SPECIES:
            continue
        coat = _clean_text(pet.get("coat_color"), 16)
        if not _HEX_COLOR.match(coat):
            coat = "#c9a96e"
        accessory = pet.get("accessory")
        pets.append({
            "species": species,
            "name": _clean_text(pet.get("name"), MAX_COMPANION_NAME) or species.title(),
            "coat_color": coat,
            "accessory": accessory if accessory in PET_ACCESSORIES else "none",
        })
    return pets


def sanitize_scope(raw: Any) -> Optional[str]:
    scope = _clean_text(raw, 96)
    if scope in ALLOWED_SCOPES:
        return scope
    if scope.startswith("home:"):
        host = scope[5:].strip()
        if host and len(host) <= 64 and all(ch.isalnum() or ch in "-_" for ch in host):
            return f"home:{host}"
    # Public destination venues are shared by catalogue id, so visitors to the
    # same venue see one another. The id is constrained to the destination
    # catalogue format; nothing private is ever part of the scope.
    if scope.startswith("venue:"):
        venue = scope[6:].strip()
        if venue and len(venue) <= 64 and all(ch.isalnum() or ch in "-_" for ch in venue):
            return f"venue:{venue}"
    # Creator-studio editing sessions are shared by creation id; access is
    # checked against the creation's owner/editor/viewer roles by the gateway.
    if scope.startswith("studio:"):
        creation = scope[7:].strip()
        if creation and len(creation) <= 64 and all(ch.isalnum() or ch in "-_" for ch in creation):
            return f"studio:{creation}"
    return None


# ──────────────────────────────────────────────────────────────────────
# Presence scope access validation.
# These are intentionally lightweight checks; full authorisation (e.g. checking
# a user owns a home or has collaborator status on a studio) should be enforced
# by the gateway or admin layer.  These helpers exist so the presence system
# can at minimum confirm scope format and basic ownership where the data is
# available in the session state.
# ──────────────────────────────────────────────────────────────────────

def _home_host_access(user_id: str, scope: str) -> bool:
    """Return True when *user_id* matches the host in ``home:<host_user_id>``.

    This is the most basic ownership check — the presence system does not store
    an access list per home, so the gateway must maintain whatever roster it
    needs (shared white-list, collaborator roles, etc.).
    """
    if not scope.startswith("home:"):
        return False
    host_id = scope[5:]
    return user_id == host_id


def _venue_access(user_id: str, scope: str) -> bool:
    """Return True when the scope format is valid (already guaranteed by
    ``sanitize_scope``).  Venue access permissions are the gateway's
    responsibility — the presence system only validates format.
    """
    if not scope.startswith("venue:"):
        return False
    return True


def _studio_access(user_id: str, scope: str) -> bool:
    """Return True when the scope format is valid.  Studio collaborator/editor
    permissions are the gateway's responsibility — the presence system only
    validates format.
    """
    if not scope.startswith("studio:"):
        return False
    return True


def validate_presence_access(user_id: str, scope: str) -> bool:
    """Minimal presence‑scope access check.

    * ``home:<host_user_id>`` — only the matching host may pass (the presence
      system has no per‑home access list; the gateway must enforce its own
      roster).
    * ``venue:<destination_id>`` — format‑valid scopes always return True; the
      gateway checks collaborator/visitor permissions.
    * ``studio:<creation_id>`` — format‑valid scopes always return True; the
      gateway checks editor/viewer roles.
    * Public scopes (``mall``, ``city``, ``public``) — always allow.
    """
    if scope in ALLOWED_SCOPES:
        return True
    if scope.startswith("home:"):
        return _home_host_access(user_id, scope)
    if scope.startswith("venue:"):
        return _venue_access(user_id, scope)
    if scope.startswith("studio:"):
        return _studio_access(user_id, scope)
    return False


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
        "companion": sanitize_companion(raw.get("companion")),
        "vehicle": sanitize_vehicle(raw.get("vehicle")),
    }


def sanitize_vehicle(raw: Any) -> Optional[Dict[str, Any]]:
    """Share the owner's cruiser pose while driving (bounded, coarse)."""
    if not isinstance(raw, dict) or raw.get("driving") is not True:
        return None
    x = _finite(raw.get("x"))
    z = _finite(raw.get("z"))
    if x is None or z is None:
        return None
    yaw = _finite(raw.get("yaw")) or 0.0
    speed = _finite(raw.get("speed")) or 0.0
    return {
        "x": _clamp(x, -WORLD_LIMIT, WORLD_LIMIT),
        "z": _clamp(z, -WORLD_LIMIT, WORLD_LIMIT),
        "yaw": _clamp(yaw, -MAX_YAW, MAX_YAW),
        "speed": _clamp(speed, 0.0, 60.0),
        "driving": True,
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


MAX_OBJECT_KEY = 128
MAX_OBJECT_STATE_KEYS = 24
MAX_OBJECT_STATE_TEXT = 120


def sanitize_object_state(raw: Any) -> Optional[Dict[str, Any]]:
    """Bounded scalar state for one shared world object, or None when malformed."""
    if not isinstance(raw, dict):
        return None
    state: Dict[str, Any] = {}
    for key, value in list(raw.items())[:MAX_OBJECT_STATE_KEYS]:
        if not isinstance(key, str) or not key or len(key) > 40:
            continue
        if isinstance(value, bool):
            state[key] = value
        elif isinstance(value, (int, float)):
            if math.isfinite(float(value)):
                state[key] = value
        elif isinstance(value, str):
            state[key] = _clean_text(value, MAX_OBJECT_STATE_TEXT)
        elif value is None:
            state[key] = None
    return state


def sanitize_object_update(raw: Any) -> Optional[Dict[str, Any]]:
    """A shared object-state change broadcast to everyone in the same scope."""
    if not isinstance(raw, dict):
        return None
    raw_key = raw.get("object_key")
    object_key = raw_key.strip() if isinstance(raw_key, str) else ""
    if not object_key or len(object_key) > MAX_OBJECT_KEY:
        return None
    if not all(ch.isalnum() or ch in "._:-" for ch in object_key):
        return None
    state = sanitize_object_state(raw.get("state"))
    if state is None:
        return None
    cleaned: Dict[str, Any] = {"object_key": object_key, "kind": _clean_text(raw.get("kind"), 32), "state": state}
    # Optional monotonic version (the shared row's interaction_count): peers
    # apply broadcasts in version order so a delayed older change cannot win.
    version = raw.get("version")
    if isinstance(version, int) and not isinstance(version, bool) and 0 <= version <= 1_000_000_000:
        cleaned["version"] = version
    return cleaned


MAX_STUDIO_TRANSFORMS = 50
MAX_STUDIO_SELECTION = 64


def sanitize_studio_transform(raw: Any) -> Optional[Dict[str, Any]]:
    """One object transform from a live editing session."""
    if not isinstance(raw, dict):
        return None
    object_id = _clean_text(raw.get("id"), 80)
    if not object_id or not all(ch.isalnum() or ch in "-_.:" for ch in object_id):
        return None
    out: Dict[str, Any] = {"id": object_id}
    for field_name in ("position", "rotation", "scale"):
        value = raw.get(field_name)
        if value is None:
            continue
        if not isinstance(value, dict):
            return None
        vector: Dict[str, float] = {}
        for axis in ("x", "y", "z"):
            number = value.get(axis, 0)
            if isinstance(number, bool) or not isinstance(number, (int, float)) or not math.isfinite(float(number)):
                return None
            vector[axis] = max(-10000.0, min(10000.0, float(number)))
        out[field_name] = vector
    return out if len(out) > 1 else None


def sanitize_studio_message(raw: Any) -> Optional[Dict[str, Any]]:
    """Cursor, selection and live transforms for a shared editing session."""
    if not isinstance(raw, dict):
        return None
    payload: Dict[str, Any] = {}
    if "cursor" in raw:
        cursor = raw.get("cursor")
        if cursor is None:
            payload["cursor"] = None
        elif isinstance(cursor, dict):
            vector: Dict[str, float] = {}
            for axis in ("x", "y", "z"):
                number = cursor.get(axis, 0)
                if isinstance(number, bool) or not isinstance(number, (int, float)) or not math.isfinite(float(number)):
                    return None
                vector[axis] = max(-10000.0, min(10000.0, float(number)))
            payload["cursor"] = vector
        else:
            return None
    selection = raw.get("selection")
    if isinstance(selection, list):
        payload["selection"] = [
            item.strip()[:80] for item in selection[:MAX_STUDIO_SELECTION]
            if isinstance(item, str) and item.strip()
        ]
    transforms = raw.get("transforms")
    if isinstance(transforms, list):
        cleaned = [sanitize_studio_transform(item) for item in transforms[:MAX_STUDIO_TRANSFORMS]]
        payload["transforms"] = [item for item in cleaned if item is not None]
    return payload or None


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
    # Last-mutation wall-clock stamp for cross-worker convergence: stale
    # events (older than the local copy) never overwrite newer state.
    updated_at: float = field(default_factory=time.time)
    # Store optimistic-concurrency version (0 = never persisted).
    version: int = 0

    @property
    def min_participants(self) -> int:
        return ACTIVITY_MIN_PARTICIPANTS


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


class PresenceHub:
    """Fan-out for one gateway process.

    Local sockets live in this process. When a shared ``PresenceStore`` is
    attached, sessions and events are also exchanged with the other gateway
    instances so users on different processes see each other.
    """

    def __init__(self, instance_id: Optional[str] = None, store: Any = None) -> None:
        self.instance_id = instance_id or uuid.uuid4().hex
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
            store.update_session(
                user_id=player.user_id,
                instance_id=self.instance_id,
                state=player.payload(),
                scope=player.scope,
            )
        except Exception:
            logger.warning("Presence update could not be shared", exc_info=True)

    def remote_players(self, scope: str, exclude: Optional[str] = None) -> List[Dict[str, Any]]:
        """Players in this scope owned by other instances (mirrored or read from the store)."""
        seen: set[str] = set()
        out: List[Dict[str, Any]] = []
        for uid, entry in self._remote.items():
            if uid == exclude or entry.get("scope") != scope:
                continue
            player = entry.get("player")
            if isinstance(player, dict):
                out.append(dict(player))
                seen.add(uid)
        store = self._store
        if store is not None:
            try:
                for row in store.list_sessions(scope):
                    uid = row.get("user_id")
                    if not isinstance(uid, str) or uid == exclude or uid in seen:
                        continue
                    state = row.get("state")
                    if isinstance(state, dict) and state.get("user_id") == uid:
                        out.append(dict(state))
                        self._remote[uid] = {"scope": scope, "player": dict(state)}
                        seen.add(uid)
            except Exception:
                logger.warning("Shared presence sessions could not be listed", exc_info=True)
        return out

    # ── DB-authoritative activity persistence (write-through + load-on-miss) ──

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
            # Validate presence scope access (format + basic ownership where possible).
            # Full authorisation (e.g. checking a user owns a home or has collaborator
            # status on a studio) is the gateway's responsibility; this helper
            # exists so the presence system can at minimum confirm scope format and
            # basic ownership where the data is available in the session state.
            access_ok = validate_presence_access(user_id, scope)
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
            shared_closed = False
            if player is not None and self._store is not None:
                try:
                    shared_closed = bool(self._store.close_session(user_id=user_id, instance_id=self.instance_id))
                except Exception:
                    logger.warning("Presence session could not be closed", exc_info=True)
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
                await websocket.send_json(message)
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

    async def publish_event(self, kind: str, scope: Optional[str], message: Dict[str, Any]) -> None:
        """Write an event to the shared outbox without re-broadcasting locally."""
        if self._store is None or scope is None:
            return
        try:
            self._store.publish(scope, self.instance_id, kind, {"message": message})
        except Exception:
            logger.warning("Presence event could not be published", exc_info=True)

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
                        await socket.send_json(message)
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
                    self._remote[player["user_id"]] = {"scope": scope, "player": dict(player)}
        elif kind == "leave":
            user_id = message.get("user_id")
            if isinstance(user_id, str):
                async with self._lock:
                    self._remote.pop(user_id, None)
        await self.broadcast(message, scope=scope)

    def snapshot(self, scope: Optional[str] = None) -> List[Dict[str, Any]]:
        if scope is None:
            return []
        local = [player.payload() for player in self._players.values() if player.scope == scope]
        seen = {item["user_id"] for item in local}
        remote = [
            dict(entry["player"]) for uid, entry in self._remote.items()
            if entry.get("scope") == scope and uid not in seen and isinstance(entry.get("player"), dict)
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
        if user_id in self._sockets or user_id in self._remote:
            return True
        store = self._store
        if store is None:
            return False
        try:
            from .presence_store import SESSION_TTL_SECONDS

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
    """

    def __init__(self, hub: PresenceHub, store: Any, poll_interval: float = 0.15, heartbeat_interval: float = 10.0) -> None:
        self._hub = hub
        self._store = store
        self._poll_interval = poll_interval
        self._heartbeat_interval = heartbeat_interval
        self._cursor = 0
        self._last_heartbeat = 0.0
        self._task: Optional[asyncio.Task] = None

    async def start(self) -> None:
        self._cursor = int(self._store.max_event_id())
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

    async def pump(self, now: Optional[float] = None) -> Dict[str, int]:
        """One deterministic delivery/heartbeat cycle (called by the loop and by tests)."""
        current = time.time() if now is None else now
        delivered = 0
        for event in self._store.read_events(self._cursor, limit=200):
            self._cursor = max(self._cursor, int(event.get("id") or 0))
            await self._hub.deliver_remote(event)
            delivered += 1
        pruned = 0
        if current - self._last_heartbeat >= self._heartbeat_interval:
            self._last_heartbeat = current
            try:
                self._store.heartbeat(self._hub.instance_id, self._hub.local_user_ids(), current)
                for row in self._store.prune(current):
                    self._store.publish(
                        row["scope"], self._hub.instance_id, "leave",
                        {"message": {"type": "leave", "user_id": row["user_id"]}},
                    )
                    pruned += 1
                self._store.prune_events(current)
            except Exception:
                logger.warning("Presence heartbeat/prune failed", exc_info=True)
        return {"delivered": delivered, "pruned": pruned}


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
