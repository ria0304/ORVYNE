"""Item repair must persist, charge once per request and never mint credits."""
from __future__ import annotations

import pytest
from app import auth, database, mall
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

USER = "repair-user"
ITEM = "mall:mall-bags-0"


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'repair.db'}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(autoflush=False, bind=engine))
    monkeypatch.setattr(database, "_schema_ready", False)
    database.init_db()
    ensure_account(USER)
    with TestClient(app) as test_client:
        yield test_client
    engine.dispose()


def _headers():
    return {"Authorization": f"Bearer {auth.create_access_token(USER)}"}


def _damaged_item(client):
    bought = client.post("/api/mall/purchase", headers=_headers(),
                         json={"store_id": "mall-bags", "items": [{"product_id": "mall-bags-0", "qty": 1}]})
    assert bought.status_code == 200, bought.text
    with database.SessionLocal() as db:
        row = db.query(database.OwnedItems).filter_by(user_id=USER, item_id=ITEM).one()
        row.details = {**(row.details or {}), "durability": 50}
        db.commit()


def _state():
    with database.SessionLocal() as db:
        item = db.query(database.OwnedItems).filter_by(user_id=USER, item_id=ITEM).one()
        return item.details["durability"], mall.get_wallet(db, USER)["credits"]


def _repair(client, **body):
    return client.post("/api/inventory/repair", headers=_headers(), json={"item_id": ITEM, **body})


def test_repair_is_saved_and_charged(client):
    _damaged_item(client)
    _, before = _state()
    response = _repair(client, amount=10).json()
    assert response["ok"] is True
    assert _state() == (60, before - response["coins_charged"])


def test_retried_repair_charges_once(client):
    _damaged_item(client)
    _, before = _state()
    first = _repair(client, amount=10, idempotency_key="abc").json()
    second = _repair(client, amount=10, idempotency_key="abc").json()
    assert first["ok"] and second["ok"]
    assert _state() == (60, before - first["coins_charged"])


@pytest.mark.parametrize("amount", [0, -20])
def test_non_positive_amount_changes_nothing(client, amount):
    _damaged_item(client)
    before = _state()
    assert _repair(client, amount=amount).status_code == 422
    assert _state() == before
