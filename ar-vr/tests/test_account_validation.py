from __future__ import annotations

import time
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from unittest.mock import AsyncMock

from app import auth, config, database
from app.main import app
from auth_support import ensure_account


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'account-validation.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(auth, "link_wya", AsyncMock(return_value="linked"), raising=True)
    monkeypatch.setattr(auth, "link_tryon", AsyncMock(return_value="linked"), raising=True)
    database.init_db()
    client = TestClient(app)
    yield client
    client.close()
    engine.dispose()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_valid_account_token_is_accepted(isolated_client):
    user_id = "active-user"
    ensure_account(user_id)
    response = isolated_client.get("/api/auth/me", headers=_auth(auth.create_access_token(user_id)))
    assert response.status_code == 200
    assert response.json()["user"]["id"] == user_id


def test_deleted_account_token_is_rejected(isolated_client):
    user_id = "deleted-user"
    ensure_account(user_id)
    token = auth.create_access_token(user_id)
    db = database.get_db_session()
    try:
        db.query(database.Account).filter_by(id=user_id).delete()
        db.commit()
    finally:
        db.close()

    response = isolated_client.get("/api/auth/me", headers=_auth(token))
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or missing credentials"


def test_disabled_account_token_is_rejected(isolated_client):
    user_id = "disabled-user"
    ensure_account(user_id)
    token = auth.create_access_token(user_id)
    db = database.get_db_session()
    try:
        acct = db.query(database.Account).filter_by(id=user_id).first()
        acct.is_active = False
        db.commit()
    finally:
        db.close()

    assert isolated_client.get("/api/auth/me", headers=_auth(token)).status_code == 401


@pytest.mark.parametrize("claim,value", [
    ("iss", "attacker"),
    ("aud", "attacker"),
])
def test_wrong_token_claims_are_rejected(isolated_client, claim, value):
    user_id = f"claim-user-{claim}"
    ensure_account(user_id)
    now = int(time.time())
    payload = {
        "sub": user_id,
        "iat": now,
        "exp": now + 3600,
        "iss": auth.TOKEN_ISSUER,
        "aud": auth.TOKEN_AUDIENCE,
        "tv": 0,
        claim: value,
    }
    token = jwt.encode(payload, config.INTEGRATION_JWT_SECRET, algorithm="HS256")
    assert isolated_client.get("/api/auth/me", headers=_auth(token)).status_code == 401


def test_logout_revokes_existing_tokens(isolated_client):
    user_id = uuid.uuid4().hex
    response = isolated_client.post("/api/auth/register", json={
        "email": f"{user_id}@example.com",
        "password": "StrongPass123!",
        "full_name": "Logout User",
    })
    assert response.status_code == 201
    token = response.json()["access_token"]
    assert isolated_client.get("/api/auth/me", headers=_auth(token)).status_code == 200

    logout = isolated_client.post("/api/auth/logout", headers=_auth(token))
    assert logout.status_code == 200
    assert isolated_client.get("/api/auth/me", headers=_auth(token)).status_code == 401


def test_login_after_logout_issues_current_version_token(isolated_client):
    user_id = uuid.uuid4().hex
    email = f"{user_id}@example.com"
    created = isolated_client.post("/api/auth/register", json={
        "email": email,
        "password": "StrongPass123!",
        "full_name": "Rotate User",
    })
    assert created.status_code == 201
    old_token = created.json()["access_token"]
    assert isolated_client.post("/api/auth/logout", headers=_auth(old_token)).status_code == 200

    logged_in = isolated_client.post("/api/auth/login", json={"email": email, "password": "StrongPass123!"})
    assert logged_in.status_code == 200
    new_token = logged_in.json()["access_token"]
    assert isolated_client.get("/api/auth/me", headers=_auth(new_token)).status_code == 200
