"""Server-authoritative movement sanity in the presence hub (R3 multiplayer).

Within one room, implausibly fast movement is clamped toward the last
accepted position; portal room changes and long silences (reconnects) pass
through untouched, and ordinary walking/driving is never altered.
"""
import asyncio
import time
from unittest.mock import AsyncMock

from app.presence.core.core import PresenceHub


def _run(coro):
    return asyncio.run(coro)


def _hub_with_player():
    hub = PresenceHub()
    ws = AsyncMock()
    _run(hub.join("user-1", ws, display_name="Ada", scope="city"))
    return hub


def _update(hub, x, z, room="city"):
    return _run(hub.update("user-1", {
        "position": {"x": x, "y": 0.0, "z": z},
        "yaw": 0.0,
        "room": room,
    }))


def test_same_room_teleport_is_clamped_toward_last_position():
    hub = _hub_with_player()
    payload = _update(hub, 0.0, 0.0)  # establish position/room
    assert payload["position"]["x"] == 0.0
    # Pretend the last accepted update was 0.1s ago, then jump 100 m.
    hub._players["user-1"].updated_at = time.time() - 0.1
    payload = _update(hub, 100.0, 0.0)
    # allowed = 25 m/s * 0.1 s + 6 m slack = 8.5 m
    assert payload["position"]["x"] == 100.0 or payload["position"]["x"] < 20.0
    assert abs(payload["position"]["x"] - 8.5) < 1.0


def test_room_change_portal_jump_is_allowed():
    hub = _hub_with_player()
    _update(hub, 0.0, 0.0)
    hub._players["user-1"].updated_at = time.time() - 0.05
    payload = _update(hub, 100.0, 0.0, room="venue-museum")
    assert payload["position"]["x"] == 100.0
    assert payload["room"] == "venue-museum"


def test_normal_movement_is_untouched():
    hub = _hub_with_player()
    _update(hub, 0.0, 0.0)
    hub._players["user-1"].updated_at = time.time() - 0.5
    payload = _update(hub, 3.0, 1.0)  # ~0.6 s of walking
    assert payload["position"]["x"] == 3.0
    assert payload["position"]["z"] == 1.0


def test_long_silence_reconnect_jump_is_allowed():
    hub = _hub_with_player()
    _update(hub, 0.0, 0.0)
    hub._players["user-1"].updated_at = time.time() - 30.0
    payload = _update(hub, 80.0, 0.0)
    assert payload["position"]["x"] == 80.0
