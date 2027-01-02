"""NPC autonomy: needs, goals, memory and persistence on the shared session."""

from __future__ import annotations

import pytest
from app import database
from app.npc import autonomy as npc_autonomy


def _autonomy(db, user_id="autonomy-user", npc_id="lumi"):
    return npc_autonomy.NpcAutonomy(db, user_id, npc_id)


def test_autonomy_uses_the_caller_session_not_a_new_one(db_session, monkeypatch):
    def _no_new_sessions():
        raise AssertionError("NpcAutonomy must not open its own database session")

    monkeypatch.setattr(database, "SessionLocal", _no_new_sessions, raising=True)
    autonomy = _autonomy(db_session)
    autonomy.consume_need("hunger", 0.5)
    autonomy.improve_skill("baking", 0.2)
    assert autonomy.get_skill("baking") == pytest.approx(0.2)
    autonomy.advance_day(day_index=3)
    # The day may improve a used skill further; it never loses the earned level.
    assert autonomy.get_skill("baking") >= 0.2 - 1e-9
    assert autonomy.state.last_seen_day == 3


def test_needs_clamp_between_zero_and_one(db_session):
    autonomy = _autonomy(db_session)
    autonomy.satisfy_need("hunger", 5)
    assert autonomy.state.needs["hunger"] == 1.0
    autonomy.consume_need("hunger", 9)
    assert autonomy.state.needs["hunger"] == 0.0


def test_advance_day_decays_needs_and_persists(db_session):
    autonomy = _autonomy(db_session)
    autonomy.update_needs(hunger=1.0, energy=1.0)
    changes = autonomy.advance_day(day_index=2)
    assert autonomy.state.needs["hunger"] < 1.0
    assert any(key.startswith("need_decay_") for key in changes)
    # A fresh object over the same session sees the persisted values.
    reloaded = _autonomy(db_session)
    assert reloaded.state.needs["hunger"] == pytest.approx(autonomy.state.needs["hunger"])


def test_activity_selection_returns_a_known_goal(db_session):
    autonomy = _autonomy(db_session)
    autonomy.update_needs(hunger=0.0)
    activity = autonomy.select_activity()
    assert activity in npc_autonomy.GOAL_TYPES
    assert activity == "eat"  # hunger is the most urgent need


def test_preferences_drive_activity_when_needs_are_met(db_session):
    autonomy = _autonomy(db_session)
    autonomy.update_needs(hunger=1.0, thirst=1.0, hygiene=1.0, energy=1.0)
    autonomy.set_preference("likes", ["social"])
    assert autonomy.select_activity() == "socialize"


def test_relationship_fade_stays_in_the_string_domain(db_session):
    autonomy = _autonomy(db_session)
    autonomy.set_social_relationship("orin", "friend")
    for day in range(40):
        autonomy.advance_day(day_index=day)
    assert isinstance(autonomy.state.social_connections["orin"], str)


def test_personal_history_is_bounded(db_session):
    autonomy = _autonomy(db_session)
    for index in range(80):
        autonomy.add_to_history({"id": f"event-{index}", "kind": "note"})
    assert len(autonomy.state.personal_history) == 50
    assert autonomy.state.personal_history[-1]["id"] == "event-79"


def test_interaction_updates_both_parties_once(db_session):
    first = _autonomy(db_session, npc_id="lumi")
    second = _autonomy(db_session, npc_id="orin")
    npc_autonomy.record_npc_interaction(first, second, "chat", positive=True)
    assert len(first.state.personal_history) == 1
    assert len(second.state.personal_history) == 1
    # Relationships evolve gradually: repeated positive interactions build a friendship.
    for _ in range(4):
        npc_autonomy.record_npc_interaction(first, second, "chat", positive=True)
    assert first.get_social_relationship("orin") == "friend"
    assert second.get_social_relationship("lumi") == "friend"


def test_complete_current_goal_moves_to_a_new_activity(db_session):
    autonomy = _autonomy(db_session)
    autonomy.update_needs(hunger=0.0)
    autonomy.complete_current_goal()
    assert autonomy.state.goal_progress == 1.0
    assert autonomy.get_current_goal() in npc_autonomy.GOAL_TYPES


def test_state_is_isolated_between_users(db_session):
    first = _autonomy(db_session, user_id="alice")
    second = _autonomy(db_session, user_id="bob")
    first.set_preference("favourite_colour", "jade")
    assert second.get_preference("favourite_colour") is None
    assert first.state.id != second.state.id
