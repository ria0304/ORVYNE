"""Wardrobe endpoints (WYA integration, permissions, 3D garment sync) extracted from main.py."""
from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from .. import config, database, mall
from ..auth import clear_wya_token, get_current_user, get_wya_token
from ..gateway_helpers import _activity_dedupe, _record_activity, downstream_error
from ..schemas import WardrobeMetaUpdateBody
from ..services import garment_geometry, inventory_service
from ..services.wya_service import get_wya_service

router = APIRouter()

logger = logging.getLogger(__name__)

_MAX_META_LIST = 20
_MAX_META_TOKEN = 60
_MAX_CUSTOMIZATION_KEYS = 40
_MAX_CUSTOMIZATION_VALUE = 200


def _clean_tokens(values: list[str] | None, limit: int = _MAX_META_LIST) -> list[str]:
    """Trim, de-duplicate and bound free-text labels (tags, occasions, seasons)."""
    if not values:
        return []
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in values:
        token = " ".join(str(raw).split())[:_MAX_META_TOKEN]
        key = token.lower()
        if not token or key in seen:
            continue
        seen.add(key)
        cleaned.append(token)
        if len(cleaned) >= limit:
            break
    return cleaned


def _clean_customization(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    """Keep a bounded, JSON-safe design overlay; reject oversized values."""
    if raw is None:
        return None
    cleaned: dict[str, Any] = {}
    for index, (key, value) in enumerate(raw.items()):
        if index >= _MAX_CUSTOMIZATION_KEYS:
            break
        field = " ".join(str(key).split())[:_MAX_META_TOKEN]
        if not field:
            continue
        if isinstance(value, bool) or isinstance(value, (int, float)):
            cleaned[field] = value
        elif isinstance(value, str):
            cleaned[field] = value[:_MAX_CUSTOMIZATION_VALUE]
        elif isinstance(value, list):
            cleaned[field] = [
                str(entry)[:_MAX_META_TOKEN]
                for entry in value[:_MAX_META_LIST]
                if isinstance(entry, (str, int, float)) and not isinstance(entry, bool)
            ]
        else:
            continue
    return cleaned


def _meta_payload(row: Any) -> Dict[str, Any]:
    return {
        "item_id": row.item_id,
        "favorite": bool(row.favorite),
        "archived": bool(row.archived),
        "tags": list(row.tags or []),
        "occasions": list(row.occasions or []),
        "seasons": list(row.seasons or []),
        "notes": row.notes or "",
        "customization": dict(row.customization or {}),
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }

# ── WYA — Wardrobe integration ────────────────────────────────────────────────

async def _wya_call(user_id: str, fn):
    """Run `fn(token)` with the user's stored WYA session, mapping failures honestly."""
    token = get_wya_token(user_id)
    try:
        return await fn(token)
    except Exception as e:
        err = downstream_error("WYA", e)
        if err.status_code == 424:
            clear_wya_token(user_id)
        raise err from e


def _mall_owned_wardrobe_items(db: Any, user_id: str) -> list[Dict[str, Any]]:
    # The unified inventory is authoritative; the legacy wallet projection is
    # unioned in for any purchase made by an older process after startup (so a
    # mirror that has not caught up yet never hides real ownership).
    merged = inventory_service.mall_wardrobe_projection(db, user_id)
    seen = {str(row.get("item_id")) for row in merged}
    wallet = mall.get_wallet(db, user_id)
    owned = wallet.get("owned", {}) if isinstance(wallet, dict) else {}
    for product_id, qty in owned.items():
        product = mall.PRODUCTS.get(product_id)
        if not product or not isinstance(qty, int) or qty < 1:
            continue
        dest = str(product.get("destination") or "")
        cat = str(product.get("category") or "")
        if dest not in ("tryon", "avatar", "velaris") and cat not in ("clothing", "footwear", "accessories", "jewellery"):
            continue
        item_id = f"mall:{product_id}"
        if item_id in seen:
            continue
        seen.add(item_id)
        merged.append({
            "item_id": item_id,
            "name": product.get("name"),
            "category": product.get("subcategory") or product.get("category") or "clothing",
            "color": (product.get("colors") or [None])[0],
            "fabric": "Mall purchase",
            "brand": str(product.get("storeId", "")).replace("mall-", "").replace("-", " ").title(),
            "image_url": product.get("image"),
            "source": "mall_purchase",
            "mall_product_id": product_id,
            "owned_qty": qty,
            "destination": dest,
            "preview_type": product.get("previewType"),
            "price": product.get("price"),
            "description": product.get("description"),
            # Authored VELARIS metadata (Priority 3) so purchased jewellery is
            # wearable from the one wardrobe with its design fields intact.
            "slot": product.get("slot"),
            "metal": product.get("metal"),
            "gemstone": product.get("gemstone"),
            "carat": product.get("carat"),
            "shape": product.get("shape"),
            "collection": product.get("collection"),
        })
    return merged


def _thrift_wardrobe_items(db: Any, user_id: str) -> list[Dict[str, Any]]:
    """Purchased Thrift Market pieces, projected into the one wardrobe so they
    can be worn and styled like any other garment (Green Score already paid)."""
    rows = (
        db.query(database.ThriftPurchases)
        .filter_by(user_id=user_id)
        .order_by(database.ThriftPurchases.id.asc())
        .all()
    )
    items: list[Dict[str, Any]] = []
    for row in rows:
        item = row.item or {}
        seller = str(item.get("seller") or "").strip()
        condition = str(item.get("condition") or "").strip()
        items.append({
            "item_id": item.get("item_id") or f"thrift:{row.listing_id}",
            "name": item.get("name") or "Thrifted piece",
            "category": item.get("slot") or item.get("category") or "clothing",
            "color": item.get("color"),
            "fabric": f"Thrifted · {condition}" if condition else "Thrifted",
            "brand": f"Thrift · {seller}" if seller else "Thrift Market",
            "source": "thrift_purchase",
            "listing_id": row.listing_id,
            "condition": condition or None,
            "sustainability_score": item.get("sustainability_score"),
        })
    return items


@router.get("/api/inventory", tags=["inventory"], summary="The signed-in user's unified owned items")
def inventory_list(
    kind: str | None = None,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Authoritative ownership list (one record per owned item).

    This is the unified inventory introduced ahead of the wardrobe/mall
    migration. Legacy paths still serve their existing routes until each is
    validated and removed.
    """
    db = database.get_db_session()
    try:
        items = inventory_service.list_owned(db, auth_user_id, kind=kind)
        return {"items": items, "count": len(items)}
    finally:
        db.close()


@router.get("/api/inventory/reconciliation", tags=["inventory"], summary="Audit unified inventory against legacy ownership records (read-only)")
def inventory_reconciliation(
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return inventory_service.reconciliation_report(db, auth_user_id)
    finally:
        db.close()


@router.post("/api/inventory/degrade", tags=["inventory"], summary="Decrease an item's durability by an amount")
def inventory_degrade(
    item_id: str = Body(..., embed=True),
    amount: int = Body(1, embed=True),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        new_durability = inventory_service.degrade_item(db, auth_user_id, item_id, amount=amount)
        return {"ok": True, "item_id": item_id, "new_durability": new_durability}
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)[:120]) from exc
    finally:
        db.close()


@router.post("/api/inventory/repair", tags=["inventory"], summary="Restore durability on an item, charging coins from the user's wallet")
def inventory_repair(
    item_id: str = Body(..., embed=True),
    amount: int = Body(1, embed=True, ge=1, le=100),
    idempotency_key: str | None = Body(None, embed=True, max_length=64),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = inventory_service.repair_item(
            db, auth_user_id, item_id, amount=amount, idempotency_key=idempotency_key,
        )
        if not result["success"]:
            return {"ok": False, "item_id": item_id, "error": "Item already at maximum durability or insufficient coins"}
        db.commit()
        return {"ok": True, "item_id": item_id, "new_durability": result["new_durability"], "coins_charged": result["coins_charged"]}
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)[:120]) from exc
    finally:
        db.close()


@router.get("/api/wardrobe", tags=["wardrobe"], summary="The signed-in user's WYA wardrobe")
@router.post("/api/wardrobe/browse", tags=["wardrobe"], summary="The signed-in user's WYA wardrobe")
async def wardrobe_browse(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        owned_items = _mall_owned_wardrobe_items(db, auth_user_id)
        thrift_items = _thrift_wardrobe_items(db, auth_user_id)
    finally:
        db.close()
    wya_available = True
    try:
        items = await _wya_call(auth_user_id, lambda t: get_wya_service().get_wardrobe(t))
    except HTTPException as exc:
        # A not-linked account still gets the honest 424 so the client can
        # prompt linking. A downstream outage must not hide ownership the
        # gateway already holds durably.
        if exc.status_code == 424 or not (owned_items or thrift_items):
            raise
        items = []
        wya_available = False
    if wya_available:
        # Converge the unified mirror with the live WYA wardrobe.
        # Track sync attempts so failed mirrors can be automatically reconciled.
        sync_db = database.get_db_session()
        try:
            inventory_service.sync_wya_wardrobe(sync_db, auth_user_id, items)
            # A confirmed sync clears any earlier failure rows instead of
            # adding a misleading "succeeded" job of its own.
            inventory_service.resolve_sync_jobs(
                sync_db, auth_user_id, service="wya", job_type="wardrobe_sync",
            )
            sync_db.commit()
        except Exception as exc:
            sync_db.rollback()
            # Record the failure so a later browse can retry it.
            inventory_service._record_sync_job(
                sync_db, auth_user_id, service="wya", job_type="wardrobe_sync",
                details={"error": str(exc)[:200]},
            )
            sync_db.commit()
            logger.warning("Failed to sync the WYA wardrobe mirror", exc_info=True)
        finally:
            sync_db.close()
        # Automatic reconciliation: retry older failures using the live
        # wardrobe fetched above. Jobs without live data stay failed.
        recon_db = database.get_db_session()
        try:
            recon_result = inventory_service.reconcile_sync_jobs(
                recon_db, auth_user_id, wya_wardrobe=items,
            )
            recon_db.commit()
            if recon_result["still_failed"] > 0:
                logger.info(
                    "Auto-reconciliation: %d of %d WYA sync jobs still need attention",
                    recon_result["still_failed"], recon_result["total"],
                )
        except Exception as exc:
            recon_db.rollback()
            logger.warning("Auto-reconciliation failed: %s", exc, exc_info=True)
        finally:
            recon_db.close()
    # A clothing purchase is written into WYA first, then also appears in the
    # mall-owned projection. Keep one wardrobe card per real garment.
    seen_ids = {str(existing.get('item_id')) for existing in items}
    seen_pairs = {
        (str(existing.get('name') or '').strip().lower(), str(existing.get('category') or '').strip().lower())
        for existing in items
    }
    merged = list(items)
    for candidate in owned_items + thrift_items:
        cid = str(candidate.get('item_id'))
        pair = (str(candidate.get('name') or '').strip().lower(), str(candidate.get('category') or '').strip().lower())
        if cid in seen_ids or (pair[0] and pair in seen_pairs):
            continue
        seen_ids.add(cid)
        seen_pairs.add(pair)
        merged.append(candidate)
    meta_db = database.get_db_session()
    try:
        meta_by_id = {
            row.item_id: _meta_payload(row)
            for row in meta_db.query(database.WardrobeItemMeta).filter_by(user_id=auth_user_id).all()
        }
    finally:
        meta_db.close()
    empty_meta = {"favorite": False, "archived": False, "tags": [], "occasions": [], "seasons": [], "notes": "", "customization": {}}
    for item in merged:
        item["meta"] = meta_by_id.get(str(item.get("item_id")), empty_meta)
    return {"source": "wya+mall+thrift" if wya_available else "mall+thrift",
            "wya_available": wya_available,
            "count": len(merged), "items": merged,
            "owned_mall_count": len(owned_items), "owned_thrift_count": len(thrift_items)}


@router.get("/api/wardrobe/meta", tags=["wardrobe"], summary="The signed-in user's wardrobe organisation metadata")
def wardrobe_meta_list(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = (
            db.query(database.WardrobeItemMeta)
            .filter_by(user_id=auth_user_id)
            .order_by(database.WardrobeItemMeta.updated_at.desc())
            .all()
        )
        return {"success": True, "items": [_meta_payload(row) for row in rows], "count": len(rows)}
    finally:
        db.close()


@router.put("/api/wardrobe/items/{item_id}/meta", tags=["wardrobe"], summary="Organise or customise one wardrobe item (favourite, tags, design overlay)")
def wardrobe_meta_put(
    item_id: str,
    body: WardrobeMetaUpdateBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    target = str(item_id or "").strip()[:255]
    if not target:
        raise HTTPException(status_code=422, detail="item_id must not be blank")
    db = database.get_db_session()
    try:
        row = (
            db.query(database.WardrobeItemMeta)
            .filter_by(user_id=auth_user_id, item_id=target)
            .first()
        )
        if row is None:
            row = database.WardrobeItemMeta(user_id=auth_user_id, item_id=target)
            db.add(row)
        if body.favorite is not None:
            row.favorite = body.favorite
        if body.archived is not None:
            row.archived = body.archived
        if body.tags is not None:
            row.tags = _clean_tokens(body.tags)
        if body.occasions is not None:
            row.occasions = _clean_tokens(body.occasions)
        if body.seasons is not None:
            row.seasons = _clean_tokens(body.seasons, limit=8)
        if body.notes is not None:
            row.notes = " ".join(body.notes.split())[:500]
        if body.customization is not None:
            row.customization = _clean_customization(body.customization) or {}
        db.commit()
        return {"success": True, "meta": _meta_payload(row)}
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save wardrobe metadata: {str(exc)[:100]}") from exc
    finally:
        db.close()


@router.delete("/api/wardrobe/items/{item_id}/meta", tags=["wardrobe"], summary="Reset one wardrobe item's organisation metadata")
def wardrobe_meta_delete(item_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    target = str(item_id or "").strip()[:255]
    db = database.get_db_session()
    try:
        removed = (
            db.query(database.WardrobeItemMeta)
            .filter_by(user_id=auth_user_id, item_id=target)
            .delete(synchronize_session=False)
        )
        db.commit()
        return {"success": True, "item_id": target, "removed": bool(removed)}
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to reset wardrobe metadata: {str(exc)[:100]}") from exc
    finally:
        db.close()


@router.get("/api/wardrobe/wear-history", tags=["wardrobe"], summary="Most recently worn wardrobe pieces")
def wardrobe_wear_history(limit: int = 40, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    limit = max(1, min(int(limit), 200))
    db = database.get_db_session()
    try:
        rows = (
            db.query(database.GarmentWears)
            .filter_by(user_id=auth_user_id)
            .order_by(database.GarmentWears.updated_at.desc())
            .limit(limit)
            .all()
        )
        items = [
            {"item_id": row.item_id, "count": int(row.count or 0), "last_worn_at": row.last_worn_at or ""}
            for row in rows
        ]
        return {"success": True, "items": items, "count": len(items)}
    finally:
        db.close()


class OutfitRecommendBody(BaseModel):
    items: list[dict] | None = None  # defaults to the user's whole WYA wardrobe


@router.post("/api/wardrobe/outfit-recommendations", tags=["wardrobe"], summary="Outfit recommendations from WYA")
async def wardrobe_outfit_recommendations(
    body: OutfitRecommendBody | None = None,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    async def run(token: str):
        items = (body.items if body and body.items else None) or await get_wya_service().get_wardrobe(token)
        if not items:
            raise HTTPException(status_code=422, detail="Your WYA wardrobe is empty; add items first")
        return await get_wya_service().curate_outfits(token, items)
    return {"source": "wya", "recommendations": await _wya_call(auth_user_id, run)}


class OutfitScoreBody(BaseModel):
    outfit: dict
    style_dna: dict | None = None
    wear_history: list[dict] | None = None
    color_preferences: list[str] | None = None


@router.post("/api/wardrobe/outfit-score", tags=["wardrobe"], summary="Score an outfit with WYA")
async def wardrobe_outfit_score(body: OutfitScoreBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    payload = body.model_dump(exclude_none=True)
    result = await _wya_call(auth_user_id, lambda t: get_wya_service().score_outfit(t, payload))
    _record_activity(auth_user_id, "outfit_scored", {"source": "wya"},
                     dedupe_key=_activity_dedupe("outfit_scored", payload))
    return {"source": "wya", "score": result}


@router.get("/api/wardrobe/trends", tags=["wardrobe"], summary="Current fashion trends by category/season")
async def wardrobe_trends(season: str = Query("current")) -> Dict[str, Any]:
    from ..fashion.wardrobe.trends import TREND_CYCLES, get_trend
    categories = {}
    for category in TREND_CYCLES:
        categories[category] = get_trend(category, season)
    return {"season": season, "categories": categories, "source": "orvyne-fashion-trends"}


class FabricScanBody(BaseModel):
    image: str = Field(min_length=20, max_length=12_000_000)   # data URL or base64 of the garment photo


@router.post("/api/wardrobe/fabric-scan", tags=["wardrobe"], summary="Classify a garment photo with WYA (fabric, colour, category)")
async def wardrobe_fabric_scan(body: FabricScanBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    result = await _wya_call(auth_user_id, lambda t: get_wya_service().scan_fabric(t, body.image))
    _record_activity(auth_user_id, "fabric_scanned", {"source": "wya"},
                     dedupe_key=_activity_dedupe("fabric_scanned", body.image))
    return {"source": "wya", "classification": result}


_WARDROBE_ITEM_FIELDS = ("name", "category", "color", "fabric", "brand")


class WardrobeItemUpdateBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str | None = Field(default=None, max_length=160)
    category: str | None = Field(default=None, max_length=60)
    color: str | None = Field(default=None, max_length=80)
    fabric: str | None = Field(default=None, max_length=80)
    brand: str | None = Field(default=None, max_length=80)


def _wya_owned_item_id(item_id: str) -> str:
    """Only genuine WYA wardrobe ids can be edited/deleted/worn via WYA.

    Mall/thrift pieces are ownership projections in the gateway (their ids
    are ``mall:…`` / ``thrift:…``); they have no WYA row to mutate, and
    pretending otherwise would corrupt ownership. Refuse honestly.
    """
    cleaned = str(item_id or "").strip()
    if not cleaned or cleaned.startswith(("mall:", "thrift:")):
        raise HTTPException(
            status_code=422,
            detail="Purchased pieces are owned in your inventory and cannot be edited or deleted from the wardrobe list.",
        )
    return cleaned


@router.put("/api/wardrobe/items/{item_id}", tags=["wardrobe"], summary="Correct a WYA wardrobe item (classification fix)")
async def wardrobe_item_update(item_id: str, body: WardrobeItemUpdateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    fields = {k: v for k, v in body.model_dump(exclude_none=True).items() if k in _WARDROBE_ITEM_FIELDS and str(v).strip()}
    if not fields:
        raise HTTPException(status_code=422, detail="Nothing to update — name, category, color, fabric or brand is needed.")
    target = _wya_owned_item_id(item_id)
    result = await _wya_call(auth_user_id, lambda t: get_wya_service().update_wardrobe_item(t, target, fields))
    _record_activity(auth_user_id, "wardrobe_item_updated", {"item_id": target, "fields": sorted(fields)})
    return {"success": True, "item_id": target, "updated": fields, "wya": result}


@router.delete("/api/wardrobe/items/{item_id}", tags=["wardrobe"], summary="Remove a garment from the WYA wardrobe")
async def wardrobe_item_delete(item_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    target = _wya_owned_item_id(item_id)
    result = await _wya_call(auth_user_id, lambda t: get_wya_service().delete_wardrobe_item(t, target))
    db = database.get_db_session()
    try:
        inventory_service.revoke_wya_item(db, auth_user_id, target)
        db.commit()
    except Exception:
        db.rollback()
        logger.warning("Failed to revoke a deleted WYA garment from the unified inventory", exc_info=True)
    finally:
        db.close()
    _record_activity(auth_user_id, "wardrobe_item_deleted", {"item_id": target})
    return {"success": True, "item_id": target, "wya": result}


class WardrobeWearBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    occasion: str | None = Field(default=None, max_length=80)
    weather: str | None = Field(default=None, max_length=40)


@router.post("/api/wardrobe/items/{item_id}/wear", tags=["wardrobe"], summary="Record a wear of a WYA garment")
async def wardrobe_item_wear(item_id: str, body: WardrobeWearBody | None = None, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    target = _wya_owned_item_id(item_id)
    payload = body.model_dump(exclude_none=True) if body else {}
    result = await _wya_call(auth_user_id, lambda t: get_wya_service().record_wear(t, target, payload))
    # Mirror into the gateway's durable wear log so ORVYNE-side history
    # (most-worn insights, progress) sees shell wears too, not just direct
    # /api/identity/wear posts. Best-effort: WYA already recorded the wear.
    db = database.get_db_session()
    try:
        row = db.query(database.GarmentWears).filter_by(user_id=auth_user_id, item_id=target).first()
        if row is None:
            row = database.GarmentWears(user_id=auth_user_id, item_id=target, count=0)
            db.add(row)
        row.count = int(row.count or 0) + 1
        row.last_worn_at = datetime.now(timezone.utc).isoformat()
        db.commit()
    except Exception:
        db.rollback()
        logger.warning("Failed to mirror a WYA wear into the gateway wear log", exc_info=True)
    finally:
        db.close()
    return {"success": True, "item_id": target, "wya": result}


# ── Wardrobe Permission Endpoints ───────────────────────────────────────────

class ShareWardrobeBody(BaseModel):
    target_user_id: str = Field(..., description="User ID to share wardrobe with")
    can_modify: bool = Field(False, description="Allow target to modify the wardrobe")

class ShareOutfitBody(BaseModel):
    outfit_id: str = Field(..., description="Outfit ID to share")
    target_user_id: str = Field(..., description="User ID to share with")
    allow_modify: bool = Field(False, description="Allow target to modify the outfit")


class UnshareWardrobeBody(BaseModel):
    target_user_id: str = Field(..., description="User ID to unshare wardrobe with")


@router.post("/api/wardrobe/share", tags=["wardrobe"], summary="Share your wardrobe with another user")
async def wardrobe_share(body: ShareWardrobeBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        # Check target user exists
        target = db.query(database.Account).filter_by(id=body.target_user_id).first()
        if not target:
            raise HTTPException(status_code=404, detail="Target user not found")
        
        # Create or update permission
        perm = db.query(database.WardrobePermission).filter_by(
            owner_user_id=auth_user_id, guest_user_id=body.target_user_id
        ).first()
        
        if perm is None:
            perm = database.WardrobePermission(
                owner_user_id=auth_user_id,
                guest_user_id=body.target_user_id,
                can_read=True,
                can_modify=body.can_modify,
            )
            db.add(perm)
        else:
            perm.can_read = True
            perm.can_modify = body.can_modify
            perm.granted_at = datetime.now(timezone.utc)
        
        db.commit()
        return {"success": True, "can_modify": body.can_modify, "granted_at": perm.granted_at.isoformat()}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to share wardrobe: {str(e)[:120]}") from e
    finally:
        db.close()


@router.post("/api/wardrobe/unshare", tags=["wardrobe"], summary="Remove wardrobe sharing with user")
async def wardrobe_unshare(body: UnshareWardrobeBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        perm = db.query(database.WardrobePermission).filter_by(
            owner_user_id=auth_user_id, guest_user_id=body.target_user_id
        ).first()
        
        if perm is None:
            raise HTTPException(status_code=404, detail="No active wardrobe sharing with this user")
        
        perm.revoked_at = datetime.now(timezone.utc)
        db.commit()
        return {"success": True, "revoked_at": perm.revoked_at.isoformat()}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to unshare wardrobe: {str(e)[:120]}") from e
    finally:
        db.close()


@router.post("/api/wardrobe/outfit/share", tags=["wardrobe"], summary="Share an outfit with another user")
async def wardrobe_share_outfit(body: ShareOutfitBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        # Verify source outfit exists and belongs to auth user
        source = db.query(database.FashionOutfitPreset).filter_by(user_id=auth_user_id, outfit_id=body.outfit_id).first()
        if source is None:
            raise HTTPException(status_code=404, detail="Outfit not found or not yours")
        
        # Verify target user exists
        target = db.query(database.Account).filter_by(id=body.target_user_id).first()
        if target is None:
            raise HTTPException(status_code=404, detail="Target user not found")
        
        # Check target has room in wardrobe
        target_count = db.query(database.FashionOutfitPreset).filter_by(user_id=body.target_user_id, archived=False).count()
        if target_count >= 10:  # MAX_OUTFITS
            raise HTTPException(status_code=409, detail="Target user's wardrobe is full")
        
        # Create shared copy
        copy = database.FashionOutfitPreset(
            outfit_id=f"shared:{body.outfit_id}:{body.target_user_id}",
            user_id=body.target_user_id,
            name=source.name,
            items=list(source.items or []),
            layers=dict(source.layers or {}),
            tags=list(source.tags or []),
            occasion=source.occasion,
            season=source.season,
            favorite=False,
            archived=False,
            shared=True,
            source_outfit_id=source.outfit_id,
            preview=dict(source.preview or {}),
        )
        db.add(copy)
        db.commit()
        db.refresh(copy)
        
        # Record the share activity
        _record_activity(auth_user_id, "outfit_shared", {"outfit_id": source.outfit_id, "to": body.target_user_id}, db=db)
        _record_activity(body.target_user_id, "outfit_received", {"outfit_id": copy.outfit_id, "from": auth_user_id}, db=db)
        
        return {
            "success": True, 
            "shared_outfit_id": copy.outfit_id,
            "outfit_name": source.name,
            "shared_with": body.target_user_id,
            "message": f"Outfit '{source.name}' shared with {body.target_user_id}"
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to share outfit: {str(e)[:120]}") from e
    finally:
        db.close()



@router.get("/api/wardrobe/permissions", tags=["wardrobe"], summary="Get wardrobe sharing permissions")
async def wardrobe_permissions(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        perms = db.query(database.WardrobePermission).filter_by(owner_user_id=auth_user_id).all()
        result = []
        for perm in perms:
            result.append({
                "target_user_id": perm.guest_user_id,
                "can_read": perm.can_read,
                "can_modify": perm.can_modify,
                "granted_at": perm.granted_at.isoformat() if perm.granted_at else None,
                "revoked_at": perm.revoked_at.isoformat() if perm.revoked_at else None,
            })
        return {"permissions": result}
    finally:
        db.close()


# ── Updated wardrobe browse to respect permissions ──────────────────────────

async def _wardrobe_with_permissions(auth_user_id: str, target_user_id: str | None = None) -> list:
    """Get wardrobe items respecting permission rules.
    
    If target_user_id is specified, only show items the auth user is permitted to view.
    If None, show the signed-in user's wardrobe (default behavior).
    """
    from ..services.wya_service import get_wya_service
    
    svc = get_wya_service()
    wya_token = get_wya_token(auth_user_id)
    
    # Get the base wardrobe
    wya_items = await svc.get_wardrobe(wya_token)
    
    db = database.get_db_session()
    try:
        # If viewing another user's wardrobe, check permissions
        if target_user_id and target_user_id != auth_user_id:
            # Check if auth user has permission to view this user's wardrobe
            perm = db.query(database.WardrobePermission).filter_by(
                owner_user_id=target_user_id,
                guest_user_id=auth_user_id
            ).first()
            
            if perm is None or not perm.can_read:
                # No permission - return empty wardrobe
                return []
            
            # User has permission - fetch their wardrobe
            try:
                wya_token_target = get_wya_token(target_user_id)
            except HTTPException:
                return []
            wya_items = await svc.get_wardrobe(wya_token_target)
        
        # Process items
        items = wya_items if isinstance(wya_items, list) else []
        
        # Filter out items from users without permission
        # (items already filtered above if target_user_id was specified)
        
        # Add permission metadata
        for item in items:
            item['_permission_status'] = 'allowed'
        
        return items
    finally:
        db.close()


def _garment_user_dir(user_id: str) -> str:
    safe = "".join(ch for ch in user_id if ch.isalnum() or ch in "-_")[:64] or "unknown"
    path = os.path.join(config.GARMENTS_DIR, safe)
    os.makedirs(path, exist_ok=True)
    return path


def _garment_representation(item: Dict[str, Any], row: Any) -> Dict[str, Any]:
    fidelity = row.fidelity or garment_geometry.UNAVAILABLE
    model_url = None
    if not row.stale and row.filename:
        # Only expose a model URL when a cached GLB actually exists on disk.
        # Source‑URL‑only garments fall back to procedural geometry; do not advertise
        # a gateway‑owned URL that the gateway cannot serve.
        cache_path = os.path.join(config.MODELS_DIR, row.filename) if row.filename else None
        if cache_path and os.path.exists(cache_path):
            model_url = f"/api/wardrobe/3d/{quote(str(row.item_id), safe='')}/model"
    return {
        "item_id": row.item_id,
        "fidelity": fidelity,
        "fidelity_label": garment_geometry.FIDELITY_LABELS.get(fidelity, fidelity),
        "garment_kind": row.garment_kind,
        "category": row.category or "",
        "color": row.color,
        "model_url": model_url,
        "source_model_url": row.source_url,
        "detail": row.detail or {},
        "stale": bool(row.stale),
        "physically_accurate_fit": False,
    }


@router.get(
    "/api/wardrobe/3d",
    tags=["wardrobe"],
    summary="Genuine WYA garments with their in-world 3D representation report",
)
@router.post(
    "/api/wardrobe/3d/sync",
    tags=["wardrobe"],
    summary="Synchronise genuine WYA garments into the in-world 3D wardrobe",
)
async def wardrobe_3d_sync(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    items = await _wya_call(auth_user_id, lambda t: get_wya_service().get_wardrobe(t))
    if not isinstance(items, list):
        raise HTTPException(status_code=502, detail="WYA returned an invalid wardrobe payload")
    db = database.get_db_session()
    results = []
    try:
        seen = set()
        for raw in items:
            if not isinstance(raw, dict):
                continue
            item_id = str(raw.get("item_id") or raw.get("id") or "").strip()
            if not item_id:
                continue
            seen.add(item_id)
            fingerprint = garment_geometry.source_fingerprint(raw)
            row = db.query(database.GarmentRepresentations).filter_by(
                user_id=auth_user_id, item_id=item_id
            ).first()
            source_url = garment_geometry.source_model_url(raw)
            color_value = raw.get("color") or raw.get("colour")
            color = color_value if isinstance(color_value, str) else None
            category = str(raw.get("category") or "")
            if row is None:
                row = database.GarmentRepresentations(user_id=auth_user_id, item_id=item_id)
                db.add(row)
            row.stale = False
            row.source_hash = fingerprint
            row.category = category
            row.color = color
            row.source_url = source_url
            if source_url:
                row.fidelity = garment_geometry.GENUINE
                row.garment_kind = garment_geometry.garment_kind(category)
                row.filename = None
                row.detail = {"source_image": raw.get("image_url"), "physically_accurate_fit": False}
            elif row.filename and row.source_hash == fingerprint and os.path.isfile(
                os.path.join(_garment_user_dir(auth_user_id), row.filename)
            ):
                pass
            else:
                glb, fidelity, detail = garment_geometry.build_garment_glb(raw)
                filename = f"{uuid.uuid4().hex}.glb"
                with open(os.path.join(_garment_user_dir(auth_user_id), filename), "wb") as handle:
                    handle.write(glb)
                row.filename = filename
                row.fidelity = fidelity
                row.garment_kind = detail["kind"]
                row.detail = detail
            results.append({"item": raw, "row": row})
        stale_rows = db.query(database.GarmentRepresentations).filter_by(
            user_id=auth_user_id, stale=False
        ).all()
        for row in stale_rows:
            if row.item_id not in seen:
                row.stale = True
        db.commit()
        _record_activity(
            auth_user_id, "wardrobe_synced", {"item_count": len(results)}, db=db,
            dedupe_key=_activity_dedupe("wardrobe_synced", sorted(
                str(entry["item"].get("item_id") or entry["item"].get("id") or entry["row"].item_id)
                for entry in results
            )),
        )
        return {
            "source": "wya",
            "count": len(results),
            "items": [
                {
                    "item": entry["item"],
                    "item_id": str(entry["item"].get("item_id") or entry["item"].get("id") or entry["row"].item_id),
                    "representation": _garment_representation(entry["item"], entry["row"]),
                }
                for entry in results
            ],
            "note": "WYA remains authoritative; representations are procedural approximations unless marked genuine source models.",
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Wardrobe synchronisation failed: {str(e)[:100]}") from e
    finally:
        db.close()


@router.get(
    "/api/wardrobe/3d/{item_id}/model",
    tags=["wardrobe"],
    summary="Stream one user's cached in-world garment GLB",
)
def wardrobe_garment_model(item_id: str, auth_user_id: str = Depends(get_current_user)):
    db = database.get_db_session()
    try:
        row = db.query(database.GarmentRepresentations).filter_by(
            user_id=auth_user_id, item_id=item_id
        ).first()
        if row is None or row.stale or not row.filename:
            raise HTTPException(status_code=404, detail="Garment representation not found")
        path = os.path.join(_garment_user_dir(auth_user_id), row.filename)
        if not os.path.isfile(path):
            raise HTTPException(status_code=404, detail="Garment representation is missing")
        return FileResponse(
            path,
            media_type="model/gltf-binary",
            filename=f"{row.item_id}.glb",
            headers={"Cache-Control": "no-store, private", "Vary": "Authorization"},
        )
    finally:
        db.close()


