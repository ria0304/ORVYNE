"""Marketplace refunds and disputes: ledger reversal, ownership revocation."""

from __future__ import annotations

import pytest
import sqlalchemy
from app import auth, database
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

SCENE = {
    "theme": "coastal",
    "lighting": {"preset": "evening", "intensity": 1.2},
    "objects": [
        {
            "asset_id": "sofa-modern",
            "position": {"x": 1, "y": 0, "z": 2},
            "rotation": {"x": 0, "y": 90, "z": 0},
            "scale": {"x": 1, "y": 1, "z": 1},
            "color": "#aabbcc",
        }
    ],
}


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'refunds.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    client = TestClient(app)
    yield client
    client.close()
    engine.dispose()


def auth_headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def credits(client, headers) -> int:
    return client.get("/api/mall/wallet", headers=headers).json()["wallet"]["credits"]


def _listed_creation(client, seller_headers, price: int = 25) -> tuple[str, str, str]:
    creation = client.post(
        "/api/creations",
        headers=seller_headers,
        json={
            "kind": "environment",
            "title": "Harbour studio",
            "description": "A calm studio",
            "data": SCENE,
            "visibility": "private",
        },
    ).json()
    creation_id = creation["creation_id"]
    listing = client.post(
        "/api/marketplace/listings",
        headers=seller_headers,
        json={"creation_id": creation_id, "category": "home-designs", "price_credits": price},
    )
    assert listing.status_code == 201, listing.text
    listing_id = listing.json()["listing_id"]
    approved = client.post(
        f"/api/marketplace/listings/{listing_id}/moderate",
        headers=auth_headers("refund-admin"),
        json={"decision": "approve", "reason": "Looks good"},
    )
    assert approved.status_code == 200, approved.text
    return creation_id, listing_id, creation_id


def _purchase(client, buyer_headers, listing_id: str) -> dict:
    res = client.post(f"/api/marketplace/listings/{listing_id}/purchase", headers=buyer_headers)
    assert res.status_code == 200, res.text
    return res.json()


