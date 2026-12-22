"""NPC fashion profiles, daily looks and community reactions."""
from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple

from sqlalchemy.orm import Session

from ... import database
from ..common import (
    STYLE_AESTHETICS,
    FashionSystemError,
    clamp,
    clean_text,
    enum_value,
    normalise_items,
    utcnow,
)
from ..industry import CATALOGUE_SEED
from ..wardrobe import colour_harmony, rate_outfit
from .support import _day, _digest, _iso

NPC_FASHION_ROLES: Tuple[str, ...] = (
    "designer", "model", "stylist", "photographer", "boutique_owner",
    "journalist", "critic", "influencer", "student", "buyer", "customer",
)


NPC_PALETTES: Tuple[Tuple[str, ...], ...] = (
    ("#2b2b2b", "#f2ead8", "#7a1f2b"),
    ("#101010", "#c8b28a", "#ffffff"),
    ("#3a3f4a", "#d9c7b8", "#8b6f5a"),
    ("#7d8c6b", "#f5e6d3", "#4b2e2e"),
    ("#5b7fa3", "#ffffff", "#1f1a17"),
    ("#b08d57", "#111111", "#f7f1e3"),
)


def _npc_payload(row: database.NpcFashionProfile) -> Dict[str, Any]:
    return {
        "npc_id": row.npc_id, "style_identity": row.style_identity,
        "preferences": dict(row.preferences or {}),
        "wardrobe": list(row.wardrobe or []),
        "budget": int(row.budget or 0), "role": row.role,
        "brand_affinity": dict(row.brand_affinity or {}),
        "trend_stance": dict(row.trend_stance or {}),
        "relationships": dict(row.relationships or {}),
        "last_outfit": dict(row.last_outfit or {}),
        "history": list(row.history or [])[-10:],
    }


def ensure_npc_profile(db: Session, npc_id: str, seed: int = 0) -> database.NpcFashionProfile:
    key = clean_text(npc_id, 80)
    if not key:
        raise FashionSystemError(422, "An NPC id is required.")
    row = db.query(database.NpcFashionProfile).filter_by(npc_id=key).first()
    if row is not None:
        return row
    digest = _digest(f"{key}:{seed}")
    aesthetic = STYLE_AESTHETICS[digest % len(STYLE_AESTHETICS)]
    palette = list(NPC_PALETTES[(digest >> 8) % len(NPC_PALETTES)])
    role = NPC_FASHION_ROLES[(digest >> 16) % len(NPC_FASHION_ROLES)]
    by_category: Dict[str, Dict[str, Any]] = {}
    for offset, entry in enumerate(CATALOGUE_SEED):
        category = entry["category"]
        if category in by_category:
            continue
        if (digest >> (offset % 24)) % 3 != 0:
            continue
        by_category[category] = {
            "item_id": entry["item_id"], "name": entry["name"],
            "category": category, "color": (entry.get("colors") or [""])[0],
            "occasion": entry.get("occasion", "everyday"),
        }
    wardrobe = list(by_category.values())
    if not wardrobe:
        first = CATALOGUE_SEED[digest % len(CATALOGUE_SEED)]
        wardrobe = [{"item_id": first["item_id"], "name": first["name"], "category": first["category"], "color": "", "occasion": "everyday"}]
    row = database.NpcFashionProfile(
        npc_id=key,
        style_identity=aesthetic,
        preferences={
            "colours": palette,
            "categories": sorted({entry["category"] for entry in wardrobe}),
            "occasions": ["everyday", "work"],
            "aesthetic": aesthetic,
        },
        wardrobe=wardrobe,
        budget=300 + ((digest >> 24) % 700),
        role=role,
        trend_stance={"adoption": round(0.35 + ((digest >> 32) % 50) / 100.0, 2), "scepticism": round(((digest >> 36) % 60) / 100.0, 2)},
        relationships={},
        history=[{"at": _iso(utcnow()), "event": "created", "style_identity": aesthetic, "role": role}],
    )
    db.add(row)
    db.flush()
    return row


def get_npc_fashion(db: Session, npc_id: str) -> Dict[str, Any]:
    row = ensure_npc_profile(db, npc_id)
    db.commit()
    return _npc_payload(row)


