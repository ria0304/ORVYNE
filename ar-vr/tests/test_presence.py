"""World-presence WebSocket: authenticated fan-out, validation and isolation."""
import json
import time
import uuid
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from app.main import app
from app.presence.core import core as presence
from ws_support import SocketRefused, live_server, open_socket


@pytest.fixture(autouse=True)
def _reset_hub():
    presence.reset_presence_hub()
    yield
    presence.reset_presence_hub()


@pytest.fixture
def client():
    # A real uvicorn server: Starlette's TestClient nests one blocking portal per
    # WebSocket and deadlocks with concurrent connections.
    with live_server(app) as base:
        with httpx.Client(base_url=base, timeout=30) as http_client:
            yield http_client


def _register(client: httpx.Client, full_name: str) -> str:
    email = f"presence-{uuid.uuid4().hex[:10]}@example.com"
    with patch("app.auth.link_wya", new=AsyncMock(return_value="unavailable")), \
         patch("app.auth.link_tryon", new=AsyncMock(return_value="unavailable")):
        response = client.post(
            "/api/auth/register",
            json={"email": email, "password": "correct-horse-1", "full_name": full_name},
        )
    assert response.status_code == 201, response.text
    return response.json()["access_token"]


def _connect(client: httpx.Client, token: str, scope: str = "mall"):
    """Establish a real WebSocket connection and return the session object."""
    return open_socket(str(client.base_url), f"/api/world/presence?token={token}&scope={scope}")


def _close(ws) -> None:
    """Close a session opened by _connect (safe to call once)."""
    ws.close()


def test_sanitize_avatar_shares_canonical_spec_and_outfit_safely():
    sanitized = presence.sanitize_avatar({
        "type": "elf",
        "primary": 0x112233,
        "secondary": 0x445566,
        "full_body_image": "data:image/png;base64,SECRET",
        "modelSpec": {
            "schema": "orvyne.avatar/1",
            "method": "manual-parametric-v1",
            "model_format": "parametric-v1",
            "fingerprint": "client-supplied",
            "glb_url": "https://cdn.example/me.glb",
            "body": {"height_m": 3.5, "build": 1.1, "shoulder_width": 1.0, "head_scale": 1.0, "leg_length": 1.0},
            "palette": {"skin": "not-a-colour", "hair": "#191414", "top": "#654321", "bottom": "#23283a", "accent": "#a29bfe"},
            "hair": {"style": "long", "color": "#191414"},
            "outfit": {"top": "#654321", "bottom": "#23283a"},
            "source": {"width": 140, "height": 320},
            "limitations": ["must not be shared in presence frames"],
        },
        "outfit": [
            {"kind": "top", "slot": "top", "color": "#654321", "name": "Silk shirt", "fabric": "silk", "easeMetres": 0.02, "asset_url": "data:model/gltf-binary;base64,AAA"},
            {"kind": "dragon", "slot": "top"},
            {"kind": "accessory", "slot": "ring", "color": "gold", "name": "Band", "ease_metres": 9, "image_url": "https://cdn.example/ring.png"},
            {"kind": "shoes", "slot": "shoes", "easeMetres": "loose"},
        ],
    })

    spec = sanitized["model_spec"]
    assert spec["body"]["height_m"] == 2.1
    assert spec["palette"]["skin"].startswith("#")
    assert spec["fingerprint"] != "client-supplied" and len(spec["fingerprint"]) == 24
    assert spec["glb_url"] == "https://cdn.example/me.glb"
    assert "source" not in spec and "limitations" not in spec
    assert sanitized["outfit"] == [
        {"kind": "top", "slot": "top", "color": "#654321", "name": "Silk shirt", "fabric": "silk", "easeMetres": 0.02},
        {"kind": "accessory", "slot": "ring", "color": "gold", "name": "Band", "easeMetres": 0.06, "image_url": "https://cdn.example/ring.png"},
        {"kind": "shoes", "slot": "shoes"},
    ]
    assert "SECRET" not in json.dumps(sanitized)
    assert "data:model" not in json.dumps(sanitized)


