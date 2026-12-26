"""NPC 2.0 life simulation: identity, memory, emotions, social graph, decisions.

Every assertion exercises real persisted state through the shared db_session;
nothing here mocks the simulation itself.
"""

from __future__ import annotations

import copy

import pytest
from app.npc import goals as npc_goals
from app.npc import habits as npc_habits
from app.npc import hobbies as npc_hobbies
from app.npc import life as npc_life
from app.npc import reactions as npc_reactions
from app.npc import relationships as npc_relationships


def _npc(db, npc_id="lumi", **kwargs):
    return npc_life.load_or_create(db, npc_id, **kwargs)


def _snapshot(state) -> dict:
    return {
        "needs": dict(state.needs),
        "emotions": dict(state.emotions),
        "memories": [dict(memory) for memory in state.memories],
        "relationships": {key: dict(value) for key, value in state.relationships.items()},
        "current_activity": state.current_activity,
        "current_place": state.current_place,
        "activity_started_at": state.activity_started_at,
        "activity_until": state.activity_until,
        "last_decision": dict(state.last_decision),
        "decision_cooldowns": dict(state.decision_cooldowns),
        "routine": copy.deepcopy(dict(state.routine)),
        "objectives": copy.deepcopy([dict(entry) for entry in state.objectives]),
        "simulated_until": state.simulated_until,
        "history": list(state.history),
        "mood": state.mood,
        "version": state.version,
    }


def _restore(state, snapshot: dict) -> None:
    for key, value in snapshot.items():
        setattr(state, key, value)


# ── Identity and personality ─────────────────────────────────────────────

def test_personality_is_reproducible_and_complete():
    first = npc_life.generate_personality("lumi")
    second = npc_life.generate_personality("lumi")
    assert first == second
    assert set(first) == set(npc_life.TRAITS)
    assert len(npc_life.TRAITS) == 20
    assert all(0.0 <= value <= 1.0 for value in first.values())
    assert first != npc_life.generate_personality("orin")


def test_identity_and_routine_are_reproducible():
    first = npc_life.generate_identity("mia")
    second = npc_life.generate_identity("mia")
    assert first == second
    routine = npc_life.generate_routine(first, npc_life.generate_personality("mia"))
    assert routine["weekday"] and routine["weekend"] and routine["holiday"]
    for plan in (routine["weekday"], routine["weekend"], routine["holiday"]):
        assert plan[0]["from"] == 0.0
        assert plan[-1]["to"] == 24.0
        for before, after in zip(plan, plan[1:]):
            assert before["to"] == after["from"]


def test_load_or_create_is_world_scoped_not_per_player(db_session):
    first = _npc(db_session)
    second = _npc(db_session)
    assert first.id == second.id
    count = db_session.query(type(first)).filter_by(npc_id="lumi").count()
    assert count == 1


# ── Routine ───────────────────────────────────────────────────────────────

def test_routine_sleeps_at_night_and_works_on_weekdays(db_session):
    npc = _npc(db_session)
    identity = dict(npc.identity)
    identity["birthday_day"] = 15
    npc.identity = identity
    night = npc_life.routine_at(npc, 3.03)  # day 3, ~00:45
    assert night["activity"] == "sleep"
    assert night["day_kind"] == "weekday"
    activities = {segment["activity"] for segment in npc.routine["weekday"]}
    assert "work" in activities


def test_routine_uses_weekend_and_holiday_plans(db_session):
    npc = _npc(db_session)
    identity = dict(npc.identity)
    identity["birthday_day"] = 3
    npc.identity = identity
    holiday = npc_life.routine_at(npc, 3.5)
    assert holiday["day_kind"] == "holiday"
    weekend = npc_life.routine_at(npc, 5.5)  # Saturday
    assert weekend["day_kind"] == "weekend"
    weekday = npc_life.routine_at(npc, 4.5)  # Tuesday, not birthday
    assert weekday["day_kind"] == "weekday"


def test_weather_moves_outdoor_plans_indoors(db_session):
    npc = _npc(db_session)
    npc._weather = "clear"
    outdoor_hours = [
        hour for hour in range(24)
        if npc_life.routine_at(npc, 3 + hour / 24.0)["place"] in npc_life.OUTDOOR_PLACES
    ]
    assert outdoor_hours, "the routine should include some outdoor time"
    npc._weather = "storm"
    for hour in outdoor_hours:
        assert npc_life.routine_at(npc, 3 + hour / 24.0)["place"] not in npc_life.OUTDOOR_PLACES


