"""Marketplace listing edits: owner-only price and terms updates in real time."""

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
        f"sqlite:///{tmp_path / 'listing-updates.db'}",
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
    engine.dispose()


def auth_headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def credits(client, headers) -> int:
    return client.get("/api/mall/wallet", headers=headers).json()["wallet"]["credits"]


def _publish(client, seller_headers, price: int = 25) -> str:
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
    )
    assert creation.status_code == 201, creation.text
    listing = client.post(
        "/api/marketplace/listings",
        headers=seller_headers,
        json={
            "creation_id": creation.json()["creation_id"],
            "category": "home-designs",
            "price_credits": price,
        },
    )
    assert listing.status_code == 201, listing.text
    return listing.json()["listing_id"]


def _approve(client, listing_id: str) -> None:
    res = client.post(
        f"/api/marketplace/listings/{listing_id}/moderate",
        headers=auth_headers("listing-admin"),
        json={"decision": "approve", "reason": "Looks good"},
    )
    assert res.status_code == 200, res.text


def test_seller_can_edit_price_and_terms_and_buyers_see_new_price(isolated_client, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "listing-admin")
    client = isolated_client
    seller, buyer = auth_headers("edit-seller"), auth_headers("edit-buyer")
    listing_id = _publish(client, seller, price=25)
    _approve(client, listing_id)

    # Pending edits are visible on "my listings" before approval too.
    pending = client.get("/api/marketplace/my-listings", headers=seller)
    assert pending.status_code == 200
    assert [row["listing_id"] for row in pending.json()["listings"]] == [listing_id]

    edited = client.patch(
        f"/api/marketplace/listings/{listing_id}",
        headers=seller,
        json={"title": "Harbour studio deluxe", "price_credits": 40, "category": "furniture",
              "description": "Now with a view"},
    )
    assert edited.status_code == 200, edited.text
    body = edited.json()
    assert body["title"] == "Harbour studio deluxe"
    assert body["price_credits"] == 40
    assert body["category"] == "furniture"
    assert body["description"] == "Now with a view"

    # Buyers see the new terms and pay the new price.
    found = client.get("/api/marketplace/listings", headers=buyer, params={"q": "deluxe"}).json()
    assert [row["listing_id"] for row in found["listings"]] == [listing_id]
    assert found["listings"][0]["price_credits"] == 40
    assert found["listings"][0]["mine"] is False

    before = credits(client, buyer)
    bought = client.post(f"/api/marketplace/listings/{listing_id}/purchase", headers=buyer)
    assert bought.status_code == 200, bought.text
    assert bought.json()["price_credits"] == 40
    assert credits(client, buyer) == before - 40


def test_listing_edit_rejects_non_sellers_bad_values_and_closed_listings(isolated_client, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "listing-admin")
    client = isolated_client
    seller, buyer = auth_headers("edit-seller"), auth_headers("edit-buyer")
    listing_id = _publish(client, seller, price=25)

    # Someone else cannot edit the listing.
    other = client.patch(
        f"/api/marketplace/listings/{listing_id}", headers=buyer, json={"price_credits": 1},
    )
    assert other.status_code == 403

    # Bad values are rejected.
    assert client.patch(
        f"/api/marketplace/listings/{listing_id}", headers=seller, json={"price_credits": 0},
    ).status_code == 422
    assert client.patch(
        f"/api/marketplace/listings/{listing_id}", headers=seller, json={"price_credits": 999999},
    ).status_code == 422
    assert client.patch(
        f"/api/marketplace/listings/{listing_id}", headers=seller, json={"title": "   "},
    ).status_code == 422
    assert client.patch(
        f"/api/marketplace/listings/{listing_id}", headers=seller, json={"category": "weapons"},
    ).status_code == 422
    assert client.patch(
        f"/api/marketplace/listings/{listing_id}", headers=seller, json={},
    ).status_code == 422

    # A seller can edit a pending listing before approval.
    before_approval = client.patch(
        f"/api/marketplace/listings/{listing_id}", headers=seller, json={"price_credits": 30},
    )
    assert before_approval.status_code == 200, before_approval.text

    # Once delisted, the terms can no longer change.
    _approve(client, listing_id)
    delisted = client.post(f"/api/marketplace/listings/{listing_id}/delist", headers=seller)
    assert delisted.status_code == 200, delisted.text
    closed = client.patch(
        f"/api/marketplace/listings/{listing_id}", headers=seller, json={"price_credits": 10},
    )
    assert closed.status_code == 409

    # Unknown listings are 404.
    missing = client.patch(
        "/api/marketplace/listings/lst_missing", headers=seller, json={"price_credits": 10},
    )
    assert missing.status_code == 404
