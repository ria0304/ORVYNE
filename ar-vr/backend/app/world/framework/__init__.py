"""Shared world simulation framework.

One durable coordinator orchestrates ordered domain tick steps, publishes
simulation events, and records each day exactly once.
"""
from __future__ import annotations

from . import steps as _steps  # noqa: F401 - registers built-in steps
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
    "get_event_bus",
    "get_step_registry",
    "handle_simulation_day",
    "publish",
    "register_step",
    "run_day",
    "subscribe",
]
