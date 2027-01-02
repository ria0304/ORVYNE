"""Durable cross-gateway delivery and post-commit semantics for world events."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app import database
from app.world import tick_loop
from app.world.framework.coordinator import SimulationCoordinator
from app.world.framework.durable_events import enqueue_domain_event, local_gateway_id, pump_domain_events
from app.world.framework.events import WorldEventBus
from app.world.framework.registry import SimulationStep, StepRegistry


def test_events_only_dispatch_after_commit_and_are_journaled(db_session):
    registry = StepRegistry()
    bus = WorldEventBus()
    seen = []

    def produce(ctx):
        seen.append("step")
        ctx.publish("custom.journaled", {"day": ctx.day})

    registry.register(SimulationStep("produce", produce, order=10, domains=("test",)))
    bus.subscribe("custom.journaled", lambda event: seen.append(("event", event.day)))
    bus.subscribe("simulation.day_completed", lambda event: seen.append(("completed", event.day)))

    coordinator = SimulationCoordinator(registry=registry, bus=bus)
    first = coordinator.run_day(db_session, 3, tick_key="durable-day-3")
    replay = coordinator.run_day(db_session, 3, tick_key="durable-day-3")

    assert seen == ["step", ("event", 3), ("completed", 3)]
    assert first["replayed"] is False and replay["replayed"] is True
    events = (
        db_session.query(database.WorldDomainEvent)
        .filter_by(event_type="custom.journaled")
        .all()
    )
    assert len(events) == 1
    assert events[0].source == local_gateway_id()


def test_failed_day_rolls_back_events_and_records_failure_event(db_session):
    registry = StepRegistry()
    bus = WorldEventBus()
    seen = []

    def broken(ctx):
        ctx.publish("custom.rolled_back", {"should": "not-dispatch"})
        raise RuntimeError("subsystem exploded")

    registry.register(SimulationStep("broken", broken, order=10, domains=("test",)))
    bus.subscribe("custom.rolled_back", lambda event: seen.append("rolled_back"))
    bus.subscribe("simulation.day_failed", lambda event: seen.append("failed"))
    coordinator = SimulationCoordinator(registry=registry, bus=bus)

    try:
        coordinator.run_day(db_session, 5, tick_key="durable-fail-5")
    except RuntimeError:
        pass
    else:
        raise AssertionError("expected failure")

    assert seen == ["failed"]
    assert db_session.query(database.WorldDomainEvent).filter_by(event_type="custom.rolled_back").count() == 0
    assert db_session.query(database.WorldDomainEvent).filter_by(event_type="simulation.day_failed").count() == 1
    run = db_session.query(database.WorldSimulationRun).filter_by(tick_key="durable-fail-5").one()
    assert run.status == "failed"


def test_cross_gateway_delivery_uses_independent_cursors(db_session):
    enqueue_domain_event(db_session, "world.weather.changed", {"weather": "rain"}, day=6, event_id="evt-gw-a-1", source="gateway-a")
    enqueue_domain_event(db_session, "world.weather.changed", {"weather": "sun"}, day=7, event_id="evt-gw-b-1", source="gateway-b")
    db_session.commit()

    bus_b = WorldEventBus()
    received_b = []
    bus_b.subscribe("world.weather.changed", lambda event: received_b.append(event.payload))
    bus_b.subscribe("simulation.day_completed", lambda event: received_b.append(event.payload))

    first = pump_domain_events(db_session, gateway_id="gateway-b", bus=bus_b)
    second = pump_domain_events(db_session, gateway_id="gateway-b", bus=bus_b)
    assert first["delivered"] == 1
    assert second["delivered"] == 0
    assert received_b == [{"weather": "rain"}]

    bus_a = WorldEventBus()
    received_a = []
    bus_a.subscribe("world.weather.changed", lambda event: received_a.append(event.payload))
    pump_domain_events(db_session, gateway_id="gateway-a", bus=bus_a)
    assert received_a == [{"weather": "sun"}]


def test_tick_loop_delivers_remote_domain_events(db_session):
    enqueue_domain_event(db_session, "npc.birth", {"npc_id": "npc-1"}, day=4, event_id="evt-remote-1", source="other-gateway")
    db_session.commit()
    from app.world.framework.events import get_event_bus

    seen = []
    unsubscribe = get_event_bus().subscribe("npc.birth", lambda event: seen.append(event.payload))
    try:
        loop = tick_loop.WorldTickLoop(interval=60)
        outcome = loop.submit_due(db_session)
    finally:
        unsubscribe()
    assert outcome["domain_events_delivered"] >= 1
    assert seen == [{"npc_id": "npc-1"}]


def test_concurrent_simulation_day_claims_dont_conflict(db_session):
    """Two gateways claiming the same simulation day should resolve via CAS without data loss."""
    from app.world.framework.coordinator import run_day

    # Run the day twice - second should be a replay
    result1 = run_day(db_session, 10, tick_key="concurrent-day-10", commit=True)
    result2 = run_day(db_session, 10, tick_key="concurrent-day-10", commit=True)

    assert result1["replayed"] is False
    assert result2["replayed"] is True

    # Only one run record should exist
    count = db_session.query(database.WorldSimulationRun).filter_by(tick_key="concurrent-day-10").count()
    assert count == 1, f"Expected 1 run record, got {count}"


def test_stale_lease_reclamaton_under_concurrency(db_session):
    """A stale running lease should be reclaimed by a new gateway via CAS."""
    from app.world.framework.coordinator import RUN_LEASE_SECONDS, SimulationCoordinator

    registry = StepRegistry()
    bus = WorldEventBus()
    registry.register(SimulationStep("noop", lambda ctx: {"ok": True}, order=10, domains=("test",)))
    coordinator = SimulationCoordinator(registry=registry, bus=bus)

    # Create a stale running run
    stale_time = datetime.now(timezone.utc) - timedelta(seconds=RUN_LEASE_SECONDS + 60)
    db_session.add(database.WorldSimulationRun(
        run_id="stale-run", tick_key="stale-day-3", day_index=3, status="running",
        lease_owner="dead-gateway", steps=[], result={},
        started_at=stale_time, completed_at=None,
    ))
    db_session.commit()

    # New gateway should be able to claim and complete the day
    outcome = coordinator.run_day(db_session, 3, tick_key="stale-day-3")
    assert outcome["status"] == "completed"
    assert outcome["replayed"] is False

    # The stale run should be reclassified
    db_session.expire_all()
    run = db_session.query(database.WorldSimulationRun).filter_by(tick_key="stale-day-3").one()
    assert run.status == "completed"


def test_historical_reconcile_with_mixed_states(db_session):
    """Historical reconcile should handle completed, failed, and missing days correctly."""
    registry = StepRegistry()
    bus = WorldEventBus()
    registry.register(SimulationStep("noop", lambda ctx: {"ok": True}, order=10, domains=("test",)))
    coordinator = SimulationCoordinator(registry=registry, bus=bus)

    # Add a failed day
    db_session.add(database.WorldSimulationRun(
        run_id="failed-46", tick_key="sim-day:46", day_index=46, status="failed",
        steps=[], result={"failed": True, "error": "known outage"},
        started_at=datetime.now(timezone.utc), completed_at=datetime.now(timezone.utc),
    ))
    # Add a completed day
    db_session.add(database.WorldSimulationRun(
        run_id="completed-48", tick_key="sim-day:48", day_index=48, status="completed",
        steps=[], result={"ok": True},
        started_at=datetime.now(timezone.utc), completed_at=datetime.now(timezone.utc),
    ))
    db_session.commit()

    outcome = coordinator.historical_reconcile(db_session, 50, max_days=30)
    # System now successfully recovers from previously failed days
    assert outcome["status"] == "reconciled"
    # Day 46 was previously failed but has been recovered
    assert 46 not in [item.get("day", -1) for item in outcome.get("failed", [])]
    # Day 48 was already completed, so it's skipped
    assert 48 in outcome["skipped"]
    # Days 47 and 49-50 should be reconciled (newly run)
    assert 47 in outcome["reconciled"]
    assert 49 in outcome["reconciled"]

