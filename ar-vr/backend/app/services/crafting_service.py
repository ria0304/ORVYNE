from __future__ import annotations

import copy
import math
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...app import crafting, database
from ..services import inventory_service, progression_service

MAX_WORLD_INTERACTION_DISTANCE = 4.0
MAX_COLLECTION_REQUESTS_PER_MINUTE = 60


class CraftingError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()
_RATE_LIMITS: dict[str, deque[float]] = defaultdict(deque)
_RATE_GUARD = threading.Lock()


def user_lock(user_id: str) -> threading.RLock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(user_id, threading.RLock())


def enforce_rate_limit(user_id: str) -> None:
    now = time.monotonic()
    with _RATE_GUARD:
        events = _RATE_LIMITS[user_id]
        while events and now - events[0] > 60:
            events.popleft()
        if len(events) >= MAX_COLLECTION_REQUESTS_PER_MINUTE:
            raise CraftingError(429, "Too many crafting requests; try again shortly")
        events.append(now)


def _db_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _json_list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, list) else []


def _json_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _progression_dict(row: database.CraftingProgress | None) -> dict[str, Any]:
    if row is None:
        return {
            "resources_collected": 0,
            "items_crafted": 0,
            "xp": 0,
            "level": 1,
            "recipes_discovered": [],
        }
    xp = max(0, int(row.xp or 0))
    return {
        "resources_collected": max(0, int(row.resources_collected or 0)),
        "items_crafted": max(0, int(row.items_crafted or 0)),
        "xp": xp,
        "level": max(1, int(row.level or crafting.level_for_xp(xp))),
        "recipes_discovered": _json_list(row.recipes_discovered),
    }


def get_or_create_progress(db: Session, user_id: str) -> database.CraftingProgress:
    row = db.query(database.CraftingProgress).filter_by(user_id=user_id).first()
    if row is None:
        row = database.CraftingProgress(user_id=user_id, xp=0, level=1, recipes_discovered=[])
        db.add(row)
        db.flush()
    return row


def _cross_app_counts(db: Session, user_id: str) -> dict[str, Any]:
    saved_looks = db.query(database.OutfitSaves).filter_by(user_id=user_id).count()
    captures = db.query(database.Captures).filter_by(user_id=user_id).count()
    velaris_meshes = (
        db.query(database.ProgressionEvent)
        .filter_by(user_id=user_id, source_kind="velaris_mesh_generated")
        .count()
    )
    mastery = db.query(database.MasteryProgress).filter_by(user_id=user_id).first()
    blueprints = list(mastery.unlocked_blueprints or []) if mastery else []
    return {
        "saved_looks": saved_looks,
        "captures": captures,
        "velaris_meshes": velaris_meshes,
        "mastery_blueprints": blueprints,
    }


def _refresh_unlocks(row: database.CraftingProgress, db: Session | None = None) -> dict[str, Any]:
    progression = _progression_dict(row)
    discovered = set(progression["recipes_discovered"])
    if db is not None:
        extra = _cross_app_counts(db, row.user_id)
        discovered.update(str(item) for item in extra.pop("mastery_blueprints", []))
        progression.update(extra)
    progression["recipes_discovered"] = sorted(discovered)
    discovered.update(crafting.unlocked_recipe_ids(progression))
    row.recipes_discovered = sorted(discovered)
    progression["recipes_discovered"] = row.recipes_discovered
    return progression


def progression_payload(db: Session, user_id: str) -> dict[str, Any]:
    row = get_or_create_progress(db, user_id)
    progression = _refresh_unlocks(row, db=db)
    db.commit()
    return progression


def catalog_payload(progression: dict[str, Any]) -> dict[str, Any]:
    resources = [
        {
            "id": resource.id,
            "name": resource.name,
            "category": resource.category,
            "icon": resource.icon,
            "description": resource.description,
            "stack_limit": resource.stack_limit,
            "respawn_seconds": resource.respawn_seconds,
            "yield": resource.yield_quantity,
        }
        for resource in crafting.RESOURCES.values()
    ]
    recipes = []
    for recipe in crafting.RECIPES.values():
        unlocked = crafting.is_unlocked(recipe, progression)
        recipes.append(
            {
                "id": recipe.id,
                "name": recipe.name,
                "station": recipe.station,
                "inputs": [
                    {"item_id": item_id, "quantity": quantity}
                    for item_id, quantity in recipe.inputs.items()
                ],
                "output": {
                    "item_id": recipe.output_item_id,
                    "label": recipe.output_label,
                    "quantity": recipe.output_quantity,
                },
                "duration_seconds": recipe.duration_seconds,
                "unlocked": unlocked,
                "unlock": recipe.unlock,
                "description": recipe.description,
            }
        )
    stations = [{"id": station, "label": station.replace("-", " ").title()} for station in crafting.CRAFTING_STATIONS]
    return {"resources": resources, "recipes": recipes, "stations": stations}


