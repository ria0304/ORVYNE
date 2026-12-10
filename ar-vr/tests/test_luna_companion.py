"""Luna companion identity tests.

The companion is ORVYNE's per-user robot identity: exactly one row per user,
validated cosmetics, and no cross-user visibility. These tests use the real
FastAPI app over an isolated SQLite database.
"""

from __future__ import annotations

import pytest
import sqlalchemy
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app import auth, database
from app.main import app
from auth_support import ensure_account


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'luna-companion.db'}",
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


def auth_headers(user_id: str = "companion-user") -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def test_companion_endpoints_require_auth(isolated_client):
    assert isolated_client.get("/api/luna/companion").status_code == 401
    assert isolated_client.put("/api/luna/companion", json={"name": "Nova"}).status_code == 401


def test_first_request_provisions_exactly_one_luna_with_defaults(isolated_client):
    body = isolated_client.get("/api/luna/companion", headers=auth_headers())
    assert body.status_code == 200, body.text
    data = body.json()
    assert data["user_id"] == "companion-user"
    assert data["name"] == "Luna"
    assert data["shell_color"] == "#4a3d67"
    assert data["eye_color"] == "#00ffcc"
    assert data["accent_color"] == "#5d5185"
    assert data["theme"] == "companion"
    assert data["accessory"] == "none"

    db = database.get_db_session()
    try:
        rows = db.query(database.LunaCompanion).all()
        assert len(rows) == 1
    finally:
        db.close()


def test_repeated_reads_never_create_a_second_luna(isolated_client):
    headers = auth_headers()
    for _ in range(5):
        assert isolated_client.get("/api/luna/companion", headers=headers).status_code == 200
    db = database.get_db_session()
    try:
        assert db.query(database.LunaCompanion).count() == 1
    finally:
        db.close()


def test_unique_index_rejects_a_second_row_for_the_same_user(isolated_client):
    headers = auth_headers()
    assert isolated_client.get("/api/luna/companion", headers=headers).status_code == 200
    db = database.get_db_session()
    try:
        db.add(database.LunaCompanion(user_id="companion-user", name="Impostor"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        db.close()


def test_updates_persist_and_colours_are_normalised(isolated_client):
    headers = auth_headers()
    first = isolated_client.get("/api/luna/companion", headers=headers).json()

    updated = isolated_client.put(
        "/api/luna/companion",
        headers=headers,
        json={"name": "  Nova   Byte  ", "shell_color": "#AABBCC", "theme": "aurora", "accessory": "antenna"},
    )
    assert updated.status_code == 200, updated.text
    data = updated.json()
    assert data["name"] == "Nova Byte"
    assert data["shell_color"] == "#aabbcc"
    assert data["theme"] == "aurora"
    assert data["accessory"] == "antenna"
    # Untouched fields are preserved.
    assert data["eye_color"] == first["eye_color"]
    assert data["accent_color"] == first["accent_color"]

    restored = isolated_client.get("/api/luna/companion", headers=headers).json()
    assert restored["name"] == "Nova Byte"
    assert restored["shell_color"] == "#aabbcc"
    assert restored["theme"] == "aurora"


def test_two_users_have_independent_companions(isolated_client):
    alice = auth_headers("alice-companion")
    bob = auth_headers("bob-companion")

    assert isolated_client.put(
        "/api/luna/companion", headers=alice, json={"name": "Astra", "shell_color": "#112233"},
    ).status_code == 200

    bob_luna = isolated_client.get("/api/luna/companion", headers=bob).json()
    assert bob_luna["user_id"] == "bob-companion"
    assert bob_luna["name"] == "Luna"
    assert bob_luna["shell_color"] == "#4a3d67"

    alice_luna = isolated_client.get("/api/luna/companion", headers=alice).json()
    assert alice_luna["name"] == "Astra"
    assert alice_luna["shell_color"] == "#112233"


@pytest.mark.parametrize("payload", [
    {"shell_color": "red"},
    {"shell_color": "#12345"},
    {"eye_color": "#GGGGGG"},
    {"theme": "neon-overlord"},
    {"accessory": "jetpack"},
    {"name": "   "},
    {"user_id": "someone-else"},
    {"name": "x" * 41},
])
def test_invalid_companion_updates_are_rejected(isolated_client, payload):
    response = isolated_client.put("/api/luna/companion", headers=auth_headers(), json=payload)
    assert response.status_code == 422, response.text


def test_rejected_update_does_not_change_the_stored_companion(isolated_client):
    headers = auth_headers()
    before = isolated_client.get("/api/luna/companion", headers=headers).json()
    assert isolated_client.put("/api/luna/companion", headers=headers, json={"shell_color": "nope"}).status_code == 422
    after = isolated_client.get("/api/luna/companion", headers=headers).json()
    assert after["shell_color"] == before["shell_color"]
    assert after["name"] == before["name"]
