"""Authoritative navigation graph built from real city streets, buildings and obstacles.

The graph mirrors the deterministic street plan used by the client
(``frontend/src/lib/cityNetwork.ts`` and ``game/world/destinations.ts``) and
extends it with destination entrances, constructed buildings and durable
obstacle state stored in the shared database so every gateway routes against
the same physical world.
"""
from __future__ import annotations

import copy
import hashlib
import heapq
import math
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import sqlalchemy as sa
from sqlalchemy.orm import Session

from .. import database
from .living import core as living_core

CITY_GRID_STEP = 24.0
CITY_GRID_LIMIT = 96.0
CITY_SNAP_DISTANCE = 20.0
EDGE_CLEARANCE = 0.5
OBSTACLE_TTL_SECONDS = 300
MAX_EXTRA_NODES = 160

WALK_METRES_PER_MINUTE = 72.0
DRIVE_METRES_PER_MINUTE = 600.0

OBSTACLE_ROAD_WORK = "road_work"
OBSTACLE_BUILDING = "building"
OBSTACLE_VEHICLE = "vehicle"
OBSTACLE_TEMPORARY = "temporary"
OBSTACLE_CONSTRUCTION = "construction"

CITY_CATEGORY_ANCHORS: Dict[str, Tuple[float, float]] = {
    "residential": (0.0, 0.0),
    "commercial": (48.0, 48.0),
    "cultural": (0.0, 48.0),
    "recreational": (0.0, -48.0),
    "community": (0.0, -24.0),
    "landmark": (0.0, -24.0),
    "public": (0.0, 24.0),
}

SITE_ENTRANCES: Dict[str, Tuple[float, float]] = {
    "orvyne-museum": (-8.7, -16.5),
    "luxury-shopping-avenue": (53.4, 2.0),
    "jewellery-district": (53.4, -10.0),
    "theme-parks": (53.4, -22.0),
    "furniture-market": (53.4, -34.0),
    "technology-centre": (53.4, -46.0),
    "food-markets": (42.6, 2.0),
    "entertainment-complex": (42.6, -10.0),
    "libraries-bookstores": (42.6, -34.0),
    "wellness-centre": (42.6, -46.0),
    "luxury-residences": (-42.6, 2.0),
    "apartment-towers": (-42.6, -10.0),
    "waterfront-residences": (-42.6, -34.0),
    "mountain-retreats": (-42.6, -46.0),
    "countryside-villas": (-53.4, 2.0),
    "orvyne-beach": (-53.4, -10.0),
    "sports-complex": (-53.4, -22.0),
    "island-getaway": (-53.4, -34.0),
    "botanical-gardens": (-53.4, -46.0),
    "art-galleries": (-18.0, -89.4),
    "historical-quarter": (-6.0, -89.4),
    "concert-venues": (6.0, -89.4),
    "theatres": (18.0, -89.4),
    "cultural-festivals": (0.0, -78.6),
}


@dataclass(frozen=True)
class NavNode:
    node_id: str
    x: float
    z: float
    kind: str = "junction"
    destination_id: Optional[str] = None
    indoor: bool = False
    region_key: str = ""


@dataclass(frozen=True)
class NavSegment:
    edge_id: str
    from_node: str
    to_node: str
    distance: float
    feature: str = "street"
    region_key: str = ""


@dataclass(frozen=True)
class CityPlan:
    nodes: Dict[str, NavNode]
    segments: List[NavSegment]
    adjacency: Dict[str, List[str]]
    entrances: Dict[str, str]
    segment_by_pair: Dict[frozenset, NavSegment]


def _node_id(x: float, z: float) -> str:
    return f"grid:{int(x)},{int(z)}"


def _grid_values(limit: float = CITY_GRID_LIMIT) -> List[float]:
    values: List[float] = []
    current = -limit
    while current <= limit:
        values.append(current)
        current += CITY_GRID_STEP
    return values


