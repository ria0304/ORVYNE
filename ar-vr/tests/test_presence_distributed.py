"""Distributed presence tests.

Two PresenceHub instances share one coordination database, exactly as two
gateway processes would. Bridges are pumped manually so delivery is
deterministic. The optional Redis contract test is skipped until a broker and
the redis package are available.
"""

from __future__ import annotations

import asyncio
import time

import pytest
from app.presence.core import core as presence
from app.presence.store import (
    INSTANCE_UNHEALTHY_AFTER,
    SESSION_TTL_SECONDS,
    DatabasePresenceStore,
    PresenceStoreUnavailable,
    RedisPresenceStore,
)


class FakeSocket:
    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.closed: int | None = None

    async def send_json(self, message: dict) -> None:
        self.sent.append(message)

    async def close(self, code: int = 1000) -> None:
        self.closed = code

    def drain(self) -> list[dict]:
        items, self.sent = self.sent, []
        return items


def player_payload(user_id: str, x: float = 0.0, companion: dict | None = None) -> dict:
    return {
        "position": {"x": x, "y": 0, "z": 0},
        "yaw": 0.25,
        "room": "mall",
        "display_name": user_id,
        "avatar": {"type": "human", "primary": 1, "secondary": 2},
        "companion": companion,
    }


def make_bridge(hub: presence.PresenceHub, store: DatabasePresenceStore) -> presence.PresenceBridge:
    bridge = presence.PresenceBridge(hub, store, heartbeat_interval=10 ** 9)
    bridge._cursor = store.max_event_id()
    return bridge


def test_presence_and_companion_cross_the_process_boundary(db_session):
    async def scenario():
        store = DatabasePresenceStore()
        hub_a = presence.PresenceHub(instance_id="instance-a", store=store)
        hub_b = presence.PresenceHub(instance_id="instance-b", store=store)
        ws1, ws2 = FakeSocket(), FakeSocket()
        await hub_a.join("user-one", ws1, display_name="One", scope="mall")
        welcome_self, others = await hub_b.join("user-two", ws2, display_name="Two", scope="mall")
        assert welcome_self["user_id"] == "user-two"
        assert any(other["user_id"] == "user-one" for other in others), "shared store must seed the welcome snapshot"

        bridge_a = make_bridge(hub_a, store)
        bridge_b = make_bridge(hub_b, store)

        companion = {"name": "Nova", "shell_color": "#112233", "eye_color": "#00ffcc", "accent_color": "#5d5185", "accessory": "halo", "mode": "following"}
        updated = await hub_a.update("user-one", player_payload("user-one", x=5, companion=companion))
        assert updated is not None
        await hub_a.publish({"type": "update", "player": updated}, exclude="user-one", scope="mall", kind="update")

        await bridge_b.pump(now=0)
        messages = ws2.drain()
        assert any(m.get("type") == "update" and m["player"]["user_id"] == "user-one" for m in messages)
        update = next(m for m in messages if m.get("type") == "update")
        assert update["player"]["companion"]["name"] == "Nova"
        assert "memory" not in update["player"]["companion"]
        assert update["player"]["position"]["x"] == 5

        # The origin instance skips its own event (it already fanned out locally).
        await bridge_a.pump(now=0)
        assert ws1.drain() == []

        # Reverse direction: two users on two processes both see each other.
        reverse = await hub_b.update("user-two", player_payload("user-two", x=9))
        await hub_b.publish({"type": "update", "player": reverse}, exclude="user-two", scope="mall", kind="update")
        await bridge_a.pump(now=0)
        assert any(m.get("type") == "update" and m["player"]["user_id"] == "user-two" for m in ws1.drain())

        snapshot = hub_b.snapshot("mall")
        assert {p["user_id"] for p in snapshot} == {"user-one", "user-two"}

    asyncio.run(scenario())


def test_party_updates_are_delivered_only_to_targeted_users_across_workers(db_session):
    async def scenario():
        store = DatabasePresenceStore()
        hub_a = presence.PresenceHub(instance_id="instance-a", store=store)
        hub_b = presence.PresenceHub(instance_id="instance-b", store=store)
        ws1, ws2, ws3, ws4 = FakeSocket(), FakeSocket(), FakeSocket(), FakeSocket()
        await hub_a.join("party-one", ws1, scope="mall")
        await hub_a.join("party-bystander", ws4, scope="mall")
        await hub_b.join("party-two", ws2, scope="mall")
        await hub_b.join("party-other", ws3, scope="city")
        bridge_b = make_bridge(hub_b, store)

        message = {"type": "party", "event": "travel_ready", "party": {"party_id": "prty_1"}}
        await hub_a.notify_party_users(["party-one", "party-two"], message)
        assert message in ws1.drain()
        assert ws4.drain() == []

        await bridge_b.pump(now=0)
        assert message in ws2.drain()
        assert ws3.drain() == []

    asyncio.run(scenario())


