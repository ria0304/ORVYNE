"""Spatial NPC partitioning, player-aware LOD scheduling and budgets.

This is the *location / presentation* layer. Persistent life simulation
(needs, relationships, careers, life events) lives in :mod:`app.npc.life` and
:mod:`app.npc.runtime`; this module only:

  * resolves where an NPC actually is from its place graph / journey / nav node,
  * partitions NPCs into square world regions,
  * collects real player positions (durable cross-gateway sessions + saved state),
  * decides how often each NPC's derived spatial state is refreshed
    (full / reduced / lite / LOD),
  * persists that schedule in ``NpcLifeState.runtime["spatial"]`` so it survives
    restarts and gateway hand-off,
  * allocates a bounded per-pass budget to the nearest / most important /
    active-region NPCs.

Nothing here advances needs, relationships or careers, so the daily framework
step can run it without double-applying the persistent life simulation.
"""
from __future__ import annotations

import math
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .. import database
from .primitives import clamp

# Neighbourhood region cell (metres). Matches the frontend streaming cell.
REGION_SIZE = 48.0

# Distance bands (metres) from the nearest player.
FULL_RADIUS = 24.0
REDUCED_RADIUS = 96.0
LITE_RADIUS = 192.0

# Refresh cadence in spatial passes (one framework day step == one pass).
UPDATE_FREQUENCY: Dict[str, int] = {
    "full": 1,
    "reduced": 5,
    "lite": 15,
    "lod": 30,
}
_TIER_RANK = {"full": 0, "reduced": 1, "lite": 2, "lod": 3}

# Maximum NPCs that receive a persisted spatial refresh in one pass.
DEFAULT_BUDGET = 24


# ── Regions ─────────────────────────────────────────────────────────────

def region_key(x: float, z: float, size: float = REGION_SIZE) -> str:
    gx = int(math.floor(float(x) / size))
    gz = int(math.floor(float(z) / size))
    return f"region:{gx},{gz}"


# ── Coordinate resolution ───────────────────────────────────────────────

def _place_xy(place: str) -> Optional[Tuple[float, float]]:
    from . import world as npc_world

    node = npc_world.PLACE_GRAPH.get(str(place))
    pos = (node or {}).get("pos")
    if not pos:
        return None
    return float(pos[0]), float(pos[1])


def place_coordinates(place: str, db: Any = None) -> Optional[Tuple[float, float, str]]:
    """Resolve a named place to world ``(x, z)`` coordinates.

    The local place graph is authoritative for the neighbourhood; the persistent
    navigation graph is used as a fallback for destination/door nodes.
    """
    xy = _place_xy(place)
    if xy is not None:
        return xy[0], xy[1], "place_graph"
    if db is not None:
        try:
            row = (
                db.query(database.NavigationNode)
                .filter(
                    (database.NavigationNode.destination_id == place)
                    | (database.NavigationNode.node_id == f"door:{place}")
                )
                .first()
            )
        except Exception:  # noqa: BLE001 - nav table optional in focused tests
            row = None
        if row is not None:
            return float(row.x), float(row.z), "navigation_node"
    return None


def journey_coordinates(npc: Any) -> Optional[Tuple[float, float]]:
    """Interpolate an NPC along the current journey's legs (read-only)."""
    movement = getattr(npc, "movement", None) or {}
    journey = movement.get("journey") if isinstance(movement, dict) else None
    if not isinstance(journey, dict):
        return None
    legs = journey.get("legs") or []
    if not legs:
        return None
    elapsed = float(journey.get("elapsed", 0.0) or 0.0)
    covered = 0.0
    for leg in legs:
        minutes = float(leg.get("minutes", 0.0) or 0.0)
        if minutes > 0.0 and elapsed < covered + minutes:
            start = _place_xy(str(leg.get("from") or ""))
            end = _place_xy(str(leg.get("to") or ""))
            if start and end:
                local = clamp((elapsed - covered) / minutes)
                return (
                    start[0] + (end[0] - start[0]) * local,
                    start[1] + (end[1] - start[1]) * local,
                )
        covered += minutes
    return None


