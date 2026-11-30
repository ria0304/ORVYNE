from fastapi.testclient import TestClient

import main


client = TestClient(main.app)


def test_chat_rejects_missing_token_before_provider_use(monkeypatch):
    called = False

    async def fake_llm(message, items):
        nonlocal called
        called = True
        return "should not run"

    monkeypatch.setattr(main, "get_llm_reply", fake_llm)
    response = client.post("/chat", json={"message": "hello", "token": ""})

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or missing credentials"}
    assert called is False


def test_chat_uses_server_fetched_wardrobe_instead_of_client_items(monkeypatch):
    captured = {}

    async def fake_call_wya(method, path, token, **kwargs):
        assert method == "GET"
        assert path == "/wardrobe"
        assert token == "valid-token"
        return [{"name": "Trusted item"}]

    async def fake_llm(message, items):
        captured["items"] = items
        return "trusted reply"

    monkeypatch.setattr(main, "classify_intent", lambda message: "general")
    monkeypatch.setattr(main, "get_instant_reply", lambda message: None)
    monkeypatch.setattr(main, "call_wya", fake_call_wya)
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
    assert captured["items"] == [{"name": "Trusted item"}]


def test_chat_passes_search_query_as_encoded_params(monkeypatch):
    captured = {}

    async def fake_call_wya(method, path, token, **kwargs):
        captured["method"] = method
        captured["path"] = path
        captured["kwargs"] = kwargs
        return {"items": []}

    monkeypatch.setattr(main, "classify_intent", lambda message: "wardrobe_search")
    monkeypatch.setattr(main, "call_wya", fake_call_wya)

    response = client.post(
        "/chat",
        json={"message": "show me red shoes", "token": "valid-token"},
    )

    assert response.status_code == 200
    assert captured["method"] == "GET"
    assert captured["path"] == "/wardrobe/search"
    assert captured["kwargs"] == {"params": {"q": "red+shoes"}}