def npc_fashion_day(db: Session, npc_id: str, *, day: Any = 0, weather: Any = "clear") -> Dict[str, Any]:
    """One deterministic day of an NPC's fashion life: dress, shop, trend-follow.

    Calling it again for the same day replays the stored result instead of
    spending the NPC's budget twice or double-counting trend adoption.
    """
    row = ensure_npc_profile(db, npc_id)
    today = _day(day)
    last = dict(row.last_outfit or {})
    if last.get("day") == today and last.get("resolved"):
        return {"npc": _npc_payload(row), "outfit": last, "bought": last.get("bought"), "replayed": True}
    digest = _digest(f"{row.npc_id}:{today}")
    weekday = today % 7
    occasion = "work" if weekday < 5 and row.role not in ("customer", "student") else (
        "evening" if weekday in (4, 5) else "everyday"
    )
    wardrobe = list(row.wardrobe or [])
    picked: List[Dict[str, Any]] = []
    wanted = ("dress",) if occasion == "evening" else ("top", "bottom")
    for category in wanted:
        candidates = [entry for entry in wardrobe if entry.get("category") == category]
        if candidates:
            picked.append(candidates[digest % len(candidates)])
    for category in ("footwear", "outerwear", "jewellery", "bag"):
        candidates = [entry for entry in wardrobe if entry.get("category") == category]
        if candidates and (digest >> len(picked)) % 2 == 0:
            picked.append(candidates[(digest >> 3) % len(candidates)])
    if not picked:
        picked = wardrobe[:2]

    bought = None
    if int(row.budget or 0) >= 100 and today % 3 == 0:
        affordable = [
            entry for entry in CATALOGUE_SEED
            if int(entry.get("price", 0)) <= int(row.budget or 0)
            and (entry.get("occasion") in (occasion, "everyday"))
        ]
        if affordable:
            choice = affordable[digest % len(affordable)]
            bought = {
                "item_id": choice["item_id"], "name": choice["name"],
                "category": choice["category"], "price": int(choice.get("price", 0)),
            }
            row.budget = int(row.budget or 0) - bought["price"]
            wardrobe.append({
                "item_id": choice["item_id"], "name": choice["name"],
                "category": choice["category"], "color": (choice.get("colors") or [""])[0],
                "occasion": choice.get("occasion", "everyday"),
            })
            row.wardrobe = wardrobe

    trend_name = ""
    trends = db.query(database.FashionTrend).order_by(database.FashionTrend.influence.desc()).limit(5).all()
    if trends:
        trend = trends[digest % len(trends)]
        stance = dict(row.trend_stance or {})
        adoption = float(stance.get("adoption", 0.5))
        if float(trend.influence or 0) * adoption >= 0.15:
            trend_name = trend.name
            stance["adoption"] = round(clamp(adoption + 0.01), 3)
            stance["last_trend"] = trend.name
            row.trend_stance = stance
            # NPCs are trend participants too: their adoption nudges the trend.
            trend.influence = round(clamp(float(trend.influence or 0) + 0.005), 3)
            trend_history = list(trend.history or [])
            trend_history.append({
                "week": int(trend.week_index or 0), "by": row.npc_id,
                "npc_adoption": stance["adoption"], "influence": float(trend.influence),
            })
            trend.history = trend_history[-100:]

    outfit = {
        "day": today, "occasion": occasion, "weather": clean_text(weather, 24) or "clear",
        "items": picked, "trend": trend_name, "bought": bought, "resolved": True,
    }
    row.last_outfit = outfit
    history = list(row.history or [])
    history.append({"at": _iso(utcnow()), "day": today, "event": "dressed", "occasion": occasion, "bought": bought["item_id"] if bought else None, "trend": trend_name})
    row.history = history[-60:]
    db.commit()
    return {"npc": _npc_payload(row), "outfit": outfit, "bought": bought}


def npc_react_to_outfit(db: Session, npc_id: str, items: Any) -> Dict[str, Any]:
    row = ensure_npc_profile(db, npc_id)
    rating = rate_outfit(items)
    preferences = dict(row.preferences or {})
    palette = [colour for colour in preferences.get("colours", []) if isinstance(colour, str)]
    outfit_colours = [str(item["color"]) for item in normalise_items(items) if item.get("color")]
    if palette and outfit_colours:
        harmony, _ = colour_harmony(outfit_colours + palette)
    else:
        harmony = 0.5
    affinity = clamp(rating["total"] * 0.65 + harmony * 0.35)
    if affinity >= 0.8:
        reaction = "loves it"
    elif affinity >= 0.6:
        reaction = "likes it"
    elif affinity >= 0.4:
        reaction = "is unsure"
    else:
        reaction = "would restyle it"
    return {
        "npc_id": row.npc_id, "style_identity": row.style_identity,
        "affinity": round(affinity, 3), "reaction": reaction,
        "quote": f"As a {row.style_identity} {row.role}, I {reaction}.",
        "rating": rating,
        "criteria": rating["dimensions"],
    }


def npc_recommend_designer(db: Session, npc_id: str, designers: Sequence[str]) -> Dict[str, Any]:
    row = ensure_npc_profile(db, npc_id)
    options = [clean_text(entry, 64) for entry in designers if clean_text(entry, 64)]
    if not options:
        raise FashionSystemError(422, "No designers to choose from.")
    digest = _digest(f"{row.npc_id}:{row.style_identity}")
    choice = options[digest % len(options)]
    affinity = dict(row.brand_affinity or {})
    affinity[choice] = round(clamp(float(affinity.get(choice, 0)) + 0.1), 3)
    row.brand_affinity = affinity
    db.commit()
    return {"npc_id": row.npc_id, "designer_id": choice, "reason": f"Matches the {row.style_identity} taste."}


def npc_community_snapshot(db: Session) -> Dict[str, Any]:
    rows = db.query(database.NpcFashionProfile).all()
    roles: Dict[str, int] = {}
    aesthetics: Dict[str, int] = {}
    for row in rows:
        roles[row.role] = roles.get(row.role, 0) + 1
        aesthetics[row.style_identity] = aesthetics.get(row.style_identity, 0) + 1
    return {
        "npcs": len(rows),
        "roles": roles,
        "aesthetics": aesthetics,
        "average_budget": round(sum(int(row.budget or 0) for row in rows) / len(rows), 1) if rows else 0,
        "relationships": sum(len(row.relationships or {}) for row in rows),
    }


def npc_relationship(db: Session, npc_id: str, other_npc_id: str, kind: str = "friend") -> Dict[str, Any]:
    row = ensure_npc_profile(db, npc_id)
    other = ensure_npc_profile(db, other_npc_id)
    relations = dict(row.relationships or {})
    relations[other.npc_id] = {
        "kind": enum_value(kind, ("friend", "rival", "mentor", "collaborator", "romantic"), "kind", "friend"),
        "since": relations.get(other.npc_id, {}).get("since", _iso(utcnow())),
    }
    row.relationships = relations
    reverse = dict(other.relationships or {})
    reverse[row.npc_id] = {"kind": relations[other.npc_id]["kind"], "since": relations[other.npc_id]["since"]}
    other.relationships = reverse
    db.commit()
    return {"npc_id": row.npc_id, "relationships": relations}
