"""Shared world simulation framework.

One durable coordinator orchestrates ordered domain tick steps, publishes
simulation events, and records each day exactly once.
"""
from __future__ import annotations

from . import steps as _steps  # noqa: F401 - registers built-in steps
from .durable_events import enqueue_domain_event, local_gateway_id, pump_domain_events
from .coordinator import (
    SIMULATION_DAY_JOB,
    SimulationContext,
    SimulationCoordinator,
    handle_simulation_day,
    run_day,
)
from .events import DomainEvent, WorldEventBus, get_event_bus, publish, subscribe
from .registry import SimulationStep, StepRegistry, get_step_registry, register_step

__all__ = [
    "SIMULATION_DAY_JOB",
    "DomainEvent",
    "SimulationContext",
    "SimulationCoordinator",
    "SimulationStep",
    "StepRegistry",
    "WorldEventBus",
    "enqueue_domain_event",
    "get_event_bus",
    "get_step_registry",
    "handle_simulation_day",
    "local_gateway_id",
    "publish",
    "pump_domain_events",
    "register_step",
    "run_day",
    "subscribe",
]
