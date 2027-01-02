"""Phase 6 interactive world object and destination discovery tests."""

from __future__ import annotations

import pytest
import sqlalchemy
from app import auth, database
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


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


def interact(client, headers, *, key="home:kitchen:door", kind="door", action="open", location="home", shared=False):
    return client.post(
        "/api/world/objects/interact",
        headers=headers,
        json={"object_key": key, "kind": kind, "action": action, "location_id": location, "payload": {}, "shared": shared},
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


def test_shared_venue_object_converges_across_users_with_versions(isolated_client):
    ada = auth_headers("venue-ada")
    bo = auth_headers("venue-bo")
    key = "museum:gallery-light"
    first = interact(isolated_client, ada, key=key, kind="streetlight", action="toggle",
                     location="orvyne-museum", shared=True)
    assert first.status_code == 200, first.text
    assert first.json()["state"]["on"] is False
    assert first.json()["version"] == 1
    assert first.json()["shared"] is True

    # A late joiner loads the room's current shared state without touching it.
    listing = isolated_client.get("/api/world/objects?location_id=orvyne-museum", headers=bo)
    assert listing.status_code == 200, listing.text
    rows = {row["object_key"]: row for row in listing.json()["objects"]}
    assert rows[key]["state"]["on"] is False
    assert rows[key]["version"] == 1

    # The second visitor's toggle continues the same shared row (version 2),
    # and the first visitor now lists the converged state.
    second = interact(isolated_client, bo, key=key, kind="streetlight", action="toggle",
                      location="orvyne-museum", shared=True)
    assert second.json()["state"]["on"] is True
    assert second.json()["version"] == 2
    relisting = isolated_client.get("/api/world/objects?location_id=orvyne-museum", headers=ada)
    rows = {row["object_key"]: row for row in relisting.json()["objects"]}
    assert rows[key]["state"]["on"] is True
    assert rows[key]["version"] == 2


def test_shared_flag_never_shares_the_home_location(isolated_client):
    owner = auth_headers("home-owner")
    other = auth_headers("home-other")
    interact(isolated_client, owner, action="open", shared=True)
    inspected = isolated_client.post(
        "/api/world/objects/inspect",
        headers=other,
        json={"object_key": "home:kitchen:door", "kind": "door", "action": "inspect", "location_id": "home", "payload": {}},
    )
    assert inspected.status_code == 200
    assert inspected.json()["state"]["open"] is False
    assert inspected.json()["shared"] is False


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


def test_concurrent_shared_object_interactions_serialise_without_lost_updates(isolated_client):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from app.world import objects as world_objects

    key = "museum:race-light"
    barrier = threading.Barrier(2)

    def toggle(user_id: str) -> int:
        db = database.SessionLocal()
        try:
            barrier.wait(timeout=10)
            result = world_objects.interact(
                db, user_id, key, "streetlight", "toggle",
                location_id="orvyne-museum", shared=True,
            )
            return int(result["version"])
        finally:
            db.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        versions = sorted(executor.map(toggle, ("race-ada", "race-bo")))

    assert versions == [1, 2], "each concurrent toggle must claim its own version"
    listing = isolated_client.get(
        "/api/world/objects?location_id=orvyne-museum", headers=auth_headers("race-ada")
    ).json()["objects"]
    row = next(item for item in listing if item["object_key"] == key)
    assert row["version"] == 2
