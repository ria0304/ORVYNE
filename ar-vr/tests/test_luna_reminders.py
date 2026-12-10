"""Luna reminder tests: CRUD, validation, ownership isolation and delivery state."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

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
        f"sqlite:///{tmp_path / 'reminders.db'}",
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


def auth_headers(user_id: str = "reminder-user") -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def due_in(minutes: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()


def create(client, headers, text="Water the plants", minutes=10):
    response = client.post("/api/luna/reminders", headers=headers, json={"text": text, "due_at": due_in(minutes)})
    assert response.status_code == 201, response.text
    return response.json()


def test_reminder_endpoints_require_auth(isolated_client):
    assert isolated_client.get("/api/luna/reminders").status_code == 401
    assert isolated_client.post("/api/luna/reminders", json={"text": "x", "due_at": due_in(5)}).status_code == 401


def test_create_and_list_a_reminder(isolated_client):
    headers = auth_headers()
    reminder = create(isolated_client, headers, "Water the plants", 10)
    assert reminder["reminder_id"].startswith("rem_")
    assert reminder["text"] == "Water the plants"
    assert reminder["due_at"].endswith("+00:00")
    assert reminder["completed_at"] is None
    assert reminder["overdue"] is False

    listed = isolated_client.get("/api/luna/reminders", headers=headers).json()["reminders"]
    assert [r["reminder_id"] for r in listed] == [reminder["reminder_id"]]


def test_reminders_are_sorted_by_due_time(isolated_client):
    headers = auth_headers()
    late = create(isolated_client, headers, "Late", 30)
    early = create(isolated_client, headers, "Early", 5)
    listed = isolated_client.get("/api/luna/reminders", headers=headers).json()["reminders"]
    assert [r["reminder_id"] for r in listed] == [early["reminder_id"], late["reminder_id"]]


@pytest.mark.parametrize("payload", [
    {"text": "   ", "due_at": due_in(5)},
    {"text": "Past", "due_at": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()},
    {"text": "Too far", "due_at": (datetime.now(timezone.utc) + timedelta(days=400)).isoformat()},
    {"text": "Bad date", "due_at": "not-a-date"},
    {"text": "x" * 201, "due_at": due_in(5)},
    {"text": "Extra", "due_at": due_in(5), "user_id": "someone-else"},
])
def test_invalid_reminders_are_rejected(isolated_client, payload):
    assert isolated_client.post("/api/luna/reminders", headers=auth_headers(), json=payload).status_code == 422


def test_reminders_are_isolated_between_users(isolated_client):
    alice = auth_headers("alice-reminders")
    bob = auth_headers("bob-reminders")
    reminder = create(isolated_client, alice)

    assert isolated_client.get("/api/luna/reminders", headers=bob).json()["reminders"] == []
    assert isolated_client.post(f"/api/luna/reminders/{reminder['reminder_id']}/complete", headers=bob).status_code == 404
    assert isolated_client.delete(f"/api/luna/reminders/{reminder['reminder_id']}", headers=bob).status_code == 404
    assert len(isolated_client.get("/api/luna/reminders", headers=alice).json()["reminders"]) == 1


def test_completing_hides_a_reminder_by_default(isolated_client):
    headers = auth_headers()
    reminder = create(isolated_client, headers)
    completed = isolated_client.post(f"/api/luna/reminders/{reminder['reminder_id']}/complete", headers=headers)
    assert completed.status_code == 200
    assert completed.json()["completed_at"] is not None

    assert isolated_client.get("/api/luna/reminders", headers=headers).json()["reminders"] == []
    all_reminders = isolated_client.get("/api/luna/reminders?include_completed=true", headers=headers).json()["reminders"]
    assert all_reminders[0]["completed_at"] is not None

    # Completing twice is idempotent.
    again = isolated_client.post(f"/api/luna/reminders/{reminder['reminder_id']}/complete", headers=headers)
    assert again.status_code == 200
    assert again.json()["completed_at"] == completed.json()["completed_at"]


def test_deleting_a_reminder(isolated_client):
    headers = auth_headers()
    reminder = create(isolated_client, headers)
    deleted = isolated_client.delete(f"/api/luna/reminders/{reminder['reminder_id']}", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert isolated_client.get("/api/luna/reminders", headers=headers).json()["reminders"] == []
    assert isolated_client.delete(f"/api/luna/reminders/{reminder['reminder_id']}", headers=headers).status_code == 404


def test_overdue_is_computed_from_the_server_clock(isolated_client):
    headers = auth_headers()
    reminder = create(isolated_client, headers, "Stretch", 20)
    db = database.get_db_session()
    try:
        row = db.query(database.LunaReminders).filter_by(reminder_id=reminder["reminder_id"]).one()
        row.due_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=2)
        db.commit()
    finally:
        db.close()
    listed = isolated_client.get("/api/luna/reminders", headers=headers).json()["reminders"]
    assert listed[0]["overdue"] is True
