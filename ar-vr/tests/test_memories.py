"""ORVYNE Memories tests: unified timeline, filtering, pagination, favourites and isolation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import auth, database
from app.main import app
from auth_support import ensure_account

BASE = datetime(2026, 12, 10, 12, 0, 0)


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'memories.db'}",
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


def auth_headers(user_id: str = "memory-user") -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def seed_history(user_id: str, prefix: str = "", offset_hours: int = 0) -> None:
    """One row in every source system for a user, with distinct timestamps."""
    db = database.get_db_session()
    try:
        def at(hours: int) -> datetime:
            return BASE - timedelta(hours=hours + offset_hours)

        db.add(database.ActivityEvents(user_id=user_id, event_id=f"{prefix}act-1", kind="furniture_placed", detail={"furniture_type": "sofa"}, created_at=at(1)))
        db.add(database.ActivityEvents(user_id=user_id, event_id=f"{prefix}act-2", kind="pet_adopted", detail={"species": "dog"}, created_at=at(2)))
        db.add(database.Captures(user_id=user_id, capture_id=f"{prefix}cap-1", name="Sunset", room_id="living", filename="sunset.png", created_at=at(3)))
        db.add(database.MallOrders(id=f"{prefix}order-1", user_id=user_id, wallet_id=1, store_id="fern", total=18, currency="ORV", status="completed", created_at=at(4)))
        db.add(database.Pets(user_id=user_id, pet_id=f"{prefix}pet-1", species="dog", name="Biscuit", needs={}, cooldowns={}, created_at=at(5)))
        db.add(database.PetEvents(user_id=user_id, pet_id=f"{prefix}pet-1", action="feed", detail={"needs": {}}, created_at=at(6)))
        db.add(database.LunaReminders(user_id=user_id, reminder_id=f"{prefix}rem-1", text="Water the plants", due_at=at(-1), created_at=at(7)))
        db.add(database.ProgressionEvent(user_id=user_id, dedupe_key=f"{prefix}xp-1", pillar="style", xp_awarded=12, source_kind="outfit_saved", detail={}, created_at=at(8)))
        db.commit()
    finally:
        db.close()


def timeline(client, headers, query: str = "") -> list[dict]:
    response = client.get(f"/api/memories/timeline{query}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["memories"]


def test_timeline_merges_every_source_newest_first(isolated_client):
    headers = auth_headers()
    seed_history("memory-user")
    entries = timeline(isolated_client, headers)
    assert {entry["source"] for entry in entries} == {"activity", "capture", "purchase", "pet", "reminder", "achievement"}
    times = [entry["at"] for entry in entries]
    assert times == sorted(times, reverse=True)
    titles = " | ".join(entry["title"] for entry in entries)
    assert "Biscuit was fed" in titles
    assert "Captured “Sunset”" in titles
    assert "Reminder: Water the plants" in titles


def test_timeline_can_filter_sources(isolated_client):
    headers = auth_headers()
    seed_history("memory-user")
    entries = timeline(isolated_client, headers, "?sources=pet,reminder")
    assert {entry["source"] for entry in entries} == {"pet", "reminder"}


def test_timeline_is_paginated(isolated_client):
    headers = auth_headers()
    seed_history("memory-user")
    first = timeline(isolated_client, headers, "?limit=3")
    assert len(first) == 3
    rest = timeline(isolated_client, headers, f"?limit=3&before={first[-1]['at']}")
    assert len(rest) == 3
    assert {e["memory_id"] for e in first}.isdisjoint({e["memory_id"] for e in rest})


def test_timeline_is_isolated_between_users(isolated_client):
    alice = auth_headers("alice-memories")
    bob = auth_headers("bob-memories")
    seed_history("alice-memories", prefix="a-")
    assert timeline(isolated_client, bob) == []
    titles = [entry["title"] for entry in timeline(isolated_client, alice)]
    assert "Captured “Sunset”" in titles


def test_favourites_can_be_saved_listed_and_removed(isolated_client):
    headers = auth_headers()
    payload = {
        "memory_id": "capture:cap-1",
        "snapshot": {"source": "capture", "title": "Sunset", "at": "2026-12-10T09:00:00+00:00", "detail": {"room_id": "living"}},
    }
    created = isolated_client.post("/api/memories/favourites", headers=headers, json=payload)
    assert created.status_code == 201, created.text
    assert created.json()["snapshot"]["title"] == "Sunset"

    listed = isolated_client.get("/api/memories/favourites", headers=headers).json()["favourites"]
    assert [f["memory_id"] for f in listed] == ["capture:cap-1"]

    removed = isolated_client.delete("/api/memories/favourites/capture:cap-1", headers=headers)
    assert removed.status_code == 200
    assert isolated_client.get("/api/memories/favourites", headers=headers).json()["favourites"] == []
    assert isolated_client.delete("/api/memories/favourites/capture:cap-1", headers=headers).status_code == 404


def test_favourites_are_isolated_and_validated(isolated_client):
    alice = auth_headers("alice-favourites")
    bob = auth_headers("bob-favourites")
    snapshot = {"source": "activity", "title": "Did a thing"}
    assert isolated_client.post("/api/memories/favourites", headers=alice, json={"memory_id": "activity:a1", "snapshot": snapshot}).status_code == 201
    assert isolated_client.get("/api/memories/favourites", headers=bob).json()["favourites"] == []
    assert isolated_client.delete("/api/memories/favourites/activity:a1", headers=bob).status_code == 404

    assert isolated_client.post("/api/memories/favourites", headers=alice, json={"memory_id": "nonsense", "snapshot": snapshot}).status_code == 422
    assert isolated_client.post("/api/memories/favourites", headers=alice, json={"memory_id": "activity:a2", "snapshot": {"source": "activity", "title": ""}}).status_code == 422
    assert isolated_client.post("/api/memories/favourites", headers=alice, json={"memory_id": "activity:a2", "snapshot": {**snapshot, "extra": 1}}).status_code == 422


def test_favourite_snapshot_is_bounded(isolated_client):
    headers = auth_headers()
    snapshot = {"source": "activity", "title": "x" * 120, "detail": {f"key{index}": "y" * 120 for index in range(40)}}
    response = isolated_client.post("/api/memories/favourites", headers=headers, json={"memory_id": "activity:big", "snapshot": snapshot})
    assert response.status_code == 422


def test_reminder_and_memory_endpoints_require_auth(isolated_client):
    assert isolated_client.get("/api/memories/timeline").status_code == 401
    assert isolated_client.get("/api/memories/favourites").status_code == 401
    assert isolated_client.post("/api/memories/favourites", json={"memory_id": "activity:a", "snapshot": {"source": "activity", "title": "t"}}).status_code == 401


def test_luna_tool_reads_recent_memories_for_the_owner_only(isolated_client):
    alice = auth_headers("alice-tool-memories")
    bob = auth_headers("bob-tool-memories")
    seed_history("alice-tool-memories", prefix="t-")
    response = isolated_client.post("/api/luna/tools/get_recent_memories/execute", headers=alice, json={"args": {"limit": 3}})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert len(body["data"]["memories"]) == 3
    assert all("title" in entry and "source" in entry for entry in body["data"]["memories"])

    other = isolated_client.post("/api/luna/tools/get_recent_memories/execute", headers=bob, json={"args": {"limit": 3}})
    assert other.json()["data"]["memories"] == []
