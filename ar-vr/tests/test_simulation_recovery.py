"""Step-level recovery, observability and bounded historical reconciliation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app import database
from app.world.framework.coordinator import SimulationCoordinator
from app.world.framework.events import WorldEventBus
from app.world.framework.registry import SimulationStep, StepRegistry


def test_stepwise_recovery_resumes_after_failed_step_without_repeating_side_effects(db_session):
    registry = StepRegistry()
    bus = WorldEventBus()
    calls = []
    fail_once = {"armed": True}

    def first(ctx):
        calls.append("first")
        return {"phase": "one"}

    def second(ctx):
        calls.append("second")
        if fail_once["armed"]:
            fail_once["armed"] = False
            raise RuntimeError("temporary subsystem outage")
        return {"phase": "two"}

    def third(ctx):
        calls.append("third")
        return {"phase": "three"}

    registry.register(SimulationStep("first", first, order=10, domains=("test",)))
    registry.register(SimulationStep("second", second, order=20, domains=("test",)))
    registry.register(SimulationStep("third", third, order=30, domains=("test",)))
    coordinator = SimulationCoordinator(registry=registry, bus=bus)

    try:
        coordinator.reconcile(db_session, 9, tick_key="resume-day-9")
    except RuntimeError:
        pass
    else:
        raise AssertionError("expected first attempt to fail")

    assert calls == ["first", "second"]
    ledger = db_session.query(database.WorldSimulationStepLedger).filter_by(tick_key="resume-day-9").all()
    assert {row.step_id: row.status for row in ledger} == {"first": "completed", "second": "failed"}

    resumed = coordinator.reconcile(db_session, 9, tick_key="resume-day-9")
    assert calls == ["first", "second", "second", "third"]
    assert resumed["status"] == "completed"
    steps = {row["step"]: row for row in resumed["steps"]}
    assert steps["first"]["resumed"] is True
    assert steps["second"].get("resumed", False) is False
    assert steps["third"]["status"] == "completed"
    assert db_session.query(database.WorldSimulationRun).filter_by(tick_key="resume-day-9").count() == 1
    final_ledger = {
        row.step_id: row
        for row in db_session.query(database.WorldSimulationStepLedger).filter_by(tick_key="resume-day-9").all()
    }
    assert set(final_ledger) == {"first", "second", "third"}
    assert final_ledger["first"].attempts == 1
    assert final_ledger["second"].attempts == 2
    assert final_ledger["third"].attempts == 1
    assert {row.status for row in final_ledger.values()} == {"completed"}


def test_skipped_and_failed_steps_are_recorded_for_observability(db_session):
    registry = StepRegistry()
    bus = WorldEventBus()

    def skipped(ctx):
        return {"skipped": True, "reason": "no-work"}

    def errored(ctx):
        return {"ok": False, "error": "silent subsystem failure"}

    registry.register(SimulationStep("skipper", skipped, order=10, domains=("test",)))
    registry.register(SimulationStep("errored", errored, order=20, domains=("test",)))
    coordinator = SimulationCoordinator(registry=registry, bus=bus)

    try:
        coordinator.run_day(db_session, 11, tick_key="observe-day-11")
    except RuntimeError:
        pass
    else:
        raise AssertionError("expected silent subsystem failure to be surfaced")

    run = db_session.query(database.WorldSimulationRun).filter_by(tick_key="observe-day-11").one()
    assert run.status == "failed"
    assert run.result["step_statuses"] == {"skipper": "skipped", "errored": "failed"}
    assert db_session.query(database.WorldSimulationStepLedger).filter_by(tick_key="observe-day-11").count() == 0


def test_historical_reconcile_is_bounded_and_failed_day_does_not_block(db_session):
    registry = StepRegistry()
    bus = WorldEventBus()
    registry.register(SimulationStep("noop", lambda ctx: {"ok": True}, order=10, domains=("test",)))
    coordinator = SimulationCoordinator(registry=registry, bus=bus)

    db_session.add(database.WorldSimulationRun(
        run_id="failed-46", tick_key="sim-day:46", day_index=46, status="failed",
        steps=[], result={"failed": True, "error": "known outage"},
        started_at=datetime.now(timezone.utc), completed_at=datetime.now(timezone.utc),
    ))
    db_session.commit()

    outcome = coordinator.historical_reconcile(db_session, 48, max_days=4)
    assert outcome["status"] == "reconciled"
    assert outcome["reconciled"] == [45, 47, 48]
    assert outcome["retry_failed"] == [46]
    assert outcome["failed"] == []


def test_stale_running_lease_is_reclaimed_by_cas(db_session):
    registry = StepRegistry()
    bus = WorldEventBus()
    registry.register(SimulationStep("noop", lambda ctx: {"ok": True}, order=10, domains=("test",)))
    coordinator = SimulationCoordinator(registry=registry, bus=bus)

    stale = datetime.now(timezone.utc) - timedelta(seconds=3600)
    db_session.add(database.WorldSimulationRun(
        run_id="crashed-3", tick_key="sim-day:3", day_index=3, status="running",
        lease_owner="dead-gateway", steps=[], result={},
        started_at=stale, completed_at=None,
    ))
    db_session.commit()

    outcome = coordinator.run_day(db_session, 3)
    assert outcome["status"] == "completed"
    assert outcome["replayed"] is False
    assert db_session.query(database.WorldSimulationRun).filter_by(tick_key="sim-day:3").count() == 1