def test_approved_refund_returns_credits_and_revokes_ownership(isolated_client, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "refund-admin")
    seller, buyer = auth_headers("refund-seller"), auth_headers("refund-buyer")
    creation_id, listing_id, _ = _listed_creation(isolated_client, seller, price=25)

    seller_before = credits(isolated_client, seller)
    buyer_before = credits(isolated_client, buyer)
    purchase = _purchase(isolated_client, buyer, listing_id)
    purchase_id = purchase["purchase_id"]
    assert credits(isolated_client, buyer) == buyer_before - 25
    assert credits(isolated_client, seller) == seller_before + 25

    # The buyer owns the creation and can open it.
    owned = isolated_client.get("/api/marketplace/owned", headers=buyer).json()["owned"]
    assert [row["purchase_id"] for row in owned] == [purchase_id]
    assert isolated_client.get(f"/api/creations/{creation_id}", headers=buyer).status_code == 200
    inventory = isolated_client.get("/api/inventory", headers=buyer).json()["items"]
    assert any(item["item_id"] == f"creation:{creation_id}" for item in inventory)

    # Request a refund; it starts pending and nothing moves yet.
    requested = isolated_client.post(
        f"/api/marketplace/purchases/{purchase_id}/refund",
        headers=buyer,
        json={"reason": "Not what I expected"},
    )
    assert requested.status_code == 200, requested.text
    body = requested.json()
    assert body["status"] == "pending" and body["amount"] == 25
    refund_id = body["refund_id"]
    assert credits(isolated_client, buyer) == buyer_before - 25
    listed = isolated_client.get("/api/marketplace/refunds", headers=buyer).json()
    assert [row["refund_id"] for row in listed["refunds"]] == [refund_id]

    # A second request for the same purchase is rejected.
    duplicate = isolated_client.post(
        f"/api/marketplace/purchases/{purchase_id}/refund", headers=buyer, json={"reason": "again"},
    )
    assert duplicate.status_code == 409

    # A non-admin cannot resolve the dispute.
    forbidden = isolated_client.post(
        f"/api/marketplace/refunds/{refund_id}/resolve",
        headers=buyer,
        json={"decision": "approve"},
    )
    assert forbidden.status_code == 403

    approved = isolated_client.post(
        f"/api/marketplace/refunds/{refund_id}/resolve",
        headers=auth_headers("refund-admin"),
        json={"decision": "approve", "reason": "Approved"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"
    assert approved.json()["refund_transaction_id"] is not None

    # Credits are back where they started, with ledger entries on both sides.
    assert credits(isolated_client, buyer) == buyer_before
    assert credits(isolated_client, seller) == seller_before
    buyer_ledger = isolated_client.get("/api/mall/transactions", headers=buyer).json()
    seller_ledger = isolated_client.get("/api/mall/transactions", headers=seller).json()
    assert any(tx.get("type") == "marketplace_refund" for tx in _transactions(buyer_ledger))
    assert any(tx.get("type") == "marketplace_refund" for tx in _transactions(seller_ledger))

    # Ownership and access were revoked, and the listing can be sold again.
    assert isolated_client.get("/api/marketplace/owned", headers=buyer).json()["owned"] == []
    assert isolated_client.get(f"/api/creations/{creation_id}", headers=buyer).status_code == 403
    inventory = isolated_client.get("/api/inventory", headers=buyer).json()["items"]
    assert not any(item["item_id"] == f"creation:{creation_id}" for item in inventory)
    detail = isolated_client.get(f"/api/marketplace/listings/{listing_id}", headers=buyer).json()
    assert detail["purchased"] is False
    assert detail["purchase_count"] == 0

    # Resolving twice is refused, and a fresh purchase works again.
    again = isolated_client.post(
        f"/api/marketplace/refunds/{refund_id}/resolve",
        headers=auth_headers("refund-admin"),
        json={"decision": "approve"},
    )
    assert again.status_code == 409
    repurchase = isolated_client.post(f"/api/marketplace/listings/{listing_id}/purchase", headers=buyer)
    assert repurchase.status_code == 200, repurchase.text
    assert credits(isolated_client, buyer) == buyer_before - 25


def _transactions(body) -> list[dict]:
    if isinstance(body, list):
        return body
    for key in ("transactions", "items", "ledger"):
        if isinstance(body.get(key), list):
            return body[key]
    return []


def test_rejected_refund_keeps_ownership_and_credits(isolated_client, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "refund-admin")
    seller, buyer = auth_headers("rej-seller"), auth_headers("rej-buyer")
    creation_id, listing_id, _ = _listed_creation(isolated_client, seller, price=15)
    purchase = _purchase(isolated_client, buyer, listing_id)
    buyer_after_purchase = credits(isolated_client, buyer)
    requested = isolated_client.post(
        f"/api/marketplace/purchases/{purchase['purchase_id']}/refund",
        headers=buyer,
        json={"reason": "Changed my mind"},
    )
    assert requested.status_code == 200, requested.text

    rejected = isolated_client.post(
        f"/api/marketplace/refunds/{requested.json()['refund_id']}/resolve",
        headers=auth_headers("refund-admin"),
        json={"decision": "reject", "reason": "Digital goods already used"},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"

    # Ownership, access, inventory and credits are untouched.
    assert credits(isolated_client, buyer) == buyer_after_purchase
    assert isolated_client.get(f"/api/creations/{creation_id}", headers=buyer).status_code == 200
    owned = isolated_client.get("/api/marketplace/owned", headers=buyer).json()["owned"]
    assert [row["purchase_id"] for row in owned] == [purchase["purchase_id"]]
    inventory = isolated_client.get("/api/inventory", headers=buyer).json()["items"]
    assert any(item["item_id"] == f"creation:{creation_id}" for item in inventory)


def test_refund_request_ownership_and_unknowns_are_rejected(isolated_client, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "refund-admin")
    seller, buyer, stranger = auth_headers("own-seller"), auth_headers("own-buyer"), auth_headers("own-stranger")
    _creation_id, listing_id, _ = _listed_creation(isolated_client, seller, price=10)
    purchase = _purchase(isolated_client, buyer, listing_id)

    # Another user cannot request a refund for someone else's purchase.
    stolen = isolated_client.post(
        f"/api/marketplace/purchases/{purchase['purchase_id']}/refund",
        headers=stranger,
        json={"reason": "mine now"},
    )
    assert stolen.status_code == 404
    ghost = isolated_client.post(
        "/api/marketplace/purchases/buy_does_not_exist/refund",
        headers=buyer,
        json={"reason": "?"},
    )
    assert ghost.status_code == 404
    assert isolated_client.post(
        "/api/marketplace/refunds/ref_missing/resolve",
        headers=auth_headers("refund-admin"),
        json={"decision": "approve"},
    ).status_code == 404

    # Admin approval fails safely if the seller no longer holds the credits.
    requested = isolated_client.post(
        f"/api/marketplace/purchases/{purchase['purchase_id']}/refund",
        headers=buyer,
        json={"reason": "please"},
    )
    assert requested.status_code == 200
    refund_id = requested.json()["refund_id"]
    session = database.SessionLocal()
    try:
        wallet = session.query(database.MallWallets).filter_by(user_id="own-seller").one()
        wallet.credits = 0
        session.commit()
    finally:
        session.close()
    failed = isolated_client.post(
        f"/api/marketplace/refunds/{refund_id}/resolve",
        headers=auth_headers("refund-admin"),
        json={"decision": "approve"},
    )
    assert failed.status_code == 409
    # The request stays pending and ownership is unchanged.
    refunds = isolated_client.get("/api/marketplace/refunds", headers=buyer).json()["refunds"]
    assert refunds[0]["status"] == "pending"
    assert isolated_client.get(f"/api/creations/{purchase['creation_id']}", headers=buyer).status_code == 200
