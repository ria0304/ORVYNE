"""Relationship time handling must use one simulation-day clock.

Regression coverage for mixing simulation days (the ``now`` passed by
``npc.life.simulate``) with wall-clock ``time.time()`` inside classification,
decay and milestone windows.
"""
from __future__ import annotations

from types import SimpleNamespace

from app.npc import relationships as rel


def _state() -> SimpleNamespace:
    return SimpleNamespace(personality={}, relationships={})


def test_milestone_timestamps_use_simulation_day_not_wall_epoch():
    state = _state()
    rel.apply_social_event(state, "orin", "help", magnitude=5.0, now=123.0)
    rel.apply_social_event(state, "orin", "help", magnitude=5.0, now=123.5)
    record = state.relationships["orin"]
    assert record["kind"] == "friend"
    milestone = record["milestones"][-1]
    assert milestone["kind"] == "friend"
    assert milestone["at_day"] == 123.5
    assert milestone["at_epoch"] == 123.5


def test_milestone_duplicate_window_is_in_days():
    record = {"milestones": []}
    rel._record_milestone(record, kind="friend", now=1.0, event="help")
    rel._record_milestone(record, kind="friend", now=2.0, event="help")
    assert len(record["milestones"]) == 1  # within 7 sim days -> suppressed
    rel._record_milestone(record, kind="friend", now=9.0, event="help")
    assert len(record["milestones"]) == 2  # 8 days later -> allowed


def test_legacy_at_epoch_values_are_read_as_simulation_days():
    record = {"milestones": [{"kind": "enemy", "at_epoch": 4.0}]}
    assert rel.relationship_has_milestone(record, "enemy", window_days=30, now=10.0)
    assert not rel.relationship_has_milestone(record, "enemy", window_days=3, now=10.0)


def test_has_milestone_window_boundary():
    record = {"milestones": [{"kind": "first_conflict", "at_day": 10.0}]}
    assert rel.relationship_has_milestone(record, "first_conflict", window_days=7, now=17.0)
    assert not rel.relationship_has_milestone(record, "first_conflict", window_days=7, now=17.0001)


def test_classification_uses_simulation_clock_at_high_day_values():
    state = _state()
    # Sustained positive interaction late in a long-running simulation.
    for index in range(8):
        rel.apply_social_event(
            state, "orin", "help", magnitude=5.0, now=100.0 + index,
        )
    record = state.relationships["orin"]
    clock = rel._record_clock(record)
    assert clock >= 107.0
    # History written at sim day ~100 must count as recent when the sim clock
    # is ~108; the old time.time() call treated it as ancient.
    evolution = rel._compute_evolution_score(record, now=clock)
    assert evolution >= 0.5
    # Calling without an explicit clock must derive the same result.
    assert rel.relationship_kind(record) == rel.relationship_kind(record, now=clock)
    network = rel.social_network(state)
    person = next(row for row in network["people"] if row["id"] == "orin")
    assert person["evolution_score"] >= 0.5


def test_social_network_accepts_explicit_simulation_now():
    state = _state()
    rel.apply_social_event(state, "orin", "chat", now=50.0)
    network = rel.social_network(state, now=50.0)
    assert network["total_relationships"] == 1
    assert network["people"][0]["id"] == "orin"


def test_relationship_milestones_returns_copy_in_order():
    state = _state()
    rel.apply_social_event(state, "orin", "help", magnitude=5.0, now=1.0)
    rel.apply_social_event(state, "orin", "help", magnitude=5.0, now=2.0)
    rel.apply_social_event(state, "orin", "betrayal", magnitude=5.0, now=4.0)
    milestones = rel.relationship_milestones(state, "orin")
    assert [m["kind"] for m in milestones] == ["friend", "enemy"]
    assert rel.relationship_milestones(state, "missing") == []


def test_prune_invalid_relationships_removes_only_bad_entries():
    state = _state()
    state.relationships = {
        "good": {"kind": "friend", "trust": 0.8},
        "broken": "not-a-dict",
        "gone": {"kind": "stranger", "status": "removed"},
        "dead": {"kind": "family", "status": "deceased"},
    }
    removed = rel.prune_invalid_relationships(state)
    assert set(removed) == {"broken", "gone"}
    assert set(state.relationships) == {"good", "dead"}


def test_decay_at_high_simulation_day_does_not_use_wall_clock():
    state = _state()
    for index in range(5):
        rel.apply_social_event(state, "orin", "help", now=1000.0 + index)
    warm = float(state.relationships["orin"]["affection"])
    changes = rel.decay_relationships(state, now=1040.0, days_since=20.0)
    assert float(state.relationships["orin"]["affection"]) < warm
    assert isinstance(changes, list)
