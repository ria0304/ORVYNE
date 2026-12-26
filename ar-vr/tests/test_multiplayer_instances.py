"""Multiplayer foundation: instances, sessions, reconnection, quality, state."""

from __future__ import annotations

import time
from datetime import timedelta

import pytest
import sqlalchemy
from app import auth, database
from app.main import app
from app.world import multiplayer
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'multiplayer.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    client = TestClient(app)
    yield client
    client.close()
    engine.dispose()


def auth_headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def _instance(db, instance_id):
    db.expire_all()
    return db.get(database.WorldInstances, instance_id)


# ── Network quality ─────────────────────────────────────────────────────────


def test_quality_assessment_adapts_update_frequency():
    excellent = multiplayer.assess_quality(20, 0.0, 2)
    poor = multiplayer.assess_quality(900, 0.4, 200)

    assert excellent["grade"] == "excellent"
    assert excellent["update_hz"] == 20
    assert not excellent["degraded"]
    assert poor["grade"] == "poor"
    assert poor["update_hz"] == 5
    assert poor["degraded"]
    assert poor["interpolation_delay_ms"] > excellent["interpolation_delay_ms"]
    # Reliability is never degraded, only cosmetics.
    assert poor["reliable_events"] is True
    assert multiplayer.assess_quality(-5, -1, -1)["grade"] == "excellent"


def test_event_priority_orders_critical_before_ambient():
    assert multiplayer.event_priority("session.leave") < multiplayer.event_priority("chat")
    assert multiplayer.event_priority("chat") < multiplayer.event_priority("movement")
    assert multiplayer.event_priority("movement") < multiplayer.event_priority("ambient")
    assert multiplayer.event_priority("unknown-kind") == 1


# ── Capacity and instance lifecycle ────────────────────────────────────────


def test_capacity_creates_reuses_and_fills_instances(db_session):
    first = multiplayer.enter(db_session, "u1", "orvyne-museum", capacity=2)
    second = multiplayer.enter(db_session, "u2", "orvyne-museum", capacity=2)
    third = multiplayer.enter(db_session, "u3", "orvyne-museum", capacity=2)

    assert first["instance"]["id"] == second["instance"]["id"]
    assert third["instance"]["id"] != first["instance"]["id"]

    report = multiplayer.destination_instances(db_session, "orvyne-museum")
    assert report["total_population"] == 3
    assert report["total_capacity"] == 4
    assert len(report["instances"]) == 2

    multiplayer.leave(db_session, "u1")
    fourth = multiplayer.enter(db_session, "u4", "orvyne-museum", capacity=2)
    assert fourth["instance"]["id"] == first["instance"]["id"]
    assert fourth["instance"]["population"] == 2


def test_private_instances_are_owner_scoped(db_session):
    one = multiplayer.enter(db_session, "u1", "orvyne-museum", kind="private", owner_id="u1", capacity=4)
    other = multiplayer.enter(db_session, "u2", "orvyne-museum", kind="private", owner_id="u2", capacity=4)

    assert one["instance"]["id"] != other["instance"]["id"]
    assert one["instance"]["kind"] == "private"
    report = multiplayer.destination_instances(db_session, "orvyne-museum")
    assert {row["owner_id"] for row in report["instances"]} == {"u1", "u2"}


def test_empty_instance_is_reaped_only_after_grace(db_session):
    joined = multiplayer.enter(db_session, "u1", "orvyne-museum")
    instance_id = joined["instance"]["id"]
    multiplayer.leave(db_session, "u1")

    now = multiplayer._now()
    assert multiplayer.reap_instances(db_session, now=now) == 0
    assert _instance(db_session, instance_id).status == "active"

    later = now + timedelta(seconds=multiplayer.EMPTY_INSTANCE_GRACE_SECONDS + 1)
    assert multiplayer.reap_instances(db_session, now=later) == 1
    assert _instance(db_session, instance_id).status == "closed"
    assert multiplayer.destination_instances(db_session, "orvyne-museum")["instances"] == []


