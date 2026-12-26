"""Autonomous NPC society simulation (Phase 4.1-4.2 slice)."""

from __future__ import annotations

import copy

from app import database
from app.npc import autonomous as npc_autonomous
from app.npc import families as npc_families
from app.npc import life as npc_life
from app.npc import society as npc_society
from app.npc.society_profiles import DAYS_PER_YEAR
from app.world.framework import coordinator as framework


def _adult(db, npc_id: str, *, age: float = 30.0):
    state = npc_life.load_or_create(db, npc_id)
    npc_society.ensure_society(state)
    family = dict(state.family or {})
    family["birth_day"] = -float(age) * DAYS_PER_YEAR
    family["life_stage"] = "adult"
    state.family = family
    state.current_place = "plaza"
    return state


def _compatible_pair(db):
    lumi = _adult(db, "lumi")
    orin = _adult(db, "orin")
    personality = copy.deepcopy(dict(lumi.personality))
    lumi.personality = personality
    orin.personality = copy.deepcopy(personality)
    for state, other in ((lumi, "orin"), (orin, "lumi")):
        identity = dict(state.identity or {})
        identity["interests"] = ["walking", "music", "cooking"]
        state.identity = identity
        state.relationships = {other: {"affection": 1.0, "trust": 0.8}}
        state.current_place = "plaza"
    return lumi, orin


def test_society_day_is_idempotent_and_records_interactions(db_session):
    _compatible_pair(db_session)
    npc_families.ensure_families(db_session)

    first = npc_autonomous.advance_society_day(db_session, 5)
    second = npc_autonomous.advance_society_day(db_session, 5)

    assert first["replayed"] is False
    assert second["replayed"] is True
    assert first["population"] == 2
    assert first["interaction_count"] >= 1
    assert db_session.query(database.NpcSocietyDay).filter_by(day_index=5).count() == 1
    assert db_session.query(database.NpcAutonomousEvent).filter_by(day_index=5).count() >= 1

    lumi = db_session.query(database.NpcLifeState).filter_by(npc_id="lumi").one()
    orin = db_session.query(database.NpcLifeState).filter_by(npc_id="orin").one()
    assert "orin" in (lumi.relationships or {})
    assert "lumi" in (orin.relationships or {})
    assert (lumi.relationships["orin"].get("interactions") or 0) >= 1
    assert len(lumi.memories or []) >= 1


def test_society_overview_reports_autonomous_relationships(db_session):
    _compatible_pair(db_session)
    npc_families.ensure_families(db_session)
    npc_autonomous.advance_society_day(db_session, 2)

    overview = npc_autonomous.society_overview(db_session)
    assert overview["population"] == 2
    assert overview["relationships"] >= 2
    assert overview["recent_events"]
    assert any(event["event_type"].startswith("npc_") for event in overview["recent_events"])


def test_framework_runs_society_step_after_families(db_session):
    _compatible_pair(db_session)
    out = framework.run_day(db_session, 6)
    steps = [step["step"] for step in out["steps"]]
    assert "npc.families" in steps
    assert "npc.society" in steps
    assert steps.index("npc.families") < steps.index("npc.society")
    step_results = {step["step"]: step["result"] for step in out["steps"]}
    assert step_results["npc.society"]["day"] == 6
    assert db_session.query(database.NpcSocietyDay).filter_by(day_index=6).count() == 1
