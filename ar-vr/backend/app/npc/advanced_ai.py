"""Advanced NPC cognition layer (deterministic, lightweight).

Adds higher-level daily planning on top of existing life/population systems:
- mood/archetype inference from personality+needs
- daily intent selection (work/social/rest/create/explore)
- social interaction planning and relationship reinforcement
- fashion preference evolution for city-fashion gameplay
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence

from .primitives import _seed, clamp

INTENTS = ("work", "socialize", "rest", "create", "explore", "shop")


def _personality(state: Any) -> Dict[str, float]:
    raw = getattr(state, "personality", None) or {}
    return {k: clamp(float(v), 0.0, 1.0) for k, v in raw.items() if isinstance(v, (int, float))}


def _needs(state: Any) -> Dict[str, float]:
    raw = getattr(state, "needs", None) or {}
    return {k: clamp(float(v), 0.0, 1.0) for k, v in raw.items() if isinstance(v, (int, float))}


def infer_mood(state: Any) -> Dict[str, Any]:
    needs = _needs(state)
    personality = _personality(state)
    energy = needs.get("energy", 0.5)
    social = needs.get("social", 0.5)
    fun = needs.get("fun", 0.5)
    hygiene = needs.get("hygiene", 0.5)
    hunger = needs.get("hunger", 0.5)
    neuro = personality.get("neuroticism", 0.5)
    extro = personality.get("extraversion", 0.5)
    open_ = personality.get("openness", 0.5)

    stress = clamp((1 - energy) * 0.35 + (1 - hunger) * 0.2 + (1 - hygiene) * 0.1 + neuro * 0.35)
    happiness = clamp(fun * 0.35 + social * 0.2 + energy * 0.2 + (1 - neuro) * 0.15 + extro * 0.1)
    confidence = clamp((1 - stress) * 0.5 + extro * 0.3 + open_ * 0.2)
    if stress > 0.7 and happiness < 0.4:
        label = "stressed"
    elif happiness > 0.7:
        label = "uplifted"
    elif energy < 0.3:
        label = "tired"
    elif social < 0.25 and extro > 0.55:
        label = "lonely"
    else:
        label = "steady"
    return {
        "label": label,
        "stress": round(stress, 3),
        "happiness": round(happiness, 3),
        "confidence": round(confidence, 3),
    }


def choose_daily_intent(state: Any, *, day: float) -> Dict[str, Any]:
    needs = _needs(state)
    personality = _personality(state)
    mood = infer_mood(state)
    scores = {
        "work": 0.35 + personality.get("conscientiousness", 0.5) * 0.4,
        "socialize": 0.2 + personality.get("extraversion", 0.5) * 0.5 + (1 - needs.get("social", 0.5)) * 0.3,
        "rest": 0.2 + (1 - needs.get("energy", 0.5)) * 0.6 + mood["stress"] * 0.2,
        "create": 0.15 + personality.get("openness", 0.5) * 0.5 + needs.get("fun", 0.5) * 0.1,
        "explore": 0.15 + personality.get("openness", 0.5) * 0.35 + (1 - personality.get("neuroticism", 0.5)) * 0.15,
        "shop": 0.1 + personality.get("extraversion", 0.5) * 0.15 + (1 - needs.get("fun", 0.5)) * 0.2,
    }
    # deterministic tie-break
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], ((_seed(getattr(state, "npc_id", ""), int(day), kv[0]) % 1000) / 1000.0)))
    intent, score = ranked[0]
    return {
        "day": int(day),
        "intent": intent,
        "score": round(float(score), 4),
        "mood": mood,
        "alternates": [name for name, _ in ranked[1:3]],
    }


def evolve_fashion_preferences(state: Any, *, day: float) -> Dict[str, Any]:
    prefs = getattr(state, "preferences", None)
    if not isinstance(prefs, dict):
        prefs = {}
    style = prefs.get("fashion_style")
    if not isinstance(style, dict):
        style = {}
    palette = style.get("palette")
    if not isinstance(palette, list):
        palette = []
    mood = infer_mood(state)
    personality = _personality(state)
    # deterministic palette drift
    colors = ["#1f2937", "#f5f5f4", "#d97706", "#2563eb", "#16a34a", "#db2777", "#7c3aed", "#0f766e"]
    pick = colors[_seed(getattr(state, "npc_id", ""), "fashion", int(day)) % len(colors)]
    if pick not in palette:
        palette = (palette + [pick])[-6:]
    # style archetype
    if personality.get("openness", 0.5) > 0.65:
        archetype = "avant-garde"
    elif personality.get("conscientiousness", 0.5) > 0.65:
        archetype = "classic"
    elif personality.get("extraversion", 0.5) > 0.65:
        archetype = "street"
    else:
        archetype = "casual"
    if mood["label"] == "stressed":
        archetype = "comfort"
    style.update({
        "archetype": archetype,
        "palette": palette,
        "boldness": round(clamp(personality.get("openness", 0.5) * 0.7 + mood["confidence"] * 0.3), 3),
        "last_updated_day": int(day),
    })
    prefs["fashion_style"] = style
    try:
        state.preferences = prefs
    except Exception:  # noqa: BLE001,S110
        pass
    return style


def plan_social_interactions(states: Sequence[Any], *, day: float, max_pairs: int = 20) -> List[Dict[str, Any]]:
    """Create lightweight planned social interactions for the day."""
    plans: List[Dict[str, Any]] = []
    if len(states) < 2:
        return plans
    ordered = sorted(states, key=lambda s: str(getattr(s, "npc_id", "")))
    for i, state in enumerate(ordered):
        if len(plans) >= max_pairs:
            break
        npc_id = str(getattr(state, "npc_id", ""))
        if not npc_id:
            continue
        # pick a peer deterministically
        peer = ordered[(i + 1 + (_seed(npc_id, int(day)) % max(1, len(ordered) - 1))) % len(ordered)]
        peer_id = str(getattr(peer, "npc_id", ""))
        if not peer_id or peer_id == npc_id:
            continue
        intent = choose_daily_intent(state, day=day)["intent"]
        if intent not in {"socialize", "explore", "shop", "create"}:
            continue
        plans.append({
            "day": int(day),
            "from": npc_id,
            "to": peer_id,
            "kind": "chat" if intent != "shop" else "shopping_together",
            "reason": intent,
        })
        # reinforce social relationship scores
        rel = getattr(state, "social_relationships", None)
        if not isinstance(rel, dict):
            rel = {}
            try:
                state.social_relationships = rel
            except Exception:  # noqa: BLE001
                rel = None
        if isinstance(rel, dict):
            rel[peer_id] = round(clamp(float(rel.get(peer_id, 0.0)) + 0.03, -1.0, 1.0), 4)
    return plans


def advance_npc_mind(state: Any, *, day: float) -> Dict[str, Any]:
    """Apply one-day cognition update to an NPC state."""
    intent = choose_daily_intent(state, day=day)
    fashion = evolve_fashion_preferences(state, day=day)
    # store compact mind snapshot on state (JSON-safe dict)
    mind = {
        "day": int(day),
        "intent": intent["intent"],
        "mood": intent["mood"],
        "fashion_archetype": fashion.get("archetype"),
    }
    try:
        state.mind_state = mind
    except Exception:  # noqa: BLE001,S110
        pass
    return mind
