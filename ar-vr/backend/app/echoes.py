"""ECHOES — "The Lane Remembers" server-authoritative service.

The server owns every part of an Echo that matters: which anchors exist, who
consented, the outfit (resolved against the unified ownership record), the
rate limit, dedupe, retention and the anonymised projection other players see.
Clients may only report where they lingered and the low-rate pose samples.
"""
from __future__ import annotations

import colorsys
import hashlib
import json
import logging
import time
import uuid
from typing import Any, Iterable

from . import database, mall
from .services import appearance_service, inventory_service

logger = logging.getLogger(__name__)

# ── Anchor catalogue ─────────────────────────────────────────────────────────
# 30+ anchors: 12 on the Lane + one stage/entrance anchor in each of the 24
# destinations. Positions are server data so the client renders echoes where
# the server recorded them (and cannot invent anchors).

_DESTINATIONS: list[tuple[str, str]] = [
    ("luxury-residences", "residential"),
    ("apartment-towers", "residential"),
    ("waterfront-residences", "residential"),
    ("mountain-retreats", "residential"),
    ("countryside-villas", "residential"),
    ("luxury-shopping-avenue", "commercial"),
    ("jewellery-district", "commercial"),
    ("furniture-market", "commercial"),
    ("technology-centre", "commercial"),
    ("libraries-bookstores", "commercial"),
    ("food-markets", "commercial"),
    ("entertainment-complex", "commercial"),
    ("orvyne-beach", "recreational"),
    ("island-getaway", "recreational"),
    ("botanical-gardens", "recreational"),
    ("theme-parks", "recreational"),
    ("sports-complex", "recreational"),
    ("wellness-centre", "recreational"),
    ("orvyne-museum", "cultural"),
    ("art-galleries", "cultural"),
    ("historical-quarter", "cultural"),
    ("concert-venues", "cultural"),
    ("theatres", "cultural"),
    ("cultural-festivals", "cultural"),
]

_LANE_ANCHORS: list[dict[str, Any]] = [
    {"anchor_id": "lane:home-threshold", "label": "Home threshold", "x": 0.0, "z": 6.0},
    {"anchor_id": "lane:fountain", "label": "The Lane fountain", "x": 3.5, "z": -2.0},
    {"anchor_id": "lane:dance-circle", "label": "Dance circle", "x": -6.0, "z": -1.0},
    {"anchor_id": "lane:boutique-stage", "label": "Boutique stage", "x": 9.0, "z": 3.0},
    {"anchor_id": "lane:crossing", "label": "The crossing", "x": 0.0, "z": -12.0},
    {"anchor_id": "lane:bench", "label": "The long bench", "x": -12.0, "z": 4.0},
    {"anchor_id": "lane:galleria-door", "label": "Galleria doors", "x": -8.7, "z": -14.5},
    {"anchor_id": "lane:cafe", "label": "Lane cafe", "x": 6.0, "z": 8.0},
    {"anchor_id": "lane:photo-spot", "label": "Fountain photo spot", "x": 4.6, "z": -3.0},
    {"anchor_id": "lane:bus-stop", "label": "Bus stop", "x": 14.0, "z": -8.0},
    {"anchor_id": "lane:east-corner", "label": "East corner", "x": 24.0, "z": 0.0},
    {"anchor_id": "lane:west-corner", "label": "West corner", "x": -24.0, "z": 0.0},
]

