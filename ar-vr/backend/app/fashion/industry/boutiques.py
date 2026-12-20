"""Physical boutiques: stocking, pricing, staff and sales."""
from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ... import database, mall
from ...services import inventory_service
from ..common import (
    MAX_BOUTIQUES,
    FashionSystemError,
    bounded_float,
    bounded_int,
    clean_text,
    enum_value,
    utcnow,
)
from .support import _iso, _new_id, _settle_credits

BOUTIQUE_KINDS = ("clothing", "luxury", "shoes", "accessories", "designer_outlet")


def _boutique_payload(row: database.FashionBoutique) -> Dict[str, Any]:
    stock = list(row.stock or [])
    return {
        "boutique_id": row.boutique_id, "owner_id": row.owner_id, "name": row.name,
        "kind": row.kind, "destination_id": row.destination_id,
        "interior": dict(row.interior or {}), "stock": stock,
        "stock_units": sum(int(entry.get("qty", 0)) for entry in stock),
        "price_multiplier": round(float(row.price_multiplier or 1.0), 2),
        "hours": dict(row.hours or {}), "reputation": int(row.reputation or 0),
        "loyalty": dict(row.loyalty or {}), "employees": list(row.employees or []),
        "reviews": list(row.reviews or []), "revenue": int(row.revenue or 0),
        "rent_due": int(row.rent_due or 0), "status": row.status,
        "branch_of": row.branch_of,
    }


