"""Economy endpoints: gifting, trading, earn paths, admin adjustments (extracted from main.py)."""
from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException

from .. import database, economy_health, mall
from ..auth import get_current_user
from ..gateway_helpers import _raise_mall_error, _require_admin
from ..npc import friendship as npc_friendship
from ..schemas import CreditAdjustmentBody, DailyEarnBody, GiftSendBody, TradeActionBody, TradeOfferBody
from .social import _account_public, _are_friends, _create_notification, _is_blocked

logger = logging.getLogger(__name__)

router = APIRouter()

# ── Economy: gifting, trading, earn paths, admin adjustments ─────────────

@router.post("/api/economy/gift", tags=["economy"], summary="Gift credits or an owned mall item to a friend")
def economy_gift(body: GiftSendBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        receiver = db.query(database.Account).filter_by(id=body.receiver_user_id, is_active=True).first()
        if not receiver:
            raise HTTPException(status_code=404, detail="Recipient not found")
        if _is_blocked(db, auth_user_id, body.receiver_user_id):
            raise HTTPException(status_code=403, detail="Cannot gift due to block")
        if not _are_friends(db, auth_user_id, body.receiver_user_id):
            raise HTTPException(status_code=403, detail="Gifts are limited to friends")
        # A client-supplied idempotency key makes the whole gift replay-safe:
        # the gift id derives from it, so a retry returns the same receipt
        # instead of a second transfer/notification.
        if body.idempotency_key:
            gift_id = hashlib.sha256(f"{auth_user_id}:{body.idempotency_key}".encode()).hexdigest()
        else:
            gift_id = uuid.uuid4().hex
        idem = body.idempotency_key or f"gift:{gift_id}"
        if body.kind == "credits":
            if body.amount < 1:
                raise HTTPException(status_code=422, detail="Credit gift amount must be >= 1")
            transfer = mall.transfer_credits(db, sender_id=auth_user_id, receiver_id=body.receiver_user_id, amount=body.amount, kind="gift_sent", description=f"Gift to {body.receiver_user_id}", idempotency_key=idem, details={"gift_kind":"credits"})
            # Also update NPC friendship when gifting credits to a neighbour
            try:
                npc_id = body.receiver_user_id
                if npc_id in npc_friendship.PERSONAS:
                    row = db.query(database.NpcFriendship).filter_by(user_id=auth_user_id, npc_id=npc_id).first()
                    if row is None:
                        row = database.NpcFriendship(user_id=auth_user_id, npc_id=npc_id, points=0, talks=0, topics=[], seen_looks=[], memories=[])
                        db.add(row)
                    row.points = int(row.points or 0) + 1
                    row.talks = int(row.talks or 0) + 1
                    db.flush()
            except Exception:
                logger.warning("NPC friendship update failed during credit gift", exc_info=True)
            db2 = database.get_db_session()
            try:
                if db2.query(database.GiftTransfer).filter_by(gift_id=gift_id).first() is None:
                    db2.add(database.GiftTransfer(gift_id=gift_id, sender_id=auth_user_id, receiver_id=body.receiver_user_id, kind="credits", amount=body.amount, note=(body.note or "")[:240], status="completed"))
                    _create_notification(db2, body.receiver_user_id, "gift_received", "You received a gift", f"{body.amount} ORV credits", {"gift_id": gift_id, "sender_id": auth_user_id, "kind": "credits", "amount": body.amount})
                    db2.commit()
            finally:
                db2.close()
            return {"success": True, "gift_id": gift_id, "kind": "credits", "amount": body.amount, **transfer}
        # item
        if not body.product_id:
            raise HTTPException(status_code=422, detail="product_id is required for item gifts")
        transfer = mall.transfer_owned_item(db, sender_id=auth_user_id, receiver_id=body.receiver_user_id, product_id=body.product_id, qty=1, inventory_transaction_id=idem)
        # Also update NPC friendship when gifting an item to a neighbour
        try:
            npc_id = body.receiver_user_id
            if npc_id in npc_friendship.PERSONAS:
                row = db.query(database.NpcFriendship).filter_by(user_id=auth_user_id, npc_id=npc_id).first()
                if row is None:
                    row = database.NpcFriendship(user_id=auth_user_id, npc_id=npc_id, points=0, talks=0, topics=[], seen_looks=[], memories=[])
                    db.add(row)
                row.points = int(row.points or 0) + 2
                row.talks = int(row.talks or 0) + 1
                db.flush()
        except Exception:
            logger.warning("NPC friendship update failed during item gift", exc_info=True)
        db2 = database.get_db_session()
        try:
            if db2.query(database.GiftTransfer).filter_by(gift_id=gift_id).first() is None:
                db2.add(database.GiftTransfer(gift_id=gift_id, sender_id=auth_user_id, receiver_id=body.receiver_user_id, kind="item", amount=1, product_id=body.product_id, note=(body.note or "")[:240], status="completed"))
                _create_notification(db2, body.receiver_user_id, "gift_received", "You received a gift", f"Item: {body.product_id}", {"gift_id": gift_id, "sender_id": auth_user_id, "kind": "item", "product_id": body.product_id})
                db2.commit()
        finally:
            db2.close()
        return {"success": True, "gift_id": gift_id, "kind": "item", "product_id": body.product_id, **transfer}
    except HTTPException:
        raise
    except mall.MallError as e:
        _raise_mall_error(e)
    finally:
        db.close()


@router.get("/api/economy/gifts", tags=["economy"], summary="List sent/received gifts")
def economy_list_gifts(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.GiftTransfer).filter((database.GiftTransfer.sender_id == auth_user_id) | (database.GiftTransfer.receiver_id == auth_user_id)).order_by(database.GiftTransfer.id.desc()).limit(100).all()
        return {"gifts": [{
            "gift_id": r.gift_id, "sender_id": r.sender_id, "receiver_id": r.receiver_id, "kind": r.kind, "amount": r.amount,
            "product_id": r.product_id, "note": r.note, "status": r.status, "created_at": r.created_at.isoformat() if r.created_at else None,
            "sender": _account_public(db, r.sender_id), "receiver": _account_public(db, r.receiver_id),
        } for r in rows]}
    finally:
        db.close()


@router.post("/api/economy/trades", tags=["economy"], summary="Create a trade offer for a friend")
def economy_create_trade(body: TradeOfferBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        if body.receiver_user_id == auth_user_id:
            raise HTTPException(status_code=422, detail="Cannot trade with yourself")
        if not _are_friends(db, auth_user_id, body.receiver_user_id):
            raise HTTPException(status_code=403, detail="Trades are limited to friends")
        if _is_blocked(db, auth_user_id, body.receiver_user_id):
            raise HTTPException(status_code=403, detail="Cannot trade due to block")
        if body.offer_credits == 0 and body.request_credits == 0 and not body.offer_items and not body.request_items:
            raise HTTPException(status_code=422, detail="Trade must include credits or items")
        trade = database.TradeOffer(
            trade_id=uuid.uuid4().hex,
            sender_id=auth_user_id,
            receiver_id=body.receiver_user_id,
            offer_credits=body.offer_credits,
            offer_items=[i.model_dump() for i in body.offer_items],
            request_credits=body.request_credits,
            request_items=[i.model_dump() for i in body.request_items],
            note=(body.note or "")[:240],
            status="pending",
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
        )
        db.add(trade)
        db.flush()
        _create_notification(db, body.receiver_user_id, "trade_offer", "New trade offer", body.note or "", {"trade_id": trade.trade_id, "sender_id": auth_user_id})
        db.commit()
        return {"success": True, "trade_id": trade.trade_id}
    except HTTPException:
        db.rollback(); raise
    except Exception as e:
        db.rollback()
        logger.exception("Failed to create trade")
        raise HTTPException(status_code=500, detail="Failed to create trade") from e
    finally:
        db.close()


@router.get("/api/economy/trades", tags=["economy"], summary="List trade offers")
def economy_list_trades(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.TradeOffer).filter((database.TradeOffer.sender_id == auth_user_id) | (database.TradeOffer.receiver_id == auth_user_id)).order_by(database.TradeOffer.id.desc()).limit(100).all()
        def pack(r):
            return {
                "trade_id": r.trade_id, "sender_id": r.sender_id, "receiver_id": r.receiver_id,
                "offer_credits": r.offer_credits, "offer_items": r.offer_items or [], "request_credits": r.request_credits, "request_items": r.request_items or [],
                "note": r.note, "status": r.status, "created_at": r.created_at.isoformat() if r.created_at else None,
                "expires_at": r.expires_at.isoformat() if getattr(r, "expires_at", None) else None,
                "sender": _account_public(db, r.sender_id), "receiver": _account_public(db, r.receiver_id),
            }
        return {"trades": [pack(r) for r in rows]}
    finally:
        db.close()


@router.post("/api/economy/trades/accept", tags=["economy"], summary="Accept a trade offer")
def economy_accept_trade(body: TradeActionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = mall.execute_trade(db, trade_id=body.trade_id, receiver_id=auth_user_id)
        trade = db.query(database.TradeOffer).filter_by(trade_id=body.trade_id).first()
        if trade is not None:
            _create_notification(db, trade.sender_id, "trade_accepted", "Trade accepted", "", {"trade_id": body.trade_id})
            db.commit()
        return {"success": True, "trade_id": body.trade_id, "status": "accepted",
                "sender_wallet": result["sender_wallet"], "receiver_wallet": result["receiver_wallet"]}
    except mall.MallError as e:
        _raise_mall_error(e)
    finally:
        db.close()


@router.post("/api/economy/trades/decline", tags=["economy"], summary="Decline a trade offer")
def economy_decline_trade(body: TradeActionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        trade = db.query(database.TradeOffer).filter_by(trade_id=body.trade_id, receiver_id=auth_user_id, status="pending").first()
        if not trade:
            raise HTTPException(status_code=404, detail="Trade not found")
        trade.status = "declined"
        db.commit()
        return {"success": True}
    finally:
        db.close()


@router.post("/api/economy/trades/cancel", tags=["economy"], summary="Cancel a trade offer")
def economy_cancel_trade(body: TradeActionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        trade = db.query(database.TradeOffer).filter_by(trade_id=body.trade_id, sender_id=auth_user_id, status="pending").first()
        if not trade:
            raise HTTPException(status_code=404, detail="Trade not found")
        trade.status = "cancelled"
        db.commit()
        return {"success": True}
    finally:
        db.close()


@router.post("/api/economy/daily-claim", tags=["economy"], summary="Claim a daily social/visit credit reward")
def economy_daily_claim(body: DailyEarnBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        # The idempotency key is derived server-side: a client-supplied key would
        # let the same reward be claimed repeatedly under fresh keys.
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        key = f"daily:{auth_user_id}:{today}"
        amount = 25
        result = mall.apply_credit_delta(db, auth_user_id, amount=amount, kind="earn_daily", description="Daily visit reward", idempotency_key=key, details={"date": today})
        # Record economic event
        mall.record_economic_event(
            db, auth_user_id,
            event_type=mall.ECONOMY_LOG_GRANT,
            amount=amount,
            description="Daily visit reward",
            details={"date": today, "reward_type": "daily"},
            dedupe_key=key,
        )
        return {"success": True, "amount": amount, "date": today, **result}
    except mall.MallError as e:
        _raise_mall_error(e)
    finally:
        db.close()


@router.post("/api/economy/weekly-claim", tags=["economy"], summary="Claim a weekly social credit reward")
def economy_weekly_claim(body: DailyEarnBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        this_week = datetime.now(timezone.utc).strftime("%Y-%W")
        key = f"weekly:{auth_user_id}:{this_week}"
        amount = 100
        result = mall.apply_credit_delta(db, auth_user_id, amount=amount, kind="earn_weekly", description="Weekly visit reward", idempotency_key=key, details={"week": this_week})
        # Record economic event
        mall.record_economic_event(
            db, auth_user_id,
            event_type=mall.ECONOMY_LOG_GRANT,
            amount=amount,
            description="Weekly visit reward",
            details={"week": this_week, "reward_type": "weekly"},
            dedupe_key=key,
        )
        return {"success": True, "amount": amount, "week": this_week, **result}
    except mall.MallError as e:
        _raise_mall_error(e)
    finally:
        db.close()


@router.get("/api/economy/health", tags=["economy"], summary="Admin economy health, flows and exploit signals")
def economy_health_snapshot(window_days: int = 7, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    _require_admin(auth_user_id)
    db = database.get_db_session()
    try:
        return {"success": True, **economy_health.snapshot(db, window_days=window_days)}
    finally:
        db.close()


@router.post("/api/economy/admin/adjust-credits", tags=["economy"], summary="Admin credit adjustment/refund (append-only ledger)")
def economy_admin_adjust_credits(body: CreditAdjustmentBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    _require_admin(auth_user_id)
    db = database.get_db_session()
    try:
        target = db.query(database.Account).filter_by(id=body.user_id, is_active=True).first()
        if not target:
            raise HTTPException(status_code=404, detail="User not found")
        kind = body.kind
        desc = f"{kind}: {body.reason}".strip()
        result = mall.apply_credit_delta(db, body.user_id, amount=body.amount, kind=kind, description=desc, idempotency_key=body.idempotency_key, details={"reason": body.reason, "admin_user_id": auth_user_id})
        return {"success": True, "user_id": body.user_id, "amount": body.amount, "kind": kind, **result}
    except mall.MallError as e:
        _raise_mall_error(e)
    finally:
        db.close()


