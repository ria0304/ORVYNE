"""NPC 2.0 life simulation core.

A deterministic, persistent simulation of an inhabitant's life that does not
depend on the player who happens to be online. The per-NPC state lives in
``npc_life_states`` (world-scoped, see ``models_npc_life``) and every function
here is a pure transformation of that state plus explicit inputs, which keeps
it testable and reproducible.

Implemented here (roadmap sections in brackets):
  - persistent identity + reproducible procedural generation [1, 25]
  - multi-trait personality profile that drives behaviour [2]
  - typed memory with importance, decay, reinforcement, summarisation,
    context retrieval, witness/rumour distinction and sharing privacy [3]
  - emotional state with triggers, thresholds, recovery and contagion [4]
  - NPC-to-NPC and NPC-to-player relationship graph [5, 15]
  - routine-driven day with holidays, weekends and weather adjustments [1]
  - utility-based decision making with hysteresis, cooldowns, feasibility
    filtering and an explainable decision trace [17]
  - offline simulation with a bounded step budget and persisted life events [1, 30]
  - optimistic-concurrency versioning for multi-gateway safety [23]

There is deliberately no randomness: the same state and inputs always produce
the same outcome, so decisions can be replayed for debugging and two gateways
holding the same state converge instead of drifting.
"""
from __future__ import annotations

import hashlib
import math
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from ...app import database

# ── Vocabulary ────────────────────────────────────────────────────────────

TRAITS: Tuple[str, ...] = (
    "introversion", "confidence", "friendliness", "aggression", "patience",
    "curiosity", "intelligence", "empathy", "ambition", "generosity",
    "honesty", "humour", "competitiveness", "risk_tolerance",
    "emotional_stability", "trustfulness", "independence", "discipline",
    "impulsiveness", "adaptability",
)
# Extraversion is the inverse of introversion; it is exposed as a derived trait
# instead of being stored twice.

EMOTIONS: Tuple[str, ...] = (
    "happiness", "sadness", "anger", "fear", "excitement", "anxiety",
    "jealousy", "embarrassment", "frustration", "loneliness", "affection",
    "disappointment", "curiosity", "gratitude", "confidence", "exhaustion",
)

EMOTION_VALENCE: Dict[str, float] = {
    "happiness": 1.0, "sadness": -0.8, "anger": -0.7, "fear": -0.8,
    "excitement": 0.8, "anxiety": -0.6, "jealousy": -0.5, "embarrassment": -0.5,
    "frustration": -0.6, "loneliness": -0.7, "affection": 0.9,
    "disappointment": -0.6, "curiosity": 0.3, "gratitude": 0.8,
    "confidence": 0.7, "exhaustion": -0.4,
}

# How quickly each emotion returns to its personality baseline (per game hour).
EMOTION_DECAY_PER_HOUR: Dict[str, float] = {
    "happiness": 0.08, "sadness": 0.03, "anger": 0.09, "fear": 0.07,
    "excitement": 0.12, "anxiety": 0.05, "jealousy": 0.04, "embarrassment": 0.15,
    "frustration": 0.08, "loneliness": 0.03, "affection": 0.02,
    "disappointment": 0.04, "curiosity": 0.10, "gratitude": 0.06,
    "confidence": 0.04, "exhaustion": 0.06,
}

# Intensity at which an emotion becomes memorable and visible.
EMOTION_THRESHOLD = 0.65

MEMORY_KINDS: Tuple[str, ...] = (
    "episodic", "social", "emotional", "location", "event", "interaction",
    "relationship", "knowledge",
)

MEMORY_KIND_BASE_IMPORTANCE: Dict[str, float] = {
    "episodic": 0.30, "social": 0.45, "emotional": 0.60, "location": 0.25,
    "event": 0.55, "interaction": 0.40, "relationship": 0.50, "knowledge": 0.35,
}

MAX_MEMORIES = 120
MEMORY_FADE_STRENGTH = 0.05
MAX_RELATIONSHIP_HISTORY = 30
MAX_LIFE_HISTORY = 60

NEEDS: Tuple[str, ...] = ("energy", "hunger", "social", "hygiene", "fun")

# ── Activity catalogue ────────────────────────────────────────────────────
# need rates are per awake hour; 1.0 means "fully satisfied".
ACTIVITIES: Dict[str, Dict[str, Any]] = {
    "sleep": {"place": "home", "outdoor": False, "rates": {"energy": 0.16, "hunger": -0.010}},
    "eat": {"place": "cafe", "outdoor": False, "rates": {"hunger": 0.60, "fun": 0.03}},
    "work": {"place": "workplace", "outdoor": False, "rates": {"energy": -0.030, "hunger": -0.035, "social": -0.010, "fun": -0.010}},
    "socialize": {"place": "plaza", "outdoor": True, "rates": {"social": 0.28, "fun": 0.12, "energy": -0.020}},
    "leisure": {"place": "park", "outdoor": True, "rates": {"fun": 0.20, "energy": -0.010}},
    "hobby": {"place": "studio", "outdoor": False, "rates": {"fun": 0.22, "energy": -0.015}},
    "shop": {"place": "market", "outdoor": True, "rates": {"fun": 0.08, "energy": -0.020}},
    "chores": {"place": "home", "outdoor": False, "rates": {"hygiene": 0.20, "energy": -0.020}},
    "bathe": {"place": "home", "outdoor": False, "rates": {"hygiene": 0.80, "energy": -0.010}},
    "wander": {"place": "plaza", "outdoor": True, "rates": {"fun": 0.06, "energy": -0.020}},
    "help": {"place": "plaza", "outdoor": True, "rates": {"social": 0.10, "energy": -0.030}},
    "shelter": {"place": "home", "outdoor": False, "rates": {"energy": 0.02}},
    "celebrate": {"place": "plaza", "outdoor": True, "rates": {"fun": 0.15, "social": 0.10, "energy": -0.020}},
    "attend_event": {"place": "plaza", "outdoor": True, "rates": {"fun": 0.10, "social": 0.08}},
    "mourn": {"place": "home", "outdoor": False, "rates": {"fun": -0.020}},
    "idle": {"place": "home", "outdoor": False, "rates": {}},
}

REACTION_ACTIVITIES: Tuple[str, ...] = ("help", "shelter", "celebrate", "attend_event", "mourn")

# Hobbies are things NPCs do for their own sake. Each maps to a base activity
# for need effects, plus the traits it rewards and the feeling it produces.
HOBBIES: Dict[str, Dict[str, Any]] = {
    "exercise": {"place": "park", "activity": "leisure", "traits": ("discipline", "confidence"), "emotion": ("happiness", 0.10)},
    "running": {"place": "park", "activity": "leisure", "traits": ("discipline", "risk_tolerance"), "emotion": ("excitement", 0.12)},
    "cooking": {"place": "home", "activity": "eat", "traits": ("discipline", "curiosity"), "emotion": ("happiness", 0.14)},
    "reading": {"place": "home", "activity": "leisure", "traits": ("curiosity", "intelligence"), "emotion": ("curiosity", 0.12)},
    "gaming": {"place": "home", "activity": "leisure", "traits": ("competitiveness", "impulsiveness"), "emotion": ("excitement", 0.14)},
    "music": {"place": "studio", "activity": "hobby", "traits": ("curiosity", "humour"), "emotion": ("happiness", 0.12)},
    "dancing": {"place": "plaza", "activity": "socialize", "traits": ("extraversion", "impulsiveness"), "emotion": ("excitement", 0.16)},
    "painting": {"place": "studio", "activity": "hobby", "traits": ("curiosity", "patience"), "emotion": ("confidence", 0.10)},
    "photography": {"place": "garden", "activity": "wander", "traits": ("curiosity", "adaptability"), "emotion": ("curiosity", 0.14)},
    "swimming": {"place": "riverside", "activity": "leisure", "traits": ("risk_tolerance", "discipline"), "emotion": ("happiness", 0.12)},
    "sports": {"place": "park", "activity": "socialize", "traits": ("competitiveness", "friendliness"), "emotion": ("excitement", 0.15)},
    "sightseeing": {"place": "plaza", "activity": "wander", "traits": ("curiosity", "adaptability"), "emotion": ("curiosity", 0.12)},
    "watching_performances": {"place": "plaza", "activity": "leisure", "traits": ("humour", "empathy"), "emotion": ("happiness", 0.10)},
    "attending_events": {"place": "plaza", "activity": "socialize", "traits": ("extraversion", "curiosity"), "emotion": ("excitement", 0.12)},
    "visiting_friends": {"place": "cafe", "activity": "socialize", "traits": ("friendliness", "empathy"), "emotion": ("affection", 0.12)},
}

OUTDOOR_HOBBIES: Tuple[str, ...] = ("exercise", "running", "photography", "swimming", "sports", "sightseeing", "dancing")

BASE_NEED_DECAY_PER_HOUR: Dict[str, float] = {
    "energy": -0.008, "hunger": -0.020, "social": -0.012,
    "hygiene": -0.006, "fun": -0.010,
}

OUTDOOR_PLACES = ("plaza", "park", "garden", "market", "lane")

# Opening hours per place: (opens, closes). None means always open.
PLACE_HOURS: Dict[str, Optional[Tuple[float, float]]] = {
    "home": None, "plaza": None, "park": None, "garden": None,
    "cafe": (7.0, 22.0), "boutique": (9.0, 20.0), "market": (8.0, 19.0),
    "studio": (9.0, 21.0), "workplace": (8.0, 18.0), "school": (8.0, 16.0),
}

SOCIAL_EVENT_DELTAS: Dict[str, Tuple[float, float, float]] = {
    # (trust, respect, affection)
    "chat": (0.010, 0.005, 0.020),
    "help": (0.060, 0.080, 0.040),
    "gift": (0.020, 0.000, 0.070),
    "insult": (-0.120, -0.080, -0.100),
    "betrayal": (-0.350, -0.250, -0.300),
    "apology": (0.080, 0.030, 0.050),
    "promise_kept": (0.100, 0.080, 0.030),
    "promise_broken": (-0.180, -0.100, -0.080),
    "work_together": (0.040, 0.060, 0.010),
    "conflict": (-0.100, -0.060, -0.060),
    "reconcile": (0.100, 0.050, 0.080),
    "gossip": (0.010, 0.000, 0.010),
    "ignore": (-0.040, -0.010, -0.030),
}

RELATIONSHIP_TIERS: Tuple[Tuple[str, float, float], ...] = (
    ("close_friend", 0.70, 0.70),
    ("friend", 0.50, 0.45),
    ("acquaintance", 0.0, 0.0),
)


class NpcLifeConflict(RuntimeError):
    """Raised when a stale gateway copy tries to overwrite newer NPC state."""


# ── Small helpers ─────────────────────────────────────────────────────────

def _seed(*parts: Any) -> int:
    digest = hashlib.sha256("|".join(str(part) for part in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def _unit(*parts: Any) -> float:
    """Deterministic value in [0, 1)."""
    return (_seed(*parts) % 1_000_000) / 1_000_000.0


def _pick(options: Sequence[Any], seed: int) -> Any:
    if not options:
        return None
    return options[seed % len(options)]


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, float(value)))


def hour_of(t: float) -> float:
    return (float(t) % 1.0) * 24.0


def day_of(t: float) -> int:
    return int(math.floor(float(t)))


def _tokens(text: str) -> set[str]:
    return {word for word in "".join(ch if ch.isalnum() else " " for ch in text.lower()).split() if len(word) > 2}


# ── Personality and identity generation ──────────────────────────────────

def generate_personality(npc_id: str) -> Dict[str, float]:
    """Reproducible 20-trait profile; same id always yields the same person."""
    return {trait: round(_unit("npc-trait", npc_id, trait), 4) for trait in TRAITS}


def extraversion(personality: Dict[str, Any]) -> float:
    return 1.0 - float(personality.get("introversion", 0.5))


