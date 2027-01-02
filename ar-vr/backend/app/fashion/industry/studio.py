"""Studio upgrades, materials, staff and production orders."""
from __future__ import annotations

import math
import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ... import database, mall
from ...services import inventory_service
from ..common import FashionSystemError, bounded_int, clamp, clean_text, enum_value, utcnow
from .support import _day, _iso, _new_id

DEFAULT_STUDIO_MATERIALS = {"fabric": 20, "thread": 20, "trim": 5}


MATERIAL_COST = {"fabric": 12, "thread": 4, "trim": 9}


PRODUCTION_MATERIALS = {"fabric": 2, "thread": 1}


def _studio_payload(row: database.FashionStudio) -> Dict[str, Any]:
    return {
        "level": int(row.level or 1), "capacity": int(row.capacity or 2),
        "equipment": list(row.equipment or []), "materials": dict(row.materials or {}),
        "employees": list(row.employees or []), "quality_bonus": int(row.quality_bonus or 0),
        "upgrade_cost": {
            "fabric": 5 * int(row.level or 1),
            "thread": 3 * int(row.level or 1),
        },
    }


def get_studio(db: Session, user_id: str) -> Dict[str, Any]:
    row = db.query(database.FashionStudio).filter_by(user_id=user_id).first()
    if row is None:
        row = database.FashionStudio(
            user_id=user_id,
            equipment=["sewing-machine"],
            materials=dict(DEFAULT_STUDIO_MATERIALS),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    return _studio_payload(row)


def upgrade_studio(db: Session, user_id: str) -> Dict[str, Any]:
    row = db.query(database.FashionStudio).filter_by(user_id=user_id).first()
    if row is None:
        get_studio(db, user_id)
        row = db.query(database.FashionStudio).filter_by(user_id=user_id).one()
    if int(row.level or 1) >= 10:
        raise FashionSystemError(409, "The studio is already at its maximum level.")
    cost = {"fabric": 5 * int(row.level), "thread": 3 * int(row.level)}
    materials = dict(row.materials or {})
    for material, amount in cost.items():
        if int(materials.get(material, 0)) < amount:
            raise FashionSystemError(409, f"Not enough {material} to upgrade the studio.")
    for material, amount in cost.items():
        materials[material] = int(materials.get(material, 0)) - amount
    row.materials = materials
    row.level = int(row.level or 1) + 1
    row.capacity = int(row.capacity or 2) + 1
    row.quality_bonus = int(row.quality_bonus or 0) + 2
    equipment = list(row.equipment or [])
    for candidate in ("overlocker", "embroidery-frame", "industrial-press", "dress-form", "cutting-table"):
        if len(equipment) < int(row.level) + 1 and candidate not in equipment:
            equipment.append(candidate)
    row.equipment = equipment
    db.commit()
    db.refresh(row)
    return _studio_payload(row)


def buy_studio_material(db: Session, user_id: str, material: Any, quantity: Any = 1) -> Dict[str, Any]:
    key = str(material or "").strip().lower()
    if key not in MATERIAL_COST:
        raise FashionSystemError(422, f"material must be one of: {', '.join(MATERIAL_COST)}")
    amount = bounded_int(quantity, 1, 1, 100)
    cost = MATERIAL_COST[key] * amount
    studio = db.query(database.FashionStudio).filter_by(user_id=user_id).first()
    if studio is None:
        get_studio(db, user_id)
        studio = db.query(database.FashionStudio).filter_by(user_id=user_id).one()
    try:
        mall.apply_credit_delta(
            db, user_id, amount=-cost, kind="fashion_material",
            description=f"Bought {amount} {key}",
            idempotency_key=f"fashion-material:{user_id}:{key}:{uuid.uuid4().hex}",
            commit=False,
        )
    except mall.MallError as exc:
        db.rollback()
        raise FashionSystemError(exc.status_code, exc.detail) from exc
    materials = dict(studio.materials or {})
    materials[key] = int(materials.get(key, 0)) + amount
    studio.materials = materials
    db.commit()
    return {"studio": _studio_payload(studio), "spent": cost}


def hire_studio_employee(
    db: Session,
    user_id: str,
    *,
    name: Any,
    role: Any = "tailor",
    salary: Any = 0,
) -> Dict[str, Any]:
    studio = db.query(database.FashionStudio).filter_by(user_id=user_id).first()
    if studio is None:
        get_studio(db, user_id)
        studio = db.query(database.FashionStudio).filter_by(user_id=user_id).one()
    employees = list(studio.employees or [])
    if len(employees) >= int(studio.capacity or 2) * 2:
        raise FashionSystemError(409, "No more desks in the studio; upgrade it first.")
    employee = {
        "employee_id": _new_id("emp"), "name": clean_text(name, 80) or "Studio assistant",
        "role": enum_value(role, ("tailor", "designer", "pattern-cutter", "publicist", "model"), "role", "tailor"),
        "salary": bounded_int(salary, 0, 0, 100_000), "hired_at": _iso(utcnow()),
    }
    employees.append(employee)
    studio.employees = employees
    if employee["role"] == "tailor":
        studio.quality_bonus = int(studio.quality_bonus or 0) + 3
    db.commit()
    return {"studio": _studio_payload(studio), "employee": employee}


def _production_payload(row: database.FashionProductionOrder) -> Dict[str, Any]:
    return {
        "order_id": row.order_id, "design_id": row.design_id,
        "collection_id": row.collection_id, "item_name": row.item_name,
        "category": row.category, "quantity": int(row.quantity or 1),
        "quality": int(row.quality or 0), "cost": int(row.cost or 0),
        "status": row.status, "progress": int(row.progress or 0),
        "due_day": int(row.due_day or 0), "failures": int(row.failures or 0),
        "started_day": int(row.started_day or 0), "materials": dict(row.materials or {}),
        "created_at": _iso(row.created_at),
    }


def start_production(
    db: Session,
    user_id: str,
    *,
    item_name: Any,
    category: Any = "top",
    quantity: Any = 1,
    design_id: Any = "",
    collection_id: Optional[str] = None,
    day: Any = 0,
) -> Dict[str, Any]:
    studio = db.query(database.FashionStudio).filter_by(user_id=user_id).first()
    if studio is None:
        get_studio(db, user_id)
        studio = db.query(database.FashionStudio).filter_by(user_id=user_id).one()
    running = (
        db.query(database.FashionProductionOrder)
        .filter_by(user_id=user_id, status="running")
        .count()
    )
    if running >= int(studio.capacity or 2):
        raise FashionSystemError(409, "All production lines are busy; wait or upgrade the studio.")
    count = bounded_int(quantity, 1, 1, 20)
    needed = {material: amount * count for material, amount in PRODUCTION_MATERIALS.items()}
    materials = dict(studio.materials or {})
    for material, amount in needed.items():
        if int(materials.get(material, 0)) < amount:
            raise FashionSystemError(409, f"Not enough {material} for {count} piece(s).")
    for material, amount in needed.items():
        materials[material] = int(materials.get(material, 0)) - amount
    studio.materials = materials
    quality = clamp(
        45 + int(studio.level or 1) * 5 + int(studio.quality_bonus or 0) - (5 if count > 5 else 0),
        10, 99,
    )
    today = _day(day)
    row = database.FashionProductionOrder(
        order_id=_new_id("prod"),
        user_id=user_id,
        design_id=clean_text(design_id, 64),
        collection_id=clean_text(collection_id, 64) or None,
        item_name=clean_text(item_name, 120) or "Atelier piece",
        category=clean_text(category, 32) or "top",
        quantity=count,
        quality=int(quality),
        cost=sum(MATERIAL_COST.get(material, 0) * amount for material, amount in needed.items()),
        due_day=today + max(1, math.ceil(count / 2)),
        started_day=today,
        materials=needed,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _production_payload(row)


def advance_production(
    db: Session,
    user_id: str,
    order_id: str,
    *,
    days: Any = 1,
) -> Dict[str, Any]:
    row = db.query(database.FashionProductionOrder).filter_by(user_id=user_id, order_id=order_id).first()
    if row is None:
        raise FashionSystemError(404, "Production order not found")
    if row.status != "running":
        raise FashionSystemError(409, "That production order is already finished.")
    studio = db.query(database.FashionStudio).filter_by(user_id=user_id).first()
    step = 20 + (int(studio.level or 1) * 10 if studio is not None else 10)
    row.progress = min(100, int(row.progress or 0) + step * bounded_int(days, 1, 1, 10))
    if row.progress >= 100:
        if int(row.quality or 0) < 40:
            row.status = "failed"
            row.failures = int(row.failures or 0) + 1
        else:
            row.status = "completed"
            produced_id = f"atelier:{row.order_id}"
            inventory_service.grant(
                db, user_id, item_id=produced_id, source="craft", kind="garment",
                name=row.item_name, quantity=int(row.quantity or 1),
                appearance={"category": row.category, "quality": int(row.quality or 0)},
                details={"design_id": row.design_id, "order_id": row.order_id, "atelier": True},
                transaction_id=f"production:{row.order_id}", commit=False,
            )
            existing = db.query(database.FashionCatalogueItem).filter_by(item_id=produced_id).first()
            if existing is None:
                tier = (
                    "legendary" if row.quality >= 90 else "epic" if row.quality >= 75
                    else "rare" if row.quality >= 60 else "uncommon" if row.quality >= 45 else "common"
                )
                db.add(database.FashionCatalogueItem(
                    item_id=produced_id, name=row.item_name, category=row.category,
                    designer_id=user_id, collection="Atelier Production", rarity=tier,
                    price=int(row.quality or 0) * 4, stock=int(row.quantity or 1),
                    metadata_json={"order_id": row.order_id, "quality": int(row.quality or 0)},
                ))
    db.commit()
    db.refresh(row)
    return _production_payload(row)


def cancel_production(
    db: Session,
    user_id: str,
    order_id: str,
) -> Dict[str, Any]:
    """Cancel a running production order, refunding unused materials."""
    row = db.query(database.FashionProductionOrder).filter_by(user_id=user_id, order_id=order_id).first()
    if row is None:
        raise FashionSystemError(404, "Production order not found")
    if row.status != "running":
        raise FashionSystemError(409, "That production order is already finished.")
    remaining = max(0, 100 - int(row.progress or 0)) / 100.0
    materials = dict(row.materials or {})
    studio = db.query(database.FashionStudio).filter_by(user_id=user_id).first()
    if studio is not None and materials:
        stock = dict(studio.materials or {})
        for material, amount in materials.items():
            refund = int(amount * remaining)
            if refund > 0:
                stock[material] = int(stock.get(material, 0)) + refund
        studio.materials = stock
    row.status = "cancelled"
    db.commit()
    db.refresh(row)
    return _production_payload(row)


def list_production_orders(db: Session, user_id: str) -> List[Dict[str, Any]]:
    rows = (
        db.query(database.FashionProductionOrder)
        .filter_by(user_id=user_id)
        .order_by(database.FashionProductionOrder.created_at.desc())
        .all()
    )
    return [_production_payload(row) for row in rows]
