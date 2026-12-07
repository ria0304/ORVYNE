"""Server-authoritative Orvyne-credit wallet and goods checkout.

Credits are an in-world currency, not money. The frontend keeps the shopping
cart locally; this service validates and commits completed purchases so the
balance, mall stock and owned items survive reloads and sync across devices.

The product catalogue lives in ``shared/mall_products.json`` and is imported by
both the gateway and the frontend, so there is one source of prices and stock.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from . import database

INITIAL_CREDITS = 500
MAX_CREDITS = 1_000_000
MAX_LINES = 20
MAX_QTY = 99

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


def _wallet_payload(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "credits": state["credits"],
        "stock": state["stock"],
        "owned": state["owned"],
    }


def _fresh_row(user_id: str) -> database.MallWallets:
    return database.MallWallets(
        user_id=user_id,
        credits=INITIAL_CREDITS,
        stock=dict(INITIAL_STOCK),
        owned={},
    )


def get_wallet(db: Any, user_id: str) -> dict[str, Any]:
    """Return a sanitised wallet, creating the initial one on first access."""
    row = db.query(database.MallWallets).filter_by(user_id=user_id).first()
    if row is None:
        row = _fresh_row(user_id)
        db.add(row)
        db.commit()
    return sanitise_wallet(row.credits, row.stock, row.owned)


def purchase(db: Any, user_id: str, store_id: str, items: Any) -> dict[str, Any]:
    """Validate and commit an all-or-nothing purchase for one signed-in user."""
    if not isinstance(store_id, str) or not store_id.strip():
        raise MallError(422, "A shop is required.", "unknown-product")
    if not isinstance(items, list) or not items:
        raise MallError(422, "Your cart is empty.", "empty")

    with _PURCHASE_LOCK:
        state = get_wallet(db, user_id)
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

        row = db.query(database.MallWallets).filter_by(user_id=user_id).first()
        if row is None:
            raise MallError(500, "Wallet could not be loaded.", "unknown-product")
        row.credits = state["credits"] - total
        row.stock = stock
        row.owned = owned
        db.commit()
        return {
            "success": True,
            "total": total,
            "wallet": _wallet_payload({"credits": row.credits, "stock": stock, "owned": owned}),
            "purchased": [
                {"product_id": product_id, "qty": qty}
                for product_id, qty in requested.items()
            ],
        }
