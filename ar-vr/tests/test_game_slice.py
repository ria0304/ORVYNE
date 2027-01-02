from __future__ import annotations

import pytest
from app import auth, config, database
from app.main import app
from app.routes import mall as routes_mall
from app.routes import wardrobe as routes_wardrobe
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'game.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(config, "GARMENTS_DIR", str(tmp_path / "garments"), raising=True)
    monkeypatch.setattr(config, "CAPTURES_DIR", str(tmp_path / "captures"), raising=True)
    database.init_db()
    test_client = TestClient(app)
    yield test_client
    test_client.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


WARM_LOOK = [
    {"slot": "top", "category": "top", "name": "Camel knit", "color": "#C68B59"},
    {"slot": "bottom", "category": "bottom", "name": "Espresso trousers", "color": "#5A3E2B"},
    {"slot": "shoes", "category": "shoes", "name": "Tan loafers", "color": "#8B5E3C"},
    {"slot": "outer", "category": "outer", "name": "Cream coat", "color": "#D9B99B"},
]


def _wallet(client: TestClient, user_id: str) -> dict:
    response = client.get("/api/game/state", headers=headers(user_id))
    assert response.status_code == 200
    return response.json()


def test_slice_state_accept_complete_and_reload(client):
    user = "slice-user-1"
    initial = _wallet(client, user)
    assert initial["missions"][0]["id"] == "lane-welcome"
    assert initial["missions"][0]["status"] == "available"
    assert initial["wallet"]["credits"] == 300
    assert initial["player"]["style_xp"] == 0

    blocked = client.post(
        "/api/game/missions/lane-welcome/complete",
        headers=headers(user),
        json={"location_id": "neighbour-studio", "items": WARM_LOOK},
    )
    assert blocked.status_code == 409

    accepted = client.post("/api/game/missions/lane-welcome/accept", headers=headers(user))
    assert accepted.status_code == 200
    assert accepted.json()["mission"]["status"] == "accepted"

    completed = client.post(
        "/api/game/missions/lane-welcome/complete",
        headers=headers(user),
        json={"location_id": "neighbour-studio", "items": WARM_LOOK},
    )
    assert completed.status_code == 200
    body = completed.json()
    assert body["replayed"] is False
    assert body["mission"]["status"] == "completed"
    assert body["rating"]["stars"] in (2, 3)
    assert body["rating"]["judge"] == "local-deterministic"
    assert body["rewards"]["coins"] == 30 + body["rating"]["stars"] * 30
    assert body["rewards"]["xp"] == 10 + body["rating"]["stars"] * 15

    reloaded = _wallet(client, user)
    mission = reloaded["missions"][0]
    assert mission["status"] == "completed"
    assert mission["stars"] == body["rating"]["stars"]
    assert reloaded["wallet"]["credits"] == 300 + body["rewards"]["coins"]
    assert reloaded["player"]["style_xp"] == body["rewards"]["xp"]
    assert any(u["key"] == "furniture:amber-floor-lamp" for u in reloaded["unlocks"])


