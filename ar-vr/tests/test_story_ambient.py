"""Ambient story triggers: location, time, item and relationship conditions."""

from __future__ import annotations

import pytest
import sqlalchemy
from app import auth, database
from app.main import app
from app.services import story_service
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'ambient.db'}",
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


def test_time_period_edges():
    assert story_service.time_period(6) == "morning"
    assert story_service.time_period(13) == "afternoon"
    assert story_service.time_period(19) == "evening"
    assert story_service.time_period(23) == "night"
    assert story_service.time_period(2) == "night"


def test_ambient_location_and_time_trigger(isolated_client):
    headers = auth_headers("ambient-player")
    started = isolated_client.post("/api/stories/lantern-watch/start", headers=headers, json={"replay": False})
    assert started.status_code == 200, started.text
    assert started.json()["current_objective"]["objective_id"] == "museum-evening"

    db = database.SessionLocal()
    try:
        # Wrong hour: nothing advances even though the player is there.
        assert story_service.check_ambient(db, "ambient-player", location_ids=["orvyne-museum"], hour=9) == []
        # Right hour but not at the museum: still nothing.
        assert story_service.check_ambient(db, "ambient-player", hour=19) == []
        # Both conditions hold: the objective advances.
        advanced = story_service.check_ambient(db, "ambient-player", location_ids=["orvyne-museum"], hour=19)
        assert advanced and advanced[0]["objective_index"] == 1
        assert advanced[0]["current_objective"]["objective_id"] == "carry-ledger-keepsake"
    finally:
        db.close()


def test_ambient_item_condition_reads_owned_items(isolated_client):
    headers = auth_headers("ambient-collector")
    isolated_client.post("/api/stories/lantern-watch/start", headers=headers, json={"replay": False})
    db = database.SessionLocal()
    try:
        story_service.check_ambient(db, "ambient-collector", location_ids=["orvyne-museum"], hour=19)
        # Chapter 2 waits for the keepsake item.
        assert story_service.check_ambient(db, "ambient-collector") == []
        db.add(database.OwnedItems(
            user_id="ambient-collector",
            item_id="story-keepsake:harbour-ledger",
            kind="keepsake",
            source="reward",
            name="Keepsake: The Harbour Ledger",
            quantity=1,
            appearance={},
            details={},
            transaction_id="keepsake-grant",
        ))
        db.commit()
        advanced = story_service.check_ambient(db, "ambient-collector")
        assert advanced and advanced[0]["current_objective"]["objective_id"] == "greet-ines"
    finally:
        db.close()


def test_ambient_relationship_condition_and_endpoint(isolated_client):
    headers = auth_headers("ambient-friend")
    isolated_client.post("/api/stories/lantern-watch/start", headers=headers, json={"replay": False})
    db = database.SessionLocal()
    try:
        story_service.check_ambient(db, "ambient-friend", location_ids=["orvyne-museum"], hour=19)
        db.add(database.OwnedItems(
            user_id="ambient-friend",
            item_id="story-keepsake:harbour-ledger",
            kind="keepsake",
            source="reward",
            name="Keepsake: The Harbour Ledger",
            quantity=1,
            appearance={},
            details={},
            transaction_id="keepsake-grant",
        ))
        db.commit()
        story_service.check_ambient(db, "ambient-friend")
        # No friendship yet: the last chapter holds.
        assert story_service.check_ambient(db, "ambient-friend") == []
        db.add(database.NpcFriendship(user_id="ambient-friend", npc_id="ines", points=1))
        db.commit()
    finally:
        db.close()
    # The endpoint resolves the same conditions server-side.
    response = isolated_client.post("/api/stories/ambient/check", headers=headers)
    assert response.status_code == 200, response.text
    advanced = response.json()["advanced"]
    assert advanced and advanced[0]["status"] == "completed"
