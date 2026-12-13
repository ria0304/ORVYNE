"""UPI point packs: catalog honesty, configured checkout, signature-verified crediting."""
from __future__ import annotations

import hashlib
import hmac
import json

import pytest
from app import auth, database, mall
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'points.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.delenv("RAZORPAY_KEY_ID", raising=False)
    monkeypatch.delenv("RAZORPAY_KEY_SECRET", raising=False)
    monkeypatch.delenv("RAZORPAY_WEBHOOK_SECRET", raising=False)
    database.init_db()
    client = TestClient(app)
    yield client
    client.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def wallet_credits(client: TestClient, user_id: str) -> int:
    response = client.get("/api/mall/wallet", headers=headers(user_id))
    assert response.status_code == 200, response.text
    return response.json()["wallet"]["credits"]


def signature(order_id: str, payment_id: str, secret: str) -> str:
    return hmac.new(secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()


def test_catalog_reports_checkout_disabled_without_keys(isolated_client):
    response = isolated_client.get("/api/mall/points/packs", headers=headers("points-user"))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["checkout_enabled"] is False
    assert body["key_id"] is None
    assert [pack["id"] for pack in body["packs"]] == ["starter", "popular", "value"]
    assert body["packs"][0]["points"] == 1000
    assert body["packs"][0]["price_paise"] == 9900
    assert body["packs"][0]["price_inr"] == 99.0


def test_order_without_gateway_keys_is_honest_503(isolated_client):
    response = isolated_client.post(
        "/api/mall/points/order", headers=headers("points-user"), json={"pack_id": "starter"}
    )
    assert response.status_code == 503, response.text
    assert response.json()["detail"]["reason"] == "points-checkout-not-configured"
    assert wallet_credits(isolated_client, "points-user") == 10000


def test_unknown_pack_is_422(monkeypatch, isolated_client):
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_key")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "test_secret")
    response = isolated_client.post(
        "/api/mall/points/order", headers=headers("points-user"), json={"pack_id": "nope"}
    )
    assert response.status_code == 422, response.text
    assert response.json()["detail"]["reason"] == "unknown-pack"


def test_verified_checkout_credits_once_and_replays(monkeypatch, isolated_client):
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_key")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "test_secret")
    monkeypatch.setattr(
        mall, "_razorpay_post_order",
        lambda payload, key_id, secret: {"id": "order_ABC123"},
    )
    created = isolated_client.post(
        "/api/mall/points/order", headers=headers("points-user"), json={"pack_id": "popular"}
    )
    assert created.status_code == 200, created.text
    order = created.json()
    assert order["order_id"] == "order_ABC123"
    assert order["points"] == 3500
    assert order["amount_paise"] == 29900

    # Bad signature: no credit.
    bad = isolated_client.post(
        "/api/mall/points/verify", headers=headers("points-user"),
        json={"razorpay_order_id": "order_ABC123", "razorpay_payment_id": "pay_X", "razorpay_signature": "deadbeef"},
    )
    assert bad.status_code == 422, bad.text
    assert wallet_credits(isolated_client, "points-user") == 10000

    good_sig = signature("order_ABC123", "pay_X", "test_secret")
    verified = isolated_client.post(
        "/api/mall/points/verify", headers=headers("points-user"),
        json={"razorpay_order_id": "order_ABC123", "razorpay_payment_id": "pay_X", "razorpay_signature": good_sig},
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["wallet"]["credits"] == 13500

    replay = isolated_client.post(
        "/api/mall/points/verify", headers=headers("points-user"),
        json={"razorpay_order_id": "order_ABC123", "razorpay_payment_id": "pay_X", "razorpay_signature": good_sig},
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["replayed"] is True
    assert wallet_credits(isolated_client, "points-user") == 13500


def test_webhook_credits_once_and_bad_signature_rejected(monkeypatch, isolated_client):
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_key")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "test_secret")
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", "wh_secret")
    monkeypatch.setattr(
        mall, "_razorpay_post_order",
        lambda payload, key_id, secret: {"id": "order_WH123"},
    )
    created = isolated_client.post(
        "/api/mall/points/order", headers=headers("points-user"), json={"pack_id": "starter"}
    )
    assert created.status_code == 200, created.text

    payload = {
        "event": "payment.captured",
        "payload": {"payment": {"entity": {"id": "pay_WH1", "order_id": "order_WH123", "status": "captured"}}},
    }
    raw = json.dumps(payload).encode()
    wh_sig = hmac.new(b"wh_secret", raw, hashlib.sha256).hexdigest()

    rejected = isolated_client.post(
        "/api/mall/points/webhook", content=raw, headers={"X-Razorpay-Signature": "bad"}
    )
    assert rejected.status_code == 422, rejected.text
    assert wallet_credits(isolated_client, "points-user") == 10000

    ok = isolated_client.post(
        "/api/mall/points/webhook", content=raw, headers={"X-Razorpay-Signature": wh_sig}
    )
    assert ok.status_code == 200, ok.text
    assert wallet_credits(isolated_client, "points-user") == 11000

    again = isolated_client.post(
        "/api/mall/points/webhook", content=raw, headers={"X-Razorpay-Signature": wh_sig}
    )
    assert again.status_code == 200, again.text
    assert wallet_credits(isolated_client, "points-user") == 11000


def test_other_user_cannot_claim_order(monkeypatch, isolated_client):
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_key")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "test_secret")
    monkeypatch.setattr(
        mall, "_razorpay_post_order",
        lambda payload, key_id, secret: {"id": "order_OWN1"},
    )
    created = isolated_client.post(
        "/api/mall/points/order", headers=headers("points-owner"), json={"pack_id": "starter"}
    )
    assert created.status_code == 200, created.text
    sig = signature("order_OWN1", "pay_OWN", "test_secret")
    stolen = isolated_client.post(
        "/api/mall/points/verify", headers=headers("points-thief"),
        json={"razorpay_order_id": "order_OWN1", "razorpay_payment_id": "pay_OWN", "razorpay_signature": sig},
    )
    assert stolen.status_code == 404, stolen.text
    assert wallet_credits(isolated_client, "points-thief") == 10000
    assert wallet_credits(isolated_client, "points-owner") == 10000
