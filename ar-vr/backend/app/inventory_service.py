"""Unified inventory service — the one durable ownership record.

Incremental migration strategy
------------------------------
The legacy systems already own real data:

- ``mall_wallets.owned`` is the authoritative mall/VELARIS ownership map;
- ``thrift_purchases`` indexes thrifted pieces;
- WYA owns its own wardrobe rows.

This service introduces ``owned_items`` as the canonical record **without**
removing any of those paths. Purchases write through a compatibility adapter
so both the new record and the legacy record stay correct. Reads that still
use the legacy path keep working until a path has been validated and the old
path is removed in a later step.

Nothing here commits on behalf of a caller that is already inside a
transaction; ``commit=True`` is only for standalone/backfill use.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable, Optional

from sqlalchemy.exc import IntegrityError

from . import database

VALID_KINDS = ("garment", "jewellery", "accessory", "decoration", "item")
VALID_SOURCES = ("mall", "velaris", "thrift", "reward", "creator", "craft", "gift", "legacy")

_ITEM_KIND_BY_CATEGORY = {
    "clothing": "garment",
    "footwear": "garment",
    "jewellery": "jewellery",
    "jewelry": "jewellery",
    "accessories": "accessory",
    "decoration": "decoration",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _clean(value: Any, max_len: int = 255) -> str:
    text = str(value or "").strip()
    return text[:max_len]


def _coerce_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _coerce_kind(kind: Any, source: str, product: Optional[dict[str, Any]] = None) -> str:
    candidate = _clean(kind, 32).lower()
    if candidate in VALID_KINDS:
        return candidate
    if product:
        category = _clean(product.get("category"), 32).lower()
        if category in _ITEM_KIND_BY_CATEGORY:
            return _ITEM_KIND_BY_CATEGORY[category]
        if product.get("destination") == "velaris" or product.get("slot"):
            return "jewellery"
    if source in ("velaris",):
        return "jewellery"
    return "item"


def _coerce_source(source: Any) -> str:
    candidate = _clean(source, 32).lower()
    return candidate if candidate in VALID_SOURCES else "legacy"


def _payload(row: database.OwnedItems) -> dict[str, Any]:
    return {
        "id": row.id,
        "item_id": row.item_id,
        "kind": row.kind,
        "source": row.source,
        "name": row.name,
        "quantity": int(row.quantity or 0),
        "appearance": _coerce_dict(row.appearance),
        "details": _coerce_dict(row.details),
        "transaction_id": row.transaction_id,
        "acquired_at": row.acquired_at.isoformat() if row.acquired_at else None,
    }


def find_by_transaction(db: Any, user_id: str, transaction_id: str, item_id: str) -> Optional[database.OwnedItems]:
    if not transaction_id:
        return None
    return (
        db.query(database.OwnedItems)
        .filter_by(user_id=user_id, transaction_id=transaction_id, item_id=item_id)
        .first()
    )


def grant(
    db: Any,
    user_id: str,
    *,
    item_id: str,
    source: str,
    kind: Optional[str] = None,
    name: str = "",
    quantity: int = 1,
    appearance: Optional[dict[str, Any]] = None,
    details: Optional[dict[str, Any]] = None,
    transaction_id: str = "",
    product: Optional[dict[str, Any]] = None,
    commit: bool = False,
) -> database.OwnedItems:
    """Record one owned item, idempotent by ``transaction_id`` + ``item_id``.

    When the same transaction is replayed, the existing row is returned
    unchanged (no double-count). Callers inside a transaction should leave
    ``commit=False``; the caller owns the commit boundary.
    """
    cleaned_item = _clean(item_id)
    if not cleaned_item:
        raise ValueError("item_id is required")
    transaction = _clean(transaction_id)
    source_value = _coerce_source(source)
    quantity_value = max(1, min(int(quantity or 1), 999))

    existing = find_by_transaction(db, user_id, transaction, cleaned_item) if transaction else None
    if existing is not None:
        return existing

    row = database.OwnedItems(
        user_id=user_id,
        item_id=cleaned_item,
        kind=_coerce_kind(kind, source_value, product),
        source=source_value,
        name=_clean(name),
        quantity=quantity_value,
        appearance=_coerce_dict(appearance),
        details=_coerce_dict(details),
        transaction_id=transaction,
        acquired_at=_now(),
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        if transaction:
            existing = find_by_transaction(db, user_id, transaction, cleaned_item)
            if existing is not None:
                return existing
        raise
    if commit:
        db.commit()
    return row


def grant_many(
    db: Any,
    user_id: str,
    items: Iterable[dict[str, Any]],
    *,
    commit: bool = False,
) -> list[database.OwnedItems]:
    rows = [grant(db, user_id, commit=False, **item) for item in items]
    if commit:
        db.commit()
    return rows


def item_from_mall_product(product: dict[str, Any], *, quantity: int = 1) -> dict[str, Any]:
    """Build a ``grant`` payload from a mall/VELARIS catalogue product."""
    product_id = _clean(product.get("id"))
    return {
        "item_id": f"mall:{product_id}",
        "source": "velaris" if (product.get("destination") == "velaris" or product.get("slot")) else "mall",
        "kind": _coerce_kind(None, "mall", product),
        "name": _clean(product.get("name")),
        "quantity": max(1, min(int(quantity or 1), 999)),
        "product": product,
        "appearance": {
            "image_url": product.get("image"),
            "colors": list(product.get("colors") or []),
            "sizes": list(product.get("sizes") or []),
            "preview_type": product.get("previewType"),
            "slot": product.get("slot"),
            "metal": product.get("metal"),
            "gemstone": product.get("gemstone"),
            "carat": product.get("carat"),
            "shape": product.get("shape"),
            "collection": product.get("collection"),
        },
        "details": {
            "mall_product_id": product_id,
            "store_id": product.get("storeId"),
            "category": product.get("category"),
            "subcategory": product.get("subcategory"),
            "destination": product.get("destination"),
            "price": product.get("price"),
            "description": product.get("description"),
        },
    }


def record_mall_purchase(
    db: Any,
    user_id: str,
    order_id: str,
    lines: Iterable[tuple[dict[str, Any], int]],
) -> list[database.OwnedItems]:
    """Compatibility adapter: mirror a committed mall/VELARIS order into owned items.

    Called inside the mall purchase transaction; does not commit.
    """
    rows: list[database.OwnedItems] = []
    for product, qty in lines:
        product_id = _clean(product.get("id"))
        payload = item_from_mall_product(product, quantity=qty)
        payload["transaction_id"] = f"mall:{order_id}:{product_id}"
        rows.append(grant(db, user_id, commit=False, **payload))
    return rows


def list_owned(db: Any, user_id: str, kind: Optional[str] = None) -> list[dict[str, Any]]:
    query = db.query(database.OwnedItems).filter_by(user_id=user_id)
    if kind:
        query = query.filter_by(kind=_clean(kind, 32).lower())
    rows = query.order_by(database.OwnedItems.acquired_at.asc(), database.OwnedItems.id.asc()).all()
    return [_payload(row) for row in rows]


def list_owned_rows(db: Any, user_id: str, kind: Optional[str] = None) -> list[database.OwnedItems]:
    query = db.query(database.OwnedItems).filter_by(user_id=user_id)
    if kind:
        query = query.filter_by(kind=_clean(kind, 32).lower())
    return query.order_by(database.OwnedItems.acquired_at.asc(), database.OwnedItems.id.asc()).all()


def mall_wardrobe_projection(db: Any, user_id: str) -> list[dict[str, Any]]:
    """Project owned mall/VELARIS rows into the legacy wardrobe item shape.

    This is the read adapter used while the wardrobe path migrates. It mirrors
    ``main._mall_owned_wardrobe_items`` so both can be compared during the
    validation step.
    """
    items: list[dict[str, Any]] = []
    for row in list_owned_rows(db, user_id):
        if row.source not in ("mall", "velaris"):
            continue
        appearance = _coerce_dict(row.appearance)
        details = _coerce_dict(row.details)
        if row.kind not in ("garment", "jewellery", "accessory"):
            continue
        items.append({
            "item_id": row.item_id,
            "name": row.name,
            "category": details.get("subcategory") or details.get("category") or "clothing",
            "color": (appearance.get("colors") or [None])[0],
            "fabric": "Mall purchase",
            "brand": str(details.get("store_id") or "").replace("mall-", "").replace("-", " ").title(),
            "image_url": appearance.get("image_url"),
            "source": "mall_purchase" if row.source == "mall" else "velaris_purchase",
            "mall_product_id": details.get("mall_product_id"),
            "owned_qty": int(row.quantity or 0),
            "destination": details.get("destination"),
            "preview_type": appearance.get("preview_type"),
            "price": details.get("price"),
            "description": details.get("description"),
            "slot": appearance.get("slot"),
            "metal": appearance.get("metal"),
            "gemstone": appearance.get("gemstone"),
            "carat": appearance.get("carat"),
            "shape": appearance.get("shape"),
            "collection": appearance.get("collection"),
        })
    return items


def backfill_unified_inventory() -> int:
    """Idempotently copy legacy mall ownership into ``owned_items``.

    Safe to run on every startup: each legacy row maps to a deterministic
    ``legacy-mall`` transaction id, so re-runs do not duplicate anything.
    Returns the number of rows created.
    """
    from . import mall  # local import avoids an import cycle

    session = database.SessionLocal()
    created = 0
    try:
        wallets = session.query(database.MallWallets).all()
        for wallet in wallets:
            owned = wallet.owned if isinstance(wallet.owned, dict) else {}
            for product_id, qty in owned.items():
                product = mall.PRODUCTS.get(str(product_id))
                if product is None or not isinstance(qty, int) or qty < 1:
                    continue
                transaction = f"legacy-mall:{wallet.user_id}:{product_id}:v1"
                existing = find_by_transaction(session, wallet.user_id, transaction, f"mall:{product_id}")
                if existing is not None:
                    continue
                payload = item_from_mall_product(product, quantity=qty)
                payload["transaction_id"] = transaction
                grant(session, wallet.user_id, commit=False, **payload)
                created += 1
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    return created
