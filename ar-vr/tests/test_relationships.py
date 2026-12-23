"""Player-to-player relationship progression read model and API."""

from __future__ import annotations

import pytest
import sqlalchemy
from app import auth, database
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'relationships.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    c = TestClient(app)
    yield c
    c.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def test_relationship_starts_as_new_face_and_rejects_self(client: TestClient):
    actor, other = "rel-new-a", "rel-new-b"
    h_actor = headers(actor)
    headers(other)
    assert client.get("/api/social/me/profile", headers=h_actor).status_code == 200

    res = client.get(f"/api/social/relationships/{other}", headers=h_actor)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["user_id"] == other
    assert body["score"] == 0
    assert body["tier"]["key"] == "new_face"
    assert body["tier"]["next"]["key"] == "acquaintance"
    assert body["tier"]["to_next"] == 5
    assert body["is_friend"] is False
    assert body["interactions"] == 0
    assert {row["key"] for row in body["breakdown"]} == {
        "friendship", "shared_activities", "home_visits", "gifts", "closet_swaps", "trades",
    }
    assert [tier["key"] for tier in body["tiers"]] == [
        "new_face", "acquaintance", "neighbour", "confidant", "kindred",
    ]
    assert client.get("/api/social/relationships/me", headers=h_actor).json()["relationships"] == []
    assert client.get(f"/api/social/relationships/{actor}", headers=h_actor).status_code == 422
    assert client.get(f"/api/social/relationships/{other}").status_code == 401


def test_relationship_aggregates_shared_history_and_surfaces_on_profiles(client: TestClient):
    actor, buddy = "rel-actor", "rel-buddy"
    h_actor, h_buddy = headers(actor), headers(buddy)
    client.get("/api/social/me/profile", headers=h_actor)
    client.get("/api/social/me/profile", headers=h_buddy)

    request = client.post("/api/social/friend-requests", headers=h_actor, json={"user_id": buddy})
    rid = request.json()["request_id"]
    assert client.post("/api/social/friend-requests/accept", headers=h_buddy, json={"request_id": rid}).status_code == 200

    db = database.get_db_session()
    try:
        for user in (actor, buddy):
            db.add(database.ActivityEvents(
                user_id=user,
                event_id=f"shared-{user}",
                kind="shared_activity_completed",
                detail={"activity_id": "rel-dance-1", "kind": "dance_circle", "participants": [actor, buddy]},
            ))
        db.add(database.HomeVisitSession(
            session_id="rel-visit-1", host_user_id=actor, visitor_user_id=buddy, status="ended", role="visitor",
        ))
        db.add(database.GiftTransfer(
            gift_id="rel-gift-1", sender_id=buddy, receiver_id=actor, kind="credits", amount=5, status="completed",
        ))
        db.add(database.ClosetSwap(
            swap_id="rel-swap-1", owner_id=actor, borrower_id=buddy, label="Loan", look={"items": []}, status="active",
        ))
        db.add(database.TradeOffer(
            trade_id="rel-trade-1", sender_id=actor, receiver_id=buddy, status="accepted",
        ))
        db.commit()
    finally:
        db.close()

    res = client.get(f"/api/social/relationships/{buddy}", headers=h_actor)
    assert res.status_code == 200, res.text
    body = res.json()
    points = {row["key"]: row["points"] for row in body["breakdown"]}
    assert points == {
        "friendship": 10,
        "shared_activities": 4,
        "home_visits": 6,
        "gifts": 2,
        "closet_swaps": 2,
        "trades": 3,
    }
    assert body["score"] == 27
    assert body["interactions"] == 5
    assert body["tier"]["key"] == "neighbour"
    assert body["tier"]["to_next"] == 3
    assert body["is_friend"] is True

    profile = client.get(f"/api/social/users/{buddy}", headers=h_actor).json()
    assert profile["relationship"] == {
        "score": 27, "tier": "neighbour", "tier_name": "Neighbour", "to_next": 3,
    }
    friends = client.get("/api/social/friends", headers=h_actor).json()["friends"]
    assert friends[0]["user_id"] == buddy
    assert friends[0]["relationship"]["tier"] == "neighbour"

    mine = client.get("/api/social/relationships/me", headers=h_actor).json()["relationships"]
    assert [row["user_id"] for row in mine] == [buddy]
    assert mine[0]["score"] == 27


def test_relationship_list_orders_by_score_and_hides_blocked(client: TestClient):
    actor, low, high = "rel-list-a", "rel-list-low", "rel-list-high"
    h_actor = headers(actor)
    h_low, h_high = headers(low), headers(high)
    for user_id, h in ((actor, h_actor), (low, h_low), (high, h_high)):
        assert client.get("/api/social/me/profile", headers=h).status_code == 200

    db = database.get_db_session()
    try:
        for index in range(2):
            db.add(database.GiftTransfer(
                gift_id=f"rel-low-gift-{index}", sender_id=low, receiver_id=actor,
                kind="credits", amount=1, status="completed",
            ))
        for index in range(4):
            db.add(database.GiftTransfer(
                gift_id=f"rel-high-gift-{index}", sender_id=high, receiver_id=actor,
                kind="credits", amount=1, status="completed",
            ))
        db.commit()
    finally:
        db.close()

    rows = client.get("/api/social/relationships/me", headers=h_actor).json()["relationships"]
    assert [row["user_id"] for row in rows] == [high, low]
    assert rows[0]["score"] == 8
    assert rows[0]["tier"]["key"] == "acquaintance"
    assert rows[1]["score"] == 4

    assert client.post("/api/social/block", headers=h_actor, json={"user_id": high}).status_code == 200
    hidden = client.get("/api/social/relationships/me", headers=h_actor).json()["relationships"]
    assert [row["user_id"] for row in hidden] == [low]
    assert client.get(f"/api/social/relationships/{high}", headers=h_actor).status_code == 404
    assert client.get("/api/social/relationships/not-a-user", headers=h_actor).status_code == 404
