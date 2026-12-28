"""Redis presence transport exercised against fakeredis.

A real Redis broker is not available in this workspace, but the adapter only
uses standard Redis commands (hashes, sets, sorted sets, counters, WATCH/MULTI
pipelines, SCAN), which fakeredis implements. This validates the Redis code
paths honestly: it is the same code a real broker drives, minus the network.
"""

from __future__ import annotations

import time

import pytest

fakeredis = pytest.importorskip("fakeredis")

from app.presence.store import (  # noqa: E402
    SESSION_TTL_SECONDS,
    DatabasePresenceStore,
    FallbackPresenceStore,
    RedisPresenceStore,
)


@pytest.fixture
def redis_store():
    store = RedisPresenceStore(url="redis://127.0.0.1:6379/0")
    store._client = fakeredis.FakeRedis(decode_responses=True)
    yield store
    store._client.flushall()


def test_redis_store_is_available_and_verified_with_a_broker(redis_store):
    assert redis_store.available() is True
    assert redis_store.verified() is True


def test_sessions_are_shared_owned_and_pruned(redis_store):
    info = redis_store.upsert_session(
        user_id="alice", scope="mall", instance_id="gw-a",
        display_name="Alice", state={"user_id": "alice", "position": {"x": 1, "y": 0, "z": 0}},
    )
    assert info["previous_instance"] is None
    rows = redis_store.list_sessions("mall")
    assert [row["user_id"] for row in rows] == ["alice"]
    assert rows[0]["state"]["position"] == {"x": 1, "y": 0, "z": 0}

    # Only the owning instance may update, and only it may heartbeat.
    assert redis_store.update_session(
        user_id="alice", instance_id="gw-a",
        state={"user_id": "alice", "position": {"x": 2, "y": 0, "z": 0}},
    ) is True
    assert redis_store.update_session(
        user_id="alice", instance_id="gw-b", state={"user_id": "alice"},
    ) is False
    assert redis_store.heartbeat("gw-a", ["alice"]) == 1
    assert redis_store.heartbeat("gw-b", ["alice"]) == 0

    stale = time.time() + SESSION_TTL_SECONDS + 5
    closed = redis_store.prune(now=stale)
    assert [row["user_id"] for row in closed] == ["alice"]
    assert redis_store.list_sessions("mall", now=stale) == []


def test_reconnect_resumes_a_recently_closed_session(redis_store):
    redis_store.upsert_session(
        user_id="bob", scope="mall", instance_id="gw-a", display_name="Bob", state={"user_id": "bob"},
    )
    assert redis_store.close_session(user_id="bob", instance_id="gw-a") is True
    recent = redis_store.recent_session("bob")
    assert recent is not None
    assert recent["closed"] is True
    assert redis_store.list_sessions("mall") == []


def test_events_are_ordered_and_resumable(redis_store):
    first = redis_store.publish("mall", "gw-a", "chat", {"text": "hi"})
    second = redis_store.publish("mall", "gw-a", "join", {"user_id": "bob"})
    assert second == first + 1
    events = redis_store.read_events(after_id=first)
    assert [event["kind"] for event in events] == ["join"]
    assert redis_store.max_event_id() == second


def test_activities_round_trip_with_cas(redis_store):
    record = {
        "activity_id": "act-1", "kind": "dance_circle", "scope": "mall",
        "participants": {"a": {}}, "created_epoch": time.time(),
    }
    assert redis_store.upsert_activity(record) == 1
    assert redis_store.upsert_activity(
        {**record, "participants": {"a": {}, "b": {}}}, expected_version=1,
    ) == 2
    assert redis_store.upsert_activity(record, expected_version=1) is None
    stored = redis_store.get_activity("act-1")
    assert set(stored["participants"]) == {"a", "b"}
    assert [row["activity_id"] for row in redis_store.list_activities("mall")] == ["act-1"]
    assert redis_store.delete_activity("act-1") is True
    assert redis_store.list_activities("mall") == []


def test_redis_scopes_isolate_homes_venues_and_studios(redis_store):
    redis_store.upsert_session(
        user_id="studio-owner", scope="studio:creation-1", instance_id="gw-a",
        display_name="Studio", state={"user_id": "studio-owner"},
    )
    redis_store.upsert_session(
        user_id="home-guest", scope="home:host-1", instance_id="gw-a",
        display_name="Guest", state={"user_id": "home-guest"},
    )
    redis_store.upsert_session(
        user_id="venue-visitor", scope="venue:museum", instance_id="gw-a",
        display_name="Visitor", state={"user_id": "venue-visitor"},
    )
    redis_store.upsert_session(
        user_id="mall-user", scope="mall", instance_id="gw-a",
        display_name="Mall", state={"user_id": "mall-user"},
    )
    assert [row["user_id"] for row in redis_store.list_sessions("mall")] == ["mall-user"]
    assert [row["user_id"] for row in redis_store.list_sessions("home:host-1")] == ["home-guest"]
    assert [row["user_id"] for row in redis_store.list_sessions("venue:museum")] == ["venue-visitor"]
    assert [row["user_id"] for row in redis_store.list_sessions("studio:creation-1")] == ["studio-owner"]
    with pytest.raises(ValueError):
        redis_store.list_sessions("home:../mall")
    with pytest.raises(ValueError):
        redis_store.publish("private", "gw-a", "chat", {"text": "no"})


def test_redis_event_delivery_is_ordered_and_duplicates_are_stable(redis_store):
    first = redis_store.publish("home:host-1", "gw-a", "update", {"n": 1})
    second = redis_store.publish("home:host-1", "gw-b", "update", {"n": 2})
    assert second > first
    once = redis_store.read_events(after_id=0, limit=200)
    twice = redis_store.read_events(after_id=0, limit=200)
    assert [event["id"] for event in once] == sorted(event["id"] for event in once)
    assert [event["payload"]["n"] for event in once] == [1, 2]
    assert [event["id"] for event in twice] == [event["id"] for event in once]
    assert redis_store.read_events(after_id=first) [0]["payload"]["n"] == 2


def test_broker_outage_degrades_to_the_database_transport(redis_store, db_session, monkeypatch):
    import redis as redis_pkg

    fallback = FallbackPresenceStore(redis_store, DatabasePresenceStore())
    fallback.upsert_session(
        user_id="carol", scope="mall", instance_id="gw-a", display_name="Carol",
        state={"user_id": "carol", "position": {"x": 0, "y": 0, "z": 0}},
    )
    assert fallback.name == "redis"

    def broker_down():
        raise redis_pkg.exceptions.ConnectionError("broker down")

    monkeypatch.setattr(redis_store, "_require", broker_down)
    fallback.upsert_session(
        user_id="dana", scope="mall", instance_id="gw-a", display_name="Dana",
        state={"user_id": "dana", "position": {"x": 1, "y": 0, "z": 0}},
    )
    assert fallback.name == "database"
    assert "dana" in {row["user_id"] for row in fallback.list_sessions("mall")}
