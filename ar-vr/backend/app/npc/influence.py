"""NPC 2.0 player reactions, story influence and AI identities.

Focused part of the story system; builds on reputation, the life core and the
society record, and is imported lazily by story.py.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from . import goals as npc_goals
from . import life as npc_life
from . import story as npc_story

# ── Player reactions to reputation, businesses and homes ───────────────

def react_to_player_reputation(state: Any, *, player_id: str, reputation: Any, now: float) -> Dict[str, Any]:
    """Treat the player differently because of what the player is known for."""
    standing = float(reputation.get("standing", 0.5)) if isinstance(reputation, dict) else float(reputation)
    trust = float(((state.relationships or {}).get(player_id) or {}).get("trust", 0.3))
    admiration = npc_story._clamp(0.5 * standing + 0.5 * trust)
    stimulus = "help" if standing >= 0.6 else ("insult" if standing <= 0.25 else "greeting")
    outcome = npc_story.react_to_player(state, player_id=player_id, stimulus=stimulus, now=now, context="your reputation")
    return {**outcome, "perceived_standing": round(standing, 4), "admiration": round(admiration, 4)}


def react_to_player_business(state: Any, *, player_id: str, business: Dict[str, Any], now: float) -> Dict[str, Any]:
    """An NPC visits and judges a player-owned business."""
    name = str(business.get("name") or "the player's business")
    reputation = float(business.get("reputation", 0.5))
    outcome = npc_story.react_to_player(state, player_id=player_id, stimulus="work_visit", now=now, context=f"at {name}")
    opinion = (
        f"I stopped by {name}. It was lovely."
        if reputation >= 0.5 else f"I stopped by {name}. It could use a little care."
    )
    npc_life.remember_event(
        state, kind="location", content=f"Visited the player's business {name}.", day=now,
        subject=player_id, participants=[player_id], importance=0.4,
    )
    return {**outcome, "text": f"{opinion} {outcome['text']}", "business": name, "business_reputation": reputation}


def react_to_player_home(state: Any, *, player_id: str, home: Dict[str, Any], now: float) -> Dict[str, Any]:
    """An NPC reacts to the player's home, its comfort and its welcome."""
    place = str(home.get("place") or "the player's home")
    condition = float(home.get("condition", 0.7))
    trust = float(((state.relationships or {}).get(player_id) or {}).get("trust", 0.3))
    stimulus = "private_visit" if trust >= 0.5 and condition >= 0.4 else "greeting"
    outcome = npc_story.react_to_player(state, player_id=player_id, stimulus=stimulus, now=now, context=f"at {place}")
    comfort = npc_story._clamp(0.6 * condition + 0.4 * trust)
    npc_life.remember_event(
        state, kind="location", content=f"Saw the player's home at {place}.", day=now,
        subject=player_id, participants=[player_id], importance=0.35,
    )
    return {**outcome, "home": place, "comfort": round(comfort, 4)}


# ── Player-independent stories the player can influence ───────────────

def personal_story_objectives(state: Any) -> List[Dict[str, Any]]:
    """The NPC's own goals, visible to a player without becoming quests."""
    return npc_goals.active_objectives(state)


def introduce_player_to(state: Any, *, player_id: str, friend_id: str, now: float) -> Dict[str, Any]:
    """An NPC decides to introduce the player to someone they know."""
    npc_life.apply_social_event(
        state, player_id, "help", now=now, entity_type="player", note="introduced a friend",
    )
    npc_life.remember_event(
        state, kind="social", content=f"Introduced the player to {friend_id}.", day=now,
        subject=player_id, participants=[friend_id], importance=0.5,
    )
    return {"introduced": True, "friend_id": friend_id, "player_id": player_id}


INFLUENCE_EFFECTS: Dict[str, float] = {
    "encourage": 0.15, "discourage": -0.12, "invest": 0.12, "warn": 0.05, "ignore": 0.0,
}


def player_influence_story(
    state: Any,
    *,
    player_id: str,
    choice: str,
    now: float,
    arc_id: Optional[str] = None,
) -> Dict[str, Any]:
    """A player's advice changes an NPC's ongoing story, for better or worse."""
    npc_story.ensure_story(state, now=now)
    story = dict(state.story)
    arcs = [dict(arc) for arc in (story.get("arcs") or [])]
    target = None
    if arc_id:
        target = next((arc for arc in arcs if arc.get("id") == arc_id and arc.get("status") == "active"), None)
    if target is None:
        target = next((arc for arc in reversed(arcs) if arc.get("status") == "active"), None)
    if target is None:
        return {"influenced": False, "reason": "no-active-arc"}
    delta = INFLUENCE_EFFECTS.get(str(choice), 0.0)
    target["progress"] = round(npc_story._clamp(float(target.get("progress", 0.0)) + delta), 4)
    history = list(target.get("history") or [])
    history.append({"day": round(float(now), 3), "kind": "player_influence", "player_id": player_id, "choice": choice})
    target["history"] = history[-20:]
    for index, arc in enumerate(arcs):
        if arc.get("id") == target["id"]:
            arcs[index] = target
    story["arcs"] = arcs
    state.story = story
    npc_life.apply_social_event(
        state, player_id, "help" if delta > 0 else "ignore", now=now, entity_type="player",
        note=f"player chose to {choice}",
    )
    npc_life.remember_event(
        state, kind="social", content=f"The player {choice}d my plans.", day=now,
        subject=player_id, participants=[player_id], importance=0.5,
        valence=0.4 if delta > 0 else -0.3,
    )
    return {"influenced": True, "arc_id": target["id"], "choice": choice, "progress": target["progress"], "delta": delta}


def ai_identity(state: Any, *, now: float) -> Dict[str, Any]:
    """A consistent, context-sensitive identity an AI dialogue layer can use.

    Everything is drawn from persisted state, so the same NPC sounds like the
    same person across sessions and gateways.
    """
    npc_story.ensure_reputation(state)
    npc_story.ensure_story(state, now=now)
    identity = state.identity or {}
    communication = identity.get("communication_style") or {}
    highlights = sorted(
        (memory for memory in (state.memories or []) if isinstance(memory, dict)),
        key=lambda memory: (-float(memory.get("importance", 0.0)), str(memory.get("id"))),
    )[:3]
    active_arcs = [arc for arc in ((state.story or {}).get("arcs") or []) if arc.get("status") == "active"]
    return {
        "npc_id": str(state.npc_id),
        "name": str(state.name),
        "occupation": (state.career or {}).get("occupation") or identity.get("occupation"),
        "persona": {
            "values": list(identity.get("values") or []),
            "beliefs": list(identity.get("beliefs") or []),
            "fears": list(identity.get("fears") or []),
            "interests": list(identity.get("interests") or []),
            "culture": identity.get("culture"),
            "backstory": identity.get("backstory"),
        },
        "voice": {
            "directness": communication.get("directness"),
            "warmth": communication.get("warmth"),
            "humour": communication.get("humour"),
            "formality": communication.get("formality"),
        },
        "memory_highlights": [str(memory.get("content")) for memory in highlights],
        "goals": npc_goals.active_objectives(state),
        "story": {
            "active_arcs": [arc.get("title") for arc in active_arcs],
            "milestones": len((state.story or {}).get("milestones") or []),
            "standing": float(((state.reputation or {}).get("self") or {}).get("standing", 0.5)),
        },
        "context_sensitive": True,
    }


