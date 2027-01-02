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

import hashlib
import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError

from . import database
from .services import inventory_service

INITIAL_CREDITS = 300
MAX_CREDITS = 1_000_000
MAX_LINES = 20
MAX_QTY = 99
MAX_IDEMPOTENCY_KEY = 128

# Economic tracking constants
ECONOMY_LOG_GRANT = "economy:grant"
ECONOMY_LOG_DESTROY = "economy:destroy"
ECONOMY_LOG_TRADE = "economy:trade"
ECONOMY_LOG_MARKET = "economy:market"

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
        # Authored VELARIS jewellery metadata (Priority 3): preserved only when
        # well-typed, so older catalogue rows stay valid without these fields.
        for key in ("slot", "metal", "gemstone", "shape", "collection"):
            value = row.get(key)
            if isinstance(value, str) and value.strip() and len(value) <= 80:
                product[key] = value.strip()
        carat = row.get("carat")
        if isinstance(carat, (int, float)) and not isinstance(carat, bool) and 0 <= float(carat) <= 20:
            product["carat"] = float(carat)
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


def record_economic_event(
    db: Any,
    user_id: str,
    *,
    event_type: str,
    amount: int | None = None,
    item_id: str | None = None,
    description: str = "",
    details: dict[str, Any] | None = None,
    dedupe_key: str | None = None,
) -> database.EconomicEvent:
    """Record an economic event in the authoritative ledger.

    This is the single source of truth for all economy-wide tracking:
    currency creation/destruction, item supply/demand, trading volume,
    market prices, and reward distribution.

    Events are idempotent by user_id + event_type + dedupe key, so
    replays do not create duplicate entries. Callers that have a natural
    idempotency token (order id, transfer key, trade id) pass it as
    ``dedupe_key``; otherwise a hash of the event details keeps distinct
    same-amount events from collapsing into one row.
    """
    token = str(dedupe_key or "").strip()
    if token:
        key = token[:160]
    else:
        detail_token = json.dumps(details or {}, sort_keys=True, default=str)
        digest = hashlib.sha256(detail_token.encode("utf-8")).hexdigest()[:12]
        key = f"{user_id}:{event_type}:{amount or 0}:{item_id or ''}:{digest}"
    existing = db.query(database.EconomicEvent).filter_by(
        user_id=user_id, event_type=event_type, dedupe_key=key
    ).first()
    if existing is not None:
        return existing

    row = database.EconomicEvent(
        user_id=user_id,
        event_type=event_type,
        amount=amount or 0,
        item_id=item_id or "",
        description=description[:255] if description else "",
        details=details or {},
        dedupe_key=key,
    )
    db.add(row)
    db.flush()
    return row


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


def adjust_credits(db: Any, row: database.MallWallets, delta: int) -> int | None:
    """Add ``delta`` to a wallet in SQL and return the new balance.

    The database does the arithmetic, so a balance loaded earlier in this
    session can never overwrite a concurrent spend or reward. Returns ``None``,
    changing nothing, if the wallet would go negative. Does not commit.
    """
    db.flush()
    wallets = database.MallWallets
    matched = (
        db.query(wallets)
        .filter(wallets.id == row.id, wallets.credits + delta >= 0)
        .update(
            {wallets.credits: wallets.credits + delta, wallets.version: wallets.version + 1},
            synchronize_session=False,
        )
    )
    db.refresh(row)
    return int(row.credits) if matched else None


