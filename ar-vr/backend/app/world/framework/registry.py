"""Ordered, thread-safe registry of world simulation tick steps."""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any, Callable, Iterable, List, Sequence, Tuple


@dataclass(frozen=True)
class SimulationStep:
    step_id: str
    handler: Callable[[Any], Any]
    order: int = 100
    domains: Tuple[str, ...] = ()


class StepRegistry:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._steps: dict[str, SimulationStep] = {}

    def register(self, step: SimulationStep) -> SimulationStep:
        if not step.step_id:
            raise ValueError("simulation step id is required")
        with self._lock:
            self._steps[step.step_id] = step
        return step

    def unregister(self, step_id: str) -> None:
        with self._lock:
            self._steps.pop(step_id, None)

    def steps(self, domains: Iterable[str] | None = None) -> List[SimulationStep]:
        selected = set(domains) if domains is not None else None
        with self._lock:
            rows = list(self._steps.values())
        if selected is not None:
            rows = [step for step in rows if selected.intersection(step.domains)]
        return sorted(rows, key=lambda step: (step.order, step.step_id))

    def clear(self) -> None:
        with self._lock:
            self._steps.clear()


_DEFAULT_REGISTRY = StepRegistry()


def register_step(
    step_id: str,
    *,
    order: int = 100,
    domains: Sequence[str] = (),
) -> Callable[[Callable[[Any], Any]], Callable[[Any], Any]]:
    def decorator(handler: Callable[[Any], Any]) -> Callable[[Any], Any]:
        _DEFAULT_REGISTRY.register(SimulationStep(step_id, handler, order, tuple(domains)))
        return handler

    return decorator


def get_step_registry() -> StepRegistry:
    return _DEFAULT_REGISTRY


__all__ = ["SimulationStep", "StepRegistry", "get_step_registry", "register_step"]
