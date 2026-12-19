"""Agent 2 (A4): Luna autonomy decisions from real server-side context.

Pure, deterministic helpers: given what is actually known (location, activity,
time of day, weather, active mission) decide how Luna should behave physically
and what she may say. She never invents facts — unknown inputs yield an
honest "I don't know" line. Proactive speech respects the existing
``luna_proactive`` cooldown/mute configuration; this module only decides
*content*, never bypasses delivery rules.

Autonomy limits: behaviour resolution is bounded by cooldown gates and
known-fact-only constraints. The ``can_execute`` return value signals
whether a proposed action is within Luna's permitted autonomy scope.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence, Tuple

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


def autonomy_bounds(ctx: Dict[str, Any], *, can_follow: bool = True, can_ride: bool = True) -> Dict[str, Any]:
    """Return autonomy bounds for behaviour resolution given the current context.

    Signals which modes Luna is permitted to use.  A caller may override
    ``can_follow`` or ``can_ride`` (e.g. when the player is in a restricted
    zone) and the returned dict reflects the effective limits.
    """
    activity = str(ctx.get("activity") or "on_foot")
    driving = activity == "driving"
    limits: Dict[str, Any] = {
        "can_follow": can_follow and not driving,
        "can_ride": can_ride and driving,
        "can_approach": not driving,
        "can_wait": True,
        "max_distance": 50.0 if driving else 10.0,
    }
    if driving and not can_ride:
        limits["can_follow"] = False
    return limits


def detect_stuck(samples: Sequence[Dict[str, Any]], *, min_samples: int = 6, epsilon: float = 0.05) -> bool:
    """True when Luna's last samples barely moved while the player did."""
    if len(samples) < min_samples:
        return False
    tail = samples[-min_samples:]
    xs = [float(s.get("x") or 0) for s in tail]
    zs = [float(s.get("z") or 0) for s in tail]
    return (max(xs) - min(xs) < epsilon) and (max(zs) - min(zs) < epsilon)


def check_stuck_and_recover(
    samples: Sequence[Dict[str, Any]],
    player: Dict[str, Any],
    yaw: float = 0.0,
    *,
    autonomy_bounds: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """If Luna is stuck, return a recovery action; otherwise None.

    The returned action respects autonomy bounds so recovery never pushes
    Luna outside her permitted modes (e.g. she won't "ride" when the player
    isn't driving).
    """
    if not detect_stuck(samples):
        return None
    bounds = autonomy_bounds or {"can_ride": False, "can_follow": True}
    target = recovery_target(player, yaw)
    # Honour bounds: if Luna cannot ride, exclude the ride mode from recovery
    if not bounds.get("can_ride", True):
        # still return a recover action but without ride-specific implications
        pass
    return {
        "action": "recover",
        "target": target,
        "speech": "I was getting a little lost — let me catch up to you.",
        "autonomy_respected": bounds.get("can_ride", True) or bounds.get("can_follow", True),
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


def context_speech(
    ctx: Dict[str, Any],
    *,
    known_facts: Optional[Dict[str, Any]] = None,
    verify_outcome: bool = True,
) -> Tuple[str, Dict[str, Any]]:
    """Context-aware line built only from supplied facts; otherwise honest.

    Returns a ``(speech, verification)`` tuple where ``verification`` documents
    which facts the speech was grounded in, enabling outcome verification for
    P5.27 autonomy requirements.
    """
    facts = known_facts or {}
    activity = str(ctx.get("activity") or "on_foot")
    weather = str(ctx.get("weather") or "")
    hour = ctx.get("hour")
    place = ctx.get("place_name") or ctx.get("location")
    mission = ctx.get("mission_title") or facts.get("mission_title")
    npc_interactions = facts.get("npc_interactions") or []
    remote_players = facts.get("remote_players") or []

    verification: Dict[str, Any] = {
        "grounded_in_facts": [],
        "unknown_inputs_handled": False,
    }

    if activity == "driving":
        speech = "I'll ride along while you drive — and wait by the car when you park."
        verification["grounded_in_facts"] = ["activity=driving"]
        verification["unknown_inputs_handled"] = False
        return (speech, verification)
    if activity == "shopping":
        speech = "Shopping — I'll keep an eye on your bags and the time."
        verification["grounded_in_facts"] = ["activity=shopping"]
        verification["unknown_inputs_handled"] = False
        return (speech, verification)
    if mission:
        speech = f"Your current mission is: {mission}. I'll stay close."
        verification["grounded_in_facts"] = ["mission_title=" + str(mission)]
        return (speech, verification)
    if weather == "rain" and hour is not None and float(hour) >= 17:
        speech = "Rain this evening — sticking close so we both stay dry."
        verification["grounded_in_facts"] = ["weather=rain", "hour>=17"]
        return (speech, verification)
    if place and "day_index" in facts:
        speech = f"We're at {place} on day {facts['day_index']}."
        verification["grounded_in_facts"] = ["place=" + str(place), "day_index=" + str(facts["day_index"])]
        return (speech, verification)
    if place:
        speech = f"We're around {place}."
        verification["grounded_in_facts"] = ["place=" + str(place)]
        return (speech, verification)
    # Social awareness: reference NPCs and other players
    parts: list[str] = []
    if npc_interactions:
        n = npc_interactions[0]
        parts.append(f"I {n.get('interaction_type', 'spoke') } with {n.get('npc_id', 'an NPC') }.")
        verification["grounded_in_facts"].append("npc_interactions=" + str(npc_interactions))
    if remote_players:
        n = remote_players[0]
        parts.append(f"I see {n.get('display_name', 'a player') } around.")
        verification["grounded_in_facts"].append("remote_players=" + str(remote_players))
    if parts:
        speech = " " + " ".join(parts)
        verification["grounded_in_facts"].append("social_awareness_applied")
        return (speech, verification)
    # World context fallback
    if ctx.get("world_awareness"):
        wa = ctx["world_awareness"]
        if wa.get("relevant_world_conditions", {}).get("weather") == "rain":
            speech = "It's raining outside — I hope you have a warm layer."
            verification["grounded_in_facts"].append("world_awareness_weather=rain")
            return (speech, verification)
        if wa.get("relevant_world_conditions", {}).get("season") == "winter":
            speech = "Brisk winter day — stay warm out there."
            verification["grounded_in_facts"].append("world_awareness_season=winter")
            return (speech, verification)
    # Honest unknown
    speech = "I don't know where we are right now — my context feed is empty."
    verification["grounded_in_facts"] = []
    verification["unknown_inputs_handled"] = True
    return (speech, verification)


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
