from __future__ import annotations

import pytest
from app import auth, config, database
from app.routes import wardrobe as routes_wardrobe
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'personalisation.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(config, "GARMENTS_DIR", str(tmp_path / "garments"), raising=True)
    database.init_db()
    client = TestClient(app)
    yield client
    client.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def test_world_environment_and_openings_round_trip(isolated_client):
    client = isolated_client
    user = "world-personalisation"
    response = client.put(
        "/api/world/state",
        headers=headers(user),
        json={
            "visited_rooms": ["kitchen", "studio"],
            "weather": "cloudy",
            "time_of_day": 0.62,
            "season": "autumn",
            "wind": 0.7,
            "door_states": {"kitchen": False},
            "window_states": {"studio": True},
        },
    )
    assert response.status_code == 200, response.text

    state = client.get("/api/world/state", headers=headers(user)).json()
    assert state["time_of_day"] == pytest.approx(0.62)
    assert state["season"] == "autumn"
    assert state["wind"] == pytest.approx(0.7)
    assert state["door_states"]["kitchen"] is False
    assert state["window_states"]["studio"] is True

    door = client.post("/api/room/interact/kitchen/open", headers=headers(user)).json()
    assert door["states"]["kitchen"] is True
    window = client.post("/api/room/window/toggle/studio", headers=headers(user)).json()
    assert window["states"]["studio"] is False


