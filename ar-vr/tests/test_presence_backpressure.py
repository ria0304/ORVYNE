"""Slow presence consumers are dropped instead of stalling fan-out."""

from __future__ import annotations

import asyncio
import time

from app.presence.core import PresenceHub


class RecordingSocket:
    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.closed: int | None = None

    async def send_json(self, message: dict) -> None:
        self.sent.append(message)

    async def close(self, code: int = 1000) -> None:
        self.closed = code


class SlowSocket(RecordingSocket):
    async def send_json(self, message: dict) -> None:
        await asyncio.sleep(3600)


def test_slow_consumer_is_dropped_without_blocking_other_players():
    async def scenario():
        hub = PresenceHub(send_timeout=0.05)
        slow = SlowSocket()
        fast = RecordingSocket()
        await hub.join("slow", slow, display_name="Slow", scope="mall")
        await hub.join("fast", fast, display_name="Fast", scope="mall")

        started = time.monotonic()
        await hub.broadcast({"type": "update", "player": {"user_id": "sender"}}, scope="mall")
        elapsed = time.monotonic() - started

        assert elapsed < 1.0, "one slow socket must not hold the fan-out open"
        assert [message["type"] for message in fast.sent] == ["update", "leave"]
        assert "slow" not in hub._sockets

    asyncio.run(scenario())


def test_slow_targeted_consumer_does_not_block_other_targets():
    async def scenario():
        hub = PresenceHub(send_timeout=0.05)
        slow = SlowSocket()
        fast = RecordingSocket()
        await hub.join("slow", slow, scope="mall")
        await hub.join("fast", fast, scope="mall")

        await hub.send_to_users(["slow", "fast"], {"type": "party", "event": "travel_ready"})

        assert [message["type"] for message in fast.sent] == ["party", "leave"]
        assert "slow" not in hub._sockets

    asyncio.run(scenario())
