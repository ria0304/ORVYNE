"""Living world systems: dynamic events, environment, infrastructure, economy, transit."""

from __future__ import annotations

from app import database
from app.world.living import core as living_core
from app.world.living import economy as living_economy
from app.world.living import environment as living_environment
from app.world.living import events as living_events
from app.world.living import infrastructure as living_infra
from app.world.living import transit as living_transit
from fashion_support import make_account, seed_wallet


def test_world_event_lifecycle_and_registration(db_session):
    db = db_session
    make_account(db, "u1")
    seed_wallet(db, "u1", 500)
    event = living_events.create_world_event(
        db, user_id="u1", event_type="popup", title="Grand Opening", target_destination="orvyne-lane",
    )
    assert event["is_running"] is True
    assert event["participant_count"] == 0

    listing = living_events.list_world_events(db)
    assert len(listing) == 1

    result = living_events.register_for_event(db, "u1", event["event_id"])
    assert result["registered"] is True and result["replayed"] is False
    db.commit()
    registration = db.query(database.WorldEventRegistration).filter_by(
        event_id=event["event_id"], user_id="u1",
    ).one()
    assert registration.attended is False

    claimed = living_events.claim_world_event_reward(db, "u1", event["event_id"])
    assert claimed["claimed"] is True
    registration = db.query(database.WorldEventRegistration).filter_by(
        event_id=event["event_id"], user_id="u1",
    ).one()
    assert registration.reward_claimed is True
    rewards = db.query(database.WorldEventReward).filter_by(event_id=event["event_id"]).all()
    assert len(rewards) == 2

    replay = living_events.claim_world_event_reward(db, "u1", event["event_id"])
    assert replay["replayed"] is True
    assert len(db.query(database.WorldEventReward).filter_by(event_id=event["event_id"]).all()) == 2

    # Registration is idempotent.
    again = living_events.register_for_event(db, "u1", event["event_id"])
    assert again["replayed"] is True


def test_scheduled_event_activates_on_its_day(db_session):
    db = db_session
    make_account(db, "u1")
    scheduled = living_events.create_scheduled_event(
        db, user_id="u1", title="Concert", scheduled_day=5, target_destination="orvyne-lane",
    )
    changed = living_events.activate_scheduled_events(db, 5)
    assert changed == 1
    event = living_events.get_world_event(db, scheduled.event_id)
    assert event is not None
    assert event.is_running is True
    # Side effects: destination history, timeline entry, notification.
    assert db.query(database.DestinationHistory).count() == 1
    assert db.query(database.WorldTimelineEntry).count() >= 1
    assert db.query(database.WorldNotification).count() >= 1


def test_environment_advance_and_cleanup(db_session):
    db = db_session
    living_core.get_or_create_env_state(db, "orvyne-lane")
    result = living_environment.advance_environment(db, 0)
    assert result["destinations"] == 1
    row = db.query(database.EnvironmentalState).filter_by(destination_id="orvyne-lane").one()
    assert row.season == "spring"
    assert row.vegetation_density > 0.0
    logs = db.query(database.EnvironmentalChangeLog).all()
    assert logs
    for log in logs:
        assert log.new_state["season"] == "spring"

    make_account(db, "u1")
    seed_wallet(db, "u1", 100)
    outcome = living_environment.cleanup_environment(db, "u1", "orvyne-lane", cost=5)
    assert outcome["cleaned"] == "orvyne-lane"
    row = db.query(database.EnvironmentalState).filter_by(destination_id="orvyne-lane", user_id="u1").one()
    assert row.litter_level < 1.0


def test_construct_public_building_is_idempotent(db_session):
    db = db_session
    make_account(db, "u1")
    seed_wallet(db, "u1", 500)
    result = living_infra.construct_public_building(
        db, "u1", building_id="b1", destination_id="orvyne-lane", cost=50,
    )
    assert result["replayed"] is False
    assert db.query(database.BuildingHistory).count() == 1
    assert db.query(database.PlayerContribution).count() == 1
    assert db.query(database.WorldTimelineEntry).count() >= 1
    milestones = db.query(database.WorldMilestone).all()
    assert milestones
    # Replay must not charge twice.
    from app import mall
    before = int(mall.get_wallet(db, "u1")["credits"])
    replay = living_infra.construct_public_building(
        db, "u1", building_id="b1", destination_id="orvyne-lane", cost=50,
    )
    assert replay["replayed"] is True
    assert int(mall.get_wallet(db, "u1")["credits"]) == before


def test_community_project_contribute(db_session):
    db = db_session
    project = living_infra.create_community_project(
        db, "u1", project_id="p1", project_name="Harbor Lights", target_amount=100,
    )
    assert project.status == "active"
    out = living_infra.contribute_to_project(db, "u1", project_id="p1", amount=40)
    assert out["total"] == 40
    project = db.query(database.CommunityProjectHistory).filter_by(project_id="p1").one()
    assert project.current_amount == 40
    assert db.query(database.PlayerContribution).count() == 1


def test_transit_seed_ride_and_replay(db_session):
    db = db_session
    summary = living_transit.seed_transit(db)
    assert summary["lines"] == 3
    lines = living_transit.list_transit_lines(db)
    assert len(lines) == 3
    options = living_transit.transit_options(db, "harbor-square", "market-square")
    assert [o["line_id"] for o in options] == ["bus-loop"]
    make_account(db, "u1")
    seed_wallet(db, "u1", 100)
    from app import mall
    before = int(mall.get_wallet(db, "u1")["credits"])
    ride = living_transit.ride_transit(db, "u1", "bus-loop", "harbor-square", "market-square")
    assert ride["fare"] == 2
    assert ride["replayed"] is False
    assert db.query(database.TransitRide).count() == 1
    assert int(mall.get_wallet(db, "u1")["credits"]) == before - ride["fare"]
    replay = living_transit.ride_transit(db, "u1", "bus-loop", "harbor-square", "market-square")
    assert replay["replayed"] is True
    assert db.query(database.TransitRide).count() == 1


def test_property_acquire(db_session):
    db = db_session
    from app import database as dbmod

    db.add(dbmod.PropertyValue(
        property_id="prop-1", user_id=None, location_type="residential",
        current_value=500, market_demand=0.5,
    ))
    db.flush()
    make_account(db, "u1")
    seed_wallet(db, "u1", 1000)
    bought = living_economy.acquire_property(db, "u1", "prop-1")
    assert bought["replayed"] is False
    assert bought["price"] == 500
    row = db.query(dbmod.PropertyValue).filter_by(property_id="prop-1").one()
    assert row.user_id == "u1"
    replay = living_economy.acquire_property(db, "u1", "prop-1")
    assert replay["replayed"] is True
    assert db.query(dbmod.PropertyValue).filter_by(property_id="prop-1").count() == 1
