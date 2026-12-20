"""Shared helpers for the fashion industry services."""
from __future__ import annotations

import uuid
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from ... import database, mall
from ..common import FashionSystemError


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:16]}"


def _iso(value: Any) -> Optional[str]:
    return value.isoformat() if value is not None else None


def _day(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def _ensure_wallet_row(db: Session, user_id: str) -> None:
    """Create a wallet row without committing the caller's transaction."""
    if db.query(database.MallWallets).filter_by(user_id=user_id).first() is not None:
        return
    db.add(database.MallWallets(
        user_id=user_id,
        credits=int(mall.INITIAL_CREDITS),
        currency="ORV",
        stock=dict(mall.INITIAL_STOCK),
        owned={},
        version=0,
    ))
    db.flush()


def _settle_credits(db: Session, buyer_id: str, seller_id: str, amount: int, description: str, key: str) -> Dict[str, Any]:
    _ensure_wallet_row(db, buyer_id)
    _ensure_wallet_row(db, seller_id)
    try:
        return mall.transfer_credits(
            db, sender_id=buyer_id, receiver_id=seller_id, amount=amount,
            kind="fashion_retail", description=description[:255],
            idempotency_key=key, commit=False,
        )
    except mall.MallError as exc:
        db.rollback()
        raise FashionSystemError(exc.status_code, exc.detail) from exc
