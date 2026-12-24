"""NPC runtime: gateway leases, idempotency, scheduler and developer tools."""

from __future__ import annotations

from app.npc import devtools as npc_devtools
from app.npc import life as npc_life
from app.npc import presence as npc_presence
from app.npc import runtime as npc_runtime
from app.npc import story as npc_story


def _npc(db, npc_id="lumi"):
    npc = npc_life.load_or_create(db, npc_id)
    npc_story.ensure_reputation(npc)
    npc_story.ensure_story(npc)
    return npc


# ── Leases ─────────────────────────────────────────────────────────────

def test_lease_can_be_acquired_renewed_and_released(db_session):
    npc = _npc(db_session)
    acquired = npc_runtime.acquire_lease(db_session, npc.npc_id, "gateway-a", now=100.0, ttl=30)
    assert acquired["acquired"] is True
    assert acquired["owner"] == "gateway-a"
    renewed = npc_runtime.renew_lease(db_session, npc.npc_id, "gateway-a", now=110.0, ttl=30)
    assert renewed["renewed"] is True
    assert npc_runtime.lease_status(db_session, npc.npc_id, now=120.0)["active"] is True
    released = npc_runtime.release_lease(db_session, npc.npc_id, "gateway-a")
    assert released["released"] is True
    assert npc_runtime.lease_status(db_session, npc.npc_id, now=120.0)["active"] is False


def test_competing_gateway_is_locked_out_until_expiry(db_session):
    npc = _npc(db_session)
    assert npc_runtime.acquire_lease(db_session, npc.npc_id, "gateway-a", now=100.0, ttl=30)["acquired"] is True
    blocked = npc_runtime.acquire_lease(db_session, npc.npc_id, "gateway-b", now=110.0, ttl=30)
    assert blocked["acquired"] is False
    assert blocked["owner"] == "gateway-a"
    takeover = npc_runtime.acquire_lease(db_session, npc.npc_id, "gateway-b", now=131.0, ttl=30)
    assert takeover["acquired"] is True
    assert takeover["owner"] == "gateway-b"


def test_same_gateway_can_reacquire_its_lease(db_session):
    npc = _npc(db_session)
    npc_runtime.acquire_lease(db_session, npc.npc_id, "gateway-a", now=100.0)
    again = npc_runtime.acquire_lease(db_session, npc.npc_id, "gateway-a", now=105.0)
    assert again["acquired"] is True


# ── Idempotency ───────────────────────────────────────────────────────

def test_idempotent_action_executes_once(db_session):
    npc = _npc(db_session)
    calls = {"count": 0}

    def charge():
        calls["count"] += 1
        return {"charged": 10}

    first = npc_runtime.run_idempotent(npc, "purchase-42", charge)
    second = npc_runtime.run_idempotent(npc, "purchase-42", charge)
    assert first["replayed"] is False
    assert second["replayed"] is True
    assert second["result"] == {"charged": 10}
    assert calls["count"] == 1


def test_idempotency_log_is_bounded(db_session):
    npc = _npc(db_session)
    for index in range(npc_runtime.MAX_IDEMPOTENT_KEYS + 20):
        npc_runtime.run_idempotent(npc, f"action-{index}", lambda index=index: {"index": index})
    assert len(npc_runtime.action_log(npc)) == npc_runtime.MAX_IDEMPOTENT_KEYS


# ── Scheduler ────────────────────────────────────────────────────────

def test_plan_tick_respects_budget_and_prioritises_important_npcs(db_session):
    important = _npc(db_session, "lumi")
    minor = _npc(db_session, "orin")
    reputation = dict(important.reputation)
    reputation["self"] = {**reputation["self"], "standing": 1.0}
    important.reputation = reputation
    for index in range(10):
        npc_life.apply_social_event(important, f"friend-{index}", "help", now=1.0)
    minor_reputation = dict(minor.reputation)
    minor_reputation["self"] = {**minor_reputation["self"], "standing": 0.0}
    minor.reputation = minor_reputation
    selected = npc_runtime.plan_tick([minor, important], now=5.0, budget=1)
    assert selected == ["lumi"]
    assert npc_runtime.plan_tick([minor, important], now=5.0, budget=1) == selected


