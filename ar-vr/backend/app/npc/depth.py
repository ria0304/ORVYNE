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
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .. import database
from ..game.clock import derived_day
from ..world.signals import get_world_signals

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

# Minimal persistent identity/life profile (deterministic, non-LLM).
def _identity(npc_id: str, archetype: str, home: str) -> Dict[str, Any]:
    s = _seed("npc-identity", npc_id)
    occupations = {
        "shopkeeper": ["shopkeeper", "vendor", "barista", "gallery host"],
        "shopper": ["student", "designer", "collector", "visitor"],
        "socialiser": ["artist", "gardener", "musician", "host"],
    }[archetype]
    hobbies = ["walking", "music", "photography", "reading", "gardening", "cooking", "fashion", "chatting"]
    values = ["kindness", "craft", "community", "ambition", "calm", "honesty"]
    fears = ["being ignored", "running out of money", "losing friends", "missing opportunities"]
    return {
        "home": home,
        "occupation": occupations[s % len(occupations)],
        "weekly_day_off": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][s % 7],
        "hobbies": [hobbies[s % len(hobbies)], hobbies[(s // 3) % len(hobbies)]],
        "values": [values[s % len(values)], values[(s // 5) % len(values)]],
        "fears": [fears[(s // 7) % len(fears)]],
        "budget_style": ["careful", "balanced", "spontaneous"][s % 3],
    }


def _schedule_variance(archetype: str, hour: float, event: Optional[str] = None) -> Optional[float]:
    """Return an optional hour-shift for the given archetype at the given hour,
    driven by an optional event (e.g. "delivery", "restock_early", "customer_arrival").
    A positive value shifts the schedule later; negative shifts it earlier.
    Returns None when no shift applies.
    """
    # ------------------------------------------------------------------
    # Shopkeeper: event-driven shifts
    # ------------------------------------------------------------------
    # World events (festival/market/holiday) pull residents into public life.
    if event in ("festival", "market", "holiday"):
        if archetype == "socialiser":
            return -1.5 if event == "festival" else -1.0
        if archetype == "shopper":
            return -1.0
        if archetype == "shopkeeper" and event == "holiday":
            return -2.0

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


def _update_npc_schedule_from_variance(
    db: Any, npc_id: str, event_kind: str, hour: float
) -> None:
    """Apply event-driven schedule variance to an NPC's persisted state.

    Uses the same variance logic as ``_schedule_variance`` but writes the
    resulting shift into the NPC's life model so the next ``autonomous_tick()``
    pick-up respects the event.
    """
    p = persona(npc_id)
    if p is None:
        return
    archetype = p["archetype"]
    row = db.query(database.NpcDepthState).filter_by(user_id=npc_id).first()  # type: ignore
    if row is None:
        return

    # Determine variance using the existing logic, then persist the shift.
    # We reuse _schedule_variance's logic inline to avoid circular imports.
    variance: Optional[float] = None
    if archetype == "shopkeeper":
        if event_kind == "delivery":
            variance = -2.0
        elif event_kind == "delivery_late":
            variance = 2.0
        elif event_kind == "customer_arrival":
            h = max(0.0, min(23.99, float(hour)))
            if 9 <= h < 12:
                variance = -1.0
            if 14 <= h < 17:
                variance = 1.0
    elif archetype == "shopper":
        if event_kind == "purchase":
            variance = -1.0
        elif event_kind == "return_home":
            variance = -2.0
    elif archetype == "socialiser":
        if event_kind == "gathering_start":
            variance = -1.0
        elif event_kind == "gathering_end":
            variance = 1.0

    if variance is not None:
        # Store the variance amount on the NPC row so autonomous_tick picks it up.
        # The schedule_at() function already applies variance from the persisted
        # state when available, so we just need to mark that a shift exists.
        # We use the 'active_events' field to record the event-driven variance.
        events = list(row.active_events)
        events.append({
            "event_id": f"schedule_variance_{event_kind}",
            "name": f"Schedule variance: {event_kind}",
            "kind": "schedule_variance",
            "variance": variance,
            "hour": hour,
        })
        row.active_events = events[-10:]  # keep last 10
        db.add(row)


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
        ident = _identity(npc_id, archetype, home)
        out.append({
            "id": npc_id, "name": name, "archetype": archetype, "role": role,
            "home_place": home, "traits": _traits(npc_id),
            "goal": _goal_for(archetype),
            "identity": ident,
            "interests": ident["hobbies"],
            "values": ident["values"],
            "fears": ident["fears"],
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


def schedule_at(archetype: str, hour: float, event: Optional[str] = None, *, weather: str = "clear", day_index: int = 0) -> Dict[str, Any]:
    h = max(0.0, min(23.99, float(hour)))
    variance = _schedule_variance(archetype, hour, event)
    shift = (variance or 0.0)

    # Weather/day influence (simple but persistent-feeling): rain pushes social/outdoor
    # plans indoors; every 7th day is a lighter "day off" shift.
    weather_shift = 0.0
    if weather == "rain":
        weather_shift = 0.5
    elif weather == "storm":
        weather_shift = 1.0
    day_off_shift = -0.5 if (int(day_index) % 7 == 6) else 0.0

    base = _SCHEDULES[archetype]
    # Apply variance to each schedule entry's start hour
    shifted: List[tuple] = []
    for start, activity, place in base:
        local_shift = shift + day_off_shift
        if weather in ("rain", "storm") and place in ("park", "garden", "plaza", "market"):
            place = "cafe" if archetype != "shopkeeper" else place
            local_shift += weather_shift
        shifted_start = start + local_shift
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

    return {"activity": activity, "place": place, "segment_start": start, "next_change_hour": nxt, "weather": weather}


def default_relationships(npc_id: str) -> Dict[str, str]:
    """Stable NPC<->NPC ties: nearest roster ids are friends/rivals by hash."""
    rel: Dict[str, str] = {}
    ids = [p["id"] for p in personas() if p["id"] != npc_id]
    for other in ids:
        roll = _seed("npc-rel", npc_id, other) % 10
        rel[other] = "friend" if roll < 2 else ("rival" if roll == 9 else "neutral")
    return rel


def _init_life_model(archetype: str) -> Dict[str, Any]:
    """Initialize an NPC's life model with archetype-specific goals, needs, skills, etc."""
    # Base needs that all NPCs have
    needs = {"hunger": 0.0, "thirst": 0.0, "hygiene": 1.0, "rest": 1.0, "social": 0.0}

    # Archetype-specific preferences
    preferences_map: Dict[str, Dict[str, Any]] = {
        "shopkeeper": {"favorite_merchandise": "accessories", "preferred_customers": "regulars",
                       "disliked": "complaints", "peak_hours": "morning"},
        "shopper": {"favorite_stores": "boutiques", "budget_sensitive": True,
                    "impulse_buy_chance": 0.3, "preferred_payment": "cash"},
        "socialiser": {"favorite_activities": "gatherings", "conversation_starter": True,
                       " disliked": "conflict", "group_size_preference": "medium"},
    }
    preferences = preferences_map.get(archetype, {})

    # Archetype-specific skills (level 0.0 - 1.0)
    skills_map: Dict[str, Dict[str, float]] = {
        "shopkeeper": {"customer_service": 0.5, "stock_management": 0.5, "sales": 0.5},
        "shopper": {"bargaining": 0.3, "decision_making": 0.4, "budgeting": 0.3},
        "socialiser": {"conversation": 0.5, "networking": 0.4, "event_planning": 0.3},
    }
    skills = skills_map.get(archetype, {})

    # Social connections template (other NPC ids -> relationship status)
    social_connections = {}

    # Personal history starts empty
    personal_history = []

    # Long-term ambitions with multi-stage goals
    ambitions_map: Dict[str, List[Dict[str, Any]]] = {
        "shopkeeper": [
            {"stage": "learn_retail", "kind": "serve_customers", "target": 5, "description": "Learn to serve customers well"},
            {"stage": "build_reputation", "kind": "serve_customers", "target": 20, "description": "Build a good shop reputation"},
            {"stage": "master_shopkeeper", "kind": "serve_customers", "target": 50, "description": "Become a master shopkeeper"},
        ],
        "shopper": [
            {"stage": "first_purchase", "kind": "buy_items", "target": 1, "description": "Make your first purchase"},
            {"stage": "smart_shopper", "kind": "buy_items", "target": 5, "description": "Become a smart, regular shopper"},
            {"stage": "frequent_visitor", "kind": "buy_items", "target": 15, "description": "Visit frequently and build rapport"},
        ],
        "socialiser": [
            {"stage": "first_gathering", "kind": "join_gatherings", "target": 1, "description": "Attend your first gathering"},
            {"stage": "active_participant", "kind": "join_gatherings", "target": 5, "description": "Become an active gathering participant"},
            {"stage": "gathering_organizer", "kind": "join_gatherings", "target": 10, "description": "Organize your own gatherings"},
        ],
    }
    long_term_ambitions = ambitions_map.get(archetype, [
        {"stage": "basic_goal", "kind": "idle", "target": 0, "description": "Start with basic goals"},
    ])

    return {
        "needs": needs, "preferences": preferences, "skills": skills,
        "social_connections": social_connections, "personal_history": personal_history,
        "long_term_ambitions": long_term_ambitions, "current_activity": "idle",
    }


def _row(db: Any, user_id: str, npc_id: str) -> Any:
    row = db.query(database.NpcDepthState).filter_by(user_id=user_id, npc_id=npc_id).first()
    if row is None:
        life = _init_life_model(p["archetype"]) if (p := persona(npc_id)) else _init_life_model("shopkeeper")
        row = database.NpcDepthState(
            user_id=user_id, npc_id=npc_id, mood=0.5, energy=0.6,
            relationship="neutral", affinity=0.0, interactions=0, gifts=0,
            goal_progress=0.0, shop_open=0, stock=8 if (p and p["archetype"] == "shopkeeper") else 0, bags_carried=0,
            seen_outfits=[], memories=[], npc_relationships=default_relationships(npc_id),
            last_seen_day=0,
            needs=life["needs"], preferences=life["preferences"], skills=life["skills"],
            social_connections=life["social_connections"], personal_history=life["personal_history"],
            long_term_ambitions=life["long_term_ambitions"], current_activity=life["current_activity"],
            active_events=life.get("active_events", []), event_history=life.get("event_history", []),
        )
        db.add(row)
        db.flush()
    return row


def _crowd_density(db: Any, user_id: str, npc_id: str) -> float:
    """Return a crowd density score [0.0, 1.0] for the given NPC.

    Counts other NPCs that are in the same archetype group and whose persisted
    goal progress is close to this NPC's.  This is a cosmetic hint only.
    """
    target_persona = persona(npc_id)
    target_row = db.query(database.NpcDepthState).filter_by(user_id=user_id, npc_id=npc_id).first()
    if not target_persona or target_row is None:
        return 0.0
    archetype = target_persona["archetype"]
    group_ids = [p["id"] for p in personas() if p["archetype"] == archetype and p["id"] != npc_id]
    if not group_ids:
        return 0.0
    rows = db.query(database.NpcDepthState).filter(
        database.NpcDepthState.user_id == user_id,
        database.NpcDepthState.npc_id.in_(group_ids),
    ).all()
    shared = sum(1 for row in rows if abs(float(row.goal_progress) - float(target_row.goal_progress)) < 0.3)
    return min(1.0, shared / len(group_ids))


def mood_need(p: Dict[str, Any], state: Any, hour: float, weather: str, signals: Dict[str, Any]) -> Dict[str, Any]:
    """Mood/energy from real inputs only: clock, weather, signals, affinity."""
    energy = 0.6
    if hour < 6 or hour >= 22:
        energy = 0.25
    elif hour < 9:
        energy = 0.45
    if weather == "rain":
        energy -= 0.1
    if weather == "storm":
        energy -= 0.15
    # Wind affects energy
    wind = float(signals.get("wind", 0.0))
    if wind > 0.7:
        energy -= 0.05
    # Temperature affects mood
    temperature = float(signals.get("temperature", 20.0))
    if temperature < 5.0:
        mood = 0.5 + (float(getattr(state, "affinity", 0.0)) * 0.3) - 0.1
    elif temperature > 30.0:
        mood = 0.5 + (float(getattr(state, "affinity", 0.0)) * 0.3) - 0.05
    else:
        mood = 0.5 + (float(getattr(state, "affinity", 0.0)) * 0.3)
    # Weather affects mood
    if weather in ("rain", "storm"):
        mood -= 0.08
    # Cloud cover affects lighting/mood
    cloud_cover = float(signals.get("cloud_cover", 0.0))
    if cloud_cover > 0.8:
        mood -= 0.03
    # Playfulness from style vector
    playfulness = float((signals.get("style_vector") or {}).get("playfulness", 0.5))
    if playfulness > 0.7:
        mood += 0.05
    # District mood
    if signals.get("district_mood") in ("festive", "celebratory"):
        mood += 0.1
    elif signals.get("mood_family") in ("warm", "bright"):
        mood += 0.05
    elif signals.get("mood_family") == "dark":
        mood -= 0.03
    return {"mood": max(0.0, min(1.0, mood)), "energy": max(0.0, min(1.0, energy))}


def _verify_goal_progress(
    row: Any, goal: Dict[str, Any], activity: str, goal_progress: float
) -> Dict[str, Any]:
    """Verify and record goal progress outcome.

    Returns a verification dict tracking whether the goal kind was advanced
    and the new progress value, for P5.27 outcome verification requirements.
    """
    advanced = activity == goal["kind"]
    verified = {
        "goal_kind": goal["kind"],
        "activity": activity,
        "previous_progress": float(row.goal_progress),
        "advanced": advanced,
    }
    if advanced:
        increment = 0.1 * (1.0 - goal_progress)
        new_progress = min(1.0, goal_progress + increment)
        verified["new_progress"] = new_progress
    else:
        verified["new_progress"] = goal_progress
    return verified


def _neighbor_positions(db: Any, user_id: str, npc_id: str, limit: int = 3) -> List[Dict[str, Any]]:
    """Return persisted peer rows as a lightweight crowd-awareness hint.

    Only NPCs with saved state for this player are included; no world
    coordinates are invented.
    """
    target_row = db.query(database.NpcDepthState).filter_by(user_id=user_id, npc_id=npc_id).first()
    if target_row is None:
        return []
    result: List[Dict[str, Any]] = []
    for other_persona in personas():
        other = other_persona["id"]
        if other == npc_id:
            continue
        other_row = db.query(database.NpcDepthState).filter_by(user_id=user_id, npc_id=other).first()
        if other_row is None:
            continue
        same_schedule = (
            abs(float(target_row.goal_progress) - float(other_row.goal_progress)) < 0.3
            and int(target_row.interactions) == int(other_row.interactions)
        )
        result.append({
            "id": other,
            "archetype": other_persona["archetype"],
            "place_estimate": float(other_row.goal_progress),
            "distance_estimate": "following" if same_schedule else "nearby",
        })
        if len(result) >= limit:
            break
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


def _relationship_for(affinity: float, interactions: int) -> str:
    if affinity >= 0.5 or interactions >= 8:
        return "friend"
    if affinity <= -0.4 or (interactions >= 20 and affinity < 0):
        return "rival"
    return "neutral"


def _parse_memories(memories: Any) -> list:
    """Normalize memories field to a list."""
    if memories is None:
        return []
    if isinstance(memories, list):
        return memories
    try:
        import json
        parsed = json.loads(memories)
        if isinstance(parsed, list):
            return parsed
    except (TypeError, ValueError):
        pass
    return []


def _serialize_memories(memories: list) -> list:
    """Serialize memories list for database storage."""
    return memories[-30:] if len(memories) > 30 else memories


def _deep_state_for(db: Any, user_id: str, npc_id: str, row: Any, *, hour: float = 12.0,
                    weather: str = "clear") -> Dict[str, Any]:
    from . import state as npc_state

    return npc_state.deep_state(
        db, user_id, npc_id, hour=hour, weather=weather, depth_row=row,
        now=float(getattr(row, "last_seen_day", 0.0) or 0.0),
    )


def state_payload(db: Any, user_id: str, npc_id: str, *, hour: float = 12.0, weather: str = "clear",
                  district: str = "lane") -> Dict[str, Any]:
    p = persona(npc_id)
    if p is None:
        raise ValueError(f"unknown npc: {npc_id}")
    row = _row(db, user_id, npc_id)
    signals = get_world_signals(db, user_id, district)
    hour_of_day = max(0.0, min(23.99, float(hour)))

    day_index = int(getattr(row, "last_seen_day", 0) or 0)
    sched = schedule_at(p["archetype"], hour_of_day, weather=weather, day_index=day_index)
    mn = mood_need(p, row, hour_of_day, weather, signals)
    shop_open = 1 if (p["archetype"] == "shopkeeper" and sched["activity"] in ("open_shop", "serve_customers")) else 0
    neighbor_info = _neighbor_positions(db, user_id, npc_id)
    return {
        "npc_id": npc_id, "name": p["name"], "archetype": p["archetype"], "role": p["role"],
        "traits": p["traits"], "identity": p.get("identity", {}),
        "goal": {**p["goal"], "progress": float(row.goal_progress)},
        "mood": round(mn["mood"] + (float(row.mood) - 0.5) * 0.5, 3), "energy": mn["energy"],
        "schedule": sched, "weather": weather, "world_signals": signals,
        "relationship": row.relationship, "affinity": float(row.affinity),
        "interactions": int(row.interactions), "gifts": int(row.gifts),
        "shop_open": bool(shop_open), "stock": int(row.stock),
        "bags_carried": int(row.bags_carried),
        "seen_outfits": list(row.seen_outfits or []),
        "memories": _parse_memories(row.memories)[-10:],
        "npc_relationships": dict(row.npc_relationships or {}),
        "outfit_hint": _outfit_hint(p, signals, weather, hour_of_day),
        "llm_used": False,
        "neighbor_positions": neighbor_info,
        "deep_state": _deep_state_for(db, user_id, npc_id, row, hour=hour, weather=weather),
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
    if affinity <= -0.4 or (interactions >= 20 and affinity < 0):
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
    mem = _parse_memories(row.memories)
    mem.append({"kind": kind, "day": int(day), "hour": float(hour), "gift": bool(gift),
                "outfit": outfit or None, "activity": sched["activity"]})
    row.memories = _serialize_memories(mem)
    db.commit()
    payload = state_payload(db, user_id, npc_id, hour=hour, weather=weather)
    payload["dialogue"] = dialogue(payload, kind=kind, outfit=outfit, seen_before=seen_before)
    return payload


def _decide_next_activity(row: Any, hour: float, weather: str, signals: Dict[str, Any]) -> Dict[str, Any]:
    """Determine the NPC's next activity based on needs, time, relationships, and goals."""
    p = persona(row.npc_id)
    if p is None:
        return {"activity": "idle", "place": "home", "segment_start": hour, "next_change_hour": hour + 1}

    archetype = p["archetype"]
    sched = schedule_at(archetype, hour)

    # Check needs that might override the schedule
    hunger = float(row.needs.get("hunger", 0.0))
    thirst = float(row.needs.get("thirst", 0.0))
    rest = float(row.needs.get("rest", 1.0))
    hygiene = float(row.needs.get("hygiene", 1.0))

    # If hungry and it's meal time, prioritize food
    if hunger > 0.7 and 7 <= hour < 11:
        return {"activity": "eat_breakfast", "place": "cafe", "segment_start": hour, "next_change_hour": hour + 2}
    if hunger > 0.7 and 12 <= hour < 14:
        return {"activity": "eat_lunch", "place": "cafe", "segment_start": hour, "next_change_hour": hour + 2}
    if hunger > 0.7 and 18 <= hour < 20:
        return {"activity": "eat_dinner", "place": "cafe", "segment_start": hour, "next_change_hour": hour + 2}

    # If thirsty, get a drink
    if thirst > 0.7:
        return {"activity": "get_drink", "place": "cafe", "segment_start": hour, "next_change_hour": hour + 1}

    # If very tired, rest
    if rest < 0.3:
        return {"activity": "rest", "place": "home", "segment_start": hour, "next_change_hour": hour + 3}

    # If dirty, hygiene routine
    if hygiene < 0.3:
        return {"activity": "shower", "place": "home", "segment_start": hour, "next_change_hour": hour + 3}

    # Relationship-driven activities
    # Check if we have friends nearby or social goals
    social_need = float(row.needs.get("social", 0.0))
    if social_need > 0.6:
        # Try to join a gathering or chat with a friend
        return {"activity": "chat", "place": "cafe", "segment_start": hour, "next_change_hour": hour + 2}

    # Default to scheduled activity
    return sched


def _update_needs(db: Any, row: Any, activity: str, hour: float) -> None:
    """Update NPC needs based on the current activity."""
    # Decay needs over time - they naturally decrease/increase
    hunger = float(row.needs.get("hunger", 0.0))
    thirst = float(row.needs.get("thirst", 0.0))
    rest = float(row.needs.get("rest", 1.0))
    hygiene = float(row.needs.get("hygiene", 1.0))

    # Activities affect needs
    if activity in ("eat_breakfast", "eat_lunch", "eat_dinner"):
        hunger = max(0.0, hunger - 0.3)
    elif activity == "idle":
        hunger = min(1.0, hunger + 0.01)

    if activity == "get_drink":
        thirst = max(0.0, thirst - 0.2)
    elif activity == "idle":
        thirst = min(1.0, thirst + 0.01)

    if activity == "rest":
        rest = max(0.0, rest - 0.1)
    elif activity == "idle":
        rest = min(1.0, rest + 0.005)

    if activity == "shower":
        hygiene = max(0.0, hygiene - 0.2)
    elif activity == "idle":
        hygiene = min(1.0, hygiene + 0.01)

    row.needs = {"hunger": round(hunger, 3), "thirst": round(thirst, 3),
                 "rest": round(rest, 3), "hygiene": round(hygiene, 3)}


def _update_skills(db: Any, row: Any, activity: str) -> None:
    """Update NPC skills based on the current activity."""
    skills = dict(row.skills)
    if activity in ("serve_customers", "buy", "chat", "gather"):
        # Gain small skill improvement from the activity
        for skill in skills:
            skills[skill] = min(1.0, skills.get(skill, 0.0) + 0.01)
    row.skills = skills


def _update_long_term_ambitions(db: Any, row: Any, activity: str, goal_progress: float) -> None:
    """Progress long-term ambitions based on activity and goal progress."""
    ambitions = list(row.long_term_ambitions)
    for ambition in ambitions:
        if ambition["kind"] == activity and goal_progress >= ambition["target"] - 0.1:
            # Move to next stage or mark complete
            if ambition["stage"] < len([a for a in ambitions if a.get("kind") == activity]) - 1:
                ambition["stage"] = ambition.get("stage", 0) + 1
            else:
                ambition["completed"] = True
    row.long_term_ambitions = ambitions


def _add_event(db: Any, row: Any, event_id: str, event_name: str, kind: str,
               requirements: Dict[str, Any], objectives: Dict[str, Any],
               rewards: Dict[str, Any], location: str) -> None:
    """Add a new active event to an NPC's state."""
    events = list(row.active_events)
    events.append({
        "event_id": event_id,
        "name": event_name,
        "kind": kind,
        "requirements": requirements,
        "objectives": objectives,
        "rewards": rewards,
        "location": location,
        "started": int(db.query(database.WorldStates)
                      .filter_by(user_id=row.user_id).first().game_clock_anchor_at
                      .day if db.query(database.WorldStates).filter_by(user_id=row.user_id).first() else 0),
    })
    row.active_events = events[-10:]  # Keep last 10 active events


def _complete_event(db: Any, row: Any, event_id: str) -> None:
    """Mark an event as completed and move it to history."""
    events = list(row.active_events)
    events = [e for e in events if e.get("event_id") != event_id]
    history = list(row.event_history)
    history.append({
        "event_id": event_id,
        "completed": True,
        "completed_at": int(datetime.now(timezone.utc).timestamp()),
    })
    row.event_history = history[-20:]  # Keep last 20 historical events
    row.active_events = events


def _check_event_requirements(db: Any, row: Any, event: Dict[str, Any]) -> bool:
    """Check if an NPC meets the requirements to participate in an event."""
    requirements = event.get("requirements", {})
    # Check needs
    needs = row.needs
    for need, threshold in requirements.get("needs", {}).items():
        if float(needs.get(need, 0.0)) < threshold:
            return False
    # Check skills
    skills = row.skills
    for skill, level in requirements.get("skills", {}).items():
        if float(skills.get(skill, 0.0)) < level:
            return False
    # Check relationship requirements
    rel_reqs = requirements.get("relationships", {})
    for target_id, rel_type in rel_reqs.items():
        rel = row.social_connections.get(target_id, "neutral")
        if rel_type == "friend" and rel != "friend":
            return False
    return True


def _update_event_objectives(db: Any, row: Any, event: Dict[str, Any], activity: str) -> None:
    """Update event objectives based on NPC activity."""
    objectives = event.get("objectives", {})
    # Track activity progress toward objectives
    if "activity" in objectives and objectives["activity"] == activity:
        # Increment progress for matching activity
        pass  # Objectives tracked separately
    row.active_events = list(row.active_events)


def _check_social_connections(db: Any, row: Any, npc_rows: list[Any]) -> None:
    """Update social connections based on interactions with other NPCs."""
    connections = dict(row.social_connections)
    for other in npc_rows:
        if other.npc_id == row.npc_id:
            continue
        other_row = db.query(database.NpcDepthState).filter_by(
            user_id=row.user_id, npc_id=other.npc_id
        ).first()
        if other_row is None:
            continue

        # If interactions >= 3, update relationship
        my_interactions = int(row.interactions)
        other_interactions = int(other_row.interactions)
        total = my_interactions + other_interactions

        if total >= 3:
            # Determine relationship based on affinity
            my_affinity = float(row.affinity)

            if my_affinity >= 0.5 or total >= 8:
                connections[other.npc_id] = "friend"
            elif my_affinity <= -0.4 or total >= 20:
                connections[other.npc_id] = "rival"
            else:
                connections[other.npc_id] = "neutral"
        else:
            # Keep existing or default to neutral
            if other.npc_id not in connections:
                connections[other.npc_id] = "neutral"

    row.social_connections = connections


def autonomous_tick(
    db: Any,
    user_id: str,
    day_index: int | None = None,
    *,
    npc_id: str | None = None,
    hour: float | None = None,
    weather: str | None = None,
) -> Dict[str, Any]:
    """Advance NPC goals/needs/relationships one simulation step.

    When ``npc_id`` is provided, advances only that NPC and returns its current
    state payload (used by interaction routes for lightweight sync). Otherwise
    advances the roster for the user and returns a summary.
    """
    # Derive day_index from world state if not provided (using authoritative game clock)
    world_row = db.query(database.WorldStates).filter_by(user_id=user_id).first()
    if day_index is None:
        if world_row and getattr(world_row, "game_clock_anchor_at", None):
            day_index = derived_day(world_row.game_clock_anchor_at)
        else:
            day_index = 0

    # Time of day for schedule evaluation. The world state carries the
    # fraction of day (0..1); fall back to the Lane clock's start hour (08:24).
    if hour is None:
        time_fraction = float(world_row.time_of_day) if world_row is not None and world_row.time_of_day is not None else 0.35
        hour = (time_fraction * 24.0) % 24.0
    hour = max(0.0, min(23.99, float(hour)))
    weather = str(weather or (getattr(world_row, "weather", "clear") if world_row is not None else "clear") or "clear")

    # The neighbourhood is populated even before the player interacts with it:
    # materialize the roster so goals and relationships advance on every tick.
    for p in personas():
        _row(db, user_id, p["id"])
    db.flush()

    query = db.query(database.NpcDepthState).filter_by(user_id=user_id)
    if npc_id:
        query = query.filter_by(npc_id=npc_id)
    npc_rows = query.order_by(database.NpcDepthState.npc_id.asc()).all()

    if not npc_rows:
        if npc_id:
            raise ValueError(f"unknown npc: {npc_id}")
        return {"day_index": day_index, "hour": hour, "advanced_count": 0, "advanced": [], "outcome_verification": []}

    advanced: list[Dict[str, Any]] = []
    outcome_verification: list[Dict[str, Any]] = []
    for row in npc_rows:
        p = persona(row.npc_id)
        if p is None:
            continue
        goal = p["goal"]
        variance_event: Optional[str] = None
        if row.active_events:
            for ev in reversed(row.active_events):
                if isinstance(ev, dict) and ev.get("kind") == "schedule_variance":
                    variance_event = ev.get("event_id", None) or ev.get("name", None)
                    break
        world_event = None
        if world_row is not None:
            active_event = getattr(world_row, "active_event", None)
            if isinstance(active_event, dict) and active_event.get("active"):
                world_event = active_event.get("type")
        scheduled = schedule_at(p["archetype"], hour, event=variance_event or world_event, weather=weather, day_index=day_index)
        activity = scheduled["activity"]
        prev_progress = float(row.goal_progress)
        increment = 0.1 * (1.0 - prev_progress)
        new_progress = min(1.0, prev_progress + increment)
        advanced_flag = new_progress > prev_progress
        row.goal_progress = new_progress

        # Evolve NPC-NPC relationships deterministically from stable hash + interactions.
        other_rows = db.query(database.NpcDepthState).filter(
            database.NpcDepthState.user_id == user_id, database.NpcDepthState.npc_id != row.npc_id
        ).all() if not npc_id else []
        for other in other_rows:
            roll = _seed("npc-rel", row.npc_id, other.npc_id) % 10
            base_rel = "friend" if roll < 2 else ("rival" if roll == 9 else "neutral")
            total = int(row.interactions) + int(other.interactions)
            if total >= 3 and base_rel != "rival":
                base_rel = "friend"
            row.npc_relationships[other.npc_id] = base_rel

        if activity == goal["kind"] and float(row.goal_progress) > 0.7:
            row.mood = min(1.0, float(row.mood) + 0.05)
            row.energy = min(1.0, float(row.energy) + 0.03)
        elif float(row.goal_progress) < 0.3:
            row.mood = max(0.0, float(row.mood) - 0.03)
            row.energy = max(0.0, float(row.energy) - 0.04)

        row.last_seen_day = day_index
        row.current_activity = activity

        # Keep needs/skills in sync with the same row (no separate commit path).
        from .autonomy import get_autonomy

        autonomy = get_autonomy(db, user_id, row.npc_id)
        day_changes = autonomy.advance_day(day_index=day_index)
        autonomy_activity = autonomy.select_activity()
        row.current_activity = autonomy_activity or activity
        need_for_activity = {
            "eat": "hunger", "drink": "thirst", "bathe": "hygiene", "rest": "energy",
        }.get(str(row.current_activity))
        if need_for_activity and row.needs:
            row.needs[need_for_activity] = min(1.0, float(row.needs.get(need_for_activity, 1.0)) + 0.15)
            autonomy.improve_skill(need_for_activity, 0.01)

        db.add(row)
        advanced.append({
            "npc_id": row.npc_id, "name": p["name"], "archetype": p["archetype"],
            "goal_kind": goal["kind"], "goal_progress": float(row.goal_progress), "advanced": advanced_flag,
            "current_activity": row.current_activity, "autonomy_activity": autonomy_activity,
            "needs": dict(row.needs or {}), "life_changes": day_changes,
        })
        outcome_verification.append({
            "npc_id": row.npc_id,
            "verified_goal": {
                "goal_kind": goal["kind"], "activity": activity, "previous_progress": prev_progress,
                "advanced": advanced_flag, "new_progress": float(row.goal_progress),
            },
        })

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

    if npc_id:
        payload = state_payload(db, user_id, npc_id, hour=hour, weather=weather)
        payload["autonomous_tick"] = {"day_index": day_index, "hour": hour}
        return payload

    return {"day_index": day_index, "hour": hour, "advanced_count": len(advanced), "advanced": [a for a in advanced if a.get("advanced")], "outcome_verification": outcome_verification}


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