def test_replay_pays_nothing_extra_and_keys_never_include_stars(client):
    user = "slice-user-replay"
    assert client.post("/api/game/missions/lane-welcome/accept", headers=headers(user)).status_code == 200
    first = client.post(
        "/api/game/missions/lane-welcome/complete",
        headers=headers(user),
        json={"location_id": "neighbour-studio", "items": WARM_LOOK},
    )
    assert first.status_code == 200
    after_first = _wallet(client, user)
    stars = first.json()["rating"]["stars"]

    replay = client.post(
        "/api/game/missions/lane-welcome/complete",
        headers=headers(user),
        json={"location_id": "neighbour-studio", "items": WARM_LOOK},
    )
    assert replay.status_code == 200
    assert replay.json()["replayed"] is True
    assert replay.json()["rewards"]["coins"] == first.json()["rewards"]["coins"]
    after_replay = _wallet(client, user)
    assert after_replay["wallet"]["credits"] == after_first["wallet"]["credits"]
    assert after_replay["player"]["style_xp"] == after_first["player"]["style_xp"]

    db = database.get_db_session()
    try:
        grants = db.query(database.GameRewardGrant).filter_by(user_id=user).all()
        assert sorted(g.reward_kind for g in grants) == ["coins", "unlock", "xp"]
        assert {g.grant_key for g in grants} == {
            "game:lane-welcome:coins",
            "game:lane-welcome:xp",
            "game:lane-welcome:unlock",
        }
        assert all(f"stars:{stars}" not in g.grant_key for g in grants)
        assert db.query(database.ProgressionEvent).filter_by(
            user_id=user, dedupe_key="game:lane-welcome:xp"
        ).count() == 1
        assert db.query(database.GameUnlock).filter_by(user_id=user).count() == 1
    finally:
        db.close()


def test_mission_requires_the_real_location(client):
    user = "slice-user-wrong-place"
    client.post("/api/game/missions/lane-welcome/accept", headers=headers(user))
    response = client.post(
        "/api/game/missions/lane-welcome/complete",
        headers=headers(user),
        json={"location_id": "home", "items": WARM_LOOK},
    )
    assert response.status_code == 409
    state = _wallet(client, user)
    assert state["missions"][0]["status"] == "accepted"
    assert state["wallet"]["credits"] == 300


class FakeWya:
    def __init__(self):
        self.added: list[dict] = []
        self.deleted: list[str] = []
        self.fail_add = False

    async def add_wardrobe_item(self, token, fields):
        if self.fail_add:
            raise RuntimeError("WYA unavailable")
        self.added.append(dict(fields))
        return {"success": True, "item_id": f"wya-item-{len(self.added)}"}

    async def delete_wardrobe_item(self, token, item_id):
        self.deleted.append(item_id)
        return {"success": True}


@pytest.fixture
def fake_wya(monkeypatch):
    fake = FakeWya()
    monkeypatch.setattr(routes_mall, "get_wya_service", lambda: fake, raising=True)
    monkeypatch.setattr(routes_wardrobe, "get_wya_token", lambda user_id: "fake-wya-token", raising=True)
    return fake


def test_mall_clothing_buy_adds_to_wya_and_charges_once(client, fake_wya):
    user = "mall-clothing-user"
    key = "buy-denim-once"
    payload = {"store_id": "mall-denim", "items": [{"product_id": "mall-denim-0", "qty": 1}]}
    first = client.post(
        "/api/mall/clothing/purchase",
        headers={**headers(user), "Idempotency-Key": key},
        json=payload,
    )
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["success"] is True
    assert body["replayed"] is False
    assert body["wardrobe_item_id"] == "wya-item-1"
    assert body["wallet"]["credits"] == 300 - 60
    assert len(fake_wya.added) == 1
    assert fake_wya.added[0]["name"] == "Indigo straight jeans"

    replay = client.post(
        "/api/mall/clothing/purchase",
        headers={**headers(user), "Idempotency-Key": key},
        json=payload,
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["replayed"] is True
    assert replay.json()["wardrobe_item_id"] == "wya-item-1"
    assert replay.json()["wallet"]["credits"] == 300 - 60
    assert len(fake_wya.added) == 1


def test_mall_clothing_failure_does_not_charge(client, fake_wya):
    user = "mall-clothing-fail"
    fake_wya.fail_add = True
    response = client.post(
        "/api/mall/clothing/purchase",
        headers={**headers(user), "Idempotency-Key": "buy-fail"},
        json={"store_id": "mall-denim", "items": [{"product_id": "mall-denim-0", "qty": 1}]},
    )
    assert response.status_code >= 400
    state = _wallet(client, user)
    assert state["wallet"]["credits"] == 300
    assert fake_wya.added == []
