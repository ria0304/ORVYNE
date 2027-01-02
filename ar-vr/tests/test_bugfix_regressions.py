from __future__ import annotations

from datetime import datetime, timezone

import pytest
import sqlalchemy
from app import auth, config, database
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'bugfix.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    client = TestClient(app, raise_server_exceptions=False)
    yield client
    client.close()
    engine.dispose()


def auth_headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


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


def _publish_listing(client: TestClient, seller_headers: dict[str, str], *, price: int = 25) -> str:
    creation = client.post(
        "/api/creations",
        headers=seller_headers,
        json={"kind": "environment", "title": "Harbour studio", "description": "A calm studio", "data": SCENE, "visibility": "private"},
    )
    assert creation.status_code == 201, creation.text
    listing = client.post(
        "/api/marketplace/listings",
        headers=seller_headers,
        json={"creation_id": creation.json()["creation_id"], "category": "home-designs", "price_credits": price},
    )
    assert listing.status_code == 201, listing.text
    listing_id = listing.json()["listing_id"]
    # approve
    admin = auth_headers("listing-admin")
    res = client.post(f"/api/marketplace/listings/{listing_id}/moderate", headers=admin, json={"decision": "approve", "reason": "ok"})
    assert res.status_code == 200, res.text
    return listing_id


def test_marketplace_purchase_is_atomic_when_recording_fails(isolated_client, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "listing-admin")
    client = isolated_client
    seller = auth_headers("seller-atomic")
    buyer = auth_headers("buyer-atomic")
    listing_id = _publish_listing(client, seller, price=30)

    buyer_before = client.get("/api/mall/wallet", headers=buyer).json()["wallet"]["credits"]
    seller_before = client.get("/api/mall/wallet", headers=seller).json()["wallet"]["credits"]

    from app import creation_studio
    original_record = creation_studio.inventory_service.record_marketplace_purchase

    def boom(*args, **kwargs):
        raise RuntimeError("simulated ownership write failure")

    monkeypatch.setattr(creation_studio.inventory_service, "record_marketplace_purchase", boom)
    res = client.post(f"/api/marketplace/listings/{listing_id}/purchase", headers=buyer)
    assert res.status_code >= 500

    # restore and retry - no partial debit/ownership
    monkeypatch.setattr(creation_studio.inventory_service, "record_marketplace_purchase", original_record)
    buyer_after_fail = client.get("/api/mall/wallet", headers=buyer).json()["wallet"]["credits"]
    seller_after_fail = client.get("/api/mall/wallet", headers=seller).json()["wallet"]["credits"]
    assert buyer_after_fail == buyer_before
    assert seller_after_fail == seller_before

    owned = client.get("/api/marketplace/owned", headers=buyer).json()["owned"]
    assert owned == []

    ok = client.post(f"/api/marketplace/listings/{listing_id}/purchase", headers=buyer)
    assert ok.status_code == 200, ok.text
    buyer_after = client.get("/api/mall/wallet", headers=buyer).json()["wallet"]["credits"]
    seller_after = client.get("/api/mall/wallet", headers=seller).json()["wallet"]["credits"]
    assert buyer_after == buyer_before - 30
    assert seller_after == seller_before + 30
    owned = client.get("/api/marketplace/owned", headers=buyer).json()["owned"]
    assert len(owned) == 1


def test_marketplace_refund_is_atomic_when_revoke_fails(isolated_client, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "listing-admin")
    client = isolated_client
    seller = auth_headers("seller-refund")
    buyer = auth_headers("buyer-refund")
    listing_id = _publish_listing(client, seller, price=30)
    bought = client.post(f"/api/marketplace/listings/{listing_id}/purchase", headers=buyer)
    assert bought.status_code == 200, bought.text
    purchase_id = bought.json()["purchase_id"]

    req = client.post(f"/api/marketplace/purchases/{purchase_id}/refund", headers=buyer, json={"reason": "broken"})
    assert req.status_code == 200, req.text
    refund_id = req.json()["refund_id"]

    buyer_before = client.get("/api/mall/wallet", headers=buyer).json()["wallet"]["credits"]
    seller_before = client.get("/api/mall/wallet", headers=seller).json()["wallet"]["credits"]

    from app import creation_studio
    original = creation_studio.inventory_service.revoke_marketplace_purchase

    def boom(*args, **kwargs):
        raise RuntimeError("simulated revoke failure")

    monkeypatch.setattr(creation_studio.inventory_service, "revoke_marketplace_purchase", boom)
    res = client.post(f"/api/marketplace/refunds/{refund_id}/resolve", headers=auth_headers("listing-admin"), json={"decision": "approve", "reason": "ok"})
    assert res.status_code >= 500
    monkeypatch.setattr(creation_studio.inventory_service, "revoke_marketplace_purchase", original)

    buyer_after_fail = client.get("/api/mall/wallet", headers=buyer).json()["wallet"]["credits"]
    seller_after_fail = client.get("/api/mall/wallet", headers=seller).json()["wallet"]["credits"]
    assert buyer_after_fail == buyer_before
    assert seller_after_fail == seller_before
    owned = client.get("/api/marketplace/owned", headers=buyer).json()["owned"]
    assert len(owned) == 1

    ok = client.post(f"/api/marketplace/refunds/{refund_id}/resolve", headers=auth_headers("listing-admin"), json={"decision": "approve", "reason": "ok"})
    assert ok.status_code == 200, ok.text
    buyer_after = client.get("/api/mall/wallet", headers=buyer).json()["wallet"]["credits"]
    seller_after = client.get("/api/mall/wallet", headers=seller).json()["wallet"]["credits"]
    assert buyer_after == buyer_before + 30
    assert seller_after == seller_before - 30
    owned = client.get("/api/marketplace/owned", headers=buyer).json()["owned"]
    assert owned == []


def test_personal_cruiser_rejects_impossible_jump(isolated_client):
    client = isolated_client
    headers = auth_headers("cruiser-user")
    enter = client.post('/api/vehicles/personal-cruiser/session', headers=headers, json={"action":"enter","position":[0,0,0],"yaw":0})
    assert enter.status_code == 200
    # Force old timestamp so elapsed is large enough check uses stored time; then jump far away.
    db = database.get_db_session()
    try:
        row = db.query(database.UserVehicleSessions).filter_by(user_id='cruiser-user', vehicle_id='personal-cruiser').one()
        row.position = [0.0, 0.0, 0.0]
        row.updated_at = datetime.now(timezone.utc)
        db.commit()
    finally:
        db.close()
    jump = client.post('/api/vehicles/personal-cruiser/session', headers=headers, json={"action":"heartbeat","position":[500,0,500],"yaw":0})
    assert jump.status_code == 422
    # normal move accepted
    ok = client.post('/api/vehicles/personal-cruiser/session', headers=headers, json={"action":"heartbeat","position":[1,0,1],"yaw":0.1})
    assert ok.status_code == 200, ok.text


def test_ai_input_redaction_removes_contact_details(isolated_client, monkeypatch):
    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "mock", raising=True)
    headers = auth_headers("ai-redact")
    prompt = "My email is person@example.com and phone +1 555 123 4567, design a room"
    res = isolated_client.post('/api/experiences/ai/generate', headers=headers, json={"kind":"home-design","prompt":prompt,"context":{"style":"minimal","location":"12 Baker Street, London"}})
    assert res.status_code == 200, res.text
    body = res.json()
    assert "person@example.com" not in body["content"].lower()
    assert "555" not in body["content"]
    assert "baker street" not in body["content"].lower()
