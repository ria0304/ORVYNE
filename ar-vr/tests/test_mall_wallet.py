"""Server-authoritative mall wallet: persistence, isolation and atomic checkout."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import auth, database
from app.main import app
from auth_support import ensure_account


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'mall.db'}",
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


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def wallet(client: TestClient, user_id: str) -> dict:
    response = client.get("/api/mall/wallet", headers=headers(user_id))
    assert response.status_code == 200, response.text
    return response.json()["wallet"]


def test_wallet_starts_at_500_and_purchase_persists(isolated_client):
    client = isolated_client
    before = wallet(client, "mall-buyer")
    assert before["credits"] == 500
    assert before["stock"]["mall-bags-0"] == 4
    assert before["owned"] == {}

    response = client.post(
        "/api/mall/purchase",
        headers=headers("mall-buyer"),
        json={"store_id": "mall-bags", "items": [{"product_id": "mall-bags-0", "qty": 2}]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["success"] is True
    assert body["total"] == 280
    assert body["wallet"]["credits"] == 220
    assert body["wallet"]["stock"]["mall-bags-0"] == 2
    assert body["wallet"]["owned"]["mall-bags-0"] == 2

    after = wallet(client, "mall-buyer")
    assert after == body["wallet"]


def test_wallet_is_isolated_per_user(isolated_client):
    client = isolated_client
    response = client.post(
        "/api/mall/purchase",
        headers=headers("mall-alice"),
        json={"store_id": "mall-bags", "items": [{"product_id": "mall-bags-0", "qty": 1}]},
    )
    assert response.status_code == 200, response.text

    alice = wallet(client, "mall-alice")
    bob = wallet(client, "mall-bob")
    assert alice["credits"] == 360
    assert alice["stock"]["mall-bags-0"] == 3
    assert bob["credits"] == 500
    assert bob["stock"]["mall-bags-0"] == 4
    assert bob["owned"] == {}


@pytest.mark.parametrize(
    "items, status, reason",
    [
        ([{"product_id": "mall-couture-0", "qty": 2}], 409, "insufficient-credits"),
        ([{"product_id": "mall-couture-1", "qty": 4}], 409, "out-of-stock"),
        ([{"product_id": "mall-sneak-0", "qty": 1}], 422, "unknown-product"),
        ([{"product_id": "no-such-item", "qty": 1}], 422, "unknown-product"),
        ([], 422, "empty"),
    ],
)
def test_failed_purchases_are_atomic(isolated_client, items, status, reason):
    client = isolated_client
    before = wallet(client, "mall-atomic")
    response = client.post(
        "/api/mall/purchase",
        headers=headers("mall-atomic"),
        json={"store_id": "mall-bags" if items and items[0]["product_id"] == "mall-sneak-0" else "mall-couture", "items": items},
    )
    assert response.status_code == status, response.text
    detail = response.json()["detail"]
    assert detail["reason"] == reason
    assert wallet(client, "mall-atomic") == before


def test_server_computes_prices_and_ignores_client_fields(isolated_client):
    client = isolated_client
    response = client.post(
        "/api/mall/purchase",
        headers=headers("mall-price"),
        json={
            "store_id": "mall-books",
            "items": [{"product_id": "mall-books-0", "qty": 2, "price": 0, "credits": 999999}],
            "credits": 999999,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 64
    assert body["wallet"]["credits"] == 436


def test_purchase_requires_authentication(isolated_client):
    response = isolated_client.post(
        "/api/mall/purchase",
        json={"store_id": "mall-bags", "items": [{"product_id": "mall-bags-0", "qty": 1}]},
    )
    assert response.status_code in (401, 403)
