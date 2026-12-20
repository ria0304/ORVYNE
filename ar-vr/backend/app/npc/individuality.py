"""NPC 2.0 culture, unique identities, backstories and routines.

Split out of npc_population to keep modules focused; depends on the
presentation layer and never the other way around.
"""
from __future__ import annotations

import hashlib

from typing import Any, Dict, List, Optional, Sequence, Tuple


from . import habits as npc_habits, life as npc_life, population as npc_population

OCCUPATIONS: Tuple[str, ...] = (
    "shopkeeper", "vendor", "barista", "gallery host", "student", "designer", "collector",
    "artist", "gardener", "musician", "host", "teacher", "mechanic", "writer", "engineer", "resident",
)
# ── Uniqueness ────────────────────────────────────────────────────────

REGION_CULTURES: Dict[str, Dict[str, str]] = {
    "lane": {"name": "Lane", "rhythm": "slow mornings", "specialty": "pastries", "greeting": "Morning, love"},
    "market": {"name": "Market", "rhythm": "busy middays", "specialty": "spiced noodles", "greeting": "Fresh today!"},
    "plaza": {"name": "Plaza", "rhythm": "evening crowds", "specialty": "street music", "greeting": "Evening"},
    "park": {"name": "Park", "rhythm": "early runs", "specialty": "picnics", "greeting": "Beautiful day"},
    "garden": {"name": "Garden", "rhythm": "quiet afternoons", "specialty": "herbal tea", "greeting": "Mind the flowers"},
    "studio": {"name": "Studio", "rhythm": "late nights", "specialty": "open studios", "greeting": "Come see"},
    "cafe": {"name": "Cafe", "rhythm": "coffee hours", "specialty": "warm bread", "greeting": "What can I get you?"},
    "riverside": {"name": "Riverside", "rhythm": "weekend walks", "specialty": "river fish", "greeting": "Lovely water today"},
    "hill_home": {"name": "Hill", "rhythm": "long views", "specialty": "home cooking", "greeting": "You made it up the hill"},
    "outer_market": {"name": "Outer Market", "rhythm": "early trade", "specialty": "imports", "greeting": "Rare goods today"},
}


def regional_culture(place: str) -> Dict[str, str]:
    return dict(REGION_CULTURES.get(str(place), REGION_CULTURES["lane"]))


def apply_culture(state: Any) -> Dict[str, Any]:
    """Give an NPC the culture of their home region without erasing their own."""
    identity = dict(state.identity or {})
    culture = regional_culture(str(state.home_place or "lane"))
    identity["culture"] = culture
    state.identity = identity
    return culture


def unique_name(state: Any, peers: Sequence[Any]) -> str:
    """A name no local peer already uses."""
    taken = {str(peer.name) for peer in peers if str(peer.npc_id) != str(state.npc_id)}
    if str(state.name) not in taken:
        return str(state.name)
    for offset in range(len(npc_population.NAME_POOL)):
        candidate = npc_population.NAME_POOL[(npc_population._seed("unique-name", state.npc_id) + offset) % len(npc_population.NAME_POOL)]
        if candidate not in taken:
            return candidate
    return f"{state.name} {int(npc_population._seed('unique-suffix', state.npc_id)) % 90 + 10}"


def generate_backstory(state: Any) -> Dict[str, Any]:
    """A unique, deterministic personal history consistent with who the NPC is."""
    identity = dict(state.identity or {})
    existing = identity.get("backstory")
    if isinstance(existing, dict):
        return dict(existing)
    seed = npc_population._seed("backstory", state.npc_id)
    home = str(state.home_place or "lane")
    occupation = str((state.career or {}).get("occupation") or identity.get("occupation") or "resident")
    birthplace = npc_population._pick(tuple(REGION_CULTURES), seed)
    backstory = {
        "birthplace": birthplace,
        "grew_up": npc_population._pick(("above a shop", "in a crowded flat", "near the river", "on the hill", "in the market noise"), seed >> 3),
        "first_job": npc_population._pick(("delivering bread", "sorting records", "helping at a stall", "minding a garden", "tutoring"), seed >> 6),
        "turning_point": npc_population._pick(("a mentor believed in me", "a shop closed and I started over", "I moved for someone", "a quiet year changed me"), seed >> 9),
        "came_for": npc_population._pick(("work", "family", "a fresh start", "someone I love", "the light"), seed >> 12),
        "current": f"{occupation} at the {home}",
        "generated": True,
    }
    identity["backstory"] = backstory
    state.identity = identity
    return backstory