# ── Reconnection and transitions ───────────────────────────────────────────


def test_reconnect_resumes_same_epoch_and_instance(db_session):
    first = multiplayer.enter(db_session, "u1", "orvyne-museum", capacity=4)
    row = db_session.query(database.PlayerWorldSessions).filter_by(user_id="u1").one()
    row.expires_epoch = time.time() - 10  # past TTL, inside reconnect grace
    db_session.commit()

    resumed = multiplayer.enter(db_session, "u1", "orvyne-museum", capacity=4)
    assert resumed["epoch"] == first["epoch"]
    assert resumed["instance"]["id"] == first["instance"]["id"]
    assert resumed["resumed_count"] == 1
    assert resumed["phase"] == "active"

    beat = multiplayer.heartbeat(db_session, "u1")
    assert beat["accepted"] is True


def test_cross_destination_transition_releases_old_slot(db_session):
    first = multiplayer.enter(db_session, "u1", "orvyne-museum")
    old_instance = first["instance"]["id"]

    moved = multiplayer.enter(db_session, "u1", "orvyne-beach")
    assert moved["epoch"] == first["epoch"] + 1
    assert moved["instance"]["id"] != old_instance
    assert _instance(db_session, old_instance).population == 0

    multiplayer.leave(db_session, "u1")
    new_instance = moved["instance"]["id"]
    assert _instance(db_session, new_instance).population == 0


def test_expired_session_is_released_and_new_entry_starts_fresh(db_session):
    first = multiplayer.enter(db_session, "u1", "orvyne-museum")
    row = db_session.query(database.PlayerWorldSessions).filter_by(user_id="u1").one()
    row.expires_epoch = time.time() - multiplayer.RECONNECT_GRACE_SECONDS - 5
    db_session.commit()

    multiplayer.reap_instances(db_session)
    db_session.expire_all()
    row = db_session.query(database.PlayerWorldSessions).filter_by(user_id="u1").one()
    assert row.phase == "left"

    with pytest.raises(multiplayer.SessionNotFound):
        multiplayer.snapshot(db_session, "u1")

    fresh = multiplayer.enter(db_session, "u1", "orvyne-museum")
    assert fresh["epoch"] == first["epoch"] + 1
    assert fresh["phase"] == "active"


# ── Heartbeat, reconciliation and authoritative state ─────────────────────


def test_heartbeat_acknowledges_monotonic_input_and_corrects_speed(db_session):
    multiplayer.enter(db_session, "u1", "orvyne-museum")

    first = multiplayer.heartbeat(db_session, "u1", input_sequence=5, position={"x": 0, "z": 0})
    assert first["accepted"] is True
    assert first["acked_sequence"] == 5

    duplicate = multiplayer.heartbeat(db_session, "u1", input_sequence=5)
    assert duplicate["accepted"] is False
    assert duplicate["duplicate"] is True
    assert duplicate["acked_sequence"] == 5

    ahead = multiplayer.heartbeat(db_session, "u1", input_sequence=6)
    assert ahead["accepted"] is True
    assert ahead["acked_sequence"] == 6

    # An impossible teleport within milliseconds is clamped, not trusted.
    corrected = multiplayer.heartbeat(db_session, "u1", position={"x": 400, "z": 400})
    assert corrected["reconciliation"]["correction"] is True
    assert corrected["reconciliation"]["authoritative_position"]["x"] < 400


def test_authoritative_state_rejects_stale_and_mismatched_versions(db_session):
    multiplayer.enter(db_session, "u1", "orvyne-museum")

    applied = multiplayer.apply_state(db_session, "u1", state={"door": "open"}, sequence=2)
    assert applied["accepted"] is True
    assert applied["state_version"] == 1

    stale = multiplayer.apply_state(db_session, "u1", state={"door": "closed"}, sequence=2)
    assert stale["accepted"] is False
    assert stale["reason"] == "stale"

    mismatch = multiplayer.apply_state(db_session, "u1", state={"door": "closed"}, sequence=3, state_version=0)
    assert mismatch["accepted"] is False
    assert mismatch["reason"] == "version_mismatch"
    assert mismatch["resync"] is True

    accepted = multiplayer.apply_state(db_session, "u1", state={"door": "closed"}, sequence=3, state_version=1)
    assert accepted["accepted"] is True
    assert accepted["state_version"] == 2


