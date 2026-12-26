"""Coordinated personal agents over one authorised context.

ORVYNE does not run several disconnected chatbots. Each agent is a narrow,
declared capability bundle:

- it may read only the context domains and tools listed in its spec;
- every read goes through the same gateway services Luna uses, scoped to the
  authenticated user;
- briefs are assembled deterministically from real data, so an agent never
  invents a fact, and anything unavailable is reported as unavailable.

Luna orchestrates the agents through the ``consult_agent`` tool, and the world
UI can request the same brief directly.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from .luna import context as luna_context
from .luna import tools as luna_tools


@dataclass(frozen=True)
class AgentSpec:
    key: str
    title: str
    description: str
    domains: Tuple[str, ...]
    tools: Tuple[str, ...]


AGENTS: Dict[str, AgentSpec] = {
    "fashion": AgentSpec(
        "fashion", "Fashion agent",
        "Wardrobe, saved looks and fitting-room guidance.",
        ("wardrobe", "tryon"), ("get_wardrobe", "get_tryon", "get_looks"),
    ),
    "architecture": AgentSpec(
        "architecture", "Architecture agent",
        "Home layout, room functions and furniture.",
        ("home", "world"), ("get_home",),
    ),
    "jewellery": AgentSpec(
        "jewellery", "Jewellery agent",
        "Saved jewellery designs and equipped pieces.",
        ("jewellery",), ("get_jewellery",),
    ),
    "world": AgentSpec(
        "world", "World assistant",
        "Where you are, the time and what is happening nearby.",
        ("world", "activity"), ("get_world",),
    ),
    "organiser": AgentSpec(
        "organiser", "Organisation agent",
        "Reminders, companion animals and your recent memories.",
        ("memory",), ("get_reminders", "get_pets", "get_recent_memories"),
    ),
}


class AgentError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def list_agents() -> List[Dict[str, Any]]:
    return [
        {
            "key": spec.key,
            "title": spec.title,
            "description": spec.description,
            "domains": list(spec.domains),
            "tools": list(spec.tools),
        }
        for spec in AGENTS.values()
    ]


def get_agent(name: str) -> AgentSpec:
    spec = AGENTS.get((name or "").strip().lower())
    if spec is None:
        raise AgentError(404, f"Unknown agent: {name}")
    return spec


def _results_by_name(results: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    return {str(result.get("name")): result for result in results}


def _summarise(agent: str, results: List[Dict[str, Any]]) -> Tuple[List[str], List[str]]:
    by_name = _results_by_name(results)
    highlights: List[str] = []
    unavailable: List[str] = []
    for result in results:
        if result.get("ok"):
            continue
        data = result.get("data") or {}
        reason = result.get("error") or data.get("error") or "unavailable"
        unavailable.append(f"{result.get('name')}: {reason}")

    if agent == "fashion":
        wardrobe = (by_name.get("get_wardrobe") or {}).get("data") or {}
        garments = wardrobe.get("garments") or []
        outfits = wardrobe.get("saved_outfits") or []
        highlights.append(f"{len(garments)} garment(s) in your wardrobe and {len(outfits)} saved look(s).")
        tryon = (by_name.get("get_tryon") or {}).get("data") or {}
        if tryon.get("selected_garment"):
            highlights.append(f"You are currently trying on {tryon['selected_garment']}.")
        elif tryon.get("previews"):
            highlights.append(f"{len(tryon['previews'])} fitting preview(s) are available.")
        if not garments:
            highlights.append("Your wardrobe is empty - add garments in WYA and I can suggest outfits.")

    elif agent == "architecture":
        home = (by_name.get("get_home") or {}).get("data") or {}
        room_functions = home.get("room_functions") or {}
        furniture = home.get("furniture") or []
        highlights.append(f"You are in {home.get('current_room') or 'your home'} with {len(furniture)} placed furniture item(s).")
        if room_functions:
            assigned = ", ".join(f"{room}={function}" for room, function in list(room_functions.items())[:4])
            highlights.append(f"Room functions: {assigned}.")
        else:
            highlights.append("No rooms have a function assigned yet - try the World overview.")
        if not furniture:
            highlights.append("No furniture is placed yet - build a piece or place one from your inventory.")

    elif agent == "jewellery":
        jewellery = (by_name.get("get_jewellery") or {}).get("data") or {}
        designs = jewellery.get("saved_designs") or []
        equipped = jewellery.get("equipped_items") or []
        highlights.append(f"{len(designs)} saved design(s) and {len(equipped)} equipped jewellery piece(s).")
        latest = designs[0] if designs and isinstance(designs[0], dict) else None
        if latest:
            summary = ", ".join(str(latest[key]) for key in ("jewelry_type", "metal", "gemstone") if latest.get(key))
            highlights.append(f"Most recent design: {summary or latest.get('design_id', 'saved design')}.")
        if not designs:
            highlights.append("No designs yet - the VELARIS studio can generate your first one.")

    elif agent == "world":
        world = (by_name.get("get_world") or {}).get("data") or {}
        place = world.get("room") or world.get("location") or "your neighbourhood"
        conditions = [str(world[key]) for key in ("weather", "season") if world.get(key)]
        when = world.get("simulated_time")
        if when:
            conditions.append(f"time {when}")
        highlights.append(f"You are at {place}" + (f" ({', '.join(conditions)})" if conditions else "") + ".")
        crafting = world.get("crafting") or []
        if crafting:
            highlights.append(f"{len(crafting)} crafting item(s) are nearby.")

    elif agent == "organiser":
        reminders = (by_name.get("get_reminders") or {}).get("data") or {}
        pending = reminders.get("reminders") or []
        highlights.append(f"{len(pending)} pending reminder(s).")
        if pending:
            highlights.append(f"Next up: {pending[0].get('text')} at {pending[0].get('due_at')}.")
        pets = (by_name.get("get_pets") or {}).get("data") or {}
        pet_list = pets.get("pets") or []
        if pet_list:
            highlights.append("Companions: " + ", ".join(f"{p.get('name')} ({p.get('mood')})" for p in pet_list) + ".")
        else:
            highlights.append("You have not adopted a companion animal yet.")
        recent = (by_name.get("get_recent_memories") or {}).get("data") or {}
        recent_list = recent.get("memories") or []
        if recent_list:
            highlights.append(f"Recently: {recent_list[0].get('title')}.")

    return highlights, unavailable


async def build_brief(
    name: str,
    user_id: str,
    db: Session,
    wya_token: Optional[str] = None,
) -> Dict[str, Any]:
    """Assemble one agent's brief from authorised, user-scoped data only."""
    spec = get_agent(name)
    engine = luna_context.LunaContextEngine(user_id, db, wya_token=wya_token)
    ctx = await engine.aggregate(include=list(spec.domains))
    context = {
        domain: {
            "status": getattr(ctx, domain).status.value,
            "source": getattr(ctx, domain).source.value,
            "error": getattr(ctx, domain).error,
        }
        for domain in spec.domains
    }

    results: List[Dict[str, Any]] = []
    for tool_name in spec.tools:
        result = await luna_tools.execute_tool(tool_name, user_id, db, {}, wya_token=wya_token)
        results.append({
            "name": result.tool,
            "ok": bool(result.ok),
            "error": result.error,
            "data": result.data,
        })

    highlights, unavailable = _summarise(spec.key, results)
    return {
        "agent": {"key": spec.key, "title": spec.title, "description": spec.description},
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "context": context,
        "tools": [{"name": item["name"], "ok": item["ok"], "error": item["error"]} for item in results],
        "highlights": highlights,
        "unavailable": unavailable,
    }