def test_simulate_batch_is_bounded_and_advances_selected(db_session):
    states = [_npc(db_session, npc_id) for npc_id in ("lumi", "orin", "mia", "sora", "noor")]
    outcome = npc_runtime.simulate_batch(states, now=3.0, budget=2)
    assert len(outcome["selected"]) == 2
    assert outcome["total_steps"] > 0
    for result in outcome["results"]:
        state = next(state for state in states if state.npc_id == result["npc_id"])
        assert state.simulated_until == 3.0


def test_adaptive_interval_is_shorter_for_important_npcs():
    assert npc_runtime.adaptive_interval(0.9) < npc_runtime.adaptive_interval(0.1)


# ── Developer tools ─────────────────────────────────────────────────

def test_detect_stuck_flags_invalid_state(db_session):
    npc = _npc(db_session)
    healthy = npc_runtime.detect_stuck(npc, now=1.0)
    assert healthy["stuck"] is False
    npc.mood = 5.0
    needs = dict(npc.needs)
    needs["energy"] = 4.0
    npc.needs = needs
    broken = npc_runtime.detect_stuck(npc, now=20.0)
    assert broken["stuck"] is True
    assert "invalid-mood" in broken["issues"]
    assert "invalid-need" in broken["issues"]


def test_detect_duplicates_finds_identical_personalities(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    second.personality = dict(first.personality)
    db_session.flush()
    duplicates = npc_runtime.detect_duplicates(db_session)
    assert any({"lumi", "orin"} <= set(group["npc_ids"]) for group in duplicates)


def test_decision_replay_matches_the_recorded_decision(db_session):
    npc = _npc(db_session)
    npc_life.decide(npc, now=1.0)
    replay = npc_runtime.replay_decision(npc, now=1.0)
    assert replay["matches_recorded"] is True
    assert replay["recorded"]["activity"] == npc.current_activity


def test_inspection_payload_combines_every_subsystem(db_session):
    npc = _npc(db_session)
    payload = npc_runtime.inspect_npc(npc, now=1.0)
    assert set(payload) >= {"life", "society", "story", "world", "stuck", "importance", "metrics", "actions"}
    assert 0.0 <= payload["importance"] <= 1.0


def test_metrics_round_trip(db_session):
    npc = _npc(db_session)
    npc_runtime.record_metric(npc, "tick_ms", 12.5)
    npc_runtime.record_metric(npc, "decisions", 3)
    assert npc_runtime.metrics_summary(npc) == {"tick_ms": 12.5, "decisions": 3}


def test_lease_guarded_simulation_runs_on_one_gateway(db_session):
    _npc(db_session)
    npc_runtime.acquire_lease(db_session, "lumi", "gateway-a", now=100.0)
    blocked = npc_runtime.simulate_with_lease(db_session, "lumi", "gateway-b", now=101.0, game_time=1.0)
    assert blocked["simulated"] is False
    assert blocked["owner"] == "gateway-a"
    allowed = npc_runtime.simulate_with_lease(db_session, "lumi", "gateway-a", now=102.0, game_time=1.0)
    assert allowed["simulated"] is True
    assert allowed["version"] >= 1
    assert npc_runtime.lease_status(db_session, "lumi", now=102.0)["active"] is False


# ── Multi-gateway consistency ────────────────────────────────────────

def test_presence_is_distributed_and_expires(db_session):
    npc = _npc(db_session)
    npc_presence.presence_update(npc, "gateway-a", now=100.0, region="centre", ttl=30)
    npc_presence.presence_update(npc, "gateway-b", now=105.0, region="outer", ttl=30)
    present = npc_presence.presence_list(npc, now=110.0)
    assert [entry["gateway"] for entry in present] == ["gateway-a", "gateway-b"]
    later = npc_presence.presence_list(npc, now=132.0)
    assert [entry["gateway"] for entry in later] == ["gateway-b"]


def test_gateway_handoff_requires_ownership(db_session):
    npc = _npc(db_session)
    npc_runtime.acquire_lease(db_session, npc.npc_id, "gateway-a", now=100.0, ttl=60)
    refused = npc_presence.handoff_npc(db_session, npc.npc_id, from_gateway="gateway-b", to_gateway="gateway-c", now=110.0)
    assert refused["handed_off"] is False
    moved = npc_presence.handoff_npc(db_session, npc.npc_id, from_gateway="gateway-a", to_gateway="gateway-b", now=110.0)
    assert moved["handed_off"] is True
    assert npc_runtime.lease_status(db_session, npc.npc_id, now=110.0)["owner"] == "gateway-b"


def test_region_handoff_is_recorded(db_session):
    npc = _npc(db_session)
    npc.current_place = "lane"
    assert npc_presence.region_of("lane") == "centre"
    outcome = npc_presence.handoff_region(npc, "riverside", now=1.0)
    assert outcome["crossing"] is True
    assert outcome["to"] == "outer"
    assert npc.runtime["region_history"][-1]["destination"] == "riverside"
    same = npc_presence.handoff_region(npc, "plaza", now=2.0)
    assert same["crossing"] is False


def test_state_conflict_resolution_and_merge():
    local = {
        "version": 2, "simulated_until": 5.0,
        "memories": [{"id": "a"}, {"id": "b"}],
        "relationships": {"x": {"trust": 0.9, "affection": 0.1, "interactions": 2, "kind": "friend"}},
        "history": [{"day": 1}],
    }
    remote = {
        "version": 1, "simulated_until": 9.0,
        "memories": [{"id": "b"}, {"id": "c"}],
        "relationships": {"x": {"trust": 0.2, "affection": 0.8, "interactions": 1, "kind": "stranger"}, "y": {"trust": 0.4}},
        "history": [{"day": 2}],
    }
    assert npc_presence.resolve_state_conflict(local, remote)["winner"] == "local"
    tied = {**local, "version": 7}
    newer_remote = {**remote, "version": 7, "simulated_until": 12.0}
    assert npc_presence.resolve_state_conflict(tied, newer_remote) == {
        "winner": "remote", "reason": "simulated_until", "version": 7,
    }
    merged = npc_presence.merge_states(local, remote)
    assert {memory["id"] for memory in merged["memories"]} == {"a", "b", "c"}
    assert merged["relationships"]["x"] == {
        "trust": 0.9, "affection": 0.8, "interactions": 2, "kind": "friend",
    }
    assert "y" in merged["relationships"]
    assert len(merged["history"]) == 2


def test_shared_movement_state_is_synchronised(db_session):
    primary = _npc(db_session, "lumi")
    replica = _npc(db_session, "lumi-copy")
    primary.current_place = "cafe"
    primary.current_activity = "eat"
    primary.movement = {"journey": {"destination": "cafe"}, "arrivals": []}
    outcome = npc_presence.sync_movement(primary, replica)
    assert outcome["synced"] is True
    assert replica.current_place == "cafe"
    assert replica.current_activity == "eat"
    assert replica.movement["journey"]["destination"] == "cafe"


def test_reconnect_recovery_takes_over_a_stale_lease(db_session):
    npc = _npc(db_session)
    npc_runtime.acquire_lease(db_session, npc.npc_id, "crashed-gateway", now=100.0, ttl=10)
    outcome = npc_presence.recover_simulation(
        db_session, npc.npc_id, "gateway-b", game_time=2.0, now=200.0,
    )
    assert outcome["recovered"] is True
    assert outcome["stale_owner"] == "crashed-gateway"
    assert outcome["simulated"] is True
    fresh = npc_life.load_or_create(db_session, npc.npc_id)
    assert fresh.simulated_until == 2.0


# ── Event sourcing and developer tools ──────────────────────────────

def test_event_stream_can_be_published_and_applied(db_session):
    npc = _npc(db_session)
    first = npc_devtools.publish_event(npc, {"type": "activity", "payload": {"activity": "work", "place": "studio"}}, now=1.0)
    second = npc_devtools.publish_event(npc, {"type": "mood", "payload": {"mood": 0.4}}, now=1.1)
    assert (first["seq"], second["seq"]) == (1, 2)
    pending = npc_devtools.consume_events(npc, since=1)
    assert [event["seq"] for event in pending] == [2]
    applied = npc_devtools.apply_pending_events(npc, handlers={
        "activity": lambda state, payload: payload["activity"],
        "mood": lambda state, payload: payload["mood"],
    })
    assert [entry["result"] for entry in applied["applied"]] == ["work", 0.4]


def test_snapshot_and_replay_reconstruct_the_past(db_session):
    npc = _npc(db_session)
    npc.current_activity = "idle"
    snapshot = npc_devtools.snapshot_state(npc)
    npc_devtools.publish_event(npc, {"type": "activity", "payload": {"activity": "work", "place": "studio"}}, now=1.0)
    npc_devtools.publish_event(npc, {"type": "version", "payload": {"version": 9}}, now=1.1)
    replay = npc_devtools.replay_from_snapshot(snapshot, npc_devtools.event_history(npc))
    assert replay["applied"] == 2
    assert replay["view"]["current_activity"] == "work"
    assert replay["view"]["version"] == 9
    npc.version = 5
    assert npc_devtools.restore_snapshot(npc, {**snapshot, "version": 4})["restored"] is False
    assert npc_devtools.restore_snapshot(npc, {**snapshot, "version": 5})["restored"] is True


def test_ai_budget_is_daily_and_consumed(db_session):
    npc = _npc(db_session)
    assert npc_devtools.consume_ai_budget(npc, now=1.1, limit=2)["allowed"] is True
    assert npc_devtools.consume_ai_budget(npc, now=1.2, limit=2)["allowed"] is True
    exhausted = npc_devtools.consume_ai_budget(npc, now=1.3, limit=2)
    assert exhausted["allowed"] is False
    assert exhausted["reason"] == "budget-exhausted"
    tomorrow = npc_devtools.ai_budget(npc, now=2.1, limit=2)
    assert tomorrow["remaining"] == 2


def test_cache_and_rate_limits(db_session):
    npc = _npc(db_session)
    npc_devtools.cache_set(npc, "reply:hello", {"text": "hi"}, now=1.0, ttl_days=1.0)
    assert npc_devtools.cache_get(npc, "reply:hello", now=1.5)["value"] == {"text": "hi"}
    assert npc_devtools.cache_get(npc, "reply:hello", now=2.5)["hit"] is False
    assert npc_devtools.rate_limit(npc, "dialogue", now=100.0, limit=2)["allowed"] is True
    assert npc_devtools.rate_limit(npc, "dialogue", now=101.0, limit=2)["allowed"] is True
    blocked = npc_devtools.rate_limit(npc, "dialogue", now=102.0, limit=2)
    assert blocked["allowed"] is False
    assert npc_devtools.rate_limit(npc, "dialogue", now=161.0, limit=2)["allowed"] is True


def test_schedule_inspection_and_health_report(db_session):
    npc = _npc(db_session)
    schedule = npc_devtools.inspect_schedule(npc, now=0.5, hours=24.0)
    assert schedule["segments"]
    assert all("activity" in segment for segment in schedule["segments"])
    health = npc_devtools.health_report(db_session, now=1.0)
    assert health["npcs"] >= 1
    assert health["healthy"] is True
    npc.current_activity = "not-an-activity"
    assert npc_runtime.detect_stuck(npc, now=1.0)["stuck"] is True


def test_consistency_check_finds_divergent_copies(db_session):
    from types import SimpleNamespace

    first = SimpleNamespace(npc_id="lumi", version=3, current_activity="work", current_place="cafe", mood=0.4)
    second = SimpleNamespace(npc_id="lumi", version=4, current_activity="sleep", current_place="home", mood=0.1)
    report = npc_devtools.consistency_check([first, second])
    assert report["consistent"] is False
    assert report["divergent"][0]["npc_id"] == "lumi"
    same = npc_devtools.consistency_check([first, first])
    assert same["consistent"] is True


def test_metrics_and_load_test(db_session):
    npc = _npc(db_session)
    measured = npc_devtools.measure(npc, "decide", lambda: npc_life.decide(npc, now=0.5))
    assert measured["elapsed_ms"] >= 0.0
    assert npc_runtime.metrics_summary(npc)["timings"]["decide"]
    load = npc_devtools.load_test([npc], now=2.0, budget=2, rounds=2)
    assert load["steps"] > 0
    assert load["npcs"] == 1
    assert len(load["rounds"]) == 2


# ── Background simulation tick ───────────────────────────────────────

def test_background_tick_advances_npcs_under_leases(db_session):
    _npc(db_session, "lumi")
    _npc(db_session, "ines")

    outcome = npc_runtime.run_npc_tick(db_session, "gateway-a", now=100.0, budget=8)
    assert set(outcome["selected"]) == {"lumi", "ines"}
    assert outcome["simulated"] == 2
    for npc_id in ("lumi", "ines"):
        assert npc_life.load_or_create(db_session, npc_id).simulated_until == 100.0

    # Another gateway holds lumi's lease: this gateway must skip it and still
    # advance everyone else.
    npc_runtime.acquire_lease(db_session, "lumi", "gateway-b", now=101.0, ttl=60)
    again = npc_runtime.run_npc_tick(db_session, "gateway-a", now=102.0, budget=8)
    skipped = {row["npc_id"] for row in again["results"] if not row.get("simulated")}
    assert skipped == {"lumi"}
    assert npc_life.load_or_create(db_session, "ines").simulated_until == 102.0


def test_background_tick_job_is_registered_and_budgeted(db_session):
    from app import job_worker

    assert npc_runtime.NPC_TICK_JOB in job_worker._HANDLERS
    for index in range(5):
        _npc(db_session, f"npc-{index}")
    outcome = npc_runtime.handle_npc_tick(
        db_session, {"gateway_id": "gateway-a", "now": 50.0, "budget": 2},
    )
    assert len(outcome["selected"]) == 2
    assert outcome["simulated"] == 2


def test_npc_tick_batches_page_through_a_larger_population(db_session):
    for index in range(8):
        npc_life.load_or_create(db_session, f"crowd-{index}")
    db_session.commit()

    first = npc_runtime.run_npc_tick(
        db_session, "gateway-a", now=100.0, budget=2, max_batches=2,
    )
    assert first["batches"] == 2
    assert len(first["selected"]) == 4
    assert first["simulated"] == 4
    assert first["remaining_due"] == 4

    second = npc_runtime.run_npc_tick(
        db_session, "gateway-a", now=100.0, budget=2, max_batches=4,
    )
    assert second["simulated"] == 4
    assert second["remaining_due"] == 0
    advanced = {
        row.npc_id: row.simulated_until
        for row in db_session.query(npc_life.database.NpcLifeState).all()
    }
    assert set(advanced) == {f"crowd-{index}" for index in range(8)}
    assert all(value == 100.0 for value in advanced.values())


def test_npc_tick_time_and_batch_bounds_stop_the_sweep(db_session):
    for index in range(6):
        npc_life.load_or_create(db_session, f"bounded-{index}")
    db_session.commit()

    outcome = npc_runtime.run_npc_tick(
        db_session, "gateway-a", now=100.0, budget=1, max_batches=2,
    )
    assert outcome["batches"] == 2
    assert outcome["simulated"] == 2
    assert outcome["remaining_due"] == 4

    zero_time = npc_runtime.run_npc_tick(
        db_session, "gateway-a", now=100.0, budget=2, max_batches=8, max_seconds=0.0,
    )
    assert zero_time["batches"] == 0
    assert zero_time["simulated"] == 0


def test_single_npc_tick_job_advances_by_requested_hours(db_session):
    from app import job_worker

    _npc(db_session, "lumi")
    assert npc_runtime.NPC_SINGLE_TICK_JOB in job_worker._HANDLERS

    outcome = npc_runtime.handle_single_npc_tick(
        db_session, {"npc_id": "lumi", "duration_hours": 24},
    )
    assert outcome["simulated"] is True
    assert npc_life.load_or_create(db_session, "lumi").simulated_until == 1.0


def test_background_tick_advances_npc_society_and_business(db_session):
    from app.npc import society as npc_society

    npc = _npc(db_session, "society-runner")
    npc_society.ensure_society(npc)
    opened = npc_society.open_business(npc, name="Runner Tea", kind="cafe", day=0.0, capital=40.0)
    assert opened["opened"] is True
    db_session.commit()

    outcome = npc_runtime.run_npc_tick(db_session, "gateway-a", now=4.0, budget=2)
    assert outcome["simulated"] == 1
    db_session.expire_all()
    advanced = npc_life.load_or_create(db_session, "society-runner")
    assert int((advanced.finances or {}).get("last_society_day", 0)) >= 4
    business = (advanced.career or {}).get("business") or {}
    assert business
    assert float(business.get("revenue_total", 0.0)) > 0.0


# ── Shared game clock ────────────────────────────────────────────────

def test_world_game_time_follows_the_shared_clock_not_the_epoch(db_session):
    from datetime import datetime, timedelta, timezone

    from app import database

    assert npc_runtime.world_game_time(db_session) == 0.0
    row = database.WorldStates(user_id="clock-owner")
    row.game_clock_anchor_at = datetime.now(timezone.utc) - timedelta(seconds=240 * 5 + 84)
    db_session.add(row)
    db_session.commit()

    moment = npc_runtime.world_game_time(db_session)
    # 5 game days, not ~20,000 (the epoch expressed in days).
    assert 5.0 <= moment < 6.0


def test_background_tick_defaults_to_game_time_for_simulation(db_session):
    from datetime import datetime, timedelta, timezone

    from app import database

    row = database.WorldStates(user_id="clock-owner")
    row.game_clock_anchor_at = datetime.now(timezone.utc) - timedelta(seconds=240 * 3 + 84)
    db_session.add(row)
    _npc(db_session, "clocked")
    db_session.commit()

    outcome = npc_runtime.run_npc_tick(db_session, "gateway-a", budget=4)
    assert 3.0 <= outcome["now"] < 4.0
    assert npc_life.load_or_create(db_session, "clocked").simulated_until == round(outcome["now"], 5)


def test_lease_simulation_discards_its_work_on_a_version_conflict(db_session, monkeypatch):
    _npc(db_session, "fenced")
    db_session.commit()

    def conflicting_save(db, state, **kwargs):
        raise npc_life.NpcLifeConflict("simulated race with an unleased writer")

    # The row-level conflict itself is covered in test_npc_life; here the
    # runtime must discard the simulation instead of overwriting.
    monkeypatch.setattr(npc_runtime.npc_life, "save", conflicting_save)
    outcome = npc_runtime.simulate_with_lease(db_session, "fenced", "gateway-a", game_time=5.0)
    assert outcome["simulated"] is False
    assert outcome["reason"] == "version-conflict"


# ── World environment and events feed NPC reactions ─────────────────────

def _memories_about(db, npc_id, needle):
    state = npc_life.load_or_create(db, npc_id)
    return [
        m for m in state.memories
        if m.get("kind") == "event" and needle in str(m.get("content", "")).lower()
    ]


def test_tick_reacts_to_world_weather_changes_once_per_transition(db_session):
    from app import database

    world = database.WorldStates(user_id="weather-owner", weather="storm")
    db_session.add(world)
    _npc(db_session, "stormy")
    db_session.commit()

    first = npc_runtime.run_npc_tick(db_session, "gateway-a", now=4.0, budget=4)
    assert first["weather"] == "storm"
    assert first["results"][0]["environment_reactions"] == 1
    assert len(_memories_about(db_session, "stormy", "storm rolled in")) == 1

    repeated = npc_runtime.run_npc_tick(db_session, "gateway-a", now=4.2, budget=4)
    assert repeated["results"][0]["environment_reactions"] == 0
    assert len(_memories_about(db_session, "stormy", "storm rolled in")) == 1

    world = db_session.query(database.WorldStates).filter_by(user_id="weather-owner").first()
    world.weather = "clear"
    db_session.commit()
    cleared = npc_runtime.run_npc_tick(db_session, "gateway-a", now=4.4, budget=4)
    assert cleared["weather"] == "clear"
    assert cleared["results"][0]["environment_reactions"] == 1
    assert len(_memories_about(db_session, "stormy", "sky cleared")) == 1


def test_tick_reacts_to_active_world_event_and_hints_once(db_session):
    from app import database

    world = database.WorldStates(
        user_id="event-owner",
        weather="clear",
        active_event={
            "id": "festival:3", "type": "festival", "title": "A festival in the plaza",
            "place": "plaza", "active": True,
        },
        event_hints=[{"id": "hint-1", "title": "A prize was announced at the market"}],
    )
    db_session.add(world)
    _npc(db_session, "festive")
    db_session.commit()

    first = npc_runtime.run_npc_tick(db_session, "gateway-a", now=3.0, budget=4)
    assert first["results"][0]["environment_reactions"] == 2
    state = npc_life.load_or_create(db_session, "festive")
    environment = state.runtime["environment"]
    assert "festival:3" in environment["seen_events"]
    assert "hint-1" in environment["seen_events"]
    assert len(_memories_about(db_session, "festive", "festival in the plaza")) == 1
    assert len(_memories_about(db_session, "festive", "prize was announced")) == 1

    again = npc_runtime.run_npc_tick(db_session, "gateway-a", now=3.1, budget=4)
    assert again["results"][0]["environment_reactions"] == 0
    assert len(_memories_about(db_session, "festive", "festival in the plaza")) == 1
    assert len(_memories_about(db_session, "festive", "prize was announced")) == 1
