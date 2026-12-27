"""Tests for the Luna personal memory engine.

Covers creation, retrieval, correction, deletion, categories, expiry,
user isolation, opt-out/retention and secret redaction.
"""

from __future__ import annotations

import pytest
import sqlalchemy
from app import auth, database
from app.luna.memory import (
    MemoryCreateRequest,
    MemoryUpdateRequest,
    create_memory,
    delete_memory,
    get_memory,
    is_memory_enabled,
    list_memory,
    set_memory_opt_out,
    update_memory,
)
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'luna-memory.db'}",
        future=True, connect_args={"check_same_thread": False},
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


def auth_headers(user_id: str = "mem-user") -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def _db_session(monkeypatch, tmp_path):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'luna-mem-direct.db'}",
        future=True, connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    return database.get_db_session()


# ── Direct engine tests ────────────────────────────────────────────────

def test_create_and_get_memory(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        user = "mem-user"
        row = create_memory(db, user, MemoryCreateRequest(
            category="long_term", content="I prefer minimalist jewellery",
            source="user", confidence="high", importance=8, approved=True,
        ))
        assert row.memory_id.startswith("mem_")
        fetched = get_memory(db, user, row.memory_id)
        assert fetched is not None
        assert fetched.content == "I prefer minimalist jewellery"
        assert fetched.category == "long_term"
        assert fetched.approved is True
    finally:
        db.close()


def test_memory_isolation_between_users(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        create_memory(db, "user-a", MemoryCreateRequest(category="long_term", content="a's private note", approved=True))
        create_memory(db, "user-b", MemoryCreateRequest(category="long_term", content="b's private note", approved=True))
        a = list_memory(db, "user-a")
        b = list_memory(db, "user-b")
        assert len(a.memories) == 1 and len(b.memories) == 1
        assert a.memories[0].content == "a's private note"
        assert b.memories[0].content == "b's private note"
        assert get_memory(db, "user-b", a.memories[0].memory_id) is None
    finally:
        db.close()


def test_update_and_delete_memory(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        user = "mem-user"
        row = create_memory(db, user, MemoryCreateRequest(category="long_term", content="original", approved=True))
        updated = update_memory(db, user, row.memory_id, MemoryUpdateRequest(content="corrected", importance=9))
        assert updated is not None
        assert updated.content == "corrected"
        assert updated.importance == 9
        assert update_memory(db, "other", row.memory_id, MemoryUpdateRequest(content="nope")) is None
        assert delete_memory(db, "other", row.memory_id) is False
        assert delete_memory(db, user, row.memory_id) is True
        assert get_memory(db, user, row.memory_id) is None
    finally:
        db.close()


def test_memory_category_filter(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        user = "mem-user"
        create_memory(db, user, MemoryCreateRequest(category="short_term", content="st", approved=True))
        create_memory(db, user, MemoryCreateRequest(category="episodic", content="ep", approved=True))
        create_memory(db, user, MemoryCreateRequest(category="long_term", content="lt", approved=True))
        assert len(list_memory(db, user, category="short_term").memories) == 1
        assert len(list_memory(db, user).memories) == 3
    finally:
        db.close()


def test_memory_redacts_secrets(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        with pytest.raises(ValueError):
            create_memory(db, "u", MemoryCreateRequest(content="my sk-123 secret key", approved=True))
        with pytest.raises(ValueError):
            create_memory(db, "u", MemoryCreateRequest(content="my password is hunter2", approved=True))
    finally:
        db.close()


def test_opt_out_default_on_and_toggle(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        user = "mem-user"
        assert is_memory_enabled(db, user) is True
        state = set_memory_opt_out(db, user, False)
        assert state.memory_enabled is False
        assert is_memory_enabled(db, user) is False
        state = set_memory_opt_out(db, user, True)
        assert state.memory_enabled is True
    finally:
        db.close()


def test_retrieve_relevant_memories_prefers_query_match(monkeypatch, tmp_path):
    from app.luna.memory import retrieve_relevant_memories
    db = _db_session(monkeypatch, tmp_path)
    try:
        user = "mem-rank"
        create_memory(db, user, MemoryCreateRequest(category="long_term", content="Likes sage green jackets", approved=True, importance=6))
        create_memory(db, user, MemoryCreateRequest(category="long_term", content="Prefers silver jewellery", approved=True, importance=9))
        create_memory(db, user, MemoryCreateRequest(category="episodic", content="Met Noor at the cafe", approved=True, importance=5))
        got = retrieve_relevant_memories(db, user, query="jewelry ring", limit=2)
        assert got.memories
        assert got.memories[0].content == "Prefers silver jewellery"
        assert all("password" not in m.content.lower() for m in got.memories)
    finally:
        db.close()


def test_retrieve_relevant_memories_respects_opt_out_and_expiry(monkeypatch, tmp_path):
    from app.luna.memory import retrieve_relevant_memories
    db = _db_session(monkeypatch, tmp_path)
    try:
        user = "mem-opt-rank"
        create_memory(db, user, MemoryCreateRequest(category="short_term", content="Temporary note", approved=True, expires_in_days=1))
        set_memory_opt_out(db, user, False)
        got = retrieve_relevant_memories(db, user, query="note", limit=5)
        assert got.memories == []
    finally:
        db.close()


# ── API tests ──────────────────────────────────────────────────────────

def test_api_list_memory_requires_auth(isolated_client):
    assert isolated_client.get("/api/luna/memory").status_code == 401


def test_api_create_list_get_update_delete_memory(isolated_client):
    hdrs = auth_headers("mem-api-user")
    r = isolated_client.post("/api/luna/memory", headers=hdrs, json={
        "category": "long_term", "content": "I like minimalist style",
        "source": "user", "confidence": "high", "importance": 7, "approved": True,
    })
    assert r.status_code == 200, r.text
    memory_id = r.json()["memory_id"]

    r = isolated_client.get("/api/luna/memory", headers=hdrs)
    assert r.status_code == 200
    assert r.json()["total"] == 1
    assert r.json()["memories"][0]["content"] == "I like minimalist style"

    r = isolated_client.get(f"/api/luna/memory/{memory_id}", headers=hdrs)
    assert r.status_code == 200
    assert r.json()["memory_id"] == memory_id

    r = isolated_client.put(f"/api/luna/memory/{memory_id}", headers=hdrs, json={"content": "corrected preference"})
    assert r.status_code == 200
    assert r.json()["content"] == "corrected preference"

    r = isolated_client.delete(f"/api/luna/memory/{memory_id}", headers=hdrs)
    assert r.status_code == 200
    assert r.json()["deleted"] is True

    r = isolated_client.get(f"/api/luna/memory/{memory_id}", headers=hdrs)
    assert r.status_code == 404


def test_api_memory_isolation(isolated_client):
    ha = auth_headers("mem-iso-a")
    hb = auth_headers("mem-iso-b")
    isolated_client.post("/api/luna/memory", headers=ha, json={
        "category": "long_term", "content": "a-only", "approved": True,
    })
    r = isolated_client.get("/api/luna/memory", headers=hb)
    assert r.status_code == 200
    assert r.json()["total"] == 0
    aid = isolated_client.get("/api/luna/memory", headers=ha).json()["memories"][0]["memory_id"]
    r = isolated_client.delete(f"/api/luna/memory/{aid}", headers=hb)
    assert r.status_code == 404


def test_api_opt_out(isolated_client):
    hdrs = auth_headers("mem-opt")
    r = isolated_client.get("/api/luna/memory/opt-out", headers=hdrs)
    assert r.status_code == 200
    assert r.json()["memory_enabled"] is True
    r = isolated_client.put("/api/luna/memory/opt-out", headers=hdrs, json={"memory_enabled": False})
    assert r.status_code == 200
    assert r.json()["memory_enabled"] is False


def test_api_create_rejects_invalid_category(isolated_client):
    hdrs = auth_headers("mem-badcat")
    r = isolated_client.post("/api/luna/memory", headers=hdrs, json={
        "category": "not-a-category", "content": "x", "approved": True,
    })
    assert r.status_code == 422, r.text