def _inventory_state(db: Session, user_id: str) -> tuple[list[Any], list[Any]]:
    row = db.query(database.InventoryStates).filter_by(user_id=user_id).first()
    if row is None:
        return [None] * 9, [None] * 24
    slots = _normalize_stacks(_json_list(row.slots), 9)
    storage = _normalize_stacks(_json_list(row.storage), 24)
    return slots, storage


def _normalize_stacks(raw: Iterable[Any], size: int) -> list[Any]:
    result: list[Any] = []
    for entry in list(raw)[:size]:
        if not isinstance(entry, dict):
            result.append(None)
            continue
        item_id = str(entry.get("id", "")).strip()[:120]
        if not item_id:
            result.append(None)
            continue
        quantity = entry.get("quantity", 1)
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
            result.append(None)
            continue
        definition = crafting.ITEM_CATALOG.get(item_id)
        default_label = definition.label if definition else item_id
        default_icon = definition.icon if definition else "\U0001f4e6"
        default_category = definition.category if definition else "misc"
        default_source = definition.source if definition else "batisse"
        source = entry.get("source")
        result.append(
            {
                "id": item_id,
                "label": str(entry.get("label") or default_label)[:120] or default_label,
                "icon": str(entry.get("icon") or default_icon)[:12] or default_icon,
                "category": str(entry.get("category") or default_category)[:40] or default_category,
                "quantity": min(quantity, 999),
                "placeable": bool(entry.get("placeable", definition.placeable if definition else False)),
                "source": source if source in {"batisse", "wya", "tryon", "velaris", "gathered", "crafted"} else default_source,
                "metadata": _json_dict(entry.get("metadata")),
            }
        )
    return result + [None] * (size - len(result))


def _save_inventory(db: Session, user_id: str, slots: list[Any], storage: list[Any]) -> None:
    row = db.query(database.InventoryStates).filter_by(user_id=user_id).first()
    if row is None:
        row = database.InventoryStates(user_id=user_id)
        db.add(row)
    row.slots = slots
    row.storage = storage


def inventory_payload(db: Session, user_id: str) -> dict[str, Any]:
    slots, storage = _inventory_state(db, user_id)
    return {"slots": slots, "storage": storage}


def _inventory_kind(category: str) -> str:
    return "item" if category == "materials" else "decoration"


def _stack_limit(item_id: str) -> int:
    if item_id.startswith("resource-"):
        resource_id = item_id.removeprefix("resource-")
        resource = crafting.RESOURCES.get(resource_id)
        return resource.stack_limit if resource else 99
    return 20


def _available_capacity(slots: list[Any], storage: list[Any], item_id: str) -> int:
    limit = _stack_limit(item_id)
    capacity = 0
    for group in (slots, storage):
        for entry in group:
            if entry is None:
                capacity += limit
            elif isinstance(entry, dict) and entry.get("id") == item_id:
                capacity += max(0, limit - int(entry.get("quantity", 0)))
    return capacity


def _add_item(slots: list[Any], storage: list[Any], item_id: str, quantity: int) -> int:
    definition = crafting.ITEM_CATALOG[item_id]
    limit = _stack_limit(item_id)
    remaining = quantity
    for group in (slots, storage):
        for entry in group:
            if remaining <= 0:
                return quantity - remaining
            if isinstance(entry, dict) and entry.get("id") == item_id and int(entry.get("quantity", 0)) < limit:
                add = min(remaining, limit - int(entry.get("quantity", 0)))
                entry["quantity"] = int(entry.get("quantity", 0)) + add
                remaining -= add
    for group in (slots, storage):
        for index, entry in enumerate(group):
            if remaining <= 0:
                return quantity - remaining
            if entry is None:
                add = min(remaining, limit)
                group[index] = {
                    "id": item_id,
                    "label": definition.label,
                    "icon": definition.icon,
                    "category": definition.category,
                    "quantity": add,
                    "placeable": definition.placeable,
                    "source": definition.source,
                    "metadata": {},
                }
                remaining -= add
    return quantity - remaining


