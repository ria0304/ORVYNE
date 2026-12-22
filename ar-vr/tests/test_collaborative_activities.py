"""Collaborative activities: many players share one object state safely."""

from __future__ import annotations

import pytest

from app.world import objects


def _join(db, user, key="plaza:dance-floor", location="lane-plaza"):
    return objects.interact(db, user, key, "activity", "join", location_id=location, shared=True)


def test_two_players_join_one_shared_activity(db_session):
    _join(db_session, "alice")
    second = _join(db_session, "bob")

    assert second["participants"] == ["alice", "bob"]
    assert second["version"] == 2  # CAS version advanced once per interaction

    # Durable: a later visitor reads the same shared participant list.
    seen = objects.inspect(db_session, "carol", "plaza:dance-floor", "activity", "lane-plaza", shared=True)
    assert seen["state"]["participants"] == ["alice", "bob"]


def test_joining_twice_does_not_duplicate(db_session):
    _join(db_session, "alice")
    again = _join(db_session, "alice")
    assert again["participants"] == ["alice"]


def test_start_requires_two_participants_and_membership(db_session):
    _join(db_session, "alice")
    with pytest.raises(objects.WorldObjectError) as alone:
        objects.interact(db_session, "alice", "plaza:dance-floor", "activity", "start", location_id="lane-plaza", shared=True)
    assert alone.value.status_code == 409

    _join(db_session, "bob")
    with pytest.raises(objects.WorldObjectError):
        objects.interact(db_session, "carol", "plaza:dance-floor", "activity", "start", location_id="lane-plaza", shared=True)

    started = objects.interact(db_session, "alice", "plaza:dance-floor", "activity", "start", location_id="lane-plaza", shared=True)
    assert started["state"]["started"] is True


def test_capacity_is_enforced(db_session):
    row = objects.get_or_create(db_session, "alice", "tiny-table", "activity", "lane-plaza", shared=True)
    row.state = {**row.state, "max_participants": 2}
    db_session.commit()

    _join(db_session, "alice", key="tiny-table")
    _join(db_session, "bob", key="tiny-table")
    with pytest.raises(objects.WorldObjectError) as full:
        _join(db_session, "carol", key="tiny-table")
    assert full.value.status_code == 409


def test_leaving_stops_an_empty_activity(db_session):
    _join(db_session, "alice")
    _join(db_session, "bob")
    objects.interact(db_session, "alice", "plaza:dance-floor", "activity", "start", location_id="lane-plaza", shared=True)

    one_left = objects.interact(db_session, "alice", "plaza:dance-floor", "activity", "leave", location_id="lane-plaza", shared=True)
    assert one_left["participants"] == ["bob"]
    assert one_left["state"]["started"] is True

    empty = objects.interact(db_session, "bob", "plaza:dance-floor", "activity", "leave", location_id="lane-plaza", shared=True)
    assert empty["participants"] == []
    assert empty["state"]["started"] is False


def test_home_activity_is_per_user(db_session):
    objects.interact(db_session, "alice", "home:table", "activity", "join", location_id="home")
    objects.interact(db_session, "bob", "home:table", "activity", "join", location_id="home")

    alice = objects.inspect(db_session, "alice", "home:table", "activity", "home")
    bob = objects.inspect(db_session, "bob", "home:table", "activity", "home")
    assert alice["state"]["participants"] == ["alice"]
    assert bob["state"]["participants"] == ["bob"]