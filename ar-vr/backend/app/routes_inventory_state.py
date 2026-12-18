"""Sandbox inventory persistence endpoints extracted from main.py."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import Depends, HTTPException, Request

from . import database
from .auth import get_current_user
from .routes_social import _require_visit_context
from .schemas import InventoryStateBody

from fastapi import APIRouter

router = APIRouter()

# ── Sandbox inventory persistence ─────────────────────────────────────────────

def _sanitize_inventory_stack(raw: Any) -> Dict[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise HTTPException(status_code=422, detail="Inventory entries must be objects or null")
    item_id = str(raw.get("id", "")).strip()
    if not item_id or len(item_id) > 120:
        raise HTTPException(status_code=422, detail="Inventory item id is required")
    quantity = raw.get("quantity", 1)
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1 or quantity > 999:
        raise HTTPException(status_code=422, detail="Inventory quantity must be between 1 and 999")
    source = raw.get("source")
    source = source if source in {"batisse", "wya", "tryon", "velaris", "gathered", "crafted"} else None
    metadata_raw = raw.get("metadata")
    metadata: Dict[str, str] = {}
    if isinstance(metadata_raw, dict):
        for key, value in list(metadata_raw.items())[:12]:
            metadata[str(key)[:50]] = str(value)[:500]
    return {
        "id": item_id,
        "label": str(raw.get("label", item_id))[:120],
        "icon": str(raw.get("icon", "▢"))[:12],
        "category": str(raw.get("category", "materials"))[:40],
        "quantity": quantity,
        "placeable": bool(raw.get("placeable", False)),
        "source": source,
        "metadata": metadata,
    }


def _normalize_inventory_slots(raw: Any, size: int) -> list[Any]:
    if not isinstance(raw, list):
        raise HTTPException(status_code=422, detail="Inventory slots must be a list")
    slots = [_sanitize_inventory_stack(entry) for entry in raw[:size]]
    return slots + [None] * (size - len(slots))


def _normalize_visited_rooms(raw: Any) -> list[str]:
    visited: list[str] = []
    if raw is None:
        return visited
    if not isinstance(raw, list):
        raise HTTPException(status_code=422, detail="visited_rooms must be a list")
    for room in raw[:200]:
        if not isinstance(room, str):
            continue
        clean = room.strip()
        if clean and len(clean) <= 120 and clean not in visited:
            visited.append(clean)
    return visited


@router.get(
    "/api/inventory/state",
    tags=["inventory"],
    summary="Restore the signed-in user's sandbox inventory",
)
def inventory_state_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        state = db.query(database.InventoryStates).filter_by(user_id=auth_user_id).first()
        if state is None:
            return {"saved": False, "slots": [], "storage": []}
        return {"saved": True, "slots": state.slots or [], "storage": state.storage or []}
    finally:
        db.close()


@router.put(
    "/api/inventory/state",
    tags=["inventory"],
    summary="Save the signed-in user's sandbox inventory",
)
def inventory_state_put(
    state: InventoryStateBody,
    request: Request,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot modify inventory while visiting a host home")
    slots = _normalize_inventory_slots(state.slots, 9)
    storage = _normalize_inventory_slots(state.storage, 24)
    db = database.get_db_session()
    try:
        row = db.query(database.InventoryStates).filter_by(user_id=auth_user_id).first()
        if row is None:
            row = database.InventoryStates(user_id=auth_user_id)
            db.add(row)
        row.slots = slots
        row.storage = storage
        db.commit()
        return {"success": True, "slots": slots, "storage": storage}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save inventory: {str(e)[:100]}") from e
    finally:
        db.close()


