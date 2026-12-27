"""Continuous world heartbeat and NPC population seeding."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app import database
from app.npc import life as npc_life
from app.npc import runtime as npc_runtime
from app.world import history as world_history
from app.world import scheduler as world_scheduler
from app.world import tick_loop as world_tick_loop


def _anchor_world(db, days: float) -> None:
    row = database.WorldStates(user_id="clock-owner")
    row.game_clock_anchor_at = datetime.now(timezone.utc) - timedelta(
        seconds=240 * days + 84
    )
    db.add(row)
    db.commit()


def test_population_seed_materialises_the_roster_once(db_session):
    first = npc_runtime.seed_population(db_session)
    assert first["created"]
    assert first["total"] == len(npc_runtime.population_roster())
    assert npc_life.load_or_create(db_session, first["created"][0]).name

    again = npc_runtime.seed_population(db_session)
    assert again["created"] == []
    assert again["total"] == first["total"]


def test_population_seed_key_is_stable_for_the_roster():
    key = npc_runtime.population_seed_key()
    assert key.startswith("npc-population-seed:")
    assert key == npc_runtime.population_seed_key()


def test_tick_loop_submits_one_job_per_game_bucket(db_session):
    _anchor_world(db_session, days=2)
    loop = world_tick_loop.WorldTickLoop(interval=60)

    first = loop.submit_due(db_session)
    second = loop.submit_due(db_session)
    assert first["submitted_segments"]["npc_job"] == second["submitted_segments"]["npc_job"]
    assert first["submitted_segments"]["world_job"] == second["submitted_segments"]["world_job"]
    assert first["submitted_segments"]["history_job"] == second["submitted_segments"]["history_job"]

    jobs = db_session.execute(
        database.JOBS_TABLE.select().where(
            database.JOBS_TABLE.c.job_type.in_(
                [npc_runtime.NPC_TICK_JOB, world_scheduler.SWEEP_JOB, world_history.HISTORY_MAINTENANCE_JOB]
            )
        )
    ).mappings().all()
    assert len(jobs) == 3


def test_tick_loop_parks_vehicles_with_stale_heartbeats(db_session):
    from datetime import datetime, timedelta, timezone

    from app.vehicle_rules import STALE_HEARTBEAT_SECONDS

    row = database.VehicleSessions(
        vehicle_id="lane-shuttle",
        owner_user_id="owner",
        driver_user_id="driver",
        parked=False,
        position={"x": 4.0, "z": 2.0},
        yaw=0.0,
        occupants=["driver"],
        status="driving",
        updated_at=datetime.now(timezone.utc) - timedelta(seconds=STALE_HEARTBEAT_SECONDS + 60),
    )
    db_session.add(row)
    db_session.commit()

    _anchor_world(db_session, days=1)
    loop = world_tick_loop.WorldTickLoop(interval=60)
    outcome = loop.submit_due(db_session)
    assert outcome["parked_vehicles"] == 1
    db_session.expire_all()
    refreshed = db_session.query(database.VehicleSessions).filter_by(vehicle_id="lane-shuttle").one()
    assert refreshed.parked is True
    assert refreshed.occupants == []