def _remove_items(slots: list[Any], storage: list[Any], costs: dict[str, int]) -> None:
    for item_id, quantity in costs.items():
        remaining = quantity
        for group in (slots, storage):
            for index, entry in enumerate(group):
                if remaining <= 0:
                    break
                if isinstance(entry, dict) and entry.get("id") == item_id:
                    take = min(remaining, int(entry.get("quantity", 0)))
                    entry["quantity"] = int(entry.get("quantity", 0)) - take
                    remaining -= take
                    if entry["quantity"] <= 0:
                        group[index] = None
        if remaining > 0:
            raise CraftingError(409, f"Not enough {item_id}; need {quantity} total")


def _player_position(db: Session, user_id: str) -> tuple[float, float]:
    row = db.query(database.PlayerState).filter_by(user_id=user_id).first()
    if row is None:
        return 0.0, 0.0
    return float(row.pos_x or 0.0), float(row.pos_z or 0.0)


def _validate_distance(db: Session, user_id: str, pos_x: float, pos_z: float) -> None:
    player_x, player_z = _player_position(db, user_id)
    distance = ((player_x - pos_x) ** 2 + (player_z - pos_z) ** 2) ** 0.5
    if distance > MAX_WORLD_INTERACTION_DISTANCE:
        raise CraftingError(409, "Move closer to the resource or station first")


def node_payload(row: database.ResourceNodeState, now: datetime | None = None) -> dict[str, Any]:
    current = now or crafting.utc_now()
    ready_at = _as_utc(row.ready_at)
    available = ready_at is None or ready_at <= current
    return {
        "node_id": row.node_id,
        "resource_id": row.resource_id,
        "room_id": row.room_id,
        "position": {"x": float(row.pos_x), "y": float(row.pos_y), "z": float(row.pos_z)},
        "available": available,
        "ready_at": ready_at.isoformat() if ready_at else None,
        "seconds_remaining": max(0, math.ceil((ready_at - current).total_seconds())) if ready_at and not available else 0,
        "generation": int(row.generation or 0),
    }


def sync_nodes(db: Session, user_id: str, nodes: list[Any]) -> dict[str, Any]:
    with user_lock(user_id):
        seen: set[str] = set()
        for item in nodes:
            node_id = str(item.node_id)
            resource_id = str(item.resource_id)
            if resource_id not in crafting.RESOURCES:
                raise CraftingError(422, f"Unknown resource id: {resource_id}")
            if node_id in seen:
                raise CraftingError(422, "Duplicate resource node id")
            seen.add(node_id)
            row = db.query(database.ResourceNodeState).filter_by(user_id=user_id, node_id=node_id).first()
            if row is None:
                row = database.ResourceNodeState(user_id=user_id, node_id=node_id, generation=0)
                db.add(row)
            row.resource_id = resource_id
            row.room_id = str(item.room_id)
            row.pos_x = float(item.position_x)
            row.pos_y = float(item.position_y)
            row.pos_z = float(item.position_z)
        db.commit()
    return nodes_payload(db, user_id)


def nodes_payload(db: Session, user_id: str) -> dict[str, Any]:
    rows = db.query(database.ResourceNodeState).filter_by(user_id=user_id).all()
    now = crafting.utc_now()
    return {"nodes": [node_payload(row, now) for row in rows]}


def station_payload(row: database.CraftingStationState) -> dict[str, Any]:
    return {
        "station_id": row.station_id,
        "station": row.station,
        "room_id": row.room_id,
        "position": {"x": float(row.pos_x), "y": float(row.pos_y), "z": float(row.pos_z)},
    }


def sync_stations(db: Session, user_id: str, stations: list[Any]) -> dict[str, Any]:
    with user_lock(user_id):
        seen: set[str] = set()
        for item in stations:
            station_id = str(item.station_id)
            station = str(item.station)
            if station not in crafting.CRAFTING_STATIONS:
                raise CraftingError(422, f"Unknown crafting station: {station}")
            if station_id in seen:
                raise CraftingError(422, "Duplicate station id")
            seen.add(station_id)
            row = db.query(database.CraftingStationState).filter_by(user_id=user_id, station_id=station_id).first()
            if row is None:
                row = database.CraftingStationState(user_id=user_id, station_id=station_id)
                db.add(row)
            row.station = station
            row.room_id = str(item.room_id)
            row.pos_x = float(item.position_x)
            row.pos_y = float(item.position_y)
            row.pos_z = float(item.position_z)
        db.commit()
    return stations_payload(db, user_id)


