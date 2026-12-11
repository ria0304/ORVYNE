"""Career tests: real-activity validation, rewards, idempotency and isolation."""

from __future__ import annotations

import pytest
import sqlalchemy
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import auth, database
from app.main import app
from auth_support import ensure_account


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'careers.db'}",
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


def headers(user_id: str = "career-user") -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def set_npc_conversations(user_id: str, count: int) -> None:
    db = database.get_db_session()
    try:
        row = db.query(database.NpcStates).filter_by(user_id=user_id, npc_id="lumi").first()
        if row is None:
            row = database.NpcStates(user_id=user_id, npc_id="lumi", enabled=True)
            db.add(row)
        row.interaction_count = count
        db.commit()
    finally:
        db.close()


def overview(client, h):
    response = client.get("/api/careers", headers=h)
    assert response.status_code == 200, response.text
    return response.json()


def start(client, h, career="community_host", template="two_chats"):
    response = client.post(f"/api/careers/{career}/projects", headers=h, json={"template_key": template})
    assert response.status_code == 201, response.text
    return response.json()


def wallet_credits(client, h) -> int:
    return client.get("/api/mall/wallet", headers=h).json()["wallet"]["credits"]


def test_career_endpoints_require_auth(isolated_client):
    assert isolated_client.get("/api/careers").status_code == 401
    assert isolated_client.post("/api/careers/stylist/projects", json={"template_key": "first_lookbook"}).status_code == 401


def test_overview_lists_careers_skills_and_templates(isolated_client):
    data = overview(isolated_client, headers())
    assert {career["career_key"] for career in data["careers"]} == {
        "stylist", "photographer", "interior_designer", "jewellery_designer", "community_host", "boutique_manager",
    }
    assert {skill["skill"] for skill in data["skills"]} == {"fashion", "photography", "architecture", "jewellery", "community", "business"}
    host = next(career for career in data["careers"] if career["career_key"] == "community_host")
    assert {template["key"] for template in host["templates"]} == {"two_chats", "wall_posts"}
    assert data["projects"] == []


def test_project_uses_activity_after_it_started(isolated_client):
    h = headers()
    set_npc_conversations("career-user", 5)
    project = start(isolated_client, h)
    assert project["status"] == "active"
    assert project["progress"]["npc_conversations"]["current"] == 0

    # Pre-existing conversations do not count toward a project started afterwards.
    assert isolated_client.post(f"/api/careers/projects/{project['project_id']}/claim", headers=h).status_code == 409

    set_npc_conversations("career-user", 7)
    refreshed = overview(isolated_client, h)["projects"][0]
    assert refreshed["progress"]["npc_conversations"] == {"current": 2, "target": 2, "met": True}
    assert refreshed["complete"] is True


def test_claim_pays_once_through_the_wallet_ledger(isolated_client):
    h = headers()
    before = wallet_credits(isolated_client, h)
    project = start(isolated_client, h)
    set_npc_conversations("career-user", 2)

    claimed = isolated_client.post(f"/api/careers/projects/{project['project_id']}/claim", headers=h)
    assert claimed.status_code == 200, claimed.text
    body = claimed.json()
    assert body["replayed"] is False
    assert body["career"]["xp"] == 30
    assert body["career"]["projects_completed"] == 1
    assert wallet_credits(isolated_client, h) == before + 20

    transactions = isolated_client.get("/api/mall/transactions", headers=h).json()["transactions"]
    assert any(tx["type"] == "career_reward" and tx["amount"] == 20 for tx in transactions)

    replay = isolated_client.post(f"/api/careers/projects/{project['project_id']}/claim", headers=h)
    assert replay.status_code == 200
    assert replay.json()["replayed"] is True
    assert wallet_credits(isolated_client, h) == before + 20

    db = database.get_db_session()
    try:
        assert db.query(database.ProgressionEvent).filter(
            database.ProgressionEvent.user_id == "career-user",
            database.ProgressionEvent.source_kind == "career_project",
        ).count() == 1
    finally:
        db.close()


def test_skill_xp_is_derived_from_career_xp(isolated_client):
    h = headers()
    start(isolated_client, h, "stylist", "first_lookbook")
    db = database.get_db_session()
    try:
        from app import careers
        career = careers.CAREERS["stylist"]
        profile = careers._get_or_create_profile(db, "career-user", "stylist")
        profile.xp = 45
        profile.level = 2
        db.commit()
        payload = careers.payload(db, "career-user")
        fashion = next(skill for skill in payload["skills"] if skill["skill"] == career["skill"])
        assert fashion["xp"] == 45
        assert fashion["level"] >= 1
    finally:
        db.close()


def test_limits_and_duplicates_are_enforced(isolated_client):
    h = headers()
    set_npc_conversations("career-user", 0)
    start(isolated_client, h)
    duplicate = isolated_client.post("/api/careers/community_host/projects", headers=h, json={"template_key": "two_chats"})
    assert duplicate.status_code == 409

    start(isolated_client, h, "stylist", "first_lookbook")
    start(isolated_client, h, "photographer", "first_frame")
    fourth = isolated_client.post("/api/careers/jewellery_designer/projects", headers=h, json={"template_key": "first_design"})
    assert fourth.status_code == 409


def test_abandoning_a_project_stops_it(isolated_client):
    h = headers()
    project = start(isolated_client, h)
    assert isolated_client.delete(f"/api/careers/projects/{project['project_id']}", headers=h).status_code == 200
    assert overview(isolated_client, h)["projects"] == []
    assert isolated_client.post(f"/api/careers/projects/{project['project_id']}/claim", headers=h).status_code == 409


def test_projects_are_isolated_between_users(isolated_client):
    alice = headers("alice-career")
    bob = headers("bob-career")
    project = start(isolated_client, alice, "photographer", "first_frame")
    assert isolated_client.post(f"/api/careers/projects/{project['project_id']}/claim", headers=bob).status_code == 404
    assert isolated_client.delete(f"/api/careers/projects/{project['project_id']}", headers=bob).status_code == 404
    assert overview(isolated_client, bob)["projects"] == []


def test_unknown_inputs_are_rejected(isolated_client):
    h = headers()
    assert isolated_client.post("/api/careers/astronaut/projects", headers=h, json={"template_key": "x"}).status_code == 404
    assert isolated_client.post("/api/careers/stylist/projects", headers=h, json={"template_key": "nope"}).status_code == 404
    assert isolated_client.post("/api/careers/stylist/projects", headers=h, json={}).status_code == 422
    assert isolated_client.post("/api/careers/projects/missing/claim", headers=h).status_code == 404


def test_history_records_career_transitions(isolated_client):
    h = headers()
    project = start(isolated_client, h)
    set_npc_conversations("career-user", 2)
    isolated_client.post(f"/api/careers/projects/{project['project_id']}/claim", headers=h)
    history = isolated_client.get("/api/careers/history", headers=h).json()["events"]
    kinds = [event["kind"] for event in history]
    assert "project_claimed" in kinds
    assert "project_started" in kinds
