"""Agent 2 (A3): NPC depth — personas, archetypes, schedules, memory.

Every Lane/venue NPC has deterministic traits, goals, needs/mood, a daily
schedule on the server game clock, a per-player memory (outfits seen, gifts,
conversations) and relationships to other NPCs. Behaviour evolves with
repeated interaction, weather and world signals; dialogue is composed from
that real state by a deterministic local path (no LLM required, and the
response always says ``llm_used: false`` honestly).

The roster reuses the 16 existing Lane inhabitants (same ids as
``npcSchedule.ts``) plus 8 venue personas = 24 personas, split evenly across
the three archetypes: shopkeeper, shopper, socialiser.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional

from . import database
from .world_signals import get_world_signals

ARCHETYPES = ("shopkeeper", "shopper", "socialiser")

# id, name, archetype, role, home place
_ROSTER = [
    ("ines", "Ines", "shopkeeper", "Lane Boutique shopkeeper", "boutique"),
    ("mara", "Mara", "socialiser", "Cafe keeper", "cafe"),
    ("theo", "Theo", "shopper", "Reader & record collector", "plaza"),
    ("jun", "Jun", "socialiser", "Early runner", "park"),
    ("suki", "Suki", "shopper", "Student stylist", "market"),
    ("petra", "Petra", "shopkeeper", "Shop keeper & window stylist", "boutique"),
    ("omar", "Omar", "socialiser", "Lane gardener", "garden"),
    ("bea", "Bea", "shopkeeper", "Café keeper & baker", "cafe"),
    ("otto", "Otto", "shopkeeper", "Market vendor & delivery rider", "market"),
    ("rhea", "Rhea", "socialiser", "Florist neighbour", "garden"),
    ("lumi", "Lumi", "shopper", "Boutique assistant", "boutique"),
    ("orin", "Orin", "socialiser", "Night watch of the Lane", "plaza"),
    ("mia", "Mia", "shopper", "Jewellery apprentice & boutique regular", "boutique"),
    ("sora", "Sora", "shopper", "Studio 12 tutor & maker", "studio"),
    ("noor", "Noor", "socialiser", "Reader & evening host", "plaza"),
    ("juno", "Juno", "shopper", "Maker & small-batch designer", "studio"),
    ("cafe-keeper-ana", "Ana", "shopkeeper", "Cafe regular & counter keeper", "cafe"),
    ("market-vesa", "Vesa", "shopkeeper", "Market stall vendor", "market"),
    ("atelier-ivo", "Ivo", "shopkeeper", "Atelier fitter", "studio"),
    ("plaza-nyx", "Nyx", "socialiser", "Plaza busker", "plaza"),
    ("garden-remy", "Remy", "shopper", "Garden volunteer", "garden"),
    ("boutique-sana", "Sana", "socialiser", "Boutique stylist", "boutique"),
    ("venue-tomas", "Tomas", "shopper", "Venue regular", "plaza"),
    ("market-lena", "Lena", "shopkeeper", "Market stall keeper", "market"),
]


def _schedule_variance(archetype: str, hour: float, event: Optional[str] = None) -> Optional[float]:
    """Return an optional hour-shift for the given archetype at the given hour,
    driven by an optional event (e.g. "delivery", "restock_early", "customer_arrival").
    A positive value shifts the schedule later; negative shifts it earlier.
    Returns None when no shift applies.
    """
    # ------------------------------------------------------------------
    # Shopkeeper: event-driven shifts
    # ------------------------------------------------------------------
    if archetype == "shopkeeper":
        if event == "delivery":
            # early restock shift: move restock from 18 → 16
            return -2.0
        if event == "delivery_late":
            # delayed restock shift: move restock from 18 → 20
            return 2.0
        # customer arrival can shift serve_customers earlier/later
        if event == "customer_arrival":
            h = max(0.0, min(23.99, float(hour)))
            if 9 <= h < 12:
                return -1.0  # serve customers early
            if 14 <= h < 17:
                return 1.0   # serve customers late
        return None

    # ------------------------------------------------------------------
    # Shopper: event-driven shifts
    # ------------------------------------------------------------------
    if archetype == "shopper":
        if event == "purchase":
            # after a purchase, the shopper may relax earlier
            return -1.0
        if event == "return_home":
            # after carrying bags home, wind down early
            return -2.0
        return None

    # ------------------------------------------------------------------
    # Socialiser: event-driven shifts
    # ------------------------------------------------------------------
    if archetype == "socialiser":
        if event == "gathering_start":
            # gathering begins earlier
            return -1.0
        if event == "gathering_end":
            # gathering ends later
            return 1.0
        return None

    return None


def _seed(*parts: Any) -> int:
    h = hashlib.sha256("|".join(str(p) for p in parts).encode()).digest()
    return int.from_bytes(h[:4], "big")


def _traits(npc_id: str) -> Dict[str, float]:
    s = _seed("npc-traits", npc_id)
    return {
        "warmth": ((s >> 0) % 100) / 100.0,
        "curiosity": ((s >> 7) % 100) / 100.0,
        "sociability": ((s >> 14) % 100) / 100.0,
        "punctuality": ((s >> 21) % 100) / 100.0,
    }


def personas() -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for npc_id, name, archetype, role, home in _ROSTER:
        out.append({
            "id": npc_id, "name": name, "archetype": archetype, "role": role,
            "home_place": home, "traits": _traits(npc_id),
            "goal": _goal_for(archetype),
        })
    return out


def _goal_for(archetype: str) -> Dict[str, Any]:
    return {
        "shopkeeper": {"kind": "serve_customers", "target": 5, "label": "Serve 5 customers today"},
        "shopper": {"kind": "buy_items", "target": 3, "label": "Buy 3 things today"},
        "socialiser": {"kind": "join_gatherings", "target": 3, "label": "Join 3 gatherings today"},
    }[archetype]


def persona(npc_id: str) -> Optional[Dict[str, Any]]:
    for p in personas():
        if p["id"] == npc_id:
            return p
    return None


# Schedule: (start_hour, activity, place) — evaluated on the server game clock.
_SCHEDULES: Dict[str, List[tuple]] = {
    "shopkeeper": [(6, "open_shop", "shop"), (12, "serve_customers", "shop"), (18, "restock", "shop"), (21, "close_shop", "shop")],
    "shopper": [(8, "browse", "market"), (12, "buy", "boutique"), (16, "carry_bags_home", "plaza"), (20, "relax", "cafe")],
    "socialiser": [(8, "gather", "plaza"), (12, "chat", "cafe"), (17, "join_activity", "park"), (21, "wind_down", "plaza")],
}


def schedule_at(archetype: str, hour: float, event: Optional[str] = None) -> Dict[str, Any]:
    h = max(0.0, min(23.99, float(hour)))
    variance = _schedule_variance(archetype, hour, event)
    shift = (variance or 0.0)

    base = _SCHEDULES[archetype]
    # Apply variance to each schedule entry's start hour
    shifted: List[tuple] = []
    for start, activity, place in base:
        shifted_start = start + variance
        shifted.append((shifted_start, activity, place))

    # Pick the entry whose (shifted) start hour is closest to but not past h
    current = shifted[0]
    for s, activity, place in shifted:
        if h >= s and s >= current[0]:
            current = (s, activity, place)

    start, activity, place = current
    # next change hour: the next shifted start after current, or 24
    next_hours = [s for s, _, _ in shifted if s > start] + [24]
    nxt = min(next_hours)

    return {"activity": activity, "place": place, "segment_start": start, "next_change_hour": nxt}


def default_relationships(npc_id: str) -> Dict[str, str]:
    """Stable NPC<->NPC ties: nearest roster ids are friends/rivals by hash."""
    rel: Dict[str, str] = {}
    ids = [p["id"] for p in personas() if p["id"] != npc_id]
    for other in ids:
        roll = _seed("npc-rel", npc_id, other) % 10
        rel[other] = "friend" if roll < 2 else ("rival" if roll == 9 else "neutral")
    return rel


def _row(db: Any, user_id: str, npc_id: str) -> Any:
    row = db.query(database.NpcDepthState).filter_by(user_id=user_id, npc_id=npc_id).first()
    if row is None:
        row = database.NpcDepthState(
            user_id=user_id, npc_id=npc_id, mood=0.5, energy=0.6,
            relationship="neutral", affinity=0.0, interactions=0, gifts=0,
            goal_progress=0.0, shop_open=0, stock=8 if npc_id else 0, bags_carried=0,
            seen_outfits=[], memories=[], npc_relationships=default_relationships(npc_id),
            last_seen_day=0,
        )
        # shopkeepers start stocked; everyone else starts at 0 stock
        p = persona(npc_id)
        row.stock = 8 if (p and p["archetype"] == "shopkeeper") else 0
        db.add(row)
        db.flush()
    return row


def _crowd_density(npc_id: str) -> float:
    """Return a crowd density score [0.0, 1.0] for the given NPC.

    Counts other NPCs that are in the same archetype group and same schedule
    segment, normalised by the maximum possible (archetype group size).
    This is a cosmetic hint — it does not physically displace NPCs but can
    influence mood/energy or dialogue choice.
    """
    from . import database as db_mod

    # Load the target NPC's row to get its archetype
    target_row = db_mod.db_query(database.NpcDepthState).filter_by(user_id=None, npc_id=npc_id).first()
    if not target_row:
        return 0.0

    archetype = target_row.archetype

    # Count NPCs in the same archetype group
    group_members: List[str] = []
    for nid in ["ines", "mara", "theo", "jun", "suki", "petra", "omar", "bea",
                "otto", "rhea", "lumi", "orin", "mia", "sora", "noor", "juno",
                "cafe-keeper-ana", "market-vesa", "atelier-ivo", "plaza-nyx",
                "garden-remy", "boutique-sana", "venue-tomas", "market-lena"]:
        row = db_mod.db_query(database.NpcDepthState).filter_by(user_id=None, npc_id=nid).first()
        if not row or row.archetype != archetype:
            continue
        group_members.append(nid)

    group_count = len(group_members)
    if group_count == 0:
        return 0.0

    # Count how many in the same group are on a similar schedule segment
    shared = 0
    for nid in group_members:
        row = db_mod.db_query(database.NpcDepthState).filter_by(user_id=None, npc_id=nid).first()
        if not row:
            continue
        # Same schedule segment heuristic: same goal_progress tier
        if abs(row.goal_progress - target_row.goal_progress) < 0.3:
            shared += 1

    return min(1.0, shared / group_count)



def mood_need(p: Dict[str, Any], state: Any, hour: float, weather: str, signals: Dict[str, Any]) -> Dict[str, Any]:
    """Mood/energy from real inputs only: clock, weather, signals, affinity."""
    energy = 0.6
    if hour < 6 or hour >= 22:
        energy = 0.25
    elif hour < 9:
        energy = 0.45
    if weather == "rain":
        energy -= 0.1
    mood = 0.5 + (float(getattr(state, "affinity", 0.0)) * 0.3)
    if weather in ("rain", "storm"):
        mood -= 0.08
    playfulness = float((signals.get("style_vector") or {}).get("playfulness", 0.5))
    if playfulness > 0.7:
        mood += 0.05
    if signals.get("district_mood") in ("festive", "celebratory"):
        mood += 0.1
    elif signals.get("mood_family") in ("warm", "bright"):
        mood += 0.05
    elif signals.get("mood_family") == "dark":
        mood -= 0.03
    return {"mood": max(0.0, min(1.0, mood)), "energy": max(0.0, min(1.0, energy))}


def _neighbor_positions(db: Any, user_id: str, npc_id: str, limit: int = 3) -> List[Dict[str, Any]]:
    """Return nearby NPC positions (id, archetype, place, distance estimate) for crowd-awareness."""
    from . import database as db_mod
    target_row = db_mod.db_query(database.NpcDepthState).filter_by(user_id=user_id, npc_id=npc_id).first()
    if not target_row:
        return []
    # Build a simple distance estimate from shared last_seen_day and goal_progress
    # In a full implementation this would use world coordinates; here we use heuristic.
    result: List[Dict[str, Any]] = []
    all_npcs = [p["id"] for p in personas() if p["id"] != npc_id]
    for other in all_npcs[:limit]:
        other_row = db_mod.db_query(database.NpcDepthState).filter_by(user_id=user_id, npc_id=other).first()
        if not other_row:
            continue
        # Heuristic distance: same goal progress + same schedule segment = closer
        same_schedule = (
            target_row.goal_progress == other_row.goal_progress
            and target_row.interactions == other_row.interactions
        )
        result.append({
            "id": other,
            "archetype": other_row.archetype if hasattr(other_row, "archetype") else "unknown",
            "place_estimate": other_row.goal_progress if hasattr(other_row, "goal_progress") else 0,
            "distance_estimate": "following" if same_schedule else "nearby",
        })
    return result


def _collision_course(npc_a: Dict[str, Any], npc_b: Dict[str, Any], tolerance: float = 0.3) -> bool:
    """Heuristic: two NPCs are on a collision course if they share the same
    schedule segment and are both heading to the same place type."""
    a_place = npc_a.get("place_estimate", 0)
    b_place = npc_b.get("place_estimate", 0)
    a_sched_segment = npc_a.get("distance_estimate", "") == "following"
    b_sched_segment = npc_b.get("distance_estimate", "") == "following"
    # Same place type AND both on schedule = potential collision
    return a_place == b_place and a_sched_segment and b_sched_segment


def state_payload(db: Any, user_id: str, npc_id: str, *, hour: float = 12.0, weather: str = "clear",
                  district: str = "lane") -> Dict[str, Any]:
    p = persona(npc_id)
    if p is None:
        raise ValueError(f"unknown npc: {npc_id}")
    row = _row(db, user_id, npc_id)
    signals = get_world_signals(db, user_id, district)
    sched = schedule_at(p["archetype"], hour)
    mn = mood_need(p, row, hour, weather, signals)
    shop_open = 1 if (p["archetype"] == "shopkeeper" and sched["activity"] in ("open_shop", "serve_customers")) else 0
    neighbor_info = _neighbor_positions(db, user_id, npc_id)
    return {
        "npc_id": npc_id, "name": p["name"], "archetype": p["archetype"], "role": p["role"],
        "traits": p["traits"], "goal": {**p["goal"], "progress": float(row.goal_progress)},
        "mood": round(mn["mood"] + (float(row.mood) - 0.5) * 0.5, 3), "energy": mn["energy"],
        "schedule": sched, "weather": weather, "world_signals": signals,
        "relationship": row.relationship, "affinity": float(row.affinity),
        "interactions": int(row.interactions), "gifts": int(row.gifts),
        "shop_open": bool(shop_open), "stock": int(row.stock),
        "bags_carried": int(row.bags_carried),
        "seen_outfits": list(row.seen_outfits or []),
        "memories": list(row.memories or [])[-10:],
        "npc_relationships": dict(row.npc_relationships or {}),
        "outfit_hint": _outfit_hint(p, signals, weather, hour),
        "llm_used": False,
        "neighbor_positions": neighbor_info,
    }


def _outfit_hint(p: Dict[str, Any], signals: Dict[str, Any], weather: str, hour: float) -> Dict[str, Any]:
    vec = signals.get("style_vector") or {}
    palette = "warm" if float(vec.get("warmth", 0.5)) >= 0.5 else "cool"
    if weather == "rain":
        palette = "rainproof"
    layer = "light" if 10 <= hour < 17 else "warm"
    hint = {"palette": palette, "layer": layer, "source": signals.get("source", "neutral-default")}
    if signals.get("mood_family"):
        hint["mood_family"] = signals["mood_family"]
    if signals.get("district_mood"):
        hint["district_mood"] = signals["district_mood"]
    return hint


def _relationship_for(affinity: float, interactions: int) -> str:
    if affinity >= 0.5 or interactions >= 8:
        return "friend"
    if affinity <= -0.4 or interactions >= 20 and affinity < 0:
        return "rival"
    return "neutral"


def interact(db: Any, user_id: str, npc_id: str, *, kind: str = "chat", outfit: str = "",
             gift: bool = False, hour: float = 12.0, weather: str = "clear", day: int = 0) -> Dict[str, Any]:
    """Record one interaction; evolve affinity/mood/goal/memory deterministically."""
    p = persona(npc_id)
    if p is None:
        raise ValueError(f"unknown npc: {npc_id}")
    if kind not in ("chat", "gift", "buy", "help"):
        kind = "chat"
    row = _row(db, user_id, npc_id)
    row.interactions = int(row.interactions) + 1
    warmth = p["traits"]["warmth"]
    delta = 0.05 + warmth * 0.08
    if gift:
        row.gifts = int(row.gifts) + 1
        delta += 0.15
    if kind == "buy":
        delta += 0.04
        if p["archetype"] == "shopkeeper" and int(row.stock) > 0:
            row.stock = int(row.stock) - 1
            row.goal_progress = float(row.goal_progress) + 1
    if kind == "help":
        delta += 0.1
    seen_before = bool(outfit) and outfit in (row.seen_outfits or [])
    if outfit:
        outfits = list(row.seen_outfits or [])
        if outfit not in outfits:
            outfits.append(outfit)
        row.seen_outfits = outfits[-20:]
    row.affinity = max(-1.0, min(1.0, float(row.affinity) + delta))
    row.relationship = _relationship_for(float(row.affinity), int(row.interactions))
    row.mood = max(0.0, min(1.0, 0.5 + float(row.affinity) * 0.4))
    sched = schedule_at(p["archetype"], hour)
    if kind == "buy" and p["archetype"] == "shopper":
        row.bags_carried = int(row.bags_carried) + 1
        row.goal_progress = float(row.goal_progress) + 1
    if kind in ("chat", "help") and p["archetype"] == "socialiser":
        row.goal_progress = float(row.goal_progress) + 0.5
    if sched["activity"] == "restock" and p["archetype"] == "shopkeeper":
        row.stock = min(12, int(row.stock) + 3)
    row.last_seen_day = int(day)
    mem = list(row.memories or [])
    mem.append({"kind": kind, "day": int(day), "hour": float(hour), "gift": bool(gift),
                "outfit": outfit or None, "activity": sched["activity"]})
    row.memories = mem[-30:]
    db.commit()
    payload = state_payload(db, user_id, npc_id, hour=hour, weather=weather)
    payload["dialogue"] = dialogue(payload, kind=kind, outfit=outfit, seen_before=seen_before)
    return payload


def dialogue(state: Dict[str, Any], *, kind: str = "chat", outfit: str = "", seen_before: bool = False) -> str:
    """Compose a reply strictly from state; never invents world facts."""
    name = state["name"]
    rel = state["relationship"]
    sched = state["schedule"]
    weather = state.get("weather", "clear")
    seen = state.get("seen_outfits") or []
    lines: List[str] = []
    if rel == "friend":
        lines.append(f"{name}: Hey, friend — good to see you again.")
    elif rel == "rival":
        lines.append(f"{name}: Oh. You're back.")
    else:
        lines.append(f"{name}: Hello there.")
    if state["archetype"] == "shopkeeper":
        lines.append("The shop is " + ("open — browsing welcome." if state["shop_open"] else "closed just now — restocking soon."))
        lines.append(f"We have {state['stock']} pieces on the shelves.")
    elif state["archetype"] == "shopper":
        lines.append(f"I'm out browsing with {state['bags_carried']} bag(s) so far.")
    else:
        lines.append(f"We're gathering at the {sched['place']} — come say hi.")
    if weather == "rain":
        lines.append("This rain calls for a warm layer, honestly.")
    if outfit and (seen_before or outfit in seen[:-1]):
        lines.append(f"You wore that {outfit} before — I remember. It works.")
    elif outfit:
        lines.append(f"New look today — the {outfit} suits you.")
    return " ".join(lines)