def stations_payload(db: Session, user_id: str) -> dict[str, Any]:
    rows = db.query(database.CraftingStationState).filter_by(user_id=user_id).all()
    return {"stations": [station_payload(row) for row in rows]}


def job_payload(row: database.CraftingJob, now: datetime | None = None) -> dict[str, Any]:
    current = now or crafting.utc_now()
    ready_at = _as_utc(row.ready_at)
    finished_at = _as_utc(row.finished_at)
    return {
        "job_id": row.job_id,
        "recipe_id": row.recipe_id,
        "station_id": row.station_id,
        "status": row.status,
        "output": {
            "item_id": row.output_item_id,
            "quantity": int(row.output_quantity or 1),
        },
        "inputs": _json_dict(row.inputs),
        "started_at": _as_utc(row.started_at).isoformat() if row.started_at else None,
        "ready_at": ready_at.isoformat() if ready_at else None,
        "seconds_remaining": max(0, math.ceil((ready_at - current).total_seconds())) if row.status == "running" and ready_at else 0,
        "finished_at": finished_at.isoformat() if finished_at else None,
    }


def jobs_payload(db: Session, user_id: str) -> dict[str, Any]:
    rows = (
        db.query(database.CraftingJob)
        .filter_by(user_id=user_id)
        .order_by(database.CraftingJob.created_at.desc())
        .limit(18)
        .all()
    )
    now = crafting.utc_now()
    return {"jobs": [job_payload(row, now) for row in rows]}


def full_state(db: Session, user_id: str) -> dict[str, Any]:
    progression = progression_payload(db, user_id)
    return {
        "success": True,
        "progression": progression,
        "catalog": catalog_payload(progression),
        "nodes": nodes_payload(db, user_id)["nodes"],
        "stations": stations_payload(db, user_id)["stations"],
        "jobs": jobs_payload(db, user_id)["jobs"],
        "inventory": inventory_payload(db, user_id),
    }


def _collection_replay_payload(db: Session, user_id: str, replay: database.ResourceCollectionLog) -> dict[str, Any]:
    progression = progression_payload(db, user_id)
    replayed_node = db.query(database.ResourceNodeState).filter_by(
        user_id=user_id, node_id=replay.node_id
    ).first()
    return {
        "success": True,
        "replayed": True,
        "resource_id": replay.resource_id,
        "quantity": int(replay.quantity),
        "progression": progression,
        "inventory": inventory_payload(db, user_id),
        "node": node_payload(replayed_node) if replayed_node is not None else None,
    }


def collect_resource(db: Session, user_id: str, payload: Any) -> dict[str, Any]:
    enforce_rate_limit(user_id)
    with user_lock(user_id):
        replay = db.query(database.ResourceCollectionLog).filter_by(user_id=user_id, request_id=payload.request_id).first()
        if replay is not None:
            return _collection_replay_payload(db, user_id, replay)

        node = db.query(database.ResourceNodeState).filter_by(user_id=user_id, node_id=payload.node_id).first()
        if node is None:
            raise CraftingError(404, "Resource node not found")
        definition = crafting.RESOURCES.get(node.resource_id)
        if definition is None:
            raise CraftingError(422, "Unknown resource node definition")
        ready_at = _as_utc(node.ready_at)
        if ready_at is not None and ready_at > crafting.utc_now():
            raise CraftingError(409, "Resource is still regrowing")
        _validate_distance(db, user_id, float(node.pos_x), float(node.pos_z))

        quantity = min(int(payload.quantity), definition.yield_quantity)
        item_id = crafting.resource_item_id(definition.id)
        slots, storage = _inventory_state(db, user_id)
        capacity = _available_capacity(slots, storage, item_id)
        if capacity <= 0:
            raise CraftingError(409, "No inventory space for this resource")
        quantity = min(quantity, capacity)
        added = _add_item(slots, storage, item_id, quantity)
        if added <= 0:
            raise CraftingError(409, "No inventory space for this resource")

        node.ready_at = (_as_utc(crafting.utc_now()) + timedelta(seconds=definition.respawn_seconds)).replace(tzinfo=None)
        node.generation = int(node.generation or 0) + 1
        node.last_request_id = payload.request_id
        db.add(
            database.ResourceCollectionLog(
                user_id=user_id,
                request_id=payload.request_id,
                node_id=node.node_id,
                resource_id=definition.id,
                quantity=added,
            )
        )
        progress = get_or_create_progress(db, user_id)
        progress.resources_collected = int(progress.resources_collected or 0) + added
        progress.xp = int(progress.xp or 0) + added
        progress.level = crafting.level_for_xp(int(progress.xp))
        progression = _refresh_unlocks(progress, db=db)
        progression_service.emit_world_event(
            db,
            user_id,
            "resource_collected",
            detail={"resource_id": definition.id, "quantity": added},
            dedupe_key=f"resource_collected:{payload.request_id}",
            xp_override=added,
        )
        inventory_service.record_craft_item(
            db, user_id, item_id, label=definition.name, quantity=added,
            source="gathered", kind="item",
            transaction_id=f"gather:{payload.request_id}",
            details={"resource_id": definition.id, "category": definition.category},
        )
        _save_inventory(db, user_id, slots, storage)
        try:
            db.commit()
        except IntegrityError as __exc_1:
            db.rollback()
            replay = db.query(database.ResourceCollectionLog).filter_by(
                user_id=user_id, request_id=payload.request_id
            ).first()
            if replay is not None:
                return _collection_replay_payload(db, user_id, replay)
            raise CraftingError(409, "Collection request conflicted with another write") from __exc_1
        return {
            "success": True,
            "replayed": False,
            "resource_id": definition.id,
            "item_id": item_id,
            "quantity": added,
            "progression": progression,
            "inventory": {"slots": slots, "storage": storage},
            "node": node_payload(node),
        }


