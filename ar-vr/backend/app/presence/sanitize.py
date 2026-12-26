"""Presence payload sanitizers and validators.

Extracted from presence.py: everything that validates/cleans a client payload
before the hub trusts it. presence.py re-exports these names, so existing
imports (`from .presence import sanitize_avatar`, ...) keep working.
"""
from __future__ import annotations

import json
import logging
import math
from typing import Any, Dict, List, Optional

from .constants import (
    _HEX_COLOR,
    ACTIVITY_TYPES,
    ALLOWED_SCOPES,
    AVATAR_TYPES,
    COMPANION_ACCESSORIES,
    COMPANION_MODES,
    EMOTES,
    MAX_ACTIVITY_ID,
    MAX_CHAT_CHARS,
    MAX_COMPANION_NAME,
    MAX_DISPLAY_NAME,
    MAX_MESSAGE_BYTES,
    MAX_PETS_SHARED,
    MAX_POSITION_Y,
    MAX_ROOM_ID,
    MAX_YAW,
    MIN_POSITION_Y,
    PET_ACCESSORIES,
    PET_SPECIES,
    WORLD_LIMIT,
)

logger = logging.getLogger(__name__)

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
    "necklace", "ring", "earrings", "bracelet", "watch",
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
        from ..avatar.generation import canonical_manual_spec, validate_glb_url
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

def _as_utc(value: Any) -> Optional[Any]:
    """Normalize a datetime to UTC; returns None for missing values."""
    from datetime import datetime, timezone

    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    return None


def _home_host_access(user_id: str, scope: str) -> bool:
    """Return True when *user_id* matches the host in ``home:<host_user_id>``."""
    if not scope.startswith("home:"):
        return False
    host_id = scope[5:]
    return user_id == host_id


def _home_visit_access(user_id: str, host_id: str, db: Any = None) -> Optional[bool]:
    """Roster check for a visitor at ``home:<host_id>``.

    Allowed when an active, unexpired home-visit session or an accepted,
    unexpired invitation exists for (host, visitor). Returns ``None`` when the
    decision cannot be made (no database), so callers can distinguish
    "unknown" from "denied".
    """
    if db is None:
        return None
    from datetime import datetime, timezone

    try:
        from .. import database

        now = datetime.now(timezone.utc)
        session = (
            db.query(database.HomeVisitSession)
            .filter_by(host_user_id=host_id, visitor_user_id=user_id, status="active")
            .first()
        )
        session_expires = _as_utc(session.expires_at) if session is not None else None
        if session is not None and (session_expires is None or session_expires > now):
            return True
        invite = (
            db.query(database.HomeVisitInvite)
            .filter_by(host_user_id=host_id, invitee_user_id=user_id, status="accepted")
            .first()
        )
        invite_expires = _as_utc(invite.expires_at) if invite is not None else None
        if invite is not None and (invite_expires is None or invite_expires > now):
            return True
        return False
    except Exception:  # roster lookup must never break presence
        logger.warning("home roster check failed", exc_info=True)
        return None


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


def validate_presence_access(user_id: str, scope: str, db: Any = None) -> bool:
    """Presence‑scope access check.

    * ``home:<host_user_id>`` — the host always passes; visitors pass only
      with an active home-visit session or accepted invitation (checked when
      a database session is provided).
    * ``venue:<destination_id>`` / ``studio:<creation_id>`` — format‑valid
      scopes return True; the gateway checks collaborator/visitor permissions.
    * Public scopes (``mall``, ``city``, ``public``) — always allow.
    """
    if scope in ALLOWED_SCOPES:
        return True
    if scope.startswith("home:"):
        if _home_host_access(user_id, scope):
            return True
        return bool(_home_visit_access(user_id, scope[5:], db))
    if scope.startswith("venue:"):
        from ..world import destinations as _destinations

        venue_id = scope[6:]
        if not _destinations.is_known(venue_id):
            return False
        if db is None:
            return True
        return bool(_destinations.check_access(_destinations.require(venue_id), user_id))
    if scope.startswith("studio:"):
        from .. import creation_studio as cs

        if db is None:
            return _studio_access(user_id, scope)
        try:
            row = cs._creation_row(db, scope[7:])
        except Exception:  # noqa: BLE001
            return False
        return cs._role(db, row, user_id) is not None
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
