"""Account security: per-account sign-in lockout and signed-in password change."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
import sqlalchemy
from app import auth, database
from app.main import app
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'security.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(auth, "link_wya", AsyncMock(return_value="unavailable"), raising=True)
    monkeypatch.setattr(auth, "link_tryon", AsyncMock(return_value="unavailable"), raising=True)
    database.init_db()
    client = TestClient(app)
    yield client
    client.close()
    engine.dispose()


def _register(client: TestClient, email: str, password: str) -> dict:
    res = client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "full_name": "Security User"},
    )
    assert res.status_code == 201, res.text
    return res.json()


def _login(client: TestClient, email: str, password: str):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_repeated_failures_lock_one_account_without_affecting_others(isolated_client):
    client = isolated_client
    email, password = "lock-target@example.com", "correct-password-1"
    _register(client, email, password)
    _register(client, "lock-other@example.com", "other-password-2")

    # Four failures do not lock; a good sign-in clears the count.
    for _ in range(4):
        assert _login(client, email, "wrong-password").status_code == 401
    assert _login(client, email, password).status_code == 200

    # Five fresh failures lock the account.
    for attempt in range(5):
        res = _login(client, email, "wrong-password")
        assert res.status_code == 401, f"attempt {attempt + 1}: {res.text}"

    # Even the correct password is refused while locked, with Retry-After.
    locked = _login(client, email, password)
    assert locked.status_code == 429, locked.text
    assert int(locked.headers["Retry-After"]) >= 1
    assert "Too many failed sign-in attempts" in locked.json()["detail"]

    # Another account is unaffected.
    assert _login(client, "lock-other@example.com", "other-password-2").status_code == 200

    # After the lockout expires the real password works again.
    db = database.SessionLocal()
    try:
        acct = db.query(database.Account).filter_by(email=email).first()
        acct.locked_until = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    finally:
        db.close()
    assert _login(client, email, password).status_code == 200


def test_signed_in_password_change_keeps_current_session_and_revokes_others(isolated_client):
    client = isolated_client
    email, old_password, new_password = "change-pw@example.com", "old-password-1", "new-password-2"
    first = _register(client, email, old_password)
    first_token = first["access_token"]
    second = _login(client, email, old_password)
    assert second.status_code == 200, second.text
    second_token = second.json()["access_token"]
    user_id = first["user"]["id"]

    # Both sessions work before the change.
    assert client.get("/api/auth/me", headers=_bearer(first_token)).status_code == 200
    assert client.get("/api/auth/me", headers=_bearer(second_token)).status_code == 200

    # Current password must be correct; the new password must be strong and new.
    wrong = client.post(
        "/api/auth/password", headers=_bearer(second_token),
        json={"current_password": "not-my-password", "new_password": new_password},
    )
    assert wrong.status_code == 401
    short = client.post(
        "/api/auth/password", headers=_bearer(second_token),
        json={"current_password": old_password, "new_password": "short"},
    )
    assert short.status_code == 422
    same = client.post(
        "/api/auth/password", headers=_bearer(second_token),
        json={"current_password": old_password, "new_password": old_password},
    )
    assert same.status_code == 422

    # Add an unused recovery token: changing the password must clear it.
    db = database.SessionLocal()
    try:
        db.add(database.PasswordResetToken(
            account_id=user_id,
            token_hash="a" * 64,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
        ))
        db.commit()
    finally:
        db.close()

    changed = client.post(
        "/api/auth/password", headers=_bearer(second_token),
        json={"current_password": old_password, "new_password": new_password},
    )
    assert changed.status_code == 200, changed.text
    body = changed.json()
    assert body["success"] is True
    assert body["current_session_kept"] is True
    assert body["revoked_other_sessions"] == 1

    # The asking device stays signed in; the other device is signed out.
    assert client.get("/api/auth/me", headers=_bearer(second_token)).status_code == 200
    assert client.get("/api/auth/me", headers=_bearer(first_token)).status_code == 401

    # Only the new password signs in now.
    assert _login(client, email, old_password).status_code == 401
    assert _login(client, email, new_password).status_code == 200

    db = database.SessionLocal()
    try:
        assert db.query(database.PasswordResetToken).filter_by(account_id=user_id).count() == 0
        audits = db.query(database.AuditLog).filter_by(
            event_type="account_password_changed", user_id=user_id,
        ).all()
        assert len(audits) == 1
        assert audits[0].outcome == "success"
    finally:
        db.close()


def test_single_session_password_change_keeps_that_session(isolated_client):
    client = isolated_client
    registered = _register(client, "solo-session@example.com", "old-password-1")
    token = registered["access_token"]
    changed = client.post(
        "/api/auth/password", headers=_bearer(token),
        json={"current_password": "old-password-1", "new_password": "new-password-2"},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["revoked_other_sessions"] == 0
    assert changed.json()["current_session_kept"] is True
    assert client.get("/api/auth/me", headers=_bearer(token)).status_code == 200


def test_password_change_requires_authentication(isolated_client):
    res = isolated_client.post(
        "/api/auth/password",
        json={"current_password": "whatever", "new_password": "new-password-2"},
    )
    assert res.status_code == 401


def test_session_list_marks_current_and_revokes_another_device(isolated_client):
    client = isolated_client
    email, password = "devices@example.com", "device-password-1"
    first = _register(client, email, password)
    first_token = first["access_token"]
    second = _login(client, email, password)
    assert second.status_code == 200, second.text
    second_token = second.json()["access_token"]

    listed = client.get("/api/auth/sessions", headers=_bearer(first_token))
    assert listed.status_code == 200, listed.text
    sessions = listed.json()["sessions"]
    assert len(sessions) == 2
    current = [s for s in sessions if s["current"]]
    others = [s for s in sessions if not s["current"]]
    assert len(current) == 1 and len(others) == 1
    assert current[0]["status"] == "active"
    assert current[0]["device_info"] is not None
    # No token material leaks through the listing.
    assert all("token" not in key for s in sessions for key in s)

    # The current device signs the other session out by id.
    revoked = client.post(
        "/api/auth/sessions/revoke",
        headers=_bearer(first_token),
        json={"session_id": others[0]["session_id"]},
    )
    assert revoked.status_code == 200, revoked.text
    assert client.get("/api/auth/me", headers=_bearer(second_token)).status_code == 401
    assert client.get("/api/auth/me", headers=_bearer(first_token)).status_code == 200

    # Another user's session cannot be revoked.
    stranger = _register(client, "device-stranger@example.com", "stranger-password-1")
    cross = client.post(
        "/api/auth/sessions/revoke",
        headers=_bearer(stranger["access_token"]),
        json={"session_id": current[0]["session_id"]},
    )
    assert cross.status_code == 403

    after = client.get("/api/auth/sessions", headers=_bearer(first_token)).json()["sessions"]
    assert any(s["session_id"] == others[0]["session_id"] and s["status"] == "revoked" for s in after)
