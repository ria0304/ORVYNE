"""Player reputation read model: breakdown, profile integration and leaderboard."""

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
        f"sqlite:///{tmp_path / 'reputation.db'}",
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


def test_reputation_starts_at_zero_with_full_breakdown(client: TestClient):
    h = headers("rep-newcomer")
    assert client.get("/api/social/me/profile", headers=h).status_code == 200
    res = client.get("/api/social/reputation/me", headers=h)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["score"] == 0
    assert body["tier"]["key"] == "newcomer"
    assert body["tier"]["next"]["key"] == "neighbour"
    assert body["tier"]["to_next"] == 25
    keys = {row["key"] for row in body["breakdown"]}
    assert {"friends", "communities_owned", "boutiques", "shared_activities", "hosted_visits"} <= keys
    assert body["leaderboard_rank"] is None
    assert [tier["key"] for tier in body["tiers"]] == ["newcomer", "neighbour", "connector", "patron", "luminary", "icon"]
    assert client.get("/api/social/reputation/me").status_code == 401


def test_reputation_aggregates_communities_friends_creations_and_activities(client: TestClient):
    actor, fan = "rep-actor", "rep-fan"
    h_actor, h_fan = headers(actor), headers(fan)
    client.get("/api/social/me/profile", headers=h_actor)
    client.get("/api/social/me/profile", headers=h_fan)

    community = client.post("/api/communities", headers=h_actor, json={"name": "Rep Circle", "category": "fashion"})
    assert community.status_code == 201, community.text
    community_id = community.json()["community_id"]
    assert client.post(f"/api/communities/{community_id}/posts", headers=h_actor, json={"body": "Hello!"}).status_code == 201

    req = client.post("/api/social/friend-requests", headers=h_fan, json={"user_id": actor})
    rid = req.json()["request_id"]
    assert client.post("/api/social/friend-requests/accept", headers=h_actor, json={"request_id": rid}).status_code == 200
    joined = client.post(f"/api/communities/{community_id}/join", headers=h_fan)
    assert joined.status_code == 200, joined.text
    assert client.post(f"/api/communities/{community_id}/posts", headers=h_fan, json={"body": "Welcome!"}).status_code == 201

    db = database.get_db_session()
    try:
        db.add(database.Creations(
            creation_id="cre-rep-1", creator_id=actor, kind="object", title="Rep lamp",
            visibility="public", moderation_status="approved",
        ))
        db.add(database.CreationLikes(creation_id="cre-rep-1", user_id=fan))
        db.add(database.WorldActivityCompletions(
            user_id=actor, destination_id="orvyne-beach", activity_id="act-rep-1", shared_with=1,
        ))
        db.commit()
    finally:
        db.close()

    actor_body = client.get("/api/social/reputation/me", headers=h_actor).json()
    breakdown = {row["key"]: row for row in actor_body["breakdown"]}
    assert breakdown["friends"]["points"] == 2
    assert breakdown["communities_owned"]["points"] == 12
    assert breakdown["community_posts"]["points"] == 2
    assert breakdown["public_creations"]["points"] == 5
    assert breakdown["creation_likes"]["points"] == 1
    assert breakdown["world_activities"]["points"] == 1
    assert breakdown["shared_activities"]["points"] == 2
    assert actor_body["score"] == 25
    assert actor_body["tier"]["key"] == "neighbour"

    fan_body = client.get("/api/social/reputation/me", headers=h_fan).json()
    fan_breakdown = {row["key"]: row for row in fan_body["breakdown"]}
    assert fan_breakdown["friends"]["points"] == 2
    assert fan_breakdown["community_memberships"]["points"] == 3
    assert fan_breakdown["community_posts"]["points"] == 2
    assert fan_body["score"] == 7

    profile = client.get(f"/api/social/users/{actor}", headers=h_fan).json()
    assert profile["reputation"] == {"score": 25, "tier": "neighbour", "tier_name": "Neighbour"}
    mine = client.get("/api/social/me/profile", headers=h_actor).json()
    assert mine["reputation"]["score"] == 25

    public = client.get(f"/api/social/reputation/{actor}", headers=h_fan)
    assert public.status_code == 200
    assert public.json()["score"] == actor_body["score"]


def test_reputation_leaderboard_orders_scores_and_hides_blocked(client: TestClient):
    low, high = "rep-low", "rep-high"
    h_low, h_high = headers(low), headers(high)
    client.get("/api/social/me/profile", headers=h_low)
    client.get("/api/social/me/profile", headers=h_high)
    community = client.post("/api/communities", headers=h_high, json={"name": "High Circle", "category": "art"})
    community_id = community.json()["community_id"]
    for index in range(3):
        assert client.post(f"/api/communities/{community_id}/posts", headers=h_high, json={"body": f"post {index}"}).status_code == 201
    assert client.post("/api/communities", headers=h_low, json={"name": "Low Circle", "category": "art"}).status_code == 201

    board = client.get("/api/social/reputation/leaderboard?limit=10", headers=h_low)
    assert board.status_code == 200, board.text
    rows = board.json()["leaderboard"]
    assert [row["user_id"] for row in rows] == [high, low]
    assert rows[0]["score"] > rows[1]["score"]
    assert rows[0]["tier_name"] == "Newcomer"

    assert client.post("/api/social/block", headers=h_low, json={"user_id": high}).status_code == 200
    hidden = client.get("/api/social/reputation/leaderboard?limit=10", headers=h_low).json()["leaderboard"]
    assert [row["user_id"] for row in hidden] == [low]
    assert client.get(f"/api/social/reputation/{high}", headers=h_low).status_code == 404
