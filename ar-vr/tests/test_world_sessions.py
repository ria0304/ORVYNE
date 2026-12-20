"""World runtime server state: destination sessions and journey progress."""

from __future__ import annotations

import pytest
import sqlalchemy
from app import auth, database
from app.services import commission_service
from app.world import sessions as world_sessions
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'world_sessions.db'}",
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


def test_stage_mapping_honours_context():
    assert world_sessions.stages_for_event("vehicle.ridden") == ["drive"]
    assert set(world_sessions.stages_for_event("destination.entered", {"destinationKind": "home"})) == {"home"}
    assert world_sessions.stages_for_event("destination.entered", {"destinationKind": "interior", "destinationId": "orvyne-museum"}) == ["discover"]
    assert world_sessions.stages_for_event("destination.entered", {"destinationKind": "interior", "destinationId": "orvyne-galleria"}) == []
    assert world_sessions.stages_for_event("unknown.event") == []
    assert world_sessions.stage_ids() == ("home", "style", "shop", "discover", "drive", "belong")


def test_commission_venue_alias_matches_legacy_and_catalogue_ids():
    # Legacy steps name the fictional district id; real entries carry the
    # catalogue id. Both directions must match.
    legacy = {"event": "venue_visited", "venue_id": "velaris-atelier"}
    current = {"event": "venue_visited", "venue_id": "jewellery-district"}
    for req in (legacy, current):
        assert commission_service._matches_requirements(None, "u", req, "venue_visited", {"venue_id": "jewellery-district"})
        assert commission_service._matches_requirements(None, "u", req, "venue_visited", {"venue_id": "velaris-atelier"})
        assert not commission_service._matches_requirements(None, "u", req, "venue_visited", {"venue_id": "orvyne-museum"})


def test_entering_and_exiting_a_destination(isolated_client):
    headers = auth_headers("session-user")
    entered = isolated_client.post("/api/world/sessions/enter", headers=headers, json={"destination_id": "orvyne-museum", "destination_kind": "interior"})
    assert entered.status_code == 200, entered.text
    assert entered.json()["entered_count"] == 1
    assert entered.json()["phase"] == "active"

    again = isolated_client.post("/api/world/sessions/enter", headers=headers, json={"destination_id": "orvyne-museum", "destination_kind": "interior"})
    assert again.json()["entered_count"] == 2

    listing = isolated_client.get("/api/world/sessions", headers=headers)
    assert listing.status_code == 200
    assert listing.json()["active"] == "orvyne-museum"
    assert listing.json()["sessions"][0]["destination_id"] == "orvyne-museum"

    # Product loop: the same entries bank destination visits (2 entries = 2 visits).
    visits = isolated_client.get("/api/world/destinations/visits", headers=headers)
    assert visits.status_code == 200, visits.text
    rows = {row["destination_id"]: row for row in visits.json()["visits"]}
    assert rows["orvyne-museum"]["visit_count"] == 2

    exited = isolated_client.post("/api/world/sessions/exit", headers=headers, json={"destination_id": "orvyne-museum"})
    assert exited.status_code == 200
    assert exited.json()["phase"] == "idle"
    assert isolated_client.get("/api/world/sessions", headers=headers).json()["active"] is None


def test_exiting_an_unknown_session_is_404(isolated_client):
    headers = auth_headers("session-user")
    response = isolated_client.post("/api/world/sessions/exit", headers=headers, json={"destination_id": "nowhere"})
    assert response.status_code == 404