def resolve_position(npc: Any, db: Any = None) -> Dict[str, Any]:
    """Return the best known real position/region for one NPC."""
    place = str(getattr(npc, "current_place", None) or getattr(npc, "home_place", None) or "lane")
    journey = journey_coordinates(npc)
    moving = journey is not None
    if journey is not None:
        x, z = journey
        source = "journey"
    else:
        coords = place_coordinates(place, db)
        if coords is not None:
            x, z, source = coords
        else:
            home = str(getattr(npc, "home_place", "lane") or "lane")
            fallback = place_coordinates(home, db)
            if fallback is not None:
                x, z, source = fallback
                source = "home_fallback"
            else:
                x, z, source = 0.0, 0.0, "origin_fallback"
    return {
        "x": round(float(x), 3),
        "z": round(float(z), 3),
        "region": region_key(x, z),
        "place": place,
        "source": source,
        "moving": moving,
    }


# ── Player positions ────────────────────────────────────────────────────

def _coerce_xyz(payload: Any) -> Optional[Tuple[float, float]]:
    if not isinstance(payload, dict):
        return None
    x = payload.get("x", payload.get("pos_x"))
    z = payload.get("z", payload.get("pos_z"))
    if x is None or z is None:
        return None
    try:
        return float(x), float(z)
    except (TypeError, ValueError):
        return None


def collect_player_positions(db: Any, *, extra: Sequence[Any] = ()) -> List[Dict[str, Any]]:
    """Collect current player positions from durable cross-gateway state.

    Sources, in priority order: live ``PlayerWorldSessions`` positions, saved
    ``PlayerState`` coordinates, then any in-process positions supplied via
    ``extra`` (presence hub snapshots). Never raises: the spatial pass must
    survive a missing/locked table.
    """
    players: Dict[str, Dict[str, Any]] = {}
    now_epoch = time.time()

    if db is not None:
        try:
            sessions = db.query(database.PlayerWorldSessions).all()
        except Exception:  # noqa: BLE001
            sessions = []
        for row in sessions:
            try:
                if row.expires_epoch and float(row.expires_epoch) < now_epoch:
                    continue
            except (TypeError, ValueError):
                pass
            xyz = _coerce_xyz(row.position) or _coerce_xyz((row.state or {}).get("position"))
            if xyz is None:
                continue
            players[str(row.user_id)] = {
                "user_id": str(row.user_id), "x": round(xyz[0], 3), "z": round(xyz[1], 3),
                "source": "session",
            }

        try:
            states = db.query(database.PlayerState).all()
        except Exception:  # noqa: BLE001
            states = []
        for row in states:
            user_id = str(row.user_id)
            if user_id in players:
                continue
            try:
                x, z = float(row.pos_x), float(row.pos_z)
            except (TypeError, ValueError):
                continue
            if x == 0.0 and z == 0.0:
                continue
            players[user_id] = {"user_id": user_id, "x": round(x, 3), "z": round(z, 3), "source": "saved_state"}

    for item in extra:
        if isinstance(item, dict):
            user_id = str(item.get("user_id") or item.get("id") or "local")
            xyz = _coerce_xyz(item) or _coerce_xyz(item.get("position"))
        else:
            user_id = str(getattr(item, "user_id", None) or getattr(item, "id", "local"))
            position = getattr(item, "position", None)
            xyz = _coerce_xyz(position) or _coerce_xyz(item)
        if xyz is not None:
            players.setdefault(user_id, {"user_id": user_id, "x": round(xyz[0], 3), "z": round(xyz[1], 3), "source": "presence"})

    return list(players.values())


def normalize_player_positions(
    player_positions: Optional[Sequence[Any]],
    player_position: Optional[Tuple[float, float]],
    db: Any,
) -> List[Dict[str, Any]]:
    if player_positions is not None:
        result: List[Dict[str, Any]] = []
        for index, item in enumerate(player_positions):
            if isinstance(item, dict):
                xyz = _coerce_xyz(item)
                if xyz is not None:
                    result.append({"user_id": str(item.get("user_id") or f"p-{index}"), "x": xyz[0], "z": xyz[1]})
            elif isinstance(item, (tuple, list)) and len(item) >= 2:
                result.append({"user_id": f"p-{index}", "x": float(item[0]), "z": float(item[1])})
        return result
    if player_position is not None:
        return [{"user_id": "player", "x": float(player_position[0]), "z": float(player_position[1])}]
    return collect_player_positions(db)


