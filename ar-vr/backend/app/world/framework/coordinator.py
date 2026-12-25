"""Durable orchestration for one shared world-simulation day."""
from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List

from sqlalchemy.exc import IntegrityError

from ... import database
from ...job_worker import register_handler
from .events import WorldEventBus, get_event_bus
from .registry import StepRegistry, get_step_registry

logger = logging.getLogger(__name__)
SIMULATION_DAY_JOB = "world_simulation_day"


@dataclass
class SimulationContext:
    db: Any
    day: int
    run_id: str
    tick_key: str
    bus: WorldEventBus
    results: Dict[str, Any] = field(default_factory=dict)

    def publish(self, event_type: str, payload: Dict[str, Any] | None = None) -> Any:
        return self.bus.publish(event_type, payload, day=self.day)


def _jsonable(value: Any) -> Any:
    try:
        json.dumps(value)
        return value
    except (TypeError, ValueError):
        if isinstance(value, dict):
            return {str(k): _jsonable(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [_jsonable(v) for v in value]
        return str(value)


class SimulationCoordinator:
    def __init__(
        self,
        registry: StepRegistry | None = None,
        bus: WorldEventBus | None = None,
    ) -> None:
        self.registry = registry or get_step_registry()
        self.bus = bus or get_event_bus()

    def _existing(self, db: Any, tick_key: str) -> Any:
        return db.query(database.WorldSimulationRun).filter_by(tick_key=tick_key).first()

    @staticmethod
    def _payload(run: Any, *, replayed: bool) -> Dict[str, Any]:
        return {
            "run_id": run.run_id,
            "tick_key": run.tick_key,
            "day": int(run.day_index),
            "status": run.status,
            "replayed": replayed,
            "steps": list(run.steps or []),
            "result": dict(run.result or {}),
        }

    def run_day(
        self,
        db: Any,
        day: int,
        *,
        tick_key: str | None = None,
        domains: List[str] | None = None,
        commit: bool = True,
    ) -> Dict[str, Any]:
        day = max(0, int(day))
        key = tick_key or f"sim-day:{day}"
        existing = self._existing(db, key)
        if existing is not None:
            return self._payload(existing, replayed=True)

        run_id = f"simrun-{uuid.uuid4().hex[:16]}"
        context = SimulationContext(db, day, run_id, key, self.bus)
        self.bus.publish(
            "simulation.day_started",
            {"run_id": run_id, "tick_key": key, "day": day},
            day=day,
        )
        step_results: List[Dict[str, Any]] = []
        try:
            for step in self.registry.steps(domains):
                self.bus.publish(
                    "simulation.step_started",
                    {"run_id": run_id, "step": step.step_id, "day": day},
                    day=day,
                )
                value = step.handler(context)
                result = _jsonable(value if value is not None else {})
                context.results[step.step_id] = result
                step_results.append({
                    "step": step.step_id,
                    "order": int(step.order),
                    "domains": list(step.domains),
                    "result": result,
                })
                self.bus.publish(
                    "simulation.step_completed",
                    {"run_id": run_id, "step": step.step_id, "day": day, "result": result},
                    day=day,
                )
            result_payload = {
                "day": day,
                "tick_key": key,
                "steps": len(step_results),
                "domains": list(domains or ()),
            }
            run = database.WorldSimulationRun(
                run_id=run_id,
                tick_key=key,
                day_index=day,
                status="completed",
                steps=step_results,
                result=result_payload,
                completed_at=datetime.now(timezone.utc),
            )
            db.add(run)
            db.flush()
            if commit:
                db.commit()
        except Exception:
            db.rollback()
            self.bus.publish(
                "simulation.day_failed",
                {"run_id": run_id, "tick_key": key, "day": day},
                day=day,
            )
            raise
        self.bus.publish(
            "simulation.day_completed",
            {"run_id": run_id, "tick_key": key, "day": day, "steps": step_results},
            day=day,
        )
        return self._payload(run, replayed=False)

    def reconcile(self, db: Any, day: int, *, tick_key: str | None = None) -> Dict[str, Any]:
        """Run a missing day once; an existing completed run is replayed."""
        return self.run_day(db, day, tick_key=tick_key)


_DEFAULT_COORDINATOR = SimulationCoordinator()


def run_day(db: Any, day: int, **kwargs: Any) -> Dict[str, Any]:
    return _DEFAULT_COORDINATOR.run_day(db, day, **kwargs)


@register_handler(SIMULATION_DAY_JOB)
def handle_simulation_day(db: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    day = int((payload or {}).get("day") or 0)
    return _DEFAULT_COORDINATOR.run_day(db, day)


__all__ = [
    "SIMULATION_DAY_JOB",
    "SimulationContext",
    "SimulationCoordinator",
    "handle_simulation_day",
    "run_day",
]
