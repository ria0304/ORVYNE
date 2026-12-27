"""NPC psychology: personality profile, identity and emotional state.

Pure transformations of an NPC's persisted state; no dependency on the life
simulation loop, so the core can import this freely.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Optional, Tuple

from .memory import remember_event
from .primitives import _pick, _seed, _unit, clamp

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
    # Enforce emotion bounds to prevent drift over very long simulations
    for name in EMOTIONS:
        emotions[name] = round(clamp(emotions[name], 0.0, 1.0), 4)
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