def test_two_users_share_position_without_private_data(client):
    token_a = _register(client, "Alice Presence")
    token_b = _register(client, "Bob Presence")

    # Establish both connections before exchanging any messages, so the
    # Starlette TestClient portal can process both setups without one
    # connection blocking the other.
    ws_a = _connect(client, token_a)
    ws_b = _connect(client, token_b)

    welcome_a = ws_a.receive_json()
    assert welcome_a["type"] == "welcome"
    assert welcome_a["players"] == []
    alice_id = welcome_a["self"]["user_id"]
    assert alice_id
    assert welcome_a["self"]["display_name"] == "Alice Presence"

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
    # Remote avatars are server-resolved: Bob never saved a profile, so the
    # canonical defaults are shared instead of his client-sent elf avatar.
    avatar = update["player"]["avatar"]
    assert avatar["type"] == "human"
    assert avatar["primary"] == 0x6C5CE7
    assert avatar["secondary"] == 0xA29BFE
    assert isinstance(avatar.get("appearance_version"), str) and avatar["appearance_version"]
    assert "email" not in update["player"]
    assert "full_body_image" not in update["player"]["avatar"]

    _close(ws_b)
    left = ws_a.receive_json()
    assert left == {"type": "leave", "user_id": welcome_b["self"]["user_id"]}


def test_shared_cruiser_pose_is_sanitized_and_speed_clamped(client):
    token_a = _register(client, "Car Alice")
    token_b = _register(client, "Car Bob")
    ws_a = _connect(client, token_a, scope="mall")
    ws_b = _connect(client, token_b, scope="mall")
    try:
        assert ws_a.receive_json()["type"] == "welcome"
        assert ws_b.receive_json()["type"] == "welcome"
        assert ws_a.receive_json()["type"] == "join"

        def send_vehicle(x):
            ws_b.send_text(json.dumps({
                "type": "update",
                "position": {"x": x, "y": 0, "z": 0},
                "yaw": 0,
                "room": "mall",
                "display_name": "Bob",
                "avatar": {"type": "human", "primary": 1, "secondary": 2},
                "vehicle": {"x": x, "z": 0, "yaw": 0.5, "speed": 30, "driving": True},
            }))
            return _receive_until(ws_a, lambda m: m.get("type") == "update")

        first = send_vehicle(0)
        assert first["player"]["vehicle"] == {"x": 0, "z": 0, "yaw": 0.5, "speed": 30, "driving": True}
        time.sleep(0.06)  # respect the handler's flood guard like a real client
        # An impossible teleport is clamped toward the last reported pose.
        teleported = send_vehicle(500)
        assert teleported["player"]["vehicle"]["x"] < 100
    finally:
        _close(ws_a)
        _close(ws_b)


def test_presence_rejects_a_token_that_is_not_valid(client):
    with pytest.raises(SocketRefused):
        _connect(client, "not-a-real-token")


def test_presence_requires_a_token(client):
    with pytest.raises(SocketRefused):
        _connect(client, "")


def test_presence_requires_an_allowed_public_scope(client):
    token = _register(client, "Scope Presence")
    with pytest.raises(SocketRefused):
        _connect(client, token, scope="")
    with pytest.raises(SocketRefused):
        _connect(client, token, scope="private-home")


def test_sanitize_scope_only_allows_public_spaces():
    assert presence.sanitize_scope("mall") == "mall"
    assert presence.sanitize_scope("city") == "city"
    assert presence.sanitize_scope("studio:abc-123") == "studio:abc-123"
    assert presence.sanitize_scope("studio:bad id!") is None
    assert presence.sanitize_scope("venue:orvyne-beach") == "venue:orvyne-beach"
    assert presence.sanitize_scope("venue:bad id!") is None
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

    ws_a = _connect(client, token_a)
    ws_b = _connect(client, token_b)

    welcome_a = ws_a.receive_json()
    assert welcome_a["type"] == "welcome"
    alice_id = welcome_a["self"]["user_id"]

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

    ws_a = _connect(client, token_a)
    ws_b = _connect(client, token_b)

    assert ws_a.receive_json()["type"] == "welcome"
    ws_a.send_text(json.dumps({"type": "update", "position": {"x": 0, "y": 0, "z": 0}}))
    assert ws_b.receive_json()["type"] == "welcome"
    assert ws_b.receive_json()["type"] == "update"  # ws_a's position broadcast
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

    ws_a = _connect(client, token_a)
    ws_b = _connect(client, token_b)

    assert ws_a.receive_json()["type"] == "welcome"
    ws_a.send_text(json.dumps({"type": "update", "position": {"x": 0, "y": 0, "z": 0}}))
    assert ws_b.receive_json()["type"] == "welcome"
    assert ws_b.receive_json()["type"] == "update"  # ws_a's position broadcast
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

    ws_b = _connect(client, token_b)
    assert ws_b.receive_json()["type"] == "welcome"

    ws_a = _connect(client, token_a)
    assert ws_a.receive_json()["type"] == "welcome"
    assert ws_b.receive_json()["type"] == "join"
    ws_a.send_text(json.dumps({"type": "activity_start", "activity": "high_five"}))
    activity = ws_b.receive_json()
    activity_id = activity["activity"]["activity_id"]
    ws_b.send_text(json.dumps({"type": "activity_join", "activity_id": activity_id}))
    joined = ws_b.receive_json()
    assert joined["type"] == "activity"
    assert joined["activity"]["state"] == "active"
    _close(ws_a)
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


