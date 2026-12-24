"""VELARIS authored jewellery catalogue (Priority 3).

The catalogue's single source of truth is the authored mall catalogue
(``shared/mall_products.json``) filtered to jewellery / ``velaris``
destination rows — the same rows the wallet, ledger and wardrobe projection
already use. This module adds what a real catalogue needs on top of it:

- authored product metadata (slot, metal, gemstone, carat, shape, collection),
- per-user availability (remaining stock) and ownership quantities,
- purchase through the server-authoritative, idempotent mall wallet
  (price/store are derived from the catalogue row, never from the client),
- ownership resolution for outfit writes, so a catalogue piece can only be
  worn on the shared avatar by the user who owns it.

VELARIS *trends* (``GET /api/jewellery/designs``) remain inspiration content
and are deliberately not part of this catalogue: trends carry no price,
stock or ownership and must never be sold or worn as products.
"""

from __future__ import annotations

from typing import Any

from . import mall
from .services import inventory_service

JEWELLERY_SLOTS = ("necklace", "ring", "earrings", "bracelet", "watch")


def is_catalogue_piece(product: dict[str, Any] | None) -> bool:
    return bool(product) and (
        str(product.get("category") or "") == "jewellery"
        or str(product.get("destination") or "") == "velaris"
    )


def catalogue_products() -> list[dict[str, Any]]:
    """Every authored VELARIS piece, sorted by slot then price."""
    rows = [dict(p) for p in mall.PRODUCTS.values() if is_catalogue_piece(p)]
    rows.sort(key=lambda p: (str(p.get("slot") or p.get("subcategory") or ""), int(p.get("price") or 0)))
    return rows


def _slot_of(product: dict[str, Any]) -> str:
    slot = str(product.get("slot") or product.get("subcategory") or "").strip().lower()
    if slot == "pendant":
        slot = "necklace"
    return slot if slot in JEWELLERY_SLOTS else "necklace"


def catalogue_payload(db: Any, user_id: str, slot: str | None = None, query: str | None = None) -> dict[str, Any]:
    wallet = mall.get_wallet(db, user_id)
    state = mall.sanitise_wallet(wallet["credits"], wallet["stock"], wallet["owned"])
    needle = (query or "").strip().lower()
    rows: list[dict[str, Any]] = []
    for product in catalogue_products():
        piece_slot = _slot_of(product)
        if slot and piece_slot != slot.strip().lower():
            continue
        if needle and needle not in f"{product.get('name','')} {product.get('metal','')} {product.get('gemstone','')}".lower():
            continue
        owned_qty = int(state["owned"].get(product["id"], 0))
        rows.append({
            **product,
            "slot": piece_slot,
            "owned_qty": owned_qty,
            "owned": owned_qty > 0,
            "available_stock": int(state["stock"].get(product["id"], 0)),
            "currency": "ORV",
        })
    return {
        "success": True,
        "source": "velaris-authored-catalogue",
        "currency": "ORV",
        "credits": int(state["credits"]),
        "count": len(rows),
        "pieces": rows,
        "note": "Authored VELARIS pieces with prices and stock. Trends are inspiration only and are not sold here.",
    }


def purchase_piece(db: Any, user_id: str, product_id: str, idempotency_key: str | None) -> dict[str, Any]:
    """Buy one catalogue piece through the idempotent wallet checkout.

    The store and price come from the catalogue row server-side; replays with
    the same idempotency key return the original order and charge nothing.
    """
    key = str(idempotency_key or "").strip()
    if not key:
        raise mall.MallError(422, "An Idempotency-Key is required to buy a VELARIS piece.", "invalid-idempotency-key")
    product = mall.PRODUCTS.get(str(product_id or "").strip())
    if product is None or not is_catalogue_piece(product):
        raise mall.MallError(422, "That piece is not in the VELARIS catalogue. Nothing was charged.", "unknown-product")
    result = mall.purchase(
        db, user_id, str(product["storeId"]),
        [{"product_id": product["id"], "qty": 1}],
        idempotency_key=key,
    )
    return {
        **result,
        "product_id": product["id"],
        "piece": {**product, "slot": _slot_of(product)},
        "wardrobe_source": "velaris-catalogue",
    }


def owned_product_ids(db: Any, user_id: str) -> set[str]:
    # Unified inventory is authoritative; union the wallet so a purchase made
    # by an older process after startup is never hidden before the next mirror.
    owned: set[str] = set()
    for row in inventory_service.list_owned_rows(db, user_id):
        item_id = str(row.item_id or "")
        if item_id.startswith("mall:") and int(row.quantity or 0) > 0:
            owned.add(item_id[len("mall:"):])
    wallet = mall.get_wallet(db, user_id)
    wallet_owned = wallet.get("owned", {}) if isinstance(wallet, dict) else {}
    owned.update(pid for pid, qty in wallet_owned.items() if isinstance(qty, int) and qty > 0)
    return owned


def catalogue_id_for_outfit_item(item_id: Any, metadata: Any) -> str | None:
    """Resolve an equipped item to a catalogue product id when it references one.

    Only explicit references count: the ``mall:<id>`` wardrobe projection id,
    an exact catalogue product id, or ``product_id``/``mall_product_id`` in
    metadata. Custom/starter/WYA ids resolve to None and are not gated here.
    """
    meta = metadata if isinstance(metadata, dict) else {}
    for candidate in (meta.get("mall_product_id"), meta.get("product_id")):
        pid = str(candidate or "").strip()
        if pid and pid in mall.PRODUCTS and is_catalogue_piece(mall.PRODUCTS[pid]):
            return pid
    raw = str(item_id or "").strip()
    if raw.startswith("mall:"):
        pid = raw[len("mall:"):]
        if pid in mall.PRODUCTS and is_catalogue_piece(mall.PRODUCTS[pid]):
            return pid
    if raw in mall.PRODUCTS and is_catalogue_piece(mall.PRODUCTS[raw]):
        return raw
    return None


def assert_catalogue_ownership(db: Any, user_id: str, items: Any) -> None:
    """Refuse (409) an outfit that wears a catalogue piece the user does not own."""
    referenced = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        pid = catalogue_id_for_outfit_item(item.get("item_id"), item.get("metadata"))
        if pid:
            referenced.append((pid, str(item.get("name") or mall.PRODUCTS[pid]["name"])))
    if not referenced:
        return
    owned = owned_product_ids(db, user_id)
    for pid, name in referenced:
        if pid not in owned:
            raise mall.MallError(
                409,
                f"{name} is a VELARIS catalogue piece you do not own yet. Buy it in the atelier to wear it.",
                "catalogue-piece-not-owned",
            )