# ── Needs ────────────────���────────────────────────────────────────────────

def test_needs_decay_and_sleep_restores_energy(db_session):
    npc = _npc(db_session)
    npc.needs = {"energy": 0.5, "hunger": 0.5, "social": 0.5, "hygiene": 0.5, "fun": 0.5}
    npc_life.apply_activity_effects(npc, "idle", 4.0)
    drained = float(npc.needs["energy"])
    assert drained < 0.5
    npc_life.apply_activity_effects(npc, "sleep", 6.0)
    assert float(npc.needs["energy"]) > drained


# ── Emotions ─────────────────────────────────────────────────────────────

def test_emotion_trigger_clamps_and_decays_toward_baseline(db_session):
    npc = _npc(db_session)
    result = npc_life.trigger_emotion(npc, "anger", 5.0, reason="a rude customer", now=1.0)
    assert result["applied"] is True
    assert npc.emotions["anger"] <= 1.0
    raised = float(npc.emotions["anger"])
    for _ in range(200):
        npc_life.decay_emotions(npc, 1.0)
    baseline = npc_life.baseline_emotions(npc.personality)["anger"]
    assert float(npc.emotions["anger"]) == pytest.approx(baseline, abs=1e-3)
    assert raised > baseline


def test_emotion_recovery_never_randomly_increases(db_session):
    npc = _npc(db_session)
    npc_life.trigger_emotion(npc, "happiness", 0.5, now=0.0)
    readings = []
    for _ in range(10):
        npc_life.decay_emotions(npc, 0.5)
        readings.append(float(npc.emotions["happiness"]))
    for before, after in zip(readings, readings[1:]):
        assert after <= before + 1e-9


def test_strong_emotion_becomes_an_emotional_memory(db_session):
    npc = _npc(db_session)
    npc_life.trigger_emotion(npc, "anger", 0.9, reason="an argument at the market", now=2.0)
    emotional = [memory for memory in npc.memories if memory["kind"] == "emotional"]
    assert emotional
    assert "argument" in emotional[-1]["content"]


def test_emotional_contagion_scales_with_empathy(db_session):
    npc = _npc(db_session)
    empathy = float(npc.personality["empathy"])
    transferred = npc_life.emotional_contagion(npc, {"anger": 1.0}, hours=1.0)
    assert transferred["anger"] == pytest.approx(0.6 * empathy * 0.15, abs=1e-3)


def test_expression_can_mask_negative_emotion(db_session):
    npc = _npc(db_session)
    personality = dict(npc.personality)
    personality.update({"emotional_stability": 0.95, "honesty": 0.05, "introversion": 0.95})
    npc.personality = personality
    npc_life.trigger_emotion(npc, "fear", 0.5, now=1.0)
    expression = npc_life.express_emotion(npc)
    assert expression["felt"] == "fear"
    assert expression["hidden"] is True
    assert expression["shown"] == "composed"


# ── Memory ───────────────────────────────────────────────────────────────

def test_memory_decays_and_reinforcement_restores_strength(db_session):
    npc = _npc(db_session)
    npc_life.remember_event(npc, kind="event", content="The statue was unveiled", day=0.0)
    memory = npc.memories[0]
    weak = npc_life.memory_strength(memory, 30.0)
    assert npc_life.reinforce_memory(npc, memory["id"], now=30.0)
    strong = npc_life.memory_strength(npc.memories[0], 30.0)
    assert strong > weak
    assert npc.memories[0]["reinforcements"] == 1


def test_recall_ranks_the_relevant_memory_first(db_session):
    npc = _npc(db_session)
    npc_life.remember_event(npc, kind="event", content="The garden gate broke", day=1.0)
    npc_life.remember_event(npc, kind="event", content="Ate soup at the cafe", day=1.0)
    top = npc_life.recall(npc, "garden gate", now=1.0, limit=1)
    assert top and "garden" in top[0]["content"]


