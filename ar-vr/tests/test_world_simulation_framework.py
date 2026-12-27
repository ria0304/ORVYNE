"""Shared world simulation framework: ordering, events, durable replay."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app import database
from app.world import framework, tick_loop
from app.world.framework.coordinator import SimulationCoordinator
from app.world.framework.events import WorldEventBus
from app.world.framework.registry import SimulationStep, StepRegistry


def test_coordinator_runs_ordered_steps_and_replays_once(db_session):
    registry = StepRegistry()
    bus = WorldEventBus()
    seen = []

    def second(ctx):
        seen.append(("second", ctx.day))
        return {"ok": True}

    def first(ctx):
        seen.append(("first", ctx.day))
        ctx.publish("custom.fired", {"value": 7})
        return {"nested": {"value": 7}}

    registry.register(SimulationStep("second", second, order=20, domains=("test",)))
    registry.register(SimulationStep("first", first, order=10, domains=("test",)))
    events = []
    bus.subscribe("custom.fired", lambda event: events.append(dict(event.payload)))

    coordinator = SimulationCoordinator(registry=registry, bus=bus)
    first_run = coordinator.run_day(db_session, 4, tick_key="test-day-4")
    replay = coordinator.run_day(db_session, 4, tick_key="test-day-4")

    assert seen == [("first", 4), ("second", 4)]
    assert [step["step"] for step in first_run["steps"]] == ["first", "second"]
    assert first_run["replayed"] is False
    assert replay["replayed"] is True
    assert replay["run_id"] == first_run["run_id"]
    assert events == [{"value": 7}]
    assert db_session.query(database.WorldSimulationRun).filter_by(tick_key="test-day-4").count() == 1


def test_builtin_simulation_day_is_idempotent(db_session):
    first = framework.run_day(db_session, 7)
    second = framework.run_day(db_session, 7)

    assert [step["step"] for step in first["steps"]] == [
        "living.events", "living.environment", "living.economy", "city.development",
        "npc.families", "npc.society", "npc.migration", "world.civilization", "world.society",
    ]
    assert second["replayed"] is True
    assert second["run_id"] == first["run_id"]
    assert db_session.query(database.WorldSimulationRun).filter_by(day_index=7).count() == 1
    assert db_session.query(database.EnvironmentalDayAdvance).filter_by(day_index=7).count() == 1


def test_tick_loop_submits_one_framework_day_job(db_session):
    row = database.WorldStates(user_id="clock-owner")
    row.game_clock_anchor_at = datetime.now(timezone.utc) - timedelta(seconds=240 * 2 + 84)
    db_session.add(row)
    db_session.commit()

    loop = tick_loop.WorldTickLoop(interval=60)
    first = loop.submit_due(db_session)
    second = loop.submit_due(db_session)
    assert first["simulation_job"] == second["simulation_job"]

    jobs = db_session.execute(
        database.JOBS_TABLE.select().where(
            database.JOBS_TABLE.c.job_type == framework.SIMULATION_DAY_JOB
        )
    ).mappings().all()
    assert len(jobs) == 1
    assert jobs[0]["idempotency_key"].startswith("world-simulation:")

    result = framework.handle_simulation_day(db_session, {"day": 2})
    assert result["day"] == 2
    assert result["replayed"] is False
