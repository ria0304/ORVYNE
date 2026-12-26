"""Player-facing world history, offline digest and snapshot recovery endpoints."""

from __future__ import annotations

import pytest
import sqlalchemy
from app import auth, database
from app.main import app
from app.world import history
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'world-history.db'}",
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


def auth_headers(user_id: str = "history-visitor") -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def _seed_history(user_id: str) -> None:
    db = database.get_db_session()
    try:
        job = history.enqueue_world_change(
            db, user_id, "weather", {"weather": "rain"}, changed_by="test", reason="unit",
        )
        db.commit()
        history.handle_world_history_write(db, job["payload"])
        snap = history.enqueue_snapshot(db, user_id, "environment", {"season": "winter"})
        db.commit()
        history.handle_world_snapshot(db, snap["payload"])
    finally:
        db.close()


def test_world_history_endpoints_require_authentication(isolated_client):
    assert isolated_client.get("/api/world/history").status_code == 401
    assert isolated_client.get("/api/world/offline-summary").status_code == 401
    assert isolated_client.get("/api/world/snapshots/environment").status_code == 401
    assert isolated_client.get("/api/world/recovery").status_code == 401
    assert isolated_client.post("/api/world/recovery/restore").status_code == 401


def test_world_history_and_offline_summary_return_recorded_changes(isolated_client):
    headers = auth_headers("history-reader")
    _seed_history("history-reader")

    response = isolated_client.get("/api/world/history", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["count"] == 1
    assert body["changes"][0]["change_type"] == "weather"
    assert body["changes"][0]["new_state"] == {"weather": "rain"}

    filtered = isolated_client.get("/api/world/history?change_type=object", headers=headers)
    assert filtered.json()["count"] == 0

    digest = isolated_client.get("/api/world/offline-summary", headers=headers)
    assert digest.status_code == 200
    assert digest.json()["count"] == 1
    assert digest.json()["highlights"][0]["change_type"] == "weather"


def test_world_history_is_scoped_to_the_authenticated_user(isolated_client):
    _seed_history("owner-user")
    response = isolated_client.get("/api/world/history", headers=auth_headers("other-user"))
    assert response.status_code == 200
    assert response.json()["count"] == 0


def test_world_snapshot_endpoint_returns_latest_or_404(isolated_client):
    headers = auth_headers("snapshot-user")
    _seed_history("snapshot-user")

    found = isolated_client.get("/api/world/snapshots/environment", headers=headers)
    assert found.status_code == 200, found.text
    snapshot = found.json()["snapshot"]
    assert snapshot["state_data"] == {"season": "winter"}
    assert len(snapshot["checksum"]) == 64

    missing = isolated_client.get("/api/world/snapshots/unknown", headers=headers)
    assert missing.status_code == 404


def test_world_recovery_audits_and_restores_snapshot_state(isolated_client):
    headers = auth_headers("recovery-user")
    empty = isolated_client.get("/api/world/recovery", headers=headers)
    assert empty.status_code == 200, empty.text
    assert empty.json()["snapshot_found"] is False
    assert isolated_client.post("/api/world/recovery/restore", headers=headers).status_code == 404

    _seed_history("recovery-user")
    audit = isolated_client.get("/api/world/recovery", headers=headers)
    assert audit.status_code == 200, audit.text
    body = audit.json()
    assert body["snapshot_found"] is True
    assert body["reconstructed_state"]["season"] == "winter"

    restored = isolated_client.post("/api/world/recovery/restore", headers=headers)
    assert restored.status_code == 200, restored.text
    payload = restored.json()
    assert payload["restored"] is True
    assert payload["version"] == 2
    assert payload["restored_fields"] == ["season"]
    assert payload["matches_world_state"] is True

    state = isolated_client.get("/api/world/state", headers=headers).json()
    assert state["saved"] is True
    assert state["season"] == "winter"