ANCHORS: list[dict[str, Any]] = [
    {
        "anchor_id": spec["anchor_id"], "label": spec["label"], "x": spec["x"], "z": spec["z"],
        "district": "lane", "kind": "lane", "venue_id": None,
    }
    for spec in _LANE_ANCHORS
]
for _index, (_destination, _category) in enumerate(_DESTINATIONS):
    ANCHORS.append({
        "anchor_id": f"venue:{_destination}:stage",
        "label": f"{_destination.replace('-', ' ').title()} stage",
        "x": float((_index % 6) * 8 - 20),
        "z": float((_index // 6) * 10 - 30),
        "district": _category,
        "kind": "venue",
        "venue_id": _destination,
    })

ANCHOR_INDEX = {anchor["anchor_id"]: anchor for anchor in ANCHORS}

ACTIVITIES = (
    "linger", "dance", "fountain_photo", "outfit_swap", "boutique_stage",
    "high_five", "drive_past", "home_visit", "shared_activity", "inspect",
)

JEWELLERY_SLOTS = {"necklace", "ring", "earrings", "bracelet", "watch"}

MAX_KEYFRAMES = 16
MAX_ECHO_SECONDS = 8.0
MAX_PER_ANCHOR = 12
COOLDOWN_SECONDS = 30.0
WINDOW_SECONDS = 600.0
MAX_PER_WINDOW = 8
DEDUPE_SECONDS = 600.0


class EchoError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def _now_epoch() -> float:
    return time.time()


def anchor_payload() -> list[dict[str, Any]]:
    return [dict(anchor) for anchor in ANCHORS]


def _setting(db: Any, user_id: str) -> database.EchoSettings:
    row = db.query(database.EchoSettings).filter_by(user_id=user_id).first()
    if row is None:
        row = database.EchoSettings(user_id=user_id, enabled=True, home_enabled=False, reduced_motion=False)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def get_settings(db: Any, user_id: str) -> dict[str, Any]:
    row = _setting(db, user_id)
    return {
        "enabled": bool(row.enabled),
        "home_enabled": bool(row.home_enabled),
        "reduced_motion": bool(row.reduced_motion),
        "explanation": (
            "When on, places you linger keep an anonymous, time-stamped echo of your outfit and activity. "
            "No names or photos are stored. Turn off any time; 'Forget my echoes' deletes every one."
        ),
    }


def set_settings(db: Any, user_id: str, *, enabled: bool | None = None,
                 home_enabled: bool | None = None, reduced_motion: bool | None = None) -> dict[str, Any]:
    row = _setting(db, user_id)
    if enabled is not None:
        row.enabled = bool(enabled)
    if home_enabled is not None:
        row.home_enabled = bool(home_enabled)
    if reduced_motion is not None:
        row.reduced_motion = bool(reduced_motion)
    db.commit()
    db.refresh(row)
    return get_settings(db, user_id)


def _classify_hex(colour: Any) -> str:
    text = str(colour or "").strip()
    if text.startswith("#") and len(text) == 7:
        try:
            red, green, blue = (int(text[i:i + 2], 16) / 255.0 for i in (1, 3, 5))
        except ValueError:
            return "neutral"
        hue, lightness, saturation = colorsys.rgb_to_hls(red, green, blue)
        if lightness < 0.24:
            return "dark"
        if lightness > 0.82 and saturation < 0.35:
            return "pale"
        if saturation < 0.18:
            return "neutral"
        degrees = hue * 360
        if 20 <= degrees < 75:
            return "warm"
        if 75 <= degrees < 200:
            return "cool"
        if saturation > 0.55:
            return "bright"
        return "warm"
    return "neutral"


def _resolve_worn(db: Any, user_id: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """Resolve the canonical worn outfit into compact item-id records."""
    spec = appearance_service.resolve_appearance(db, user_id)
    outfit: list[dict[str, Any]] = []
    jewellery: list[dict[str, Any]] = []
    palette: list[str] = []
    for item in spec.get("items", []):
        item_id = str(item.get("item_id") or "").strip()
        if not item_id:
            continue
        record = {
            "item_id": item_id,
            "slot": str(item.get("slot") or ""),
            "name": str(item.get("name") or ""),
            "category": str(item.get("category") or ""),
            "color": str(item.get("color") or ""),
        }
        outfit.append(record)
        if record["slot"] in JEWELLERY_SLOTS:
            jewellery.append(record)
        colour = record["color"]
        if colour:
            palette.append(colour)
    avatar = spec.get("avatar") or {}
    for key in ("primary_color", "secondary_color"):
        if avatar.get(key):
            palette.append(str(avatar[key]))
    seen: set[str] = set()
    unique_palette = [c for c in palette if not (c in seen or seen.add(c))]
    return outfit[:10], jewellery[:8], unique_palette[:6]


def _normalise_keyframes(raw: Any) -> list[dict[str, float]]:
    if not isinstance(raw, list) or not raw:
        raise EchoError(422, "At least one pose keyframe is required")
    if len(raw) > MAX_KEYFRAMES:
        raw = raw[:MAX_KEYFRAMES]
    frames: list[dict[str, float]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise EchoError(422, "Pose keyframes must be objects")
        try:
            t = float(entry.get("t", 0))
            x = float(entry.get("x", 0))
            y = float(entry.get("y", 0))
            z = float(entry.get("z", 0))
            yaw = float(entry.get("yaw", 0))
        except (TypeError, ValueError) as __exc_1:
            raise EchoError(422, "Pose keyframes contain non-numeric values") from __exc_1
        if not all(map(lambda value: value == value and abs(value) < 1e6, (t, x, y, z, yaw))):
            raise EchoError(422, "Pose keyframes contain invalid numbers")
        if t < 0 or t > MAX_ECHO_SECONDS:
            raise EchoError(422, "An echo may be at most 8 seconds long")
        frames.append({
            "t": round(t, 3),
            "x": round(max(-2000.0, min(2000.0, x)), 3),
            "y": round(max(-50.0, min(200.0, y)), 3),
            "z": round(max(-2000.0, min(2000.0, z)), 3),
            "yaw": round(yaw, 4),
        })
    frames.sort(key=lambda frame: frame["t"])
    if frames[-1]["t"] > MAX_ECHO_SECONDS:
        raise EchoError(422, "An echo may be at most 8 seconds long")
    return frames


def _signature(anchor_id: str, activity_id: str, outfit: Iterable[dict[str, Any]]) -> str:
    material = json.dumps(
        [anchor_id, activity_id, sorted(str(item.get("item_id")) for item in outfit)],
        sort_keys=True,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]


def capture(
    db: Any,
    user_id: str,
    *,
    anchor_id: str,
    activity_id: str,
    pose_keyframes: Any,
) -> dict[str, Any]:
    anchor = ANCHOR_INDEX.get(str(anchor_id or "").strip())
    if anchor is None:
        raise EchoError(404, "Unknown echo anchor")
    activity = str(activity_id or "linger").strip()
    if activity not in ACTIVITIES:
        raise EchoError(422, "Unknown echo activity")
    settings = _setting(db, user_id)
    if not settings.enabled:
        raise EchoError(403, "Echoes are switched off for this account")
    if anchor["kind"] == "venue" and anchor.get("venue_id") in ("home",) and not settings.home_enabled:
        raise EchoError(403, "This home has not enabled echoes")

    frames = _normalise_keyframes(pose_keyframes)
    outfit, jewellery, palette = _resolve_worn(db, user_id)
    signature = _signature(anchor["anchor_id"], activity, outfit)
    now = _now_epoch()

    # Dedupe: the same look doing the same thing at the same place within the
    # dedupe window is the same moment, not a new echo.
    recent = (
        db.query(database.Echoes)
        .filter_by(owner_id=user_id, anchor_id=anchor["anchor_id"], signature=signature)
        .filter(database.Echoes.epoch >= now - DEDUPE_SECONDS)
        .order_by(database.Echoes.epoch.desc())
        .first()
    )
    if recent is not None:
        return {"echo": _echo_projection(recent, now, viewer_id=user_id), "deduplicated": True}

    # Rate limits: a per-anchor cooldown and a rolling per-player window.
    last_here = (
        db.query(database.Echoes)
        .filter_by(owner_id=user_id, anchor_id=anchor["anchor_id"])
        .order_by(database.Echoes.epoch.desc())
        .first()
    )
    if last_here is not None and now - float(last_here.epoch or 0) < COOLDOWN_SECONDS:
        raise EchoError(429, "You just left an echo here; give the Lane a moment")
    window_count = (
        db.query(database.Echoes)
        .filter(database.Echoes.owner_id == user_id)
        .filter(database.Echoes.epoch >= now - WINDOW_SECONDS)
        .count()
    )
    if window_count >= MAX_PER_WINDOW:
        raise EchoError(429, "Too many echoes too quickly; slow down")

    row = database.Echoes(
        echo_id=uuid.uuid4().hex,
        owner_id=user_id,
        anchor_id=anchor["anchor_id"],
        district=anchor["district"],
        activity_id=activity,
        pose_keyframes=frames,
        outfit=outfit,
        jewellery=jewellery,
        palette=palette,
        signature=signature,
        epoch=now,
    )
    db.add(row)
    db.flush()

    # Ring-buffer retention: keep the newest MAX_PER_ANCHOR echoes per anchor.
    stale = (
        db.query(database.Echoes)
        .filter_by(anchor_id=anchor["anchor_id"])
        .order_by(database.Echoes.epoch.desc())
        .offset(MAX_PER_ANCHOR)
        .all()
    )
    for old in stale:
        db.query(database.EchoInspections).filter_by(echo_id=old.echo_id).delete()
        db.delete(old)
    db.commit()
    db.refresh(row)
    return {"echo": _echo_projection(row, now, viewer_id=user_id), "deduplicated": False}


def _age_label(seconds: float) -> str:
    seconds = max(0.0, seconds)
    if seconds < 60:
        return "just now"
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{minutes} minute{'s' if minutes != 1 else ''} ago"
    hours = int(minutes // 60)
    if hours < 24:
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    days = int(hours // 24)
    return f"{days} day{'s' if days != 1 else ''} ago"


def _echo_projection(row: database.Echoes, now: float, *, viewer_id: str) -> dict[str, Any]:
    """The anonymised wire shape. Never includes the owner's identity."""
    age = now - float(row.epoch or 0)
    return {
        "echo_id": row.echo_id,
        "anchor_id": row.anchor_id,
        "district": row.district,
        "activity_id": row.activity_id,
        "pose_keyframes": row.pose_keyframes or [],
        "outfit": row.outfit or [],
        "jewellery": row.jewellery or [],
        "palette": row.palette or [],
        "age_seconds": max(0.0, age),
        "age_label": _age_label(age),
        "owner_label": "A resident",
        "mine": str(row.owner_id) == str(viewer_id),
    }


def _hidden_owner_ids(db: Any, viewer_id: str) -> set[str]:
    """Owners the viewer has blocked/muted, or who blocked the viewer."""
    hidden: set[str] = set()
    for row in db.query(database.UserBlock).filter(
        (database.UserBlock.blocker_id == viewer_id) | (database.UserBlock.blocked_id == viewer_id)
    ).all():
        hidden.add(str(row.blocker_id))
        hidden.add(str(row.blocked_id))
    for row in db.query(database.UserMute).filter_by(muter_id=viewer_id).all():
        hidden.add(str(row.muted_id))
    hidden.discard(str(viewer_id))
    return hidden


def _consenting_owner_ids(db: Any, owner_ids: set[str]) -> set[str]:
    if not owner_ids:
        return set()
    rows = db.query(database.EchoSettings).filter(database.EchoSettings.user_id.in_(owner_ids)).all()
    disabled = {str(row.user_id) for row in rows if not row.enabled}
    return owner_ids - disabled


def list_echoes(
    db: Any,
    viewer_id: str,
    *,
    anchor_id: str | None = None,
    district: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    query = db.query(database.Echoes)
    if anchor_id:
        query = query.filter_by(anchor_id=anchor_id)
    if district:
        query = query.filter_by(district=district)
    query = query.filter(database.Echoes.reported.is_(False))
    limit = max(1, min(int(limit or 20), 50))
    rows = query.order_by(database.Echoes.epoch.desc()).limit(limit * 3).all()
    hidden = _hidden_owner_ids(db, viewer_id)
    owner_ids = {str(row.owner_id) for row in rows} - hidden
    consenting = _consenting_owner_ids(db, owner_ids)
    now = _now_epoch()
    echoes = [
        _echo_projection(row, now, viewer_id=viewer_id)
        for row in rows
        if str(row.owner_id) in consenting
    ][:limit]
    return {"echoes": echoes, "count": len(echoes), "anchors": anchor_payload()}


def _shop_for(db: Any, item_id: str, record: dict[str, Any]) -> dict[str, Any] | None:
    raw = str(item_id or "")
    product_id = raw[5:] if raw.startswith("mall:") else raw
    product = mall.PRODUCTS.get(product_id)
    if product:
        return {
            "kind": "mall",
            "product_id": product_id,
            "name": product.get("name") or record.get("name") or "",
            "price": int(product.get("price") or 0),
            "currency": "ORV",
            "location": str(product.get("destination") or "mall"),
        }
    if raw.startswith("thrift:"):
        return {"kind": "thrift", "product_id": raw, "name": record.get("name") or "", "price": None,
                "currency": "ORV", "location": "thrift"}
    return None


def _inspection_payload(db: Any, echo: database.Echoes, viewer_id: str) -> dict[str, Any]:
    try:
        owner_settings = _setting(db, echo.owner_id)
        owner_consents = bool(owner_settings.enabled)
    except Exception:
        logger.warning("unexpected error in %s", "_inspection_payload", exc_info=True)
        owner_consents = True
    now = _now_epoch()
    payload = _echo_projection(echo, now, viewer_id=viewer_id)
    try_on: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    for record in (echo.outfit or []):
        item_id = str(record.get("item_id") or "")
        if not item_id:
            continue
        owned = inventory_service.owns(db, viewer_id, item_id)
        entry = {**record, "owned": owned}
        if owned:
            try_on.append(entry)
        else:
            shop = _shop_for(db, item_id, record)
            if shop:
                entry["shop"] = shop
            missing.append(entry)
    payload["try_on"] = try_on
    payload["missing"] = missing
    payload["owner_consents"] = owner_consents
    return payload


def inspect(db: Any, viewer_id: str, echo_id: str) -> dict[str, Any]:
    echo = db.query(database.Echoes).filter_by(echo_id=str(echo_id or "").strip()).first()
    if echo is None:
        raise EchoError(404, "Echo not found")
    if str(echo.owner_id) in _hidden_owner_ids(db, viewer_id):
        raise EchoError(404, "Echo not found")
    if echo.reported and str(echo.owner_id) != str(viewer_id):
        raise EchoError(404, "Echo not found")

    now = _now_epoch()
    row = db.query(database.EchoInspections).filter_by(
        echo_id=echo.echo_id, inspector_id=viewer_id
    ).first()
    inspired = False
    if row is None:
        row = database.EchoInspections(
            echo_id=echo.echo_id, inspector_id=viewer_id, owner_id=echo.owner_id, saved=False,
        )
        db.add(row)
        db.flush()
        if str(echo.owner_id) != str(viewer_id):
            _reward_owner(db, echo)
            inspired = True
        db.commit()
        db.refresh(row)
    payload = _inspection_payload(db, echo, viewer_id)
    payload["saved_to_inspiration"] = bool(row.saved)
    payload["inspired_owner"] = inspired
    payload["age_seconds"] = max(0.0, now - float(echo.epoch or 0))
    return payload


_INSPIRATION_ITEM = {
    "item_id": "cosmetic:echo-inspiration",
    "kind": "cosmetic",
    "name": "Echo Inspiration",
    "appearance": {"badge": "echo_inspiration"},
}


def _reward_owner(db: Any, echo: database.Echoes) -> bool:
    """Grant the owner one cosmetic per echo the first time someone is inspired."""
    existing = db.query(database.EchoInspirationRewards).filter_by(
        echo_id=echo.echo_id, owner_id=echo.owner_id
    ).first()
    if existing is not None:
        return False
    db.add(database.EchoInspirationRewards(
        echo_id=echo.echo_id, owner_id=echo.owner_id,
        granted_item_id=_INSPIRATION_ITEM["item_id"],
    ))
    inventory_service.grant(
        db, echo.owner_id,
        item_id=_INSPIRATION_ITEM["item_id"],
        source="echo",
        kind="cosmetic",
        name=_INSPIRATION_ITEM["name"],
        appearance=_INSPIRATION_ITEM["appearance"],
        details={"reason": "Your echo inspired another resident"},
        transaction_id=f"echo-reward:{echo.echo_id}",
        commit=False,
    )
    db.add(database.Notification(
        user_id=echo.owner_id,
        kind="echo_inspired",
        title="Your echo inspired someone",
        body="Another resident inspected the moment you left on the Lane and took something from it.",
        payload={"echo_id": echo.echo_id, "anchor_id": echo.anchor_id},
    ))
    return True


def save_inspiration(db: Any, viewer_id: str, echo_id: str, saved: bool = True) -> dict[str, Any]:
    row = db.query(database.EchoInspections).filter_by(
        echo_id=str(echo_id or "").strip(), inspector_id=viewer_id
    ).first()
    if row is None:
        raise EchoError(404, "Inspect this echo before saving it")
    row.saved = bool(saved)
    db.commit()
    return {"echo_id": row.echo_id, "saved_to_inspiration": bool(row.saved)}


def forget(db: Any, user_id: str) -> dict[str, Any]:
    rows = db.query(database.Echoes).filter_by(owner_id=user_id).all()
    count = len(rows)
    echo_ids = [row.echo_id for row in rows]
    if echo_ids:
        db.query(database.EchoInspections).filter(database.EchoInspections.echo_id.in_(echo_ids)).delete(synchronize_session=False)
    db.query(database.Echoes).filter_by(owner_id=user_id).delete(synchronize_session=False)
    db.commit()
    return {"forgotten": count, "enabled": bool(_setting(db, user_id).enabled)}


def report(db: Any, viewer_id: str, echo_id: str, reason: str = "inappropriate") -> dict[str, Any]:
    echo = db.query(database.Echoes).filter_by(echo_id=str(echo_id or "").strip()).first()
    if echo is None:
        raise EchoError(404, "Echo not found")
    echo.reported = True
    db.add(database.UserReport(
        report_id=uuid.uuid4().hex,
        reporter_id=viewer_id,
        target_user_id=str(echo.owner_id),
        category="echo",
        reason=str(reason or "inappropriate")[:240],
        context={"echo_id": echo.echo_id, "anchor_id": echo.anchor_id},
    ))
    db.commit()
    return {"reported": True, "echo_id": echo.echo_id}


# ── Trend engine ─────────────────────────────────────────────────────────────

_MOODS = {
    "warm": "golden-hour warmth",
    "cool": "calm coastal greens",
    "dark": "after-dark sleekness",
    "pale": "soft pale layering",
    "bright": "bold colour play",
    "neutral": "quiet neutral tailoring",
}

DISTRICTS = ("lane", "residential", "commercial", "recreational", "cultural")


def _district_vector(rows: list[database.Echoes]) -> dict[str, Any]:
    palette: dict[str, int] = {}
    slots: dict[str, int] = {}
    items: dict[str, int] = {}
    jewellery = 0
    dresses = 0
    separates = 0
    for row in rows:
        for colour in (row.palette or []):
            family = _classify_hex(colour)
            palette[family] = palette.get(family, 0) + 1
        for item in (row.outfit or []):
            slot = str(item.get("slot") or "unknown")
            slots[slot] = slots.get(slot, 0) + 1
            item_id = str(item.get("item_id") or "")
            if item_id:
                items[item_id] = items.get(item_id, 0) + 1
        if row.jewellery:
            jewellery += 1
        if any(str(item.get("slot")) == "dress" for item in (row.outfit or [])):
            dresses += 1
        else:
            separates += 1
    top_palette = sorted(palette.items(), key=lambda kv: (-kv[1], kv[0]))
    top_slots = sorted(slots.items(), key=lambda kv: (-kv[1], kv[0]))
    top_items = sorted(items.items(), key=lambda kv: (-kv[1], kv[0]))
    family = top_palette[0][0] if top_palette else "neutral"
    silhouette = "dresses" if dresses > separates else "separates"
    return {
        "palette": [{"family": family, "count": count} for family, count in top_palette[:4]],
        "silhouette": silhouette,
        "categories": [{"slot": slot, "count": count} for slot, count in top_slots[:6]],
        "jewellery_share": round(jewellery / len(rows), 3) if rows else 0.0,
        "trending_items": [{"item_id": item, "count": count} for item, count in top_items[:5]],
        "mood": _MOODS.get(family, _MOODS["neutral"]),
        "sample_size": len(rows),
    }


def district_trends(db: Any, *, day_index: int = 0, per_district: int = 200) -> dict[str, Any]:
    """Deterministic style vector per district from the echoes people left."""
    result: dict[str, Any] = {}
    for district in DISTRICTS:
        rows = (
            db.query(database.Echoes)
            .filter_by(district=district)
            .filter(database.Echoes.reported.is_(False))
            .order_by(database.Echoes.epoch.desc())
            .limit(max(1, min(int(per_district or 200), 500)))
            .all()
        )
        result[district] = _district_vector(rows)
    top = max(DISTRICTS, key=lambda d: (result[d]["sample_size"], d))
    return {
        "day_index": int(day_index or 0),
        "districts": result,
        "lane_mood": result["lane"]["mood"],
        "most_active_district": top,
        "source": "server-computed from anonymised echoes on the game clock",
    }


def nearby(db: Any, viewer_id: str, *, x: float, z: float, radius: float = 30.0) -> dict[str, Any]:
    """Echoes near a world position, for Luna's "look over there" nudge."""
    radius = max(1.0, min(float(radius or 30.0), 120.0))
    hidden = _hidden_owner_ids(db, viewer_id)
    rows = db.query(database.Echoes).filter(database.Echoes.reported.is_(False)).all()
    now = _now_epoch()
    found: list[dict[str, Any]] = []
    for row in rows:
        anchor = ANCHOR_INDEX.get(row.anchor_id)
        if anchor is None or str(row.owner_id) in hidden:
            continue
        distance = ((float(anchor["x"]) - float(x)) ** 2 + (float(anchor["z"]) - float(z)) ** 2) ** 0.5
        if distance <= radius:
            found.append({**_echo_projection(row, now, viewer_id=viewer_id), "distance": round(distance, 2)})
    found.sort(key=lambda entry: entry["distance"])
    return {"echoes": found[:12], "count": len(found), "radius": radius}


def inspirations(db: Any, user_id: str, limit: int = 20) -> dict[str, Any]:
    """Real, distinct-account inspirations of this player's echoes (Book of Fate)."""
    limit = max(1, min(int(limit or 20), 50))
    rows = (
        db.query(database.EchoInspirationRewards)
        .filter_by(owner_id=user_id)
        .order_by(database.EchoInspirationRewards.created_at.desc())
        .limit(limit)
        .all()
    )
    now = _now_epoch()
    entries = []
    for row in rows:
        echo = db.query(database.Echoes).filter_by(echo_id=row.echo_id).first()
        entries.append({
            "echo_id": row.echo_id,
            "anchor_id": echo.anchor_id if echo else None,
            "district": echo.district if echo else None,
            "activity_id": echo.activity_id if echo else None,
            "age_label": _age_label(now - float(echo.epoch or 0)) if echo else "a while ago",
        })
    return {"count": len(entries), "entries": entries}
