"""World-presence WebSocket: authenticated fan-out, validation and isolation."""
import json
import uuid
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import presence
from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset_hub():
    presence.reset_presence_hub()
    yield
    presence.reset_presence_hub()


def _register(full_name: str) -> str:
    email = f"presence-{uuid.uuid4().hex[:10]}@example.com"
    with patch("app.auth.link_wya", new=AsyncMock(return_value="unavailable")), \
         patch("app.auth.link_tryon", new=AsyncMock(return_value="unavailable")):
        response = client.post(
            "/api/auth/register",
            json={"email": email, "password": "correct-horse-1", "full_name": full_name},
        )
    assert response.status_code == 201, response.text
    return response.json()["access_token"]


def test_two_users_share_position_without_private_data():
    token_a = _register("Alice Presence")
    token_b = _register("Bob Presence")

    with client.websocket_connect(f"/api/world/presence?token={token_a}&scope=mall") as ws_a:
        welcome_a = ws_a.receive_json()
        assert welcome_a["type"] == "welcome"
        assert welcome_a["players"] == []
        alice_id = welcome_a["self"]["user_id"]
        assert alice_id
        assert welcome_a["self"]["display_name"] == "Alice Presence"

        with client.websocket_connect(f"/api/world/presence?token={token_b}&scope=mall") as ws_b:
            welcome_b = ws_b.receive_json()
            assert welcome_b["type"] == "welcome"
            assert any(player["user_id"] == alice_id for player in welcome_b["players"])

            joined = ws_a.receive_json()
            assert joined["type"] == "join"
            assert joined["player"]["user_id"] == welcome_b["self"]["user_id"]

            ws_b.send_text(json.dumps({
                "type": "update",
                "position": {"x": 12.5, "y": 1.6, "z": -3},
                "yaw": 1.2,
                "room": "mall",
                "display_name": "Bob",
                "avatar": {"type": "elf", "primary": 123, "secondary": 456},
            }))
            update = ws_a.receive_json()
            assert update["type"] == "update"
            assert update["player"]["position"] == {"x": 12.5, "y": 1.6, "z": -3}
            assert update["player"]["room"] == "mall"
            assert update["player"]["avatar"] == {"type": "elf", "primary": 123, "secondary": 456}
            assert "email" not in update["player"]
            assert "full_body_image" not in update["player"]["avatar"]

        left = ws_a.receive_json()
        assert left == {"type": "leave", "user_id": welcome_b["self"]["user_id"]}


def test_presence_rejects_a_token_that_is_not_valid():
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/world/presence?token=not-a-real-token") as ws:
            ws.receive_json()


def test_presence_requires_a_token():
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/world/presence") as ws:
            ws.receive_json()


def test_presence_requires_an_allowed_public_scope():
    token = _register("Scope Presence")
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/api/world/presence?token={token}") as ws:
            ws.receive_json()
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/api/world/presence?token={token}&scope=private-home") as ws:
            ws.receive_json()


def test_sanitize_scope_only_allows_public_spaces():
    assert presence.sanitize_scope("mall") == "mall"
    assert presence.sanitize_scope("private-home") is None
    assert presence.sanitize_scope("") is None
    assert presence.sanitize_scope(None) is None


def test_sanitize_update_clamps_and_rejects_invalid_numbers():
    clamped = presence.sanitize_update({
        "position": {"x": 99999, "y": -99999, "z": "not-a-number"},
    })
    assert clamped is None

    valid = presence.sanitize_update({
        "position": {"x": 99999, "y": -99999, "z": 2},
        "yaw": 1e9,
        "room": "x" * 500,
        "display_name": "y" * 500,
        "avatar": {"type": "dragon", "primary": 1e30, "secondary": -5},
    })
    assert valid is not None
    assert valid["position"]["x"] == presence.WORLD_LIMIT
    assert valid["position"]["y"] == presence.MIN_POSITION_Y
    assert valid["yaw"] == presence.MAX_YAW
    assert len(valid["room"]) == presence.MAX_ROOM_ID
    assert len(valid["display_name"]) == presence.MAX_DISPLAY_NAME
    assert valid["avatar"]["type"] == "human"
    assert valid["avatar"]["primary"] == 0xFFFFFF
    assert valid["avatar"]["secondary"] == 0


def test_chat_and_emotes_are_validated_and_fanned_out():
    token_a = _register("Alice Social")
    token_b = _register("Bob Social")

    with client.websocket_connect(f"/api/world/presence?token={token_a}&scope=mall") as ws_a:
        welcome_a = ws_a.receive_json()
        assert welcome_a["type"] == "welcome"
        alice_id = welcome_a["self"]["user_id"]

        with client.websocket_connect(f"/api/world/presence?token={token_b}&scope=mall") as ws_b:
            welcome_b = ws_b.receive_json()
            bob_id = welcome_b["self"]["user_id"]
            assert ws_a.receive_json()["type"] == "join"

            ws_b.send_text(json.dumps({"type": "chat", "text": "  hello\x00mall  "}))
            chat_for_alice = ws_a.receive_json()
            chat_for_bob = ws_b.receive_json()
            for chat in (chat_for_alice, chat_for_bob):
                assert chat["type"] == "chat"
                assert chat["user_id"] == bob_id
                assert chat["display_name"] == "Bob Social"
                assert chat["text"] == "hello mall"
                assert isinstance(chat["at"], float)

            ws_a.send_text(json.dumps({"type": "emote", "emote": "WAVE"}))
            emote_for_alice = ws_a.receive_json()
            emote_for_bob = ws_b.receive_json()
            for emote in (emote_for_alice, emote_for_bob):
                assert emote["type"] == "emote"
                assert emote["user_id"] == alice_id
                assert emote["display_name"] == "Alice Social"
                assert emote["emote"] == "wave"

            ws_b.send_text(json.dumps({"type": "emote", "emote": "explode"}))
            ws_b.send_text(json.dumps({"type": "chat", "text": "   "}))
            ws_b.send_text(json.dumps({"type": "ping"}))
            assert ws_b.receive_json() == {"type": "pong"}


def test_sanitize_chat_and_emote_bounds_content():
    assert presence.sanitize_chat("  hi\x00 there  ") == "hi there"
    assert presence.sanitize_chat("   ") is None
    assert presence.sanitize_chat(123) is None
    assert len(presence.sanitize_chat("x" * 400) or "") == presence.MAX_CHAT_CHARS
    assert presence.sanitize_emote("WAVE") == "wave"
    assert presence.sanitize_emote("explode") is None
    assert presence.sanitize_emote(None) is None
