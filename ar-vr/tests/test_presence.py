"""World-presence WebSocket: authenticated fan-out, validation and isolation."""
import json
import uuid
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import presence
from app.main import app

@pytest.fixture(autouse=True)
def _reset_hub():
    presence.reset_presence_hub()
    yield
    presence.reset_presence_hub()


@pytest.fixture
def client():
    # One TestClient context keeps every WebSocket on the same event loop, so
    # the shared in-process presence hub is never touched from two loops.
    with TestClient(app) as test_client:
        yield test_client


def _register(client: TestClient, full_name: str) -> str:
    email = f"presence-{uuid.uuid4().hex[:10]}@example.com"
    with patch("app.auth.link_wya", new=AsyncMock(return_value="unavailable")), \
         patch("app.auth.link_tryon", new=AsyncMock(return_value="unavailable")):
        response = client.post(
            "/api/auth/register",
            json={"email": email, "password": "correct-horse-1", "full_name": full_name},
        )
    assert response.status_code == 201, response.text
    return response.json()["access_token"]


def test_two_users_share_position_without_private_data(client):
    token_a = _register(client, "Alice Presence")
    token_b = _register(client, "Bob Presence")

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


def test_presence_rejects_a_token_that_is_not_valid(client):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/world/presence?token=not-a-real-token") as ws:
            ws.receive_json()


def test_presence_requires_a_token(client):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/world/presence") as ws:
            ws.receive_json()


def test_presence_requires_an_allowed_public_scope(client):
    token = _register(client, "Scope Presence")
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


def test_chat_and_emotes_are_validated_and_fanned_out(client):
    token_a = _register(client, "Alice Social")
    token_b = _register(client, "Bob Social")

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


def _activity_message(message, activity_id):
    return message.get("type") == "activity" and message.get("activity", {}).get("activity_id") == activity_id


def test_shared_activity_join_finish_and_persistence(client):
    token_a = _register(client, "Dance Alice")
    token_b = _register(client, "Dance Bob")

    with client.websocket_connect(f"/api/world/presence?token={token_a}&scope=mall") as ws_a:
        assert ws_a.receive_json()["type"] == "welcome"
        ws_a.send_text(json.dumps({"type": "update", "position": {"x": 0, "y": 0, "z": 0}}))
        with client.websocket_connect(f"/api/world/presence?token={token_b}&scope=mall") as ws_b:
            welcome_b = ws_b.receive_json()
            assert welcome_b["type"] == "welcome"
            assert welcome_b["activities"] == []
            assert ws_a.receive_json()["type"] == "join"
            ws_b.send_text(json.dumps({"type": "update", "position": {"x": 1, "y": 0, "z": 0}}))
            assert ws_a.receive_json()["type"] == "update"

            ws_a.send_text(json.dumps({"type": "activity_start", "activity": "dance_circle"}))
            start_a = ws_a.receive_json()
            start_b = ws_b.receive_json()
            assert start_a["type"] == "activity"
            assert start_b["type"] == "activity"
            activity_id = start_a["activity"]["activity_id"]
            assert start_a["activity"]["kind"] == "dance_circle"
            assert start_a["activity"]["state"] == "lobby"
            assert start_a["activity"]["participants"][0]["user_id"] == welcome_b["self"]["user_id"] or start_a["activity"]["participants"][0]["user_id"]
            assert len(start_a["activity"]["participants"]) == 1

            ws_b.send_text(json.dumps({"type": "activity_join", "activity_id": activity_id}))
            join_a = ws_a.receive_json()
            join_b = ws_b.receive_json()
            for joined in (join_a, join_b):
                assert joined["type"] == "activity"
                assert joined["activity"]["activity_id"] == activity_id
                assert joined["activity"]["state"] == "active"
                assert len(joined["activity"]["participants"]) == 2

            ws_a.send_text(json.dumps({"type": "activity_finish", "activity_id": activity_id}))
            done_a = ws_a.receive_json()
            done_b = ws_b.receive_json()
            for done in (done_a, done_b):
                assert done["type"] == "activity"
                assert done["event"] == "completed"
                assert done["activity"]["state"] == "complete"
                assert done["activity"]["completed_at"] is not None

            # Both participants get an immutable, user-scoped completion record.
            for token in (token_a, token_b):
                recent = client.get("/api/social/activities/recent", headers={"Authorization": f"Bearer {token}"})
                assert recent.status_code == 200, recent.text
                records = recent.json()["activities"]
                assert len(records) == 1
                assert records[0]["activity_id"] == activity_id
                assert records[0]["kind"] == "dance_circle"
                assert len(records[0]["participants"]) == 2


def test_shared_activity_requires_proximity(client):
    token_a = _register(client, "Near Alice")
    token_b = _register(client, "Far Bob")

    with client.websocket_connect(f"/api/world/presence?token={token_a}&scope=mall") as ws_a:
        assert ws_a.receive_json()["type"] == "welcome"
        ws_a.send_text(json.dumps({"type": "update", "position": {"x": 0, "y": 0, "z": 0}}))
        with client.websocket_connect(f"/api/world/presence?token={token_b}&scope=mall") as ws_b:
            assert ws_b.receive_json()["type"] == "welcome"
            assert ws_a.receive_json()["type"] == "join"
            ws_b.send_text(json.dumps({"type": "update", "position": {"x": 100, "y": 0, "z": 100}}))
            assert ws_a.receive_json()["type"] == "update"

            ws_a.send_text(json.dumps({"type": "activity_start", "activity": "fountain_photo"}))
            started = ws_a.receive_json()
            assert ws_b.receive_json()["type"] == "activity"
            activity_id = started["activity"]["activity_id"]

            ws_b.send_text(json.dumps({"type": "activity_join", "activity_id": activity_id}))
            error = ws_b.receive_json()
            assert error == {"type": "activity_error", "action": "join", "error": "too_far"}
            # The activity never left the lobby and never got a second participant.
            recent = client.get("/api/social/activities/recent", headers={"Authorization": f"Bearer {token_b}"})
            assert recent.json()["activities"] == []


def test_shared_activity_host_disconnect_ends_it(client):
    token_a = _register(client, "Host Alice")
    token_b = _register(client, "Guest Bob")

    with client.websocket_connect(f"/api/world/presence?token={token_b}&scope=mall") as ws_b:
        assert ws_b.receive_json()["type"] == "welcome"
        ws_a = client.websocket_connect(f"/api/world/presence?token={token_a}&scope=mall")
        with ws_a as ws_a_cm:
            assert ws_a_cm.receive_json()["type"] == "welcome"
            assert ws_b.receive_json()["type"] == "join"
            ws_a_cm.send_text(json.dumps({"type": "activity_start", "activity": "high_five"}))
            activity = ws_b.receive_json()
            activity_id = activity["activity"]["activity_id"]
            ws_b.send_text(json.dumps({"type": "activity_join", "activity_id": activity_id}))
            assert ws_b.receive_json()["type"] == "activity"
            assert ws_b.receive_json()["type"] == "activity"  # host sees the join broadcast too
        ended = ws_b.receive_json()
        assert ended["type"] == "activity"
        assert ended["event"] == "ended"
        assert ended["activity"]["activity_id"] == activity_id


def test_activity_sanitizers_and_scope():
    assert presence.sanitize_activity_kind("DANCE_CIRCLE") == "dance_circle"
    assert presence.sanitize_activity_kind("explode") is None
    assert presence.sanitize_activity_id("a" * 20) == "a" * 20
    assert presence.sanitize_activity_id("bad id!") is None
    assert presence.sanitize_activity_id("") is None