def start_craft(db: Session, user_id: str, payload: Any) -> dict[str, Any]:
    enforce_rate_limit(user_id)
    with user_lock(user_id):
        existing = db.query(database.CraftingJob).filter_by(user_id=user_id, request_id=payload.request_id).first()
        if existing is not None:
            return {"success": True, "replayed": True, "job": job_payload(existing)}

        recipe = crafting.RECIPES.get(payload.recipe_id)
        if recipe is None:
            raise CraftingError(422, "Unknown recipe")
        progress = get_or_create_progress(db, user_id)
        progression = _refresh_unlocks(progress, db=db)
        if not crafting.is_unlocked(recipe, progression):
            raise CraftingError(409, "Recipe is still locked")
        active_jobs = db.query(database.CraftingJob).filter_by(user_id=user_id, status="running").count()
        if active_jobs >= 3:
            raise CraftingError(409, "You already have three crafting jobs in progress")
        station = db.query(database.CraftingStationState).filter_by(user_id=user_id, station_id=payload.station_id).first()
        if station is None:
            raise CraftingError(404, "Crafting station not found")
        if station.station != recipe.station:
            raise CraftingError(409, "This recipe needs a different station")
        _validate_distance(db, user_id, float(station.pos_x), float(station.pos_z))

        slots, storage = _inventory_state(db, user_id)
        working_slots, working_storage = copy.deepcopy(slots), copy.deepcopy(storage)
        _remove_items(working_slots, working_storage, recipe.inputs)
        job_id = f"job-{payload.request_id}"
        now = _db_now()
        job = database.CraftingJob(
            user_id=user_id,
            job_id=job_id,
            request_id=payload.request_id,
            recipe_id=recipe.id,
            station_id=station.station_id,
            status="running",
            output_item_id=recipe.output_item_id,
            output_quantity=recipe.output_quantity,
            inputs=dict(recipe.inputs),
            ready_at=(now + timedelta(seconds=recipe.duration_seconds)),
        )
        db.add(job)
        inventory_service.consume_items(db, user_id, recipe.inputs)
        _save_inventory(db, user_id, working_slots, working_storage)
        try:
            db.commit()
        except IntegrityError as __exc_2:
            db.rollback()
            existing = db.query(database.CraftingJob).filter(
                database.CraftingJob.user_id == user_id,
                (database.CraftingJob.request_id == payload.request_id)
                | (database.CraftingJob.job_id == job_id),
            ).first()
            if existing is not None:
                return {"success": True, "replayed": True, "job": job_payload(existing)}
            raise CraftingError(409, "Craft request conflicted with another write") from __exc_2
        return {"success": True, "replayed": False, "job": job_payload(job)}


