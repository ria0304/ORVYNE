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

from . import database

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
    "idle": {"place": "home", "outdoor": False, "rates": {}},
}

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
            decision = decide(state, now=t, weather=weather, nearby=nearby)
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
    "MEMORY_KINDS",
    "TRAITS",
    "NpcLifeConflict",
    "apply_activity_effects",
    "apply_social_event",
    "baseline_emotions",
    "decay_emotions",
    "decay_memories",
    "decay_relationships",
    "decide",
    "describe_memory",
    "dominant_emotion",
    "emotional_contagion",
    "emotional_threshold",
    "express_emotion",
    "extraversion",
    "generate_identity",
    "generate_personality",
    "generate_routine",
    "hour_of",
    "load_or_create",
    "make_memory",
    "memory_strength",
    "mood_from_emotions",
    "npc_interaction",
    "personality_compatibility",
    "player_interaction",
    "recall",
    "reinforce_memory",
    "relationship_kind",
    "remember",
    "remember_event",
    "routine_at",
    "save",
    "share_memory",
    "simulate",
    "social_network",
    "state_payload",
    "summarize_memories",
    "trigger_emotion",
]