def test_idempotency_keys_replay_enter_and_leave(db_session):
    first = multiplayer.enter(db_session, "u1", "orvyne-museum", idempotency_key="enter:1")
    replay = multiplayer.enter(db_session, "u1", "orvyne-museum", idempotency_key="enter:1")
    assert replay["session_id"] == first["session_id"]
    assert replay["epoch"] == first["epoch"]

    left = multiplayer.leave(db_session, "u1", idempotency_key="leave:1")
    assert left["left"] is True
    again = multiplayer.leave(db_session, "u1", idempotency_key="leave:1")
    assert again == left


def test_destination_players_are_visible_across_instances(db_session):
    multiplayer.enter(db_session, "u1", "orvyne-museum", capacity=1)
    multiplayer.enter(db_session, "u2", "orvyne-museum", capacity=1)

    players = multiplayer.destination_players(db_session, "orvyne-museum")
    assert {row["user_id"] for row in players} == {"u1", "u2"}
    assert len({row["instance_id"] for row in players}) == 2

    others = multiplayer.destination_players(db_session, "orvyne-museum", exclude_user_id="u1")
    assert {row["user_id"] for row in others} == {"u2"}


def test_sanitizers_reject_booleans_and_bound_numbers():
    position = multiplayer.sanitize_position({"x": True, "y": "2", "z": None})
    assert position == {"x": 0.0, "y": 2.0, "z": 0.0}
    state = multiplayer.sanitize_state({"huge": 10**30, "ok": True, "text": "x" * 1000})
    assert state["huge"] == 1_000_000_000
    assert state["ok"] is True
    assert len(state["text"]) == 512
    with pytest.raises(multiplayer.MultiplayerError):
        multiplayer.sanitize_state(["not", "an", "object"])


def test_non_public_enter_without_owner_is_scoped_to_caller(db_session):
    joined = multiplayer.enter(db_session, "u1", "orvyne-museum", kind="private")
    assert joined["instance"]["kind"] == "private"
    instance = _instance(db_session, joined["instance"]["id"])
    assert instance.owner_id == "u1"


def test_new_epoch_clears_previous_shared_state(db_session):
    multiplayer.enter(db_session, "u1", "orvyne-museum")
    multiplayer.apply_state(db_session, "u1", state={"door": "open"}, sequence=1)
    multiplayer.leave(db_session, "u1")
    multiplayer.enter(db_session, "u1", "orvyne-museum")

    fresh = multiplayer.snapshot(db_session, "u1")
    assert fresh["authoritative_state"] == {}
    member = db_session.query(database.WorldInstanceMembers).filter_by(user_id="u1").one()
    assert "authoritative" not in (member.state or {})


def test_lag_compensation_rewinds_to_past_position(db_session):
    multiplayer.enter(db_session, "u1", "orvyne-museum")
    member = db_session.query(database.WorldInstanceMembers).filter_by(user_id="u1").one()
    state = dict(member.state or {})
    state["history"] = [
        {"at_epoch": 100.0, "position": {"x": 1, "z": 1}},
        {"at_epoch": 200.0, "position": {"x": 5, "z": 5}},
    ]
    assert multiplayer.rewind_position(state, 150.0) == {"x": 1, "z": 1}
    assert multiplayer.rewind_position(state, 250.0) == {"x": 5, "z": 5}
    assert multiplayer.rewind_position(state, 50.0) is None


# ── Instance ownership / failover ──────────────────────────────────────────