def _distance(a: Tuple[float, float], b: Tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def point_segment_distance(point: Tuple[float, float], a: Tuple[float, float], b: Tuple[float, float]) -> float:
    dx, dz = b[0] - a[0], b[1] - a[1]
    length_squared = dx * dx + dz * dz
    t = max(0.0, min(1.0, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dz) / length_squared)) if length_squared else 0.0
    return math.hypot(point[0] - a[0] - dx * t, point[1] - a[1] - dz * t)


def _nearest_free_junction(
    nodes: Dict[str, NavNode],
    target: Tuple[float, float],
    used: set,
) -> Optional[NavNode]:
    candidates = [
        node for node in nodes.values()
        if node.kind == "junction" and node.node_id not in used
    ]
    if not candidates:
        return None
    return min(candidates, key=lambda node: (_distance((node.x, node.z), target), node.node_id))


def _metadata_point(metadata: Any) -> Optional[Tuple[float, float]]:
    if not isinstance(metadata, dict):
        return None
    if "x" in metadata and "z" in metadata:
        try:
            return (float(metadata["x"]), float(metadata["z"]))
        except (TypeError, ValueError):
            return None
    position = metadata.get("position") or metadata.get("entrance")
    if isinstance(position, dict) and "x" in position and "z" in position:
        try:
            return (float(position["x"]), float(position["z"]))
        except (TypeError, ValueError):
            return None
    if isinstance(position, (list, tuple)) and len(position) >= 2:
        try:
            return (float(position[0]), float(position[1]))
        except (TypeError, ValueError):
            return None
    return None


def _world_geometry(db: Optional[Session]) -> List[Tuple[str, Tuple[float, float], str, Dict[str, Any]]]:
    if db is None:
        return []
    geometry: List[Tuple[str, Tuple[float, float], str, Dict[str, Any]]] = []
    inspector = sa.inspect(db.get_bind())
    for model, metadata_attr in (
        (database.CityBuilding, "building_metadata"),
        (database.CityDistrict, "district_metadata"),
        (database.CityDevelopmentProject, "project_metadata"),
        (database.DistrictLandmark, "details"),
        (database.UtilityService, None),
    ):
        if not inspector.has_table(model.__tablename__):
            continue
        for row in db.query(model).all():
            point = _metadata_point(getattr(row, metadata_attr, None)) if metadata_attr else None
            if point is None:
                continue
            identifier = getattr(row, "building_id", None) or getattr(row, "district_id", None) \
                or getattr(row, "project_id", None) or getattr(row, "landmark_id", None) \
                or getattr(row, "service_id", None)
            destination = getattr(row, "destination_id", "")
            status = str(getattr(row, "status", "operational") or "operational")
            geometry.append((str(identifier or destination), point, status, {
                "destination_id": destination,
                "source": model.__tablename__,
                "status": status,
            }))
    return geometry


