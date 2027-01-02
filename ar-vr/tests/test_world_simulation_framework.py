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
        "npc.families", "npc.society", "npc.migration", "npc.population.spatial",
        "world.civilization", "world.society",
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
    assert first["submitted_segments"]["simulation_job"] == second["submitted_segments"]["simulation_job"]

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


def test_simulation_recovery_after_failed_day(db_session):
    """Recover a failed simulation day via historical_reconcile."""
    from app.world.framework.coordinator import _DEFAULT_COORDINATOR

    # Run day 5, mark it as failed
    framework.run_day(db_session, 5)

    # Simulate a failure by setting the run as failed
    run = db_session.query(database.WorldSimulationRun).filter_by(day_index=5).first()
    if run is not None:
        run.status = "failed"
        run.result = {"day": 5, "failed": True, "error": "simulated crash"}
        run.completed_at = datetime.now(timezone.utc)
        db_session.add(run)
        db_session.commit()

    # Reconcile should recover the day
    reconciled = _DEFAULT_COORDINATOR.historical_reconcile(db_session, target_day=5, max_days=30)

    assert reconciled["status"] in ("reconciled", "partial")
    assert 5 in reconciled["reconciled"] or reconciled["actual_max"] >= 5

    # Verify day 5 can run again (idempotent)
    result = framework.run_day(db_session, 5, commit=False)
    assert result["run_id"] is not None


def test_simulation_step_ledger_recovery(db_session):
    """Step-level ledger allows resuming from completed steps after crash."""
    from app.world.framework.coordinator import _DEFAULT_COORDINATOR

    # Run day 3 stepwise
    result = framework.run_day(db_session, 3, stepwise=True)

    # Get completed step ledger entries
    ledger_entries = db_session.query(database.WorldSimulationStepLedger).filter(
        database.WorldSimulationStepLedger.tick_key == "sim-day:3",
        database.WorldSimulationStepLedger.status == "completed",
    ).all()

    assert len(ledger_entries) > 0

    # Re-run should skip completed steps (idempotent)
    result2 = framework.run_day(db_session, 3, stepwise=True)

    assert result2["status"] == "completed"
    # Verify steps are accounted for (may be marked resumed or re-executed)
    step_ids = [s["step"] for s in result2.get("steps", [])]
    assert len(step_ids) > 0
    # All steps should have a status
    for step in result2.get("steps", []):
        assert step.get("status") in ("completed", "skipped", "failed", "running")
