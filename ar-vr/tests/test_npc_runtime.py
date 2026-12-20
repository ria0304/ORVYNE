"""NPC runtime: gateway leases, idempotency, scheduler and developer tools."""

from __future__ import annotations

from app import npc_life, npc_runtime, npc_story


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