def test_world_npc_destinations_persist_are_user_scoped_and_clear(isolated_client):
    client = isolated_client
    user = "npc-destination-user"
    other_user = "npc-destination-other-user"

    response = client.put(
        "/api/world/state",
        headers=headers(user),
        json={
            "npc_destinations": {
                " juno ": " luxury-shopping-avenue ",
                "orin": "orvyne-library",
                "": "nowhere",
                "mia": "",
                "x" * 81: "orvyne-museum",
                "sora": "v" * 81,
            }
        },
    )
    assert response.status_code == 200, response.text
    expected = {"juno": "luxury-shopping-avenue", "orin": "orvyne-library"}
    assert response.json()["npc_destinations"] == expected

    # A partial world-state update must not erase postings the client did not send.
    partial = client.put(
        "/api/world/state",
        headers=headers(user),
        json={"weather": "rain"},
    )
    assert partial.status_code == 200, partial.text
    assert partial.json()["npc_destinations"] == expected

    restored = client.get("/api/world/state", headers=headers(user)).json()
    assert restored["npc_destinations"] == expected
    assert client.get("/api/world/state", headers=headers(other_user)).json()["npc_destinations"] == {}

    cleared = client.put(
        "/api/world/state",
        headers=headers(user),
        json={"npc_destinations": {}},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["npc_destinations"] == {}
    assert client.get("/api/world/state", headers=headers(user)).json()["npc_destinations"] == {}


def test_avatar_identity_and_activity_progress_persist(isolated_client):
    client = isolated_client
    user = "identity-user"
    saved = client.put(
        "/api/identity/avatar",
        headers=headers(user),
        json={
            "display_name": "Ari",
            "avatar_type": "elf",
            "primary_color": "#123456",
            "secondary_color": "#ABCDEF",
        },
    )
    assert saved.status_code == 200, saved.text

    profile = client.get("/api/identity/avatar", headers=headers(user)).json()
    assert profile["saved"] is True
    assert profile["avatar_type"] == "elf"
    assert profile["primary_color"] == "#123456"

    progress = client.get("/api/identity/progress", headers=headers(user)).json()
    assert progress["counts"]["rooms_discovered"] == 0
    assert any(event["kind"] == "avatar_customised" for event in progress["activity"])
    assert any(item["id"] == "first-steps" and not item["unlocked"] for item in progress["achievements"])


def test_npc_schedule_preferences_and_conversation_persist(isolated_client):
    client = isolated_client
    user = "npc-user"
    listed = client.get("/api/npcs?hour=10", headers=headers(user))
    assert listed.status_code == 200, listed.text
    npcs = listed.json()["npcs"]
    assert {"lumi", "orin", "mia"}.issubset({npc["npc_id"] for npc in npcs})
    assert all(npc["enabled"] for npc in npcs)
    assert all(npc["room_id"] and npc["dialogue"] for npc in npcs)

    disabled = client.put("/api/npcs/lumi", headers=headers(user), json={"enabled": False})
    assert disabled.status_code == 200
    assert client.get("/api/npcs?hour=10", headers=headers(user)).json()["npcs"][0]["enabled"] is False

    blocked = client.post("/api/npcs/lumi/interact", headers=headers(user))
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == "NPC is disabled"
    assert client.get("/api/identity/progress", headers=headers(user)).json()["counts"]["npc_conversations"] == 0

    conversation = client.post("/api/npcs/orin/interact?hour=11", headers=headers(user))
    assert conversation.status_code == 200, conversation.text
    assert conversation.json()["reply"].startswith("I found a wonderful book for you.")
    assert conversation.json()["hour"] == 11
    assert len(conversation.json()["history"]) == 1
    listed = client.get("/api/npcs?hour=11", headers=headers(user)).json()
    orin = next(npc for npc in listed["npcs"] if npc["npc_id"] == "orin")
    assert orin["history"][0]["reply"] == conversation.json()["reply"]
    assert orin["offset"] == [0.6, 0, -0.5]
    progress = client.get("/api/identity/progress", headers=headers(user)).json()
    assert progress["counts"]["npc_conversations"] == 1
    assert any(event["kind"] == "npc_conversation" for event in progress["activity"])


def test_npc_state_and_history_are_private_per_user(isolated_client):
    client = isolated_client
    alice, bob = "npc-alice", "npc-bob"

    assert client.put("/api/npcs/lumi", headers=headers(alice), json={"enabled": False}).status_code == 200
    assert client.post("/api/npcs/lumi/interact?hour=6", headers=headers(alice)).status_code == 409
    assert client.post("/api/npcs/orin/interact?hour=7", headers=headers(alice)).status_code == 200

    assert client.get("/api/npcs?hour=6", headers=headers(bob)).json()["npcs"][0]["enabled"] is True
    assert client.post("/api/npcs/lumi/interact?hour=6", headers=headers(bob)).status_code == 200

    alice_orin = next(npc for npc in client.get("/api/npcs?hour=7", headers=headers(alice)).json()["npcs"] if npc["npc_id"] == "orin")
    bob_orin = next(npc for npc in client.get("/api/npcs?hour=7", headers=headers(bob)).json()["npcs"] if npc["npc_id"] == "orin")
    assert len(alice_orin["history"]) == 1
    assert bob_orin["history"] == []
    assert alice_orin["interaction_count"] == 1
    assert bob_orin["interaction_count"] == 0

    invalid = client.post("/api/npcs/orin/interact?hour=25", headers=headers(alice))
    assert invalid.status_code == 422


def test_wardrobe_representation_round_trip(isolated_client, monkeypatch):
    client = isolated_client
    user = "wardrobe-3d-user"

    class FakeWya:
        async def get_wardrobe(self, token):
            assert token == "wya-token"
            return [
                {"item_id": "coat-1", "category": "outerwear", "color": "navy"},
                {"item_id": "shoes-1", "category": "shoes", "color": "black"},
            ]

    monkeypatch.setattr(routes_wardrobe, "get_wya_token", lambda _user: "wya-token", raising=True)
    monkeypatch.setattr(routes_wardrobe, "get_wya_service", lambda: FakeWya(), raising=True)

    synced = client.post("/api/wardrobe/3d/sync", headers=headers(user))
    assert synced.status_code == 200, synced.text
    payload = synced.json()
    assert payload["count"] == 2
    assert all(entry["representation"]["physically_accurate_fit"] is False for entry in payload["items"])

    report = client.get("/api/wardrobe/3d", headers=headers(user)).json()
    assert {entry["item_id"] for entry in report["items"]} == {"coat-1", "shoes-1"}

    model = client.get("/api/wardrobe/3d/coat-1/model", headers=headers(user))
    assert model.status_code == 200
    assert model.content[:4] == b"glTF"
    assert "no-store" in model.headers["Cache-Control"].lower()
    assert "authorization" in [v.strip().lower() for v in model.headers["Vary"].split(",")]

    progress = client.get("/api/identity/progress", headers=headers(user)).json()
    assert progress["counts"]["garments_in_world"] == 2
    assert any(event["kind"] == "wardrobe_synced" for event in progress["activity"])
