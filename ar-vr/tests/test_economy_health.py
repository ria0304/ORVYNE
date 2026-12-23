"""Economy health snapshot, economic-event dedupe and admin route."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
import sqlalchemy
from app import auth, database, economy_health, mall
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'economy-health.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    test_client = TestClient(app)
    yield test_client
    test_client.close()
    engine.dispose()


def _headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def test_economy_health_snapshot_reports_supply_flows_and_signals(db_session):
    db = db_session
    mall.apply_credit_delta(
        db, "alice", amount=5000, kind="test_seed", description="seed",
        idempotency_key="seed:alice",
    )
    mall.get_wallet(db, "bob")
    for index in range(5):
        mall.transfer_credits(
            db, sender_id="alice", receiver_id="bob", amount=100,
            kind="gift_sent", description="repeat transfer",
            idempotency_key=f"wash:{index}",
        )
    for index, price in enumerate((10, 12, 200)):
        db.add(database.FashionMarketListing(
            listing_id=f"health-listing-{index}", seller_id="alice", kind="item",
            ref_id="health-ref", title="Signal piece", price=price, status="active",
        ))
    db.commit()

    snapshot = economy_health.snapshot(db, window_days=7, now=datetime.now(timezone.utc))
    assert snapshot["money_supply"] == 5600
    assert snapshot["wallets"] == 2
    assert snapshot["top_holder_share"] > 0.8
    assert snapshot["gini"] >= 0
    assert snapshot["flows"]["gift_sent"]["count"] == 10
    assert snapshot["wash_suspected"] == [{"sender": "alice", "receiver": "bob", "transfers": 5}]
    assert snapshot["price_outliers"][0]["ref_id"] == "health-ref"
    assert snapshot["price_outliers"][0]["outliers"] == [200]
    assert snapshot["healthy"] is False
    assert {alert["code"] for alert in snapshot["alerts"]} >= {"wash-transfer-pattern", "listing-price-outliers"}


def test_economic_event_dedupe_uses_details_or_explicit_key(db_session):
    db = db_session
    first = mall.record_economic_event(
        db, "economy-user", event_type="economy:grant", amount=10,
        details={"counterparty": "a"},
    )
    same = mall.record_economic_event(
        db, "economy-user", event_type="economy:grant", amount=10,
        details={"counterparty": "a"},
    )
    other = mall.record_economic_event(
        db, "economy-user", event_type="economy:grant", amount=10,
        details={"counterparty": "b"},
    )
    explicit = mall.record_economic_event(
        db, "economy-user", event_type="economy:grant", amount=10,
        details={"counterparty": "c"}, dedupe_key="transfer-1",
    )
    explicit_replay = mall.record_economic_event(
        db, "economy-user", event_type="economy:grant", amount=10,
        details={"counterparty": "d"}, dedupe_key="transfer-1",
    )
    db.commit()
    assert same.id == first.id
    assert other.id != first.id
    assert explicit_replay.id == explicit.id
    assert db.query(database.EconomicEvent).count() == 3


def test_economy_health_route_requires_admin(client: TestClient, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "health-admin")
    denied = client.get("/api/economy/health", headers=_headers("health-player"))
    assert denied.status_code == 403
    allowed = client.get("/api/economy/health?window_days=30", headers=_headers("health-admin"))
    assert allowed.status_code == 200, allowed.text
    body = allowed.json()
    assert body["success"] is True
    assert body["window_days"] == 30
    assert "money_supply" in body
    assert client.get("/api/economy/health").status_code == 401
