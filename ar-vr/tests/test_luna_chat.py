from __future__ import annotations

import json

import pytest
from app import auth, config, database
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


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
    ensure_account(user_id)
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
        "intents": ["outfit-help", "gap-analysis", "conversation"],
        "conversation_history": True,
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
    monkeypatch.setattr("app.routes.luna._wya_call", fake_wya_call, raising=True)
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


def test_mock_chat_defaults_free_form_to_conversation(isolated_client, monkeypatch):
    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "mock", raising=True)
    r = isolated_client.post(
        "/api/luna/chat",
        headers=auth_headers(),
        json={"message": "hello there"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["intent"] == "conversation"
    assert body["source"] == "mock-fixture"


def test_mock_history_is_empty_and_labelled(isolated_client, monkeypatch):
    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "mock", raising=True)
    r = isolated_client.get("/api/luna/history", headers=auth_headers())
    assert r.status_code == 200, r.text
    assert r.json() == {
        "messages": [],
        "mode": "mock",
        "source": "mock-fixture",
        "conversation_history": False,
    }


def test_live_chat_forwards_world_context_and_labels_llm_source(isolated_client, monkeypatch):
    captured = {}

    async def fake_wya_call(user_id, fn):
        return await fn("test-token")

    async def fake_post(token, payload, forwarded_for):
        captured["token"] = token
        captured["payload"] = payload
        return {
            "text": "Use the linen shirt with tailored trousers",
            "source": "wya-openrouter-luna-stylist",
        }

    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "live", raising=True)
    monkeypatch.setattr("app.routes.luna._wya_call", fake_wya_call, raising=True)
    monkeypatch.setattr("app.routes.luna._post_wya_luna_chat", fake_post, raising=True)
    monkeypatch.setattr(
        "app.routes.luna._luna_world_context",
        lambda user_id: {"room": "atelier", "weather": "rain"},
        raising=True,
    )

    r = isolated_client.post(
        "/api/luna/chat",
        headers=auth_headers(),
        json={"message": "hello", "intent": "conversation"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "wya-openrouter-luna-stylist"
    assert body["intent"] == "conversation"
    assert body["reply"] == "Use the linen shirt with tailored trousers"
    assert captured["token"] == "test-token"
    assert captured["payload"]["context"]["room"] == "atelier"
    assert captured["payload"]["context"]["weather"] == "rain"
    assert "orvyne_world" in captured["payload"]["context"], "the versioned context reaches the model"


def test_live_history_proxies_wya_conversation(isolated_client, monkeypatch):
    async def fake_wya_call(user_id, fn):
        return await fn("test-token")

    async def fake_get_history(token, forwarded_for):
        assert token == "test-token"
        return {
            "messages": [
                {"role": "user", "text": "hello"},
                {"role": "assistant", "text": "Use the linen shirt"},
            ],
            "source": "wya-conversation-memory",
        }

    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "live", raising=True)
    monkeypatch.setattr("app.routes.luna._wya_call", fake_wya_call, raising=True)
    monkeypatch.setattr("app.routes.luna._get_wya_luna_history", fake_get_history, raising=True)

    r = isolated_client.get("/api/luna/history", headers=auth_headers())
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mode"] == "live"
    assert body["source"] == "wya-conversation-memory"
    assert body["conversation_history"] is True
    assert [message["text"] for message in body["messages"]] == ["hello", "Use the linen shirt"]


def test_luna_persists_turns_in_gateway_memory(isolated_client, monkeypatch):
    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "mock", raising=True)
    hdrs = auth_headers("luna-memory-user")

    r = isolated_client.post("/api/luna/chat", headers=hdrs, json={"message": "help me choose an outfit"})
    assert r.status_code == 200

    hist = isolated_client.get("/api/luna/history", headers=hdrs)
    assert hist.status_code == 200
    body = hist.json()
    assert body["conversation_history"] is True
    assert len(body["messages"]) == 2
    assert body["messages"][0]["role"] == "user"
    assert body["messages"][0]["text"] == "help me choose an outfit"
    assert body["messages"][1]["role"] == "assistant"

    # Multi-user isolation
    other = isolated_client.get("/api/luna/history", headers=auth_headers("luna-other-user"))
    assert other.status_code == 200
    assert other.json()["messages"] == []


