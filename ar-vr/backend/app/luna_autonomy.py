"""Agent 2 (A4): Luna autonomy decisions from real server-side context.

Pure, deterministic helpers: given what is actually known (location, activity,
time of day, weather, active mission) decide how Luna should behave physically
and what she may say. She never invents facts — unknown inputs yield an
honest "I don't know" line. Proactive speech respects the existing
``luna_proactive`` cooldown/mute configuration; this module only decides
*content*, never bypasses delivery rules.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence

# Physical modes: follow | wait | ride | approach | stay
# ride = travels with the vehicle; wait = holds the vehicle/home position.


def resolve_behaviour(ctx: Dict[str, Any]) -> Dict[str, Any]:
    activity = str(ctx.get("activity") or "on_foot")
    location = str(ctx.get("location") or "lane")
    driving = activity == "driving"
    if driving:
        mode = "ride"
        reason = "Luna rides along while you drive; she waits at the parked spot on exit."
    elif activity in ("shopping", "venue", "home_visit"):
        mode = "follow_interior" if ctx.get("same_place") else "wait_at_threshold"
        reason = "Luna follows indoors when she is in the same place, otherwise waits at the threshold."
        if mode == "wait_at_threshold":
            reason = "Luna waits at the door/threshold until you are back in her place."
    elif activity == "home":
        mode = "follow" if float(ctx.get("distance") or 0) > 1.2 else "stay"
        reason = "At home Luna stays near you and comes closer when you move away."
    else:
        dist = float(ctx.get("distance") or 0)
        mode = "approach" if dist > 4.0 else "follow"
        reason = "Luna follows at shoulder distance and approaches when far behind."
    return {"mode": mode, "activity": activity, "location": location, "reason": reason, "llm_used": False}


def detect_stuck(samples: Sequence[Dict[str, Any]], *, min_samples: int = 6, epsilon: float = 0.05) -> bool:
    """True when Luna's last samples barely moved while the player did."""
    if len(samples) < min_samples:
        return False
    tail = samples[-min_samples:]
    xs = [float(s.get("x") or 0) for s in tail]
    zs = [float(s.get("z") or 0) for s in tail]
    return (max(xs) - min(xs) < epsilon) and (max(zs) - min(zs) < epsilon)


def check_stuck_and_recover(samples: Sequence[Dict[str, Any]], player: Dict[str, Any], yaw: float = 0.0) -> Optional[Dict[str, Any]]:
    """If Luna is stuck, return a recovery action; otherwise None."""
    if not detect_stuck(samples):
        return None
    target = recovery_target(player, yaw)
    return {
        "action": "recover",
        "target": target,
        "speech": "I was getting a little lost — let me catch up to you.",
    }


def recovery_target(player: Dict[str, Any], yaw: float = 0.0) -> Dict[str, float]:
    """Snap target beside the player (portal/threshold recovery)."""
    import math
    x = float(player.get("x") or 0)
    z = float(player.get("z") or 0)
    # right-rear shoulder offset rotated by yaw (mirrors PlayerController.snapFollowers)
    ox, oz = 0.95, -0.25
    rx = ox * math.cos(yaw) + oz * math.sin(yaw)
    rz = -ox * math.sin(yaw) + oz * math.cos(yaw)
    return {"x": x + rx, "z": z + rz, "y": 1.45}


def context_speech(ctx: Dict[str, Any], *, known_facts: Optional[Dict[str, Any]] = None) -> str:
    """Context-aware line built only from supplied facts; otherwise honest."""
    facts = known_facts or {}
    activity = str(ctx.get("activity") or "on_foot")
    weather = str(ctx.get("weather") or "")
    hour = ctx.get("hour")
    place = ctx.get("place_name") or ctx.get("location")
    mission = ctx.get("mission_title") or facts.get("mission_title")
    npc_interactions = facts.get("npc_interactions") or []
    remote_players = facts.get("remote_players") or []

    if activity == "driving":
        return "I'll ride along while you drive — and wait by the car when you park."
    if activity == "shopping":
        return "Shopping — I'll keep an eye on your bags and the time."
    if mission:
        return f"Your current mission is: {mission}. I'll stay close."
    if weather == "rain" and hour is not None and float(hour) >= 17:
        return "Rain this evening — sticking close so we both stay dry."
    if place and "day_index" in facts:
        return f"We're at {place} on day {facts['day_index']}."
    if place:
        return f"We're around {place}."
    # Social awareness: reference NPCs and other players
    parts: list[str] = []
    if npc_interactions:
        n = npc_interactions[0]
        parts.append(f"I {n.get('interaction_type', 'spoke') } with {n.get('npc_id', 'an NPC') }.")
    if remote_players:
        n = remote_players[0]
        parts.append(f"I see {n.get('display_name', 'a player') } around.")
    if parts:
        return " " + " ".join(parts)
    # World context fallback
    if ctx.get("world_awareness"):
        wa = ctx["world_awareness"]
        if wa.get("relevant_world_conditions", {}).get("weather") == "rain":
            return "It's raining outside — I hope you have a warm layer."
        if wa.get("relevant_world_conditions", {}).get("season") == "winter":
            return "Brisk winter day — stay warm out there."
    return "I don't know where we are right now — my context feed is empty."


def proactive_allowed(config: Dict[str, Any], category_epoch: float, now_epoch: float,
                      *, cooldown_seconds: float = 600.0) -> bool:
    """Cooldown + mute gate (mirrors LunaProactiveConfig semantics)."""
    if not config.get("enabled", True) or config.get("quiet_mode"):
        return False
    per_category = config.get("per_category") or {}
    if per_category.get("autonomy") is False:
        return False
    return (now_epoch - float(category_epoch or 0)) >= cooldown_seconds


def memory_summary(memories: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Summarise persisted Luna memories without inventing any."""
    outfits = [m for m in memories if str(m.get("category")) == "outfit"]
    places = [m for m in memories if str(m.get("category")) == "place"]
    return {
        "outfit_count": len(outfits),
        "place_count": len(places),
        "known": bool(memories),
        "note": "From your saved Luna memory." if memories else "I don't have any saved memories yet.",
    }
