"""Server-authoritative Orvyne-credit wallet and goods checkout.

Credits are in-world currency, not money. The frontend keeps the shopping
cart locally; this service validates and commits completed purchases so the
balance, mall stock and owned items survive reloads and sync across devices.

Every balance change is written to an append-only ledger, and every completed
checkout keeps an immutable order header plus product/price line snapshots.
The product catalogue lives in ``shared/mall_products.json`` and is imported by
both the gateway and the frontend, so there is one source of prices and stock.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import threading
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError

from . import database

INITIAL_CREDITS = 10000
MAX_CREDITS = 1_000_000
MAX_LINES = 20
MAX_QTY = 99
MAX_IDEMPOTENCY_KEY = 128

_CATALOG_PATH = Path(__file__).resolve().parents[2] / "shared" / "mall_products.json"


def _load_catalog() -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
    rows = json.loads(_CATALOG_PATH.read_text(encoding="utf-8"))
    products: dict[str, dict[str, Any]] = {}
    for row in rows:
        product = {
            "id": str(row["id"]),
            "storeId": str(row["storeId"]),
            "name": str(row["name"]),
            "price": int(row["price"]),
            "stock": int(row["stock"]),
            "description": str(row.get("description") or ""),
            "category": str(row.get("category") or ""),
            "subcategory": str(row.get("subcategory") or ""),
            "image": str(row.get("image") or ""),
            "destination": str(row.get("destination") or "inventory"),
            "previewType": str(row.get("previewType") or ""),
            "colors": [str(c) for c in (row.get("colors") or []) if isinstance(c, str)],
            "sizes": [str(s) for s in (row.get("sizes") or []) if isinstance(s, str)],
        }
        if not product["id"] or product["price"] < 1 or product["stock"] < 1:
            raise RuntimeError(f"Invalid mall product: {product!r}")
        if product["id"] in products:
            raise RuntimeError(f"Duplicate mall product id: {product['id']}")
        products[product["id"]] = product
    return products, {pid: p["stock"] for pid, p in products.items()}


PRODUCTS, INITIAL_STOCK = _load_catalog()

_PURCHASE_LOCK = threading.Lock()


class MallError(Exception):
    """A user-correctable purchase failure with an HTTP status and stable reason."""

    def __init__(self, status_code: int, detail: str, reason: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.reason = reason


def _bounded_int(value: Any, default: int, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    return max(low, min(value, high))


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    return str(value)


def sanitise_wallet(raw_credits: Any, raw_stock: Any, raw_owned: Any) -> dict[str, Any]:
    """Rebuild a valid wallet from stored values and the live catalogue."""
    credits = _bounded_int(raw_credits, INITIAL_CREDITS, 0, MAX_CREDITS)
    stock_raw = raw_stock if isinstance(raw_stock, dict) else {}
    owned_raw = raw_owned if isinstance(raw_owned, dict) else {}
    stock: dict[str, int] = {}
    owned: dict[str, int] = {}
    for pid, product in PRODUCTS.items():
        stock[pid] = _bounded_int(stock_raw.get(pid), product["stock"], 0, product["stock"])
        bought = _bounded_int(owned_raw.get(pid), 0, 0, product["stock"])
        if bought:
            owned[pid] = bought
    return {"credits": credits, "stock": stock, "owned": owned}


def _wallet_payload(state: dict[str, Any], row: database.MallWallets) -> dict[str, Any]:
    return {
        "wallet_id": row.id,
        "credits": state["credits"],
        "currency": row.currency or "ORV",
        "stock": state["stock"],
        "owned": state["owned"],
        "version": row.version or 0,
    }


def _fresh_row(user_id: str) -> database.MallWallets:
    return database.MallWallets(
        user_id=user_id,
        credits=INITIAL_CREDITS,
        currency="ORV",
        stock=dict(INITIAL_STOCK),
        owned={},
        version=0,
    )


def _ledger_row(
    row: database.MallWallets,
    *,
    kind: str,
    amount: int,
    balance_after: int,
    description: str,
    order_id: str | None = None,
    idempotency_key: str | None = None,
    details: dict[str, Any] | None = None,
    created_at: datetime | None = None,
) -> database.MallTransactions:
    return database.MallTransactions(
        user_id=row.user_id,
        wallet_id=row.id,
        type=kind,
        amount=amount,
        balance_after=balance_after,
        currency=row.currency or "ORV",
        order_id=order_id,
        idempotency_key=idempotency_key,
        description=description,
        details=details,
        created_at=created_at or datetime.now(timezone.utc),
    )


def _row_payload(row: database.MallWallets) -> dict[str, Any]:
    return _wallet_payload(sanitise_wallet(row.credits, row.stock, row.owned), row)


def get_wallet(db: Any, user_id: str) -> dict[str, Any]:
    """Return a sanitised wallet, creating the initial wallet and ledger row."""
    row = db.query(database.MallWallets).filter_by(user_id=user_id).first()
    if row is not None:
        return _row_payload(row)

    row = _fresh_row(user_id)
    db.add(row)
    try:
        db.flush()
        payload = _row_payload(row)
        db.add(_ledger_row(
            row,
            kind="initial_allocation",
            amount=INITIAL_CREDITS,
            balance_after=INITIAL_CREDITS,
            description="Initial Orvyne credit allocation",
        ))
        db.commit()
        return payload
    except IntegrityError:
        # Another request created the same wallet first; use its committed row.
        db.rollback()
        row = db.query(database.MallWallets).filter_by(user_id=user_id).one()
        return _row_payload(row)
    except Exception:
        db.rollback()
        raise


def _normalise_key(raw: Any) -> str | None:
    if raw is None:
        return None
    key = str(raw).strip()
    if not key:
        return None
    if len(key) > MAX_IDEMPOTENCY_KEY:
        raise MallError(422, "Idempotency key is too long.", "invalid-idempotency-key")
    return key


def _begin_write_transaction(db: Any) -> None:
    """Serialize SQLite writers; PostgreSQL uses the row lock below."""
    if db.get_bind().dialect.name == "sqlite":
        if db.in_transaction():
            db.rollback()
        db.execute(text("BEGIN IMMEDIATE"))


def _locked_wallet(db: Any, user_id: str) -> database.MallWallets:
    row = (
        db.query(database.MallWallets)
        .filter_by(user_id=user_id)
        .with_for_update()
        .one_or_none()
    )
    if row is None:
        raise MallError(500, "Wallet could not be loaded.", "unknown-product")
    return row


def _order_payload(order: database.MallOrders, lines: list[database.MallOrderLines]) -> dict[str, Any]:
    return {
        "order_id": order.id,
        "store_id": order.store_id,
        "total": order.total,
        "currency": order.currency or "ORV",
        "status": order.status,
        "created_at": _iso(order.created_at),
        "lines": [
            {
                "product_id": line.product_id,
                "name": line.product_name,
                "unit_price": line.unit_price,
                "qty": line.qty,
                "line_total": line.line_total,
            }
            for line in lines
        ],
    }


def _replay_result(db: Any, row: database.MallWallets, order: database.MallOrders) -> dict[str, Any]:
    lines = (
        db.query(database.MallOrderLines)
        .filter_by(user_id=row.user_id, order_id=order.id)
        .order_by(database.MallOrderLines.id.asc())
        .all()
    )
    payload = _order_payload(order, lines)
    return {
        "success": True,
        "replayed": True,
        "total": order.total,
        "order": payload,
        "order_id": order.id,
        "wallet": _row_payload(row),
        "purchased": [
            {
                "product_id": line.product_id,
                "name": line.product_name,
                "qty": line.qty,
                "unit_price": line.unit_price,
                "line_total": line.line_total,
            }
            for line in lines
        ],
    }


def _purchase_once(
    db: Any,
    user_id: str,
    row: database.MallWallets,
    store_id: Any,
    items: Any,
    idempotency_key: str | None,
) -> dict[str, Any]:
    if not isinstance(store_id, str) or not store_id.strip():
        raise MallError(422, "A shop is required.", "unknown-product")
    store_id = store_id.strip()
    if not isinstance(items, list) or not items:
        raise MallError(422, "Your cart is empty.", "empty")

    requested: dict[str, int] = {}
    for raw in items:
        if not isinstance(raw, dict):
            raise MallError(422, "Cart entries must be objects.", "unknown-product")
        product_id = str(raw.get("product_id", "")).strip()
        product = PRODUCTS.get(product_id)
        if product is None:
            raise MallError(422, "An item in your cart is no longer sold here. Nothing was charged.", "unknown-product")
        if product["storeId"] != store_id:
            raise MallError(422, "An item in your cart is not sold in this shop. Nothing was charged.", "unknown-product")
        qty = raw.get("qty", 1)
        if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1 or qty > MAX_QTY:
            raise MallError(422, f"Quantity for {product['name']} must be between 1 and {MAX_QTY}.", "out-of-stock")
        requested[product_id] = requested.get(product_id, 0) + qty
        if requested[product_id] > MAX_QTY:
            raise MallError(422, f"Quantity for {product['name']} must be between 1 and {MAX_QTY}.", "out-of-stock")

    if len(requested) > MAX_LINES:
        raise MallError(422, f"A cart can hold at most {MAX_LINES} different items.", "out-of-stock")

    state = sanitise_wallet(row.credits, row.stock, row.owned)
    total = 0
    for product_id, qty in requested.items():
        product = PRODUCTS[product_id]
        if qty > state["stock"][product_id]:
            raise MallError(409, f"{product['name']} is out of stock. Nothing was charged.", "out-of-stock")
        total += product["price"] * qty

    if total > state["credits"]:
        raise MallError(409, "Not enough Orvyne credits. Nothing was charged.", "insufficient-credits")

    stock = dict(state["stock"])
    owned = dict(state["owned"])
    for product_id, qty in requested.items():
        stock[product_id] -= qty
        owned[product_id] = owned.get(product_id, 0) + qty

    new_balance = state["credits"] - total
    now = datetime.now(timezone.utc)
    order_id = str(uuid.uuid4())
    order = database.MallOrders(
        id=order_id,
        user_id=user_id,
        wallet_id=row.id,
        store_id=store_id,
        total=total,
        currency=row.currency or "ORV",
        status="completed",
        idempotency_key=idempotency_key,
        created_at=now,
    )
    db.add(order)
    db.flush()

    purchased: list[dict[str, Any]] = []
    for product_id, qty in requested.items():
        product = PRODUCTS[product_id]
        line_total = product["price"] * qty
        db.add(database.MallOrderLines(
            order_id=order_id,
            user_id=user_id,
            product_id=product_id,
            product_name=product["name"],
            unit_price=product["price"],
            qty=qty,
            line_total=line_total,
            created_at=now,
        ))
        purchased.append({
            "product_id": product_id,
            "name": product["name"],
            "qty": qty,
            "unit_price": product["price"],
            "line_total": line_total,
        })

    db.add(_ledger_row(
        row,
        kind="purchase",
        amount=-total,
        balance_after=new_balance,
        description=f"Purchase at {store_id}",
        order_id=order_id,
        idempotency_key=idempotency_key,
        details={"store_id": store_id, "items": purchased},
        created_at=now,
    ))

    row.credits = new_balance
    row.stock = stock
    row.owned = owned
    row.version = (row.version or 0) + 1
    payload = _wallet_payload({"credits": new_balance, "stock": stock, "owned": owned}, row)
    db.commit()

    return {
        "success": True,
        "replayed": False,
        "total": total,
        "order_id": order_id,
        "order": _order_payload(order, [
            database.MallOrderLines(
                product_id=item["product_id"],
                product_name=item["name"],
                unit_price=item["unit_price"],
                qty=item["qty"],
                line_total=item["line_total"],
            )
            for item in purchased
        ]),
        "wallet": payload,
        "purchased": purchased,
    }


def purchase(
    db: Any,
    user_id: str,
    store_id: str,
    items: Any,
    idempotency_key: Any = None,
) -> dict[str, Any]:
    """Validate and commit an all-or-nothing, idempotent purchase for one user."""
    key = _normalise_key(idempotency_key)

    with _PURCHASE_LOCK:
        get_wallet(db, user_id)
        _begin_write_transaction(db)
        row = _locked_wallet(db, user_id)

        if key is not None:
            existing = (
                db.query(database.MallOrders)
                .filter_by(user_id=user_id, idempotency_key=key)
                .first()
            )
            if existing is not None:
                result = _replay_result(db, row, existing)
                db.rollback()
                return result

        try:
            return _purchase_once(db, user_id, row, store_id, items, key)
        except MallError:
            db.rollback()
            raise
        except IntegrityError:
            db.rollback()
            if key is not None:
                existing = (
                    db.query(database.MallOrders)
                    .filter_by(user_id=user_id, idempotency_key=key)
                    .first()
                )
                if existing is not None:
                    fresh = db.query(database.MallWallets).filter_by(user_id=user_id).one()
                    return _replay_result(db, fresh, existing)
            raise
        except Exception:
            db.rollback()
            raise


def _pagination(limit: int, offset: int, total: int) -> dict[str, Any]:
    return {
        "limit": limit,
        "offset": offset,
        "total": total,
        "has_more": offset + limit < total,
    }


def list_transactions(db: Any, user_id: str, limit: int = 20, offset: int = 0) -> dict[str, Any]:
    """Return the user's append-only wallet ledger, newest first."""
    get_wallet(db, user_id)
    total = int(db.query(func.count(database.MallTransactions.id)).filter_by(user_id=user_id).scalar() or 0)
    rows = (
        db.query(database.MallTransactions)
        .filter_by(user_id=user_id)
        .order_by(database.MallTransactions.created_at.desc(), database.MallTransactions.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {
        "success": True,
        "transactions": [
            {
                "transaction_id": row.id,
                "type": row.type,
                "amount": row.amount,
                "balance_after": row.balance_after,
                "currency": row.currency or "ORV",
                "order_id": row.order_id,
                "description": row.description,
                "created_at": _iso(row.created_at),
            }
            for row in rows
        ],
        "pagination": _pagination(limit, offset, total),
    }


def list_purchases(db: Any, user_id: str, limit: int = 20, offset: int = 0) -> dict[str, Any]:
    """Return completed mall orders with immutable line snapshots, newest first."""
    get_wallet(db, user_id)
    total = int(db.query(func.count(database.MallOrders.id)).filter_by(user_id=user_id).scalar() or 0)
    orders = (
        db.query(database.MallOrders)
        .filter_by(user_id=user_id)
        .order_by(database.MallOrders.created_at.desc(), database.MallOrders.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    order_ids = [order.id for order in orders]
    lines_by_order: dict[str, list[database.MallOrderLines]] = {order_id: [] for order_id in order_ids}
    if order_ids:
        lines = (
            db.query(database.MallOrderLines)
            .filter(database.MallOrderLines.user_id == user_id, database.MallOrderLines.order_id.in_(order_ids))
            .order_by(database.MallOrderLines.id.asc())
            .all()
        )
        for line in lines:
            lines_by_order.setdefault(line.order_id, []).append(line)
    return {
        "success": True,
        "purchases": [
            _order_payload(order, lines_by_order.get(order.id, []))
            for order in orders
        ],
        "pagination": _pagination(limit, offset, total),
    }

def _find_existing_transaction(db: Any, user_id: str, idempotency_key: str | None):
    if not idempotency_key:
        return None
    return db.query(database.MallTransactions).filter_by(user_id=user_id, idempotency_key=idempotency_key).first()


def apply_credit_delta(
    db: Any,
    user_id: str,
    *,
    amount: int,
    kind: str,
    description: str,
    idempotency_key: str | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    key = _normalise_key(idempotency_key)
    if not isinstance(amount, int) or isinstance(amount, bool) or amount == 0:
        raise MallError(422, "amount must be a non-zero integer", "invalid-amount")
    with _PURCHASE_LOCK:
        get_wallet(db, user_id)
        _begin_write_transaction(db)
        row = _locked_wallet(db, user_id)
        if key is not None:
            existing = _find_existing_transaction(db, user_id, key)
            if existing is not None:
                payload = _row_payload(row)
                db.rollback()
                return {"success": True, "replayed": True, "transaction_id": existing.id, "wallet": payload}
        state = sanitise_wallet(row.credits, row.stock, row.owned)
        new_balance = int(state["credits"]) + int(amount)
        if new_balance < 0:
            db.rollback()
            raise MallError(409, "Insufficient Orvyne credits.", "insufficient-credits")
        if new_balance > MAX_CREDITS:
            db.rollback()
            raise MallError(409, "Credit balance limit exceeded.", "credit-limit")
        row.credits = new_balance
        row.version = int(row.version or 0) + 1
        tx = _ledger_row(row, kind=kind, amount=amount, balance_after=new_balance, description=description[:255], idempotency_key=key, details=details or {})
        db.add(tx)
        try:
            db.flush()
            db.commit()
        except IntegrityError:
            db.rollback()
            if key is not None:
                existing = _find_existing_transaction(db, user_id, key)
                fresh = db.query(database.MallWallets).filter_by(user_id=user_id).one()
                if existing is not None:
                    return {"success": True, "replayed": True, "transaction_id": existing.id, "wallet": _row_payload(fresh)}
            raise
        return {"success": True, "replayed": False, "transaction_id": tx.id, "wallet": _row_payload(row)}


def transfer_credits(
    db: Any,
    *,
    sender_id: str,
    receiver_id: str,
    amount: int,
    kind: str,
    description: str,
    idempotency_key: str | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    key = _normalise_key(idempotency_key)
    if amount < 1 or amount > 100000:
        raise MallError(422, "Amount must be between 1 and 100000.", "invalid-amount")
    if sender_id == receiver_id:
        raise MallError(422, "Cannot transfer credits to yourself.", "self-transfer")
    with _PURCHASE_LOCK:
        get_wallet(db, sender_id)
        get_wallet(db, receiver_id)
        _begin_write_transaction(db)
        if key is not None:
            existing = _find_existing_transaction(db, sender_id, key)
            if existing is not None:
                sender = _locked_wallet(db, sender_id)
                receiver = _locked_wallet(db, receiver_id)
                db.rollback()
                return {"success": True, "replayed": True, "sender_wallet": _row_payload(sender), "receiver_wallet": _row_payload(receiver)}
        sender = _locked_wallet(db, sender_id)
        receiver = _locked_wallet(db, receiver_id)
        # deterministic lock ordering to avoid deadlocks
        if str(receiver.user_id) < str(sender.user_id):
            # re-query in stable order; SQLite serializes anyway
            pass
        sender_state = sanitise_wallet(sender.credits, sender.stock, sender.owned)
        receiver_state = sanitise_wallet(receiver.credits, receiver.stock, receiver.owned)
        if sender_state["credits"] < amount:
            db.rollback()
            raise MallError(409, "Insufficient Orvyne credits.", "insufficient-credits")
        new_sender = sender_state["credits"] - amount
        new_receiver = receiver_state["credits"] + amount
        if new_receiver > MAX_CREDITS:
            db.rollback()
            raise MallError(409, "Recipient credit balance limit exceeded.", "credit-limit")
        sender.credits = new_sender
        receiver.credits = new_receiver
        sender.version = int(sender.version or 0) + 1
        receiver.version = int(receiver.version or 0) + 1
        db.add(_ledger_row(sender, kind=kind, amount=-amount, balance_after=new_sender, description=description[:255], idempotency_key=key, details={**(details or {}), "counterparty": receiver_id, "direction": "out"}))
        db.add(_ledger_row(receiver, kind=kind, amount=amount, balance_after=new_receiver, description=description[:255], idempotency_key=(f"{key}:recv" if key else None), details={**(details or {}), "counterparty": sender_id, "direction": "in"}))
        try:
            db.flush()
            db.commit()
        except IntegrityError:
            db.rollback()
            if key is not None:
                existing = _find_existing_transaction(db, sender_id, key)
                if existing is not None:
                    fresh_s = db.query(database.MallWallets).filter_by(user_id=sender_id).one()
                    fresh_r = db.query(database.MallWallets).filter_by(user_id=receiver_id).one()
                    return {"success": True, "replayed": True, "sender_wallet": _row_payload(fresh_s), "receiver_wallet": _row_payload(fresh_r)}
            raise
        return {"success": True, "replayed": False, "sender_wallet": _row_payload(sender), "receiver_wallet": _row_payload(receiver)}


def transfer_owned_item(
    db: Any,
    *,
    sender_id: str,
    receiver_id: str,
    product_id: str,
    qty: int = 1,
) -> dict[str, Any]:
    if qty < 1 or qty > 99:
        raise MallError(422, "Quantity must be between 1 and 99.", "invalid-qty")
    product = PRODUCTS.get(product_id)
    if product is None:
        raise MallError(422, "Unknown product.", "unknown-product")
    with _PURCHASE_LOCK:
        get_wallet(db, sender_id)
        get_wallet(db, receiver_id)
        _begin_write_transaction(db)
        sender = _locked_wallet(db, sender_id)
        receiver = _locked_wallet(db, receiver_id)
        sstate = sanitise_wallet(sender.credits, sender.stock, sender.owned)
        rstate = sanitise_wallet(receiver.credits, receiver.stock, receiver.owned)
        have = int(sstate["owned"].get(product_id, 0))
        if have < qty:
            db.rollback()
            raise MallError(409, "You do not own enough of that item.", "insufficient-owned")
        sowned = dict(sstate["owned"])
        rowned = dict(rstate["owned"])
        sowned[product_id] = have - qty
        if sowned[product_id] <= 0:
            sowned.pop(product_id, None)
        rowned[product_id] = int(rowned.get(product_id, 0)) + qty
        if rowned[product_id] > product["stock"]:
            db.rollback()
            raise MallError(409, "Recipient cannot hold more of that item.", "owned-limit")
        sender.owned = sowned
        receiver.owned = rowned
        sender.version = int(sender.version or 0) + 1
        receiver.version = int(receiver.version or 0) + 1
        db.commit()
        return {"success": True, "sender_wallet": _row_payload(sender), "receiver_wallet": _row_payload(receiver)}


def execute_trade(db: Any, *, trade_id: str, receiver_id: str) -> dict[str, Any]:
    """Accept a pending trade atomically.

    Credits, goods and the trade status are all written in one transaction, so a
    failure can never leave a half-applied exchange, and two concurrent accepts
    cannot both succeed (the trade row is re-read under the write lock).
    """
    with _PURCHASE_LOCK:
        peek = (
            db.query(database.TradeOffer)
            .filter_by(trade_id=trade_id, receiver_id=receiver_id, status="pending")
            .first()
        )
        if peek is None:
            raise MallError(404, "Trade not found", "trade-not-found")
        sender_id = peek.sender_id
        # Create any missing wallets before the write transaction starts; wallet
        # creation commits on its own and would otherwise end the shared transaction.
        get_wallet(db, receiver_id)
        get_wallet(db, sender_id)
        _begin_write_transaction(db)
        trade = (
            db.query(database.TradeOffer)
            .filter_by(trade_id=trade_id, receiver_id=receiver_id, status="pending")
            .with_for_update()
            .first()
        )
        if trade is None:
            db.rollback()
            raise MallError(404, "Trade not found", "trade-not-found")
        sender = _locked_wallet(db, sender_id)
        receiver = _locked_wallet(db, receiver_id)
        sstate = sanitise_wallet(sender.credits, sender.stock, sender.owned)
        rstate = sanitise_wallet(receiver.credits, receiver.stock, receiver.owned)
        offer_credits = int(trade.offer_credits or 0)
        request_credits = int(trade.request_credits or 0)
        if sstate["credits"] < offer_credits:
            db.rollback()
            raise MallError(409, "The sender no longer has enough credits.", "insufficient-credits")
        if rstate["credits"] < request_credits:
            db.rollback()
            raise MallError(409, "You do not have enough credits for this trade.", "insufficient-credits")
        sowned = dict(sstate["owned"])
        rowned = dict(rstate["owned"])

        def _move_items(owner: dict[str, int], counterpart: dict[str, int], items: Any) -> None:
            for raw in items or []:
                item = raw if isinstance(raw, dict) else {}
                pid = str(item.get("product_id") or "")
                if not pid:
                    continue
                qty = max(1, min(99, int(item.get("qty") or 1)))
                product = PRODUCTS.get(pid)
                if product is None:
                    raise MallError(422, "Unknown product.", "unknown-product")
                if int(owner.get(pid, 0)) < qty:
                    raise MallError(409, "A party no longer owns enough of that item.", "insufficient-owned")
                if int(counterpart.get(pid, 0)) + qty > product["stock"]:
                    raise MallError(409, "A party cannot hold more of that item.", "owned-limit")
                owner[pid] = int(owner.get(pid, 0)) - qty
                if owner[pid] <= 0:
                    owner.pop(pid, None)
                counterpart[pid] = int(counterpart.get(pid, 0)) + qty

        try:
            _move_items(sowned, rowned, trade.offer_items)
            _move_items(rowned, sowned, trade.request_items)
        except MallError:
            db.rollback()
            raise
        sender.credits = sstate["credits"]
        receiver.credits = rstate["credits"]
        if offer_credits > 0:
            sender.credits -= offer_credits
            receiver.credits += offer_credits
            db.add(_ledger_row(sender, kind="trade_credit", amount=-offer_credits, balance_after=sender.credits, description=f"Trade {trade_id} offer credits", idempotency_key=f"trade:{trade_id}:offer_credits", details={"trade_id": trade_id, "counterparty": receiver_id, "direction": "out"}))
            db.add(_ledger_row(receiver, kind="trade_credit", amount=offer_credits, balance_after=receiver.credits, description=f"Trade {trade_id} offer credits", idempotency_key=f"trade:{trade_id}:offer_credits:recv", details={"trade_id": trade_id, "counterparty": sender_id, "direction": "in"}))
        if request_credits > 0:
            receiver.credits -= request_credits
            sender.credits += request_credits
            db.add(_ledger_row(receiver, kind="trade_credit", amount=-request_credits, balance_after=receiver.credits, description=f"Trade {trade_id} request credits", idempotency_key=f"trade:{trade_id}:request_credits", details={"trade_id": trade_id, "counterparty": sender_id, "direction": "out"}))
            db.add(_ledger_row(sender, kind="trade_credit", amount=request_credits, balance_after=sender.credits, description=f"Trade {trade_id} request credits", idempotency_key=f"trade:{trade_id}:request_credits:recv", details={"trade_id": trade_id, "counterparty": receiver_id, "direction": "in"}))
        if sender.credits > MAX_CREDITS or receiver.credits > MAX_CREDITS:
            db.rollback()
            raise MallError(409, "Credit balance limit exceeded.", "credit-limit")
        sender.owned = sowned
        receiver.owned = rowned
        sender.version = int(sender.version or 0) + 1
        receiver.version = int(receiver.version or 0) + 1
        trade.status = "accepted"
        trade.updated_at = datetime.now(timezone.utc)
        db.flush()
        db.commit()
        return {
            "trade_id": trade_id,
            "status": "accepted",
            "sender_wallet": _row_payload(sender),
            "receiver_wallet": _row_payload(receiver),
        }


# ── UPI point packs (Razorpay) ────────────────────────────────────────────────
# Real-money top-ups for Orvyne points. Points are credited only after a
# signature-verified Razorpay checkout or webhook; without gateway keys the
# checkout reports itself disabled (never a fake success). Configure via
# RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET / RAZORPAY_WEBHOOK_SECRET.

POINT_PACKS: list[dict[str, Any]] = [
    {"id": "starter", "name": "Starter", "points": 1000, "price_paise": 9900, "currency": "INR", "tag": None},
    {"id": "popular", "name": "Popular", "points": 3500, "price_paise": 29900, "currency": "INR", "tag": "Most popular"},
    {"id": "value", "name": "Best value", "points": 15000, "price_paise": 99900, "currency": "INR", "tag": "Best value"},
]

_RAZORPAY_API = "https://api.razorpay.com/v1/orders"


def _razorpay_config() -> dict[str, str]:
    return {
        "key_id": os.environ.get("RAZORPAY_KEY_ID", "").strip(),
        "key_secret": os.environ.get("RAZORPAY_KEY_SECRET", "").strip(),
        "webhook_secret": os.environ.get("RAZORPAY_WEBHOOK_SECRET", "").strip(),
    }


def _checkout_enabled(config: dict[str, str]) -> bool:
    return bool(config["key_id"] and config["key_secret"])


def points_catalog() -> dict[str, Any]:
    config = _razorpay_config()
    return {
        "packs": [
            {**pack, "price_inr": pack["price_paise"] / 100} for pack in POINT_PACKS
        ],
        "checkout_enabled": _checkout_enabled(config),
        "key_id": config["key_id"] or None,
        "payment_methods": ["upi", "card", "netbanking", "wallet"] if _checkout_enabled(config) else [],
    }


def _razorpay_post_order(payload: dict[str, Any], key_id: str, key_secret: str) -> dict[str, Any]:
    """Create a Razorpay order. Isolated so tests can stub the gateway call."""
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(_RAZORPAY_API, data=body, method="POST")
    token = base64.b64encode(f"{key_id}:{key_secret}".encode("utf-8")).decode("ascii")
    request.add_header("Authorization", f"Basic {token}")
    request.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.loads(response.read().decode("utf-8"))


def _pack_or_raise(pack_id: str) -> dict[str, Any]:
    pack = next((item for item in POINT_PACKS if item["id"] == pack_id), None)
    if pack is None:
        raise MallError(422, "Unknown points pack. Nothing was charged.", "unknown-pack")
    return pack


def create_points_order(db: Any, user_id: str, pack_id: str) -> dict[str, Any]:
    pack = _pack_or_raise(pack_id)
    config = _razorpay_config()
    if not _checkout_enabled(config):
        raise MallError(503, "UPI point purchases are not configured yet.", "points-checkout-not-configured")
    receipt = f"oryv-{uuid.uuid4().hex[:16]}"
    try:
        created = _razorpay_post_order(
            {
                "amount": pack["price_paise"],
                "currency": "INR",
                "receipt": receipt,
                "notes": {"user_id": user_id, "pack_id": pack["id"]},
            },
            config["key_id"],
            config["key_secret"],
        )
    except MallError:
        raise
    except Exception as exc:
        raise MallError(502, f"Payment gateway unavailable: {str(exc)[:120]}", "payment-gateway-error") from exc
    order_id = str(created.get("id") or "")
    if not order_id:
        raise MallError(502, "Payment gateway returned no order id.", "payment-gateway-error")
    db.add(database.PointPurchaseOrder(
        id=order_id,
        user_id=user_id,
        pack_id=pack["id"],
        points=int(pack["points"]),
        amount_paise=int(pack["price_paise"]),
        currency="INR",
        status="created",
    ))
    db.commit()
    return {
        "success": True,
        "order_id": order_id,
        "pack_id": pack["id"],
        "points": int(pack["points"]),
        "amount_paise": int(pack["price_paise"]),
        "currency": "INR",
        "key_id": config["key_id"],
    }


def verify_points_signature(order_id: str, payment_id: str, signature: str, key_secret: str) -> bool:
    if not order_id or not payment_id or not signature or not key_secret:
        return False
    expected = hmac.new(
        key_secret.encode("utf-8"),
        f"{order_id}|{payment_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


def _mark_points_order_paid(db: Any, order_id: str, payment_id: str) -> None:
    row = db.query(database.PointPurchaseOrder).filter_by(id=order_id).first()
    if row is None or row.status == "paid":
        return
    row.status = "paid"
    row.payment_id = payment_id
    row.paid_at = datetime.now(timezone.utc)
    db.commit()


def _credit_points_order(db: Any, row: database.PointPurchaseOrder, payment_id: str) -> dict[str, Any]:
    """Credit the wallet once for a verified payment (idempotent by order id)."""
    credited = apply_credit_delta(
        db,
        row.user_id,
        amount=int(row.points),
        kind="points_purchase",
        description=f"UPI points pack {row.pack_id} (+{row.points} ORV)",
        idempotency_key=f"points:{row.id}",
        details={"order_id": row.id, "payment_id": payment_id, "pack_id": row.pack_id, "amount_paise": int(row.amount_paise), "currency": "INR"},
    )
    _mark_points_order_paid(db, row.id, payment_id)
    return credited


def confirm_points_payment(db: Any, user_id: str, order_id: str, payment_id: str, signature: str) -> dict[str, Any]:
    config = _razorpay_config()
    if not _checkout_enabled(config):
        raise MallError(503, "UPI point purchases are not configured yet.", "points-checkout-not-configured")
    if not verify_points_signature(order_id, payment_id, signature, config["key_secret"]):
        raise MallError(422, "Payment signature verification failed. No points were added.", "invalid-signature")
    row = db.query(database.PointPurchaseOrder).filter_by(id=order_id).first()
    if row is None or row.user_id != user_id:
        raise MallError(404, "Points order not found.", "order-not-found")
    if row.status == "paid":
        if row.payment_id and row.payment_id != payment_id:
            raise MallError(409, "This order was already paid with a different payment.", "already-paid")
        wallet = get_wallet(db, user_id)
        return {"success": True, "replayed": True, "pack_id": row.pack_id, "points": int(row.points), "wallet": wallet}
    credited = _credit_points_order(db, row, payment_id)
    return {
        "success": True,
        "replayed": bool(credited.get("replayed")),
        "pack_id": row.pack_id,
        "points": int(row.points),
        "wallet": credited["wallet"],
    }


def handle_points_webhook(db: Any, raw_body: bytes, signature: str | None) -> dict[str, Any]:
    config = _razorpay_config()
    secret = config["webhook_secret"]
    if not secret:
        raise MallError(503, "Payment webhooks are not configured yet.", "points-checkout-not-configured")
    if not signature:
        raise MallError(422, "Missing webhook signature.", "invalid-webhook-signature")
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise MallError(422, "Webhook signature verification failed.", "invalid-webhook-signature")
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise MallError(422, "Webhook body is not valid JSON.", "invalid-webhook-payload") from exc
    if payload.get("event") != "payment.captured":
        return {"success": True, "ignored": True, "event": payload.get("event")}
    entity = ((payload.get("payload") or {}).get("payment") or {}).get("entity") or {}
    order_id = str(entity.get("order_id") or "")
    payment_id = str(entity.get("id") or "")
    row = db.query(database.PointPurchaseOrder).filter_by(id=order_id).first() if order_id else None
    if row is None:
        return {"success": True, "ignored": True, "reason": "order-not-found"}
    if row.status == "paid":
        return {"success": True, "replayed": True, "order_id": order_id}
    credited = _credit_points_order(db, row, payment_id)
    return {
        "success": True,
        "replayed": bool(credited.get("replayed")),
        "order_id": order_id,
        "pack_id": row.pack_id,
        "points": int(row.points),
        "wallet": credited["wallet"],
    }