def _locked_wallet(db: Any, user_id: str) -> database.MallWallets:
    # Flush first: populate_existing would otherwise discard pending changes.
    db.flush()
    row = (
        db.query(database.MallWallets)
        .filter_by(user_id=user_id)
        .populate_existing()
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

    # Record economic event in the authoritative ledger
    record_economic_event(
        db, user_id,
        event_type=ECONOMY_LOG_GRANT,
        amount=-total,
        item_id=f"mall:{store_id}",
        description=f"Purchase at {store_id} — {total} credits debited",
        details={"store_id": store_id, "items": [{"product_id": pid, "qty": q} for pid, q in requested.items()], "total": total},
        dedupe_key=order_id,
    )

    row.credits = new_balance
    row.stock = stock
    row.owned = owned
    row.version = (row.version or 0) + 1

    # Compatibility adapter: mirror the order into the unified owned-item
    # record in the same transaction. The legacy wallet ``owned`` map remains
    # authoritative until this path is validated, then removed.
    inventory_service.record_mall_purchase(
        db,
        user_id,
        order_id,
        [(PRODUCTS[product_id], qty) for product_id, qty in requested.items()],
    )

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


def _apply_credit_delta_once(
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
    get_wallet(db, user_id)
    row = _locked_wallet(db, user_id)
    if key is not None:
        existing = _find_existing_transaction(db, user_id, key)
        if existing is not None:
            return {"success": True, "replayed": True, "transaction_id": existing.id, "wallet": _row_payload(row)}
    state = sanitise_wallet(row.credits, row.stock, row.owned)
    new_balance = int(state["credits"]) + int(amount)
    if new_balance < 0:
        raise MallError(409, "Insufficient Orvyne credits.", "insufficient-credits")
    if new_balance > MAX_CREDITS:
        raise MallError(409, "Credit balance limit exceeded.", "credit-limit")
    row.credits = new_balance
    row.version = int(row.version or 0) + 1
    tx = _ledger_row(row, kind=kind, amount=amount, balance_after=new_balance, description=description[:255], idempotency_key=key, details=details or {})
    db.add(tx)
    record_economic_event(
        db, user_id,
        event_type=ECONOMY_LOG_GRANT if amount > 0 else ECONOMY_LOG_DESTROY,
        amount=amount,
        description=description[:255],
        details=details or {},
        dedupe_key=key,
    )
    db.flush()
    return {"success": True, "replayed": False, "transaction_id": tx.id, "wallet": _row_payload(row)}


def apply_credit_delta(
    db: Any,
    user_id: str,
    *,
    amount: int,
    kind: str,
    description: str,
    idempotency_key: str | None = None,
    details: dict[str, Any] | None = None,
    commit: bool = True,
) -> dict[str, Any]:
    key = _normalise_key(idempotency_key)
    with _PURCHASE_LOCK:
        get_wallet(db, user_id)
        if commit:
            _begin_write_transaction(db)
        try:
            result = _apply_credit_delta_once(
                db, user_id, amount=amount, kind=kind, description=description,
                idempotency_key=key, details=details,
            )
            if result.get("replayed"):
                if commit:
                    db.rollback()
                return result
            if commit:
                db.commit()
            return result
        except MallError:
            if commit:
                db.rollback()
            raise
        except IntegrityError:
            if commit:
                db.rollback()
            if key is not None:
                existing = _find_existing_transaction(db, user_id, key)
                if existing is not None:
                    fresh = db.query(database.MallWallets).filter_by(user_id=user_id).one()
                    return {"success": True, "replayed": True, "transaction_id": existing.id, "wallet": _row_payload(fresh)}
            raise
        except Exception:
            if commit:
                db.rollback()
            raise


def _locked_wallet_in_order(db: Any, first_id: str, second_id: str) -> tuple[database.MallWallets, database.MallWallets]:
    # Lock wallets in stable order to reduce deadlock risk; SQLite serializes anyway.
    ordered = sorted({first_id, second_id})
    rows = {uid: _locked_wallet(db, uid) for uid in ordered}
    return rows[first_id], rows[second_id]


def _transfer_credits_once(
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
    get_wallet(db, sender_id)
    get_wallet(db, receiver_id)
    if key is not None:
        existing = _find_existing_transaction(db, sender_id, key)
        if existing is not None:
            sender, receiver = _locked_wallet_in_order(db, sender_id, receiver_id)
            return {"success": True, "replayed": True, "sender_wallet": _row_payload(sender), "receiver_wallet": _row_payload(receiver), "transaction_id": existing.id}
    sender, receiver = _locked_wallet_in_order(db, sender_id, receiver_id)
    sender_state = sanitise_wallet(sender.credits, sender.stock, sender.owned)
    receiver_state = sanitise_wallet(receiver.credits, receiver.stock, receiver.owned)
    if sender_state["credits"] < amount:
        raise MallError(409, "Insufficient Orvyne credits.", "insufficient-credits")
    new_sender = sender_state["credits"] - amount
    new_receiver = receiver_state["credits"] + amount
    if new_receiver > MAX_CREDITS:
        raise MallError(409, "Recipient credit balance limit exceeded.", "credit-limit")
    sender.credits = new_sender
    receiver.credits = new_receiver
    sender.version = int(sender.version or 0) + 1
    receiver.version = int(receiver.version or 0) + 1
    db.add(_ledger_row(sender, kind=kind, amount=-amount, balance_after=new_sender, description=description[:255], idempotency_key=key, details={**(details or {}), "counterparty": receiver_id, "direction": "out"}))
    db.add(_ledger_row(receiver, kind=kind, amount=amount, balance_after=new_receiver, description=description[:255], idempotency_key=(f"{key}:recv" if key else None), details={**(details or {}), "counterparty": sender_id, "direction": "in"}))
    record_economic_event(
        db, user_id=sender_id,
        event_type=ECONOMY_LOG_DESTROY,
        amount=-amount,
        description=f"Credits destroyed — transfer to {receiver_id}",
        details={"counterparty": receiver_id, "direction": "out", "amount": amount},
        dedupe_key=key,
    )
    record_economic_event(
        db, user_id=receiver_id,
        event_type=ECONOMY_LOG_GRANT,
        amount=amount,
        description=f"Credits received — transfer from {sender_id}",
        details={"counterparty": sender_id, "direction": "in", "amount": amount},
        dedupe_key=f"{key}:recv" if key else None,
    )
    db.flush()
    sender_tx = _find_existing_transaction(db, sender_id, key) if key else None
    return {"success": True, "replayed": False, "sender_wallet": _row_payload(sender), "receiver_wallet": _row_payload(receiver), "transaction_id": getattr(sender_tx, "id", None)}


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
    commit: bool = True,
) -> dict[str, Any]:
    """Transfer credits atomically. When commit=False, caller owns the transaction."""
    key = _normalise_key(idempotency_key)
    with _PURCHASE_LOCK:
        if commit:
            _begin_write_transaction(db)
        try:
            result = _transfer_credits_once(
                db, sender_id=sender_id, receiver_id=receiver_id, amount=amount,
                kind=kind, description=description, idempotency_key=key, details=details,
            )
            if result.get("replayed"):
                if commit:
                    db.rollback()
                return result
            if commit:
                db.commit()
            return result
        except MallError:
            if commit:
                db.rollback()
            raise
        except IntegrityError:
            if commit:
                db.rollback()
            if key is not None:
                existing = _find_existing_transaction(db, sender_id, key)
                if existing is not None:
                    fresh_s = db.query(database.MallWallets).filter_by(user_id=sender_id).one()
                    fresh_r = db.query(database.MallWallets).filter_by(user_id=receiver_id).one()
                    return {"success": True, "replayed": True, "sender_wallet": _row_payload(fresh_s), "receiver_wallet": _row_payload(fresh_r), "transaction_id": existing.id}
            raise
        except Exception:
            if commit:
                db.rollback()
            raise


def refund_credits(
    db: Any,
    user_id: str,
    amount: int,
    reason: str,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Refund credits to a user (atomic, idempotent, ledgered).

    Mirrors the atomic debit-credit pattern of a purchase, but in reverse.
    The idempotency key prevents duplicate refunds.
    """
    key = _normalise_key(idempotency_key)
    if amount < 1 or amount > 100000:
        raise MallError(422, "Amount must be between 1 and 100000.", "invalid-amount")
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
        if new_balance > MAX_CREDITS:
            db.rollback()
            raise MallError(409, "Credit balance limit exceeded after refund.", "credit-limit")
        row.credits = new_balance
        row.version = int(row.version or 0) + 1
        desc = f"Refund — {reason}" if reason else "Refund"
        tx = _ledger_row(row, kind="refund", amount=amount, balance_after=new_balance, description=desc, idempotency_key=key, details={"reason": reason})
        db.add(tx)
        # Record economic event in same transaction (idempotent by dedupe key).
        record_economic_event(
            db, user_id,
            event_type=ECONOMY_LOG_GRANT,
            amount=amount,
            description=f"Refund — {reason}",
            details={"reason": reason, "amount": amount},
            dedupe_key=key,
        )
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


def transfer_owned_item(
    db: Any,
    *,
    sender_id: str,
    receiver_id: str,
    product_id: str,
    qty: int = 1,
    inventory_transaction_id: str | None = None,
    inventory_source: str = "gift",
) -> dict[str, Any]:
    if qty < 1 or qty > 99:
        raise MallError(422, "Quantity must be between 1 and 99.", "invalid-qty")
    if sender_id == receiver_id:
        raise MallError(422, "Cannot transfer an item to yourself.", "self-transfer")
    product = PRODUCTS.get(product_id)
    if product is None:
        raise MallError(422, "Unknown product.", "unknown-product")
    with _PURCHASE_LOCK:
        get_wallet(db, sender_id)
        get_wallet(db, receiver_id)
        _begin_write_transaction(db)
        sender, receiver = _locked_wallet_in_order(db, sender_id, receiver_id)
        # Replay guard: a retried gift (same inventory transaction) must not
        # move a second copy — the unified receiver row is the receipt.
        txn = str(inventory_transaction_id or "").strip()
        if txn and inventory_service.find_by_transaction(db, receiver_id, txn, f"mall:{product_id}") is not None:
            db.rollback()
            fresh_s = db.query(database.MallWallets).filter_by(user_id=sender_id).one()
            fresh_r = db.query(database.MallWallets).filter_by(user_id=receiver_id).one()
            return {"success": True, "replayed": True, "sender_wallet": _row_payload(fresh_s), "receiver_wallet": _row_payload(fresh_r)}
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
        try:
            inventory_service.transfer_mall_item(
                db, sender_id, receiver_id, product, qty,
                transaction_id=inventory_transaction_id or f"transfer:{uuid.uuid4().hex}",
                source=inventory_source,
                details={"sender_id": sender_id, "receiver_id": receiver_id},
                sender_available=have,
            )
        except MallError:
            db.rollback()
            raise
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
        expires_at = getattr(peek, "expires_at", None)
        if expires_at is not None:
            now = datetime.now(timezone.utc)
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if expires_at < now:
                peek.status = "expired"
                db.commit()
                raise MallError(409, "This trade offer has expired.", "trade-expired")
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
        sender, receiver = _locked_wallet_in_order(db, sender_id, receiver_id)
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

        def _move_items(
            owner: dict[str, int],
            counterpart: dict[str, int],
            items: Any,
            *,
            from_user: str,
            to_user: str,
            label: str,
        ) -> None:
            for index, raw in enumerate(items or []):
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
                available = int(owner.get(pid, 0))
                owner[pid] = available - qty
                if owner[pid] <= 0:
                    owner.pop(pid, None)
                counterpart[pid] = int(counterpart.get(pid, 0)) + qty
                inventory_service.transfer_mall_item(
                    db, from_user, to_user, product, qty,
                    transaction_id=f"trade:{trade_id}:{label}:{index}:{pid}",
                    source="trade",
                    details={"trade_id": trade_id, "sender_id": from_user, "receiver_id": to_user},
                    sender_available=available,
                )

        try:
            _move_items(sowned, rowned, trade.offer_items, from_user=sender_id, to_user=receiver_id, label="offer")
            _move_items(rowned, sowned, trade.request_items, from_user=receiver_id, to_user=sender_id, label="request")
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
                # Economic event tracking for trade (same transaction).
        record_economic_event(
            db, user_id=sender_id,
            event_type=ECONOMY_LOG_TRADE,
            amount=-(offer_credits or 0) - (request_credits or 0),
            description=f"Trade {trade_id} completed",
            details={"trade_id": trade_id, "counterparty": receiver_id, "offer_credits": offer_credits, "request_credits": request_credits},
            dedupe_key=f"trade:{trade_id}:sender",
        )
        db.flush()
        db.commit()
        return {
            "trade_id": trade_id,
            "status": "accepted",
            "sender_wallet": _row_payload(sender),
            "receiver_wallet": _row_payload(receiver),
        }