def test_entry_idempotency_key_replays_same_visit_but_counts_new_visits(isolated_client):
    db = database.get_db_session()
    try:
        first = world_sessions.record_entry(
            db, "walk-user", "orvyne-museum", idempotency_key="world_entry:trip-1:walk-user"
        )
        assert first["entered_count"] == 1

        replay = world_sessions.record_entry(
            db, "walk-user", "orvyne-museum", idempotency_key="world_entry:trip-1:walk-user"
        )
        assert replay["entered_count"] == 1

        world_sessions.record_exit(db, "walk-user", "orvyne-museum")

        second = world_sessions.record_entry(
            db, "walk-user", "orvyne-museum", idempotency_key="world_entry:trip-2:walk-user"
        )
        assert second["entered_count"] == 2

        retry = world_sessions.record_entry(
            db, "walk-user", "orvyne-museum", idempotency_key="world_entry:trip-2:walk-user"
        )
        assert retry["entered_count"] == 2
        assert (
            db.query(database.WorldDestinationEntryKeys)
            .filter_by(user_id="walk-user")
            .count()
            == 2
        )
    finally:
        db.close()


def test_journey_advances_once_per_stage(isolated_client):
    headers = auth_headers("journey-user")
    first = isolated_client.post("/api/world/journey/advance", headers=headers, json={"event_kind": "vehicle.ridden"})
    assert first.status_code == 200, first.text
    assert first.json()["completed"] == ["drive"]
    assert first.json()["journey"]["done"] == 1

    replay = isolated_client.post("/api/world/journey/advance", headers=headers, json={"event_kind": "vehicle.ridden"})
    assert replay.json()["completed"] == []
    assert replay.json()["journey"]["done"] == 1

    payload = isolated_client.get("/api/world/journey", headers=headers).json()
    assert payload["total"] == 6
    assert payload["next"]["id"] == "home"
    drive = next(stage for stage in payload["stages"] if stage["id"] == "drive")
    assert drive["completed"] is True and drive["completed_at"]


def test_entering_a_home_and_a_venue_completes_different_stages(isolated_client):
    headers = auth_headers("journey-user")
    isolated_client.post("/api/world/sessions/enter", headers=headers, json={"destination_id": "personal-home", "destination_kind": "home"})
    isolated_client.post("/api/world/sessions/enter", headers=headers, json={"destination_id": "orvyne-museum", "destination_kind": "interior"})
    payload = isolated_client.get("/api/world/journey", headers=headers).json()
    completed = {stage["id"] for stage in payload["stages"] if stage["completed"]}
    assert completed == {"home", "discover"}


def test_journey_is_per_user(isolated_client):
    isolated_client.post("/api/world/journey/advance", headers=auth_headers("alice"), json={"event_kind": "vehicle.ridden"})
    bob = isolated_client.get("/api/world/journey", headers=auth_headers("bob")).json()
    assert bob["done"] == 0


def test_endpoints_require_authentication(isolated_client):
    assert isolated_client.get("/api/world/journey").status_code == 401
    assert isolated_client.post("/api/world/sessions/enter", json={"destination_id": "x"}).status_code == 401


def test_completing_an_activity_is_idempotent(isolated_client):
    headers = auth_headers("activity-user")
    first = isolated_client.post(
        "/api/world/activities/complete",
        headers=headers,
        json={"destination_id": "orvyne-beach", "activity_id": "orvyne-beach:swim"},
    )
    assert first.status_code == 200, first.text
    assert first.json()["newly_completed"] is True
    assert first.json()["activity"]["destination_id"] == "orvyne-beach"
    assert first.json()["activity"]["shared_with"] == 0

    again = isolated_client.post(
        "/api/world/activities/complete",
        headers=headers,
        json={"destination_id": "orvyne-beach", "activity_id": "orvyne-beach:swim"},
    )
    assert again.status_code == 200, again.text
    assert again.json()["newly_completed"] is False

    listing = isolated_client.get("/api/world/activities", headers=headers)
    assert listing.status_code == 200
    ids = [row["activity_id"] for row in listing.json()["activities"]]
    assert ids == ["orvyne-beach:swim"]

    filtered = isolated_client.get("/api/world/activities?destination_id=orvyne-museum", headers=headers)
    assert filtered.json()["activities"] == []


