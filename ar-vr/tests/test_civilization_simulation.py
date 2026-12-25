"""Autonomous civilization simulation foundation (Phase 5.1/5.2 slice)."""

from __future__ import annotations

import copy

from app import database
from app.npc import families as npc_families
from app.npc import life as npc_life
from app.npc import society as npc_society
from app.npc.society_profiles import DAYS_PER_YEAR
from app.world import civilization
from app.world.framework import coordinator as framework


def _adult(db, npc_id: str, *, age: float = 30.0):
    state = npc_life.load_or_create(db, npc_id)
    npc_society.ensure_society(state)
    family = dict(state.family or {})
    family["birth_day"] = -float(age) * DAYS_PER_YEAR
    family["life_stage"] = "adult"
    state.family = family
    state.current_place = "plaza"
    identity = dict(state.identity or {})
    identity.setdefault("home_place", "orvyne-lane")
    state.identity = identity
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
        identity["home_place"] = "orvyne-lane"
        state.identity = identity
        state.relationships = {other: {"affection": 1.0, "trust": 0.8}}
        state.current_place = "plaza"
    return lumi, orin


def test_civilization_day_is_idempotent_and_syncs_population(db_session):
    _compatible_pair(db_session)
    npc_families.ensure_families(db_session)

    first = civilization.advance_civilization(db_session, 1)
    second = civilization.advance_civilization(db_session, 1)

    assert first["replayed"] is False
    assert second["replayed"] is True
    assert db_session.query(database.CivilizationDay).filter_by(day_index=1).count() == 1
    assert db_session.query(database.CivilizationMetric).filter_by(day_index=1).count() >= 3

    overview = civilization.civilization_overview(db_session)
    assert overview["families"]["members"] >= 2
    assert overview["city"]["districts"] >= 1
    assert "pressure" in overview


def test_framework_runs_civilization_step(db_session):
    _compatible_pair(db_session)
    out = framework.run_day(db_session, 4)
    steps = [step["step"] for step in out["steps"]]
    assert "world.civilization" in steps
    assert "world.society" in steps
    results = {step["step"]: step["result"] for step in out["steps"]}
    assert results["world.civilization"]["day"] == 4
    assert "pressure" in results["world.civilization"]
