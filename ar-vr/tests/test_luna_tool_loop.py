"""Provider tool-calling loop + grounded tool results for Luna chat."""

from __future__ import annotations

from app import auth, config, database
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def _client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'luna-tools.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    client = TestClient(app)
    return client, engine


def _headers(user_id: str = "luna-tool-user") -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def _live(monkeypatch):
    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "live", raising=True)

    async def fake_wya_call(user_id, fn):
        return await fn("test-token")

    monkeypatch.setattr("app.routes.luna._wya_call", fake_wya_call, raising=True)


def test_provider_tool_call_executes_and_feeds_result_back(tmp_path, monkeypatch):
    client, engine = _client(tmp_path, monkeypatch)
    try:
        _live(monkeypatch)
        payloads: list[dict] = []

        async def fake_post(token, payload, forwarded_for):
            payloads.append(payload)
            if len(payloads) == 1:
                return {
                    "tool_calls": [
                        {"function": {"name": "get_inventory", "arguments": "{}"}},
                    ],
                }
            return {"text": "According to the latest world state, that is your current location."}

        monkeypatch.setattr("app.routes.luna._post_wya_luna_chat", fake_post, raising=True)
        r = client.post("/api/luna/chat", headers=_headers(), json={"message": "hello"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert len(payloads) == 2, "provider must be called again with tool results"
        results = payloads[1]["context"]["tool_results"]
        assert results and results[0]["tool"] == "get_inventory"
        assert results[0]["ok"] is True
        assert "data" in results[0]
        assert body["reply"] == "According to the latest world state, that is your current location."
        assert body["tool_calls"][0]["tool"] == "get_inventory"
    finally:
        client.close()
        engine.dispose()


def test_provider_consequential_tool_stages_confirmation_not_side_effect(tmp_path, monkeypatch):
    client, engine = _client(tmp_path, monkeypatch)
    try:
        _live(monkeypatch)
        hdrs = _headers("luna-tool-confirm")
        payloads: list[dict] = []

        async def fake_post(token, payload, forwarded_for):
            payloads.append(payload)
            if len(payloads) == 1:
                return {
                    "tool_call": {
                        "name": "set_memory",
                        "arguments": {"content": "I love linen in summer"},
                    },
                }
            return {"text": "I can remember that if you confirm."}

        monkeypatch.setattr("app.routes.luna._post_wya_luna_chat", fake_post, raising=True)
        r = client.post("/api/luna/chat", headers=hdrs, json={"message": "remember I love linen"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["tool_action"]["tool"] == "set_memory"
        assert body["tool_action"]["confirmation_required"] is True
        assert body["tool_action"]["confirmation_token"]
        assert "confirmation_prompt" in body["tool_action"]
        assert body["tool_calls"][0]["confirmation_required"] is True
        # The staged result was already grounded in the provider payload and
        # no second provider call is made while awaiting user confirmation.
        assert len(payloads) == 1
        grounded = payloads[0]["context"]["tool_results"]
        assert len(grounded) == 1
        assert grounded[0]["tool"] == "set_memory"
        assert grounded[0]["confirmation_required"] is True
        assert body["reply"].endswith("Save this to Luna's memory?")
        # Nothing persisted until confirmation.
        hist = client.get("/api/luna/memory", headers=hdrs)
        if hist.status_code == 200:
            memories = hist.json().get("memories") or []
            assert all("linen" not in str(m.get("content", "")) for m in memories)
    finally:
        client.close()
        engine.dispose()


def test_provider_unknown_tool_is_reported_not_executed(tmp_path, monkeypatch):
    client, engine = _client(tmp_path, monkeypatch)
    try:
        _live(monkeypatch)
        payloads: list[dict] = []

        async def fake_post(token, payload, forwarded_for):
            payloads.append(payload)
            if len(payloads) == 1:
                return {"tool_calls": [{"name": "drop_database", "arguments": {}}]}
            return {"text": "That tool does not exist."}

        monkeypatch.setattr("app.routes.luna._post_wya_luna_chat", fake_post, raising=True)
        r = client.post("/api/luna/chat", headers=_headers("luna-tool-unknown"), json={"message": "hello"})
        assert r.status_code == 200, r.text
        body = r.json()
        result = payloads[1]["context"]["tool_results"][0]
        assert result["tool"] == "drop_database"
        assert result["ok"] is False
        assert "Unknown Luna tool" in result["error"]
        assert body["tool_calls"][0]["ok"] is False
    finally:
        client.close()
        engine.dispose()


def test_deterministic_chat_action_result_grounds_provider_payload(tmp_path, monkeypatch):
    client, engine = _client(tmp_path, monkeypatch)
    try:
        _live(monkeypatch)
        payloads: list[dict] = []

        async def fake_post(token, payload, forwarded_for):
            payloads.append(payload)
            return {"text": "You are in Orvyne Lane."}

        monkeypatch.setattr("app.routes.luna._post_wya_luna_chat", fake_post, raising=True)
        r = client.post("/api/luna/chat", headers=_headers("luna-tool-ground"), json={"message": "what is in my inventory?"})
        assert r.status_code == 200, r.text
        ctx = payloads[0]["context"]
        assert ctx["tool_result"]["tool"] == "get_inventory"
        assert ctx["tool_results"][0]["tool"] == "get_inventory"
        assert r.json()["reply"] == "You are in Orvyne Lane."
    finally:
        client.close()
        engine.dispose()