# ── Tiering / importance ───────────────────────────────────────────────

def tier_for_distance(distance: Optional[float]) -> str:
    if distance is None or not math.isfinite(distance):
        return "lod"
    if distance <= FULL_RADIUS:
        return "full"
    if distance <= REDUCED_RADIUS:
        return "reduced"
    if distance <= LITE_RADIUS:
        return "lite"
    return "lod"


def nearest_player(x: float, z: float, players: Sequence[Dict[str, Any]]) -> Tuple[Optional[float], Optional[str]]:
    best: Optional[float] = None
    best_id: Optional[str] = None
    for player in players:
        try:
            distance = math.hypot(x - float(player["x"]), z - float(player["z"]))
        except (KeyError, TypeError, ValueError):
            continue
        if best is None or distance < best:
            best, best_id = distance, str(player.get("user_id") or "player")
    return best, best_id


def importance_score(npc: Any) -> float:
    relationships = getattr(npc, "relationships", None) or {}
    tie_count = len(relationships) if isinstance(relationships, dict) else 0
    reputation = getattr(npc, "reputation", None) or {}
    standing = float((reputation.get("self") or {}).get("standing", 0.5) or 0.5) if isinstance(reputation, dict) else 0.5
    return clamp(0.5 + 0.03 * tie_count + 0.2 * standing)


# ── Snapshot / partition ────────────────────────────────────────────────

