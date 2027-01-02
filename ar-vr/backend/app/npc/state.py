"""Unified NPC state facade over the parallel life/depth/legacy systems.

The world-scoped ``NpcLifeState`` row is canonical. Per-player depth
(``NpcDepthState``) and legacy friendship/interaction tables still carry
useful UI history, so this module reads them together into one bounded,
JSON-safe payload instead of making callers stitch the three schemas.

Read-only: nothing here creates rows or mutates simulation state.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from .. import database
from .primitives import clamp


def _life_view(state: Any, user_id: str, *, now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    if state is None:
        return None
    from . import life as npc_life

    moment = float(now if now is not None else getattr(state, "simulated_until", 0.0) or 0.0)
    snapshot = npc_life.state_payload(state, now=moment)
    relationships = getattr(state, "relationships", None) or {}
    player_record = (
        relationships.get(user_id)
        or relationships.get("__player__")
        or {}
    )
    if not isinstance(player_record, dict):
        player_record = {}
    runtime = getattr(state, "runtime", None) or {}
    return {
        "npc_id": snapshot.get("npc_id", ""),
        "name": snapshot.get("name", ""),
        "archetype": snapshot.get("archetype", ""),
        "version": int(snapshot.get("version", 0) or 0),
        "current_activity": snapshot.get("current_activity", "idle"),
        "current_place": snapshot.get("current_place", ""),
        "mood": snapshot.get("mood", 0.0),
        "needs": dict(snapshot.get("needs") or {}),
        "emotions": dict(snapshot.get("emotions") or {}),
        "dominant_emotion": snapshot.get("dominant_emotion", "neutral"),
        "expression": snapshot.get("expression") or {},
        "top_memories": list(snapshot.get("top_memories") or [])[:3],
        "player_relationship": dict(player_record),
        "network": dict(snapshot.get("network") or {}),
        "career": dict(getattr(state, "career", None) or {}),
        "finances": dict(getattr(state, "finances", None) or {}),
        "housing": dict(getattr(state, "housing", None) or {}),
        "family": dict(getattr(state, "family", None) or {}),
        "education": dict(getattr(state, "education", None) or {}),
        "reputation": dict(getattr(state, "reputation", None) or {}),
        "story": dict(getattr(state, "story", None) or {}),
        "spatial": dict(runtime.get("spatial") or {}) if isinstance(runtime, dict) else {},
        "simulated_until": moment,
    }

def _depth_view(row: Any, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if payload is not None:
        source = payload
    elif row is not None:
        source = {
            "relationship": getattr(row, "relationship", "neutral"),
            "affinity": getattr(row, "affinity", 0.0),
            "interactions": getattr(row, "interactions", 0),
            "gifts": getattr(row, "gifts", 0),
            "goal_progress": getattr(row, "goal_progress", 0.0),
            "mood": getattr(row, "mood", 0.5),
            "energy": getattr(row, "energy", 0.5),
            "seen_outfits": list(getattr(row, "seen_outfits", None) or []),
            "current_activity": getattr(row, "current_activity", None),
        }
    else:
        source = {}
    return {
        "relationship": str(source.get("relationship") or "neutral"),
        "affinity": round(float(source.get("affinity") or 0.0), 4),
        "interactions": int(source.get("interactions") or 0),
        "gifts": int(source.get("gifts") or 0),
        "goal_progress": round(float(source.get("goal_progress") or 0.0), 4),
        "mood": round(float(source.get("mood") if source.get("mood") is not None else 0.5), 4),
        "energy": round(float(source.get("energy") if source.get("energy") is not None else 0.5), 4),
        "seen_outfits": list(source.get("seen_outfits") or [])[-10:],
        "current_activity": source.get("current_activity"),
    }


def _legacy_view(legacy_row: Any, friendship_row: Any) -> Dict[str, Any]:
    return {
        "enabled": bool(getattr(legacy_row, "enabled", True)) if legacy_row is not None else True,
        "interaction_count": int(getattr(legacy_row, "interaction_count", 0) or 0) if legacy_row is not None else 0,
        "familiarity": int(getattr(legacy_row, "familiarity", 0) or 0) if legacy_row is not None else 0,
        "affinity": int(getattr(legacy_row, "affinity", 0) or 0) if legacy_row is not None else 0,
        "friendship_points": int(getattr(friendship_row, "points", 0) or 0) if friendship_row is not None else 0,
        "friendship_talks": int(getattr(friendship_row, "talks", 0) or 0) if friendship_row is not None else 0,
    }


def _network(
    life: Optional[Dict[str, Any]],
    depth_row: Any,
) -> Dict[str, str]:
    network: Dict[str, str] = {}
    for source in (
        (life or {}).get("player_relationship") or {},
        {},
    ):
        if isinstance(source, dict):
            for key, value in source.items():
                if isinstance(value, dict):
                    network[str(key)] = str(value.get("kind") or "neutral")
                elif value:
                    network[str(key)] = str(value)
    depth_network = getattr(depth_row, "npc_relationships", None) if depth_row is not None else None
    if isinstance(depth_network, dict):
        for key, value in depth_network.items():
            network.setdefault(str(key), str(value))
    return network


def deep_state_from_rows(
    *,
    user_id: str,
    npc_id: str,
    life_state: Any = None,
    depth_row: Any = None,
    depth_payload: Optional[Dict[str, Any]] = None,
    legacy_row: Any = None,
    friendship_row: Any = None,
    hour: float = 12.0,
    weather: str = "clear",
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """Merge already-fetched records into one canonical deep-state payload."""
    life = _life_view(life_state, user_id, now=now)
    depth = _depth_view(depth_row, depth_payload)
    legacy = _legacy_view(legacy_row, friendship_row)
    source = "npc_life" if life is not None else "npc_depth"
    activity = (life or {}).get("current_activity") or depth.get("current_activity") or "idle"
    place = (life or {}).get("current_place") or ""
    relationship = depth.get("relationship") or "neutral"
    player_life_relationship = (life or {}).get("player_relationship") or {}
    if player_life_relationship.get("kind"):
        relationship = str(player_life_relationship["kind"])
    network = dict((life or {}).get("network") or {})
    network.update(_network(life, depth_row))

    return {
        "npc_id": str(npc_id),
        "source": source,
        "canonical_source": source,
        "sources": {
            "life": life is not None,
            "depth": depth_row is not None or depth_payload is not None,
            "legacy": legacy_row is not None or friendship_row is not None,
        },
        "summary": {
            "name": (life or {}).get("name") or "",
            "archetype": (life or {}).get("archetype") or "",
            "activity": str(activity),
            "place": str(place),
            "mood": life.get("mood") if life is not None else depth.get("mood", 0.5),
            "emotion": life.get("dominant_emotion") if life is not None else None,
            "relationship": relationship,
            "bond": round(float(player_life_relationship.get("trust", 0.0) or 0.0), 3)
            if player_life_relationship else round(float(depth.get("affinity", 0.0)), 3),
            "hour": round(clamp(float(hour), 0.0, 24.0), 2),
            "weather": weather,
        },
        "life": life,
        "player": depth,
        "legacy": legacy,
        "network": network,
        "needs": (life or {}).get("needs", {}),
        "memories": (life or {}).get("top_memories", []),
    }


def deep_state(
    db: Any,
    user_id: str,
    npc_id: str,
    *,
    hour: float = 12.0,
    weather: str = "clear",
    depth_row: Any = None,
    depth_payload: Optional[Dict[str, Any]] = None,
    life_state: Any = None,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """Read the canonical life row plus player depth/legacy rows for one NPC."""
    if life_state is None:
        try:
            life_state = (
                db.query(database.NpcLifeState)
                .filter_by(npc_id=str(npc_id))
                .first()
            )
        except Exception:  # noqa: BLE001 - table optional in focused tests
            life_state = None
    if depth_row is None and depth_payload is None:
        try:
            depth_row = (
                db.query(database.NpcDepthState)
                .filter_by(user_id=user_id, npc_id=str(npc_id))
                .first()
            )
        except Exception:  # noqa: BLE001
            depth_row = None
    try:
        legacy_row = db.query(database.NpcStates).filter_by(user_id=user_id, npc_id=str(npc_id)).first()
    except Exception:  # noqa: BLE001
        legacy_row = None
    try:
        friendship_row = db.query(database.NpcFriendship).filter_by(user_id=user_id, npc_id=str(npc_id)).first()
    except Exception:  # noqa: BLE001
        friendship_row = None
    return deep_state_from_rows(
        user_id=user_id,
        npc_id=npc_id,
        life_state=life_state,
        depth_row=depth_row,
        depth_payload=depth_payload,
        legacy_row=legacy_row,
        friendship_row=friendship_row,
        hour=hour,
        weather=weather,
        now=now,
    )


def summarize_deep_state(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Compact subset suitable for list rows and friend drawers."""
    summary = dict(payload.get("summary") or {})
    life = payload.get("life") or {}
    player = payload.get("player") or {}
    legacy = payload.get("legacy") or {}
    life_player = life.get("player_relationship") or {}
    interactions = (
        int(life_player.get("interactions", 0))
        if life_player else int(player.get("interactions", 0))
    )
    return {
        "source": payload.get("canonical_source") or payload.get("source") or "npc_depth",
        **summary,
        "interactions": interactions,
        "friendship_points": int(legacy.get("friendship_points", 0)),
        "top_memory": ((life.get("top_memories") or [{}])[0].get("content") if life.get("top_memories") else None),
    }


__all__ = [
    "deep_state",
    "deep_state_from_rows",
    "summarize_deep_state",
]