def unique_preferences(state: Any, peers: Sequence[Any]) -> Dict[str, Any]:
    """Rotate favourite activities when they collide with a peer's."""
    identity = dict(state.identity or {})
    preferences = dict(identity.get("preferences") or {})
    peer_favourites = {(peer.identity or {}).get("preferences", {}).get("favourite_activity") for peer in peers if peer is not state}
    pool = ["reading", "music", "walking", "cooking", "chatting", "photography", "gardening", "dancing"]
    current = preferences.get("favourite_activity")
    adjusted = False
    if current in peer_favourites:
        offset = npc_population._seed("preference", state.npc_id) % len(pool)
        for step in range(len(pool)):
            candidate = pool[(offset + step) % len(pool)]
            if candidate not in peer_favourites:
                preferences["favourite_activity"] = candidate
                adjusted = True
                break
    identity["preferences"] = preferences
    state.identity = identity
    return {"adjusted": adjusted, "preferences": preferences}


def routine_signature(state: Any) -> str:
    routine = state.routine or {}
    shape = [
        (str(segment.get("activity")), str(segment.get("place")), float(segment.get("from", 0.0)))
        for segment in routine.get("weekday") or []
    ]
    return hashlib.sha256(str(shape).encode("utf-8")).hexdigest()[:16]


def ensure_unique_routine(state: Any, peers: Sequence[Any]) -> Dict[str, Any]:
    """Make a daily routine distinguishable from peers without changing its shape."""
    signature = routine_signature(state)
    colliding = [peer for peer in peers if peer is not state and routine_signature(peer) == signature]
    if not colliding:
        return {"adjusted": False, "signature": signature}
    alternatives = ("park", "garden", "plaza", "cafe")
    changed: List[Dict[str, Any]] = []
    for segment in list((state.routine or {}).get("weekday") or []):
        if len(changed) >= 2:
            break
        if segment.get("activity") != "leisure":
            continue
        target = alternatives[(npc_population._seed("routine", state.npc_id) + len(changed)) % len(alternatives)]
        if target == segment.get("place"):
            continue
        npc_habits.evolve_routine(
            state, activity="leisure", place=target,
            from_hour=float(segment["from"]), to_hour=float(segment["to"]),
            days=("weekday",), reason="making the day my own", now=0.0,
        )
        changed.append({"from": segment.get("place"), "to": target, "window": [segment["from"], segment["to"]]})
    return {
        "adjusted": bool(changed), "changes": changed,
        "collided_with": [str(peer.npc_id) for peer in colliding],
        "signature": routine_signature(state),
    }


def assign_unique_occupation(state: Any, peers: Sequence[Any]) -> Dict[str, Any]:
    """Nudge an NPC toward an occupation that peers do not already share."""
    identity = dict(state.identity or {})
    career = dict(state.career or {})
    current = str(career.get("occupation") or identity.get("occupation") or "resident")
    counts: Dict[str, int] = {}
    for peer in peers:
        if peer is state:
            continue
        occupation = str((peer.career or {}).get("occupation") or (peer.identity or {}).get("occupation") or "")
        if occupation:
            counts[occupation] = counts.get(occupation, 0) + 1
    if counts.get(current, 0) <= 1:
        return {"changed": False, "occupation": current}
    candidates = sorted(set(OCCUPATIONS) - {occupation for occupation, count in counts.items() if count >= 2})
    if not candidates:
        return {"changed": False, "occupation": current}
    chosen = candidates[npc_population._seed("occupation", state.npc_id) % len(candidates)]
    identity["occupation"] = chosen
    state.identity = identity
    if career:
        career["occupation"] = chosen
        state.career = career
    return {"changed": True, "from": current, "occupation": chosen}


