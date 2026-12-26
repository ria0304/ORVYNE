"""Account recovery: single-use expiring tokens, honest delivery, session revocation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlparse

import pytest
import sqlalchemy
from app import auth, config, database
from app.main import app
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'recovery.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(auth, "link_wya", AsyncMock(return_value="unavailable"), raising=True)
    monkeypatch.setattr(auth, "link_tryon", AsyncMock(return_value="unavailable"), raising=True)
    monkeypatch.setattr(config, "SMTP_HOST", "smtp.example.invalid", raising=True)
    monkeypatch.setattr(config, "SMTP_FROM", "no-reply@example.invalid", raising=True)
    monkeypatch.setattr(config, "ORVYNE_PUBLIC_URL", "http://127.0.0.1:5173", raising=True)
    database.init_db()
    client = TestClient(app)
    yield client, monkeypatch
    client.close()
    engine.dispose()


def _register(client: TestClient, email: str, password: str) -> dict:
    res = client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "full_name": "Recovery User"},
    )
    assert res.status_code == 201, res.text
    return res.json()


def _capture_email(monkeypatch) -> list[dict]:
    sent: list[dict] = []

    def fake(to_email: str, link: str) -> None:
        token = parse_qs(urlparse(link).query).get("recovery_token", [""])[0]
        sent.append({"to": to_email, "link": link, "token": token})

    monkeypatch.setattr(auth, "_deliver_recovery_email", fake, raising=True)
    return sent


def _confirm(client: TestClient, token: str, new_password: str):
    return client.post(
        "/api/auth/recover/confirm",
        json={"token": token, "new_password": new_password},
    )


def test_full_recovery_flow_revokes_sessions_and_changes_password(isolated_client):
    client, monkeypatch = isolated_client
    sent = _capture_email(monkeypatch)
    email, old_password, new_password = "recover-full@example.com", "old-password-1", "new-password-2"
    registered = _register(client, email, old_password)
    old_token = registered["access_token"]
    user_id = registered["user"]["id"]
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {old_token}"}).status_code == 200

    # 1. Request a recovery link; unknown callers get the same generic answer.
    res = client.post("/api/auth/recover/request", json={"email": email})
    assert res.status_code == 202, res.text
    assert res.json()["message"].startswith("If that email is registered")
    assert len(sent) == 1 and sent[0]["to"] == email and sent[0]["token"]

    # Only a hash of the token is stored in the database.
    db = database.SessionLocal()
    try:
        rows = db.query(database.PasswordResetToken).filter_by(account_id=user_id).all()
        assert len(rows) == 1
        assert rows[0].token_hash != sent[0]["token"]
    finally:
        db.close()

    # 2. Bad tokens and weak passwords are rejected; sessions stay valid until success.
    assert _confirm(client, "x" * 40, new_password).status_code == 422
    assert _confirm(client, sent[0]["token"], "short").status_code == 422
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {old_token}"}).status_code == 200

    # 3. Confirm: password changes, every session is revoked, token is consumed.
    confirmed = _confirm(client, sent[0]["token"], new_password)
    assert confirmed.status_code == 200, confirmed.text
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {old_token}"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": email, "password": old_password}).status_code == 401
    login = client.post("/api/auth/login", json={"email": email, "password": new_password})
    assert login.status_code == 200, login.text
    assert client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {login.json()['access_token']}"},
    ).status_code == 200

    # 4. The same link cannot be used again.
    assert _confirm(client, sent[0]["token"], "another-password-3").status_code == 422
    assert client.post("/api/auth/login", json={"email": email, "password": new_password}).status_code == 200


def test_unknown_and_disabled_accounts_get_the_same_generic_answer(isolated_client):
    client, monkeypatch = isolated_client
    sent = _capture_email(monkeypatch)
    unknown = client.post("/api/auth/recover/request", json={"email": "nobody@example.com"})
    assert unknown.status_code == 202
    assert unknown.json()["message"].startswith("If that email is registered")
    assert sent == []

    _register(client, "disabled@example.com", "old-password-1")
    db = database.SessionLocal()
    try:
        acct = db.query(database.Account).filter_by(email="disabled@example.com").one()
        acct.is_active = False
        db.commit()
    finally:
        db.close()
    disabled = client.post("/api/auth/recover/request", json={"email": "disabled@example.com"})
    assert disabled.status_code == 202
    assert sent == []
    # Invalid email syntax is still validated.
    assert client.post("/api/auth/recover/request", json={"email": "not-an-email"}).status_code == 422


def test_delivery_failure_and_missing_configuration_are_reported_honestly(isolated_client):
    client, monkeypatch = isolated_client
    email = "recover-fail@example.com"
    _register(client, email, "old-password-1")

    # Provider down: 503, and no usable token is left behind.
    def fail(*_args, **_kwargs):
        raise RuntimeError("smtp unavailable")

    monkeypatch.setattr(auth, "_deliver_recovery_email", fail, raising=True)
    failed = client.post("/api/auth/recover/request", json={"email": email})
    assert failed.status_code == 503
    db = database.SessionLocal()
    try:
        assert db.query(database.PasswordResetToken).count() == 0
    finally:
        db.close()

    # Not configured: recovery is unavailable, not faked.
    monkeypatch.setattr(config, "SMTP_HOST", "", raising=True)
    sent = _capture_email(monkeypatch)
    missing = client.post("/api/auth/recover/request", json={"email": email})
    assert missing.status_code == 503
    assert "not configured" in missing.json()["detail"].lower()
    assert sent == []


def test_expired_and_superseded_tokens_are_rejected(isolated_client):
    client, monkeypatch = isolated_client
    sent = _capture_email(monkeypatch)
    email = "recover-expire@example.com"
    _register(client, email, "old-password-1")

    assert client.post("/api/auth/recover/request", json={"email": email}).status_code == 202
    first_token = sent[-1]["token"]
    # A second request invalidates the first link.
    assert client.post("/api/auth/recover/request", json={"email": email}).status_code == 202
    second_token = sent[-1]["token"]
    assert _confirm(client, first_token, "new-password-2").status_code == 422

    # Expired tokens cannot be used.
    db = database.SessionLocal()
    try:
        row = db.query(database.PasswordResetToken).first()
        row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    finally:
        db.close()
    assert _confirm(client, second_token, "new-password-2").status_code == 422
    assert client.post("/api/auth/login", json={"email": email, "password": "old-password-1"}).status_code == 200
