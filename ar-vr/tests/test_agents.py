"""Coordinated agent tests: registry contracts, authorised briefs and isolation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy
from app import auth, database
from app.luna import tools as luna_tools
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'agents.db'}",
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


def auth_headers(user_id: str = "agent-user") -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def seed_organiser_data(user_id: str) -> None:
    db = database.get_db_session()
    try:
        db.add(database.LunaReminders(
            user_id=user_id, reminder_id=f"rem-{user_id}", text="Water the plants",
            due_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=2),
        ))
        db.add(database.Pets(user_id=user_id, pet_id=f"pet-{user_id}", species="cat", name="Mochi", needs={}, cooldowns={}))
        db.add(database.ActivityEvents(user_id=user_id, event_id=f"act-{user_id}", kind="furniture_placed", detail={}))
        db.commit()
    finally:
        db.close()


def brief(client, headers, agent: str):
    response = client.get(f"/api/agents/{agent}/brief", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_agent_endpoints_require_auth(isolated_client):
    assert isolated_client.get("/api/agents").status_code == 401
    assert isolated_client.get("/api/agents/fashion/brief").status_code == 401


def test_registry_is_coordinated_and_tools_exist(isolated_client):
    response = isolated_client.get("/api/agents", headers=auth_headers())
    assert response.status_code == 200
    agents = response.json()["agents"]
    assert {agent["key"] for agent in agents} == {"fashion", "architecture", "jewellery", "world", "organiser"}
    for agent in agents:
        assert agent["title"] and agent["description"]
        assert agent["domains"]
        assert agent["tools"]
        for tool in agent["tools"]:
            assert luna_tools.get_tool(tool) is not None, f"{agent['key']} declares unknown tool {tool}"


def test_unknown_agent_is_404(isolated_client):
    assert isolated_client.get("/api/agents/nonexistent/brief", headers=auth_headers()).status_code == 404


def test_architecture_brief_uses_real_home_data(isolated_client):
    headers = auth_headers("arch-user")
    db = database.get_db_session()
    try:
        db.add(database.PlayerState(user_id="arch-user", current_room="living_room"))
        db.add(database.FurnitureSaves(
            user_id="arch-user", furniture_id="f-1", furniture_type="sofa", room_id="living_room",
        ))
        db.commit()
    finally:
        db.close()

    result = brief(isolated_client, headers, "architecture")
    assert result["agent"]["key"] == "architecture"
    assert result["context"]["home"]["status"] in {"available", "empty"}
    joined = " ".join(result["highlights"])
    assert "living_room" in joined
    assert "1 placed furniture item" in joined


def test_organiser_brief_uses_only_the_owners_data(isolated_client):
    alice = auth_headers("alice-agents")
    bob = auth_headers("bob-agents")
    seed_organiser_data("alice-agents")

    alice_brief = brief(isolated_client, alice, "organiser")
    joined = " ".join(alice_brief["highlights"])
    assert "1 pending reminder" in joined
    assert "Mochi" in joined
    assert "Placed furniture" in joined

    bob_brief = brief(isolated_client, bob, "organiser")
    bob_joined = " ".join(bob_brief["highlights"])
    assert "Mochi" not in bob_joined
    assert "Water the plants" not in bob_joined
    assert "0 pending reminder" in bob_joined


def test_fashion_brief_reports_unavailable_services_honestly(isolated_client):
    result = brief(isolated_client, auth_headers("fashion-user"), "fashion")
    joined = " ".join(result["unavailable"])
    # WYA is not running in this pytest environment: the agent must say so.
    assert "get_wardrobe" in joined
    assert any(item.startswith("0 garment") for item in result["highlights"])
    assert all("Currently trying on" not in item and "fitting preview" not in item for item in result["highlights"])


def test_consult_agent_tool_is_scoped_and_permission_checked(isolated_client):
    headers = auth_headers("tool-agent-user")
    response = isolated_client.post("/api/luna/tools/consult_agent/execute", headers=headers, json={"args": {"agent": "organiser"}})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["data"]["agent"]["key"] == "organiser"

    unknown = isolated_client.post("/api/luna/tools/consult_agent/execute", headers=headers, json={"args": {"agent": "hacker"}})
    assert unknown.json()["ok"] is False
    assert "Unknown agent" in (unknown.json()["error"] or "")

    missing = isolated_client.post("/api/luna/tools/consult_agent/execute", headers=headers, json={"args": {}})
    assert missing.json()["ok"] is False
