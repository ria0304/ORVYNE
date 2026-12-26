"""NPC 2.0 visitor populations, migration and crowd simulation.

Split out of npc_population to keep modules focused; depends on the
presentation layer and never the other way around.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from . import life as npc_life
from . import population as npc_population

# ── Population dynamics ──────────────────────────────────────────────

def visitor_population(
    *,
    hour: float,
    day: int,
    event: Optional[str] = None,
    active_players: int = 0,
) -> Dict[str, Any]:
    """Visitors (tourists, commuters, regulars) separate from residents."""
    commercial, workplace, leisure = npc_population._time_factors(float(hour), int(day))
    event_bonus = 4 if event in ("festival", "market", "holiday") else 0
    tourists = int(round(6.0 * leisure + 2.0 * commercial + 0.5 * max(0, int(active_players)))) + event_bonus
    commuters = int(round(8.0 * workplace + 3.0 * commercial))
    regulars = int(round(5.0 * commercial + 2.0 * leisure))
    return {
        "tourists": tourists, "commuters": commuters, "regulars": regulars,
        "total": tourists + commuters + regulars, "event_bonus": event_bonus,
    }


def population_migration(states: Sequence[Any], *, day: float, max_moves: int = 2) -> Dict[str, Any]:
    """Shift residents from overfull home areas to quieter ones, keeping identity."""
    snapshot = npc_population.population_snapshot(states)["by_home"]
    if len(snapshot) < 2:
        return {"moved": [], "reason": "not-enough-areas"}
    average = sum(snapshot.values()) / len(snapshot)
    overfull = sorted([place for place, count in snapshot.items() if count > average + 0.5])
    underfull = sorted([place for place, count in snapshot.items() if count < average - 0.5])
    moved: List[Dict[str, Any]] = []
    for origin in overfull:
        for destination in underfull:
            candidates = sorted(
                [state for state in states if str(state.home_place) == origin],
                key=lambda state: (npc_population._importance_hint(state), str(state.npc_id)),
            )
            for state in candidates:
                if len(moved) >= max(0, int(max_moves)):
                    break
                outcome = npc_population.relocate_npc(state, destination, day=day)
                moved.append({"npc_id": str(state.npc_id), **outcome})
            if len(moved) >= max(0, int(max_moves)):
                break
        if len(moved) >= max(0, int(max_moves)):
            break
    return {"moved": moved, "count": len(moved), "before": snapshot}


def crowd_simulation(states: Sequence[Any], *, hour: float, day: int) -> Dict[str, Any]:
    """Density, flow between places and bottlenecks for a moment in time."""
    moment = float(day) + float(hour) / 24.0
    counts: Dict[str, int] = {}
    next_counts: Dict[str, int] = {}
    flow: Dict[str, int] = {}
    for state in states:
        place = str(npc_life.routine_at(state, moment)["place"])
        counts[place] = counts.get(place, 0) + 1
        following = str(npc_life.routine_at(state, moment + 1.0 / 24.0)["place"])
        next_counts[following] = next_counts.get(following, 0) + 1
        if following != place:
            key = f"{place}->{following}"
            flow[key] = flow.get(key, 0) + 1
    capacities = {place: max(1, int(profile.get("residential", 0) + profile.get("commercial", 0) + profile.get("workplace", 0) + profile.get("tourist", 0))) for place, profile in npc_population.POPULATION_PROFILES.items()}
    density = {
        place: round(count / capacities.get(place, max(1, count)), 4)
        for place, count in sorted(counts.items())
    }
    bottlenecks = sorted([place for place, value in density.items() if value >= 0.8])
    average = sum(density.values()) / len(density) if density else 0.0
    return {
        "hour": round(float(hour), 3), "day": int(day), "people": len(states),
        "places": counts, "next_places": next_counts, "density": density,
        "bottlenecks": bottlenecks, "average_density": round(average, 4),
        "busiest_flow": sorted(flow.items(), key=lambda item: (-item[1], item[0]))[:3],
        "comfort": round(npc_life.clamp(1.0 - average), 4),
    }


