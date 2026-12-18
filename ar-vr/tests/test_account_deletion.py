from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from unittest.mock import AsyncMock

from app import account_deletion, auth, database
from app.main import app
from auth_support import ensure_account


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'account-deletion.db'}",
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


def _seed_user_data(user_id: str) -> None:
    db = database.get_db_session()
    try:
        db.add(database.UserProfile(user_id=user_id, display_name="Tester"))
        db.add(database.AvatarProfiles(user_id=user_id, display_name="Tester"))
        db.add(database.LunaMemory(memory_id=uuid.uuid4().hex, user_id=user_id, category="long_term", content="likes linen"))
        db.commit()
    finally:
        db.close()


def test_deletion_requires_explicit_confirmation(isolated_client):
    user_id = "alice"
    ensure_account(user_id)
    _seed_user_data(user_id)
    token = auth.create_access_token(user_id)

    for body in ({"confirm": ""}, {"confirm": "yes"}, {"confirm": "delete me"}):
        response = isolated_client.request(
            "DELETE", "/api/auth/account", headers=_auth(token), json=body
        )
        assert response.status_code == 400
        assert "DELETE" in response.json()["detail"]

    db = database.get_db_session()
    try:
        assert db.query(database.Account).filter_by(id=user_id).first() is not None
        assert db.query(database.UserProfile).filter_by(user_id=user_id).first() is not None
    finally:
        db.close()


def test_deletion_requires_authentication(isolated_client):
    response = isolated_client.request(
        "DELETE", "/api/auth/account", json={"confirm": "DELETE"}
    )
    assert response.status_code == 401


def test_deletion_removes_account_and_only_that_users_data(isolated_client, monkeypatch):
    alice, bob = "alice", "bob"
    ensure_account(alice)
    ensure_account(bob)
    _seed_user_data(alice)
    _seed_user_data(bob)

    db = database.get_db_session()
    try:
        db.add(database.Friendship(user_a_id=alice, user_b_id=bob))
        db.add(database.MallWallets(user_id=alice, credits=500))
        db.add(database.MallWallets(user_id=bob, credits=700))
        db.add(database.LunaMemory(memory_id=uuid.uuid4().hex, user_id=alice, category="short_term", content="hello"))
        db.commit()
    finally:
        db.close()

    calls = []
    real_delete = account_deletion.avatar_store.delete_all_for_user

    def spy(db_session, user_id, **kwargs):
        calls.append(user_id)
        return real_delete(db_session, user_id, **kwargs)

    monkeypatch.setattr(account_deletion.avatar_store, "delete_all_for_user", spy)

    response = isolated_client.request(
        "DELETE",
        "/api/auth/account",
        headers=_auth(auth.create_access_token(alice)),
        json={"confirm": "DELETE"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["deleted"] is True
    assert payload["tables_cleared"] >= 3
    assert calls == [alice]

    # The deleted user's token is rejected immediately.
    assert isolated_client.get("/api/auth/me", headers=_auth(auth.create_access_token(alice))).status_code == 401

    db = database.get_db_session()
    try:
        assert db.query(database.Account).filter_by(id=alice).first() is None
        assert db.query(database.UserProfile).filter_by(user_id=alice).first() is None
        assert db.query(database.AvatarProfiles).filter_by(user_id=alice).first() is None
        assert db.query(database.MallWallets).filter_by(user_id=alice).first() is None
        assert db.query(database.LunaMemory).filter_by(user_id=alice).count() == 0
        assert db.query(database.Friendship).filter_by(user_a_id=alice).count() == 0

        # Everything belonging to the other user is untouched.
        assert db.query(database.Account).filter_by(id=bob).first() is not None
        assert db.query(database.UserProfile).filter_by(user_id=bob).first() is not None
        assert db.query(database.AvatarProfiles).filter_by(user_id=bob).first() is not None
        wallet = db.query(database.MallWallets).filter_by(user_id=bob).first()
        assert wallet is not None and wallet.credits == 700
        assert db.query(database.LunaMemory).filter_by(user_id=bob).count() == 1
    finally:
        db.close()