def build_snapshot(
    npcs: Sequence[Any],
    db: Any = None,
    players: Optional[Sequence[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    players = list(players or [])
    snapshot: List[Dict[str, Any]] = []
    for npc in npcs:
        position = resolve_position(npc, db)
        distance, nearest_id = nearest_player(position["x"], position["z"], players)
        tier = tier_for_distance(distance)
        snapshot.append({
            "npc_id": str(getattr(npc, "npc_id", "") or ""),
            "x": position["x"],
            "z": position["z"],
            "region": position["region"],
            "place": position["place"],
            "source": position["source"],
            "moving": position["moving"],
            "distance": round(distance, 2) if distance is not None else None,
            "nearest_player": nearest_id,
            "tier": tier,
            "importance": round(importance_score(npc), 4),
        })
    return snapshot


def partition_by_region(snapshot: Sequence[Dict[str, Any]]) -> Dict[str, List[str]]:
    regions: Dict[str, List[str]] = {}
    for entry in snapshot:
        regions.setdefault(entry["region"], []).append(entry["npc_id"])
    return regions


# ── Persisted schedule ──────────────────────────────────────────────────

def _stored_spatial(npc: Any) -> Dict[str, Any]:
    runtime = getattr(npc, "runtime", None) or {}
    spatial = runtime.get("spatial") if isinstance(runtime, dict) else None
    return dict(spatial) if isinstance(spatial, dict) else {}


def is_due(entry: Dict[str, Any], stored: Dict[str, Any], tick: int) -> bool:
    last_tick = stored.get("last_tick")
    next_due = stored.get("next_due_tick")
    if last_tick is None or next_due is None:
        return True
    try:
        if tick >= int(next_due):
            return True
    except (TypeError, ValueError):
        return True
    stored_tier = str(stored.get("tier") or "")
    current_tier = str(entry.get("tier") or "lod")
    # A player approaching an NPC promotes it to a more urgent tier immediately.
    if stored_tier in _TIER_RANK and current_tier in _TIER_RANK:
        if _TIER_RANK[current_tier] < _TIER_RANK[stored_tier]:
            return True
    return False


def _priority(entry: Dict[str, Any], active_regions: set) -> Tuple[int, float, float]:
    return (
        0 if entry["region"] in active_regions else 1,
        float(entry["distance"]) if entry["distance"] is not None else 1e9,
        -float(entry["importance"]),
    )


# ── Main pass ───────────────────────────────────────────────────────────

def run_spatial_pass(
    db: Any,
    *,
    day: float = 0.0,
    tick: Optional[int] = None,
    player_positions: Optional[Sequence[Any]] = None,
    player_position: Optional[Tuple[float, float]] = None,
    budget: int = DEFAULT_BUDGET,
) -> Dict[str, Any]:
    """Partition NPCs, apply tiered scheduling and persist due spatial state.

    The pass is idempotent for a given ``tick``: once an NPC is processed its
    ``next_due_tick`` advances, so a replay at the same tick skips it.
    """
    if tick is None:
        tick = int(math.floor(float(day)))
    tick = int(tick)

    try:
        rows = db.query(database.NpcLifeState).all()
    except Exception:  # noqa: BLE001 - no table/session: nothing to do
        rows = []

    players = normalize_player_positions(player_positions, player_position, db)
    snapshot = build_snapshot(rows, db, players)
    regions = partition_by_region(snapshot)

    player_regions = {region_key(p["x"], p["z"]) for p in players}
    active_regions = set(player_regions)

    tiers = {"full": 0, "reduced": 0, "lite": 0, "lod": 0}
    for entry in snapshot:
        tiers[entry["tier"]] = tiers.get(entry["tier"], 0) + 1

    due: List[Tuple[Any, Dict[str, Any], Dict[str, Any]]] = []
    not_due = 0
    rows_by_id = {str(getattr(row, "npc_id", "") or ""): row for row in rows}
    for entry in snapshot:
        npc = rows_by_id.get(entry["npc_id"])
        if npc is None:
            continue
        stored = _stored_spatial(npc)
        if is_due(entry, stored, tick):
            due.append((npc, entry, stored))
        else:
            not_due += 1

    due.sort(key=lambda item: _priority(item[1], active_regions))
    effective_budget = max(1, int(budget))
    selected = due[:effective_budget]
    deferred = len(due) - len(selected)

    details: List[Dict[str, Any]] = []
    for npc, entry, stored in selected:
        frequency = UPDATE_FREQUENCY.get(entry["tier"], UPDATE_FREQUENCY["lod"])
        runtime = dict(getattr(npc, "runtime", None) or {})
        spatial = dict(stored)
        spatial.update({
            "x": entry["x"],
            "z": entry["z"],
            "region": entry["region"],
            "place": entry["place"],
            "source": entry["source"],
            "moving": entry["moving"],
            "distance": entry["distance"],
            "nearest_player": entry["nearest_player"],
            "tier": entry["tier"],
            "importance": entry["importance"],
            "last_tick": tick,
            "next_due_tick": tick + frequency,
            "updated_day": round(float(day), 4),
            "passes": int(stored.get("passes", 0) or 0) + 1,
        })
        runtime["spatial"] = spatial
        npc.runtime = runtime
        details.append({
            "npc_id": entry["npc_id"],
            "tier": entry["tier"],
            "region": entry["region"],
            "place": entry["place"],
            "x": entry["x"],
            "z": entry["z"],
            "distance": entry["distance"],
            "next_due_tick": tick + frequency,
        })

    return {
        "day": round(float(day), 4),
        "tick": tick,
        "total": len(snapshot),
        "updated": len(selected),
        "processed": len(selected),
        "skipped": not_due + deferred,
        "not_due": not_due,
        "deferred": deferred,
        "lod": tiers.get("lod", 0),
        "tiers": tiers,
        "regions": regions,
        "region_count": len(regions),
        "active_regions": sorted(active_regions),
        "player_count": len(players),
        "budget": effective_budget,
        "details": details,
    }


__all__ = [
    "DEFAULT_BUDGET",
    "REGION_SIZE",
    "UPDATE_FREQUENCY",
    "build_snapshot",
    "collect_player_positions",
    "is_due",
    "journey_coordinates",
    "nearest_player",
    "normalize_player_positions",
    "partition_by_region",
    "place_coordinates",
    "region_key",
    "resolve_position",
    "run_spatial_pass",
    "tier_for_distance",
]
