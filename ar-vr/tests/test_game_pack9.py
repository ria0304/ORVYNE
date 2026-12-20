"""Pack 9 backend contracts: closet swaps (copies only) + garment diary + filter."""

from __future__ import annotations

import pytest
from app import auth, config, database
from app.game.engine.social import filter_text
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path}/pack9.db", future=True,
                           connect_args={"check_same_thread": False})
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(config, "GARMENTS_DIR", str(tmp_path / "garments"), raising=True)
    monkeypatch.setattr(config, "CAPTURES_DIR", str(tmp_path / "captures"), raising=True)
    database.init_db()
    c = TestClient(app)
    yield c
    c.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def befriend(a: str, b: str) -> None:
    ua, ub = (a, b) if a < b else (b, a)
    db = database.get_db_session()
    try:
        if not db.query(database.Friendship).filter_by(user_a_id=ua, user_b_id=ub).first():
            db.add(database.Friendship(user_a_id=ua, user_b_id=ub))
            db.commit()
    finally:
        db.close()


LOOK = [
    {"slot": "top", "category": "top", "item_id": "x1", "name": "Camel knit", "color": "#C68B59"},
    {"slot": "shoes", "category": "shoes", "item_id": "x2", "name": "Tan loafers", "color": "#8B5E3C"},
]


def test_filter_text_masks_profanity():
    assert filter_text("Damn this DAMN hat") == "**** this **** hat"
    assert filter_text("a lovely hat") == "a lovely hat"


def test_swap_requires_friendship_and_copies_only(client: TestClient):
    owner, friend, stranger = "pack9-owner", "pack9-friend", "pack9-stranger"
    for user in (owner, friend, stranger):
        ensure_account(user)
    befriend(owner, friend)

    blocked = client.post("/api/game/social/swaps",
                          json={"friend_id": stranger, "items": LOOK, "day_index": 1},
                          headers=headers(owner))
    assert blocked.status_code == 403

    created = client.post("/api/game/social/swaps",
                          json={"friend_id": friend, "label": "Damn this is cosy", "items": LOOK, "day_index": 1},
                          headers=headers(owner))
    assert created.status_code == 200, created.text
    swap = created.json()["swap"]
    assert swap["status"] == "active"
    assert "****" in swap["label"]  # profanity filtered, label kept

    # Borrower sees the copy; owner originals untouched is structural (copy JSON).
    as_borrower = client.get("/api/game/social/swaps?day_index=1", headers=headers(friend)).json()
    assert as_borrower["swaps"][0]["direction"] == "borrowed"
    assert as_borrower["swaps"][0]["look"]["items"][0]["name"] == "Camel knit"

    # Next day the loan auto-expires on read; return stays idempotent.
    next_day = client.get("/api/game/social/swaps?day_index=2", headers=headers(friend)).json()
    assert next_day["swaps"][0]["status"] == "expired"

    returned = client.post(f"/api/game/social/swaps/{swap['swap_id']}/return",
                           json={"day_index": 2}, headers=headers(friend))
    assert returned.status_code == 200
    again = client.post(f"/api/game/social/swaps/{swap['swap_id']}/return",
                        json={"day_index": 2}, headers=headers(friend))
    assert again.json()["replayed"] is True


def test_garment_diary_aggregates_wears_and_notices(client: TestClient):
    user = "pack9-diary"
    ensure_account(user)
    client.post("/api/game/missions/lane-welcome/accept", headers=headers(user))
    done = client.post("/api/game/missions/lane-welcome/complete",
                       json={"location_id": "neighbour-studio", "items": LOOK}, headers=headers(user))
    assert done.status_code == 200, done.text
    # Ines saw this exact look (same items via talk -> seen_looks keys).
    client.post("/api/game/npcs/ines/talk", json={
        "items": LOOK, "hour": 10, "weather": "clear", "day_index": 1,
        "location_id": "neighbour-studio", "scheduled_line": "Welcome.", "activity": "at Studio 12",
    }, headers=headers(user))

    diary = client.get("/api/game/social/diary", headers=headers(user))
    assert diary.status_code == 200, diary.text
    garments = diary.json()["garments"]
    camel = next(g for g in garments if g["name"] == "Camel knit")
    assert camel["wears"] == 1
    assert camel["missions"] == ["lane-welcome"]
    assert camel["last_location"]
    assert "Ines" in camel["noticed_by"]
