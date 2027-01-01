"""Spatial NPC partitioning, player-aware LOD scheduling and budgets.

This is the *location / presentation* layer. Persistent life simulation
(needs, relationships, careers, life events) lives in :mod:`app.npc.life` and
:mod:`app.npc.runtime`; this module only:

  * resolves where an NPC actually is from its place graph / journey / nav node,
  * partitions NPCs into square world regions and indexes positions by region,
  * collects real player positions (durable cross-gateway sessions + saved state),
  * computes nearest-player distances only inside regions near a player,
  * decides how often each NPC's derived spatial state is refreshed
    (full / reduced / lite / LOD) with priority ageing so deferred NPCs are
    never starved by nearer ones,
  * adapts the per-pass budget to the available processing capacity,
  * persists that schedule in ``NpcLifeState.runtime["spatial"]`` so it survives
    restarts and gateway hand-off.

Nothing here advances needs, relationships or careers, so the daily framework
step can run it without double-applying the persistent life simulation.
"""
from __future__ import annotations

import math
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy.exc import IntegrityError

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

# Fairness: an NPC deferred this many consecutive due passes is promoted ahead
# of the ordinary distance ranking even if it is far from every player.
FAIRNESS_AGE_LIMIT = 12
AGE_DISTANCE_CREDIT = 18.0
MAX_AGE_CREDIT = 360.0
MIN_CAPACITY_FACTOR = 0.25
MAX_CAPACITY_FACTOR = 2.0


# ── Regions ─────────────────────────────────────────────────────────────

def region_key(x: float, z: float, size: float = REGION_SIZE) -> str:
    gx = int(math.floor(float(x) / size))
    gz = int(math.floor(float(z) / size))
    return f"region:{gx},{gz}"