def test_private_memory_is_never_shared(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    private = npc_life.make_memory(
        kind="interaction", content="The player told me a secret", day=1.0, shareable=False,
    )
    npc_life.remember(first, private, now=1.0)
    assert npc_life.share_memory(first, second, private["id"], now=1.0) is None


def test_shared_memory_arrives_as_rumour_and_cannot_be_claimed(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    witnessed = npc_life.make_memory(
        kind="event", content="The bridge collapsed", day=1.0, shareable=True,
    )
    npc_life.remember(first, witnessed, now=1.0)
    copied = npc_life.share_memory(first, second, witnessed["id"], now=2.0)
    assert copied is not None
    assert copied["source"] == "rumour"
    assert copied["experienced"] is False
    assert copied["told_by"] == "lumi"
    description = npc_life.describe_memory(copied)
    assert description.startswith("I heard")
    assert "collapsed" in description


def test_describe_memory_distinguishes_witnessed_from_rumour():
    witnessed = npc_life.make_memory(kind="event", content="The lanterns came on", day=1.0)
    assert npc_life.describe_memory(witnessed) == "The lanterns came on"
    rumour = {**witnessed, "source": "rumour"}
    assert npc_life.describe_memory(rumour).startswith("I heard")


def test_summarization_merges_faded_clusters(db_session):
    npc = _npc(db_session)
    ids = []
    for index in range(4):
        result = npc_life.remember_event(
            npc, kind="episodic", content=f"small thing {index}", day=0.0, importance=0.1,
        )
        ids.append(result["memory_id"])
    summaries = npc_life.summarize_memories(npc, now=10.0, min_age_days=2.0, group_size=3)
    assert summaries
    remaining = {memory["id"] for memory in npc.memories}
    assert not (set(ids) & remaining)
    assert summaries[0]["summary_of"]


def test_memory_store_is_bounded(db_session):
    npc = _npc(db_session)
    for index in range(npc_life.MAX_MEMORIES + 40):
        npc_life.remember_event(npc, kind="episodic", content=f"moment {index}", day=float(index) * 0.01)
    assert len(npc.memories) <= npc_life.MAX_MEMORIES


# ── Relationships ───────────────────────────────────────────────────────

def test_repeated_help_builds_friendship_and_betrayal_ends_it(db_session):
    npc = _npc(db_session)
    for index in range(10):
        npc_life.apply_social_event(npc, "orin", "help", now=float(index))
    assert npc.relationships["orin"]["kind"] in ("friend", "close_friend")
    for index in range(10):
        npc_life.apply_social_event(npc, "orin", "betrayal", now=10.0 + index)
    assert npc.relationships["orin"]["kind"] in ("rival", "enemy")


def test_relationship_history_is_bounded(db_session):
    npc = _npc(db_session)
    for index in range(60):
        npc_life.apply_social_event(npc, "mia", "chat", now=float(index))
    assert len(npc.relationships["mia"]["history"]) == npc_life.MAX_RELATIONSHIP_HISTORY


def test_compatibility_is_symmetric():
    first = npc_life.generate_personality("lumi")
    second = npc_life.generate_personality("orin")
    assert npc_life.personality_compatibility(first, second) == npc_life.personality_compatibility(second, first)


def test_npc_interaction_updates_both_sides(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    result = npc_life.npc_interaction(first, second, kind="help", now=2.0)
    assert result["event"] == "help"
    assert first.relationships["orin"]["interactions"] == 1
    assert second.relationships["lumi"]["interactions"] == 1
    assert any(memory["kind"] == "social" for memory in first.memories)
    assert any(memory["kind"] == "social" for memory in second.memories)


def test_player_interaction_records_memory_emotion_and_relationship(db_session):
    npc = _npc(db_session)
    baseline = npc_life.baseline_emotions(npc.personality)["gratitude"]
    npc_life.player_interaction(
        npc, player_id="player-1", kind="gift", gift="a wool scarf", now=2.0,
    )
    record = npc.relationships["player-1"]
    assert record["entity_type"] == "player"
    assert record["interactions"] == 1
    assert float(npc.emotions["gratitude"]) > baseline
    assert any("wool scarf" in memory["content"] for memory in npc.memories)


def test_neglected_relationships_drift_back_toward_neutral(db_session):
    npc = _npc(db_session)
    for _ in range(5):
        npc_life.apply_social_event(npc, "orin", "help", now=0.0)
    warm = float(npc.relationships["orin"]["affection"])
    assert warm > 0.3
    npc_life.decay_relationships(npc, now=40.0, days_since=20.0)
    assert float(npc.relationships["orin"]["affection"]) < warm


# ── Decisions ───────────────────────────────────────────────────────────

def test_decide_is_deterministic(db_session):
    npc = _npc(db_session)
    snapshot = _snapshot(npc)
    first = npc_life.decide(npc, now=0.5, weather="clear")
    _restore(npc, snapshot)
    second = npc_life.decide(npc, now=0.5, weather="clear")
    assert first == second


def test_decide_never_picks_impossible_actions(db_session):
    npc = _npc(db_session)
    needs = dict(npc.needs)
    needs["energy"] = 0.02
    npc.needs = needs
    decision = npc_life.decide(npc, now=0.5)
    assert decision["activity"] == "sleep"
    assert decision["candidates"]


def test_decide_keeps_activity_through_hysteresis(db_session):
    npc = _npc(db_session)
    first = npc_life.decide(npc, now=1.0)
    second = npc_life.decide(npc, now=1.01)
    assert second["activity"] == first["activity"]
    assert second["committed"] is True


def test_decide_explains_its_choice(db_session):
    npc = _npc(db_session)
    decision = npc_life.decide(npc, now=0.5)
    assert decision["reason"]
    assert decision["candidates"][0]["activity"] == decision["activity"]
    assert all("score" in candidate for candidate in decision["candidates"])


# ── Offline simulation and persistence ─────────────────────────────────

def test_simulate_is_deterministic(db_session):
    npc = _npc(db_session, "mara")
    snapshot = _snapshot(npc)
    first = npc_life.simulate(npc, now=2.0)
    _restore(npc, snapshot)
    second = npc_life.simulate(npc, now=2.0)
    assert first == second
    assert npc.simulated_until == 2.0


def test_simulate_advances_life_and_is_idempotent(db_session):
    npc = _npc(db_session, "theo")
    npc_life.simulate(npc, now=1.5)
    assert npc.simulated_until == 1.5
    repeat = npc_life.simulate(npc, now=1.5)
    assert repeat["hours"] == 0.0
    assert repeat["steps"] == 0


def test_long_offline_gap_is_fast_forwarded_within_budget(db_session):
    npc = _npc(db_session)
    outcome = npc_life.simulate(npc, now=30.0, max_steps=10)
    assert outcome["fast_forwarded"] is True
    assert npc.simulated_until == 30.0
    assert len(npc.memories) <= npc_life.MAX_MEMORIES
    assert len(npc.history) <= npc_life.MAX_LIFE_HISTORY


def test_state_survives_reload_like_a_server_restart(db_session):
    npc = _npc(db_session)
    npc_life.remember_event(npc, kind="event", content="Saw a kite over the plaza", day=1.0)
    version = npc_life.save(db_session, npc, commit=True)
    db_session.expire_all()
    reloaded = _npc(db_session)
    assert reloaded.version == version
    assert any(memory["content"] == "Saw a kite over the plaza" for memory in reloaded.memories)


def test_stale_gateway_writer_is_rejected(db_session):
    npc = _npc(db_session)
    npc_life.save(db_session, npc)
    with pytest.raises(npc_life.NpcLifeConflict):
        npc_life.save(db_session, npc, expected_version=0)


def test_state_payload_is_inspectable(db_session):
    npc = _npc(db_session)
    npc_life.decide(npc, now=0.5)
    payload = npc_life.state_payload(npc, now=0.5)
    assert payload["npc_id"] == "lumi"
    assert payload["last_decision"]["activity"] == npc.current_activity
    assert "personality" in payload and len(payload["personality"]) == len(npc_life.TRAITS)
    assert payload["memory_count"] == len(npc.memories)


def test_crowds_shift_social_choices_by_personality(db_session):
    npc = _npc(db_session)
    crowd = [f"person-{index}" for index in range(10)]

    def socialize_score() -> float:
        decision = npc_life.decide(npc, now=0.5, nearby=crowd)
        return next(candidate["score"] for candidate in decision["candidates"] if candidate["activity"] == "socialize")

    snapshot = _snapshot(npc)
    npc.personality = {**npc.personality, "introversion": 0.0}
    extrovert = socialize_score()
    _restore(npc, snapshot)
    npc.personality = {**npc.personality, "introversion": 1.0}
    introvert = socialize_score()
    assert extrovert > introvert


# ── Objectives, habits, intentions and event reactions ─────────────────

def test_objective_lifecycle_is_persisted_and_remembered(db_session):
    npc = _npc(db_session)
    created = npc_goals.set_objective(npc, "Save enough for a new bicycle", priority=0.6, now=1.0, steps=3)
    objective_id = created["objective"]["id"]
    assert npc_goals.set_objective(npc, "Save enough for a new bicycle", now=1.1)["created"] is False
    npc_goals.progress_objective(npc, objective_id, 2, now=2.0)
    assert npc_goals.active_objectives(npc)[0]["progress"] == pytest.approx(2 / 3, abs=1e-3)
    done = npc_goals.progress_objective(npc, objective_id, 1, now=3.0)
    assert done["completed"] is True
    assert not npc_goals.active_objectives(npc)
    assert any("bicycle" in memory["content"] for memory in npc.memories)


def test_abandoned_goal_is_kept_out_of_the_active_list(db_session):
    npc = _npc(db_session)
    objective_id = npc_goals.set_objective(npc, "Learn the trumpet", now=1.0)["objective"]["id"]
    result = npc_goals.abandon_objective(npc, objective_id, reason="no time", now=2.0)
    assert result["status"] == "abandoned"
    assert npc_goals.active_objectives(npc) == []
    abandoned = [entry for entry in npc.objectives if entry["id"] == objective_id]
    assert abandoned and abandoned[0]["abandoned_reason"] == "no time"


def test_conflicting_goals_resolve_by_priority(db_session):
    npc = _npc(db_session)
    low = npc_goals.set_objective(npc, "Open a second stall", target="market", priority=0.2, now=1.0)["objective"]["id"]
    high = npc_goals.set_objective(npc, "Renovate the market stall", target="market", priority=0.9, now=1.0)["objective"]["id"]
    conflicts = npc_goals.conflicting_objectives(npc)
    assert conflicts and conflicts[0]["target"] == "market"
    resolved = npc_goals.resolve_objective_conflicts(npc, now=2.0)
    assert resolved["resolved"]
    entries = {entry["id"]: entry for entry in npc.objectives}
    assert entries[low]["blocked_by"] == high
    assert entries[high].get("blocked_by") is None


def test_stale_goals_are_reviewed_and_abandoned(db_session):
    npc = _npc(db_session)
    npc_goals.set_objective(npc, "Write a novel", now=0.0)
    dropped = npc_goals.review_objectives(npc, now=40.0, stale_days=30.0)
    assert dropped
    assert npc_goals.active_objectives(npc) == []


def test_habits_strengthen_with_repetition_and_decay(db_session):
    npc = _npc(db_session)
    for day in range(5):
        npc_habits.record_habit(npc, "hobby", hour=18, place="studio", now=float(day))
    strong = npc_habits.habit_strength(npc, "hobby", 18)
    assert strong > 0.1
    assert npc_habits.habit_strength(npc, "hobby", 12) == 0.0
    npc_habits.decay_habits(npc, days=200.0, now=300.0)
    assert npc_habits.habit_strength(npc, "hobby", 18) == 0.0


def test_habits_influence_decisions(db_session):
    npc = _npc(db_session)
    for day in range(12):
        npc_habits.record_habit(npc, "hobby", hour=12, place="studio", now=float(day))
    decision = npc_life.decide(npc, now=0.5)
    candidate = next((item for item in decision["candidates"] if item["activity"] == "hobby"), None)
    assert candidate is not None
    assert any("habit" in reason for reason in candidate["reasons"])


def test_routine_evolves_and_old_routine_is_abandoned(db_session):
    npc = _npc(db_session)
    result = npc_habits.evolve_routine(
        npc, activity="work", place="studio", from_hour=9.0, to_hour=11.0,
        days=("weekday",), reason="a promotion", now=27.0,
    )
    assert result["changed"] == ["weekday"]
    window = [segment for segment in npc.routine["weekday"] if segment["from"] >= 9.0 and segment["to"] <= 11.0]
    assert window and all(segment["activity"] == "work" and segment["place"] == "studio" for segment in window)
    assert npc.routine["changes"][-1]["reason"] == "a promotion"
    for day in range(4):
        npc_habits.record_habit(npc, "work", hour=9, place="studio", now=float(day))
    abandoned = npc_habits.abandon_routine(npc, "work", now=30.0, reason="retired")
    assert abandoned["abandoned"] is True
    assert not any(segment["activity"] == "work" for segment in npc.routine["weekday"])
    assert npc_habits.habit_strength(npc, "work", 9) == 0.0


def test_interruption_saves_and_resumes_where_the_npc_was_going(db_session):
    npc = _npc(db_session)
    npc.current_activity = "shop"
    npc.current_place = "market"
    interrupted = npc_goals.interrupt_activity(npc, now=2.0, reason="a crash", reaction="help")
    assert interrupted["interrupted"]["activity"] == "shop"
    assert npc.current_activity == "help"
    intention = npc_goals.current_intention(npc)
    assert intention["activity"] == "shop" and intention["place"] == "market"
    resumed = npc_goals.resume_intention(npc, now=0.4)
    assert resumed == {"resumed": True, "activity": "shop", "place": "market"}
    assert npc.current_activity == "shop"
    assert npc_goals.current_intention(npc) is None


def test_unexpected_event_interrupts_and_is_remembered(db_session):
    npc = _npc(db_session)
    npc.current_activity = "leisure"
    npc.current_place = "park"
    result = npc_reactions.react_to_event(npc, event="A fire broke out near the market", severity=0.9, now=4.0)
    assert result["interrupted"] is True
    assert result["response"] in ("help", "shelter")
    assert npc.current_activity == result["response"]
    assert any("fire" in memory["content"] for memory in npc.memories)
    assert npc_goals.current_intention(npc)["activity"] == "leisure"


def test_brave_empathic_npc_helps_in_danger(db_session):
    npc = _npc(db_session)
    npc.personality = {**npc.personality, "confidence": 1.0, "emotional_stability": 1.0, "empathy": 1.0}
    result = npc_reactions.react_to_event(npc, event="An accident in the lane", severity=0.8, now=4.0)
    assert result["response"] == "help"


def test_local_event_attendance_depends_on_personality(db_session):
    npc = _npc(db_session)
    event = {"title": "A festival in the plaza", "place": "plaza"}
    npc.personality = {**npc.personality, "introversion": 0.0, "curiosity": 1.0}
    npc.needs = {**npc.needs, "social": 0.0}
    extrovert = npc_reactions.consider_local_event(npc, event, now=5.0)
    npc_goals.clear_intention(npc)
    npc.personality = {**npc.personality, "introversion": 1.0, "curiosity": 0.0}
    npc.needs = {**npc.needs, "social": 1.0}
    introvert = npc_reactions.consider_local_event(npc, event, now=5.0)
    assert extrovert["attend"] is True
    assert extrovert["pull"] > introvert["pull"]


def test_promises_are_tracked_and_settled(db_session):
    npc = _npc(db_session)
    promise = npc_goals.make_promise(npc, to_id="orin", what="water the plants", due=5.0, now=1.0)
    promise_id = promise["objective"]["id"]
    assert promise["objective"]["due"] == 5.0
    assert [entry["id"] for entry in npc_goals.open_promises(npc, other_id="orin")] == [promise_id]
    npc_life.ensure_relationship(npc, "orin")
    warm = float(npc.relationships["orin"]["trust"])
    settled = npc_goals.settle_promise(npc, promise_id, kept=True, now=3.0)
    assert settled["settled"] is True and settled["kept"] is True
    assert float(npc.relationships["orin"]["trust"]) > warm
    assert npc_goals.open_promises(npc) == []


def test_broken_promise_hurts_the_relationship(db_session):
    npc = _npc(db_session)
    promise_id = npc_goals.make_promise(npc, to_id="mia", what="bring the fabric", now=1.0)["objective"]["id"]
    npc_life.ensure_relationship(npc, "mia")
    before = float(npc.relationships["mia"]["trust"])
    npc_goals.settle_promise(npc, promise_id, kept=False, now=4.0)
    assert float(npc.relationships["mia"]["trust"]) < before


def test_player_decisions_are_recalled_later(db_session):
    npc = _npc(db_session)
    npc_goals.remember_player_decision(npc, player_id="player-1", decision="hired me at the cafe", outcome="good", now=2.0)
    npc_goals.remember_player_decision(npc, player_id="player-1", decision="left without paying", outcome="bad", now=3.0)
    npc_goals.remember_player_decision(npc, player_id="player-2", decision="offered a gift", now=4.0)
    mine = npc_goals.recall_player_decisions(npc, player_id="player-1", limit=5)
    assert [entry["decision"] for entry in mine] == ["left without paying", "hired me at the cafe"]
    assert len(npc_goals.recall_player_decisions(npc)) == 3


def test_friend_events_matter_more_when_closer(db_session):
    npc = _npc(db_session)
    npc_life.apply_social_event(npc, "close", "help", magnitude=5.0, now=0.0)
    close = npc_goals.remember_friend_event(npc, friend_id="close", what="Their shop opened", now=1.0)
    distant = npc_goals.remember_friend_event(npc, friend_id="stranger-9", what="Their shop opened", now=1.0)
    by_id = {memory["id"]: memory for memory in npc.memories}
    assert by_id[close["memory_id"]]["importance"] > by_id[distant["memory_id"]]["importance"]


def test_location_visits_become_location_memories(db_session):
    npc = _npc(db_session)
    result = npc_goals.remember_location_visit(npc, "studio", now=2.0, note="The studio smelled of paint.")
    memory = next(m for m in npc.memories if m["id"] == result["memory_id"])
    assert memory["kind"] == "location"
    assert memory["subject"] == "studio"


def test_risk_assessment_uses_memories_and_personality(db_session):
    npc = _npc(db_session)
    npc.personality = {**npc.personality, "risk_tolerance": 0.05, "confidence": 0.1, "ambition": 0.1}
    npc.emotions = {**npc.emotions, "anxiety": 0.9, "fear": 0.9}
    for index in range(3):
        npc_life.remember_event(npc, kind="event", content=f"The river crossing went wrong {index}", day=1.0, valence=-0.8, importance=0.6)
    cautious = npc_goals.assess_risk(npc, "cross the river", stakes=0.8, now=2.0)
    npc.personality = {**npc.personality, "risk_tolerance": 0.95, "confidence": 0.95, "ambition": 0.95}
    npc.emotions = {**npc.emotions, "anxiety": 0.0, "fear": 0.0}
    bold = npc_goals.assess_risk(npc, "cross the river", stakes=0.8, now=2.0)
    assert cautious["past_failures"] == 3
    assert bold["appetite"] > cautious["appetite"]
    assert bold["proceed"] is True


def test_opportunity_assessment_rewards_goal_match(db_session):
    npc = _npc(db_session)
    npc_goals.set_objective(npc, "Become a better baker", priority=1.0, now=0.0)
    matched = npc_goals.assess_opportunity(npc, {"title": "A baker needs an apprentice", "value": 0.8}, now=1.0)
    unrelated = npc_goals.assess_opportunity(npc, {"title": "A ferry ticket raffle", "value": 0.8}, now=1.0)
    assert matched["goal_match"] > unrelated["goal_match"]
    assert matched["score"] > unrelated["score"]


def test_simulate_maintains_habits_and_objectives(db_session):
    npc = _npc(db_session)
    npc_goals.set_objective(npc, "Finish the mural", now=0.0)
    npc_life.simulate(npc, now=3.0)
    assert npc.simulated_until == 3.0
    assert npc_goals.active_objectives(npc)


# ── Hobbies ──────────────────────────────────────────────────────────

def test_hobby_catalogue_covers_the_roadmap():
    expected = {
        "exercise", "running", "cooking", "reading", "gaming", "music", "dancing",
        "painting", "photography", "swimming", "sports", "sightseeing",
        "watching_performances", "attending_events", "visiting_friends",
    }
    assert expected <= set(npc_hobbies.HOBBIES)
    assert npc_hobbies.available_hobbies() == sorted(npc_hobbies.HOBBIES)


def test_hobby_choice_is_deterministic_and_interest_aware(db_session):
    npc = _npc(db_session)
    npc.identity = {**npc.identity, "interests": ["painting", "music"]}
    first = npc_hobbies.choose_hobby(npc, now=2.0)
    second = npc_hobbies.choose_hobby(npc, now=2.0)
    assert first == second
    assert first in ("painting", "music")


def test_weather_and_energy_steer_hobby_choice(db_session):
    npc = _npc(db_session)
    npc.personality = {**npc.personality, "discipline": 1.0, "risk_tolerance": 1.0}
    clear = npc_hobbies.choose_hobby(npc, now=2.0, weather="clear")
    storm = npc_hobbies.choose_hobby(npc, now=2.0, weather="storm")
    assert storm not in npc_hobbies.OUTDOOR_HOBBIES or clear == storm
    npc.needs = {**npc.needs, "energy": 0.05}
    tired = npc_hobbies.choose_hobby(npc, now=2.0)
    assert tired not in ("running", "sports", "swimming")


def test_pursuing_a_hobby_records_practice_and_memory(db_session):
    npc = _npc(db_session)
    outcome = npc_hobbies.pursue_hobby(npc, "reading", hours=2.0, now=3.0)
    assert outcome["pursued"] is True
    assert outcome["sessions"] == 1
    assert npc_hobbies.hobby_practice(npc)[0]["hours"] == 2.0
    assert any("reading" in memory["content"] for memory in npc.memories)
    unknown = npc_hobbies.pursue_hobby(npc, "competitive napping", hours=1.0, now=4.0)
    assert unknown == {"pursued": False, "reason": "unknown-hobby"}


def test_social_hobby_involves_a_companion(db_session):
    npc = _npc(db_session, "lumi")
    friend = _npc(db_session, "orin")
    outcome = npc_hobbies.pursue_hobby(npc, "visiting_friends", hours=1.0, now=2.0, companions=[friend])
    assert outcome["social"]["event"] == "chat"
    assert npc.relationships["orin"]["interactions"] == 1


def test_hobby_choice_is_exposed_in_decisions(db_session):
    npc = _npc(db_session)
    npc.needs = {**npc.needs, "fun": 0.0}
    decision = npc_life.decide(npc, now=0.5)
    if decision["activity"] == "hobby":
        assert decision["hobby"] in npc_hobbies.HOBBIES
    else:
        assert decision["hobby"] is None


def test_relationship_milestones_record_kind_transitions_once(db_session):
    npc = _npc(db_session)
    npc_life.apply_social_event(npc, "orin", "help", magnitude=5.0, now=1.0)
    npc_life.apply_social_event(npc, "orin", "help", magnitude=5.0, now=2.0)
    assert npc.relationships["orin"]["kind"] == "friend"
    milestones = npc_relationships.relationship_milestones(npc, "orin")
    assert milestones[-1]["kind"] == "friend"
    count = len(milestones)

    npc_life.apply_social_event(npc, "orin", "chat", magnitude=0.1, now=3.0)
    assert len(npc_relationships.relationship_milestones(npc, "orin")) == count

    npc_life.apply_social_event(npc, "orin", "betrayal", magnitude=5.0, now=4.0)
    assert npc.relationships["orin"]["kind"] == "enemy"
    milestones = npc_relationships.relationship_milestones(npc, "orin")
    assert milestones[-1]["kind"] == "enemy"
    count = len(milestones)
    npc_life.apply_social_event(npc, "orin", "betrayal", magnitude=1.0, now=5.0)
    assert len(npc_relationships.relationship_milestones(npc, "orin")) == count

    network = npc_life.social_network(npc)
    person = next(row for row in network["people"] if row["id"] == "orin")
    assert person["milestones"][-1]["kind"] == "enemy"


def test_decade_long_absence_is_bounded_and_reaches_the_present(db_session):
    npc = _npc(db_session)
    hook_days = []

    def hook(state, day):
        hook_days.append(float(day))

    outcome = npc_life.simulate(npc, now=3650.0, max_steps=10, daily_hook=hook)
    assert outcome["fast_forwarded"] is True
    assert npc.simulated_until == 3650.0
    # One hook per missed day would be thousands of calls; the bound keeps
    # the work constant while still settling the most recent days.
    assert 0 < len(hook_days) <= npc_life.MAX_FAST_FORWARD_DAILY_HOOKS
    assert hook_days[-1] == 3650.0
