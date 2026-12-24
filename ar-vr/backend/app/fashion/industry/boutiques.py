"""Physical boutiques: stocking, pricing, staff and sales."""
from __future__ import annotations

import hashlib
import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ... import database, mall, reputation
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
from .support import _ensure_wallet_row, _iso, _new_id, _settle_credits

BOUTIQUE_KINDS = ("clothing", "luxury", "shoes", "accessories", "designer_outlet")

INVENTORY_PREFIXES = (
    "mall:", "thrift:", "creation:", "cosmetic:", "blueprint:", "reward:", "atelier:", "supply:",
)

SUPPLY_CATALOG: Dict[str, Dict[str, Any]] = {
    "silk-top": {
        "item_id": "supply:silk-top", "name": "Wholesale silk top", "category": "top",
        "supplier_id": "velaris-textiles", "unit_cost": 38, "suggested_price": 95,
        "appearance": {"category": "top", "fabric": "silk"},
    },
    "linen-shirt": {
        "item_id": "supply:linen-shirt", "name": "Wholesale linen shirt", "category": "top",
        "supplier_id": "velaris-textiles", "unit_cost": 30, "suggested_price": 78,
        "appearance": {"category": "top", "fabric": "linen"},
    },
    "tailored-trousers": {
        "item_id": "supply:tailored-trousers", "name": "Wholesale tailored trousers", "category": "bottom",
        "supplier_id": "lane-atelier", "unit_cost": 42, "suggested_price": 110,
        "appearance": {"category": "bottom", "fit": "tailored"},
    },
    "leather-bag": {
        "item_id": "supply:leather-bag", "name": "Wholesale leather bag", "category": "bag",
        "supplier_id": "lane-leatherworks", "unit_cost": 68, "suggested_price": 175,
        "appearance": {"category": "bag", "material": "leather"},
    },
    "cashmere-scarf": {
        "item_id": "supply:cashmere-scarf", "name": "Wholesale cashmere scarf", "category": "accessory",
        "supplier_id": "velaris-textiles", "unit_cost": 24, "suggested_price": 62,
        "appearance": {"category": "accessory", "material": "cashmere"},
    },
    "atelier-coat": {
        "item_id": "supply:atelier-coat", "name": "Atelier wholesale coat", "category": "outerwear",
        "supplier_id": "lane-atelier", "unit_cost": 120, "suggested_price": 290,
        "min_tier": "connector",
        "appearance": {"category": "outerwear", "fabric": "wool", "fit": "tailored"},
    },
    "runway-gown": {
        "item_id": "supply:runway-gown", "name": "Runway wholesale gown", "category": "dress",
        "supplier_id": "velaris-atelier", "unit_cost": 210, "suggested_price": 520,
        "min_tier": "patron",
        "appearance": {"category": "dress", "fabric": "silk", "occasion": "formal"},
    },
}


def list_supply_catalogue() -> List[Dict[str, Any]]:
    return [
        {"sku": sku, **dict(entry)}
        for sku, entry in SUPPLY_CATALOG.items()
    ]


def _boutique_payload(row: database.FashionBoutique) -> Dict[str, Any]:
    stock = list(row.stock or [])
    employees = list(row.employees or [])
    return {
        "boutique_id": row.boutique_id, "owner_id": row.owner_id, "name": row.name,
        "kind": row.kind, "destination_id": row.destination_id,
        "interior": dict(row.interior or {}), "stock": stock,
        "stock_units": sum(int(entry.get("qty", 0)) for entry in stock),
        "price_multiplier": round(float(row.price_multiplier or 1.0), 2),
        "hours": dict(row.hours or {}), "reputation": int(row.reputation or 0),
        "loyalty": dict(row.loyalty or {}), "employees": employees,
        "payroll_daily": sum(
            max(0, int(entry.get("salary") or 0))
            for entry in employees
            if isinstance(entry, dict)
        ),
        "partners": list(row.partners or []),
        "reviews": list(row.reviews or []), "revenue": int(row.revenue or 0),
        "rent_due": int(row.rent_due or 0), "status": row.status,
        "branch_of": row.branch_of,
    }