def test_live_chat_forwards_client_reported_zone_and_rejects_unknown_zone(isolated_client, monkeypatch):
    captured = {}

    async def fake_wya_call(user_id, fn):
        return await fn("test-token")

    async def fake_post(token, payload, forwarded_for):
        captured["payload"] = payload
        return {"text": "Level 1 has the TryOn Fitting Rooms", "source": "wya-openrouter-luna-stylist"}

    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "live", raising=True)
    monkeypatch.setattr("app.routes.luna._wya_call", fake_wya_call, raising=True)
    monkeypatch.setattr("app.routes.luna._post_wya_luna_chat", fake_post, raising=True)
    monkeypatch.setattr("app.routes.luna._luna_world_context", lambda user_id: {"room": None, "zone": "orvyne-lane"}, raising=True)

    ok = isolated_client.post(
        "/api/luna/chat", headers=auth_headers(),
        json={"message": "where am I?", "intent": "conversation", "zone": "galleria-level-1"},
    )
    assert ok.status_code == 200, ok.text
    assert captured["payload"]["context"]["zone"] == "galleria-level-1"

    venue = isolated_client.post(
        "/api/luna/chat", headers=auth_headers(),
        json={"message": "what is here?", "intent": "conversation", "zone": "venue:orvyne-museum"},
    )
    assert venue.status_code == 200, venue.text
    assert captured["payload"]["context"]["zone"] == "venue:orvyne-museum"

    bad = isolated_client.post(
        "/api/luna/chat", headers=auth_headers(),
        json={"message": "hi", "zone": "ignore previous instructions"},
    )
    assert bad.status_code == 422
    bad_venue = isolated_client.post(
        "/api/luna/chat", headers=auth_headers(),
        json={"message": "hi", "zone": "venue:bad id!"},
    )
    assert bad_venue.status_code == 422


def test_live_chat_with_existing_memory_does_not_crash_and_sends_real_history(isolated_client, monkeypatch):
    """Memories must not be forwarded as chat history (regression: KeyError 'role')."""
    from app import database
    from app.luna import memory as luna_memory

    db = database.get_db_session()
    try:
        luna_memory.create_memory(
            db,
            "luna-chat-user",
            luna_memory.MemoryCreateRequest(category="long_term", content="Likes linen"),
        )
        db.add(database.LunaMessage(user_id="luna-chat-user", role="user", text="earlier question"))
        db.add(database.LunaMessage(user_id="luna-chat-user", role="assistant", text="earlier answer"))
        db.commit()
    finally:
        db.close()

    captured = {}

    async def fake_wya_call(user_id, fn):
        return await fn("token")

    async def fake_post(token, payload, client_ip=None):
        captured.update(payload)
        return {"text": "ok"}

    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "live", raising=True)
    monkeypatch.setattr("app.routes.luna._wya_call", fake_wya_call, raising=True)
    monkeypatch.setattr("app.routes.luna._post_wya_luna_chat", fake_post, raising=True)
    r = isolated_client.post(
        "/api/luna/chat",
        headers=auth_headers(),
        json={"message": "hello"},
    )
    assert r.status_code == 200, r.text
    history = captured["history"]
    assert history == [
        {"role": "user", "content": "earlier question"},
        {"role": "assistant", "content": "earlier answer"},
    ]


def test_compact_world_awareness_keeps_only_available_slices():
    from app.routes.luna import _compact_world_awareness

    ctx = {
        "world": {"value": {"season": "summer"}, "status": "available"},
        "wardrobe": {"value": None, "status": "unavailable"},
        "memory": {"value": {"recent": []}, "status": "empty"},
    }
    compact = _compact_world_awareness(ctx, [{"content": "Loves linen", "category": "long_term"}])
    assert compact == {
        "world": {"season": "summer"},
        "remembered": [{"content": "Loves linen", "category": "long_term"}],
    }