def build_city_plan(db: Optional[Session] = None) -> CityPlan:
    values = _grid_values()
    nodes: Dict[str, NavNode] = {}
    for x in values:
        for z in values:
            node_id = _node_id(x, z)
            nodes[node_id] = NavNode(
                node_id=node_id, x=x, z=z, kind="junction",
                region_key=living_core.region_key(x, z),
            )
    for node_id, kind in (
        (_node_id(0, 0), "home"),
        (_node_id(0, -48), "plaza"),
        (_node_id(0, 48), "city"),
        (_node_id(48, 48), "mall"),
    ):
        node = nodes.get(node_id)
        if node is not None:
            nodes[node_id] = NavNode(
                node_id=node.node_id, x=node.x, z=node.z, kind=kind,
                region_key=node.region_key,
            )

    segments: List[NavSegment] = []
    for x in values:
        for i in range(len(values) - 1):
            a = nodes[_node_id(x, values[i])]
            b = nodes[_node_id(x, values[i + 1])]
            edge_id = f"street:vert:{int(x)}:{int(values[i])}:{int(values[i + 1])}"
            segments.append(NavSegment(
                edge_id=edge_id, from_node=a.node_id, to_node=b.node_id,
                distance=_distance((a.x, a.z), (b.x, b.z)), feature="street",
                region_key=living_core.region_key((a.x + b.x) / 2, (a.z + b.z) / 2),
            ))
    for z in values:
        for i in range(len(values) - 1):
            a = nodes[_node_id(values[i], z)]
            b = nodes[_node_id(values[i + 1], z)]
            edge_id = f"street:horz:{int(values[i])}:{int(values[i + 1])}:{int(z)}"
            segments.append(NavSegment(
                edge_id=edge_id, from_node=a.node_id, to_node=b.node_id,
                distance=_distance((a.x, a.z), (b.x, b.z)), feature="street",
                region_key=living_core.region_key((a.x + b.x) / 2, (a.z + b.z) / 2),
            ))

    used: set = set()
    entrances: Dict[str, str] = {}

    def attach_entrance(destination_id: str, point: Tuple[float, float], *, indoor: bool = False) -> None:
        if destination_id in entrances or len(nodes) >= 81 + MAX_EXTRA_NODES:
            return
        junction = _nearest_free_junction(nodes, point, used)
        if junction is None:
            return
        used.add(junction.node_id)
        nodes[junction.node_id] = NavNode(
            node_id=junction.node_id, x=junction.x, z=junction.z, kind="destination",
            destination_id=destination_id, region_key=junction.region_key,
        )
        door_id = f"door:{destination_id}"
        door = NavNode(
            node_id=door_id, x=point[0], z=point[1], kind="door",
            destination_id=destination_id, indoor=indoor,
            region_key=living_core.region_key(point[0], point[1]),
        )
        nodes[door_id] = door
        segments.append(NavSegment(
            edge_id=f"seg:{door_id}", from_node=junction.node_id, to_node=door_id,
            distance=_distance((junction.x, junction.z), point), feature="door",
            region_key=door.region_key,
        ))
        entrances[destination_id] = door_id

    for destination_id, point in SITE_ENTRANCES.items():
        attach_entrance(destination_id, point)

    seen_destinations = set(entrances)
    for identifier, point, status, details in _world_geometry(db):
        if status in (
            "under_construction", "planned", "blocked", "closed", "damaged",
            "demolished", "removed",
        ):
            continue
        if len(nodes) >= 81 + MAX_EXTRA_NODES:
            break
        attach_entrance(identifier, point)
        destination = details.get("destination_id")
        if destination and destination not in seen_destinations:
            nearest = min(
                (node for node in nodes.values() if node.kind == "junction"),
                key=lambda node: _distance((node.x, node.z), point),
                default=None,
            )
            if nearest is not None:
                attach_entrance(destination, point)
                seen_destinations.add(destination)

    adjacency: Dict[str, List[str]] = {node_id: [] for node_id in nodes}
    segment_by_pair: Dict[frozenset, NavSegment] = {}
    for segment in segments:
        adjacency.setdefault(segment.from_node, []).append(segment.to_node)
        adjacency.setdefault(segment.to_node, []).append(segment.from_node)
        segment_by_pair[frozenset({segment.from_node, segment.to_node})] = segment
    return CityPlan(
        nodes=nodes, segments=segments, adjacency=adjacency,
        entrances=entrances, segment_by_pair=segment_by_pair,
    )


def obstacle_payload(row: database.NavigationObstacle) -> Dict[str, Any]:
    return {
        "id": row.obstacle_id,
        "obstacle_id": row.obstacle_id,
        "x": float(row.x),
        "z": float(row.z),
        "kind": row.kind,
        "radius": float(row.radius),
        "description": row.description or "",
        "active": bool(row.active),
        "durable": bool(row.durable),
        "source": row.source,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "last_seen": float(row.last_seen or 0.0),
        "expires_at": row.expires_at.isoformat() if row.expires_at else None,
        "details": dict(row.details or {}),
    }