def test_presence_socket_does_not_leak_database_connections(client):
    """Regression: a closed Session must never be reused after the handshake.

    Reusing it silently re-acquires a pooled connection that is never returned,
    which previously exhausted the pool and deadlocked later WebSocket tests.
    """
    from app import database

    token = _register(client, "Leak Check")
    ws = _connect(client, token, scope="mall")
    try:
        assert ws.receive_json()["type"] == "welcome"
        ws.send_text(json.dumps({
            "type": "update",
            "position": {"x": 0, "y": 0, "z": 0},
            "yaw": 0,
            "room": "mall",
            "display_name": "Leak Check",
            "avatar": {"type": "human", "primary": 1, "secondary": 2},
        }))
    finally:
        ws.close()

    pool = database.engine.pool
    checked_out = getattr(pool, "checkedout", lambda: 0)
    deadline = time.time() + 10
    while time.time() < deadline and checked_out():
        time.sleep(0.05)
    assert checked_out() == 0


def test_sanitize_object_update_bounds_shared_world_state():
    ok = presence.sanitize_object_update({
        "object_key": "venue:orvyne-museum:display-1",
        "kind": "info_display",
        "state": {"page": 2, "open": True, "label": "History", "lost": {"nested": 1}},
    })
    assert ok == {
        "object_key": "venue:orvyne-museum:display-1",
        "kind": "info_display",
        "state": {"page": 2, "open": True, "label": "History"},
    }
    assert presence.sanitize_object_update({"object_key": "bad key!", "state": {}}) is None
    assert presence.sanitize_object_update({"object_key": "ok", "state": "nope"}) is None
    assert presence.sanitize_object_update({"object_key": "x" * 200, "state": {}}) is None
    # Monotonic shared-row versions ride along; junk versions are dropped.
    versioned = presence.sanitize_object_update({"object_key": "ok", "state": {"on": True}, "version": 7})
    assert versioned["version"] == 7
    assert "version" not in presence.sanitize_object_update({"object_key": "ok", "state": {}, "version": True})
    assert "version" not in presence.sanitize_object_update({"object_key": "ok", "state": {}, "version": -1})
    assert "version" not in presence.sanitize_object_update({"object_key": "ok", "state": {}, "version": "7"})


def test_sanitize_studio_message_bounds_cursor_selection_and_transforms():
    ok = presence.sanitize_studio_message({
        "cursor": {"x": 1, "y": 0.5, "z": -2},
        "selection": ["obj-1", "", 42],
        "transforms": [
            {"id": "obj-1", "position": {"x": 1, "y": 0, "z": 2}},
            {"id": "bad id!", "position": {"x": 1, "y": 0, "z": 2}},
            {"id": "obj-2", "rotation": {"x": 0, "y": 1.5, "z": 0}, "scale": {"x": 1, "y": 1, "z": 1}},
        ],
    })
    assert ok == {
        "cursor": {"x": 1.0, "y": 0.5, "z": -2.0},
        "selection": ["obj-1"],
        "transforms": [
            {"id": "obj-1", "position": {"x": 1.0, "y": 0.0, "z": 2.0}},
            {"id": "obj-2", "rotation": {"x": 0.0, "y": 1.5, "z": 0.0}, "scale": {"x": 1.0, "y": 1.0, "z": 1.0}},
        ],
    }
    assert presence.sanitize_studio_message({"cursor": {"x": "nan"}}) is None
    assert presence.sanitize_studio_message({}) is None


