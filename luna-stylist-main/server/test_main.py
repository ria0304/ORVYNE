import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import main


client = TestClient(main.app)


def _wya_stub(calls, responses=None, rejected_tokens=()):
    responses = responses or {}

    async def fake_call_wya(method, path, token, **kwargs):
        calls.append((method, path, token, kwargs))
        if path == "/user/profile":
            if token in rejected_tokens:
                raise HTTPException(status_code=401, detail="WYA credentials were rejected")
            return {"user_id": "user-1"}
        value = responses.get(path, {})
        return value() if callable(value) else value

    return fake_call_wya


def test_chat_rejects_missing_token_before_provider_use(monkeypatch):
    called = False

    async def fake_llm(message, items, **kwargs):
        nonlocal called
        called = True
        return "should not run"

    monkeypatch.setattr(main, "get_llm_reply", fake_llm)
    response = client.post("/chat", json={"message": "hello", "token": ""})

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or missing credentials"}
    assert called is False


def test_chat_rejects_forged_token_before_instant_reply(monkeypatch):
    calls = []
    instant_called = False

    def fake_instant(message):
        nonlocal instant_called
        instant_called = True
        return "instant reply"

    monkeypatch.setattr(main, "call_wya", _wya_stub(calls, rejected_tokens={"forged"}))
    monkeypatch.setattr(main, "classify_intent", lambda message: "general")
    monkeypatch.setattr(main, "get_instant_reply", fake_instant)

    response = client.post("/chat", json={"message": "hello", "token": "forged"})

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or missing credentials"
    assert calls == [("GET", "/user/profile", "forged", {})]
    assert instant_called is False


def test_chat_uses_authorization_header_when_body_token_absent(monkeypatch):
    calls = []

    monkeypatch.setattr(main, "call_wya", _wya_stub(calls, {"/wardrobe": [{"name": "Trusted item"}]}))
    monkeypatch.setattr(main, "classify_intent", lambda message: "general")
    monkeypatch.setattr(main, "get_instant_reply", lambda message: None)

    async def fake_llm(message, items, **kwargs):
        assert items == [{"name": "Trusted item"}]
        return "trusted reply"

    monkeypatch.setattr(main, "get_llm_reply", fake_llm)

    response = client.post(
        "/chat",
        json={"message": "How should I style this?"},
        headers={"Authorization": "Bearer header-token"},
    )

    assert response.status_code == 200
    assert response.json()["reply"] == "trusted reply"
    assert [call[2] for call in calls] == ["header-token", "header-token"]


def test_chat_uses_server_fetched_wardrobe_instead_of_client_items(monkeypatch):
    calls = []

    async def fake_llm(message, items, **kwargs):
        assert items == [{"name": "Trusted item"}]
        return "trusted reply"

    monkeypatch.setattr(main, "classify_intent", lambda message: "general")
    monkeypatch.setattr(main, "get_instant_reply", lambda message: None)
    monkeypatch.setattr(main, "call_wya", _wya_stub(calls, {"/wardrobe": [{"name": "Trusted item"}]}))
    monkeypatch.setattr(main, "get_llm_reply", fake_llm)

    response = client.post(
        "/chat",
        json={
            "message": "How should I style this?",
            "token": "valid-token",
            "wardrobe_items": [{"name": "Attacker item"}],
        },
    )

    assert response.status_code == 200
    assert response.json()["reply"] == "trusted reply"
    assert calls[1] == ("GET", "/wardrobe", "valid-token", {})


def test_chat_still_authenticates_instant_replies(monkeypatch):
    calls = []

    monkeypatch.setattr(main, "classify_intent", lambda message: "general")
    monkeypatch.setattr(main, "get_instant_reply", lambda message: "Hello there")
    monkeypatch.setattr(main, "call_wya", _wya_stub(calls))

    response = client.post("/chat", json={"message": "hello", "token": "valid-token"})

    assert response.status_code == 200
    assert response.json()["reply"] == "Hello there"
    assert calls == [("GET", "/user/profile", "valid-token", {})]


@pytest.mark.parametrize(
    "intent,path,payload,expected_reply_part",
    [
        ("outfit_suggestion", "/outfits/generate", {"outfits": [{"items": ["Blue jacket"]}]}, "Blue jacket"),
        ("wardrobe_search", "/wardrobe/search", {"items": [{"name": "Red shoes"}]}, "Red shoes"),
        ("gap_analysis", "/wardrobe/gaps", {"gaps": ["boots"]}, "boots"),
        ("style_explanation", "/style/profile", {"aesthetic_type": "minimal", "traits": ["calm"]}, "minimal"),
    ],
)
def test_chat_authenticates_every_special_intent(monkeypatch, intent, path, payload, expected_reply_part):
    calls = []

    monkeypatch.setattr(main, "classify_intent", lambda message: intent)
    monkeypatch.setattr(main, "call_wya", _wya_stub(calls, {path: payload}))

    response = client.post("/chat", json={"message": "anything", "token": "valid-token"})

    assert response.status_code == 200
    assert expected_reply_part in response.json()["reply"]
    assert calls[0] == ("GET", "/user/profile", "valid-token", {})
    assert calls[1][1] == path
    assert calls[1][2] == "valid-token"


def test_chat_propagates_wya_unavailable_without_static_fallback(monkeypatch):
    instant_called = False

    async def failing_call(method, path, token, **kwargs):
        raise HTTPException(status_code=503, detail="WYA backend unreachable")

    def fake_instant(message):
        nonlocal instant_called
        instant_called = True
        return "should not run"

    monkeypatch.setattr(main, "call_wya", failing_call)
    monkeypatch.setattr(main, "classify_intent", lambda message: "general")
    monkeypatch.setattr(main, "get_instant_reply", fake_instant)

    response = client.post("/chat", json={"message": "hello", "token": "valid-token"})

    assert response.status_code == 503
    assert response.json()["detail"] == "WYA backend unreachable"
    assert instant_called is False


def test_chat_validation_error_does_not_echo_token(monkeypatch):
    marker = "NeverEchoLunaToken123"
    response = client.post("/chat", json={"message": "x" * 2001, "token": marker})

    assert response.status_code == 422
    assert marker not in response.text
    assert "input" not in response.text


def test_responses_carry_security_headers():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