def test_instance_lease_can_fail_over_after_expiry(db_session):
    joined = multiplayer.enter(db_session, "u1", "orvyne-museum", gateway_id="gw1")
    instance_id = joined["instance"]["id"]

    assert multiplayer.claim_instance_lease(db_session, instance_id, "gw2") is False
    future = time.time() + multiplayer.INSTANCE_LEASE_SECONDS + 1
    assert multiplayer.claim_instance_lease(db_session, instance_id, "gw2", now_epoch=future) is True
    assert _instance(db_session, instance_id).gateway_id == "gw2"


def test_heartbeat_renews_lease_and_new_gateway_takes_over_after_expiry(db_session):
    joined = multiplayer.enter(db_session, "u1", "orvyne-museum", gateway_id="gw1")
    instance_id = joined["instance"]["id"]
    before = _instance(db_session, instance_id).lease_expires_epoch

    multiplayer.heartbeat(db_session, "u1", gateway_id="gw1")
    renewed = _instance(db_session, instance_id).lease_expires_epoch
    assert renewed >= before

    row = _instance(db_session, instance_id)
    row.lease_expires_epoch = time.time() - 5
    db_session.commit()

    multiplayer.heartbeat(db_session, "u1", gateway_id="gw2")
    recovered = _instance(db_session, instance_id)
    assert recovered.gateway_id == "gw2"
    assert recovered.lease_expires_epoch > time.time()
    event = (
        db_session.query(database.WorldInstanceEvents)
        .filter_by(instance_id=instance_id, kind="lease_recovered")
        .one()
    )
    assert event.detail == {"gateway_id": "gw2", "previous_gateway_id": "gw1"}


def test_enter_recovers_orphaned_instance_from_dead_gateway(db_session):
    first = multiplayer.enter(db_session, "u1", "orvyne-museum", gateway_id="gw1")
    instance_id = first["instance"]["id"]
    row = _instance(db_session, instance_id)
    row.lease_expires_epoch = time.time() - 10
    db_session.commit()

    second = multiplayer.enter(db_session, "u2", "orvyne-museum", gateway_id="gw2")
    assert second["instance"]["id"] == instance_id
    recovered = _instance(db_session, instance_id)
    assert recovered.gateway_id == "gw2"
    assert recovered.population == 2
    assert (
        db_session.query(database.WorldInstanceEvents)
        .filter_by(instance_id=instance_id, kind="lease_recovered")
        .count()
        == 1
    )


def test_recover_orphaned_instances_skips_live_leases(db_session):
    joined = multiplayer.enter(db_session, "u1", "orvyne-museum", gateway_id="gw1")
    instance_id = joined["instance"]["id"]
    live = multiplayer.recover_orphaned_instances(db_session, "gw2", commit=True)
    assert live["recovered"] == []
    assert _instance(db_session, instance_id).gateway_id == "gw1"

    row = _instance(db_session, instance_id)
    row.lease_expires_epoch = time.time() - 1
    db_session.commit()
    result = multiplayer.recover_orphaned_instances(db_session, "gw2", commit=True)
    assert result["recovered"] == [instance_id]
    assert result["recovered_count"] == 1
    assert _instance(db_session, instance_id).gateway_id == "gw2"


# ── HTTP surface ───────────────────────────────────────────────────────────


