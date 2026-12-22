"""Experience marketplace endpoints (extracted from main.py)."""
from __future__ import annotations

import uuid
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import creation_studio, database
from ..auth import get_current_user
from ..gateway_helpers import _record_activity, _require_admin
from ..schemas import (
    ListingCreateBody,
    ListingModerateBody,
    ListingReportBody,
    ListingReviewBody,
    ListingUpdateBody,
    RefundRequestBody,
    RefundResolveBody,
)

router = APIRouter()


# ── Phase 6: experience marketplace (virtual credits only) ───────────────────

@router.get("/api/marketplace/listings", tags=["marketplace"], summary="Search active marketplace listings")
async def marketplace_search(
    q: str = Query(default="", max_length=80),
    category: str | None = Query(default=None, max_length=32),
    min_price: int | None = Query(default=None, ge=0),
    max_price: int | None = Query(default=None, ge=0),
    sort: str = Query(default="newest", pattern="^(newest|price_asc|price_desc|popular)$"),
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_studio.search_listings(
            db, auth_user_id, query=q, category=category, min_price=min_price,
            max_price=max_price, sort=sort, limit=limit, offset=offset,
        )
    finally:
        db.close()


@router.post("/api/marketplace/listings", status_code=201, tags=["marketplace"], summary="List a creation for Orvyne credits")
async def marketplace_publish(body: ListingCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = creation_studio.publish_listing(
            db, auth_user_id, creation_id=body.creation_id, category=body.category,
            title=body.title, description=body.description, price_credits=body.price_credits,
        )
        _record_activity(auth_user_id, "marketplace_listing_created", {"listing_id": result["listing_id"]}, db=db)
        return result
    finally:
        db.close()


@router.get("/api/marketplace/wishlist", tags=["marketplace"], summary="My marketplace wishlist")
async def marketplace_wishlist(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"listings": creation_studio.wishlist_list(db, auth_user_id)}
    finally:
        db.close()


@router.get("/api/marketplace/my-listings", tags=["marketplace"], summary="My marketplace listings in every state")
async def marketplace_my_listings(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        listings = creation_studio.list_my_listings(db, auth_user_id)
        return {"listings": listings, "total": len(listings)}
    finally:
        db.close()


@router.patch("/api/marketplace/listings/{listing_id}", tags=["marketplace"], summary="Edit my listing's title, description, category or price")
async def marketplace_update_listing(listing_id: str, body: ListingUpdateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = creation_studio.update_listing(
            db, auth_user_id, listing_id,
            title=body.title,
            description=body.description,
            price_credits=body.price_credits,
            category=body.category,
        )
        _record_activity(auth_user_id, "marketplace_listing_updated", {"listing_id": listing_id}, db=db)
        return result
    finally:
        db.close()


@router.get("/api/marketplace/owned", tags=["marketplace"], summary="Creations I own from marketplace purchases")
async def marketplace_owned(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"owned": creation_studio.list_owned(db, auth_user_id)}
    finally:
        db.close()


@router.get("/api/marketplace/listings/{listing_id}", tags=["marketplace"], summary="Listing detail with reviews")
async def marketplace_listing(listing_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_studio.get_listing(db, auth_user_id, listing_id)
    finally:
        db.close()


@router.post("/api/marketplace/listings/{listing_id}/purchase", tags=["marketplace"], summary="Buy a listing with Orvyne credits")
async def marketplace_purchase(listing_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = creation_studio.purchase_listing(db, auth_user_id, listing_id)
        _record_activity(auth_user_id, "marketplace_purchase", {"listing_id": listing_id, "price": result["price_credits"]}, db=db)
        return result
    finally:
        db.close()


@router.post("/api/marketplace/purchases/{purchase_id}/refund", tags=["marketplace"], summary="Request a refund for one of my marketplace purchases")
async def marketplace_request_refund(purchase_id: str, body: RefundRequestBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = creation_studio.request_refund(db, auth_user_id, purchase_id, body.reason)
        _record_activity(auth_user_id, "marketplace_refund_requested", {"purchase_id": purchase_id, "refund_id": result["refund_id"]}, db=db)
        return result
    finally:
        db.close()


@router.get("/api/marketplace/refunds", tags=["marketplace"], summary="My marketplace refund requests")
async def marketplace_refunds(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        refunds = creation_studio.list_refunds(db, auth_user_id)
        return {"refunds": refunds, "total": len(refunds)}
    finally:
        db.close()


@router.post("/api/marketplace/refunds/{refund_id}/resolve", tags=["marketplace", "moderation"], summary="Approve or reject a refund request (admin)")
async def marketplace_resolve_refund(refund_id: str, body: RefundResolveBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    _require_admin(auth_user_id)
    db = database.get_db_session()
    try:
        result = creation_studio.resolve_refund(db, auth_user_id, refund_id, body.decision, body.reason)
        if result.get("status") == "approved":
            _record_activity(result["buyer_id"], "marketplace_refund_approved", {"refund_id": refund_id}, db=db)
        return result
    finally:
        db.close()


@router.post("/api/marketplace/listings/{listing_id}/reviews", tags=["marketplace"], summary="Review a listing I bought")
async def marketplace_review(listing_id: str, body: ListingReviewBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_studio.review_listing(db, auth_user_id, listing_id, body.rating, body.body)
    finally:
        db.close()


@router.post("/api/marketplace/listings/{listing_id}/wishlist", tags=["marketplace"], summary="Add a listing to my wishlist")
async def marketplace_wishlist_add(listing_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_studio.wishlist_add(db, auth_user_id, listing_id)
    finally:
        db.close()


@router.delete("/api/marketplace/listings/{listing_id}/wishlist", tags=["marketplace"], summary="Remove a listing from my wishlist")
async def marketplace_wishlist_remove(listing_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_studio.wishlist_remove(db, auth_user_id, listing_id)
    finally:
        db.close()


@router.post("/api/marketplace/listings/{listing_id}/delist", tags=["marketplace"], summary="Delist one of my active listings")
async def marketplace_delist(listing_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return creation_studio.delist_listing(db, auth_user_id, listing_id)
    finally:
        db.close()


@router.post("/api/marketplace/listings/{listing_id}/report", tags=["marketplace", "moderation"], summary="Report a marketplace listing to the moderation queue")
async def marketplace_report(listing_id: str, body: ListingReportBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        listing = creation_studio._listing_row(db, listing_id)
        if listing.seller_id == auth_user_id:
            raise HTTPException(status_code=422, detail="Cannot report your own listing")
        report = database.UserReport(
            report_id=uuid.uuid4().hex,
            reporter_id=auth_user_id,
            target_user_id=listing.seller_id,
            category=f"content:{body.category}"[:64],
            reason=(body.reason or "").strip()[:1000],
            context={"target_type": "marketplace_listing", "target_id": listing_id, "creation_id": listing.creation_id},
            status="open",
        )
        db.add(report)
        db.commit()
        return {"success": True, "report_id": report.report_id, "status": report.status}
    finally:
        db.close()


@router.post("/api/marketplace/listings/{listing_id}/moderate", tags=["marketplace", "moderation"], summary="Approve, reject or delist a listing (admin)")
async def marketplace_moderate(listing_id: str, body: ListingModerateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    _require_admin(auth_user_id)
    db = database.get_db_session()
    try:
        return creation_studio.moderate_listing(db, auth_user_id, listing_id, body.decision, body.reason)
    finally:
        db.close()


