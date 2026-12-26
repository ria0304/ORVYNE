"""Durable cross-gateway delivery and post-commit semantics for world events."""

from __future__ import annotations

from app import database
from app.world import framework, tick_loop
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
