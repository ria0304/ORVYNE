"""Shared fixtures for the Fashion System 2.0 test modules."""

from __future__ import annotations

import uuid

from app import database, mall
from app.services import inventory_service


def make_account(db, user_id: str) -> None:
    if db.query(database.Account).filter_by(id=user_id).first() is None:
        db.add(database.Account(
            id=user_id,
            email=f"{user_id}@example.invalid",
            full_name=user_id,
            username=user_id,
            password_hash="x",
        ))
        db.commit()


def make_item(item_id: str, category: str = "top", colour: str = "#112233", **extra):
    document = {"item_id": item_id, "name": item_id, "category": category, "color": colour}
    document.update(extra)
    return document


def grant_item(
    db,
    user_id: str,
    item_id: str,
    *,
    category: str = "top",
    colour: str = "#112233",
    brand: str = "",
    price: int = 0,
    rarity: str = "common",
    quantity: int = 1,
):
    return inventory_service.grant(
        db,
        user_id,
        item_id=item_id,
        source="mall",
        kind="garment",
        name=item_id,
        quantity=quantity,
        appearance={"category": category, "color": colour},
        details={"brand": brand, "price": price, "rarity": rarity},
        transaction_id=f"tx:{user_id}:{item_id}:{uuid.uuid4().hex[:8]}",
        commit=True,
    )


def seed_wallet(db, user_id: str, amount: int = 1000):
    mall.apply_credit_delta(
        db, user_id, amount=amount, kind="test_seed", description="seed",
        idempotency_key=f"seed:{user_id}:{uuid.uuid4().hex}",
    )
    return mall.get_wallet(db, user_id)
