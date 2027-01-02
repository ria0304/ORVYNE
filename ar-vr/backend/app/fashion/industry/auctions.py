"""Auction lots attached to fashion events.

An event host can put an active marketplace listing up for auction with a
reserve price. Bids are recorded on the lot; closing settles the winning bid
through the same marketplace purchase path, so item ownership and credits can
never move twice.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ... import database, permissions
from ..common import FashionSystemError, bounded_int, clean_text, utcnow
from .marketplace import buy_listing
from .support import _iso, _new_id


def _lot_payload(row: database.FashionAuctionLot) -> Dict[str, Any]:
    return {
        "lot_id": row.lot_id, "event_id": row.event_id, "listing_id": row.listing_id,
        "seller_id": row.seller_id, "reserve_price": int(row.reserve_price or 0),
        "highest_bid": int(row.highest_bid or 0), "highest_bidder": row.highest_bidder,
        "status": row.status, "closed_at": _iso(row.closed_at),
        "created_at": _iso(row.created_at),
    }


def _lot_row(db: Session, lot_id: str) -> database.FashionAuctionLot:
    row = db.query(database.FashionAuctionLot).filter_by(lot_id=clean_text(lot_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Auction lot not found")
    return row


def _event_row(db: Session, event_id: str) -> database.FashionEvent:
    row = db.query(database.FashionEvent).filter_by(event_id=clean_text(event_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Fashion event not found")
    return row


def create_auction_lot(
    db: Session,
    user_id: str,
    *,
    event_id: str,
    listing_id: str,
    reserve_price: Any = 0,
) -> Dict[str, Any]:
    event = _event_row(db, event_id)
    if event.host_id != user_id and not permissions.user_is_admin(db, user_id):
        raise FashionSystemError(403, "Only the event host can add auction lots.")
    listing = db.query(database.FashionMarketListing).filter_by(listing_id=clean_text(listing_id, 64)).first()
    if listing is None:
        raise FashionSystemError(404, "Listing not found")
    if listing.seller_id != user_id and not permissions.user_is_admin(db, user_id):
        raise FashionSystemError(403, "You can only auction your own listing.")
    if listing.status != "active":
        raise FashionSystemError(409, "That listing is not active.")
    existing = db.query(database.FashionAuctionLot).filter_by(
        event_id=event.event_id, listing_id=listing.listing_id, status="open",
    ).first()
    if existing is not None:
        raise FashionSystemError(409, "That listing is already in this auction.")
    row = database.FashionAuctionLot(
        lot_id=_new_id("lot"),
        event_id=event.event_id,
        listing_id=listing.listing_id,
        seller_id=listing.seller_id,
        reserve_price=bounded_int(reserve_price, int(listing.price or 0), 0, 10_000_000),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _lot_payload(row)


def bid_auction(db: Session, user_id: str, lot_id: str, amount: Any) -> Dict[str, Any]:
    row = _lot_row(db, lot_id)
    if row.status != "open":
        raise FashionSystemError(409, "That lot is closed.")
    if row.seller_id == user_id:
        raise FashionSystemError(422, "You cannot bid on your own lot.")
    bid = bounded_int(amount, 0, 1, 10_000_000)
    if bid < int(row.reserve_price or 0):
        raise FashionSystemError(409, f"The reserve is {int(row.reserve_price or 0)}.")
    if bid <= int(row.highest_bid or 0):
        raise FashionSystemError(409, f"The current bid is {int(row.highest_bid or 0)}; bid higher.")
    row.highest_bid = bid
    row.highest_bidder = user_id
    db.commit()
    db.refresh(row)
    return _lot_payload(row)


def close_auction(db: Session, user_id: str, lot_id: str) -> Dict[str, Any]:
    row = _lot_row(db, lot_id)
    event = _event_row(db, row.event_id)
    if event.host_id != user_id and not permissions.user_is_admin(db, user_id):
        raise FashionSystemError(403, "Only the event host can close this auction.")
    if row.status != "open":
        raise FashionSystemError(409, "That lot is already closed.")
    settlement: Optional[Dict[str, Any]] = None
    if row.highest_bidder and int(row.highest_bid or 0) >= int(row.reserve_price or 0):
        listing = db.query(database.FashionMarketListing).filter_by(listing_id=row.listing_id).first()
        if listing is None or listing.status != "active":
            raise FashionSystemError(409, "The underlying listing is no longer available.")
        listing.price = int(row.highest_bid)
        db.flush()
        try:
            settlement = buy_listing(db, row.highest_bidder, listing.listing_id)
        except Exception:
            db.rollback()
            raise
        row.status = "sold"
    else:
        row.status = "unsold"
    row.closed_at = utcnow()
    db.commit()
    db.refresh(row)
    return {"lot": _lot_payload(row), "settlement": settlement}


def list_auction_lots(
    db: Session,
    *,
    event_id: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    q = db.query(database.FashionAuctionLot)
    if event_id:
        q = q.filter_by(event_id=clean_text(event_id, 64))
    if status:
        q = q.filter_by(status=clean_text(status, 16))
    rows = q.order_by(database.FashionAuctionLot.created_at.desc()).limit(max(1, min(limit, 100))).all()
    return [_lot_payload(row) for row in rows]