def test_leave_is_delivered_and_removes_the_remote_player(db_session):
    async def scenario():
        store = DatabasePresenceStore()
        hub_a = presence.PresenceHub(instance_id="instance-a", store=store)
        hub_b = presence.PresenceHub(instance_id="instance-b", store=store)
        ws1, ws2 = FakeSocket(), FakeSocket()
        await hub_a.join("user-one", ws1, scope="mall")
        await hub_b.join("user-two", ws2, scope="mall")
        bridge_b = make_bridge(hub_b, store)
        await bridge_b.pump(now=0)

        removed, scope, shared_closed = await hub_a.leave("user-one", ws1)
        assert removed is True and scope == "mall" and shared_closed is True
        await hub_a.publish_event("leave", scope, {"type": "leave", "user_id": "user-one"})

        await bridge_b.pump(now=0)
        assert {"type": "leave", "user_id": "user-one"} in ws2.drain()
        assert "user-one" not in {p["user_id"] for p in hub_b.snapshot("mall")}

    asyncio.run(scenario())


def test_a_second_connection_replaces_the_first_across_processes(db_session):
    async def scenario():
        store = DatabasePresenceStore()
        hub_a = presence.PresenceHub(instance_id="instance-a", store=store)
        hub_b = presence.PresenceHub(instance_id="instance-b", store=store)
        ws_old, ws_new = FakeSocket(), FakeSocket()
        await hub_a.join("same-user", ws_old, scope="mall")
        bridge_a = make_bridge(hub_a, store)

        await hub_b.join("same-user", ws_new, scope="mall")
        await bridge_a.pump(now=0)
        assert ws_old.closed == 4001, "the old process must release a replaced connection"

        sessions = store.list_sessions("mall")
        assert len(sessions) == 1
        assert sessions[0]["instance_id"] == "instance-b"

        # The old socket's leave must not drop the new process's session.
        removed, scope, shared_closed = await hub_a.leave("same-user", ws_old)
        assert removed is True
        assert shared_closed is False, "another instance owns the session now"

    asyncio.run(scenario())


def test_stale_sessions_are_pruned_with_an_explicit_clock(db_session):
    async def scenario():
        store = DatabasePresenceStore()
        hub = presence.PresenceHub(instance_id="instance-a", store=store)
        await hub.join("sleepy-user", FakeSocket(), scope="mall")
        now = time.time()
        assert [row["user_id"] for row in store.list_sessions("mall", now=now)] == ["sleepy-user"]
        stale = now + SESSION_TTL_SECONDS + 5
        closed = store.prune(now=stale)
        assert [row["user_id"] for row in closed] == ["sleepy-user"]
        assert store.list_sessions("mall", now=stale) == []
        # Only one instance may close a stale session and announce it.
        assert store.prune(now=stale) == []

    asyncio.run(scenario())


def test_home_scope_is_isolated_from_mall(db_session):
    async def scenario():
        store = DatabasePresenceStore()
        hub_a = presence.PresenceHub(instance_id="instance-a", store=store)
        hub_b = presence.PresenceHub(instance_id="instance-b", store=store)
        await hub_a.join("home-user", FakeSocket(), scope="home:host-1")
        await hub_b.join("mall-user", FakeSocket(), scope="mall")
        assert [p["user_id"] for p in hub_b.snapshot("mall")] == ["mall-user"]
        home_remotes = {p["user_id"] for p in hub_b.remote_players("home:host-1")}
        assert home_remotes == {"home-user"}
        assert "mall-user" not in home_remotes
        assert "home-user" not in {p["user_id"] for p in hub_b.remote_players("mall")}

    asyncio.run(scenario())


def test_companion_privacy_is_enforced_before_the_hub():
    assert presence.sanitize_companion({"visible": False, "name": "Nova"}) is None
    sanitized = presence.sanitize_companion({
        "name": "  Nova  ", "shell_color": "#AABBCC", "eye_color": "bad", "accessory": "jetpack",
        "mode": "dancing", "memory": "private note", "speech_text": "secret",
    })
    assert sanitized == {
        "name": "Nova", "shell_color": "#aabbcc", "eye_color": "#00ffcc",
        "accent_color": "#5d5185", "accessory": "none", "mode": "following",
    }
    assert "memory" not in sanitized and "speech_text" not in sanitized


def test_hub_works_without_a_shared_store():
    async def scenario():
        hub = presence.PresenceHub()
        ws = FakeSocket()
        self_payload, others = await hub.join("solo", ws, scope="mall")
        assert self_payload["user_id"] == "solo"
        assert others == []
        await hub.publish({"type": "ping"}, scope="mall")
        assert hub.metrics()["shared_store"] == "none"

    asyncio.run(scenario())


def test_activity_store_cas_version_conflict(db_session):
    store = DatabasePresenceStore()
    record = {
        "activity_id": "cas-act-1", "kind": "dance_circle", "scope": "mall",
        "host_user_id": "h1", "state": "lobby", "participants": {"h1": 1.0},
        "created_epoch": 10.0, "started_epoch": None, "completed_epoch": None,
    }
    assert store.upsert_activity(record) == 1
    # Stale writer (wrong expected version) loses; fresh writer wins.
    assert store.upsert_activity({**record, "state": "active"}, expected_version=99) is None
    assert store.get_activity("cas-act-1")["state"] == "lobby"
    assert store.upsert_activity({**record, "state": "active"}, expected_version=1) == 2
    loaded = store.get_activity("cas-act-1")
    assert loaded["state"] == "active" and loaded["version"] == 2