def test_completing_an_unknown_activity_is_rejected(isolated_client):
    headers = auth_headers("activity-fake-user")
    invented = isolated_client.post(
        "/api/world/activities/complete",
        headers=headers,
        json={"destination_id": "orvyne-beach", "activity_id": "orvyne-beach:fly-to-the-moon"},
    )
    assert invented.status_code == 422, invented.text

    mismatched = isolated_client.post(
        "/api/world/activities/complete",
        headers=headers,
        json={"destination_id": "orvyne-museum", "activity_id": "orvyne-beach:swim"},
    )
    assert mismatched.status_code == 422, mismatched.text

    listing = isolated_client.get("/api/world/activities", headers=headers)
    assert listing.json()["activities"] == []


def test_activity_endpoints_require_authentication(isolated_client):
    assert isolated_client.post("/api/world/activities/complete", json={"destination_id": "a", "activity_id": "b"}).status_code in (401, 403)
    assert isolated_client.get("/api/world/activities").status_code in (401, 403)


def test_stage_mapping_accepts_bridge_progression_vocabulary():
    # The frontend ActivityBridge sends progressionEvent names, not dotted
    # world-event kinds; both vocabularies must resolve to the same stages.
    assert world_sessions.stages_for_event("furniture_placed") == ["home"]
    assert world_sessions.stages_for_event("look_saved") == ["style"]
    assert world_sessions.stages_for_event("batisse_home_built") == ["home"]
    assert world_sessions.stages_for_event(
        "destination_visited", {"destinationKind": "interior", "destinationId": "orvyne-museum"}
    ) == ["discover"]
    assert world_sessions.stages_for_event(
        "destination_visited", {"destinationKind": "home", "destinationId": "personal-home"}
    ) == ["home"]


def test_journey_advance_accepts_bridge_progression_kinds(isolated_client):
    headers = auth_headers("bridge-journey-user")
    placed = isolated_client.post(
        "/api/world/journey/advance", headers=headers,
        json={"event_kind": "furniture_placed", "source_event": "furniture_placed:we_1"},
    )
    assert placed.status_code == 200, placed.text
    assert placed.json()["completed"] == ["home"]

    saved = isolated_client.post(
        "/api/world/journey/advance", headers=headers,
        json={"event_kind": "look_saved", "source_event": "look_saved:we_2"},
    )
    assert saved.json()["completed"] == ["style"]

    visited = isolated_client.post(
        "/api/world/journey/advance", headers=headers,
        json={
            "event_kind": "destination_visited", "source_event": "destination_visited:we_3",
            "destination_id": "orvyne-museum", "destination_kind": "interior",
        },
    )
    assert visited.json()["completed"] == ["discover"]


def test_batisse_home_built_bridge_event_awards_xp_once(isolated_client):
    headers = auth_headers("bridge-home-xp-user")
    body = {"event_kind": "batisse_home_built", "source_event": "batisse_home_built:we_1"}
    assert isolated_client.post("/api/world/journey/advance", headers=headers, json=body).status_code == 200
    # Replay with the same bridge dedupe key awards nothing twice.
    assert isolated_client.post("/api/world/journey/advance", headers=headers, json=body).status_code == 200

    progress = isolated_client.get("/api/identity/progress", headers=headers).json()
    assert progress["mastery"]["pillars"]["architect"]["xp"] == 30


def test_only_one_destination_is_active_after_switching(isolated_client):
    headers = auth_headers("switch-user")
    isolated_client.post("/api/world/sessions/enter", headers=headers, json={"destination_id": "orvyne-museum", "destination_kind": "interior"})
    isolated_client.post("/api/world/sessions/enter", headers=headers, json={"destination_id": "orvyne-beach", "destination_kind": "exterior"})
    listing = isolated_client.get("/api/world/sessions", headers=headers).json()
    assert listing["active"] == "orvyne-beach"
    active = [row for row in listing["sessions"] if row["phase"] == "active"]
    assert [row["destination_id"] for row in active] == ["orvyne-beach"]