def _receive_until(ws, predicate, timeout=10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        message = ws.receive_json(timeout=max(0.5, deadline - time.time()))
        if predicate(message):
            return message
    raise AssertionError("timed out waiting for presence message")


def test_presence_avatar_is_server_resolved_not_client_asserted(client):
    """The avatar other players see comes from the durable canonical
    profile/outfit, even when the connected client sends a forged avatar."""
    token_a = _register(client, "Avatar Owner")
    hdrs_a = {"Authorization": f"Bearer {token_a}"}
    profile = client.put("/api/identity/avatar", headers=hdrs_a, json={
        "display_name": "Avatar Owner", "avatar_type": "elf",
        "primary_color": "#112233", "secondary_color": "#445566",
    })
    assert profile.status_code == 200, profile.text
    outfit = client.put("/api/identity/outfit", headers=hdrs_a, json={"items": [{
        "slot": "top", "source": "wya", "item_id": "wya-tee-1", "name": "Server Tee",
        "category": "top", "color": "#ff0000",
    }]})
    assert outfit.status_code == 200, outfit.text

    token_b = _register(client, "Avatar Viewer")
    ws_a = _connect(client, token_a, scope="mall")
    ws_b = None
    try:
        welcome_a = ws_a.receive_json()
        assert welcome_a["type"] == "welcome"
        assert welcome_a["self"]["avatar"]["type"] == "elf"
        assert welcome_a["self"]["avatar"]["primary"] == 0x112233
        assert welcome_a["self"]["avatar"]["outfit"][0]["name"] == "Server Tee"

        ws_b = _connect(client, token_b, scope="mall")
        welcome_b = ws_b.receive_json()
        assert welcome_b["type"] == "welcome"
        seen_a = next(p for p in welcome_b["players"] if p["display_name"] == "Avatar Owner")
        assert seen_a["avatar"]["primary"] == 0x112233

        # A forged client avatar on update must not reach the other player.
        ws_a.send_text(json.dumps({
            "type": "update",
            "position": {"x": 1, "y": 0, "z": 1},
            "yaw": 0,
            "room": "mall",
            "display_name": "Avatar Owner",
            "avatar": {"type": "human", "primary": 1, "secondary": 2,
                       "outfit": [{"kind": "top", "slot": "top", "name": "Forged"}]},
        }))
        update_b = _receive_until(ws_b, lambda m: m.get("type") == "update")
        avatar_seen = update_b["player"]["avatar"]
        assert avatar_seen["type"] == "elf"
        assert avatar_seen["primary"] == 0x112233
        assert avatar_seen["outfit"][0]["name"] == "Server Tee"
    finally:
        ws_a.close()
        if ws_b is not None:
            ws_b.close()


def test_presence_auth_via_subprotocol_without_query_token(client):
    """Browsers send the JWT as Sec-WebSocket-Protocol (not ?token=, which
    leaks into logs); the gateway echoes it on accept. Query fallback and
    bad-token rejection are covered by neighbouring tests."""
    import json as _json

    from websockets.sync.client import connect as ws_connect

    token = _register(client, "Subprotocol User")
    base = str(client.base_url).replace("http://", "ws://").replace("https://", "wss://")
    ws = ws_connect(f"{base}/api/world/presence?scope=mall", subprotocols=[token])
    try:
        assert ws.subprotocol == token
        welcome = _json.loads(ws.recv(timeout=10))
        assert welcome["type"] == "welcome"
    finally:
        ws.close()

    rejected = False
    try:
        bad = ws_connect(f"{base}/api/world/presence?scope=mall", subprotocols=["not-a-token"])
        bad.close()
    except Exception:
        rejected = True
    assert rejected


def test_revoking_a_session_closes_an_idle_presence_socket(client):
    """Revocation must be detected without waiting for another client message."""
    from app import auth, database, session_manager
    from websockets.exceptions import ConnectionClosed

    token = _register(client, "Idle Revocation")
    session_id = auth.session_id_from_token(token)
    user_id = auth.user_id_from_token(token)
    ws = _connect(client, token)
    try:
        assert ws.receive_json()["type"] == "welcome"
        db = database.get_db_session()
        try:
            assert session_manager.revoke_session(db, user_id, session_id) is True
        finally:
            db.close()
        # The client sends nothing from here on: only the independent watcher
        # can notice the revocation and close the socket.
        with pytest.raises(ConnectionClosed):
            ws.receive_json(timeout=5)
    finally:
        _close(ws)


def test_presence_auth_via_http_only_cookie(client):
    import json as _json

    from app import config
    from websockets.sync.client import connect as ws_connect

    token = _register(client, "Cookie Presence")
    base = str(client.base_url).replace("http://", "ws://").replace("https://", "wss://")
    ws = ws_connect(
        f"{base}/api/world/presence?scope=mall",
        additional_headers={"Cookie": f"{config.AUTH_COOKIE_NAME}={token}"},
    )
    try:
        welcome = _json.loads(ws.recv(timeout=10))
        assert welcome["type"] == "welcome"
    finally:
        ws.close()


def test_revoking_one_device_session_does_not_close_the_other(client):
    """Each socket watches its own session: one device's revocation is local."""
    from app import auth, database, session_manager
    from websockets.exceptions import ConnectionClosed

    email = f"multi-device-{uuid.uuid4().hex[:10]}@example.com"
    with patch("app.auth.link_wya", new=AsyncMock(return_value="unavailable")), \
         patch("app.auth.link_tryon", new=AsyncMock(return_value="unavailable")):
        registered = client.post(
            "/api/auth/register",
            json={"email": email, "password": "correct-horse-1", "full_name": "Multi Device"},
        )
    assert registered.status_code == 201, registered.text
    token_one = registered.json()["access_token"]
    logged_in = client.post("/api/auth/login", json={"email": email, "password": "correct-horse-1"})
    assert logged_in.status_code == 200, logged_in.text
    token_two = logged_in.json()["access_token"]
    session_one = auth.session_id_from_token(token_one)
    session_two = auth.session_id_from_token(token_two)
    user_id = auth.user_id_from_token(token_two)

    ws_one = _connect(client, token_one)
    ws_two = None
    try:
        assert ws_one.receive_json()["type"] == "welcome"
        # The newer device replaces the older socket, but not its session.
        # A quick rejoin first receives the reconnect frame, then the welcome.
        ws_two = _connect(client, token_two)
        first_frame = ws_two.receive_json()["type"]
        assert first_frame in ("welcome", "reconnect")
        if first_frame == "reconnect":
            assert ws_two.receive_json()["type"] == "welcome"

        db = database.get_db_session()
        try:
            assert session_manager.revoke_session(db, user_id, session_one) is True
        finally:
            db.close()
        # The surviving socket belongs to the other session and keeps working.
        ws_two.send_json({"type": "ping"})
        assert ws_two.receive_json(timeout=5)["type"] == "pong"

        db = database.get_db_session()
        try:
            assert session_manager.revoke_session(db, user_id, session_two) is True
        finally:
            db.close()
        with pytest.raises(ConnectionClosed):
            ws_two.receive_json(timeout=5)
    finally:
        _close(ws_one)
        if ws_two is not None:
            _close(ws_two)


# ── Remote mirror hygiene (cross-gateway ghosts) ─────────────────────

def _mirror_player(uid: str) -> dict:
    return {
        "user_id": uid,
        "display_name": "Neighbour",
        "position": {"x": 1.0, "y": 0.0, "z": 2.0},
        "yaw": 0.0,
        "room": "plaza",
    }


def test_remote_mirror_entries_expire_after_the_session_ttl():
    from app.presence.store import SESSION_TTL_SECONDS

    hub = presence.PresenceHub(instance_id="gateway-a")
    hub._remote["ghost"] = {
        "scope": "mall",
        "player": _mirror_player("ghost"),
        "seen_at": time.time() - SESSION_TTL_SECONDS - 5,
    }
    hub._remote["fresh"] = {
        "scope": "mall",
        "player": _mirror_player("fresh"),
        "seen_at": time.time(),
    }
    hub._prune_remote()
    assert "ghost" not in hub._remote
    assert "fresh" in hub._remote


def test_remote_players_never_mirrors_local_sessions():
    class _Store:
        def list_sessions(self, scope):
            return [
                {"user_id": "alice", "instance_id": "gateway-a", "scope": scope, "state": _mirror_player("alice")},
                {"user_id": "bob", "instance_id": "gateway-b", "scope": scope, "state": _mirror_player("bob")},
            ]

    hub = presence.PresenceHub(instance_id="gateway-a", store=_Store())
    hub._sockets["alice"] = object()
    players = hub.remote_players("mall")
    assert [player["user_id"] for player in players] == ["bob"]
    # The local player must not have been parked in the remote mirror.
    assert "alice" not in hub._remote


def test_leave_drops_the_user_from_the_remote_mirror():
    import asyncio

    hub = presence.PresenceHub(instance_id="gateway-a")
    hub._players["alice"] = presence.PresencePlayer(user_id="alice")
    hub._sockets["alice"] = object()
    hub._remote["alice"] = {
        "scope": "mall",
        "player": _mirror_player("alice"),
        "seen_at": time.time(),
    }
    removed, scope, shared_closed = asyncio.run(hub.leave("alice"))
    assert removed is True
    assert shared_closed is False
    assert "alice" not in hub._remote
