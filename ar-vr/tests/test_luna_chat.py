from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import auth, config, database
from app.main import app


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'luna-chat.db'}",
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


def auth_headers(user_id: str = "luna-chat-user") -> dict[str, str]:
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def test_luna_capabilities_requires_auth(isolated_client):
    assert isolated_client.get("/api/luna/capabilities").status_code == 401


def test_luna_capabilities_match_configured_mode(isolated_client, monkeypatch):
    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "mock", raising=True)
    body = isolated_client.get("/api/luna/capabilities", headers=auth_headers())
    assert body.status_code == 200, body.text
    assert body.json() == {
        "mode": "mock",
        "provider": "fixture",
        "source": "mock-fixture",
        "intents": ["outfit-help", "gap-analysis"],
        "conversation_history": False,
        "authenticated": True,
    }


def test_mock_chat_is_explicitly_labelled_and_does_not_need_wya(isolated_client, monkeypatch):
    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "mock", raising=True)
    r = isolated_client.post(
        "/api/luna/chat",
        headers=auth_headers(),
        json={"message": "help me choose an outfit"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mode"] == "mock"
    assert body["source"] == "mock-fixture"
    assert body["intent"] == "outfit-help"
    assert body["fixture_id"] == "outfit-help"
    assert body["warnings"] == ["Mock fixture response; no live provider was contacted."]
    assert "Mock fixture:" in body["reply"]


def test_mock_chat_classifies_gap_questions(isolated_client, monkeypatch):
    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "mock", raising=True)
    r = isolated_client.post(
        "/api/luna/chat",
        headers=auth_headers(),
        json={"message": "what is missing from my wardrobe?"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["intent"] == "gap-analysis"


def test_mock_chat_can_load_a_checked_in_fixture(isolated_client, monkeypatch, tmp_path):
    fixture = tmp_path / "luna-fixture.json"
    fixture.write_text(
        json.dumps({"outfit-help": {"reply": "Fixture reply", "outfits": [{"name": "Linen shirt"}]}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "mock", raising=True)
    monkeypatch.setattr(config, "LUNA_MOCK_FIXTURE_PATH", str(fixture), raising=True)
    r = isolated_client.post(
        "/api/luna/chat",
        headers=auth_headers(),
        json={"message": "suggest something", "intent": "outfit-help"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["reply"] == "Fixture reply"
    assert body["outfits"] == [{"name": "Linen shirt"}]


def test_mock_chat_rejects_unknown_intent_and_missing_fixture(isolated_client, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "mock", raising=True)
    unsupported = isolated_client.post(
        "/api/luna/chat",
        headers=auth_headers(),
        json={"message": "hello", "intent": "fortune-telling"},
    )
    assert unsupported.status_code == 422

    fixture = tmp_path / "empty-fixture.json"
    fixture.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(config, "LUNA_MOCK_FIXTURE_PATH", str(fixture), raising=True)
    missing = isolated_client.post(
        "/api/luna/chat",
        headers=auth_headers(),
        json={"message": "hello", "intent": "gap-analysis"},
    )
    assert missing.status_code == 422


def test_live_chat_keeps_real_wya_errors_and_never_falls_back_to_mock(isolated_client, monkeypatch):
    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "live", raising=True)
    r = isolated_client.post(
        "/api/luna/chat",
        headers=auth_headers("luna-unlinked"),
        json={"message": "hello"},
    )
    assert r.status_code == 424
    assert "mock" not in r.text.lower()


def test_live_chat_response_has_explicit_source_when_provider_succeeds(isolated_client, monkeypatch):
    async def fake_wya_call(user_id, fn):
        return {"text": "Try the linen shirt", "outfits": [{"name": "Linen shirt"}]}

    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "live", raising=True)
    monkeypatch.setattr("app.main._wya_call", fake_wya_call, raising=True)
    r = isolated_client.post(
        "/api/luna/chat",
        headers=auth_headers(),
        json={"message": "suggest something", "intent": "outfit-help"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mode"] == "live"
    assert body["source"] == "wya-luna-router"
    assert body["intent"] == "outfit-help"
    assert body["reply"] == "Try the linen shirt"
    assert body["warnings"] == []