@pytest.mark.skipif(
    not RedisPresenceStore().available(),
    reason="redis package/broker not available; set REDIS_URL and install redis to run",
)
def test_redis_store_contract():
    """Contract test that runs only against a real Redis broker."""
    store = RedisPresenceStore()
    assert store.available()
    info = store.upsert_session(user_id="redis-user", scope="mall", instance_id="i1", display_name="R", state={"user_id": "redis-user"})
    assert info["session_id"]
    event_id = store.publish("mall", "i1", "update", {"message": {"type": "update"}})
    events = store.read_events(0)
    assert any(event["id"] == event_id for event in events)
    assert store.close_session(user_id="redis-user", instance_id="i1") is True

    # Activity records round-trip through the same broker.
    store.upsert_activity({
        "activity_id": "redis-act-1", "kind": "dance_circle", "scope": "mall",
        "host_user_id": "redis-user", "state": "active",
        "participants": {"redis-user": 1.0, "other": 2.0},
        "created_epoch": 10.0, "started_epoch": 11.0, "completed_epoch": None,
    })
    loaded = store.get_activity("redis-act-1")
    assert loaded is not None and loaded["state"] == "active"
    assert loaded["participants"] == {"redis-user": 1.0, "other": 2.0}
    assert any(r["activity_id"] == "redis-act-1" for r in store.list_activities("mall"))
    # CAS: stale expected version loses, matching version wins and bumps.
    record = store.get_activity("redis-act-1")
    assert store.upsert_activity(record, expected_version=99) is None
    bumped = store.upsert_activity({**record, "state": "complete"}, expected_version=int(record["version"]))
    assert bumped == int(record["version"]) + 1
    assert store.delete_activity("redis-act-1") is True
    assert store.get_activity("redis-act-1") is None
    assert store.verified() is True


def test_store_selection_skips_unreachable_redis_broker(monkeypatch):
    """A configured URL + installed package is not enough: the broker must answer."""
    from app.presence.store import DatabasePresenceStore, create_presence_store

    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1/0")
    monkeypatch.setenv("REDIS_CONNECT_TIMEOUT_SECONDS", "0.05")
    probe = RedisPresenceStore()
    if not probe.available():
        pytest.skip("redis package not installed")
    assert probe.verified() is False
    assert isinstance(create_presence_store(), DatabasePresenceStore)


def test_redis_store_reports_unavailable_without_broker():
    store = RedisPresenceStore()
    if store.available():
        pytest.skip("Redis is configured in this environment")
    with pytest.raises(PresenceStoreUnavailable):
        store.max_event_id()