def test_multiplayer_http_lifecycle(isolated_client):
    headers = auth_headers("mp-user")

    entered = isolated_client.post(
        "/api/world/multiplayer/sessions/enter",
        headers=headers,
        json={"destination_id": "orvyne-museum", "capacity": 8, "position": {"x": 1, "z": 2}},
    )
    assert entered.status_code == 200, entered.text
    session = entered.json()
    assert session["phase"] == "active"
    assert session["instance"]["capacity"] == 8

    beat = isolated_client.post(
        "/api/world/multiplayer/sessions/heartbeat",
        headers=headers,
        json={
            "input_sequence": 3,
            "position": {"x": 2, "z": 3},
            "quality": {"latency_ms": 700, "packet_loss": 0.3, "jitter_ms": 150},
        },
    )
    assert beat.status_code == 200, beat.text
    assert beat.json()["quality"]["grade"] == "poor"
    assert beat.json()["quality"]["degraded"] is True

    state = isolated_client.post(
        "/api/world/multiplayer/sessions/state",
        headers=headers,
        json={"state": {"lights": "dim"}, "sequence": 1},
    )
    assert state.status_code == 200, state.text
    assert state.json()["accepted"] is True

    current = isolated_client.get("/api/world/multiplayer/sessions/current", headers=headers)
    assert current.status_code == 200
    assert current.json()["authoritative_state"] == {"lights": "dim"}
    assert current.json()["reconnect"]["resumable"] is True

    instances = isolated_client.get("/api/world/multiplayer/instances/orvyne-museum", headers=headers)
    assert instances.status_code == 200
    assert instances.json()["total_population"] == 1

    players = isolated_client.get("/api/world/multiplayer/destinations/orvyne-museum/players", headers=headers)
    assert players.status_code == 200
    # The caller is excluded from their own discovery list.
    assert players.json()["players"] == []

    left = isolated_client.post(
        "/api/world/multiplayer/sessions/leave",
        headers=headers,
        json={"reason": "logout"},
    )
    assert left.status_code == 200
    assert left.json()["left"] is True

    gone = isolated_client.post("/api/world/multiplayer/sessions/heartbeat", headers=headers, json={})
    assert gone.status_code == 404
    assert isolated_client.get("/api/world/multiplayer/sessions/current", headers=headers).status_code == 404


def test_multiplayer_routes_require_auth(isolated_client):
    assert isolated_client.post("/api/world/multiplayer/sessions/enter", json={"destination_id": "orvyne-museum"}).status_code == 401
    assert isolated_client.get("/api/world/multiplayer/sessions/current").status_code == 401


def test_party_members_prefer_the_same_public_instance(db_session):
    db_session.add(database.WorldParties(
        party_id="party-instance", leader_id="u1", name="Instance Walkers", status="active",
    ))
    db_session.add_all([
        database.WorldPartyMembers(party_id="party-instance", user_id="u1", role="leader"),
        database.WorldPartyMembers(party_id="party-instance", user_id="u2", role="member"),
    ])
    db_session.commit()

    first = multiplayer.enter(db_session, "u1", "orvyne-museum", capacity=3)
    party_instance = first["instance"]["id"]
    multiplayer.enter(db_session, "u3", "orvyne-museum", capacity=3)
    multiplayer.enter(db_session, "u4", "orvyne-museum", capacity=3)
    other = multiplayer.enter(db_session, "u5", "orvyne-museum", capacity=3)["instance"]["id"]
    assert other != party_instance
    multiplayer.leave(db_session, "u5")
    multiplayer.leave(db_session, "u4")

    joined = multiplayer.enter(db_session, "u2", "orvyne-museum", capacity=3)
    assert joined["instance"]["id"] == party_instance


def test_private_instances_are_hidden_from_other_viewers(db_session):
    multiplayer.enter(db_session, "u1", "orvyne-museum", kind="private", owner_id="u1", capacity=4)
    multiplayer.enter(db_session, "u2", "orvyne-museum", kind="private", owner_id="u2", capacity=4)

    seen_by_u1 = multiplayer.destination_instances(db_session, "orvyne-museum", viewer_user_id="u1")
    assert {row["owner_id"] for row in seen_by_u1["instances"]} == {"u1"}
    players = multiplayer.destination_players(db_session, "orvyne-museum", viewer_user_id="u1")
    assert {row["user_id"] for row in players} == {"u1"}