def _coerce_utc(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
    return None


def active_obstacles(
    db: Session,
    *,
    now: Optional[Any] = None,
    x: Optional[float] = None,
    z: Optional[float] = None,
    radius: Optional[float] = None,
) -> List[Dict[str, Any]]:
    now_dt = _coerce_utc(now) or datetime.now(timezone.utc)
    rows = db.query(database.NavigationObstacle).filter_by(active=True).all()
    result: List[Dict[str, Any]] = []
    for row in rows:
        if row.expires_at is not None:
            expires = _coerce_utc(row.expires_at)
            if expires is not None and expires <= now_dt:
                continue
        if not row.durable and now_dt.timestamp() - float(row.last_seen or 0.0) > OBSTACLE_TTL_SECONDS:
            continue
        payload = obstacle_payload(row)
        if x is not None and z is not None and radius is not None:
            dist = abs(payload["x"] - x) + abs(payload["z"] - z)
            if dist > radius + payload["radius"]:
                continue
        result.append(payload)
    result.sort(key=lambda item: item["obstacle_id"])
    return result


def upsert_obstacle(
    db: Session,
    obstacle_id: str,
    *,
    x: float,
    z: float,
    kind: str,
    radius: float = 5.0,
    description: str = "",
    durable: bool = False,
    source: Optional[str] = None,
    ttl_seconds: Optional[float] = None,
    details: Optional[Dict[str, Any]] = None,
    now: Optional[float] = None,
    last_seen: Optional[float] = None,
) -> Dict[str, Any]:
    timestamp = float(last_seen if last_seen is not None else (now if now is not None else time.time()))
    row = db.query(database.NavigationObstacle).filter_by(obstacle_id=obstacle_id).first()
    if row is None:
        row = database.NavigationObstacle(obstacle_id=obstacle_id, created_at=datetime.now(timezone.utc))
        db.add(row)
    row.x = float(x)
    row.z = float(z)
    row.kind = str(kind)
    row.radius = max(0.0, float(radius))
    row.description = str(description or "")
    row.durable = bool(durable)
    row.source = source
    row.active = True
    row.last_seen = timestamp
    row.details = dict(details or {})
    if durable:
        row.expires_at = None
    elif ttl_seconds is not None:
        row.expires_at = datetime.now(timezone.utc) + timedelta(seconds=max(0.0, float(ttl_seconds)))
    elif row.expires_at is not None and not details:
        row.expires_at = None
    db.flush()
    return obstacle_payload(row)


def remove_obstacle(db: Session, obstacle_id: str) -> bool:
    row = db.query(database.NavigationObstacle).filter_by(obstacle_id=obstacle_id).first()
    if row is None:
        return False
    row.active = False
    row.updated_at = datetime.now(timezone.utc)
    db.flush()
    return True


def clear_stale_obstacles(db: Session, *, now: Optional[Any] = None) -> int:
    now_dt = _coerce_utc(now) or datetime.now(timezone.utc)
    rows = db.query(database.NavigationObstacle).filter_by(active=True, durable=False).all()
    removed = 0
    for row in rows:
        expired = row.expires_at is not None and (_coerce_utc(row.expires_at) or now_dt) <= now_dt
        stale = now_dt.timestamp() - float(row.last_seen or 0.0) > OBSTACLE_TTL_SECONDS
        if expired or stale:
            row.active = False
            row.updated_at = now_dt
            removed += 1
    if removed:
        db.flush()
    return removed


def blocked_edges_for_obstacles(
    plan: CityPlan,
    obstacles: Sequence[Dict[str, Any]],
    *,
    clearance: float = EDGE_CLEARANCE,
) -> Dict[str, str]:
    blocked: Dict[str, str] = {}
    for obstacle in obstacles:
        explicit = (obstacle.get("details") or {}).get("edge_ids") or []
        for edge_id in explicit:
            blocked[str(edge_id)] = f"obstacle:{obstacle['id']}"
        point = (float(obstacle["x"]), float(obstacle["z"]))
        radius = float(obstacle.get("radius", 5.0)) + clearance
        for segment in plan.segments:
            if segment.edge_id in blocked:
                continue
            a, b = plan.nodes[segment.from_node], plan.nodes[segment.to_node]
            if point_segment_distance(point, (a.x, a.z), (b.x, b.z)) <= radius:
                blocked[segment.edge_id] = f"obstacle:{obstacle['id']}"
    return blocked


def _obstacle_signature(obstacles: Sequence[Dict[str, Any]]) -> str:
    raw = "|".join(
        f"{item['id']}:{item['kind']}:{item['x']:.2f}:{item['z']:.2f}:{item['radius']:.2f}:{item.get('details') or ''}"
        for item in obstacles
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _fingerprint(plan: CityPlan, blocked: Dict[str, str]) -> str:
    parts = [
        f"n:{node.node_id}:{node.x:.2f}:{node.z:.2f}:{node.kind}:{node.destination_id or ''}"
        for node in sorted(plan.nodes.values(), key=lambda item: item.node_id)
    ]
    parts.extend(
        f"e:{seg.edge_id}:{seg.from_node}:{seg.to_node}:{seg.distance:.2f}:{'B' if seg.edge_id in blocked else 'O'}"
        for seg in sorted(plan.segments, key=lambda item: item.edge_id)
    )
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:32]


def _replace_graph_rows(db: Session, plan: CityPlan, blocked: Dict[str, str], revision: int) -> None:
    db.query(database.NavigationEdge).delete(synchronize_session="fetch")
    db.query(database.NavigationNode).delete(synchronize_session="fetch")
    for node in plan.nodes.values():
        db.add(database.NavigationNode(
            node_id=node.node_id, revision=revision, x=node.x, z=node.z,
            kind=node.kind, destination_id=node.destination_id,
            region_key=node.region_key,
            details={"indoor": node.indoor},
        ))
    for segment in plan.segments:
        reason = blocked.get(segment.edge_id)
        db.add(database.NavigationEdge(
            edge_id=segment.edge_id, revision=revision,
            from_node=segment.from_node, to_node=segment.to_node,
            distance=segment.distance, feature=segment.feature,
            blocked=reason is not None, block_reason=reason,
            region_key=segment.region_key,
        ))
    db.flush()


def sync_navigation_graph(
    db: Session,
    *,
    day: int = 0,
    force: bool = False,
) -> Dict[str, Any]:
    plan = build_city_plan(db)
    obstacles = active_obstacles(db)
    blocked = blocked_edges_for_obstacles(plan, obstacles)
    fingerprint = _fingerprint(plan, blocked)
    state = db.query(database.NavigationGraphState).filter_by(scope="city").first()
    if state is not None and state.fingerprint == fingerprint and not force:
        return {
            "scope": "city", "revision": int(state.revision), "changed": False,
            "fingerprint": fingerprint, "node_count": int(state.node_count),
            "edge_count": int(state.edge_count),
            "blocked_edge_count": int(state.blocked_edge_count),
            "generated_day": int(state.generated_day),
        }
    revision = (int(state.revision) if state is not None else 0) + 1
    _replace_graph_rows(db, plan, blocked, revision)
    if state is None:
        state = database.NavigationGraphState(scope="city")
        db.add(state)
    state.revision = revision
    state.fingerprint = fingerprint
    state.node_count = len(plan.nodes)
    state.edge_count = len(plan.segments)
    state.blocked_edge_count = len(blocked)
    state.generated_day = int(day)
    state.details = {
        "obstacles": len(obstacles),
        "destinations": len(plan.entrances),
        "obstacle_signature": _obstacle_signature(obstacles),
    }
    state.updated_at = datetime.now(timezone.utc)
    db.flush()
    return {
        "scope": "city", "revision": revision, "changed": True,
        "fingerprint": fingerprint, "node_count": len(plan.nodes),
        "edge_count": len(plan.segments), "blocked_edge_count": len(blocked),
        "generated_day": int(day),
    }


def navigation_manifest(db: Session, *, auto_sync: bool = True) -> Dict[str, Any]:
    state = db.query(database.NavigationGraphState).filter_by(scope="city").first()
    if state is not None and auto_sync and _obstacle_signature(active_obstacles(db)) != (state.details or {}).get("obstacle_signature"):
        result = sync_navigation_graph(db, day=int(state.generated_day))
        state = db.query(database.NavigationGraphState).filter_by(scope="city").first()
    if state is None:
        result = sync_navigation_graph(db)
    else:
        result = {
            "scope": "city", "revision": int(state.revision),
            "fingerprint": state.fingerprint,
            "node_count": int(state.node_count),
            "edge_count": int(state.edge_count),
            "blocked_edge_count": int(state.blocked_edge_count),
            "generated_day": int(state.generated_day),
        }
    result["obstacles"] = active_obstacles(db)
    return result


def gateway_snapshot(db: Session, *, auto_sync: bool = True) -> Dict[str, Any]:
    manifest = navigation_manifest(db, auto_sync=auto_sync)
    revision = manifest["revision"]
    nodes = [
        {"id": row.node_id, "x": row.x, "z": row.z, "kind": row.kind,
         "destination_id": row.destination_id, "region_key": row.region_key}
        for row in db.query(database.NavigationNode).filter_by(revision=revision).all()
    ]
    edges = [
        {"id": row.edge_id, "from": row.from_node, "to": row.to_node,
         "distance": row.distance, "feature": row.feature,
         "blocked": bool(row.blocked), "block_reason": row.block_reason}
        for row in db.query(database.NavigationEdge).filter_by(revision=revision).all()
    ]
    manifest["nodes"] = nodes
    manifest["edges"] = edges
    return manifest


def _load_graph(db: Session, *, auto_sync: bool = True) -> Tuple[int, str, Dict[str, NavNode], Dict[str, List[NavSegment]], Dict[frozenset, str]]:
    manifest = navigation_manifest(db, auto_sync=auto_sync)
    revision = int(manifest["revision"])
    fingerprint = str(manifest.get("fingerprint") or "")
    nodes: Dict[str, NavNode] = {
        row.node_id: NavNode(
            node_id=row.node_id, x=float(row.x), z=float(row.z),
            kind=row.kind, destination_id=row.destination_id,
            indoor=bool((row.details or {}).get("indoor", False)),
            region_key=row.region_key or "",
        )
        for row in db.query(database.NavigationNode).filter_by(revision=revision).all()
    }
    adjacency: Dict[str, List[NavSegment]] = {node_id: [] for node_id in nodes}
    blocked: Dict[frozenset, str] = {}
    for row in db.query(database.NavigationEdge).filter_by(revision=revision).all():
        segment = NavSegment(
            edge_id=row.edge_id, from_node=row.from_node, to_node=row.to_node,
            distance=float(row.distance), feature=row.feature,
            region_key=row.region_key or "",
        )
        adjacency.setdefault(segment.from_node, []).append(segment)
        adjacency.setdefault(segment.to_node, []).append(segment)
        if row.blocked:
            blocked[frozenset({segment.from_node, segment.to_node})] = row.block_reason or "blocked"
    return revision, fingerprint, nodes, adjacency, blocked


# ── Route result cache ──────────────────────────────────────────────────
# Routes are deterministic for a given graph fingerprint, mode, endpoints and
# extra blocks. The graph is fully replaced (new revision/fingerprint) whenever
# geometry or obstacles change, so fingerprint is the invalidation key.

ROUTE_CACHE_MAX = 512
_ROUTE_CACHE: "OrderedDict[Tuple[Any, ...], Dict[str, Any]]" = OrderedDict()


def _route_cache_key(
    fingerprint: str,
    mode: str,
    start: Any,
    destination: Any,
    snap_distance: float,
    avoid: Iterable[str],
    blocked_edges: Iterable[Any],
) -> Tuple[Any, ...]:
    def endpoint_key(value: Any) -> Any:
        if isinstance(value, (tuple, list)) and len(value) >= 2:
            try:
                return ("xy", round(float(value[0]), 2), round(float(value[1]), 2))
            except (TypeError, ValueError):
                return ("raw", str(value))
        return ("id", str(value))

    return (
        fingerprint,
        mode,
        round(float(snap_distance), 2),
        endpoint_key(start),
        endpoint_key(destination),
        tuple(sorted(str(item) for item in avoid)),
        tuple(sorted(str(item) for item in blocked_edges)),
    )


def _route_cache_get(key: Tuple[Any, ...]) -> Optional[Dict[str, Any]]:
    cached = _ROUTE_CACHE.get(key)
    if cached is None:
        return None
    _ROUTE_CACHE.move_to_end(key)
    return copy.deepcopy(cached)


def _route_cache_put(key: Tuple[Any, ...], result: Dict[str, Any]) -> None:
    _ROUTE_CACHE[key] = copy.deepcopy(result)
    _ROUTE_CACHE.move_to_end(key)
    while len(_ROUTE_CACHE) > ROUTE_CACHE_MAX:
        _ROUTE_CACHE.popitem(last=False)


def clear_route_cache() -> None:
    _ROUTE_CACHE.clear()


def _resolve_endpoint(
    endpoint: Any,
    nodes: Dict[str, NavNode],
    entrances: Dict[str, str],
    *,
    snap_distance: float,
) -> List[Tuple[str, float]]:
    if isinstance(endpoint, (tuple, list)) and len(endpoint) >= 2:
        try:
            x, z = float(endpoint[0]), float(endpoint[1])
        except (TypeError, ValueError):
            return []
        return _snap_sources((x, z), nodes, snap_distance)
    key = str(endpoint)
    if key in nodes:
        return [(key, 0.0)]
    if key in entrances and entrances[key] in nodes:
        return [(entrances[key], 0.0)]
    if "," in key:
        try:
            x, z = (float(part.strip()) for part in key.split(",", 1))
        except ValueError:
            return []
        return _snap_sources((x, z), nodes, snap_distance)
    if key.startswith("region:"):
        return []
    return []


def _snap_sources(
    point: Tuple[float, float],
    nodes: Dict[str, NavNode],
    snap_distance: float,
) -> List[Tuple[str, float]]:
    sources: Dict[str, float] = {}
    for node in nodes.values():
        distance = _distance((node.x, node.z), point)
        if distance <= snap_distance and distance < sources.get(node.node_id, math.inf):
            sources[node.node_id] = distance
    return sorted(sources.items(), key=lambda item: (item[1], item[0]))


def _edge_minutes(segment: NavSegment, mode: str) -> Optional[float]:
    if mode == "drive" and segment.feature in ("door", "stairs", "elevator"):
        return None
    speed = DRIVE_METRES_PER_MINUTE if mode == "drive" else WALK_METRES_PER_MINUTE
    penalty = 0.3 if segment.feature in ("door", "crosswalk") else 0.0
    if segment.feature == "elevator":
        penalty += 2.0
    return segment.distance / speed + penalty


def plan_world_route(
    db: Session,
    start: Any,
    destination: Any,
    *,
    mode: str = "walk",
    avoid: Iterable[str] = (),
    blocked_edges: Iterable[Any] = (),
    auto_sync: bool = True,
    snap_distance: float = CITY_SNAP_DISTANCE,
    use_cache: bool = True,
) -> Dict[str, Any]:
    revision, fingerprint, nodes, adjacency, blocked = _load_graph(db, auto_sync=auto_sync)
    cache_key = _route_cache_key(fingerprint, mode, start, destination, snap_distance, avoid, blocked_edges)
    if use_cache:
        cached = _route_cache_get(cache_key)
        if cached is not None:
            return cached
    entrances = {node.destination_id: node.node_id for node in nodes.values() if node.destination_id}
    sources = dict(_resolve_endpoint(start, nodes, entrances, snap_distance=snap_distance))
    goals = dict(_resolve_endpoint(destination, nodes, entrances, snap_distance=snap_distance))
    if not sources or not goals:
        return {"reachable": False, "reason": "endpoint-unknown", "route": [], "legs": [], "minutes": None, "revision": revision}
    goal_ids = set(goals)
    avoided = set(avoid)
    resolved_avoid: set = set()
    for item in avoided:
        resolved_avoid.update(goal for goal, _ in _resolve_endpoint(item, nodes, entrances, snap_distance=snap_distance))
    extra_blocked = {item for item in blocked_edges if isinstance(item, str)}
    heap: List[Tuple[float, Tuple[str, ...], str]] = []
    best: Dict[str, float] = {}
    previous: Dict[str, Tuple[str, NavSegment]] = {}
    source_costs = dict(sources)
    for node_id, cost in sources.items():
        best[node_id] = cost / WALK_METRES_PER_MINUTE
        heapq.heappush(heap, (best[node_id], (node_id,), node_id))
    found: Optional[Tuple[str, Tuple[str, ...], float]] = None
    while heap:
        cost, path, node_id = heapq.heappop(heap)
        if node_id in goal_ids:
            found = (node_id, path, cost)
            break
        if cost > best.get(node_id, math.inf):
            continue
        for segment in adjacency.get(node_id, []):
            pair = frozenset({segment.from_node, segment.to_node})
            other = segment.to_node if segment.from_node == node_id else segment.from_node
            if other in resolved_avoid and other not in goal_ids:
                continue
            if pair in blocked or segment.edge_id in extra_blocked or segment.edge_id in avoided:
                continue
            step = _edge_minutes(segment, mode)
            if step is None:
                continue
            total = cost + step
            if total < best.get(other, math.inf):
                best[other] = total
                previous[other] = (node_id, segment)
                heapq.heappush(heap, (total, path + (other,), other))
    if found is None:
        return {"reachable": False, "reason": "no-route", "route": [], "legs": [], "minutes": None, "revision": revision}
    goal_id, _, minutes = found
    route: List[str] = []
    cursor = goal_id
    while True:
        route.append(cursor)
        if cursor in source_costs:
            break
        parent = previous.get(cursor)
        if parent is None:
            break
        cursor = parent[0]
    route.reverse()
    legs: List[Dict[str, Any]] = []
    distance = 0.0
    for a, b in zip(route, route[1:]):
        pair = frozenset({a, b})
        leg_segment = next((item for item in adjacency.get(a, []) if frozenset({item.from_node, item.to_node}) == pair), None)
        if leg_segment is None:
            continue
        distance += leg_segment.distance
        legs.append({
            "from": a, "to": b, "edge_id": leg_segment.edge_id,
            "feature": leg_segment.feature, "distance": round(leg_segment.distance, 3),
            "minutes": round(float(_edge_minutes(leg_segment, mode) or 0.0), 4),
            "indoor_start": nodes[a].indoor, "indoor_end": nodes[b].indoor,
        })
    # The heap cost already includes the source snap (seeded as metres/speed);
    # only the destination snap still has to be added. Distance adds both
    # off-graph snap connectors.
    source_snap_m = float(source_costs.get(route[0], 0.0) or 0.0)
    goal_snap_m = float(goals.get(route[-1], 0.0) or 0.0)
    total_minutes = round(float(minutes) + goal_snap_m / WALK_METRES_PER_MINUTE, 4)
    total_distance = round(distance + source_snap_m + goal_snap_m, 3)
    result = {
        "reachable": True, "route": route,
        "coordinates": [{"x": nodes[item].x, "z": nodes[item].z} for item in route],
        "legs": legs, "minutes": total_minutes,
        "distance": total_distance, "revision": revision,
    }
    if use_cache:
        _route_cache_put(cache_key, result)
    return result


def recalculate_routes(db: Session, *, day: int = 0) -> Dict[str, Any]:
    return sync_navigation_graph(db, day=day, force=True)