def _boutique_row(db: Session, boutique_id: str) -> database.FashionBoutique:
    row = db.query(database.FashionBoutique).filter_by(boutique_id=clean_text(boutique_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Boutique not found")
    return row


def _is_partner(row: database.FashionBoutique, user_id: str) -> bool:
    return any(str(entry.get("user_id")) == str(user_id) for entry in (row.partners or []))


def _require_operator(row: database.FashionBoutique, user_id: str, action: str) -> None:
    if row.owner_id != user_id and not _is_partner(row, user_id):
        raise FashionSystemError(403, f"Only the owner or a partner can {action} this boutique.")


def _payout_split(owner_id: str, partners: Any, price: int) -> List[Dict[str, Any]]:
    if price <= 0:
        return []
    payouts: List[Dict[str, Any]] = []
    allocated = 0
    for partner in partners or []:
        share = int(partner.get("share_percent") or 0)
        amount = (price * share) // 100
        if amount > 0:
            payouts.append({"user_id": str(partner.get("user_id")), "amount": amount})
            allocated += amount
    owner_amount = price - allocated
    if owner_amount > 0:
        payouts.insert(0, {"user_id": owner_id, "amount": owner_amount})
    return payouts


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


def list_my_boutiques(db: Session, user_id: str) -> Dict[str, Any]:
    """Every boutique the player owns or partners in, with role and share.

    Partner entries live in a JSON list on the boutique; the population of
    boutiques is small (each player can run at most ``MAX_BOUTIQUES``), so this
    filters in Python rather than relying on database-specific JSON operators.
    """
    rows = (
        db.query(database.FashionBoutique)
        .order_by(database.FashionBoutique.reputation.desc(), database.FashionBoutique.boutique_id.asc())
        .all()
    )
    owned: List[Dict[str, Any]] = []
    partnered: List[Dict[str, Any]] = []
    for row in rows:
        partner = next(
            (entry for entry in (row.partners or []) if str(entry.get("user_id")) == str(user_id)),
            None,
        )
        if row.owner_id == user_id:
            partner_share = sum(int(entry.get("share_percent") or 0) for entry in (row.partners or []))
            owned.append({**_boutique_payload(row), "role": "owner", "share_percent": max(0, 100 - partner_share)})
        elif partner is not None:
            partnered.append({**_boutique_payload(row), "role": "partner", "share_percent": int(partner.get("share_percent") or 0)})
    rep = reputation.reputation_for(db, user_id)
    return {
        "user_id": user_id,
        "reputation": {
            "score": rep["score"], "tier": rep["tier"]["key"],
            "tier_name": rep["tier"]["name"], "perks": rep["perks"],
        },
        "owned": owned,
        "partnered": partnered,
        "total": len(owned) + len(partnered),
    }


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
    _require_operator(row, user_id, "stock")
    cleaned_item = clean_text(item_id, 80)
    if not cleaned_item:
        raise FashionSystemError(422, "Choose an item to stock.")
    amount = bounded_int(qty, 1, 1, 99)
    if cleaned_item.startswith("supply:"):
        raise FashionSystemError(422, "Wholesale supply items arrive through a supply order.")
    if not cleaned_item.startswith(INVENTORY_PREFIXES):
        # A sale only delivers inventory for known item ids, so an unknown id
        # would take the buyer's credits and give nothing back ("ghost" stock).
        raise FashionSystemError(422, "Only items from your inventory can be stocked for sale.")
    if not inventory_service.owns(db, user_id, cleaned_item):
        raise FashionSystemError(409, "You must own an item before you can sell it.")
    # Move the pieces into boutique escrow at stocking time so the shelf
    # can never advertise more units than the owner actually holds.
    if not inventory_service.debit(db, user_id, cleaned_item, amount):
        db.rollback()
        raise FashionSystemError(409, "You do not own enough of that piece to stock it.")
    stock = list(row.stock or [])
    updated_stock: List[Dict[str, Any]] = []
    found = False
    for item in stock:
        if item.get("item_id") == cleaned_item:
            found = True
            updated_stock.append({
                **item,
                "qty": int(item.get("qty", 0)) + amount,
                "price": bounded_int(price, item.get("price", 0), 0, 10_000_000),
            })
        else:
            updated_stock.append(dict(item))
    if not found:
        if len(stock) >= 200:
            db.rollback()
            raise FashionSystemError(409, "The boutique stock list is full.")
        updated_stock.append({
            "item_id": cleaned_item,
            "name": clean_text(name, 120) or cleaned_item,
            "price": bounded_int(price, 0, 0, 10_000_000),
            "qty": amount,
        })
    row.stock = updated_stock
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
    _require_operator(row, user_id, "set prices for")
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
    _require_operator(row, user_id, "hire staff at")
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


def is_open_at(row: database.FashionBoutique, hour: Optional[float]) -> bool:
    """Whether the boutique's opening hours include ``hour``.

    ``hour`` is the world-clock hour (0..24); None means no authoritative clock
    is available and the shop is treated as open. An ``open`` later than
    ``close`` means the shop trades overnight.
    """
    if hour is None:
        return True
    hours = row.hours or {}
    opened = int(hours.get("open", 9))
    closed = int(hours.get("close", 20))
    value = float(hour) % 24.0
    if opened == closed:
        return True
    if opened < closed:
        return opened <= value < closed
    return value >= opened or value < closed


def boutique_sale(
    db: Session,
    buyer_id: str,
    boutique_id: str,
    item_id: Any,
    qty: Any = 1,
    idempotency_key: Optional[str] = None,
    now_hour: Optional[float] = None,
) -> Dict[str, Any]:
    cleaned_key = clean_text(idempotency_key, 96) if idempotency_key else ""
    sale_ref = hashlib.sha256(f"btq:{boutique_id}:{buyer_id}:{cleaned_key}".encode("utf-8")).hexdigest()[:32] if cleaned_key else uuid.uuid4().hex
    _ensure_wallet_row(db, buyer_id)
    mall._begin_write_transaction(db)
    row = (
        db.query(database.FashionBoutique)
        .filter_by(boutique_id=clean_text(boutique_id, 64))
        .with_for_update()
        .first()
    )
    if row is None:
        db.rollback()
        raise FashionSystemError(404, "Boutique not found.")
    if row.status != "open":
        db.rollback()
        raise FashionSystemError(409, "That boutique is closed.")
    if not is_open_at(row, now_hour):
        db.rollback()
        raise FashionSystemError(409, "That boutique is closed at this hour.")
    if row.owner_id == buyer_id or _is_partner(row, buyer_id):
        db.rollback()
        raise FashionSystemError(422, "You cannot buy from a boutique you own or partner in.")
    cleaned_item = clean_text(item_id, 80)
    stock = list(row.stock or [])
    entry = next((item for item in stock if item.get("item_id") == cleaned_item), None)
    if entry is None:
        db.rollback()
        raise FashionSystemError(404, "That piece is not in stock.")
    if not cleaned_item.startswith(INVENTORY_PREFIXES):
        # Legacy shelves may still hold ids that cannot be delivered; never
        # take credits for them.
        db.rollback()
        raise FashionSystemError(409, "That piece is no longer available.")
    amount = bounded_int(qty, 1, 1, int(entry.get("qty", 0)))
    if amount < 1:
        db.rollback()
        raise FashionSystemError(409, "That piece is sold out.")
    price = int(round(int(entry.get("price", 0)) * float(row.price_multiplier or 1.0) * amount))
    payouts = _payout_split(row.owner_id, row.partners, price)
    if cleaned_key and payouts:
        first_tag = hashlib.sha256(str(payouts[0]["user_id"]).encode("utf-8")).hexdigest()[:12]
        existing_tx = db.query(database.MallTransactions).filter_by(
            user_id=buyer_id, idempotency_key=f"btq-sale:{sale_ref}:{first_tag}",
        ).first()
        if existing_tx is not None:
            db.rollback()
            return {
                "replayed": True, "boutique": _boutique_payload(row),
                "paid": price, "quantity": amount, "payouts": payouts,
            }
    for payout in payouts:
        receiver_tag = hashlib.sha256(str(payout["user_id"]).encode("utf-8")).hexdigest()[:12]
        _settle_credits(
            db, buyer_id, payout["user_id"], int(payout["amount"]),
            f"Bought {entry.get('name')} at {row.name}",
            f"btq-sale:{sale_ref}:{receiver_tag}",
        )
    if cleaned_item.startswith(INVENTORY_PREFIXES):
        supply = next((value for value in SUPPLY_CATALOG.values() if value["item_id"] == cleaned_item), None)
        inventory_service.grant(
            db, buyer_id, item_id=cleaned_item, source="trade", kind="garment",
            name=entry.get("name", ""), quantity=amount,
            appearance=dict(supply["appearance"]) if supply else None,
            details={"boutique_id": row.boutique_id, "supplier_id": entry.get("supplier_id", "")} if supply else None,
            transaction_id=f"boutique:{row.boutique_id}:{sale_ref}", commit=False,
        )
    remaining_qty = int(entry.get("qty", 0)) - amount
    row.stock = [
        {**item, "qty": remaining_qty} if item is entry else dict(item)
        for item in stock
        if not (item is entry and remaining_qty <= 0)
    ]
    row.revenue = int(row.revenue or 0) + price
    row.reputation = int(row.reputation or 0) + 1
    db.add(database.FashionBoutiqueSale(
        boutique_id=row.boutique_id, buyer_id=buyer_id, item_id=cleaned_item,
        name=entry.get("name", ""), price=price, qty=amount, payouts=payouts,
    ))
    db.commit()
    return {
        "boutique": _boutique_payload(row), "paid": price, "quantity": amount,
        "payouts": payouts,
    }


def npc_purchase(
    db: Session,
    buyer_id: str,
    boutique_id: str,
    item_id: Any,
    qty: Any = 1,
    *,
    idempotency_token: Any = "",
    commit: bool = False,
) -> Dict[str, Any]:
    """An NPC business buys stock from a player boutique.

    Credits move from the NPC's durable wallet to the owner/partners in one
    transaction. The NPC does not get a player inventory projection; callers
    record the goods on the NPC business instead.
    """
    # Lock the shelf row so two NPC shoppers cannot sell the same unit twice on
    # PostgreSQL (SQLite serialises writers at the database level).
    row = (
        db.query(database.FashionBoutique)
        .filter_by(boutique_id=clean_text(boutique_id, 64))
        .with_for_update()
        .first()
    )
    if row is None:
        raise FashionSystemError(404, "Boutique not found")
    if row.status != "open":
        raise FashionSystemError(409, "That boutique is closed.")
    if row.owner_id == buyer_id or _is_partner(row, buyer_id):
        raise FashionSystemError(422, "A business cannot buy from itself.")
    cleaned_item = clean_text(item_id, 80)
    stock = list(row.stock or [])
    entry = next((item for item in stock if item.get("item_id") == cleaned_item), None)
    if entry is None:
        raise FashionSystemError(404, "That piece is not in stock.")
    if not cleaned_item.startswith(INVENTORY_PREFIXES):
        raise FashionSystemError(409, "That piece is no longer available.")
    amount = bounded_int(qty, 1, 1, int(entry.get("qty", 0)))
    if amount < 1:
        raise FashionSystemError(409, "That piece is sold out.")
    price = int(round(int(entry.get("price", 0)) * float(row.price_multiplier or 1.0) * amount))
    payouts = _payout_split(row.owner_id, row.partners, price)
    buyer_wallet = db.query(database.MallWallets).filter_by(user_id=buyer_id).first()
    if price > 0 and (buyer_wallet is None or int(buyer_wallet.credits or 0) < price):
        raise FashionSystemError(409, "The NPC business cannot afford that piece.")
    for payout in payouts:
        receiver = db.query(database.MallWallets).filter_by(user_id=payout["user_id"]).first()
        if receiver is not None and int(receiver.credits or 0) + int(payout["amount"]) > mall.MAX_CREDITS:
            raise FashionSystemError(409, "A receiver's credit balance limit would be exceeded.")

    token = clean_text(idempotency_token, 60) or uuid.uuid4().hex
    base_key = f"npc-boutique:{row.boutique_id}:{cleaned_item}:{buyer_id}:{token}"[:96]
    # Savepoint: a failure part-way through the payouts must not leave credits
    # moved without the matching stock decrement (the caller commits later).
    savepoint = db.begin_nested()
    try:
        results = []
        for payout in payouts:
            results.append(mall.transfer_credits(
                db, sender_id=buyer_id, receiver_id=payout["user_id"], amount=int(payout["amount"]),
                kind="npc_boutique_purchase",
                description=f"NPC stock purchase at {row.name}: {entry.get('name')}"[:255],
                idempotency_key=f"{base_key}:{payout['user_id']}", commit=False,
            ))
        replayed = [bool(result.get("replayed")) for result in results]
        if any(replayed):
            if all(replayed):
                savepoint.rollback()
                return {"replayed": True, "boutique": _boutique_payload(row), "paid": price, "payouts": payouts}
            raise FashionSystemError(409, "NPC purchase replay was inconsistent.")

        remaining_qty = int(entry.get("qty", 0)) - amount
        row.stock = [
            {**item, "qty": remaining_qty} if item is entry else dict(item)
            for item in stock
            if not (item is entry and remaining_qty <= 0)
        ]
        row.revenue = int(row.revenue or 0) + price
        row.reputation = int(row.reputation or 0) + 1
        db.add(database.FashionBoutiqueSale(
            boutique_id=row.boutique_id, buyer_id=buyer_id, item_id=cleaned_item,
            name=entry.get("name", ""), price=price, qty=amount, payouts=payouts,
        ))
    except Exception:
        savepoint.rollback()
        raise
    else:
        savepoint.commit()
    if commit:
        db.commit()
        db.refresh(row)
    else:
        db.flush()
    return {"replayed": False, "boutique": _boutique_payload(row), "paid": price, "quantity": amount, "payouts": payouts}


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
    supply_spend = sum(
        int(order.total_cost or 0)
        for order in db.query(database.FashionSupplyOrder).filter_by(boutique_id=row.boutique_id).all()
    )
    partner_payouts: Dict[str, int] = {}
    for sale in sales:
        for payout in (sale.payouts or []):
            receiver = str(payout.get("user_id") or "")
            if receiver and receiver != row.owner_id:
                partner_payouts[receiver] = partner_payouts.get(receiver, 0) + int(payout.get("amount") or 0)
    payroll_daily = sum(
        max(0, int(entry.get("salary") or 0))
        for entry in (row.employees or [])
        if isinstance(entry, dict)
    )
    return {
        "boutique": _boutique_payload(row),
        "sales": [
            {
                "item_id": sale.item_id, "name": sale.name, "price": int(sale.price),
                "qty": int(sale.qty), "payouts": list(sale.payouts or []), "at": _iso(sale.created_at),
            }
            for sale in sales
        ],
        "units_sold": sum(int(sale.qty or 1) for sale in sales),
        "revenue": sum(int(sale.price or 0) for sale in sales),
        "best_sellers": sorted(top.items(), key=lambda pair: -pair[1])[:5],
        "supply_spend": supply_spend,
        "partner_payouts": partner_payouts,
        "payroll_daily": payroll_daily,
        "profit_estimate": (
            sum(int(sale.price or 0) for sale in sales)
            - int(row.rent_due or 0)
            - payroll_daily
            - supply_spend
        ),
    }


def _supply_order_payload(row: database.FashionSupplyOrder) -> Dict[str, Any]:
    return {
        "order_id": row.order_id, "boutique_id": row.boutique_id, "owner_id": row.owner_id,
        "supplier_id": row.supplier_id, "item_id": row.item_id, "name": row.name,
        "sku": row.sku, "qty": int(row.qty or 1), "unit_cost": int(row.unit_cost or 0),
        "total_cost": int(row.total_cost or 0), "status": row.status,
        "created_at": _iso(row.created_at),
    }


def place_supply_order(
    db: Session,
    user_id: str,
    boutique_id: str,
    *,
    sku: Any,
    qty: Any = 1,
    idempotency_key: Any = "",
) -> Dict[str, Any]:
    row = _boutique_row(db, boutique_id)
    if row.owner_id != user_id:
        raise FashionSystemError(403, "Only the owner can order stock for this boutique.")
    if row.status != "open":
        raise FashionSystemError(409, "Reopen the boutique before ordering stock.")
    key = str(sku or "").strip().lower()
    entry = SUPPLY_CATALOG.get(key)
    if entry is None:
        raise FashionSystemError(422, f"Unknown supply sku. Choose one of: {', '.join(SUPPLY_CATALOG)}")
    rep = reputation.reputation_for(db, user_id)
    tier_key = rep["tier"]["key"]
    required_tier = entry.get("min_tier")
    if required_tier and reputation.tier_rank(tier_key) < reputation.tier_rank(required_tier):
        raise FashionSystemError(
            403,
            f"{entry['name']} unlocks at {required_tier} reputation tier (you are {tier_key}).",
        )
    discount_percent = int(rep["perks"]["wholesale_discount_percent"])
    amount = bounded_int(qty, 1, 1, 50)
    gross_cost = int(entry["unit_cost"]) * amount
    total_cost = (gross_cost * (100 - discount_percent) + 50) // 100
    stock = list(row.stock or [])
    existing = next((item for item in stock if item.get("item_id") == entry["item_id"]), None)
    if existing is None and len(stock) >= 200:
        raise FashionSystemError(409, "The boutique stock list is full.")
    cleaned_key = clean_text(idempotency_key, 96)
    try:
        charge = mall.apply_credit_delta(
            db, user_id, amount=-total_cost, kind="fashion_wholesale",
            description=f"Wholesale stock for {row.name}: {amount} x {entry['name']}",
            # A client-supplied key makes a retried request replay instead of
            # charging and delivering the order twice.
            idempotency_key=f"fashion-supply:{boutique_id}:{cleaned_key or uuid.uuid4().hex}",
            commit=False,
        )
    except mall.MallError as exc:
        db.rollback()
        raise FashionSystemError(exc.status_code, exc.detail) from exc
    if charge.get("replayed"):
        db.rollback()
        return {"replayed": True, "boutique": _boutique_payload(row), "charged": 0}
    updated_stock: List[Dict[str, Any]] = []
    found = False
    for item in stock:
        if item.get("item_id") == entry["item_id"]:
            found = True
            updated_stock.append({
                **item,
                "qty": int(item.get("qty", 0)) + amount,
                "unit_cost": int(entry["unit_cost"]),
                "supplier_id": entry["supplier_id"],
            })
        else:
            updated_stock.append(dict(item))
    if not found:
        updated_stock.append({
            "item_id": entry["item_id"], "name": entry["name"],
            "price": int(entry["suggested_price"]), "qty": amount,
            "unit_cost": int(entry["unit_cost"]), "supplier_id": entry["supplier_id"],
        })
    row.stock = updated_stock
    order = database.FashionSupplyOrder(
        order_id=_new_id("sup"), boutique_id=row.boutique_id, owner_id=user_id,
        supplier_id=entry["supplier_id"], item_id=entry["item_id"], name=entry["name"],
        sku=key, qty=amount, unit_cost=int(entry["unit_cost"]), total_cost=total_cost,
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    db.refresh(row)
    return {
        "order": _supply_order_payload(order),
        "boutique": _boutique_payload(row),
        "paid": total_cost,
        "list_cost": gross_cost,
        "discount_percent": discount_percent,
        "reputation_tier": tier_key,
    }


def list_supply_orders(db: Session, user_id: str, boutique_id: str, limit: int = 50) -> List[Dict[str, Any]]:
    row = _boutique_row(db, boutique_id)
    _require_operator(row, user_id, "view supply orders for")
    rows = (
        db.query(database.FashionSupplyOrder)
        .filter_by(boutique_id=row.boutique_id)
        .order_by(database.FashionSupplyOrder.created_at.desc())
        .limit(max(1, min(int(limit or 50), 100)))
        .all()
    )
    return [_supply_order_payload(item) for item in rows]


def _normalise_partners(db: Session, owner_id: str, partners: Any) -> List[Dict[str, Any]]:
    if not isinstance(partners, list):
        raise FashionSystemError(422, "partners must be a list of user_id and share_percent entries.")
    if len(partners) > 5:
        raise FashionSystemError(409, "A boutique can have at most 5 partners.")
    cleaned: List[Dict[str, Any]] = []
    seen: set[str] = set()
    total_share = 0
    for entry in partners:
        if not isinstance(entry, dict):
            raise FashionSystemError(422, "Each partner needs a user_id and share_percent.")
        partner_id = clean_text(entry.get("user_id"), 64)
        if not partner_id:
            raise FashionSystemError(422, "Each partner needs a user_id.")
        if partner_id == owner_id:
            raise FashionSystemError(422, "The owner already owns the boutique.")
        if partner_id in seen:
            raise FashionSystemError(422, "Each partner can only appear once.")
        if db.query(database.Account).filter_by(id=partner_id).first() is None:
            raise FashionSystemError(404, "That player does not exist.")
        share = bounded_int(entry.get("share_percent"), 0, 1, 90)
        total_share += share
        if total_share > 90:
            raise FashionSystemError(422, "Partner shares cannot exceed 90% in total.")
        seen.add(partner_id)
        cleaned.append({"user_id": partner_id, "share_percent": share, "added_at": _iso(utcnow())})
    return cleaned


def add_boutique_partner(
    db: Session,
    user_id: str,
    boutique_id: str,
    *,
    partner_id: Any,
    share_percent: Any,
) -> Dict[str, Any]:
    row = _boutique_row(db, boutique_id)
    if row.owner_id != user_id:
        raise FashionSystemError(403, "Only the owner can add partners.")
    cleaned_id = clean_text(partner_id, 64)
    existing = [
        {"user_id": entry.get("user_id"), "share_percent": entry.get("share_percent")}
        for entry in (row.partners or [])
        if str(entry.get("user_id")) != cleaned_id
    ]
    existing.append({"user_id": cleaned_id, "share_percent": share_percent})
    row.partners = _normalise_partners(db, user_id, existing)
    db.commit()
    db.refresh(row)
    return _boutique_payload(row)


def remove_boutique_partner(db: Session, user_id: str, boutique_id: str, partner_id: str) -> Dict[str, Any]:
    row = _boutique_row(db, boutique_id)
    if row.owner_id != user_id:
        raise FashionSystemError(403, "Only the owner can remove partners.")
    cleaned_id = clean_text(partner_id, 64)
    remaining = [
        entry for entry in (row.partners or [])
        if str(entry.get("user_id")) != cleaned_id
    ]
    if len(remaining) == len(row.partners or []):
        raise FashionSystemError(404, "That player is not a partner in this boutique.")
    row.partners = remaining
    db.commit()
    db.refresh(row)
    return _boutique_payload(row)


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
    row.partners = [
        entry for entry in (row.partners or [])
        if str(entry.get("user_id")) != recipient
    ]
    db.commit()
    return _boutique_payload(row)