def test_public_instances_stay_visible_and_private_members_do_not_leak(db_session):
    multiplayer.enter(db_session, "u1", "orvyne-museum")
    multiplayer.enter(db_session, "u2", "orvyne-museum", kind="private", owner_id="u2")

    players = multiplayer.destination_players(db_session, "orvyne-museum", viewer_user_id="u3")
    assert {row["user_id"] for row in players} == {"u1"}
    report = multiplayer.destination_instances(db_session, "orvyne-museum", viewer_user_id="u3")
    assert {row["kind"] for row in report["instances"]} == {"public"}


# ── Multi-client validation scenarios ──────────────────────────────────────


def test_three_players_share_instance_see_authoritative_positions_and_resume(db_session):
    destination = "orvyne-gallery"
    joined = [
        multiplayer.enter(
            db_session, f"p{i}", destination, capacity=3, gateway_id="gw1",
            position={"x": float(i), "z": 2.0},
        )
        for i in range(3)
    ]
    instance_id = joined[0]["instance"]["id"]
    assert {row["instance"]["id"] for row in joined} == {instance_id}
    assert _instance(db_session, instance_id).population == 3

    # Re-entering the same destination resumes without consuming another slot.
    resumed = multiplayer.enter(db_session, "p0", destination, capacity=3)
    assert resumed["instance"]["id"] == instance_id
    assert resumed["instance"]["population"] == 3
    assert resumed["epoch"] == joined[0]["epoch"]
    assert resumed["resumed_count"] == 1

    p0_view = multiplayer.snapshot(db_session, "p0")
    assert {peer["user_id"] for peer in p0_view["peers"]} == {"p1", "p2"}

    # A spoofed teleport is clamped; every peer observes the authoritative
    # corrected position, not the client's claimed coordinate.
    beat = multiplayer.heartbeat(
        db_session, "p1", input_sequence=1, position={"x": 400, "z": 400},
        quality={"latency_ms": 50, "packet_loss": 0.0, "jitter_ms": 5},
    )
    authoritative = beat["reconciliation"]["authoritative_position"]
    assert beat["reconciliation"]["correction"] is True
    assert authoritative["x"] < 400
    peers = {peer["user_id"]: peer for peer in multiplayer.snapshot(db_session, "p0")["peers"]}
    assert peers["p1"]["position"] == authoritative

    multiplayer.leave(db_session, "p1")
    remaining = {peer["user_id"] for peer in multiplayer.snapshot(db_session, "p0")["peers"]}
    assert remaining == {"p2"}
    report = multiplayer.destination_instances(db_session, destination)
    assert report["total_population"] == 2


def test_simultaneous_destination_changes_do_not_leak_slots(db_session):
    first = multiplayer.enter(db_session, "swapper-a", "orvyne-museum", capacity=4)
    second = multiplayer.enter(db_session, "swapper-b", "orvyne-beach", capacity=4)
    old_museum = first["instance"]["id"]
    old_beach = second["instance"]["id"]

    moved_a = multiplayer.enter(db_session, "swapper-a", "orvyne-beach", capacity=4)
    moved_b = multiplayer.enter(db_session, "swapper-b", "orvyne-museum", capacity=4)

    assert moved_a["epoch"] == first["epoch"] + 1
    assert moved_b["epoch"] == second["epoch"] + 1
    # Swapped destinations may reuse the freshly vacated instance, but each
    # player occupies exactly one slot and no old membership is duplicated.
    assert moved_a["instance"]["id"] != moved_b["instance"]["id"]
    assert _instance(db_session, old_museum).population == 1
    assert _instance(db_session, old_beach).population == 1
    assert multiplayer.destination_instances(db_session, "orvyne-beach")["total_population"] == 1
    assert multiplayer.destination_instances(db_session, "orvyne-museum")["total_population"] == 1

    multiplayer.leave(db_session, "swapper-a")
    multiplayer.leave(db_session, "swapper-b")
    assert multiplayer.destination_instances(db_session, "orvyne-beach")["total_population"] == 0
    assert multiplayer.destination_instances(db_session, "orvyne-museum")["total_population"] == 0