def test_presence_status_is_admin_only_and_aggregate(db_session, monkeypatch):
    from app import auth, config
    from app.main import app
    from auth_support import ensure_account
    from fastapi.testclient import TestClient

    ensure_account("presence-admin")
    headers = {"Authorization": f"Bearer {auth.create_access_token('presence-admin')}"}
    client = TestClient(app)
    assert client.get("/api/presence/status", headers=headers).status_code == 403

    monkeypatch.setattr(config, "ADMIN_USER_IDS", "presence-admin", raising=False)
    response = client.get("/api/presence/status", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["hub"]["shared_store"] in ("database", "none", "redis")
    assert "local_connections" in body["hub"]
    assert body["store"]["database"]["available"] is True
    assert "REDIS_URL" not in str(body)


def test_a_reconnecting_user_resumes_their_session(db_session):
    from app.presence.store import RECONNECT_GRACE_SECONDS

    async def scenario():
        store = DatabasePresenceStore()
        hub_a = presence.PresenceHub(instance_id="instance-a", store=store)
        ws1 = FakeSocket()
        await hub_a.join("returning-user", ws1, display_name="Returning", scope="mall")
        await hub_a.update("returning-user", player_payload("returning-user", x=12.5))
        await hub_a.leave("returning-user", ws1)

        hub_b = presence.PresenceHub(instance_id="instance-b", store=store)
        ws2 = FakeSocket()
        self_payload, _ = await hub_b.join("returning-user", ws2, scope="mall")
        assert self_payload["position"]["x"] == pytest.approx(12.5)
        resumed = [message for message in ws2.drain() if message.get("type") == "reconnect"]
        assert resumed and resumed[0]["player"]["position"]["x"] == pytest.approx(12.5)

        # Outside the grace window the session is no longer resumed.
        assert store.recent_session("returning-user", now=time.time() + RECONNECT_GRACE_SECONDS + 1) is None

        # A different scope never resumes another place's state.
        hub_c = presence.PresenceHub(instance_id="instance-c", store=store)
        ws3 = FakeSocket()
        other_payload, _ = await hub_c.join("returning-user", ws3, scope="venue:orvyne-museum")
        assert other_payload["position"]["x"] == pytest.approx(0.0)

    asyncio.run(scenario())


def test_force_rebalance_moves_sessions_from_dead_instance_to_healthy_target(db_session):
    async def scenario():
        store = DatabasePresenceStore()
        hub_dead = presence.PresenceHub(instance_id="instance-dead", store=store)
        ws = FakeSocket()
        await hub_dead.join("orphan-user", ws, scope="mall")

        moved = store.force_rebalance_sessions("instance-dead", "instance-healthy", time.time())
        assert [row["user_id"] for row in moved] == ["orphan-user"]
        assert moved[0]["previous_instance"] == "instance-dead"
        assert moved[0]["new_instance"] == "instance-healthy"
        sessions = store.list_sessions("mall")
        assert sessions and sessions[0]["instance_id"] == "instance-healthy"

    asyncio.run(scenario())


def test_fallback_store_degrades_to_database_and_recovers(db_session):
    from app.presence.store import FallbackPresenceStore

    class FlakyStore(DatabasePresenceStore):
        name = "flaky"
        broken = False
        pings = 0

        def verified(self) -> bool:
            FlakyStore.pings += 1
            return not FlakyStore.broken

        def list_sessions(self, scope, now=None):  # type: ignore[override]
            if FlakyStore.broken:
                raise ConnectionError("broker down")
            return super().list_sessions(scope, now)

    primary = FlakyStore()
    fallback = DatabasePresenceStore()
    store = FallbackPresenceStore(primary, fallback, retry_interval=0.0)
    assert store.name == "flaky"
    first = store.publish("mall", "i1", "update", {"message": {}})
    assert isinstance(first, int)

    FlakyStore.broken = True
    assert store.list_sessions("mall") == [], "a dead broker degrades session reads to the database"
    assert store.name == "database"
    event_id = store.publish("mall", "i1", "update", {"message": {"second": True}})
    assert isinstance(event_id, int)

    FlakyStore.broken = False
    assert store.name == "flaky", "the primary is used again after it recovers"
    assert any(e["id"] == event_id for e in store.read_events(first - 1))

    # A request error is not a broker failure and must not silently move stores.
    with pytest.raises(ValueError):
        store.publish("mall", "i1", "update", {"blob": "x" * 40000})


def test_bridge_retries_a_failed_delivery_before_advancing_the_cursor(db_session):
    async def scenario():
        store = DatabasePresenceStore()
        hub = presence.PresenceHub(instance_id="retry-instance", store=store)
        bridge = presence.PresenceBridge(hub, store, heartbeat_interval=10 ** 9)
        bridge._cursor = store.max_event_id()
        event_id = store.publish("mall", "origin-x", "update", {"message": {"type": "update", "player": {"user_id": "u"}}})

        original = hub.deliver_remote
        calls = {"n": 0}

        async def flaky(event):
            calls["n"] += 1
            if calls["n"] <= 2:
                raise RuntimeError("socket blew up")
            await original(event)

        hub.deliver_remote = flaky  # type: ignore[method-assign]

        first = await bridge.pump(now=1)
        assert first["delivered"] == 0
        assert bridge._cursor < event_id, "the cursor must not move past an undelivered event"
        assert store.resume_event_id("retry-instance") == 0

        await bridge.pump(now=2)
        assert bridge._cursor < event_id

        third = await bridge.pump(now=3)
        assert third["delivered"] == 1
        assert bridge._cursor == event_id
        assert store.resume_event_id("retry-instance") == event_id, "delivery is acknowledged durably"

    asyncio.run(scenario())


def test_bridge_dead_letters_a_poison_event_and_keeps_delivering(db_session):
    async def scenario():
        store = DatabasePresenceStore()
        hub = presence.PresenceHub(instance_id="poison-instance", store=store)
        bridge = presence.PresenceBridge(hub, store, heartbeat_interval=10 ** 9, max_delivery_attempts=2)
        bridge._cursor = store.max_event_id()
        poison = store.publish("mall", "origin-x", "update", {"message": {"type": "update", "player": {"user_id": "p"}}})
        healthy = store.publish("mall", "origin-x", "update", {"message": {"type": "update", "player": {"user_id": "h"}}})

        delivered_ids = []

        async def deliver(event):
            if int(event["id"]) == poison:
                raise RuntimeError("poison")
            delivered_ids.append(int(event["id"]))

        hub.deliver_remote = deliver  # type: ignore[method-assign]

        await bridge.pump(now=1)
        assert bridge._cursor == poison - 1, "one retry remains, the cursor stays behind"

        result = await bridge.pump(now=2)
        assert result["dead_lettered"] == 1
        assert result["delivered"] == 1
        assert delivered_ids == [healthy], "a poison event must not block later events forever"
        assert bridge._cursor == healthy
        assert [item["event_id"] for item in bridge.dead_letters()] == [poison]

    asyncio.run(scenario())


def test_bridge_resumes_from_its_durable_cursor_after_a_restart(db_session):
    async def scenario():
        store = DatabasePresenceStore()
        hub = presence.PresenceHub(instance_id="stable-bridge", store=store)
        bridge = presence.PresenceBridge(hub, store, heartbeat_interval=10 ** 9)
        bridge._cursor = store.max_event_id()
        event_id = store.publish("mall", "origin-x", "update", {"message": {"type": "update", "player": {"user_id": "u"}}})
        await bridge.pump(now=1)
        assert store.resume_event_id("stable-bridge") == event_id

        restarted = presence.PresenceBridge(
            presence.PresenceHub(instance_id="stable-bridge", store=store), store, heartbeat_interval=10 ** 9
        )
        await restarted.start()
        await restarted.stop()
        assert restarted._cursor == event_id, "a restarted worker resumes instead of skipping the backlog"

        fresh = presence.PresenceBridge(
            presence.PresenceHub(instance_id="fresh-bridge", store=store), store, heartbeat_interval=10 ** 9
        )
        await fresh.start()
        await fresh.stop()
        assert fresh._cursor == store.max_event_id(), "a brand-new worker starts at the head"

    asyncio.run(scenario())


def test_delivery_journal_rows_expire_with_the_events(db_session):
    store = DatabasePresenceStore()
    event_id = store.publish("mall", "i1", "update", {"message": {}})
    store.ack_event("journal-instance", event_id, now=100.0)
    assert store.resume_event_id("journal-instance") == event_id
    assert store.prune_event_deliveries(now=120.0) == 0
    assert store.prune_event_deliveries(now=100.0 + 3600.0 + 1) == 1
    assert store.resume_event_id("journal-instance") == 0


def test_acknowledgement_failure_holds_the_cursor_without_redelivery(db_session):
    async def scenario():
        store = DatabasePresenceStore()
        hub = presence.PresenceHub(instance_id="ack-instance", store=store)
        bridge = presence.PresenceBridge(hub, store, heartbeat_interval=10 ** 9)
        bridge._cursor = store.max_event_id()
        event_id = store.publish(
            "mall", "origin-x", "update", {"message": {"type": "update", "player": {"user_id": "u"}}}
        )

        deliveries = []

        async def deliver(event):
            deliveries.append(int(event["id"]))

        hub.deliver_remote = deliver  # type: ignore[method-assign]

        original_ack = store.ack_event
        remaining_failures = {"n": 1}

        def flaky_ack(instance_id, acked_event_id, now=None):
            if remaining_failures["n"]:
                remaining_failures["n"] -= 1
                raise RuntimeError("journal unavailable")
            return original_ack(instance_id, acked_event_id, now)

        store.ack_event = flaky_ack  # type: ignore[method-assign]

        first = await bridge.pump(now=1)
        assert first["delivered"] == 0
        assert bridge._cursor < event_id, "the cursor must never advance past an unacknowledged event"
        assert store.resume_event_id("ack-instance") == 0

        second = await bridge.pump(now=2)
        assert second["delivered"] == 1
        assert bridge._cursor == event_id
        assert store.resume_event_id("ack-instance") == event_id
        assert deliveries == [event_id], "a held acknowledgement retries only the ack, not the delivery"

    asyncio.run(scenario())


def test_delivery_identity_survives_a_process_restart_with_an_ephemeral_hub_id(db_session, monkeypatch):
    import socket

    async def scenario():
        monkeypatch.delenv("ORVYNE_INSTANCE_ID", raising=False)
        monkeypatch.delenv("ORVYNE_DELIVERY_ID", raising=False)
        monkeypatch.delenv("ORVYNE_PORT", raising=False)
        monkeypatch.delenv("PORT", raising=False)
        store = DatabasePresenceStore()

        first_hub = presence.PresenceHub()
        first = presence.PresenceBridge(first_hub, store, heartbeat_interval=10 ** 9)
        first._cursor = store.max_event_id()
        event_id = store.publish(
            "mall", "origin-x", "update", {"message": {"type": "update", "player": {"user_id": "u"}}}
        )
        await first.pump(now=1)
        assert store.resume_event_id(first._delivery_id) == event_id

        # The process restarts: the hub id is new, the logical consumer is not.
        second_hub = presence.PresenceHub()
        assert second_hub.instance_id != first_hub.instance_id
        restarted = presence.PresenceBridge(second_hub, store, heartbeat_interval=10 ** 9)
        assert restarted._delivery_id == first._delivery_id
        assert first._delivery_id.startswith(socket.gethostname())
        await restarted.start()
        await restarted.stop()
        assert restarted._cursor == event_id, "a restart must resume its journal, not start at the head"

        explicit = presence.PresenceBridge(second_hub, store, delivery_id="gateway-7")
        assert explicit._delivery_id == "gateway-7"

    asyncio.run(scenario())


def test_gateway_delivery_journals_do_not_interfere(db_session):
    async def scenario():
        store = DatabasePresenceStore()
        hub_a = presence.PresenceHub(instance_id="instance-a", store=store)
        hub_b = presence.PresenceHub(instance_id="instance-b", store=store)
        bridge_a = presence.PresenceBridge(hub_a, store, heartbeat_interval=10 ** 9)
        bridge_b = presence.PresenceBridge(hub_b, store, heartbeat_interval=10 ** 9)
        bridge_a._cursor = bridge_b._cursor = store.max_event_id()
        event_id = store.publish(
            "mall", "origin-x", "update", {"message": {"type": "update", "player": {"user_id": "u"}}}
        )

        await bridge_a.pump(now=1)
        assert store.resume_event_id("instance-a") == event_id
        assert store.resume_event_id("instance-b") == 0, "one gateway's ack must not move another's cursor"

        await bridge_b.pump(now=2)
        assert store.resume_event_id("instance-b") == event_id

    asyncio.run(scenario())


def test_fallback_store_keeps_one_event_stream_across_outage_and_recovery(db_session):
    from app.presence.store import FallbackPresenceStore

    class IndependentEventStore(DatabasePresenceStore):
        """A second transport with its own, independent event-id sequence."""

        name = "independent"

        def __init__(self) -> None:
            super().__init__()
            self.events: list[dict] = []
            self.broken = False

        def verified(self) -> bool:
            return not self.broken

        def _check(self) -> None:
            if self.broken:
                raise ConnectionError("broker down")

        def publish(self, scope, origin, kind, payload):  # type: ignore[override]
            self._check()
            event_id = len(self.events) + 1
            self.events.append({
                "id": event_id, "scope": scope, "origin": origin, "kind": kind,
                "payload": payload, "created_epoch": time.time(),
            })
            return event_id

        def read_events(self, after_id, limit=200):  # type: ignore[override]
            self._check()
            return [event for event in self.events if event["id"] > after_id][:limit]

        def max_event_id(self):  # type: ignore[override]
            self._check()
            return len(self.events)

        def prune_events(self, now=None):  # type: ignore[override]
            return 0

    primary = IndependentEventStore()
    fallback = DatabasePresenceStore()
    store = FallbackPresenceStore(primary, fallback, retry_interval=0.0)

    first = store.publish("mall", "i1", "update", {"message": {"n": 1}})
    primary.broken = True
    during_outage = store.publish("mall", "i1", "update", {"message": {"n": 2}})
    primary.broken = False
    after_recovery = store.publish("mall", "i1", "update", {"message": {"n": 3}})

    events = store.read_events(first - 1)
    assert [event["payload"]["message"]["n"] for event in events] == [1, 2, 3]
    assert [event["id"] for event in events] == [first, during_outage, after_recovery]
    assert during_outage == first + 1 and after_recovery == during_outage + 1
    assert store.max_event_id() == after_recovery
    assert primary.events == [], "events must have exactly one authoritative history"

    # Acknowledgements are keyed by the one event identity, so a resume can
    # never point at a different event that happens to share an id.
    store.ack_event("bridge-1", during_outage)
    assert store.resume_event_id("bridge-1") == during_outage
    assert [event["id"] for event in store.read_events(during_outage)] == [after_recovery]


def test_failover_takeover_reassigns_session_and_remote_owner(db_session):
    async def scenario():
        store = DatabasePresenceStore()
        hub_a = presence.PresenceHub(instance_id="instance-a", store=store)
        hub_b = presence.PresenceHub(instance_id="instance-b", store=store)
        ws = FakeSocket()
        await hub_a.join("user-one", ws, display_name="One", scope="mall")

        bridge_a = presence.PresenceBridge(hub_a, store, heartbeat_interval=0)
        bridge_b = presence.PresenceBridge(hub_b, store, heartbeat_interval=0)
        bridge_a._cursor = store.max_event_id()
        bridge_b._cursor = store.max_event_id()

        # Hub A stops heartbeating; hub B notices and adopts its session.
        later = time.time() + INSTANCE_UNHEALTHY_AFTER + 5
        result = await bridge_b.pump(now=later)
        assert result["unhealthy_instances"] >= 1
        rows = store.list_active_sessions("mall", now=later)
        assert [row["instance_id"] for row in rows] == ["instance-b"]

        # Hub A receives the takeover event: the stale socket is closed and the
        # user is tracked as remote on the adopting instance.
        await bridge_a.pump(now=later)
        assert ws.closed == 4001
        entry = hub_a._remote["user-one"]
        assert entry["player"]["instance_id"] == "instance-b"

    asyncio.run(scenario())


def test_concurrent_players_across_gateways_converge(db_session):
    async def scenario():
        store = DatabasePresenceStore()
        hub_a = presence.PresenceHub(instance_id="instance-a", store=store)
        hub_b = presence.PresenceHub(instance_id="instance-b", store=store)
        sockets: dict[str, FakeSocket] = {}

        async def join(hub, user_id):
            ws = FakeSocket()
            sockets[user_id] = ws
            await hub.join(user_id, ws, display_name=user_id, scope="mall")

        users_a = [f"a-{index}" for index in range(8)]
        users_b = [f"b-{index}" for index in range(8)]
        await asyncio.gather(
            *[join(hub_a, user_id) for user_id in users_a],
            *[join(hub_b, user_id) for user_id in users_b],
        )

        rows = store.list_sessions("mall")
        assert len(rows) == len(users_a) + len(users_b), "every concurrent join must persist exactly one session"
        owners = {row["user_id"]: row["instance_id"] for row in rows}
        assert {owners[user_id] for user_id in users_a} == {"instance-a"}
        assert {owners[user_id] for user_id in users_b} == {"instance-b"}

        bridge_a = make_bridge(hub_a, store)
        bridge_b = make_bridge(hub_b, store)

        async def move(hub, user_id):
            player = await hub.update(user_id, player_payload(user_id, x=1.0))
            await hub.publish({"type": "update", "player": player}, exclude=user_id, scope="mall", kind="update")

        await asyncio.gather(
            *[move(hub_a, user_id) for user_id in users_a],
            *[move(hub_b, user_id) for user_id in users_b],
        )
        await bridge_a.pump(now=0)
        await bridge_b.pump(now=0)

        everyone = users_a + users_b
        for user_id in everyone:
            received = [m["player"]["user_id"] for m in sockets[user_id].drain() if m.get("type") == "update"]
            assert sorted(received) == sorted(set(everyone) - {user_id}), "each player sees every other player's update exactly once"

    asyncio.run(scenario())


def test_cross_worker_chat_respects_the_delivery_filter(db_session):
    async def scenario():
        store = DatabasePresenceStore()
        hub_a = presence.PresenceHub(instance_id="instance-a", store=store)
        hub_b = presence.PresenceHub(instance_id="instance-b", store=store)
        blocked_ws, open_ws = FakeSocket(), FakeSocket()
        await hub_a.join("blocked", blocked_ws, scope="mall")
        await hub_a.join("open", open_ws, scope="mall")
        await hub_b.join("sender", FakeSocket(), scope="mall")
        hub_a.delivery_filter = lambda sender, recipient, kind: (sender, recipient) != ("sender", "blocked")
        bridge_a = make_bridge(hub_a, store)

        await hub_b.publish(
            {"type": "chat", "user_id": "sender", "message": "hi"},
            exclude="sender", scope="mall", kind="chat",
        )
        await bridge_a.pump(now=0)

        assert blocked_ws.drain() == [], "a muted/blocked sender must not reach the recipient"
        assert [message["type"] for message in open_ws.drain()] == ["chat"]

    asyncio.run(scenario())


def test_cross_worker_updates_respect_interest_radius(db_session):
    async def scenario():
        store = DatabasePresenceStore()
        hub_a = presence.PresenceHub(instance_id="instance-a", store=store)
        hub_b = presence.PresenceHub(instance_id="instance-b", store=store)
        near_ws = FakeSocket()
        await hub_a.join("near", near_ws, scope="mall")
        await hub_a.update("near", player_payload("near", x=0))
        await hub_b.join("mover", FakeSocket(), scope="mall")
        bridge_a = make_bridge(hub_a, store)

        far = await hub_b.update("mover", player_payload("mover", x=500))
        await hub_b.publish({"type": "update", "player": far}, exclude="mover", scope="mall", kind="update")
        await bridge_a.pump(now=0)
        assert near_ws.drain() == [], "updates beyond the interest radius are not delivered"

        hub_b._players["mover"].updated_at = time.time() - 30
        close = await hub_b.update("mover", player_payload("mover", x=10))
        await hub_b.publish({"type": "update", "player": close}, exclude="mover", scope="mall", kind="update")
        await bridge_a.pump(now=0)
        updates = [message for message in near_ws.drain() if message.get("type") == "update"]
        assert [message["player"]["position"]["x"] for message in updates] == [10]

    asyncio.run(scenario())


def test_activity_join_converges_after_cross_worker_cas_conflict(db_session):
    async def scenario():
        store = DatabasePresenceStore()
        hub_a = presence.PresenceHub(instance_id="instance-a", store=store)
        hub_b = presence.PresenceHub(instance_id="instance-b", store=store)
        for hub, user_id in ((hub_a, "host"), (hub_b, "guest-a"), (hub_a, "guest-b")):
            await hub.join(user_id, FakeSocket(), scope="mall")
            await hub.update(user_id, player_payload(user_id, x=0))

        started, error = await hub_a.start_activity("host", "dance_circle", "mall")
        assert error is None
        activity_id = started["activity_id"]

        joined_b, error = await hub_b.join_activity("guest-a", activity_id)
        assert error is None
        assert {p["user_id"] for p in joined_b["participants"]} == {"host", "guest-a"}

        # hub_a still holds the pre-join copy; its join must hit the CAS
        # conflict, reload the stored truth and retry instead of dropping guest-a.
        joined_a, error = await hub_a.join_activity("guest-b", activity_id)
        assert error is None
        assert {p["user_id"] for p in joined_a["participants"]} == {"host", "guest-a", "guest-b"}

        stored = store.get_activity(activity_id)
        assert stored["version"] == 3
        assert set(stored["participants"]) == {"host", "guest-a", "guest-b"}

    asyncio.run(scenario())


def test_same_user_insert_race_converges_on_the_winner(db_session, monkeypatch):
    from app import database

    store = DatabasePresenceStore()
    first = store.upsert_session(
        user_id="shared", scope="mall", instance_id="winner", display_name="Winner", state={},
    )

    reads = {"count": 0}

    class StaleReadQuery:
        def __init__(self, query):
            self._query = query

        def filter_by(self, **kwargs):
            return StaleReadQuery(self._query.filter_by(**kwargs))

        def first(self):
            if reads["count"] == 0:
                reads["count"] += 1
                return None  # this gateway read before the winner committed
            return self._query.first()

        def __getattr__(self, name):
            attr = getattr(self._query, name)
            if not callable(attr):
                return attr

            def delegated(*args, **kwargs):
                result = attr(*args, **kwargs)
                return StaleReadQuery(result) if hasattr(result, "filter_by") else result

            return delegated

    class StaleReadSession:
        def __init__(self, session):
            self._session = session

        def query(self, *args, **kwargs):
            return StaleReadQuery(self._session.query(*args, **kwargs))

        def __getattr__(self, name):
            return getattr(self._session, name)

    real_factory = database.get_db_session
    monkeypatch.setattr(database, "get_db_session", lambda: StaleReadSession(real_factory()))

    info = store.upsert_session(
        user_id="shared", scope="city", instance_id="challenger", display_name="Challenger", state={"x": 1},
    )

    assert info == {"session_id": first["session_id"], "previous_instance": "winner"}
    rows = store.list_active_sessions("city")
    assert len(rows) == 1
    assert rows[0]["session_id"] == first["session_id"]
    assert rows[0]["instance_id"] == "challenger"
    assert rows[0]["state"] == {"x": 1}


def test_bridge_records_outbox_gauges(db_session):
    from app import metrics

    async def scenario():
        store = DatabasePresenceStore()
        hub_a = presence.PresenceHub(instance_id="instance-a", store=store)
        await hub_a.join("user-one", FakeSocket(), scope="mall")
        bridge = presence.PresenceBridge(hub_a, store, heartbeat_interval=0)
        await bridge.pump(now=0)

        assert metrics.METRICS.get_gauge("orvyne_presence_outbox_backlog") == 0
        assert metrics.METRICS.get_gauge("orvyne_presence_dead_letter_events") == 0

    asyncio.run(scenario())


def test_finishing_an_activity_twice_across_workers_completes_once(db_session):
    async def scenario():
        store = DatabasePresenceStore()
        hub_a = presence.PresenceHub(instance_id="instance-a", store=store)
        hub_b = presence.PresenceHub(instance_id="instance-b", store=store)
        for hub, user_id in ((hub_a, "host"), (hub_b, "guest")):
            await hub.join(user_id, FakeSocket(), scope="mall")
            await hub.update(user_id, player_payload(user_id, x=0))

        started, error = await hub_a.start_activity("host", "dance_circle", "mall")
        assert error is None
        activity_id = started["activity_id"]
        await hub_b.join_activity("guest", activity_id)

        first, first_error, first_changed = await hub_a.finish_activity("host", activity_id)
        assert first_error is None and first_changed is True
        assert first["state"] == "complete"

        # hub_b still holds its pre-finish copy; the store row is already gone,
        # so it must not complete (or reward) the same activity a second time.
        second, second_error, second_changed = await hub_b.finish_activity("guest", activity_id)
        assert second is None
        assert second_error == "not_active"
        assert second_changed is False

    asyncio.run(scenario())


def test_restart_after_outbox_pruning_does_not_skip_reused_event_ids(db_session):
    async def scenario():
        store = DatabasePresenceStore()
        hub = presence.PresenceHub(instance_id="instance-a", store=store)
        ws = FakeSocket()
        await hub.join("user-one", ws, scope="mall")
        await hub.publish({"type": "chat", "user_id": "user-two", "text": "old"}, scope="mall", kind="chat")
        await hub.publish({"type": "chat", "user_id": "user-two", "text": "older"}, scope="mall", kind="chat")

        bridge = presence.PresenceBridge(hub, store, delivery_id="journal-1", heartbeat_interval=10 ** 9)
        bridge._cursor = 0
        await bridge.pump(now=0)
        ws.drain()
        assert store.resume_event_id("journal-1") == store.max_event_id() > 0

        # Retention deletes the whole outbox while the journal row survives
        # (a crash between the two prunes); SQLite then reuses ids from 1.
        store.prune_events(now=time.time() + 10 ** 6)
        assert store.max_event_id() == 0
        sender = presence.PresenceHub(instance_id="instance-b", store=store)
        await sender.publish({"type": "chat", "user_id": "user-two", "text": "new"}, scope="mall", kind="chat")
        assert store.max_event_id() == 1

        restarted = presence.PresenceBridge(hub, store, delivery_id="journal-1", heartbeat_interval=10 ** 9)
        assert restarted._resume_cursor() == 0, "a stale journal must not skip reused ids"
        restarted._cursor = restarted._resume_cursor()
        await restarted.pump(now=0)
        assert any(m.get("text") == "new" for m in ws.drain())

    asyncio.run(scenario())


def test_slow_consumer_is_dropped_on_cross_worker_chat(db_session):
    class SlowSocket(FakeSocket):
        async def send_json(self, message):
            await asyncio.sleep(3600)

    async def scenario():
        store = DatabasePresenceStore()
        hub_a = presence.PresenceHub(instance_id="instance-a", store=store, send_timeout=0.05)
        hub_b = presence.PresenceHub(instance_id="instance-b", store=store)
        await hub_a.join("slow", SlowSocket(), scope="mall")
        await hub_b.join("sender", FakeSocket(), scope="mall")
        bridge_a = make_bridge(hub_a, store)

        await hub_b.publish({"type": "chat", "user_id": "sender", "text": "hi"}, scope="mall", kind="chat")
        await bridge_a.pump(now=0)

        assert "slow" not in hub_a._sockets, "a peer that cannot accept a chat message is dropped, not waited on"

    asyncio.run(scenario())


def test_publish_event_retries_a_transient_store_failure(db_session):
    class FlakyStore(DatabasePresenceStore):
        def __init__(self) -> None:
            super().__init__()
            self.failures = 1

        def publish(self, scope, origin, kind, payload):  # type: ignore[override]
            if self.failures:
                self.failures -= 1
                raise RuntimeError("database is locked")
            return super().publish(scope, origin, kind, payload)

    async def scenario():
        store = FlakyStore()
        hub = presence.PresenceHub(instance_id="instance-a", store=store)
        await hub.join("user-one", FakeSocket(), scope="mall")
        before = store.max_event_id()
        await hub.publish_event("chat", "mall", {"type": "chat", "user_id": "user-one", "text": "hi"})
        assert store.max_event_id() == before + 1, "a transient lock failure must not drop the event"

    asyncio.run(scenario())


def test_publish_event_never_raises_when_the_store_is_down(db_session):
    class BrokenStore(DatabasePresenceStore):
        def publish(self, scope, origin, kind, payload):  # type: ignore[override]
            raise RuntimeError("store down")

    async def scenario():
        hub = presence.PresenceHub(instance_id="instance-a", store=BrokenStore())
        await hub.join("user-one", FakeSocket(), scope="mall")
        await hub.publish_event("chat", "mall", {"type": "chat", "user_id": "user-one", "text": "hi"})

    asyncio.run(scenario())
