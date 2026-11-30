"""Server-authoritative Room Harmony scoring and tier unlock logic."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from . import database, progression_service

FUNCTION_ALIASES: dict[str, str] = {
    "fitting_room": "fitting-room",
    "jewelery_studio": "jewellery studio",
    "jewellery_studio": "jewellery studio",
    "living_room": "living",
    "dining_room": "dining",
}

DECOR_TYPES = frozenset({
    "rug",
    "plant",
    "atrium planter",
    "painting",
    "framed memory",
    "outfit mannequin",
    "atelier pedestal",
})

TIER_XP = {1: 10, 2: 20, 3: 35}
TIER_LABELS = {0: "Unstyled", 1: "Cozy", 2: "Harmonious", 3: "Signature Suite"}


def normalize_room_function(value: str | None) -> str:
    clean = (value or "").strip().lower()
    if not clean:
        return "other"
    return FUNCTION_ALIASES.get(clean, clean)


def tier_for_score(score: int) -> int:
    if score >= 85:
        return 3
    if score >= 60:
        return 2
    if score >= 30:
        return 1
    return 0


def _suite_name(fn: str, types: set[str]) -> str | None:
    if fn == "wardrobe" and {"wardrobe", "outfit mannequin", "rug", "lamp"}.issubset(types):
        return "Dressing Suite"
    if fn == "jewellery studio" and {"display case", "atelier pedestal", "lamp", "framed memory"}.issubset(types):
        return "Atelier Showcase"
    if fn == "living" and {"sofa", "coffee table", "rug", "lamp"}.issubset(types) and bool(types & {"plant", "atrium planter"}):
        return "Cozy Lounge"
    if {"atrium planter", "plant", "lamp"}.issubset(types):
        return "Botanical Sanctuary"
    return None


def _station_score(fn: str, types: set[str]) -> int:
    if fn == "wardrobe":
        return (15 if "wardrobe" in types else 0) + (10 if "outfit mannequin" in types else 0)
    if fn == "fitting-room":
        return (15 if "fitting-room" in types else 0) + (10 if bool(types & {"lamp", "vanity"}) else 0)
    if fn == "jewellery studio":
        return (15 if "display case" in types else 0) + (10 if "atelier pedestal" in types else 0)
    if fn in ("studio", "office"):
        return (15 if bool(types & {"workbench", "decorative workshop"}) else 0) + (10 if bool(types & {"table", "lamp"}) else 0)
    expected: dict[str, set[str]] = {
        "living": {"sofa"},
        "bedroom": {"bed"},
        "dining": {"table"},
        "kitchen": {"counter"},
        "bathroom": {"vanity"},
        "storage": {"workbench", "decorative workshop"},
    }
    req = expected.get(fn)
    if req and bool(types & req):
        return 25
    return 10 if types else 0


def evaluate_room_harmony(
    room_function: str,
    furniture_types: list[str],
) -> dict[str, Any]:
    fn = normalize_room_function(room_function)
    types = {t.strip().lower() for t in furniture_types if t}

    function_fit = 15 if fn not in ("", "other", "unassigned") else 0
    stations = _station_score(fn, types)

    lamp_count = sum(1 for t in furniture_types if t.strip().lower() == "lamp")
    has_atrium = "atrium planter" in types
    lighting = (10 if lamp_count >= 1 else 0) + (5 if lamp_count >= 2 or has_atrium else 0)

    distinct_decor = len(types & DECOR_TYPES)
    decor = min(25, distinct_decor * 5 + (5 if has_atrium else 0))

    suite = _suite_name(fn, types)
    signature_bonus = 20 if suite is not None else 0

    score = min(100, function_fit + stations + lighting + decor + signature_bonus)
    tier = tier_for_score(score)
    return {
        "room_function": fn,
        "score": score,
        "tier": tier,
        "tier_label": TIER_LABELS[tier],
        "suite_name": suite,
        "breakdown": {
            "function_fit": function_fit,
            "stations": stations,
            "lighting": lighting,
            "decor": decor,
            "signature_bonus": signature_bonus,
        },
    }


def _furniture_by_room(db: Session, user_id: str) -> dict[str, list[str]]:
    rows = db.query(database.FurnitureSaves).filter_by(user_id=user_id).all()
    grouped: dict[str, list[str]] = {}
    for row in rows:
        rid = str(row.room_id or "free")
        if rid == "free":
            continue
        grouped.setdefault(rid, []).append(str(row.furniture_type or ""))
    return grouped


def recompute_room(
    db: Session,
    user_id: str,
    room_id: str,
    room_function_hint: str | None = None,
) -> dict[str, Any]:
    rid = room_id.strip()
    if not rid or rid == "free":
        return {"room_id": rid, "score": 0, "tier": 0, "tier_label": TIER_LABELS[0]}

    meta = db.query(database.IntegrationMetadata).filter_by(user_id=user_id).first()
    assignments = dict(meta.room_assignments or {}) if meta else {}
    raw_fn = assignments.get(rid) or room_function_hint or "other"
    by_room = _furniture_by_room(db, user_id)
    result = evaluate_room_harmony(str(raw_fn), by_room.get(rid, []))

    row = db.query(database.RoomHarmonyState).filter_by(user_id=user_id, room_id=rid).first()
    if row is None:
        row = database.RoomHarmonyState(user_id=user_id, room_id=rid)
        db.add(row)
    row.room_function = result["room_function"]
    row.score = result["score"]
    row.tier = result["tier"]
    row.breakdown = result["breakdown"]
    db.flush()

    for t in range(1, result["tier"] + 1):
        progression_service.emit_world_event(
            db,
            user_id,
            "room_harmony_tier",
            detail={"room_id": rid, "tier": t, "suite_name": result["suite_name"]},
            dedupe_key=f"room_harmony_tier:{rid}:{t}",
            xp_override=TIER_XP[t],
        )

    if result["tier"] >= 3:
        if result["room_function"] == "jewellery studio":
            progression_service.grant_rewards(db, user_id, blueprints=["atelier-pedestal"])
        elif result["room_function"] == "wardrobe":
            progression_service.grant_rewards(db, user_id, blueprints=["outfit-mannequin"])

    return {"room_id": rid, **result}


def recompute_all_rooms(
    db: Session,
    user_id: str,
    rooms: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    meta = db.query(database.IntegrationMetadata).filter_by(user_id=user_id).first()
    assignments = dict(meta.room_assignments or {}) if meta else {}
    by_room = _furniture_by_room(db, user_id)

    hints: dict[str, str] = {}
    for entry in rooms or []:
        if isinstance(entry, dict) and entry.get("room_id"):
            hints[str(entry["room_id"])] = str(entry.get("room_function") or "")

    room_ids = sorted(set(assignments.keys()) | set(by_room.keys()) | set(hints.keys()))
    computed = [
        recompute_room(db, user_id, rid, hints.get(rid))
        for rid in room_ids
        if rid and rid != "free"
    ]
    db.commit()
    avg = round(sum(r["score"] for r in computed) / len(computed)) if computed else 0
    return {"success": True, "rooms": computed, "home_harmony_avg": avg}


def harmony_summary(db: Session, user_id: str) -> dict[str, Any]:
    rows = db.query(database.RoomHarmonyState).filter_by(user_id=user_id).all()
    items = [
        {
            "room_id": row.room_id,
            "room_function": row.room_function,
            "score": int(row.score or 0),
            "tier": int(row.tier or 0),
            "tier_label": TIER_LABELS.get(int(row.tier or 0), "Unstyled"),
            "breakdown": dict(row.breakdown or {}),
        }
        for row in rows
    ]
    avg = round(sum(item["score"] for item in items) / len(items)) if items else 0
    return {"success": True, "rooms": items, "home_harmony_avg": avg}