def test_gateway_restart_recovers_sessions_on_every_active_instance(db_session):
    joins = [
        multiplayer.enter(db_session, f"gw-user-{i}", "orvyne-plaza", capacity=2, gateway_id="gw1")
        for i in range(3)
    ]
    instance_ids = {row["instance"]["id"] for row in joins}
    assert len(instance_ids) == 2
    multiplayer.apply_state(db_session, "gw-user-0", state={"lights": "evening"}, sequence=1)
    multiplayer.heartbeat(db_session, "gw-user-1", input_sequence=1, position={"x": 3, "z": 4})

    # Gateway gw1 crashes: every lease it owns expires.
    for instance_id in instance_ids:
        row = _instance(db_session, instance_id)
        row.lease_expires_epoch = time.time() - 10
        db_session.commit()

    recovered = multiplayer.recover_orphaned_instances(db_session, "gw2", commit=True)
    assert set(recovered["recovered"]) == instance_ids
    for instance_id in instance_ids:
        assert _instance(db_session, instance_id).gateway_id == "gw2"

    # Existing sessions and their authoritative state survive the restart.
    state = multiplayer.snapshot(db_session, "gw-user-0")
    assert state["phase"] == "active"
    assert state["authoritative_state"] == {"lights": "evening"}
    beat = multiplayer.heartbeat(db_session, "gw-user-0", gateway_id="gw2", input_sequence=2)
    assert beat["accepted"] is True
    assert _instance(db_session, state["instance"]["id"]).gateway_id == "gw2"


def test_network_degradation_recovers_and_is_visible_to_peers(db_session):
    multiplayer.enter(db_session, "net-a", "orvyne-museum", capacity=4)
    multiplayer.enter(db_session, "net-b", "orvyne-museum", capacity=4)

    poor = multiplayer.heartbeat(
        db_session, "net-a", input_sequence=1,
        quality={"latency_ms": 900, "packet_loss": 0.4, "jitter_ms": 180},
    )
    assert poor["quality"]["grade"] == "poor"
    assert poor["quality"]["degraded"] is True
    assert poor["quality"]["update_hz"] <= 5
    peers = {p["user_id"]: p for p in multiplayer.snapshot(db_session, "net-b")["peers"]}
    assert peers["net-a"]["quality_grade"] == "poor"

    recovered = multiplayer.heartbeat(
        db_session, "net-a", input_sequence=2,
        quality={"latency_ms": 25, "packet_loss": 0.0, "jitter_ms": 3},
    )
    assert recovered["quality"]["grade"] == "excellent"
    assert recovered["quality"]["degraded"] is False
    assert recovered["quality"]["update_hz"] == 20
    peers = {p["user_id"]: p for p in multiplayer.snapshot(db_session, "net-b")["peers"]}
    assert peers["net-a"]["quality_grade"] == "excellent"


def test_expired_member_is_reaped_from_three_player_instance_and_slot_reused(db_session):
    multiplayer.enter(db_session, "exp-1", "orvyne-museum", capacity=3)
    multiplayer.enter(db_session, "exp-2", "orvyne-museum", capacity=3)
    multiplayer.enter(db_session, "exp-3", "orvyne-museum", capacity=3)

    session = db_session.query(database.PlayerWorldSessions).filter_by(user_id="exp-1").one()
    session.expires_epoch = time.time() - multiplayer.RECONNECT_GRACE_SECONDS - 5
    db_session.commit()

    multiplayer.reap_instances(db_session)
    db_session.expire_all()
    assert db_session.query(database.PlayerWorldSessions).filter_by(user_id="exp-1").one().phase == "left"
    assert multiplayer.destination_instances(db_session, "orvyne-museum")["total_population"] == 2
    peers = {p["user_id"] for p in multiplayer.snapshot(db_session, "exp-2")["peers"]}
    assert peers == {"exp-3"}

    replacement = multiplayer.enter(db_session, "exp-4", "orvyne-museum", capacity=3)
    assert replacement["instance"]["population"] == 3
