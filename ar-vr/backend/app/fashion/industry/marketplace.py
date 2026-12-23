"""Marketplace listings, bids, disputes and asset review."""
from __future__ import annotations

from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from ... import database, mall
from ...services import inventory_service
from ..common import (
    CONDITIONS,
    MAX_LISTINGS,
    RARITIES,
    FashionSystemError,
    bounded_int,
    clean_text,
    enum_value,
    utcnow,
)
from .economy import marketplace_commission
from .support import _day, _ensure_wallet_row, _iso, _new_id, _settle_credits


def _listing_payload(row: database.FashionMarketListing) -> Dict[str, Any]:
    return {
        "listing_id": row.listing_id, "seller_id": row.seller_id, "kind": row.kind,
        "ref_id": row.ref_id, "title": row.title, "description": row.description,
        "price": int(row.price or 0), "condition": row.condition, "rarity": row.rarity,
        "status": row.status, "expires_day": int(row.expires_day or 0),
        "views": int(row.views or 0), "sold_to": row.sold_to, "sold_at": _iso(row.sold_at),
        "permissions": dict(row.permissions or {}), "provenance": list(row.provenance or []),
        "created_at": _iso(row.created_at),
    }


def _listing_row(db: Session, listing_id: str) -> database.FashionMarketListing:
    row = db.query(database.FashionMarketListing).filter_by(listing_id=clean_text(listing_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Listing not found")
    return row


def create_listing(
    db: Session,
    user_id: str,
    *,
    kind: Any = "item",
    ref_id: Any,
    title: Any = "",
    description: Any = "",
    price: Any = 0,
    condition: Any = "new",
    rarity: Any = "common",
    permissions: Any = None,
    day: Any = 0,
) -> Dict[str, Any]:
    kind_value = enum_value(kind, ("item", "design"), "kind", "item")
    reference = clean_text(ref_id, 80)
    if not reference:
        raise FashionSystemError(422, "Choose what you are listing.")
    active = db.query(database.FashionMarketListing).filter_by(seller_id=user_id, status="active").count()
    if active >= MAX_LISTINGS:
        raise FashionSystemError(409, f"You can have at most {MAX_LISTINGS} active listings.")
    if kind_value == "item":
        if db.query(database.FashionMarketListing).filter_by(
            seller_id=user_id, ref_id=reference, status="active",
        ).first() is not None:
            raise FashionSystemError(409, "That piece is already listed.")
        if reference.startswith(("mall:", "thrift:", "creation:", "cosmetic:", "blueprint:", "reward:", "atelier:")):
            if not inventory_service.owns(db, user_id, reference):
                raise FashionSystemError(409, "You must own a piece before reselling it.")
    else:
        design = db.query(database.FashionDesign).filter_by(user_id=user_id, design_id=reference).first()
        if design is None:
            raise FashionSystemError(404, "Design not found")
    permission_doc = {
        "resale": True, "gift": False, "trade": True, "auction": False,
    }
    if isinstance(permissions, dict):
        for key in ("resale", "gift", "trade", "auction"):
            if key in permissions:
                permission_doc[key] = bool(permissions[key])
    row = database.FashionMarketListing(
        listing_id=_new_id("lst"),
        seller_id=user_id,
        kind=kind_value,
        ref_id=reference,
        title=clean_text(title, 120) or reference,
        description=clean_text(description, 500),
        price=bounded_int(price, 0, 0, 10_000_000),
        condition=enum_value(condition, CONDITIONS, "condition", "new"),
        rarity=enum_value(rarity, RARITIES, "rarity", "common"),
        expires_day=_day(day) + 14,
        permissions=permission_doc,
        provenance=[{"owner": user_id, "at": _iso(utcnow()), "event": "listed"}],
    )
    db.add(row)
    db.add(database.FashionPriceHistory(ref_id=reference, kind=kind_value, price=int(row.price), source="listing"))
    db.commit()
    db.refresh(row)
    return _listing_payload(row)


def list_market(
    db: Session,
    *,
    query: str = "",
    kind: Optional[str] = None,
    rarity: Optional[str] = None,
    condition: Optional[str] = None,
    min_price: Optional[int] = None,
    max_price: Optional[int] = None,
    sort: str = "recent",
    limit: int = 40,
    offset: int = 0,
) -> Dict[str, Any]:
    q = db.query(database.FashionMarketListing).filter_by(status="active")
    if kind:
        q = q.filter_by(kind=clean_text(kind, 16))
    if rarity:
        q = q.filter_by(rarity=clean_text(rarity, 16))
    if condition:
        q = q.filter_by(condition=clean_text(condition, 16))
    if min_price is not None:
        q = q.filter(database.FashionMarketListing.price >= int(min_price))
    if max_price is not None:
        q = q.filter(database.FashionMarketListing.price <= int(max_price))
    if sort == "price_asc":
        q = q.order_by(database.FashionMarketListing.price.asc())
    elif sort == "price_desc":
        q = q.order_by(database.FashionMarketListing.price.desc())
    elif sort == "rarity":
        q = q.order_by(database.FashionMarketListing.rarity.desc())
    else:
        q = q.order_by(database.FashionMarketListing.created_at.desc())
    rows = q.all()
    needle = clean_text(query, 80).lower()
    if needle:
        rows = [
            row for row in rows
            if needle in f"{row.title} {row.description} {row.ref_id} {row.rarity}".lower()
        ]
    total = len(rows)
    return {
        "listings": [_listing_payload(row) for row in rows[offset:offset + max(1, min(limit, 100))]],
        "total": total,
        "sort": sort,
    }


def get_listing(db: Session, listing_id: str) -> Dict[str, Any]:
    row = _listing_row(db, listing_id)
    row.views = int(row.views or 0) + 1
    db.commit()
    return _listing_payload(row)


def place_market_bid(
    db: Session,
    user_id: str,
    listing_id: str,
    amount: Any,
    kind: Any = "bid",
) -> Dict[str, Any]:
    row = _listing_row(db, listing_id)
    if row.status != "active":
        raise FashionSystemError(409, "That listing is not active.")
    if row.seller_id == user_id:
        raise FashionSystemError(422, "You cannot bid on your own listing.")
    offer_kind = enum_value(kind, ("bid", "offer"), "kind", "bid")
    value = bounded_int(amount, 0, 1, 10_000_000)
    if value <= 0:
        raise FashionSystemError(422, "An offer needs a positive amount.")
    highest = (
        db.query(database.FashionMarketOffer)
        .filter_by(listing_id=row.listing_id, kind="bid", status="open")
        .order_by(database.FashionMarketOffer.amount.desc())
        .first()
    )
    if offer_kind == "bid" and highest is not None and value <= int(highest.amount or 0):
        raise FashionSystemError(409, f"The current bid is {int(highest.amount or 0)}; bid higher.")
    existing = db.query(database.FashionMarketOffer).filter_by(
        listing_id=row.listing_id, user_id=user_id, kind=offer_kind,
    ).first()
    if existing is not None:
        if int(existing.amount or 0) >= value and offer_kind == "bid":
            raise FashionSystemError(409, "You already have a higher bid.")
        existing.amount = value
        existing.status = "open"
    else:
        existing = database.FashionMarketOffer(
            listing_id=row.listing_id, user_id=user_id, amount=value, kind=offer_kind,
        )
        db.add(existing)
    db.commit()
    db.refresh(existing)
    return {
        "listing_id": row.listing_id, "user_id": user_id, "amount": int(existing.amount),
        "kind": existing.kind, "status": existing.status,
    }


def buy_listing(db: Session, buyer_id: str, listing_id: str, *, _begin_tx: bool = True) -> Dict[str, Any]:
    peek = _listing_row(db, listing_id)
    if _begin_tx and not db.in_transaction():
        _ensure_wallet_row(db, buyer_id)
        _ensure_wallet_row(db, peek.seller_id)
        mall._begin_write_transaction(db)
    else:
        _ensure_wallet_row(db, buyer_id)
        _ensure_wallet_row(db, peek.seller_id)
    row = (
        db.query(database.FashionMarketListing)
        .filter_by(listing_id=clean_text(listing_id, 64))
        .with_for_update()
        .first()
    )
    if row is None:
        db.rollback()
        raise FashionSystemError(404, "Listing not found.")
    if row.status == "sold":
        if row.sold_to == buyer_id:
            db.rollback()
            return {"replayed": True, "listing": _listing_payload(row)}
        db.rollback()
        raise FashionSystemError(409, "That listing was sold to someone else.")
    if row.status != "active":
        db.rollback()
        raise FashionSystemError(409, "That listing is not active.")
    if row.seller_id == buyer_id:
        db.rollback()
        raise FashionSystemError(422, "You cannot buy your own listing.")
    price = int(row.price or 0)
    commission = marketplace_commission(price)
    seller_receives = max(0, price - commission)
    if row.kind == "item" and not inventory_service.owns(db, row.seller_id, row.ref_id):
        db.rollback()
        raise FashionSystemError(409, "The seller no longer owns that piece.")
    transfer = _settle_credits(
        db, buyer_id, row.seller_id, price,
        f"Fashion marketplace: {row.title}",
        f"fashion-market:{row.listing_id}:{buyer_id}",
    )
    if commission > 0:
        try:
            mall.apply_credit_delta(
                db, row.seller_id, amount=-commission, kind="fashion_marketplace_commission",
                description=f"Marketplace commission: {row.title}",
                idempotency_key=f"fashion-market-commission:{row.listing_id}",
                commit=False,
            )
        except mall.MallError as exc:
            db.rollback()
            raise FashionSystemError(exc.status_code, exc.detail) from exc
    if row.kind == "item":
        if not inventory_service.debit(db, row.seller_id, row.ref_id, 1):
            db.rollback()
            raise FashionSystemError(409, "The seller no longer owns that piece.")
        inventory_service.grant(
            db, buyer_id, item_id=row.ref_id, source="trade", kind="garment",
            name=row.title, transaction_id=f"market:{row.listing_id}:{buyer_id}", commit=False,
        )
    else:
        source = db.query(database.FashionDesign).filter_by(design_id=row.ref_id).first()
        if source is None:
            db.rollback()
            raise FashionSystemError(404, "The design has been deleted.")
        db.add(database.FashionDesign(
            design_id=_new_id("dsg"), user_id=buyer_id, item_id=source.item_id,
            name=source.name, fields=dict(source.fields or {}),
            parent_design_id=source.design_id, cost=int(source.cost or 0),
        ))
    row.status = "sold"
    row.sold_to = buyer_id
    row.sold_at = utcnow()
    provenance = list(row.provenance or [])
    provenance.append({"owner": buyer_id, "at": _iso(utcnow()), "event": "sold", "price": price, "commission": commission})
    row.provenance = provenance
    db.add(database.FashionPriceHistory(ref_id=row.ref_id, kind=row.kind, price=price, source="sale"))
    db.commit()
    db.refresh(row)
    return {
        "listing": _listing_payload(row), "paid": price,
        "commission": commission, "seller_received": seller_receives,
        "wallet": transfer.get("sender_wallet"),
    }


def accept_market_offer(db: Session, seller_id: str, listing_id: str, bidder_id: str) -> Dict[str, Any]:
    peek = _listing_row(db, listing_id)
    buyer = clean_text(bidder_id, 64)
    _ensure_wallet_row(db, buyer)
    _ensure_wallet_row(db, peek.seller_id)
    mall._begin_write_transaction(db)
    row = (
        db.query(database.FashionMarketListing)
        .filter_by(listing_id=clean_text(listing_id, 64))
        .with_for_update()
        .first()
    )
    if row is None:
        db.rollback()
        raise FashionSystemError(404, "Listing not found.")
    if row.seller_id != seller_id:
        db.rollback()
        raise FashionSystemError(403, "Only the seller can accept an offer.")
    offer = (
        db.query(database.FashionMarketOffer)
        .filter_by(listing_id=row.listing_id, user_id=buyer, status="open")
        .order_by(database.FashionMarketOffer.amount.desc())
        .with_for_update()
        .first()
    )
    if offer is None:
        db.rollback()
        raise FashionSystemError(404, "No open offer from that player.")
    row.price = int(offer.amount)
    offer.status = "accepted"
    db.flush()
    try:
        return buy_listing(db, buyer, row.listing_id, _begin_tx=False)
    except Exception:
        db.rollback()
        raise


def cancel_listing(db: Session, user_id: str, listing_id: str) -> Dict[str, Any]:
    row = _listing_row(db, listing_id)
    if row.seller_id != user_id:
        raise FashionSystemError(403, "Only the seller can cancel this listing.")
    if row.status != "active":
        raise FashionSystemError(409, "That listing is already closed.")
    row.status = "cancelled"
    db.commit()
    return _listing_payload(row)


def price_history(db: Session, ref_id: str, kind: Optional[str] = None) -> Dict[str, Any]:
    q = db.query(database.FashionPriceHistory).filter_by(ref_id=clean_text(ref_id, 80))
    if kind:
        q = q.filter_by(kind=clean_text(kind, 16))
    rows = q.order_by(database.FashionPriceHistory.created_at.asc()).all()
    prices = [int(row.price) for row in rows]
    return {
        "ref_id": clean_text(ref_id, 80),
        "points": [
            {"price": int(row.price), "source": row.source, "at": _iso(row.created_at)}
            for row in rows
        ],
        "count": len(prices),
        "low": min(prices) if prices else 0,
        "high": max(prices) if prices else 0,
        "average": round(sum(prices) / len(prices), 1) if prices else 0,
    }


def add_wishlist(db: Session, user_id: str, ref_id: str, kind: Any = "item", alert_price: Any = 0) -> Dict[str, Any]:
    reference = clean_text(ref_id, 80)
    if not reference:
        raise FashionSystemError(422, "Choose something to watch.")
    kind_value = enum_value(kind, ("item", "design"), "kind", "item")
    row = db.query(database.FashionWishlist).filter_by(user_id=user_id, ref_id=reference, kind=kind_value).first()
    if row is None:
        row = database.FashionWishlist(
            user_id=user_id, ref_id=reference, kind=kind_value,
            alert_price=bounded_int(alert_price, 0, 0, 10_000_000),
        )
        db.add(row)
    else:
        row.alert_price = bounded_int(alert_price, row.alert_price, 0, 10_000_000)
    db.commit()
    db.refresh(row)
    return {"ref_id": row.ref_id, "kind": row.kind, "alert_price": int(row.alert_price)}


def list_wishlist(db: Session, user_id: str) -> Dict[str, Any]:
    rows = db.query(database.FashionWishlist).filter_by(user_id=user_id).all()
    alerts = []
    for row in rows:
        cheapest = (
            db.query(database.FashionMarketListing)
            .filter_by(ref_id=row.ref_id, status="active")
            .order_by(database.FashionMarketListing.price.asc())
            .first()
        )
        if cheapest is not None and int(row.alert_price or 0) > 0 and int(cheapest.price) <= int(row.alert_price):
            alerts.append({"ref_id": row.ref_id, "listing_id": cheapest.listing_id, "price": int(cheapest.price)})
    return {
        "entries": [
            {"ref_id": row.ref_id, "kind": row.kind, "alert_price": int(row.alert_price), "added_at": _iso(row.created_at)}
            for row in rows
        ],
        "alerts": alerts,
    }


def remove_wishlist(db: Session, user_id: str, ref_id: str) -> Dict[str, Any]:
    row = db.query(database.FashionWishlist).filter_by(user_id=user_id, ref_id=clean_text(ref_id, 80)).first()
    if row is None:
        raise FashionSystemError(404, "Not on your wishlist.")
    db.delete(row)
    db.commit()
    return {"removed": ref_id}


def report_counterfeit(
    db: Session,
    user_id: str,
    *,
    target_kind: Any = "listing",
    target_id: Any,
    reason: Any = "counterfeit",
    details: Any = None,
) -> Dict[str, Any]:
    target = clean_text(target_id, 80)
    if not target:
        raise FashionSystemError(422, "Choose what you are reporting.")
    duplicate = db.query(database.FashionReport).filter_by(
        reporter_id=user_id, target_id=target, status="open",
    ).first()
    if duplicate is not None:
        raise FashionSystemError(409, "You already reported that; moderation will review it.")
    row = database.FashionReport(
        report_id=_new_id("rep"),
        reporter_id=user_id,
        target_kind=enum_value(target_kind, ("listing", "design", "item", "post", "brand"), "target_kind", "listing"),
        target_id=target,
        reason=enum_value(reason, ("counterfeit", "stolen", "ip", "inappropriate", "fraud"), "reason", "counterfeit"),
        details=details if isinstance(details, dict) else {},
    )
    db.add(row)
    db.commit()
    return {"report_id": row.report_id, "target_id": row.target_id, "status": row.status}


def _report_payload(row: database.FashionReport) -> Dict[str, Any]:
    return {
        "report_id": row.report_id, "reporter_id": row.reporter_id,
        "target_kind": row.target_kind, "target_id": row.target_id,
        "reason": row.reason, "details": dict(row.details or {}),
        "status": row.status, "created_at": _iso(row.created_at),
    }


def request_refund(db: Session, user_id: str, listing_id: str, reason: Any = "") -> Dict[str, Any]:
    """Open a refund dispute for something you bought on the marketplace."""
    listing = _listing_row(db, listing_id)
    if listing.sold_to != user_id:
        raise FashionSystemError(403, "Only the buyer can request a refund for that listing.")
    duplicate = db.query(database.FashionReport).filter_by(
        reporter_id=user_id, target_id=listing.listing_id, status="open",
    ).first()
    if duplicate is not None:
        raise FashionSystemError(409, "You already have an open dispute for that listing.")
    row = database.FashionReport(
        report_id=_new_id("rep"),
        reporter_id=user_id,
        target_kind="listing",
        target_id=listing.listing_id,
        reason="fraud",
        details={"request": "refund", "note": clean_text(reason, 300), "price": int(listing.price or 0)},
    )
    db.add(row)
    db.commit()
    return _report_payload(row)


def resolve_dispute(
    db: Session,
    moderator_id: str,
    report_id: str,
    *,
    outcome: Any = "upheld",
    refund_amount: Any = 0,
    notes: Any = "",
) -> Dict[str, Any]:
    """Resolve a dispute. Refunds are validated and reverse the sale safely."""
    from ... import permissions

    row = db.query(database.FashionReport).filter_by(report_id=clean_text(report_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Report not found")
    if row.status != "open":
        raise FashionSystemError(409, "That dispute is already resolved.")
    if not permissions.user_is_admin(db, moderator_id):
        raise FashionSystemError(403, "Only a moderator can resolve disputes.")
    decision = enum_value(outcome, ("upheld", "rejected", "refunded", "warned", "removed"), "outcome", "upheld")
    mall._begin_write_transaction(db)
    row = (
        db.query(database.FashionReport)
        .filter_by(report_id=clean_text(report_id, 64))
        .with_for_update()
        .first()
    )
    if row is None:
        db.rollback()
        raise FashionSystemError(404, "Report not found")
    if row.status != "open":
        db.rollback()
        raise FashionSystemError(409, "That dispute is already resolved.")
    details = dict(row.details or {})
    refunded = 0
    if decision == "refunded":
        listing = db.query(database.FashionMarketListing).filter_by(listing_id=row.target_id).first()
        if listing is None:
            raise FashionSystemError(404, "The disputed listing no longer exists.")
        buyer = listing.sold_to
        if not buyer:
            raise FashionSystemError(409, "That listing was never sold; there is nothing to refund.")
        ceiling = int(listing.price or 0)
        refunded = bounded_int(refund_amount, ceiling, 0, ceiling)
        if refunded <= 0:
            raise FashionSystemError(422, "A refund needs a positive amount.")
        if listing.kind == "item":
            if not inventory_service.owns(db, buyer, listing.ref_id):
                raise FashionSystemError(409, "The buyer no longer owns the piece, so it cannot be returned.")
            if not inventory_service.debit(db, buyer, listing.ref_id, 1):
                raise FashionSystemError(409, "The piece could not be returned.")
            inventory_service.grant(
                db, listing.seller_id, item_id=listing.ref_id, source="trade", kind="garment",
                name=listing.title, transaction_id=f"refund:{row.report_id}", commit=False,
            )
        _ensure_wallet_row(db, listing.seller_id)
        _ensure_wallet_row(db, buyer)
        try:
            mall.transfer_credits(
                db, sender_id=listing.seller_id, receiver_id=buyer, amount=refunded,
                kind="fashion_refund", description=f"Refund for {listing.title}"[:255],
                idempotency_key=f"fashion-refund:{row.report_id}", commit=False,
            )
        except mall.MallError as exc:
            db.rollback()
            raise FashionSystemError(exc.status_code, exc.detail) from exc
        listing.status = "refunded"
    if decision in ("removed", "rejected", "warned"):
        listing = db.query(database.FashionMarketListing).filter_by(listing_id=row.target_id).first()
        if listing is not None and decision == "removed":
            listing.status = "removed"
    details.update({
        "outcome": decision, "refunded": refunded, "resolved_by": moderator_id,
        "notes": clean_text(notes, 300), "resolved_at": _iso(utcnow()),
    })
    row.details = details
    row.status = "resolved"
    db.commit()
    return _report_payload(row)


def review_asset(
    db: Session,
    moderator_id: str,
    report_id: str,
    *,
    decision: Any = "approved",
    notes: Any = "",
) -> Dict[str, Any]:
    """Moderator asset review for a reported listing/design/post."""
    from ... import permissions

    row = db.query(database.FashionReport).filter_by(report_id=clean_text(report_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Report not found")
    if row.status != "open":
        raise FashionSystemError(409, "That report is already resolved.")
    if not permissions.user_is_admin(db, moderator_id):
        raise FashionSystemError(403, "Only a moderator can review assets.")
    verdict = enum_value(decision, ("approved", "rejected", "removed"), "decision", "approved")
    if row.target_kind == "listing":
        listing = db.query(database.FashionMarketListing).filter_by(listing_id=row.target_id).first()
        if listing is not None and verdict == "removed":
            listing.status = "removed"
    if row.target_kind == "post":
        post = db.query(database.FashionPost).filter_by(post_id=row.target_id).first()
        if post is not None and verdict == "removed":
            post.status = "hidden"
    details = dict(row.details or {})
    details.update({
        "review": verdict, "reviewed_by": moderator_id,
        "review_notes": clean_text(notes, 300), "reviewed_at": _iso(utcnow()),
    })
    row.details = details
    row.status = "resolved"
    db.commit()
    return _report_payload(row)


def gift_item(
    db: Session,
    user_id: str,
    *,
    recipient_id: Any,
    item_id: Any,
    message: Any = "",
) -> Dict[str, Any]:
    """Hand one owned piece to another player. No currency is created."""
    recipient = clean_text(recipient_id, 64)
    if not recipient or recipient == user_id:
        raise FashionSystemError(422, "Choose another player to gift.")
    if db.query(database.Account).filter_by(id=recipient).first() is None:
        raise FashionSystemError(404, "That player does not exist.")
    reference = clean_text(item_id, 80)
    if not reference:
        raise FashionSystemError(422, "Choose an item to gift.")
    if not inventory_service.owns(db, user_id, reference):
        raise FashionSystemError(409, "You can only gift pieces you own.")
    listed = (
        db.query(database.FashionMarketListing)
        .filter_by(seller_id=user_id, ref_id=reference, status="active")
        .first()
    )
    if listed is not None:
        raise FashionSystemError(409, "That piece is listed for sale; cancel the listing first.")
    if not inventory_service.debit(db, user_id, reference, 1):
        db.rollback()
        raise FashionSystemError(409, "You no longer own that piece.")
    gift_id = _new_id("gift")
    inventory_service.grant(
        db, recipient, item_id=reference, source="gift", kind="garment",
        name=reference, quantity=1, transaction_id=gift_id, commit=False,
    )
    db.commit()
    return {
        "gift_id": gift_id, "item_id": reference, "from": user_id,
        "to": recipient, "message": clean_text(message, 200),
    }


def set_listing_permissions(
    db: Session,
    user_id: str,
    listing_id: str,
    permissions: Any,
) -> Dict[str, Any]:
    """Owner-controlled resale/gift/trade/auction permissions for a listing."""
    row = _listing_row(db, listing_id)
    if row.seller_id != user_id:
        raise FashionSystemError(403, "Only the seller can change listing permissions.")
    if row.status != "active":
        raise FashionSystemError(409, "Only active listings can change permissions.")
    document = dict(row.permissions or {})
    if isinstance(permissions, dict):
        for key in ("resale", "gift", "trade", "auction"):
            if key in permissions:
                document[key] = bool(permissions[key])
    row.permissions = document
    db.commit()
    return _listing_payload(row)


def hold_market_purchase(
    db: Session,
    moderator_id: str,
    listing_id: str,
    *,
    reason: Any = "",
) -> Dict[str, Any]:
    """Freeze a completed purchase while a stolen-account claim is reviewed."""
    from ... import permissions

    row = _listing_row(db, listing_id)
    if not permissions.user_is_admin(db, moderator_id):
        raise FashionSystemError(403, "Only a moderator can hold a purchase.")
    if row.status == "held":
        raise FashionSystemError(409, "That purchase is already on hold.")
    if row.status not in ("sold", "refunded"):
        raise FashionSystemError(409, "Only a completed purchase can be held.")
    provenance = list(row.provenance or [])
    provenance.append({
        "event": "held", "by": moderator_id, "reason": clean_text(reason, 300),
        "at": _iso(utcnow()),
    })
    row.provenance = provenance
    row.status = "held"
    db.commit()
    db.refresh(row)
    return _listing_payload(row)


def release_market_purchase(
    db: Session,
    moderator_id: str,
    listing_id: str,
    *,
    release: bool = True,
) -> Dict[str, Any]:
    """Release a held purchase back to sold, or mark it refunded after review."""
    from ... import permissions

    row = _listing_row(db, listing_id)
    if not permissions.user_is_admin(db, moderator_id):
        raise FashionSystemError(403, "Only a moderator can release a purchase.")
    if row.status != "held":
        raise FashionSystemError(409, "That purchase is not on hold.")
    row.status = "sold" if release else "refunded"
    provenance = list(row.provenance or [])
    provenance.append({
        "event": "released" if release else "refunded_marked",
        "by": moderator_id, "at": _iso(utcnow()),
    })
    row.provenance = provenance
    db.commit()
    db.refresh(row)
    return _listing_payload(row)
