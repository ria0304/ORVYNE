"""World actions drive story progression (world-driven stories).

Entering a destination completes an "explore" objective; interacting with a
named world object completes an "interact" objective.
"""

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
        f"sqlite:///{tmp_path / 'stories.db'}",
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


def auth_headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    token = auth.create_access_token(user_id)
    return {"Authorization": f"Bearer {token}"}


def _start_story(client, headers, story_id: str = "harbour-ledger") -> None:
    response = client.post(f"/api/stories/{story_id}/start", headers=headers, json={"replay": False})
    assert response.status_code == 200, response.text


def _current(client, headers, story_id: str) -> dict:
    detail = client.get(f"/api/stories/{story_id}", headers=headers).json()
    return detail


def test_entering_a_destination_completes_explore_objective(isolated_client):
    headers = auth_headers("story-wiring-player")
    _start_story(isolated_client, headers)

    visit = isolated_client.post(
        "/api/world/destinations/waterfront-residences/visit",
        headers=headers,
        json={"destination_id": "waterfront-residences"},
    )
    assert visit.status_code == 200, visit.text

    detail = _current(isolated_client, headers, "harbour-ledger")
    assert "visit-archive" in detail["completed_objectives"]
    assert detail["current_objective"]["objective_id"] == "inspect-desk"


def test_inspecting_a_named_object_completes_interact_objective(isolated_client):
    headers = auth_headers("story-wiring-player-2")
    _start_story(isolated_client, headers)

    visit = isolated_client.post(
        "/api/world/destinations/waterfront-residences/visit",
        headers=headers,
        json={"destination_id": "waterfront-residences"},
    )
    assert visit.status_code == 200, visit.text

    inspect = isolated_client.post(
        "/api/world/objects/inspect",
        headers=headers,
        json={"object_key": "waterfront:desk", "kind": "sign", "action": "inspect", "location_id": "home"},
    )
    assert inspect.status_code == 200, inspect.text

    detail = _current(isolated_client, headers, "harbour-ledger")
    assert "inspect-desk" in detail["completed_objectives"]
    assert detail["current_objective"]["objective_id"] == "find-ledger"


def test_unrelated_destination_does_not_advance_story(isolated_client):
    headers = auth_headers("story-wiring-player-3")
    _start_story(isolated_client, headers)

    visit = isolated_client.post(
        "/api/world/destinations/theme-parks/visit",
        headers=headers,
        json={"destination_id": "theme-parks"},
    )
    assert visit.status_code == 200, visit.text

    detail = _current(isolated_client, headers, "harbour-ledger")
    assert detail["completed_objectives"] == []
    assert detail["current_objective"]["objective_id"] == "visit-archive"

def test_interacting_with_a_hidden_landmark_completes_hidden_objective(isolated_client):
    headers = auth_headers("story-wiring-player-4")
    _start_story(isolated_client, headers)
    visit = isolated_client.post(
        "/api/world/destinations/waterfront-residences/visit",
        headers=headers,
        json={"destination_id": "waterfront-residences"},
    )
    assert visit.status_code == 200, visit.text
    desk = isolated_client.post(
        "/api/world/objects/inspect",
        headers=headers,
        json={"object_key": "waterfront:desk", "kind": "info_display", "action": "read", "location_id": "waterfront-residences"},
    )
    assert desk.status_code == 200, desk.text
    hidden = isolated_client.post(
        "/api/world/objects/inspect",
        headers=headers,
        json={"object_key": "waterfront:hidden-ledger", "kind": "info_display", "action": "read", "location_id": "waterfront-residences"},
    )
    assert hidden.status_code == 200, hidden.text
    detail = _current(isolated_client, headers, "harbour-ledger")
    assert "find-ledger" in detail["completed_objectives"]
    assert detail["current_objective"]["objective_id"] == "photograph-page"

def test_harbour_ledger_can_be_lived_to_the_end(isolated_client):
    import base64

    headers = auth_headers("story-wiring-player-5")
    _start_story(isolated_client, headers)
    assert isolated_client.post(
        "/api/world/destinations/waterfront-residences/visit",
        headers=headers,
        json={"destination_id": "waterfront-residences"},
    ).status_code == 200
    for key in ("waterfront:desk", "waterfront:hidden-ledger"):
        response = isolated_client.post(
            "/api/world/objects/inspect",
            headers=headers,
            json={"object_key": key, "kind": "info_display", "action": "read", "location_id": "waterfront-residences"},
        )
        assert response.status_code == 200, response.text
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 120
    capture = isolated_client.post(
        "/api/captures",
        headers=headers,
        json={
            "name": "Ledger page",
            "room_id": "waterfront-residences",
            "data_url": "data:image/png;base64," + base64.b64encode(png).decode("ascii"),
            "viewpoint": {},
        },
    )
    assert capture.status_code == 200, capture.text
    detail = _current(isolated_client, headers, "harbour-ledger")
    assert detail["current_objective"]["objective_id"] == "return-ledger"
    returned = isolated_client.post(
        "/api/world/objects/inspect",
        headers=headers,
        json={"object_key": "waterfront:archive", "kind": "info_display", "action": "read", "location_id": "waterfront-residences"},
    )
    assert returned.status_code == 200, returned.text
    final = _current(isolated_client, headers, "harbour-ledger")
    assert final["status"] == "completed"
    assert final["total_objectives"] == len(final["completed_objectives"])