def cancel_craft(db: Session, user_id: str, payload: Any) -> dict[str, Any]:
    enforce_rate_limit(user_id)
    with user_lock(user_id):
        job = db.query(database.CraftingJob).filter_by(user_id=user_id, job_id=payload.job_id).first()
        if job is None:
            raise CraftingError(404, "Crafting job not found")
        if job.status != "running":
            return {"success": True, "job": job_payload(job), "refunded": False}
        slots, storage = _inventory_state(db, user_id)
        working_slots, working_storage = copy.deepcopy(slots), copy.deepcopy(storage)
        for item_id, quantity in _json_dict(job.inputs).items():
            if _add_item(working_slots, working_storage, item_id, int(quantity)) < int(quantity):
                raise CraftingError(409, "No inventory space to refund every crafting input")
        job.status = "cancelled"
        job.finished_at = _db_now()
        for item_id, quantity in _json_dict(job.inputs).items():
            definition = crafting.ITEM_CATALOG.get(item_id)
            inventory_service.record_craft_item(
                db, user_id, item_id,
                label=definition.label if definition else item_id,
                quantity=int(quantity),
                source="gathered" if definition and definition.source == "gathered" else "craft",
                kind=_inventory_kind(definition.category) if definition else "item",
                transaction_id=f"craft-cancel:{job.job_id}:{item_id}",
                details={"refund_for": job.job_id},
            )
        _save_inventory(db, user_id, working_slots, working_storage)
        db.commit()
        return {"success": True, "job": job_payload(job), "refunded": True}


def complete_craft(db: Session, user_id: str, payload: Any) -> dict[str, Any]:
    enforce_rate_limit(user_id)
    with user_lock(user_id):
        job = db.query(database.CraftingJob).filter_by(user_id=user_id, job_id=payload.job_id).first()
        if job is None:
            raise CraftingError(404, "Crafting job not found")
        if job.completion_request_id == payload.request_id:
            progression = progression_payload(db, user_id)
            return {
                "success": True,
                "replayed": True,
                "job": job_payload(job),
                "progression": progression,
                "inventory": inventory_payload(db, user_id),
            }
        if job.status != "running":
            raise CraftingError(409, "Crafting job is not running")
        ready_at = _as_utc(job.ready_at)
        if ready_at is None or ready_at > crafting.utc_now():
            raise CraftingError(409, "Crafting is not finished yet")
        slots, storage = _inventory_state(db, user_id)
        working_slots, working_storage = copy.deepcopy(slots), copy.deepcopy(storage)
        item_id = job.output_item_id
        quantity = int(job.output_quantity or 1)
        added = _add_item(working_slots, working_storage, item_id, quantity)
        if added < quantity:
            raise CraftingError(409, "No inventory space for crafted item")
        job.status = "completed"
        job.finished_at = _db_now()
        job.completion_request_id = payload.request_id
        progress = get_or_create_progress(db, user_id)
        recipe = crafting.RECIPES.get(job.recipe_id)
        reward = 10 + (int(recipe.duration_seconds) // 5 if recipe else 0)
        progress.items_crafted = int(progress.items_crafted or 0) + 1
        progress.xp = int(progress.xp or 0) + reward
        progress.level = crafting.level_for_xp(int(progress.xp))
        progression = _refresh_unlocks(progress, db=db)
        progression_service.emit_world_event(
            db,
            user_id,
            "item_crafted",
            detail={"recipe_id": job.recipe_id, "item_id": item_id},
            dedupe_key=f"item_crafted:{job.job_id}",
            xp_override=reward,
        )
        definition = crafting.ITEM_CATALOG.get(item_id)
        inventory_service.record_craft_item(
            db, user_id, item_id,
            label=definition.label if definition else item_id,
            quantity=added,
            source="craft",
            kind=_inventory_kind(definition.category) if definition else "decoration",
            quality=recipe.quality_weight if recipe else None,
            creator_id=getattr(payload, "creator_id", None) or user_id,
            transaction_id=f"craft:{job.job_id}",
            details={"recipe_id": job.recipe_id, "category": definition.category if definition else ""},
        )
        _save_inventory(db, user_id, working_slots, working_storage)
        try:
            db.commit()
        except IntegrityError as __exc_3:
            db.rollback()
            finished = db.query(database.CraftingJob).filter_by(
                user_id=user_id, job_id=payload.job_id
            ).first()
            if finished is not None and finished.completion_request_id == payload.request_id:
                return {
                    "success": True,
                    "replayed": True,
                    "job": job_payload(finished),
                    "progression": progression_payload(db, user_id),
                    "inventory": inventory_payload(db, user_id),
                }
            raise CraftingError(409, "Craft completion conflicted with another write") from __exc_3
        return {
            "success": True,
            "replayed": False,
            "job": job_payload(job),
            "progression": progression,
            "inventory": {"slots": working_slots, "storage": working_storage},
        }
