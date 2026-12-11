"""Phase 6 interactive world object and destination discovery tests."""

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
        f"sqlite:///{tmp_path / 'world_objects.db'}",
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
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def interact(client, headers, *, key="home:kitchen:door", kind="door", action="open", location="home"):
    return client.post(
        "/api/world/objects/interact",
        headers=headers,
        json={"object_key": key, "kind": kind, "action": action, "location_id": location, "payload": {}},
    )


def test_object_kinds_are_reusable_definitions(isolated_client):
    headers = auth_headers("world-owner")
    response = isolated_client.get("/api/world/objects/kinds", headers=headers)
    assert response.status_code == 200, response.text
    kinds = {item["kind"]: item for item in response.json()["kinds"]}
    assert {"door", "elevator", "atm", "bench", "streetlight"} <= set(kinds)
    assert "open" in kinds["door"]["actions"]


def test_door_state_persists_and_locking_blocks_opening(isolated_client):
    headers = auth_headers("world-owner")
    opened = interact(isolated_client, headers, action="open")
    assert opened.status_code == 200, opened.text
    assert opened.json()["state"]["open"] is True

    locked = interact(isolated_client, headers, action="lock")
    assert locked.status_code == 200
    assert locked.json()["state"] == {"open": False, "locked": True}

    blocked = interact(isolated_client, headers, action="open")
    assert blocked.status_code == 409

    inspected = isolated_client.post(
        "/api/world/objects/inspect",
        headers=headers,
        json={"object_key": "home:kitchen:door", "kind": "door", "action": "inspect", "location_id": "home", "payload": {}},
    )
    assert inspected.status_code == 200
    assert inspected.json()["state"]["locked"] is True
    assert inspected.json()["interaction_count"] == 2


def test_elevator_moves_between_floors(isolated_client):
    headers = auth_headers("world-owner")
    up = interact(isolated_client, headers, key="tower:elevator", kind="elevator", action="ride_up")
    assert up.status_code == 200
    assert up.json()["state"]["floor"] == 1
    down = interact(isolated_client, headers, key="tower:elevator", kind="elevator", action="ride_down")
    assert down.json()["state"]["floor"] == 0


def test_atm_balance_includes_virtual_wallet(isolated_client):
    headers = auth_headers("world-owner")
    response = interact(isolated_client, headers, key="plaza:atm", kind="atm", action="balance")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["wallet"]["currency"] == "ORV"
    assert payload["wallet"]["credits"] >= 0


def test_unknown_kind_or_action_is_rejected(isolated_client):
    headers = auth_headers("world-owner")
    assert interact(isolated_client, headers, kind="teleporter", action="open").status_code == 422
    assert interact(isolated_client, headers, action="explode").status_code == 422


def test_object_state_is_isolated_per_user(isolated_client):
    owner = auth_headers("world-owner")
    other = auth_headers("world-other")
    interact(isolated_client, owner, action="open")
    inspected = isolated_client.post(
        "/api/world/objects/inspect",
        headers=other,
        json={"object_key": "home:kitchen:door", "kind": "door", "action": "inspect", "location_id": "home", "payload": {}},
    )
    assert inspected.status_code == 200
    assert inspected.json()["state"]["open"] is False


def test_destination_visits_increment_and_list(isolated_client):
    headers = auth_headers("world-owner")
    first = isolated_client.post(
        "/api/world/destinations/waterfront-residences/visit",
        headers=headers,
        json={"destination_id": "waterfront-residences", "category": "residential"},
    )
    assert first.status_code == 200, first.text
    second = isolated_client.post(
        "/api/world/destinations/waterfront-residences/visit",
        headers=headers,
        json={"destination_id": "waterfront-residences", "category": "residential"},
    )
    assert second.json()["visit_count"] == 2
    listing = isolated_client.get("/api/world/destinations/visits", headers=headers)
    assert listing.status_code == 200
    assert listing.json()["visits"][0]["destination_id"] == "waterfront-residences"