def _boutique_row(db: Session, boutique_id: str) -> database.FashionBoutique:
    row = db.query(database.FashionBoutique).filter_by(boutique_id=clean_text(boutique_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Boutique not found")
    return row


def open_boutique(
    db: Session,
    user_id: str,
    *,
    name: Any,
    kind: Any = "clothing",
    destination_id: Any = "",
    interior: Any = None,
    branch_of: Optional[str] = None,
) -> Dict[str, Any]:
    owned = db.query(database.FashionBoutique).filter_by(owner_id=user_id, status="open").count()
    if owned >= MAX_BOUTIQUES:
        raise FashionSystemError(409, f"You can run at most {MAX_BOUTIQUES} boutiques.")
    if branch_of:
        parent = _boutique_row(db, branch_of)
        if parent.owner_id != user_id:
            raise FashionSystemError(403, "You can only branch from your own boutique.")
    row = database.FashionBoutique(
        boutique_id=_new_id("btq"),
        owner_id=user_id,
        name=clean_text(name, 80) or "Untitled boutique",
        kind=enum_value(kind, BOUTIQUE_KINDS, "kind", "clothing"),
        destination_id=clean_text(destination_id, 80),
        interior=interior if isinstance(interior, dict) else {"mannequins": 2, "dressing_rooms": 1, "displays": 3, "level": 1},
        hours={"open": 9, "close": 20},
        rent_due=50,
        branch_of=clean_text(branch_of, 64) or None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _boutique_payload(row)


def list_boutiques(db: Session, *, owner_id: Optional[str] = None, destination_id: Optional[str] = None, limit: int = 20) -> List[Dict[str, Any]]:
    q = db.query(database.FashionBoutique)
    if owner_id:
        q = q.filter_by(owner_id=owner_id)
    if destination_id:
        q = q.filter_by(destination_id=clean_text(destination_id, 80))
    rows = q.order_by(database.FashionBoutique.reputation.desc()).limit(max(1, min(limit, 100))).all()
    return [_boutique_payload(row) for row in rows]


def get_boutique(db: Session, boutique_id: str) -> Dict[str, Any]:
    return _boutique_payload(_boutique_row(db, boutique_id))


def stock_boutique(
    db: Session,
    user_id: str,
    boutique_id: str,
    *,
    item_id: Any,
    name: Any = "",
    price: Any = 0,
    qty: Any = 1,
) -> Dict[str, Any]:
    row = _boutique_row(db, boutique_id)
    if row.owner_id != user_id:
        raise FashionSystemError(403, "Only the owner can stock this boutique.")
    cleaned_item = clean_text(item_id, 80)
    if not cleaned_item:
        raise FashionSystemError(422, "Choose an item to stock.")
    if cleaned_item.startswith(("mall:", "thrift:", "creation:", "cosmetic:", "blueprint:", "reward:", "atelier:")):
        if not inventory_service.owns(db, user_id, cleaned_item):
            raise FashionSystemError(409, "You must own an item before you can sell it.")
    stock = list(row.stock or [])
    existing = next((entry for entry in stock if entry.get("item_id") == cleaned_item), None)
    amount = bounded_int(qty, 1, 1, 99)
    if existing is not None:
        existing["qty"] = int(existing.get("qty", 0)) + amount
        existing["price"] = bounded_int(price, existing.get("price", 0), 0, 10_000_000)
    else:
        if len(stock) >= 200:
            raise FashionSystemError(409, "The boutique stock list is full.")
        stock.append({
            "item_id": cleaned_item,
            "name": clean_text(name, 120) or cleaned_item,
            "price": bounded_int(price, 0, 0, 10_000_000),
            "qty": amount,
        })
    row.stock = stock
    db.commit()
    db.refresh(row)
    return _boutique_payload(row)


def set_boutique_pricing(
    db: Session,
    user_id: str,
    boutique_id: str,
    multiplier: Any,
    hours: Any = None,
) -> Dict[str, Any]:
    row = _boutique_row(db, boutique_id)
    if row.owner_id != user_id:
        raise FashionSystemError(403, "Only the owner can set prices.")
    row.price_multiplier = bounded_float(multiplier, float(row.price_multiplier or 1.0), 0.5, 3.0)
    if isinstance(hours, dict):
        row.hours = {
            "open": bounded_int(hours.get("open"), 9, 0, 23),
            "close": bounded_int(hours.get("close"), 20, 1, 24),
        }
    db.commit()
    db.refresh(row)
    return _boutique_payload(row)


def hire_boutique_staff(
    db: Session,
    user_id: str,
    boutique_id: str,
    *,
    name: Any,
    role: Any = "assistant",
    salary: Any = 0,
) -> Dict[str, Any]:
    row = _boutique_row(db, boutique_id)
    if row.owner_id != user_id:
        raise FashionSystemError(403, "Only the owner can hire staff.")
    employees = list(row.employees or [])
    if len(employees) >= 10:
        raise FashionSystemError(409, "The staff roster is full.")
    employee = {
        "employee_id": _new_id("emp"), "name": clean_text(name, 80) or "Assistant",
        "role": enum_value(role, ("assistant", "stylist", "manager", "tailor", "security"), "role", "assistant"),
        "salary": bounded_int(salary, 0, 0, 100_000), "hired_at": _iso(utcnow()),
    }
    employees.append(employee)
    row.employees = employees
    db.commit()
    return {"boutique": _boutique_payload(row), "employee": employee}


def boutique_sale(
    db: Session,
    buyer_id: str,
    boutique_id: str,
    item_id: Any,
    qty: Any = 1,
) -> Dict[str, Any]:
    row = _boutique_row(db, boutique_id)
    if row.status != "open":
        raise FashionSystemError(409, "That boutique is closed.")
    if row.owner_id == buyer_id:
        raise FashionSystemError(422, "You cannot buy from your own boutique.")
    cleaned_item = clean_text(item_id, 80)
    stock = list(row.stock or [])
    entry = next((item for item in stock if item.get("item_id") == cleaned_item), None)
    if entry is None:
        raise FashionSystemError(404, "That piece is not in stock.")
    amount = bounded_int(qty, 1, 1, int(entry.get("qty", 0)))
    if amount < 1:
        raise FashionSystemError(409, "That piece is sold out.")
    price = int(round(int(entry.get("price", 0)) * float(row.price_multiplier or 1.0) * amount))
    if price > 0:
        _settle_credits(db, buyer_id, row.owner_id, price, f"Bought {entry.get('name')} at {row.name}", f"fashion-boutique:{row.boutique_id}:{cleaned_item}:{buyer_id}:{uuid.uuid4().hex}")
    if cleaned_item.startswith(("mall:", "thrift:", "creation:", "cosmetic:", "blueprint:", "reward:", "atelier:")):
        if not inventory_service.debit(db, row.owner_id, cleaned_item, amount):
            db.rollback()
            raise FashionSystemError(409, "The boutique no longer holds that piece.")
        inventory_service.grant(
            db, buyer_id, item_id=cleaned_item, source="trade", kind="garment",
            name=entry.get("name", ""), quantity=amount,
            transaction_id=f"boutique:{row.boutique_id}:{uuid.uuid4().hex}", commit=False,
        )
    entry["qty"] = int(entry.get("qty", 0)) - amount
    row.stock = [item for item in stock if int(item.get("qty", 0)) > 0]
    row.revenue = int(row.revenue or 0) + price
    row.reputation = int(row.reputation or 0) + 1
    db.add(database.FashionBoutiqueSale(
        boutique_id=row.boutique_id, buyer_id=buyer_id, item_id=cleaned_item,
        name=entry.get("name", ""), price=price, qty=amount,
    ))
    db.commit()
    return {"boutique": _boutique_payload(row), "paid": price, "quantity": amount}


def boutique_report(db: Session, boutique_id: str) -> Dict[str, Any]:
    row = _boutique_row(db, boutique_id)
    sales = (
        db.query(database.FashionBoutiqueSale)
        .filter_by(boutique_id=row.boutique_id)
        .order_by(database.FashionBoutiqueSale.created_at.desc())
        .limit(100)
        .all()
    )
    top: Dict[str, int] = {}
    for sale in sales:
        top[sale.item_id] = top.get(sale.item_id, 0) + int(sale.qty or 1)
    return {
        "boutique": _boutique_payload(row),
        "sales": [
            {"item_id": sale.item_id, "name": sale.name, "price": int(sale.price), "qty": int(sale.qty), "at": _iso(sale.created_at)}
            for sale in sales
        ],
        "units_sold": sum(int(sale.qty or 1) for sale in sales),
        "revenue": sum(int(sale.price or 0) for sale in sales),
        "best_sellers": sorted(top.items(), key=lambda pair: -pair[1])[:5],
        "profit_estimate": sum(int(sale.price or 0) for sale in sales) - int(row.rent_due or 0),
    }


def upgrade_boutique(db: Session, user_id: str, boutique_id: str) -> Dict[str, Any]:
    row = _boutique_row(db, boutique_id)
    if row.owner_id != user_id:
        raise FashionSystemError(403, "Only the owner can upgrade this boutique.")
    interior = dict(row.interior or {})
    level = int(interior.get("level", 1))
    if level >= 5:
        raise FashionSystemError(409, "This boutique is already fully upgraded.")
    cost = 250 * level
    try:
        mall.apply_credit_delta(
            db, user_id, amount=-cost, kind="fashion_boutique_upgrade",
            description=f"Upgraded {row.name}", idempotency_key=f"fashion-boutique-upgrade:{boutique_id}:{level}",
            commit=False,
        )
    except mall.MallError as exc:
        db.rollback()
        raise FashionSystemError(exc.status_code, exc.detail) from exc
    interior["level"] = level + 1
    interior["mannequins"] = int(interior.get("mannequins", 2)) + 1
    interior["dressing_rooms"] = int(interior.get("dressing_rooms", 1)) + 1
    interior["displays"] = int(interior.get("displays", 3)) + 2
    row.interior = interior
    row.rent_due = int(row.rent_due or 0) + 25
    db.commit()
    db.refresh(row)
    return _boutique_payload(row)


def close_boutique(db: Session, user_id: str, boutique_id: str) -> Dict[str, Any]:
    row = _boutique_row(db, boutique_id)
    if row.owner_id != user_id:
        raise FashionSystemError(403, "Only the owner can close this boutique.")
    row.status = "closed"
    db.commit()
    return _boutique_payload(row)


def transfer_boutique(db: Session, user_id: str, boutique_id: str, recipient_id: str) -> Dict[str, Any]:
    row = _boutique_row(db, boutique_id)
    if row.owner_id != user_id:
        raise FashionSystemError(403, "Only the owner can transfer this boutique.")
    recipient = clean_text(recipient_id, 64)
    if not recipient or recipient == user_id:
        raise FashionSystemError(422, "Choose another player.")
    if db.query(database.Account).filter_by(id=recipient).first() is None:
        raise FashionSystemError(404, "That player does not exist.")
    row.owner_id = recipient
    db.commit()
    return _boutique_payload(row)