def generate_identity(
    npc_id: str,
    *,
    archetype: str = "resident",
    home_place: str = "plaza",
    personality: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Reproducible life profile from the same seed as the personality."""
    p = personality or generate_personality(npc_id)
    seed = _seed("npc-identity", npc_id)

    occupations = {
        "shopkeeper": ["shopkeeper", "vendor", "barista", "gallery host"],
        "shopper": ["student", "designer", "collector", "visitor"],
        "socialiser": ["artist", "gardener", "musician", "host"],
        "resident": ["teacher", "mechanic", "writer", "engineer"],
    }.get(archetype, ["resident"])

    interests_pool = [
        "walking", "music", "photography", "reading", "gardening", "cooking",
        "fashion", "chatting", "cycling", "painting", "board games", "dancing",
    ]
    values_pool = ["kindness", "craft", "community", "ambition", "calm", "honesty", "freedom", "family"]
    fears_pool = ["being ignored", "running out of money", "losing friends", "missing opportunities", "being stuck", "failing publicly"]
    beliefs_pool = ["people are mostly good", "hard work pays off", "everyone deserves a second chance", "quiet matters", "community outlasts trends"]

    wake_hour = round(clamp(7.0 + (0.5 - float(p["discipline"])) * 3.0 + float(p["introversion"]) * 0.5, 5.0, 10.0), 2)
    sleep_hour = round(clamp(22.0 + (1.0 - float(p["discipline"])) * 2.5 - float(p["introversion"]), 20.5, 26.0), 2)
    work_start = round(clamp(9.0 - float(p["discipline"]) * 1.5 + float(p["impulsiveness"]), 7.0, 11.0), 2)
    work_end = round(work_start + clamp(6.0 + float(p["ambition"]) * 3.0, 5.0, 10.0), 2)

    return {
        "npc_id": npc_id,
        "display_name": _pick(
            ["Ada", "Bram", "Cleo", "Dario", "Elif", "Fen", "Gia", "Hadi", "Iris", "Jae", "Kira", "Leo", "Mina", "Nico", "Oona", "Pax", "Quinn", "Rosa", "Sam", "Tavi", "Uma", "Vik", "Wren", "Yara", "Zane"],
            seed,
        ),
        "archetype": archetype,
        "home_place": home_place,
        "occupation": _pick(occupations, seed >> 3),
        "weekly_day_off": (seed >> 5) % 7,
        "birthday_day": (seed >> 9) % 28,
        "wake_hour": wake_hour,
        "sleep_hour": sleep_hour,
        "work_start": work_start,
        "work_end": work_end,
        "interests": [
            _pick(interests_pool, seed >> 1),
            _pick(interests_pool, seed >> 7),
            _pick(interests_pool, seed >> 13),
        ],
        "values": [_pick(values_pool, seed >> 2), _pick(values_pool, seed >> 11)],
        "beliefs": [_pick(beliefs_pool, seed >> 4)],
        "fears": [_pick(fears_pool, seed >> 6)],
        "insecurities": [
            "being the least prepared person in the room" if float(p["discipline"]) < 0.5 else "being seen as cold",
            "asking for help too late" if float(p["independence"]) > 0.6 else "depending on others",
        ],
        "preferences": {
            "favourite_activity": _pick(["reading", "music", "walking", "cooking", "chatting", "photography"], seed >> 8),
            "favourite_place": _pick(["cafe", "park", "studio", "market", "plaza"], seed >> 10),
            "favourite_food": _pick(["pastries", "noodles", "salad", "soup", "rice bowls"], seed >> 12),
        },
        "dislikes": [
            _pick(["loud arguments", "waiting in queues", "cold coffee", "small talk before noon"], seed >> 14),
        ],
        "boundaries": [
            "does not discuss private matters in public",
            "will not lend money twice for the same reason",
            "needs quiet after a long social day",
        ],
        "communication_style": {
            "directness": round(0.2 + float(p["honesty"]) * 0.7, 3),
            "formality": round(0.1 + float(p["discipline"]) * 0.5, 3),
            "verbosity": round(0.1 + extraversion(p) * 0.6, 3),
            "warmth": round(0.1 + float(p["friendliness"]) * 0.8, 3),
            "humour": round(float(p["humour"]), 3),
        },
        "decision_tendencies": {
            "speed": round(0.2 + float(p["impulsiveness"]) * 0.7, 3),
            "risk": round(float(p["risk_tolerance"]), 3),
            "social_weight": round(extraversion(p) * 0.6 + float(p["empathy"]) * 0.4, 3),
        },
        "voice": {
            "pitch": round(0.2 + float(p["confidence"]) * 0.6, 3),
            "pace": round(0.2 + float(p["impulsiveness"]) * 0.6, 3),
        },
    }


# ── Routine generation ────────────────────────────────────────────────────

def _seg(start: float, activity: str, place: str) -> Dict[str, Any]:
    return {"from": round(start % 24.0, 2), "activity": activity, "place": place}


def _normalise_plan(events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Turn (start, activity, place) anchors into gap-free 0-24 segments."""
    ordered = sorted(events, key=lambda e: e["from"])
    if not ordered or ordered[0]["from"] > 0.0:
        ordered = [_seg(0.0, "sleep", "home")] + ordered
    plan: List[Dict[str, Any]] = []
    for index, event in enumerate(ordered):
        start = event["from"]
        end = ordered[index + 1]["from"] if index + 1 < len(ordered) else 24.0
        if end <= start:
            continue
        plan.append({"from": start, "to": round(end, 2), "activity": event["activity"], "place": event["place"]})
    return plan


def generate_routine(
    identity: Dict[str, Any],
    personality: Dict[str, Any],
) -> Dict[str, Any]:
    """Weekly routine with wake/sleep, work, errands, leisure and social time."""
    wake = float(identity["wake_hour"])
    sleep = float(identity["sleep_hour"]) % 24.0
    work_start = float(identity["work_start"])
    work_end = min(21.0, float(identity["work_end"]))
    fav_place = str(identity["preferences"]["favourite_place"])
    ext = extraversion(personality)

    def weekday() -> List[Dict[str, Any]]:
        events = [
            _seg(0, "sleep", "home"),
            _seg(wake, "chores", "home"),
            _seg(wake + 1.0, "leisure", fav_place),
            _seg(work_start, "work", "workplace"),
            _seg(work_start + 4.0, "eat", "cafe"),
            _seg(work_start + 5.0, "work", "workplace"),
            _seg(work_end, "shop", "market"),
            _seg(work_end + 1.0, "eat", "cafe"),
            _seg(work_end + 2.0, "socialize" if ext > 0.5 else "leisure", "plaza" if ext > 0.5 else "park"),
            _seg(max(sleep - 1.5, work_end + 3.0), "leisure", "home"),
            _seg(sleep, "sleep", "home"),
        ]
        return _normalise_plan(events)

    def weekend() -> List[Dict[str, Any]]:
        events = [
            _seg(0, "sleep", "home"),
            _seg(wake + 0.5, "eat", "cafe"),
            _seg(wake + 1.5, "hobby", "studio"),
            _seg(wake + 4.0, "leisure", fav_place),
            _seg(wake + 6.0, "eat", "cafe"),
            _seg(wake + 7.0, "socialize" if ext > 0.4 else "leisure", "plaza" if ext > 0.4 else "park"),
            _seg(max(sleep - 2.0, wake + 9.0), "chores", "home"),
            _seg(sleep, "sleep", "home"),
        ]
        return _normalise_plan(events)

    def holiday() -> List[Dict[str, Any]]:
        return _normalise_plan([
            _seg(0, "sleep", "home"),
            _seg(wake + 1.0, "eat", "cafe"),
            _seg(wake + 2.0, "socialize", "plaza"),
            _seg(wake + 5.0, "leisure", "park"),
            _seg(wake + 7.0, "socialize", "plaza"),
            _seg(max(sleep - 1.5, wake + 9.0), "eat", "cafe"),
            _seg(sleep, "sleep", "home"),
        ])

    return {
        "weekday": weekday(),
        "weekend": weekend(),
        "holiday": holiday(),
        "weekend_days": [5, 6],
        "wake_hour": wake,
        "sleep_hour": sleep,
    }


def is_weekend(day_index: int, routine: Dict[str, Any]) -> bool:
    return (int(day_index) % 7) in {int(d) for d in routine.get("weekend_days", [5, 6])}


def is_holiday(day_index: int, identity: Dict[str, Any]) -> bool:
    return int(day_index) % 28 == int(identity.get("birthday_day", -1))


def _weather_adjust(segment: Dict[str, Any], weather: str) -> Dict[str, Any]:
    place = str(segment.get("place") or "home")
    activity = str(segment.get("activity") or "idle")
    if place not in OUTDOOR_PLACES:
        return segment
    if weather == "storm":
        return {**segment, "place": "home", "activity": "leisure" if activity in ("socialize", "wander") else activity}
    if weather == "rain":
        indoor = "cafe" if activity == "socialize" else "home"
        return {**segment, "place": indoor}
    return segment


def routine_at(state: Any, t: float) -> Dict[str, Any]:
    """Scheduled segment for a game time (day + fraction)."""
    routine = state.routine or {}
    day_index = day_of(t)
    hour = hour_of(t)
    plan: List[Dict[str, Any]]
    if is_holiday(day_index, state.identity or {}):
        plan = list(routine.get("holiday") or routine.get("weekend") or [])
        kind = "holiday"
    elif is_weekend(day_index, routine):
        plan = list(routine.get("weekend") or routine.get("weekday") or [])
        kind = "weekend"
    else:
        plan = list(routine.get("weekday") or [])
        kind = "weekday"
    current: Dict[str, Any] = plan[0] if plan else {"from": 0.0, "to": 24.0, "activity": "idle", "place": "home"}
    for segment in plan:
        if float(segment.get("from", 0.0)) <= hour:
            current = segment
    adjusted = _weather_adjust(current, str(getattr(state, "_weather", "clear") or "clear"))
    return {
        "activity": adjusted.get("activity", "idle"),
        "place": adjusted.get("place", "home"),
        "segment_start": float(current.get("from", 0.0)),
        "segment_end": float(current.get("to", 24.0)),
        "day_kind": kind,
    }


# ── Needs ────────────────────────────────────────────────────────────────

def initial_needs() -> Dict[str, float]:
    return {"energy": 0.8, "hunger": 0.7, "social": 0.6, "hygiene": 0.8, "fun": 0.6}


def apply_activity_effects(state: Any, activity: str, hours: float) -> None:
    """Advance needs for ``hours`` of an activity (deterministic)."""
    spec = ACTIVITIES.get(activity, ACTIVITIES["idle"])
    rates: Dict[str, float] = {name: BASE_NEED_DECAY_PER_HOUR[name] for name in NEEDS}
    if activity == "sleep":
        rates = {"energy": -0.005, "hunger": -0.010, "social": -0.002, "hygiene": -0.002, "fun": 0.0}
    for need, rate in (spec.get("rates") or {}).items():
        rates[need] = rates.get(need, 0.0) + float(rate)
    needs = dict(state.needs or {})
    for need in NEEDS:
        needs[need] = round(clamp(float(needs.get(need, 0.5)) + rates.get(need, 0.0) * hours), 4)
    state.needs = needs


# ── Emotions ─────────────────────────────────────────────────────────────

def baseline_emotions(personality: Dict[str, Any]) -> Dict[str, float]:
    p = personality
    ext = extraversion(p)
    return {
        "happiness": round(0.15 + 0.20 * float(p["emotional_stability"]) + 0.10 * ext, 4),
        "sadness": 0.02,
        "anger": round(0.02 + 0.08 * float(p["aggression"]), 4),
        "fear": round(0.02 + 0.10 * (1.0 - float(p["emotional_stability"])), 4),
        "excitement": round(0.05 + 0.10 * float(p["impulsiveness"]), 4),
        "anxiety": round(0.05 + 0.15 * (1.0 - float(p["emotional_stability"])), 4),
        "jealousy": round(0.02 + 0.05 * (1.0 - float(p["trustfulness"])), 4),
        "embarrassment": 0.01,
        "frustration": round(0.02 + 0.05 * float(p["aggression"]), 4),
        "loneliness": round(0.05 + 0.05 * (1.0 - ext), 4),
        "affection": round(0.10 + 0.20 * float(p["generosity"]), 4),
        "disappointment": 0.02,
        "curiosity": round(0.10 + 0.30 * float(p["curiosity"]), 4),
        "gratitude": round(0.05 + 0.10 * float(p["honesty"]), 4),
        "confidence": round(0.15 + 0.40 * float(p["confidence"]), 4),
        "exhaustion": 0.0,
    }


def mood_from_emotions(emotions: Dict[str, Any]) -> float:
    total = 0.0
    weight = 0.0
    for name, valence in EMOTION_VALENCE.items():
        intensity = float(emotions.get(name, 0.0) or 0.0)
        total += valence * intensity
        weight += intensity
    if weight <= 0.0:
        return 0.0
    return round(clamp(total / weight, -1.0, 1.0), 4)


def decay_emotions(state: Any, hours: float) -> None:
    """Exponential recovery toward the personality baseline (no random jumps)."""
    if hours <= 0:
        return
    baseline = baseline_emotions(state.personality or {})
    emotions = dict(state.emotions or {})
    for name in EMOTIONS:
        current = float(emotions.get(name, baseline[name]))
        base = float(baseline[name])
        rate = EMOTION_DECAY_PER_HOUR[name]
        emotions[name] = round(clamp(base + (current - base) * math.exp(-rate * hours)), 4)
    # Exhaustion is driven by unmet energy, not only by decay.
    energy = float((state.needs or {}).get("energy", 0.5))
    if energy < 0.3:
        emotions["exhaustion"] = round(clamp(emotions["exhaustion"] + (0.3 - energy) * 0.25 * hours), 4)
    state.emotions = emotions
    state.mood = mood_from_emotions(emotions)


def trigger_emotion(
    state: Any,
    emotion: str,
    amount: float,
    *,
    reason: str = "",
    now: Optional[float] = None,
    remember: bool = True,
) -> Dict[str, Any]:
    """Raise one emotion with personality-scaled reactivity.

    Strong emotions become emotional memories, and the event is returned so
    callers can log or display it. Nothing happens for unknown emotions.
    """
    if emotion not in EMOTIONS:
        return {"emotion": emotion, "applied": False}
    stability = float((state.personality or {}).get("emotional_stability", 0.5))
    reactivity = clamp(1.2 - 0.4 * stability, 0.6, 1.4)
    emotions = dict(state.emotions or {})
    before = float(emotions.get(emotion, 0.0))
    after = clamp(before + float(amount) * reactivity)
    emotions[emotion] = round(after, 4)
    state.emotions = emotions
    state.mood = mood_from_emotions(emotions)
    crossed = after >= EMOTION_THRESHOLD > before
    if crossed and remember and now is not None:
        valence = EMOTION_VALENCE.get(emotion, 0.0)
        remember_event(
            state,
            kind="emotional",
            content=f"Felt {emotion} when {reason or 'something happened'}.",
            day=now,
            importance=0.55 + abs(valence) * 0.2,
            valence=valence,
        )
    return {
        "emotion": emotion, "applied": True, "before": round(before, 4),
        "after": round(after, 4), "crossed_threshold": crossed, "reason": reason,
    }


def emotional_threshold(state: Any, emotion: str) -> float:
    """How much of an emotion this NPC tolerates before reacting."""
    p = state.personality or {}
    if emotion in ("anger", "frustration"):
        return round(clamp(0.7 - 0.25 * float(p.get("aggression", 0.5)) + 0.15 * float(p.get("patience", 0.5))), 4)
    if emotion in ("fear", "anxiety"):
        return round(clamp(0.55 + 0.2 * (1.0 - float(p.get("emotional_stability", 0.5)))), 4)
    return round(clamp(0.65 - 0.15 * float(p.get("patience", 0.5))), 4)


def emotional_contagion(state: Any, other_emotions: Dict[str, Any], *, hours: float = 1.0) -> Dict[str, float]:
    """Nearby strong emotions bleed into this NPC, scaled by empathy."""
    empathy = float((state.personality or {}).get("empathy", 0.5))
    emotions = dict(state.emotions or {})
    transferred: Dict[str, float] = {}
    for name in EMOTIONS:
        intensity = float(other_emotions.get(name, 0.0) or 0.0)
        if intensity < 0.4:
            continue
        amount = (intensity - 0.4) * empathy * 0.15 * hours
        if amount <= 0.001:
            continue
        emotions[name] = round(clamp(float(emotions.get(name, 0.0)) + amount), 4)
        transferred[name] = round(amount, 4)
    if transferred:
        state.emotions = emotions
        state.mood = mood_from_emotions(emotions)
    return transferred


def dominant_emotion(state: Any) -> str:
    baseline = baseline_emotions(state.personality or {})
    best_name = "happiness"
    best = -1.0
    for name in EMOTIONS:
        score = float((state.emotions or {}).get(name, 0.0)) - baseline[name]
        if score > best:
            best = score
            best_name = name
    return best_name


def express_emotion(state: Any) -> Dict[str, Any]:
    """What the NPC feels versus what they show.

    People mask negative emotions depending on stability, honesty and social
    context; the mask is a deterministic function of personality, not a coin
    flip.
    """
    felt = dominant_emotion(state)
    intensity = float((state.emotions or {}).get(felt, 0.0))
    p = state.personality or {}
    mask = 0.4 * float(p.get("emotional_stability", 0.5)) + 0.3 * (1.0 - float(p.get("honesty", 0.5))) + 0.2 * float(p.get("introversion", 0.5))
    hidden = EMOTION_VALENCE.get(felt, 0.0) < 0 and intensity < 0.8 and mask > 0.55
    return {
        "felt": felt,
        "intensity": round(intensity, 4),
        "shown": "composed" if hidden else felt,
        "hidden": hidden,
    }


# ── Memory ──────────────────────────────────────────────────────────────

def make_memory(
    *,
    kind: str,
    content: str,
    day: float,
    subject: str = "",
    participants: Iterable[str] = (),
    importance: float = 0.4,
    valence: float = 0.0,
    source: str = "witnessed",
    shareable: bool = False,
) -> Dict[str, Any]:
    """Build a memory record.

    ``source`` is ``witnessed`` for things the NPC saw itself, ``told`` for
    direct testimony and ``rumour`` for second-hand hearsay. Only witnessed
    memories may be claimed as personal experience.
    """
    people = list(dict.fromkeys(str(person) for person in participants))
    memory_id = hashlib.sha256(
        f"{kind}|{content}|{day}|{subject}|{','.join(people)}".encode("utf-8")
    ).hexdigest()[:16]
    return {
        "id": memory_id,
        "kind": kind if kind in MEMORY_KINDS else "episodic",
        "content": str(content)[:400],
        "subject": str(subject),
        "participants": people,
        "importance": round(clamp(importance), 4),
        "valence": round(clamp(valence, -1.0, 1.0), 4),
        "day": round(float(day), 4),
        "source": source if source in ("witnessed", "told", "rumour", "inferred") else "witnessed",
        "shareable": bool(shareable),
        "experienced": source == "witnessed",
        "base_strength": 1.0,
        "reinforced_at": round(float(day), 4),
        "reinforcements": 0,
        "last_recalled": round(float(day), 4),
    }


def memory_strength(memory: Dict[str, Any], now: float) -> float:
    importance = float(memory.get("importance", 0.4))
    age = max(0.0, float(now) - float(memory.get("reinforced_at", memory.get("day", now))))
    retention = math.exp(-age / (2.0 + 12.0 * importance))
    return clamp(float(memory.get("base_strength", 1.0)) * retention)


def remember(state: Any, memory: Dict[str, Any], *, now: Optional[float] = None) -> Dict[str, Any]:
    """Store a memory, reinforcing an identical one instead of duplicating it."""
    memories = [m for m in (state.memories or []) if isinstance(m, dict)]
    existing = next((m for m in memories if m.get("id") == memory.get("id")), None)
    if existing is not None:
        reinforce_memory(state, existing["id"], now=now if now is not None else float(memory.get("day", 0.0)))
        return {"stored": False, "reinforced": True, "memory_id": existing["id"]}

    p = state.personality or {}
    importance = float(memory.get("importance", 0.4))
    if memory.get("participants"):
        importance += 0.10 * float(p.get("empathy", 0.5))
    importance += 0.05 * abs(float(memory.get("valence", 0.0)))
    memory = {**memory, "importance": round(clamp(importance), 4)}
    memories.append(memory)
    if len(memories) > MAX_MEMORIES:
        memories.sort(key=lambda m: float(m.get("importance", 0.0)) * float(m.get("base_strength", 1.0)), reverse=True)
        memories = memories[:MAX_MEMORIES]
    state.memories = memories
    return {"stored": True, "reinforced": False, "memory_id": memory["id"]}


def remember_event(
    state: Any,
    *,
    kind: str,
    content: str,
    day: float,
    subject: str = "",
    participants: Iterable[str] = (),
    importance: Optional[float] = None,
    valence: float = 0.0,
    source: str = "witnessed",
    shareable: bool = False,
) -> Dict[str, Any]:
    base = MEMORY_KIND_BASE_IMPORTANCE.get(kind, 0.35)
    memory = make_memory(
        kind=kind,
        content=content,
        day=day,
        subject=subject,
        participants=participants,
        importance=base if importance is None else importance,
        valence=valence,
        source=source,
        shareable=shareable,
    )
    return remember(state, memory, now=day)


def reinforce_memory(state: Any, memory_id: str, *, now: float) -> bool:
    memories = [m for m in (state.memories or []) if isinstance(m, dict)]
    for memory in memories:
        if memory.get("id") != memory_id:
            continue
        memory["base_strength"] = round(min(1.5, float(memory.get("base_strength", 1.0)) + 0.25), 4)
        memory["reinforced_at"] = round(float(now), 4)
        memory["reinforcements"] = int(memory.get("reinforcements", 0)) + 1
        state.memories = memories
        return True
    return False


def recall(
    state: Any,
    context: str,
    *,
    now: float,
    limit: int = 5,
    kinds: Optional[Sequence[str]] = None,
) -> List[Dict[str, Any]]:
    """Context-based retrieval over this NPC's own memories.

    Scoring combines topic relevance, importance, current strength and
    recency; the result is deterministic and never includes memories that
    belong to someone else's private store.
    """
    query = _tokens(context)
    allowed = set(kinds) if kinds else None
    scored: List[Tuple[float, Dict[str, Any]]] = []
    for memory in state.memories or []:
        if not isinstance(memory, dict):
            continue
        if allowed is not None and memory.get("kind") not in allowed:
            continue
        haystack = _tokens(f"{memory.get('content', '')} {memory.get('subject', '')}")
        overlap = len(query & haystack) / len(query) if query else 0.0
        strength = memory_strength(memory, now)
        recency = math.exp(-max(0.0, now - float(memory.get("day", now))) / 7.0)
        score = (
            0.45 * overlap
            + 0.30 * float(memory.get("importance", 0.0))
            + 0.20 * strength
            + 0.05 * recency
        )
        scored.append((score, memory))
    scored.sort(key=lambda pair: (-pair[0], str(pair[1].get("id"))))
    recalled: List[Dict[str, Any]] = []
    touched = False
    for score, memory in scored[: max(0, int(limit))]:
        if score <= 0.0:
            continue
        memory["last_recalled"] = round(float(now), 4)
        recalled.append({**memory, "score": round(score, 4), "strength": round(memory_strength(memory, now), 4)})
        touched = True
    if touched:
        state.memories = [m for m in state.memories or [] if isinstance(m, dict)]
    return recalled


def decay_memories(state: Any, now: float) -> int:
    """Drop memories that faded below the retention floor; returns count kept."""
    kept = [
        m for m in (state.memories or [])
        if isinstance(m, dict) and memory_strength(m, now) >= MEMORY_FADE_STRENGTH
    ]
    state.memories = kept
    return len(kept)


def summarize_memories(
    state: Any,
    now: float,
    *,
    min_age_days: float = 2.0,
    group_size: int = 3,
) -> List[Dict[str, Any]]:
    """Merge clusters of old, faded memories of the same kind into summaries."""
    memories = [m for m in (state.memories or []) if isinstance(m, dict)]
    faded = [
        m for m in memories
        if (now - float(m.get("day", now))) >= min_age_days and memory_strength(m, now) < 0.35
    ]
    by_kind: Dict[str, List[Dict[str, Any]]] = {}
    for memory in faded:
        by_kind.setdefault(str(memory.get("kind", "episodic")), []).append(memory)
    summaries: List[Dict[str, Any]] = []
    for kind, group in by_kind.items():
        if len(group) < group_size:
            continue
        ids = [str(m.get("id")) for m in group]
        days = [float(m.get("day", now)) for m in group]
        summary = make_memory(
            kind=kind,
            content=f"{len(group)} older {kind} memories from days {int(min(days))}-{int(max(days))}.",
            day=max(days),
            importance=max(float(m.get("importance", 0.0)) for m in group) * 0.8,
            valence=sum(float(m.get("valence", 0.0)) for m in group) / len(group),
            source="inferred",
        )
        summary["summary_of"] = ids
        summary["base_strength"] = 0.55
        memories = [m for m in memories if m.get("id") not in ids] + [summary]
        summaries.append(summary)
    state.memories = memories
    return summaries


def share_memory(
    source_state: Any,
    target_state: Any,
    memory_id: str,
    *,
    now: float,
    as_rumour: bool = True,
) -> Optional[Dict[str, Any]]:
    """Share one memory with another NPC, honouring privacy.

    Private memories are never copied. Shared memories arrive as ``told`` or
    ``rumour`` with ``experienced=False`` and a weaker, valence-drifted form,
    so the receiver can never claim to have witnessed it.
    """
    origin = next(
        (m for m in (source_state.memories or []) if isinstance(m, dict) and m.get("id") == memory_id),
        None,
    )
    if origin is None or not origin.get("shareable"):
        return None
    distortion = 0.85 + 0.3 * _unit("rumour-distortion", source_state.npc_id, target_state.npc_id, memory_id)
    content = str(origin.get("content", ""))
    if as_rumour:
        content = f"I heard that {content[:1].lower()}{content[1:]}" if content else content
    shared = make_memory(
        kind=str(origin.get("kind", "social")),
        content=content,
        day=now,
        subject=str(origin.get("subject", "")),
        participants=[],
        importance=clamp(float(origin.get("importance", 0.4)) * 0.8 * distortion),
        valence=clamp(float(origin.get("valence", 0.0)) * 0.8 * distortion, -1.0, 1.0),
        source="rumour" if as_rumour else "told",
        shareable=False,
    )
    shared["origin_npc_id"] = str(source_state.npc_id)
    shared["told_by"] = str(source_state.npc_id)
    remember(target_state, shared, now=now)
    return shared


def describe_memory(memory: Dict[str, Any]) -> str:
    """First-person phrasing that never overclaims unexperienced memories."""
    content = str(memory.get("content", "")).strip()
    source = str(memory.get("source", "witnessed"))
    if source == "witnessed":
        return content
    if source == "told":
        return f"Someone told me {content[:1].lower()}{content[1:]}" if content else ""
    if source == "rumour":
        return f"I heard a rumour that {content[:1].lower()}{content[1:]}" if content else ""
    return f"I gathered that {content[:1].lower()}{content[1:]}" if content else ""


# ── Relationships ────────────────────────────────────────────────────────

def _new_relationship(*, entity_type: str = "npc", category: str = "social") -> Dict[str, Any]:
    return {
        "entity_type": entity_type,
        "category": category,
        "kind": "stranger",
        "trust": 0.30,
        "respect": 0.30,
        "affection": 0.20,
        "compatibility": 0.0,
        "interactions": 0,
        "last_interaction": None,
        "history": [],
    }


def relationship_kind(record: Dict[str, Any]) -> str:
    trust = float(record.get("trust", 0.0))
    respect = float(record.get("respect", 0.0))
    affection = float(record.get("affection", 0.0))
    interactions = int(record.get("interactions", 0))
    if trust < 0.20 and affection < 0.15:
        return "enemy"
    if trust < 0.30 and affection < 0.25:
        return "rival"
    if respect >= 0.55 and affection < 0.20 and trust < 0.50:
        return "rival"
    for name, min_trust, min_affection in RELATIONSHIP_TIERS:
        if trust >= min_trust and affection >= min_affection:
            if name == "acquaintance" and interactions == 0:
                return "stranger"
            return name
    return "stranger"


def ensure_relationship(
    state: Any,
    other_id: str,
    *,
    entity_type: str = "npc",
    category: str = "social",
    other_personality: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    relationships = dict(state.relationships or {})
    record = relationships.get(other_id)
    if not isinstance(record, dict):
        record = _new_relationship(entity_type=entity_type, category=category)
        if other_personality is not None:
            record["compatibility"] = personality_compatibility(state.personality or {}, other_personality)
        relationships[other_id] = record
        state.relationships = relationships
    return record


def personality_compatibility(a: Dict[str, Any], b: Dict[str, Any]) -> float:
    """Similarity in the traits that matter for getting along, in [-1, 1]."""
    keys = ("friendliness", "honesty", "empathy", "humour", "patience", "adaptability", "trustfulness")
    diffs = [abs(float(a.get(key, 0.5)) - float(b.get(key, 0.5))) for key in keys]
    similarity = 1.0 - (sum(diffs) / len(diffs))
    return round(clamp(2.0 * similarity - 1.0, -1.0, 1.0), 4)


def apply_social_event(
    state: Any,
    other_id: str,
    event: str,
    *,
    magnitude: float = 1.0,
    now: float = 0.0,
    note: str = "",
    entity_type: str = "npc",
    other_personality: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Apply one social event to a relationship and recompute its kind."""
    record = dict(ensure_relationship(
        state, other_id, entity_type=entity_type, other_personality=other_personality,
    ))
    deltas = SOCIAL_EVENT_DELTAS.get(event, (0.0, 0.0, 0.0))
    p = state.personality or {}
    positive = sum(deltas) > 0
    if positive:
        scale = 0.7 + 0.6 * float(p.get("trustfulness", 0.5))
    else:
        scale = 0.7 + 0.6 * float(p.get("aggression", 0.5))
    scale *= max(0.0, float(magnitude))
    record["trust"] = round(clamp(float(record.get("trust", 0.3)) + deltas[0] * scale), 4)
    record["respect"] = round(clamp(float(record.get("respect", 0.3)) + deltas[1] * scale), 4)
    record["affection"] = round(clamp(float(record.get("affection", 0.2)) + deltas[2] * scale), 4)
    record["interactions"] = int(record.get("interactions", 0)) + 1
    record["last_interaction"] = round(float(now), 4)
    history = list(record.get("history") or [])
    history.append({
        "day": round(float(now), 4), "event": event, "magnitude": float(magnitude),
        "note": str(note)[:200],
    })
    record["history"] = history[-MAX_RELATIONSHIP_HISTORY:]
    previous_kind = str(record.get("kind", "stranger"))
    record["kind"] = relationship_kind(record)
    relationships = dict(state.relationships or {})
    relationships[other_id] = record
    state.relationships = relationships
    return {
        "other_id": other_id, "event": event, "kind": record["kind"],
        "kind_changed": record["kind"] != previous_kind,
        "trust": record["trust"], "respect": record["respect"], "affection": record["affection"],
    }


def decay_relationships(state: Any, now: float, *, days_since: float = 1.0) -> List[Dict[str, Any]]:
    """Slowly drift neglected relationships back toward neutral."""
    relationships = dict(state.relationships or {})
    changes: List[Dict[str, Any]] = []
    for other_id, record in relationships.items():
        if not isinstance(record, dict):
            continue
        last = record.get("last_interaction")
        if last is None or now - float(last) < 3.0:
            continue
        updated = dict(record)
        for key in ("trust", "affection"):
            value = float(updated.get(key, 0.3))
            target = 0.3
            step = 0.004 * days_since
            # Neglect cools warm ties; it never manufactures warmth.
            if value > target:
                updated[key] = round(max(target, value - step), 4)
        previous = str(updated.get("kind", "stranger"))
        updated["kind"] = relationship_kind(updated)
        relationships[other_id] = updated
        if updated["kind"] != previous:
            changes.append({"other_id": other_id, "from": previous, "to": updated["kind"], "day": round(now, 3)})
    state.relationships = relationships
    return changes


def social_network(state: Any) -> Dict[str, Any]:
    """Compact view of this NPC's relationships for debugging and UI."""
    counts: Dict[str, int] = {}
    people: List[Dict[str, Any]] = []
    for other_id, record in (state.relationships or {}).items():
        if not isinstance(record, dict):
            continue
        kind = str(record.get("kind", "stranger"))
        counts[kind] = counts.get(kind, 0) + 1
        people.append({
            "id": other_id,
            "kind": kind,
            "category": record.get("category", "social"),
            "trust": round(float(record.get("trust", 0.0)), 3),
            "affection": round(float(record.get("affection", 0.0)), 3),
            "respect": round(float(record.get("respect", 0.0)), 3),
        })
    people.sort(key=lambda item: (-(item["trust"] + item["affection"]), item["id"]))
    return {"counts": counts, "people": people[:20]}


# ── Personal objectives, promises and intentions ────────────────────────

MAX_OBJECTIVES = 16
MAX_HABITS = 16
MAX_ROUTINE_CHANGES = 20


def _objective_entries(state: Any) -> List[Dict[str, Any]]:
    return [entry for entry in (state.objectives or []) if isinstance(entry, dict)]


def _store_objectives(state: Any, entries: Sequence[Dict[str, Any]]) -> None:
    state.objectives = [dict(entry) for entry in entries][-MAX_OBJECTIVES:]


def _objective_id(kind: str, title: str) -> str:
    return hashlib.sha256(f"{kind}|{title}".encode("utf-8")).hexdigest()[:12]


def _update_objective(state: Any, objective_id: str, **fields: Any) -> Dict[str, Any]:
    entries = _objective_entries(state)
    for entry in entries:
        if entry.get("id") != objective_id:
            continue
        entry.update(fields)
        _store_objectives(state, entries)
        return dict(entry)
    return {}


def set_objective(
    state: Any,
    title: str,
    *,
    kind: str = "personal",
    target: str = "",
    priority: float = 0.5,
    steps: float = 1.0,
    now: float = 0.0,
    reason: str = "",
) -> Dict[str, Any]:
    """Create (or reactivate) a personal goal in the bounded objective ledger."""
    entries = _objective_entries(state)
    objective_id = _objective_id(kind, title)
    existing = next((entry for entry in entries if entry.get("id") == objective_id), None)
    if existing is not None and existing.get("status") == "active":
        return {"created": False, "objective": dict(existing)}
    if existing is not None:
        existing.update({"status": "active", "updated": round(float(now), 4), "blocked_by": None})
        _store_objectives(state, entries)
        return {"created": False, "reactivated": True, "objective": dict(existing)}
    objective = {
        "id": objective_id,
        "kind": kind,
        "title": str(title)[:160],
        "target": str(target),
        "priority": round(clamp(priority), 4),
        "steps": max(0.001, float(steps)),
        "done": 0.0,
        "progress": 0.0,
        "status": "active",
        "reason": str(reason)[:200],
        "created": round(float(now), 4),
        "updated": round(float(now), 4),
        "blocked_by": None,
    }
    entries.append(objective)
    _store_objectives(state, entries)
    return {"created": True, "objective": dict(objective)}


def progress_objective(state: Any, objective_id: str, amount: float = 1.0, *, now: float = 0.0) -> Dict[str, Any]:
    """Advance one goal; reaching its step count completes it and records it."""
    entries = _objective_entries(state)
    for entry in entries:
        if entry.get("id") != objective_id or entry.get("status") != "active":
            continue
        entry["done"] = round(float(entry.get("done", 0.0)) + max(0.0, float(amount)), 4)
        entry["progress"] = round(clamp(float(entry["done"]) / float(entry.get("steps", 1.0))), 4)
        entry["updated"] = round(float(now), 4)
        completed = float(entry["progress"]) >= 1.0
        if completed:
            entry["status"] = "done"
            entry["completed"] = round(float(now), 4)
        _store_objectives(state, entries)
        if completed:
            remember_event(
                state, kind="event", content=f"Reached my goal: {entry['title']}.",
                day=now, importance=0.7, valence=0.6,
            )
            trigger_emotion(state, "confidence", 0.2, reason="a goal completed", now=now)
        return {
            "objective_id": objective_id, "progress": entry["progress"],
            "completed": completed, "status": entry["status"],
        }
    return {"objective_id": objective_id, "progress": 0.0, "completed": False, "status": "missing"}


def abandon_objective(state: Any, objective_id: str, *, reason: str = "", now: float = 0.0) -> Dict[str, Any]:
    """Give up on a goal deliberately; the reason is kept for later reflection."""
    entries = _objective_entries(state)
    for entry in entries:
        if entry.get("id") != objective_id or entry.get("status") != "active":
            continue
        entry["status"] = "abandoned"
        entry["abandoned_reason"] = str(reason)[:200]
        entry["updated"] = round(float(now), 4)
        _store_objectives(state, entries)
        remember_event(
            state, kind="event", content=f"Gave up on: {entry['title']} ({reason or 'moved on'}).",
            day=now, importance=0.45, valence=-0.3,
        )
        trigger_emotion(state, "disappointment", 0.15, reason="an abandoned goal", now=now)
        return {"objective_id": objective_id, "status": "abandoned"}
    return {"objective_id": objective_id, "status": "missing"}


def active_objectives(state: Any, *, kind: Optional[str] = None) -> List[Dict[str, Any]]:
    entries = [entry for entry in _objective_entries(state) if entry.get("status") == "active"]
    if kind is not None:
        entries = [entry for entry in entries if entry.get("kind") == kind]
    entries.sort(key=lambda entry: (-float(entry.get("priority", 0.5)), str(entry.get("id"))))
    return [dict(entry) for entry in entries]


def conflicting_objectives(state: Any) -> List[Dict[str, Any]]:
    """Groups of active goals that compete for the same target or resource."""
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for entry in active_objectives(state):
        target = str(entry.get("target") or "")
        if target:
            groups.setdefault(target, []).append(entry)
    return [
        {"target": target, "objective_ids": [entry["id"] for entry in group], "titles": [entry["title"] for entry in group]}
        for target, group in groups.items() if len(group) > 1
    ]


def resolve_objective_conflicts(state: Any, *, now: float = 0.0) -> Dict[str, Any]:
    """Highest priority wins; the rest are marked blocked instead of all pursued."""
    conflicts = conflicting_objectives(state)
    entries = _objective_entries(state)
    by_id = {str(entry.get("id")): entry for entry in entries}
    resolved: List[Dict[str, Any]] = []
    for conflict in conflicts:
        ordered = sorted(
            (by_id[oid] for oid in conflict["objective_ids"] if oid in by_id),
            key=lambda entry: (-float(entry.get("priority", 0.5)), str(entry.get("id"))),
        )
        if not ordered:
            continue
        winner = ordered[0]
        for loser in ordered[1:]:
            loser["blocked_by"] = winner["id"]
            loser["updated"] = round(float(now), 4)
            resolved.append({"objective": loser["id"], "blocked_by": winner["id"], "target": conflict["target"]})
    if resolved:
        _store_objectives(state, entries)
    return {"conflicts": conflicts, "resolved": resolved}


def review_objectives(state: Any, *, now: float = 0.0, stale_days: float = 30.0) -> List[Dict[str, Any]]:
    """Abandon goals that stopped moving or stayed blocked for too long."""
    dropped: List[Dict[str, Any]] = []
    for entry in active_objectives(state):
        age = float(now) - float(entry.get("updated", entry.get("created", now)))
        if float(entry.get("progress", 0.0)) <= 0.0 and age >= stale_days:
            dropped.append(abandon_objective(state, str(entry["id"]), reason="it stopped mattering", now=now))
        elif entry.get("blocked_by") and age >= stale_days / 3.0:
            dropped.append(abandon_objective(state, str(entry["id"]), reason="blocked for too long", now=now))
    return dropped


def assess_risk(state: Any, action: str, *, stakes: float = 0.5, now: float = 0.0) -> Dict[str, Any]:
    """Estimate the risk of an action against this NPC's appetite for it."""
    p = state.personality or {}
    emotions = state.emotions or {}
    query = _tokens(action)
    failures = 0
    for memory in state.memories or []:
        if not isinstance(memory, dict):
            continue
        if float(memory.get("valence", 0.0)) < -0.3 and query & _tokens(str(memory.get("content", ""))):
            failures += 1
    risk = clamp(float(stakes) * (0.55 + 0.10 * min(5, failures)))
    appetite = clamp(
        0.45 * float(p.get("risk_tolerance", 0.5))
        + 0.20 * float(p.get("confidence", 0.5))
        + 0.15 * float(p.get("ambition", 0.5))
        - 0.20 * float(emotions.get("anxiety", 0.0))
        - 0.10 * float(emotions.get("fear", 0.0))
        + 0.10 * clamp(float(state.mood or 0.0), -1.0, 1.0)
    )
    return {
        "action": action, "risk": round(risk, 4), "appetite": round(appetite, 4),
        "proceed": bool(appetite >= risk * 0.8), "past_failures": failures,
    }


def assess_opportunity(state: Any, opportunity: Dict[str, Any], *, now: float = 0.0) -> Dict[str, Any]:
    """Weigh an opportunity by value, goal relevance, curiosity and risk."""
    title = str(opportunity.get("title") or opportunity.get("kind") or "opportunity")
    value = clamp(float(opportunity.get("value", 0.5)))
    stakes = clamp(float(opportunity.get("stakes", 0.3)))
    risk = assess_risk(state, title, stakes=stakes, now=now)
    query = _tokens(title)
    match = 0.0
    for objective in active_objectives(state):
        if query & _tokens(f"{objective.get('title', '')} {objective.get('target', '')}"):
            match = max(match, float(objective.get("priority", 0.5)))
    curiosity = float((state.personality or {}).get("curiosity", 0.5))
    score = value * (0.6 + 0.4 * match) * (0.7 + 0.3 * curiosity) - 0.3 * risk["risk"]
    return {
        "opportunity": title, "value": round(value, 4), "goal_match": round(match, 4),
        "score": round(score, 4), "pursue": bool(score > 0.1 and risk["proceed"]), "risk": risk,
    }


# ── Intentions: remembering where you were going ───────────────────────

def remember_intention(
    state: Any,
    *,
    activity: str,
    place: str,
    until: Optional[float] = None,
    reason: str = "",
    now: float = 0.0,
) -> Dict[str, Any]:
    routine = dict(state.routine or {})
    routine["intention"] = {
        "activity": str(activity),
        "place": str(place),
        "until": None if until is None else round(float(until), 4),
        "reason": str(reason)[:200],
        "saved": round(float(now), 4),
    }
    state.routine = routine
    return dict(routine["intention"])


def current_intention(state: Any) -> Optional[Dict[str, Any]]:
    intention = (state.routine or {}).get("intention")
    return dict(intention) if isinstance(intention, dict) else None


def clear_intention(state: Any) -> Optional[Dict[str, Any]]:
    routine = dict(state.routine or {})
    intention = routine.pop("intention", None)
    state.routine = routine
    return dict(intention) if isinstance(intention, dict) else None


def interrupt_activity(
    state: Any,
    *,
    now: float,
    reason: str = "",
    reaction: Optional[str] = None,
    place: Optional[str] = None,
) -> Dict[str, Any]:
    """Pause what the NPC was doing, saving it so it can be resumed."""
    previous = {
        "activity": str(state.current_activity or "idle"),
        "place": str(state.current_place or "home"),
    }
    intention = remember_intention(
        state, activity=previous["activity"], place=previous["place"],
        until=float(state.activity_until or now), reason=reason, now=now,
    )
    if reaction is not None:
        state.current_activity = str(reaction)
        state.current_place = str(place or _default_place(state, reaction))
        state.activity_started_at = float(now)
        state.activity_until = round(float(now) + _activity_duration(reaction, state.personality or {}) / 24.0, 4)
    return {"interrupted": previous, "intention": intention, "reaction": reaction}


def resume_intention(state: Any, *, now: float) -> Dict[str, Any]:
    """Return to the saved plan after an interruption, if it is still feasible."""
    intention = current_intention(state)
    if intention is None:
        return {"resumed": False, "reason": "no saved intention"}
    hour = hour_of(now)
    place = str(intention.get("place") or "home")
    if place != "home" and not _place_available(place, hour):
        return {"resumed": False, "reason": f"{place} is closed"}
    activity = str(intention.get("activity") or "idle")
    state.current_activity = activity
    state.current_place = place
    state.activity_started_at = float(now)
    state.activity_until = round(float(now) + _activity_duration(activity, state.personality or {}) / 24.0, 4)
    clear_intention(state)
    history = list(state.history or [])
    history.append({"day": round(float(now), 3), "kind": "intention_resumed", "activity": activity, "place": place})
    state.history = history[-MAX_LIFE_HISTORY:]
    return {"resumed": True, "activity": activity, "place": place}


# ── Reacting to events ──────────────────────────────────────────────────

def _classify_event(event: str) -> Dict[str, Any]:
    text = str(event).lower()
    if any(word in text for word in ("fire", "accident", "collapse", "emergency", "danger", "injur", "storm", "flood")):
        return {"valence": -0.8, "emotion": "fear", "danger": True}
    if any(word in text for word in ("argument", "fight", "conflict", "insult", "theft", "stolen")):
        return {"valence": -0.5, "emotion": "anger", "danger": False}
    if any(word in text for word in ("loss", "died", "death", "sick", "hospital", "bad news")):
        return {"valence": -0.7, "emotion": "sadness", "danger": False}
    if any(word in text for word in ("festival", "celebration", "party", "concert", "opening", "market day", "parade")):
        return {"valence": 0.7, "emotion": "excitement", "danger": False}
    if any(word in text for word in ("won", "prize", "promotion", "good news", "birth")):
        return {"valence": 0.6, "emotion": "happiness", "danger": False}
    return {"valence": 0.0, "emotion": "curiosity", "danger": False}


def react_to_event(state: Any, *, event: str, severity: float = 0.5, now: float, place: str = "") -> Dict[str, Any]:
    """Respond to something unexpected: feel, decide, maybe drop everything.

    The reaction is a deterministic function of personality (bravery for
    danger, extraversion for celebrations) and event severity; a strong event
    interrupts the current activity but saves it as an intention first.
    """
    classification = _classify_event(event)
    p = state.personality or {}
    severity = clamp(severity)
    attention = clamp(0.4 + 0.4 * float(p.get("curiosity", 0.5)) + 0.2 * severity)
    emotion_result = trigger_emotion(
        state, classification["emotion"], severity * attention, reason=event, now=now,
    )
    if classification["danger"]:
        bravery = clamp(
            0.45 * float(p.get("confidence", 0.5))
            + 0.35 * float(p.get("emotional_stability", 0.5))
            + 0.20 * float(p.get("empathy", 0.5))
        )
        response = "help" if bravery >= 0.55 and severity >= 0.4 else "shelter"
    elif classification["valence"] >= 0.5:
        response = "celebrate" if extraversion(p) >= 0.5 else "attend_event"
    elif classification["valence"] <= -0.5:
        response = "mourn"
    else:
        response = "attend_event" if extraversion(p) >= 0.5 else "wander"
    interrupted = False
    if severity >= 0.4 and state.current_activity not in REACTION_ACTIVITIES:
        interrupt_activity(state, now=now, reason=f"reacted to {event}", reaction=response, place=place or None)
        interrupted = True
    remember_event(
        state, kind="event", content=f"Witnessed: {event}", day=now,
        importance=round(0.4 + 0.3 * severity, 4), valence=classification["valence"],
    )
    return {
        "event": event, "emotion": emotion_result, "response": response,
        "interrupted": interrupted, "valence": classification["valence"],
    }


def consider_local_event(
    state: Any,
    event: Dict[str, Any],
    *,
    now: float,
    distance: float = 0.0,
) -> Dict[str, Any]:
    """Decide whether to attend a local event, and remember to go if so."""
    title = str(event.get("title") or event.get("kind") or "a local event")
    place = str(event.get("place") or "plaza")
    classification = _classify_event(title)
    p = state.personality or {}
    social_gap = 1.0 - float((state.needs or {}).get("social", 1.0))
    pull = (
        0.45 * extraversion(p)
        + 0.25 * float(p.get("curiosity", 0.5))
        + 0.30 * clamp(social_gap)
        - 0.25 * clamp(float(distance) / 10.0)
    )
    pull += 0.15 if classification["valence"] > 0 else -0.10
    attend = pull >= 0.45
    if attend:
        activity = "attend_event" if classification["valence"] >= 0 else "mourn"
        remember_intention(
            state, activity=activity, place=place,
            reason=f"wanted to see {title}", now=now,
        )
        trigger_emotion(
            state, "excitement" if classification["valence"] >= 0 else "sadness",
            0.15, reason=title, now=now,
        )
    else:
        trigger_emotion(state, "disappointment", 0.05, reason=f"skipped {title}", now=now, remember=False)
    remember_event(
        state, kind="event", content=f"Heard about {title}.", day=now,
        importance=0.35, valence=classification["valence"],
    )
    return {"event": title, "attend": attend, "pull": round(pull, 4), "place": place}


# ── Habits and routine evolution ───────────────────────────────────────

def _habit_entries(state: Any) -> List[Dict[str, Any]]:
    return [entry for entry in ((state.routine or {}).get("habits") or []) if isinstance(entry, dict)]


def _store_habits(state: Any, habits: Sequence[Dict[str, Any]]) -> None:
    routine = dict(state.routine or {})
    routine["habits"] = [dict(entry) for entry in habits][-MAX_HABITS:]
    state.routine = routine


def record_habit(state: Any, activity: str, *, hour: float, place: str = "", now: float = 0.0, amount: float = 0.08) -> Dict[str, Any]:
    """Strengthen the habit for doing ``activity`` around this hour."""
    habits = _habit_entries(state)
    bucket = int(float(hour)) % 24
    entry = next(
        (item for item in habits if item.get("activity") == activity and int(item.get("hour", -1)) == bucket),
        None,
    )
    if entry is None:
        entry = {
            "activity": activity, "hour": bucket, "place": place, "strength": 0.0,
            "occurrences": 0, "formed": round(float(now), 4), "last": round(float(now), 4),
        }
        habits.append(entry)
    entry["strength"] = round(clamp(float(entry["strength"]) + float(amount) * (1.0 - float(entry["strength"]))), 4)
    entry["occurrences"] = int(entry.get("occurrences", 0)) + 1
    entry["last"] = round(float(now), 4)
    if place:
        entry["place"] = place
    _store_habits(state, habits)
    return dict(entry)


def habit_strength(state: Any, activity: str, hour: float) -> float:
    """How strongly this NPC habitually does ``activity`` at this hour."""
    bucket = int(float(hour)) % 24
    best = 0.0
    for entry in _habit_entries(state):
        if entry.get("activity") != activity:
            continue
        recorded = int(entry.get("hour", 0))
        distance = min((bucket - recorded) % 24, (recorded - bucket) % 24)
        proximity = 1.0 if distance == 0 else max(0.0, 1.0 - distance / 3.0)
        best = max(best, float(entry.get("strength", 0.0)) * proximity)
    return round(best, 4)


def decay_habits(state: Any, *, days: float = 1.0, now: float = 0.0) -> int:
    kept: List[Dict[str, Any]] = []
    for entry in _habit_entries(state):
        idle = max(0.0, float(now) - float(entry.get("last", now)))
        strength = float(entry.get("strength", 0.0)) - (0.02 * days if idle >= 2.0 else 0.0)
        if strength >= 0.05:
            kept.append({**entry, "strength": round(strength, 4)})
    _store_habits(state, kept)
    return len(kept)


def drop_habit(state: Any, activity: str) -> bool:
    habits = _habit_entries(state)
    kept = [entry for entry in habits if entry.get("activity") != activity]
    _store_habits(state, kept)
    return len(kept) != len(habits)


def _merge_plan(plan: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    merged: List[Dict[str, Any]] = []
    for segment in sorted(plan, key=lambda item: float(item.get("from", 0.0))):
        if (
            merged
            and merged[-1]["activity"] == segment["activity"]
            and merged[-1]["place"] == segment["place"]
            and float(merged[-1]["to"]) == float(segment["from"])
        ):
            merged[-1]["to"] = segment["to"]
        else:
            merged.append(dict(segment))
    return merged


def evolve_routine(
    state: Any,
    *,
    activity: str,
    place: str,
    from_hour: float,
    to_hour: float,
    days: Sequence[str] = ("weekday",),
    reason: str = "",
    now: float = 0.0,
) -> Dict[str, Any]:
    """Replace a time window in the routine: a new job, hobby or social group."""
    if float(to_hour) <= float(from_hour):
        return {"changed": [], "reason": "empty window"}
    routine = dict(state.routine or {})
    changed: List[str] = []
    for day in days:
        plan = list(routine.get(day) or [])
        if not plan:
            continue
        rebuilt: List[Dict[str, Any]] = []
        for segment in plan:
            start, end = float(segment["from"]), float(segment["to"])
            if end <= from_hour or start >= to_hour:
                rebuilt.append(dict(segment))
                continue
            if start < from_hour:
                rebuilt.append({**segment, "to": from_hour})
            if end > to_hour:
                rebuilt.append({**segment, "from": to_hour})
        rebuilt.append({"from": round(float(from_hour), 2), "to": round(float(to_hour), 2), "activity": activity, "place": place})
        routine[day] = _merge_plan(rebuilt)
        changed.append(day)
    if not changed:
        return {"changed": [], "reason": "no routine days matched"}
    changes = list(routine.get("changes") or [])
    changes.append({
        "day": round(float(now), 4), "kind": "develop", "activity": activity, "place": place,
        "window": [round(float(from_hour), 2), round(float(to_hour), 2)], "days": changed,
        "reason": str(reason)[:200],
    })
    routine["changes"] = changes[-MAX_ROUTINE_CHANGES:]
    state.routine = routine
    remember_event(
        state, kind="event", content=f"My routine changed: {reason or activity}.",
        day=now, importance=0.5, valence=0.2,
    )
    return {"changed": changed, "routine_changes": len(routine["changes"])}


def abandon_routine(state: Any, activity: str, *, now: float = 0.0, reason: str = "") -> Dict[str, Any]:
    """Retire an old routine entirely and forget the matching habit."""
    routine = dict(state.routine or {})
    touched = 0
    for day in ("weekday", "weekend", "holiday"):
        plan: List[Dict[str, Any]] = []
        for segment in routine.get(day) or []:
            if segment.get("activity") == activity:
                plan.append({**segment, "activity": "leisure", "place": "home"})
                touched += 1
            else:
                plan.append(dict(segment))
        routine[day] = _merge_plan(plan)
    if touched == 0:
        return {"abandoned": False, "reason": "no such routine"}
    changes = list(routine.get("changes") or [])
    changes.append({"day": round(float(now), 4), "kind": "abandon", "activity": activity, "reason": str(reason)[:200]})
    routine["changes"] = changes[-MAX_ROUTINE_CHANGES:]
    state.routine = routine
    dropped_habit = drop_habit(state, activity)
    remember_event(
        state, kind="event", content=f"I stopped my old routine: {activity} ({reason or 'time to move on'}).",
        day=now, importance=0.5, valence=-0.1,
    )
    return {"abandoned": True, "segments": touched, "habit_dropped": dropped_habit}


# ── Hobbies ─────────────────────────────────────────────────────────────

def available_hobbies() -> List[str]:
    return sorted(HOBBIES)


def _trait_value(personality: Dict[str, Any], trait: str) -> float:
    if trait == "extraversion":
        return extraversion(personality)
    return float(personality.get(trait, 0.5))


def choose_hobby(state: Any, *, now: float, weather: str = "clear") -> str:
    """Pick the hobby that best fits interests, personality, mood and weather."""
    identity = state.identity or {}
    personality = state.personality or {}
    emotions = state.emotions or {}
    interests = " ".join(str(item) for item in identity.get("interests") or []).lower()
    needs = state.needs or {}
    best_name = "reading"
    best_score = -1.0
    for hobby, spec in HOBBIES.items():
        score = 0.1
        if hobby.replace("_", " ") in interests or any(word in interests for word in hobby.split("_")):
            score += 0.5
        traits = [_trait_value(personality, trait) for trait in spec["traits"]]
        score += 0.3 * (sum(traits) / len(traits))
        emotion, _amount = spec["emotion"]
        score += 0.15 * float(emotions.get(emotion, 0.0))
        if hobby in OUTDOOR_HOBBIES and weather in ("rain", "storm"):
            score -= 0.5
        if spec["activity"] == "socialize":
            score += 0.4 * (1.0 - float(needs.get("social", 1.0)))
        if spec["activity"] == "eat":
            score += 0.3 * (1.0 - float(needs.get("hunger", 1.0)))
        if float(needs.get("energy", 1.0)) < 0.3 and hobby in ("running", "sports", "swimming"):
            score -= 0.6
        # Deterministic tie-break keeps the choice stable for identical states.
        score += _unit("hobby", state.npc_id, hobby) * 0.01
        if score > best_score:
            best_score = score
            best_name = hobby
    return best_name


def pursue_hobby(state: Any, hobby: str, *, hours: float = 1.0, now: float, companions: Sequence[Any] = ()) -> Dict[str, Any]:
    """Spend time on a hobby: needs, feeling, practice and a memory."""
    spec = HOBBIES.get(str(hobby))
    if spec is None:
        return {"pursued": False, "reason": "unknown-hobby"}
    hours = max(0.0, float(hours))
    apply_activity_effects(state, str(spec["activity"]), hours)
    emotion, amount = spec["emotion"]
    trigger_emotion(state, str(emotion), float(amount) * hours, reason=f"{hobby} time", now=now)
    practice = [dict(entry) for entry in ((state.routine or {}).get("hobby_practice") or []) if isinstance(entry, dict)]
    entry = next((item for item in practice if item.get("hobby") == hobby), None)
    if entry is None:
        entry = {"hobby": hobby, "sessions": 0, "hours": 0.0, "first": round(float(now), 4)}
        practice.append(entry)
    entry["sessions"] = int(entry.get("sessions", 0)) + 1
    entry["hours"] = round(float(entry.get("hours", 0.0)) + hours, 3)
    entry["last"] = round(float(now), 4)
    routine = dict(state.routine or {})
    routine["hobby_practice"] = sorted(practice, key=lambda item: str(item.get("hobby")))[:len(HOBBIES)]
    state.routine = routine
    remember_event(
        state, kind="event", content=f"Spent {hours:g}h on {hobby.replace('_', ' ')}.",
        day=now, importance=0.35, valence=EMOTION_VALENCE.get(str(emotion), 0.0),
    )
    social: Optional[Dict[str, Any]] = None
    if spec["activity"] == "socialize" and companions:
        other = companions[0]
        social = npc_interaction(state, other, kind="chat", now=now, note=f"{hobby} together")
    return {
        "pursued": True, "hobby": hobby, "place": spec["place"], "hours": hours,
        "sessions": entry["sessions"], "social": social,
    }


def hobby_practice(state: Any) -> List[Dict[str, Any]]:
    return [dict(entry) for entry in ((state.routine or {}).get("hobby_practice") or []) if isinstance(entry, dict)]


# ── Memory helpers for specific kinds of remembering ────────────────────

def remember_location_visit(state: Any, place: str, *, now: float, note: str = "") -> Dict[str, Any]:
    """Location-based memory: what this place means to this NPC."""
    return remember_event(
        state, kind="location", content=note or f"Spent time at the {place}.",
        day=now, subject=str(place), importance=0.3,
    )


def make_promise(state: Any, *, to_id: str, what: str, due: Optional[float] = None, now: float) -> Dict[str, Any]:
    """Store a promise as a tracked goal plus a social memory."""
    result = set_objective(
        state, f"Keep my promise to {to_id}: {what}", kind="promise",
        target=str(to_id), priority=0.7, now=now, reason="a promise",
    )
    objective = result["objective"]
    if due is not None:
        objective = _update_objective(state, objective["id"], due=round(float(due), 4))
    remember_event(
        state, kind="social", content=f"Promised {to_id}: {what}", day=now,
        subject=str(to_id), participants=[str(to_id)], importance=0.6,
        valence=0.3, shareable=False,
    )
    return {"objective": objective, "due": None if due is None else round(float(due), 4)}


def settle_promise(state: Any, promise_id: str, *, kept: bool, now: float, note: str = "") -> Dict[str, Any]:
    """Mark a promise kept or broken and let the relationship feel it."""
    entry = _update_objective(
        state, promise_id, status="done" if kept else "abandoned",
        outcome="kept" if kept else "broken", updated=round(float(now), 4),
    )
    if not entry:
        return {"promise_id": promise_id, "settled": False}
    other = str(entry.get("target", ""))
    if other:
        apply_social_event(state, other, "promise_kept" if kept else "promise_broken", now=now)
    trigger_emotion(
        state, "confidence" if kept else "disappointment",
        0.2 if kept else 0.3, reason="a promise kept" if kept else "a broken promise", now=now,
    )
    remember_event(
        state, kind="social",
        content=f"{'Kept' if kept else 'Broke'} my promise to {other}: {note or entry.get('title', '')}",
        day=now, subject=other, participants=[other] if other else (),
        importance=0.6, valence=0.4 if kept else -0.5,
    )
    return {"promise_id": promise_id, "settled": True, "kept": kept, "to": other}


def open_promises(state: Any, *, other_id: Optional[str] = None) -> List[Dict[str, Any]]:
    promises = active_objectives(state, kind="promise")
    if other_id is not None:
        promises = [entry for entry in promises if entry.get("target") == str(other_id)]
    return promises


def remember_player_decision(
    state: Any,
    *,
    player_id: str,
    decision: str,
    outcome: str = "",
    now: float,
) -> Dict[str, Any]:
    """Remember a choice the player made so later dialogue can reference it."""
    valence = 0.3 if outcome in ("good", "kept", "helped") else (-0.3 if outcome in ("bad", "broken", "harmed") else 0.0)
    result = remember_event(
        state, kind="interaction",
        content=f"The player decided: {decision}" + (f" ({outcome})" if outcome else ""),
        day=now, subject=str(player_id), participants=[str(player_id)],
        importance=0.5, valence=valence, shareable=False,
    )
    memories = [memory for memory in (state.memories or []) if isinstance(memory, dict)]
    for memory in memories:
        if memory.get("id") == result["memory_id"]:
            memory["player_decision"] = {
                "player": str(player_id), "decision": str(decision)[:200],
                "outcome": str(outcome), "day": round(float(now), 4),
            }
    state.memories = memories
    return result


def recall_player_decisions(state: Any, *, player_id: Optional[str] = None, limit: int = 5) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    for memory in state.memories or []:
        if not isinstance(memory, dict):
            continue
        record = memory.get("player_decision")
        if not isinstance(record, dict):
            continue
        if player_id is not None and record.get("player") != str(player_id):
            continue
        entries.append(dict(record))
    entries.sort(key=lambda record: -float(record.get("day", 0.0)))
    return entries[: max(0, int(limit))]


def remember_friend_event(
    state: Any,
    *,
    friend_id: str,
    what: str,
    now: float,
    valence: float = 0.3,
) -> Dict[str, Any]:
    """Events involving friends matter more the closer the friendship is."""
    record = (state.relationships or {}).get(friend_id)
    affection = float(record.get("affection", 0.1)) if isinstance(record, dict) else 0.1
    return remember_event(
        state, kind="social", content=f"{what} ({friend_id})", day=now,
        subject=str(friend_id), participants=[str(friend_id)],
        importance=round(0.35 + 0.4 * affection, 4), valence=valence, shareable=True,
    )


# ── Memory and goal influences on decisions ────────────────────────────

def _objective_bias(state: Any, activity: str, place: str) -> float:
    query = _tokens(f"{activity} {place}")
    total = 0.0
    for objective in active_objectives(state):
        if query & _tokens(f"{objective.get('title', '')} {objective.get('target', '')} {objective.get('kind', '')}"):
            total += 0.2 * float(objective.get("priority", 0.5))
    return round(min(0.4, total), 4)


def _memory_bias(state: Any, activity: str, now: float) -> float:
    hits = recall(state, activity, now=now, limit=2)
    if not hits:
        return 0.0
    total = sum(float(hit.get("valence", 0.0)) * float(hit.get("importance", 0.0)) for hit in hits)
    return round(clamp(total * 0.15, -0.2, 0.2), 4)


# ── Decision making ─────────────────────────────────────────────────────

def _place_available(place: str, hour: float) -> bool:
    hours = PLACE_HOURS.get(place)
    if hours is None:
        return True
    opens, closes = hours
    return opens <= hour < closes


def _hour_in_range(hour: float, start: float, end: float) -> bool:
    if start <= end:
        return start <= hour < end
    return hour >= start or hour < end


def _default_place(state: Any, activity: str) -> str:
    if activity in ("sleep", "chores", "bathe", "idle"):
        return str(state.home_place or "home")
    return str(ACTIVITIES.get(activity, {}).get("place", "plaza"))


def _need_urgency(needs: Dict[str, Any], activity: str) -> float:
    mapping = {
        "eat": 1.0 - float(needs.get("hunger", 1.0)),
        "sleep": 1.0 - float(needs.get("energy", 1.0)),
        "socialize": 1.0 - float(needs.get("social", 1.0)),
        "bathe": 1.0 - float(needs.get("hygiene", 1.0)),
        "leisure": 1.0 - float(needs.get("fun", 1.0)),
    }
    return max(0.0, mapping.get(activity, 0.0))


def _personality_bias(personality: Dict[str, Any], activity: str) -> float:
    p = personality
    ext = extraversion(p)
    if activity == "work":
        return 0.50 * float(p.get("ambition", 0.5)) + 0.30 * float(p.get("discipline", 0.5))
    if activity == "socialize":
        return 0.60 * ext + 0.20 * float(p.get("friendliness", 0.5))
    if activity == "hobby":
        return 0.40 * float(p.get("curiosity", 0.5)) + 0.10 * float(p.get("independence", 0.5))
    if activity == "leisure":
        return 0.20 * (1.0 - float(p.get("ambition", 0.5))) + 0.20 * (1.0 - float(p.get("discipline", 0.5)))
    if activity == "chores":
        return 0.35 * float(p.get("discipline", 0.5))
    if activity == "shop":
        return 0.25 * float(p.get("impulsiveness", 0.5))
    if activity == "wander":
        return 0.25 * float(p.get("adaptability", 0.5)) + 0.15 * float(p.get("curiosity", 0.5))
    if activity == "eat":
        return 0.10 * float(p.get("impulsiveness", 0.5))
    return 0.0


def _emotion_bias(emotions: Dict[str, Any], activity: str) -> float:
    e = lambda name: float(emotions.get(name, 0.0))  # noqa: E731
    score = 0.0
    if activity == "socialize":
        score += 0.45 * e("loneliness") + 0.25 * e("excitement") + 0.15 * e("affection")
        score -= 0.25 * e("anxiety") + 0.20 * e("anger")
    elif activity in ("sleep", "idle"):
        score += 0.55 * e("exhaustion") + 0.20 * e("anxiety") + 0.15 * e("sadness")
    elif activity == "work":
        score += 0.20 * e("confidence") + 0.15 * e("frustration")
        score -= 0.35 * e("exhaustion")
    elif activity == "hobby":
        score += 0.35 * e("curiosity") + 0.20 * e("excitement")
        score -= 0.15 * e("sadness")
    elif activity == "wander":
        score += 0.25 * e("frustration") + 0.15 * e("curiosity")
    elif activity == "eat":
        score += 0.10 * e("happiness")
    elif activity == "leisure":
        score += 0.20 * e("sadness") + 0.10 * e("exhaustion")
    return score


def _relationship_pull(state: Any, activity: str, nearby: Sequence[str]) -> float:
    if activity != "socialize" or not nearby:
        return 0.0
    best = 0.0
    for other_id in nearby:
        record = (state.relationships or {}).get(other_id)
        if not isinstance(record, dict):
            continue
        affection = float(record.get("affection", 0.0))
        trust = float(record.get("trust", 0.0))
        if record.get("kind") in ("enemy", "rival"):
            best -= 0.25
        else:
            best = max(best, 0.4 * affection + 0.2 * trust)
    return best


def _weather_bias(activity: str, place: str, weather: str) -> float:
    if weather == "clear":
        return 0.0
    outdoor = place in OUTDOOR_PLACES or bool(ACTIVITIES.get(activity, {}).get("outdoor"))
    if not outdoor:
        return 0.05 if weather in ("rain", "storm") else 0.0
    if weather == "storm":
        return -1.0
    if weather == "rain":
        return -0.35
    return -0.1


def _activity_duration(activity: str, personality: Dict[str, Any]) -> float:
    base = {
        "sleep": 7.0, "work": 3.0, "eat": 1.0, "socialize": 2.0, "leisure": 2.0,
        "hobby": 2.0, "shop": 1.0, "chores": 1.0, "bathe": 1.0, "wander": 1.5, "idle": 1.0,
    }.get(activity, 1.0)
    focus = 0.75 + 0.5 * float(personality.get("discipline", 0.5))
    return round(base * focus, 3)


def decide(
    state: Any,
    *,
    now: float,
    weather: str = "clear",
    nearby: Sequence[str] = (),
) -> Dict[str, Any]:
    """Choose the next activity with utility AI and an explainable trace.

    Hysteresis, cooldowns and feasibility filtering prevent the classic
    NPC failure modes: flip-flopping every tick, choosing impossible actions
    and getting stuck forever on a failed one.
    """
    hour = hour_of(now)
    personality = state.personality or {}
    needs = state.needs or {}
    emotions = state.emotions or {}
    state._weather = weather
    scheduled = routine_at(state, now)

    candidates: Dict[str, Dict[str, Any]] = {}

    def add(activity: str, place: str, source: str, urgency: float = 0.0) -> None:
        if activity not in ACTIVITIES:
            return
        entry = candidates.get(activity)
        if entry is None or urgency > entry.get("urgency", 0.0):
            candidates[activity] = {"place": place, "source": source, "urgency": urgency}

    add(str(scheduled["activity"]), str(scheduled["place"]), "routine")
    for activity in ("eat", "sleep", "socialize", "bathe", "leisure"):
        urgency = _need_urgency(needs, activity)
        if urgency >= 0.35:
            add(activity, _default_place(state, activity), "need", urgency)
    if nearby:
        add("socialize", "plaza", "social", 0.3)
    add("wander", "plaza", "fallback")
    add("hobby", "studio", "fallback")

    # Hard constraints: exhaustion forces rest; home activities work at any hour.
    energy = float(needs.get("energy", 1.0))
    if energy < 0.12:
        candidates = {name: entry for name, entry in candidates.items() if name == "sleep"} or {
            "sleep": {"place": "home", "source": "exhaustion", "urgency": 1.0}
        }

    current = str(state.current_activity or "idle")
    current_age = max(0.0, now - float(state.activity_started_at or now))
    cooldowns = state.decision_cooldowns or {}

    scored: List[Dict[str, Any]] = []
    for activity, entry in candidates.items():
        place = str(entry["place"])
        reasons: List[str] = []
        score = 0.0
        if entry["source"] == "routine":
            bonus = 1.20 + 0.40 * float(personality.get("discipline", 0.5))
            score += bonus
            reasons.append(f"routine +{bonus:.2f}")
        if entry.get("urgency"):
            bonus = float(entry["urgency"]) * 2.0
            score += bonus
            reasons.append(f"need +{bonus:.2f}")
        bias = _personality_bias(personality, activity)
        score += bias
        if bias:
            reasons.append(f"personality +{bias:.2f}")
        emotion_bias = _emotion_bias(emotions, activity)
        score += emotion_bias
        if abs(emotion_bias) > 0.01:
            reasons.append(f"emotion {emotion_bias:+.2f}")
        pull = _relationship_pull(state, activity, nearby)
        score += pull
        if abs(pull) > 0.01:
            reasons.append(f"relationships {pull:+.2f}")
        weather_bias = _weather_bias(activity, place, weather)
        score += weather_bias
        if abs(weather_bias) > 0.01:
            reasons.append(f"weather {weather_bias:+.2f}")
        habit = habit_strength(state, activity, hour)
        if habit > 0.01:
            habit_bonus = 0.25 * habit
            score += habit_bonus
            reasons.append(f"habit +{habit_bonus:.2f}")
        goal_bias = _objective_bias(state, activity, place)
        if abs(goal_bias) > 0.01:
            score += goal_bias
            reasons.append(f"goal {goal_bias:+.2f}")
        memory_bias = _memory_bias(state, activity, now)
        if abs(memory_bias) > 0.01:
            score += memory_bias
            reasons.append(f"memory {memory_bias:+.2f}")
        if nearby:
            crowd = min(10, len(nearby))
            ext = extraversion(personality)
            if activity == "socialize":
                crowd_bias = 0.06 * crowd * (ext - 0.5) * 2.0
                score += crowd_bias
                reasons.append(f"crowd {crowd_bias:+.2f}")
            elif activity in ("leisure", "hobby"):
                crowd_bias = 0.04 * crowd * (float(personality.get("introversion", 0.5)) - 0.5) * 2.0
                score += crowd_bias
                if abs(crowd_bias) > 0.01:
                    reasons.append(f"crowd {crowd_bias:+.2f}")
        finances = getattr(state, "finances", None)
        if isinstance(finances, dict) and finances:
            pressure = clamp(
                float(finances.get("debt", 0.0) or 0.0) / 200.0
                + max(0.0, 50.0 - float(finances.get("wallet", 0.0) or 0.0)) / 100.0
            )
            if pressure > 0.0:
                money_bias = 0.0
                if activity == "work":
                    money_bias = 0.30 * pressure
                elif activity == "shop":
                    money_bias = -0.35 * pressure
                elif activity == "socialize":
                    money_bias = -0.10 * pressure
                score += money_bias
                if abs(money_bias) > 0.01:
                    reasons.append(f"money {money_bias:+.2f}")
        if not _place_available(place, hour) and place != "home":
            score = -1.0
            reasons.append("unavailable")
        if activity == current:
            score += 0.30
            reasons.append("already doing +0.30")
        elif current_age < 2.0:
            score -= 0.25
            reasons.append("just switched -0.25")
        cooldown_until = float(cooldowns.get(activity, -1.0) or -1.0)
        if cooldown_until > now:
            score -= 0.50
            reasons.append("cooldown -0.50")
        scored.append({"activity": activity, "place": place, "score": round(score, 4), "reasons": reasons})

    scored.sort(key=lambda item: (-item["score"], item["activity"]))
    best = scored[0]
    current_entry = next((item for item in scored if item["activity"] == current), None)
    chosen = best
    committed = False
    if current_entry is not None and current_age < 3.0 and current_entry["score"] >= best["score"] - 0.15:
        chosen = current_entry
        committed = True

    activity = str(chosen["activity"])
    place = str(chosen["place"])
    changed = activity != current
    cooldown_map = dict(cooldowns)
    if changed and current != "idle":
        cooldown_map[current] = round(now + 2.0 / 24.0, 5)
    # Drop expired cooldowns so the map stays bounded.
    cooldown_map = {key: value for key, value in cooldown_map.items() if float(value) > now - 1.0}

    decision = {
        "activity": activity,
        "place": str(chosen["place"]),
        "score": float(chosen["score"]),
        "changed": changed,
        "committed": committed,
        "hobby": choose_hobby(state, now=now, weather=weather) if activity == "hobby" else None,
        "reason": ", ".join(chosen["reasons"]) or "default",
        "at": round(float(now), 4),
        "candidates": scored[:6],
    }
    if changed:
        state.activity_started_at = float(now)
    state.current_activity = activity
    state.current_place = str(chosen["place"])
    state.activity_until = round(float(now) + _activity_duration(activity, personality) / 24.0, 4)
    state.decision_cooldowns = cooldown_map
    state.last_decision = decision
    return decision


# ── Offline simulation ──────────────────────────────────────────────────

def _daily_life(state: Any, t: float) -> List[Dict[str, Any]]:
    """Deterministic once-a-day life beats (birthdays, milestones)."""
    events: List[Dict[str, Any]] = []
    day = day_of(t)
    identity = state.identity or {}
    if is_holiday(day, identity):
        remember_event(
            state, kind="event", content="It was my birthday today.",
            day=t, importance=0.8, valence=0.8,
        )
        trigger_emotion(state, "happiness", 0.3, reason="my birthday", now=t)
        events.append({"day": day, "kind": "birthday", "label": "Birthday"})
    for dropped in review_objectives(state, now=t):
        events.append({"day": day, "kind": "goal_abandoned", "objective": dropped.get("objective_id")})
    resolve_objective_conflicts(state, now=t)
    decay_habits(state, days=1.0, now=t)
    return events


def simulate(
    state: Any,
    *,
    now: float,
    weather: str = "clear",
    nearby: Sequence[str] = (),
    max_steps: int = 336,
    daily_hook: Optional[Callable[[Any, float], None]] = None,
) -> Dict[str, Any]:
    """Advance the NPC's life from ``simulated_until`` to ``now``.

    Simulation runs one game hour per step up to a budget. Beyond the budget,
    the remaining time is fast-forwarded with aggregate decay so an NPC that
    was offline for a month does not cost a month of ticks. Important beats
    are recorded in ``history`` (bounded), everything else in memories.
    """
    start = float(state.simulated_until or 0.0)
    if now <= start:
        return {"from": start, "to": now, "hours": 0.0, "steps": 0, "events": [], "fast_forwarded": False}
    state._weather = weather
    events: List[Dict[str, Any]] = []
    step = 1.0 / 24.0
    t = start
    steps = 0
    last_day = day_of(start)
    while t < now and steps < max_steps:
        next_t = min(now, t + step)
        hours = (next_t - t) * 24.0
        if steps % 3 == 0:
            previous_place = str(state.current_place or "")
            decision = decide(state, now=t, weather=weather, nearby=nearby)
            if decision.get("changed"):
                record_habit(
                    state, str(decision["activity"]), hour=hour_of(t),
                    place=str(decision["place"]), now=t,
                )
                if str(decision["place"]) != previous_place:
                    remember_location_visit(state, str(decision["place"]), now=t)
            if decision.get("changed") and decision["activity"] != "sleep":
                events.append({
                    "day": round(t, 3), "kind": "activity_change",
                    "activity": decision["activity"], "reason": decision.get("reason", ""),
                })
        apply_activity_effects(state, str(state.current_activity or "idle"), hours)
        decay_emotions(state, hours)
        if day_of(next_t) > last_day:
            last_day = day_of(next_t)
            events.extend(_daily_life(state, next_t))
            if daily_hook is not None:
                daily_hook(state, next_t)
            for change in decay_relationships(state, next_t, days_since=1.0):
                events.append({"day": last_day, "kind": "relationship_change", **change})
        steps += 1
        t = next_t

    fast_forwarded = False
    if t < now:
        fast_forwarded = True
        hours = (now - t) * 24.0
        apply_activity_effects(state, "idle", hours)
        decay_emotions(state, hours)
        for _ in range(int((now - t) // 1.0)):
            decay_relationships(state, t, days_since=1.0)
            if daily_hook is not None:
                daily_hook(state, t + 1.0)
            t += 1.0

    decay_memories(state, now)
    summaries = summarize_memories(state, now)
    if summaries:
        events.append({"day": round(now, 3), "kind": "memory_summary", "count": len(summaries)})
    state.simulated_until = round(float(now), 5)
    state.mood = mood_from_emotions(state.emotions or {})
    if events:
        history = list(state.history or [])
        history.extend(events)
        state.history = history[-MAX_LIFE_HISTORY:]
    return {
        "from": start, "to": now, "hours": round((now - start) * 24.0, 2),
        "steps": steps, "events": events[-20:], "fast_forwarded": fast_forwarded,
    }


# ── Interactions ────────────────────────────────────────────────────────

def player_interaction(
    state: Any,
    *,
    player_id: str,
    kind: str = "chat",
    note: str = "",
    now: float,
    gift: Optional[str] = None,
) -> Dict[str, Any]:
    """Record a player interaction: memory, emotion and relationship."""
    event = {
        "chat": "chat", "gift": "gift", "help": "help", "insult": "insult",
        "apology": "apology", "promise_kept": "promise_kept",
        "promise_broken": "promise_broken", "betrayal": "betrayal",
        "ignore": "ignore",
    }.get(kind, "chat")
    relation = apply_social_event(state, player_id, event, now=now, note=note, entity_type="player")
    emotion_map = {
        "chat": ("happiness", 0.08), "gift": ("gratitude", 0.25),
        "help": ("gratitude", 0.30), "insult": ("anger", 0.35),
        "apology": ("gratitude", 0.10), "promise_kept": ("confidence", 0.15),
        "promise_broken": ("disappointment", 0.30), "betrayal": ("anger", 0.45),
        "ignore": ("frustration", 0.15),
    }
    emotion, amount = emotion_map.get(event, ("happiness", 0.05))
    emotional = trigger_emotion(state, emotion, amount, reason=f"the player {event.replace('_', ' ')}", now=now)
    content = note or f"Player {event.replace('_', ' ')}"
    if gift:
        content = f"Player gave me {gift}"
    remember_event(
        state, kind="interaction", content=content, day=now,
        subject=player_id, participants=[player_id],
        importance=0.5 + abs(amount), valence=EMOTION_VALENCE.get(emotion, 0.0),
        shareable=False,
    )
    return {"relationship": relation, "emotion": emotional, "memory": "recorded"}


def npc_interaction(
    first: Any,
    second: Any,
    *,
    kind: str = "chat",
    now: float,
    note: str = "",
) -> Dict[str, Any]:
    """One NPC-to-NPC interaction, applied symmetrically and remembered."""
    event = (SOCIAL_EVENT_DELTAS.get(kind) is not None and kind) or "chat"
    first_side = apply_social_event(
        first, str(second.npc_id), event, now=now, note=note,
        other_personality=second.personality or {},
    )
    second_side = apply_social_event(
        second, str(first.npc_id), event, now=now, note=note,
        other_personality=first.personality or {},
    )
    positive = sum(SOCIAL_EVENT_DELTAS.get(event, (0, 0, 0))) >= 0
    valence = 0.4 if positive else -0.4
    for speaker, listener in ((first, second), (second, first)):
        remember_event(
            speaker, kind="social", content=f"{event.replace('_', ' ').capitalize()} with {listener.name}",
            day=now, subject=str(listener.npc_id), participants=[str(listener.npc_id)],
            importance=0.45, valence=valence, shareable=positive,
        )
        trigger_emotion(
            speaker, "affection" if positive else "frustration", 0.2 if positive else 0.25,
            reason=f"an interaction with {listener.name}", now=now,
        )
    return {"first": first_side, "second": second_side, "event": event}


# ── Persistence ─────────────────────────────────────────────────────────

def load_or_create(
    db: Any,
    npc_id: str,
    *,
    name: Optional[str] = None,
    archetype: str = "resident",
    home_place: str = "plaza",
) -> Any:
    """Load the world-level row for an NPC, creating it reproducibly once."""
    row = db.query(database.NpcLifeState).filter_by(npc_id=npc_id).first()
    if row is not None:
        return row
    personality = generate_personality(npc_id)
    identity = generate_identity(npc_id, archetype=archetype, home_place=home_place, personality=personality)
    emotions = baseline_emotions(personality)
    row = database.NpcLifeState(
        npc_id=npc_id,
        name=name or str(identity["display_name"]),
        archetype=archetype,
        home_place=home_place,
        seed=_seed("npc-life", npc_id) % (2**31),
        personality=personality,
        identity=identity,
        needs=initial_needs(),
        emotions=emotions,
        mood=mood_from_emotions(emotions),
        relationships={},
        memories=[],
        routine=generate_routine(identity, personality),
        objectives=[],
        history=[],
        current_activity="idle",
        current_place=home_place,
        activity_started_at=0.0,
        activity_until=0.0,
        last_decision={},
        decision_cooldowns={},
        simulated_until=0.0,
        version=0,
    )
    db.add(row)
    db.flush()
    return row


def save(db: Any, state: Any, *, expected_version: Optional[int] = None, commit: bool = False) -> int:
    """Persist state, bumping the version.

    With ``expected_version`` the write is rejected when another gateway has
    already advanced the row, preventing silent lost updates.
    """
    if expected_version is not None:
        persisted = db.query(database.NpcLifeState.version).filter_by(npc_id=state.npc_id).scalar()
        if persisted is not None and int(persisted) != int(expected_version):
            raise NpcLifeConflict(
                f"npc {state.npc_id} is at version {persisted}, expected {expected_version}"
            )
    state.version = int(state.version or 0) + 1
    db.add(state)
    if commit:
        db.commit()
    else:
        db.flush()
    return int(state.version)


def state_payload(state: Any, *, now: Optional[float] = None) -> Dict[str, Any]:
    """Inspectable snapshot used by routes and debugging tools."""
    moment = float(now if now is not None else state.simulated_until or 0.0)
    state._weather = "clear"
    routine = routine_at(state, moment)
    return {
        "npc_id": state.npc_id,
        "name": state.name,
        "archetype": state.archetype,
        "version": int(state.version or 0),
        "personality": dict(state.personality or {}),
        "identity": dict(state.identity or {}),
        "needs": dict(state.needs or {}),
        "emotions": {k: v for k, v in (state.emotions or {}).items() if float(v or 0.0) > 0.05},
        "mood": round(float(state.mood or 0.0), 4),
        "dominant_emotion": dominant_emotion(state),
        "expression": express_emotion(state),
        "relationship": dict(state.relationships or {}).get("__player__", {}),
        "network": social_network(state),
        "current_activity": state.current_activity,
        "current_place": state.current_place,
        "activity_until": float(state.activity_until or 0.0),
        "routine_now": routine,
        "objectives": active_objectives(state),
        "habits": _habit_entries(state),
        "intention": current_intention(state),
        "last_decision": dict(state.last_decision or {}),
        "simulated_until": float(state.simulated_until or 0.0),
        "memory_count": len(state.memories or []),
        "top_memories": [
            {k: m.get(k) for k in ("id", "kind", "content", "importance", "source", "day")}
            for m in sorted(
                (m for m in state.memories or [] if isinstance(m, dict)),
                key=lambda m: -float(m.get("importance", 0.0)),
            )[:5]
        ],
        "history": list(state.history or [])[-10:],
    }


__all__ = [
    "ACTIVITIES",
    "EMOTIONS",
    "HOBBIES",
    "MEMORY_KINDS",
    "TRAITS",
    "NpcLifeConflict",
    "abandon_objective",
    "abandon_routine",
    "available_hobbies",
    "active_objectives",
    "apply_activity_effects",
    "apply_social_event",
    "assess_opportunity",
    "assess_risk",
    "baseline_emotions",
    "clear_intention",
    "choose_hobby",
    "conflicting_objectives",
    "consider_local_event",
    "current_intention",
    "decay_emotions",
    "decay_habits",
    "decay_memories",
    "decay_relationships",
    "decide",
    "describe_memory",
    "dominant_emotion",
    "drop_habit",
    "emotional_contagion",
    "emotional_threshold",
    "evolve_routine",
    "express_emotion",
    "extraversion",
    "generate_identity",
    "generate_personality",
    "generate_routine",
    "habit_strength",
    "hobby_practice",
    "hour_of",
    "interrupt_activity",
    "load_or_create",
    "make_memory",
    "make_promise",
    "memory_strength",
    "mood_from_emotions",
    "npc_interaction",
    "open_promises",
    "personality_compatibility",
    "player_interaction",
    "progress_objective",
    "pursue_hobby",
    "react_to_event",
    "recall",
    "recall_player_decisions",
    "record_habit",
    "reinforce_memory",
    "relationship_kind",
    "remember",
    "remember_event",
    "remember_friend_event",
    "remember_intention",
    "remember_location_visit",
    "remember_player_decision",
    "resolve_objective_conflicts",
    "resume_intention",
    "review_objectives",
    "routine_at",
    "save",
    "set_objective",
    "settle_promise",
    "share_memory",
    "simulate",
    "social_network",
    "state_payload",
    "summarize_memories",
    "trigger_emotion",
]