def _region_cell(region: str) -> Optional[Tuple[int, int]]:
    body = str(region or "")
    if not body.startswith("region:"):
        return None
    parts = body[len("region:"):].split(",")
    if len(parts) != 2:
        parts = body[len("region:"):].split(":")
    if len(parts) != 2:
        return None
    try:
        return int(parts[0]), int(parts[1])
    except ValueError:
        return None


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

    The frontend world anchors (``population.PLACE_ALIASES`` and
    ``navigation_graph.SITE_ENTRANCES``) are authoritative so NPC positions share
    the player's coordinate system. Local place-graph names without a world
    anchor fall back to the neighbour graph, then the persistent navigation
    graph for destination/door nodes.
    """
    from . import population as npc_population

    key = str(place or "").strip().lower()
    local = _place_xy(place)
    if local is not None and key not in npc_population.PLACE_ALIASES:
        try:
            from ..world.navigation_graph import SITE_ENTRANCES
            in_world = key in SITE_ENTRANCES
        except Exception:  # noqa: BLE001
            in_world = False
        if not in_world:
            return local[0], local[1], "place_graph"

    xy = npc_population._place_coordinates(key)
    source = "world_anchors"
    if db is not None:
        try:
            row = (
                db.query(database.NavigationNode)
                .filter(
                    (database.NavigationNode.destination_id == key)
                    | (database.NavigationNode.node_id == f"door:{key}")
                )
                .first()
            )
        except Exception:  # noqa: BLE001 - nav table optional in focused tests
            row = None
        if row is not None:
            return float(row.x), float(row.z), "navigation_node"
    return xy[0], xy[1], source


def journey_coordinates(npc: Any, db: Any = None) -> Optional[Tuple[float, float]]:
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
            # Same authoritative coordinate system as stationary NPCs and players.
            origin, target = str(leg.get("from") or ""), str(leg.get("to") or "")
            start = place_coordinates(origin, db) if origin else None
            end = place_coordinates(target, db) if target else None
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
    journey = journey_coordinates(npc, db)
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


# ── Region index ────────────────────────────────────────────────────────

class NpcSpatialIndex:
    """Region-partitioned index of NPC and player positions.

    Nearest-player distance is evaluated only for NPCs whose region rectangle
    lies within ``LITE_RADIUS`` of a player. Everything else is immediately
    classed as ``lod`` without a per-NPC distance loop.
    """

    def __init__(
        self,
        npcs: Sequence[Any],
        db: Any = None,
        players: Optional[Sequence[Dict[str, Any]]] = None,
        player_position: Optional[Tuple[float, float]] = None,
    ) -> None:
        self.players = normalize_player_positions(players, player_position, db)
        self.player_regions = {region_key(p["x"], p["z"]) for p in self.players}
        self.active_regions = set(self.player_regions)
        self.entries: List[Dict[str, Any]] = []
        self.rows_by_id: Dict[str, Any] = {}
        self.by_region: Dict[str, List[Dict[str, Any]]] = {}
        self.region_bounds: Dict[str, Tuple[float, float, float, float]] = {}
        self.distance_queries = 0

        for npc in npcs:
            npc_id = str(getattr(npc, "npc_id", "") or "")
            position = resolve_position(npc, db)
            entry = {
                "npc_id": npc_id,
                "x": position["x"],
                "z": position["z"],
                "region": position["region"],
                "place": position["place"],
                "source": position["source"],
                "moving": position["moving"],
                "distance": None,
                "nearest_player": None,
                "tier": "lod",
                "importance": round(importance_score(npc), 4),
            }
            self.entries.append(entry)
            self.rows_by_id[npc_id] = npc
            self.by_region.setdefault(entry["region"], []).append(entry)
            if entry["region"] not in self.region_bounds:
                cell = _region_cell(entry["region"])
                if cell is not None:
                    gx, gz = cell
                    self.region_bounds[entry["region"]] = (
                        gx * REGION_SIZE, gz * REGION_SIZE,
                        (gx + 1) * REGION_SIZE, (gz + 1) * REGION_SIZE,
                    )

        self._assign_distances()

    def _assign_distances(self) -> None:
        for player in self.players:
            px, pz = float(player["x"]), float(player["z"])
            player_id = str(player.get("user_id") or "player")
            for region, entries in self.by_region.items():
                bounds = self.region_bounds.get(region)
                if bounds is None:
                    lower = 0.0
                else:
                    min_x, min_z, max_x, max_z = bounds
                    dx = min(max(px - min_x, 0.0), max_x - px) if min_x <= px <= max_x else min(abs(px - min_x), abs(px - max_x))
                    dz = min(max(pz - min_z, 0.0), max_z - pz) if min_z <= pz <= max_z else min(abs(pz - min_z), abs(pz - max_z))
                    lower = math.hypot(dx, dz)
                if lower > LITE_RADIUS:
                    continue
                for entry in entries:
                    self.distance_queries += 1
                    distance = math.hypot(entry["x"] - px, entry["z"] - pz)
                    if entry["distance"] is None or distance < entry["distance"]:
                        entry["distance"] = distance
                        entry["nearest_player"] = player_id
        for entry in self.entries:
            distance = entry["distance"]
            entry["distance"] = round(distance, 2) if distance is not None else None
            entry["tier"] = tier_for_distance(distance)

    def query_region(self, region: str) -> List[Dict[str, Any]]:
        return list(self.by_region.get(region, ()))

    def query_radius(self, x: float, z: float, radius: float) -> List[Dict[str, Any]]:
        min_gx = int(math.floor((x - radius) / REGION_SIZE))
        max_gx = int(math.floor((x + radius) / REGION_SIZE))
        min_gz = int(math.floor((z - radius) / REGION_SIZE))
        max_gz = int(math.floor((z + radius) / REGION_SIZE))
        found: List[Dict[str, Any]] = []
        for gx in range(min_gx, max_gx + 1):
            for gz in range(min_gz, max_gz + 1):
                for entry in self.by_region.get(f"region:{gx},{gz}", ()):
                    if math.hypot(entry["x"] - x, entry["z"] - z) <= radius:
                        found.append(entry)
        return found


def build_snapshot(
    npcs: Sequence[Any],
    db: Any = None,
    players: Optional[Sequence[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    return NpcSpatialIndex(npcs, db=db, players=players).entries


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


def _write_spatial(npc: Any, spatial: Dict[str, Any]) -> None:
    runtime = dict(getattr(npc, "runtime", None) or {})
    runtime["spatial"] = spatial
    npc.runtime = runtime


def is_due(entry: Dict[str, Any], stored: Dict[str, Any], tick: int, *, age: int = 0) -> bool:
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
    return age >= FAIRNESS_AGE_LIMIT


def _priority(entry: Dict[str, Any], active_regions: set, stored: Dict[str, Any]) -> Tuple[Any, ...]:
    try:
        age = max(0, int(stored.get("deferred_age", 0) or 0))
    except (TypeError, ValueError):
        age = 0
    distance = entry["distance"]
    credit = min(MAX_AGE_CREDIT, age * AGE_DISTANCE_CREDIT)
    effective_distance = (
        float(distance) - credit
        if distance is not None
        else LITE_RADIUS + REGION_SIZE - credit
    )
    active = entry["region"] in active_regions or age >= FAIRNESS_AGE_LIMIT
    try:
        last_tick = int(stored.get("last_tick", 0) or 0)
    except (TypeError, ValueError):
        last_tick = 0
    return (
        0 if active else 1,
        effective_distance,
        -float(entry["importance"]),
        last_tick,
        entry["npc_id"],
    )


def adaptive_budget(
    base_budget: int,
    *,
    capacity_factor: Optional[float] = None,
    due_count: int = 0,
) -> int:
    """Scale a pass budget to the available processing capacity.

    ``capacity_factor`` below 1 tightens the budget when workers are overloaded;
    above 1 allows extra NPCs to catch up when there is spare capacity. At the
    neutral value 1.0 the configured budget is preserved.
    """
    base = max(1, int(base_budget))
    if capacity_factor is None:
        return base
    factor = clamp(float(capacity_factor), MIN_CAPACITY_FACTOR, MAX_CAPACITY_FACTOR)
    ceiling = max(base, int(base * MAX_CAPACITY_FACTOR))
    return max(1, min(ceiling, int(round(base * factor))))


def _next_pass_tick(db: Any, tick: Optional[int]) -> int:
    if tick is not None:
        return int(tick)
    state = getattr(database, "NpcSpatialPassState", None)
    if state is None or db is None:
        return 1
    # Increment inside the database: the row lock held until commit stops two
    # gateways from claiming the same pass number.
    bump = {state.pass_tick: state.pass_tick + 1}
    if not db.query(state).filter(state.id == 1).update(bump, synchronize_session=False):
        try:
            with db.begin_nested():
                db.add(state(id=1, pass_tick=1))
            return 1
        except IntegrityError:  # another gateway created the row first
            db.query(state).filter(state.id == 1).update(bump, synchronize_session=False)
    return int(db.query(state.pass_tick).filter(state.id == 1).scalar())


# ── Indexed schedule ───────────────────────────────────────────────────

SYNC_BATCH = 500
MIN_CANDIDATES = 200


def _regions_near(players: Sequence[Dict[str, Any]]) -> List[str]:
    keys: set = set()
    reach = int(math.ceil(LITE_RADIUS / REGION_SIZE))
    for player in players:
        gx = int(math.floor(float(player["x"]) / REGION_SIZE))
        gz = int(math.floor(float(player["z"]) / REGION_SIZE))
        for dx in range(-reach, reach + 1):
            for dz in range(-reach, reach + 1):
                keys.add(f"region:{gx + dx},{gz + dz}")
    return sorted(keys)


def _sync_slots(db: Any) -> None:
    """Create slots for NPCs that do not have one yet (bounded per pass)."""
    npc, slot = database.NpcLifeState, database.NpcSpatialSlot
    missing = (
        db.query(npc)
        .outerjoin(slot, slot.npc_id == npc.npc_id)
        .filter(slot.npc_id.is_(None))
        .limit(SYNC_BATCH)
        .all()
    )
    seen: set = set()
    for row in missing:
        if row.npc_id in seen:
            continue
        seen.add(row.npc_id)
        position = resolve_position(row, db)
        db.add(slot(npc_id=row.npc_id, region=position["region"], tier="lod",
                    next_due_tick=0, deferred_age=0))
    db.flush()


def _load_candidates(db: Any, tick: int, players: Sequence[Dict[str, Any]], budget: int) -> List[Any]:
    """Load only due NPCs plus NPCs a player may just have approached."""
    slot = database.NpcSpatialSlot
    limit = max(MIN_CANDIDATES, int(budget) * 10)
    order = (slot.deferred_age.desc(), slot.next_due_tick, slot.npc_id)
    ids = [r[0] for r in db.query(slot.npc_id).filter(slot.next_due_tick <= tick).order_by(*order).limit(limit)]
    near = _regions_near(players)
    if near:
        ids += [r[0] for r in db.query(slot.npc_id).filter(
            slot.region.in_(near), slot.tier != "full", slot.next_due_tick > tick,
        ).order_by(*order).limit(limit)]
    if not ids:
        return []
    return db.query(database.NpcLifeState).filter(database.NpcLifeState.npc_id.in_(ids)).all()


# ── Main pass ───────────────────────────────────────────────────────────

def run_spatial_pass(
    db: Any,
    *,
    day: float = 0.0,
    tick: Optional[int] = None,
    player_positions: Optional[Sequence[Any]] = None,
    player_position: Optional[Tuple[float, float]] = None,
    budget: int = DEFAULT_BUDGET,
    capacity_factor: Optional[float] = None,
    commit: bool = False,
) -> Dict[str, Any]:
    """Partition NPCs, apply fair tiered scheduling and persist due state.

    The pass is idempotent for a given ``tick``: once an NPC is processed its
    ``next_due_tick`` advances, so a replay at the same tick skips it. Deferred
    NPCs accrue ``deferred_age`` so they gain priority on later passes instead
    of being starved by nearer NPCs. Flushes only; the caller owns the commit.
    """
    pass_tick = _next_pass_tick(db, tick)
    players = normalize_player_positions(player_positions, player_position, db)
    requested = adaptive_budget(budget, capacity_factor=capacity_factor)

    rows: List[Any] = []
    total = backlog = 0
    if db is not None:
        _sync_slots(db)
        slot_model = database.NpcSpatialSlot
        total = db.query(database.NpcLifeState).count()
        backlog = db.query(slot_model).filter(slot_model.next_due_tick <= pass_tick).count()
        rows = _load_candidates(db, pass_tick, players, requested)

    index = NpcSpatialIndex(rows, db=db, players=players)
    snapshot = index.entries
    regions = partition_by_region(snapshot)

    tiers = {"full": 0, "reduced": 0, "lite": 0, "lod": 0}
    for entry in snapshot:
        tiers[entry["tier"]] = tiers.get(entry["tier"], 0) + 1

    due: List[Tuple[Any, Dict[str, Any], Dict[str, Any], int]] = []
    for entry in snapshot:
        npc = index.rows_by_id.get(entry["npc_id"])
        if npc is None:
            continue
        stored = _stored_spatial(npc)
        age = int(stored.get("deferred_age", 0) or 0)
        if is_due(entry, stored, pass_tick, age=age):
            due.append((npc, entry, stored, age))

    due.sort(key=lambda item: _priority(item[1], index.active_regions, item[2]))
    effective_budget = adaptive_budget(budget, capacity_factor=capacity_factor, due_count=len(due))
    selected = due[:effective_budget]
    deferred = max(len(due), backlog) - len(selected)
    not_due = max(0, total - len(selected) - deferred)

    details: List[Dict[str, Any]] = []
    deferred_ages: Dict[str, int] = {}
    for npc, entry, stored, age in selected:
        frequency = UPDATE_FREQUENCY.get(entry["tier"], UPDATE_FREQUENCY["lod"])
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
            "last_tick": pass_tick,
            "next_due_tick": pass_tick + frequency - 1,
            "deferred_age": 0,
            "updated_day": round(float(day), 4),
            "passes": int(stored.get("passes", 0) or 0) + 1,
        })
        _write_spatial(npc, spatial)
        details.append({
            "npc_id": entry["npc_id"],
            "tier": entry["tier"],
            "region": entry["region"],
            "place": entry["place"],
            "x": entry["x"],
            "z": entry["z"],
            "distance": entry["distance"],
            "age": age,
            "last_tick": pass_tick,
            "next_due_tick": pass_tick + frequency - 1,
        })

    for npc, entry, stored, age in due[effective_budget:]:
        next_age = age + 1
        spatial = dict(stored)
        spatial.update({
            "region": entry["region"],
            "tier": entry["tier"],
            "distance": entry["distance"],
            "deferred_age": next_age,
            "last_seen_tick": pass_tick,
        })
        _write_spatial(npc, spatial)
        deferred_ages[entry["npc_id"]] = next_age

    if db is not None:
        slot_model = database.NpcSpatialSlot
        ids = [entry["npc_id"] for entry in snapshot]
        slots = {s.npc_id: s for s in db.query(slot_model).filter(slot_model.npc_id.in_(ids))} if ids else {}
        for npc_id, slot_row in slots.items():
            stored = _stored_spatial(index.rows_by_id[npc_id])
            slot_row.region = str(stored.get("region") or slot_row.region)
            slot_row.tier = str(stored.get("tier") or slot_row.tier)
            slot_row.next_due_tick = int(stored.get("next_due_tick", slot_row.next_due_tick) or 0)
            slot_row.deferred_age = int(stored.get("deferred_age", 0) or 0)
        db.flush()
        if commit:
            db.commit()

    return {
        "day": round(float(day), 4),
        "tick": pass_tick,
        "total": total,
        "updated": len(selected),
        "processed": len(selected),
        "skipped": not_due + deferred,
        "loaded": len(snapshot),
        "not_due": not_due,
        "deferred": deferred,
        "deferred_ages": deferred_ages,
        "lod": tiers.get("lod", 0),
        "tiers": tiers,
        "regions": regions,
        "region_count": len(regions),
        "active_regions": sorted(index.active_regions),
        "player_count": len(index.players),
        "distance_queries": index.distance_queries,
        "budget": effective_budget,
        "capacity_factor": capacity_factor,
        "details": details,
    }


__all__ = [
    "AGE_DISTANCE_CREDIT",
    "DEFAULT_BUDGET",
    "FAIRNESS_AGE_LIMIT",
    "MAX_AGE_CREDIT",
    "NpcSpatialIndex",
    "REGION_SIZE",
    "UPDATE_FREQUENCY",
    "adaptive_budget",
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
