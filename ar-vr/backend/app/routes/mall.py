"""Server-authoritative mall wallet endpoints extracted from main.py."""
from __future__ import annotations

import logging
from typing import Any, Dict

from fastapi import APIRouter, Depends, Header, HTTPException, Query

from ...app import database, mall
from ..services import inventory_service
from ..auth import get_current_user
from ..gateway_helpers import _raise_mall_error
from .wardrobe import _wya_call
from ..schemas import MallPurchaseBody
from ..services.wya_service import get_wya_service

router = APIRouter()

logger = logging.getLogger(__name__)

# ── Server-authoritative mall wallet ──────────────────────────────────────────


@router.get(
    "/api/mall/wallet",
    tags=["mall"],
    summary="Get the signed-in user's Orvyne-credit wallet and mall stock",
)
def mall_wallet_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"success": True, "wallet": mall.get_wallet(db, auth_user_id)}
    finally:
        db.close()


@router.get(
    "/api/mall/transactions",
    tags=["mall"],
    summary="List the signed-in user's mall credit ledger",
)
def mall_transactions(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return mall.list_transactions(db, auth_user_id, limit=limit, offset=offset)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to load mall transactions: {str(e)[:100]}") from e
    finally:
        db.close()


@router.get(
    "/api/mall/purchases",
    tags=["mall"],
    summary="List the signed-in user's completed mall purchases",
)
def mall_purchases(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return mall.list_purchases(db, auth_user_id, limit=limit, offset=offset)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to load mall purchases: {str(e)[:100]}") from e
    finally:
        db.close()


@router.get(
    "/api/mall/catalog",
    tags=["mall"],
    summary="Browse the authored mall catalogue without buying",
)
def mall_catalog(
    category: str | None = Query(default=None, max_length=40),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Public storefront rows (prices, stock, images) for the in-world shops.

    Auth is required so the catalogue is not an anonymous data scrape, but the
    response is the authored catalogue only; it carries no user state.
    """
    rows = []
    for product in mall.PRODUCTS.values():
        if category and str(product.get("category") or "") != category:
            continue
        rows.append(dict(product))
    rows.sort(key=lambda r: (str(r.get("storeId", "")), str(r.get("name", ""))))
    return {"success": True, "items": rows, "count": len(rows)}


@router.get(
    "/api/mall/owned",
    tags=["mall"],
    summary="List purchased mall products with catalogue details for the signed-in user",
)
def mall_owned(
    destination: str | None = Query(default=None, max_length=40),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        wallet = mall.get_wallet(db, auth_user_id)
        owned = wallet.get("owned", {}) if isinstance(wallet, dict) else {}
        items = []
        for product_id, qty in owned.items():
            product = mall.PRODUCTS.get(product_id)
            if not product or not isinstance(qty, int) or qty < 1:
                continue
            row = dict(product)
            row["owned_qty"] = qty
            if destination and str(row.get("destination") or "") != destination and str(row.get("category") or "") != destination:
                continue
            items.append(row)
        items.sort(key=lambda r: (str(r.get("storeId", "")), str(r.get("name", ""))))
        return {"success": True, "items": items, "count": len(items)}
    finally:
        db.close()


@router.post(
    "/api/mall/purchase",
    tags=["mall"],
    summary="Buy mall goods with Orvyne credits (all-or-nothing, idempotent)",
)
def mall_purchase(
    body: MallPurchaseBody,
    idempotency_header: str | None = Header(default=None, alias="Idempotency-Key"),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return mall.purchase(
            db,
            auth_user_id,
            body.store_id,
            [item.model_dump() for item in body.items],
            idempotency_key=body.idempotency_key or idempotency_header,
        )
    except mall.MallError as error:
        db.rollback()
        _raise_mall_error(error)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to purchase mall goods: {str(e)[:100]}") from e
    finally:
        db.close()


@router.post(
    "/api/mall/clothing/purchase",
    tags=["mall", "wardrobe"],
    summary="Buy one clothing item, add it to WYA, and charge exactly once",
)
async def mall_clothing_purchase(
    body: MallPurchaseBody,
    idempotency_header: str | None = Header(default=None, alias="Idempotency-Key"),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Mall checkout for one wearable item.

    WYA remains the wardrobe store. The item is added there first, then the
    authoritative wallet checkout runs with the same idempotency key. If the
    checkout fails, the new WYA item is removed again. Replays return the
    original WYA item and never recharge.
    """
    raw_key = body.idempotency_key or idempotency_header
    key = str(raw_key or "").strip()
    if not key:
        raise HTTPException(status_code=422, detail="An Idempotency-Key is required for clothing purchase.")
    if len(key) > mall.MAX_IDEMPOTENCY_KEY:
        raise HTTPException(status_code=422, detail="Idempotency key is too long.")
    if len(body.items) != 1 or body.items[0].qty != 1:
        raise HTTPException(status_code=422, detail="Buy one clothing item at a time.")

    product_id = body.items[0].product_id
    product = mall.PRODUCTS.get(product_id)
    if product is None:
        raise HTTPException(status_code=422, detail="That item is no longer sold here. Nothing was charged.")
    if product["storeId"] != body.store_id:
        raise HTTPException(status_code=422, detail="That item is not sold in this shop. Nothing was charged.")
    if product.get("category") not in ("clothing", "footwear", "accessories") and product.get("destination") not in ("tryon", "avatar"):
        raise HTTPException(status_code=422, detail="This item is not a wearable garment. Nothing was charged.")

    db = database.get_db_session()
    try:
        prior = db.query(database.MallWardrobePurchase).filter_by(
            user_id=auth_user_id, idempotency_key=key
        ).first()
        if prior is not None:
            wallet = mall.get_wallet(db, auth_user_id)
            return {
                "success": True,
                "replayed": True,
                "wardrobe_item_id": prior.wya_item_id,
                "wardrobe_source": "wya",
                "product_id": prior.product_id,
                "order_id": prior.order_id,
                "wallet": wallet,
            }

        wallet = mall.get_wallet(db, auth_user_id)
        wallet_state = mall.sanitise_wallet(wallet["credits"], wallet["stock"], wallet["owned"])
        if wallet_state["stock"].get(product_id, 0) < 1:
            raise HTTPException(status_code=409, detail=f"{product['name']} is out of stock. Nothing was charged.")
        if wallet_state["credits"] < product["price"]:
            raise HTTPException(status_code=409, detail="Not enough Orvyne credits. Nothing was charged.")

        first_color = (product.get("colors") or [""])[0]
        fields = {
            "name": product["name"],
            "category": product.get("subcategory") or product.get("category") or "clothing",
            "color": first_color,
            "fabric": "Mall purchase",
            "image_url": product.get("image") or None,
            "price": product["price"],
            "brand": str(product.get("storeId", "")).replace("mall-", "").replace("-", " ").title(),
            "sustainability_score": 0,
        }
        added = await _wya_call(
            auth_user_id,
            lambda token: get_wya_service().add_wardrobe_item(token, fields),
        )
        wardrobe_item_id = str(added["item_id"])

        try:
            result = mall.purchase(
                db,
                auth_user_id,
                body.store_id,
                [item.model_dump() for item in body.items],
                idempotency_key=key,
            )
        except mall.MallError as error:
            try:
                await _wya_call(
                    auth_user_id,
                    lambda token: get_wya_service().delete_wardrobe_item(token, wardrobe_item_id),
                )
            except Exception as rollback_error:
                logger.error("WYA rollback failed after checkout failure: %s", rollback_error, exc_info=True)
                raise HTTPException(
                    status_code=502,
                    detail="Checkout failed after the item was added to WYA, and the item could not be removed. No credits were charged.",
                ) from error
            db.rollback()
            _raise_mall_error(error)
        except Exception:
            try:
                await _wya_call(
                    auth_user_id,
                    lambda token: get_wya_service().delete_wardrobe_item(token, wardrobe_item_id),
                )
            except Exception as rollback_error:
                logger.error("WYA rollback failed after checkout error: %s", rollback_error, exc_info=True)
            db.rollback()
            raise

        # Mirror the WYA garment id into the unified inventory in the same
        # commit as the wardrobe link. The wallet purchase already wrote the
        # authoritative mall:{product} row, so a mirror failure here must not
        # fail the paid purchase — it is logged for reconciliation instead.
        try:
            inventory_service.record_wya_garment(
                db, auth_user_id,
                {"item_id": wardrobe_item_id, "name": product["name"], "image_url": product.get("image")},
                category=str(fields["category"]), name=product["name"],
                color=first_color, fabric="Mall purchase",
            )
        except Exception:
            # grant() rolls back only its savepoint, so the session is usable.
            # The purchase/link below still commit as __exc: the link row is the replay
            # receipt that prevents a duplicate WYA garment on retry.
            logger.warning(
                "Failed to mirror mall-clothing WYA garment %s into unified inventory",
                wardrobe_item_id, exc_info=True,
            )
        link = database.MallWardrobePurchase(
            user_id=auth_user_id,
            idempotency_key=key,
            product_id=product_id,
            wya_item_id=wardrobe_item_id,
            order_id=str(result.get("order_id") or ""),
        )
        db.add(link)
        try:
            db.commit()
        except Exception:
            db.rollback()
            prior = db.query(database.MallWardrobePurchase).filter_by(
                user_id=auth_user_id, idempotency_key=key
            ).first()
            if prior is None:
                raise
            wardrobe_item_id = prior.wya_item_id
        return {
            **result,
            "wardrobe_item_id": wardrobe_item_id,
            "wardrobe_source": "wya",
        }
    finally:
        db.close()


