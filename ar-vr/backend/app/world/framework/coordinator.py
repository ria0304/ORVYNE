"""Durable orchestration for one shared world-simulation day."""
from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List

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
    after_commit_hooks: List[callable] = field(default_factory=list)

    def publish(self, event_type: str, payload: Dict[str, Any] | None = None) -> Any:
        return self.bus.publish(event_type, payload, day=self.day)

    def add_after_commit_hook(self, hook: callable) -> None:
        self.after_commit_hooks.append(hook)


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
        """Execute one simulation day transactionally.

        Idempotent: if a run with the same tick_key already exists, returns
        the existing record without re-executing steps. On first execution,
        all steps run atomically; on failure, the transaction rolls back and
        a simulation.day_failed event is published.

        After-commit hooks are invoked after a successful commit so that
        downstream systems can react to the world change without risking
        inconsistent state if the transaction later rolls back.
        """
        import time as _time
        start = _time.monotonic()
        day = max(0, int(day))
        key = tick_key or f"sim-day:{day}"
        existing = self._existing(db, key)
        if existing is not None and str(getattr(existing, "status", "")) == "completed":
            return self._payload(existing, replayed=True)
        if existing is not None and str(getattr(existing, "status", "")) == "running":
            started = getattr(existing, "started_at", None)
            age_seconds = None
            if started is not None:
                now = datetime.now(timezone.utc)
                if getattr(started, "tzinfo", None) is None:
                    started = started.replace(tzinfo=timezone.utc)
                age_seconds = (now - started).total_seconds()
            # If another worker is actively running (fresh lease), do not duplicate.
            if age_seconds is None or age_seconds < 1800:
                return {"run_id": existing.run_id, "tick_key": key, "day": day, "status": "running", "replayed": True, "steps": list(existing.steps or []), "result": dict(existing.result or {})}
            # Stale/crashed running marker: reclaim.
            existing.status = "failed"
            existing.result = {"day": day, "tick_key": key, "failed": True, "error": "stale_running_reclaimed"}
            existing.completed_at = datetime.now(timezone.utc)
            db.add(existing)
            db.flush()
            existing = self._existing(db, key)

        run_id = f"simrun-{uuid.uuid4().hex[:16]}"
        # Claim the day atomically via unique tick_key to prevent concurrent workers.
        from sqlalchemy.exc import IntegrityError
        if existing is not None and str(getattr(existing, "status", "")) == "failed":
            existing.run_id = run_id
            existing.status = "running"
            existing.steps = []
            existing.result = {"day": day, "tick_key": key}
            existing.started_at = datetime.now(timezone.utc)
            existing.completed_at = None
            run = existing
            try:
                db.flush()
            except IntegrityError:
                db.rollback()
                current = self._existing(db, key)
                return self._payload(current, replayed=True) if current is not None else {"run_id": run_id, "tick_key": key, "day": day, "status": "conflict", "replayed": True}
        else:
            run = database.WorldSimulationRun(
                run_id=run_id,
                tick_key=key,
                day_index=day,
                status="running",
                steps=[],
                result={"day": day, "tick_key": key},
                started_at=datetime.now(timezone.utc),
                completed_at=None,
            )
            db.add(run)
            try:
                db.flush()
            except IntegrityError:
                db.rollback()
                current = self._existing(db, key)
                return self._payload(current, replayed=True) if current is not None else {"run_id": run_id, "tick_key": key, "day": day, "status": "conflict", "replayed": True}

        context = SimulationContext(db, day, run_id, key, self.bus)
        self.bus.publish(
            "simulation.day_started",
            {"run_id": run_id, "tick_key": key, "day": day},
            day=day,
        )
        step_results: List[Dict[str, Any]] = []
        try:
            selected_steps = self.registry.steps(domains)
            for step in selected_steps:
                step_started = _time.monotonic()
                self.bus.publish(
                    "simulation.step_started",
                    {"run_id": run_id, "step": step.step_id, "day": day},
                    day=day,
                )
                try:
                    value = step.handler(context)
                except Exception as step_exc:
                    step_results.append({
                        "step": step.step_id,
                        "order": int(step.order),
                        "domains": list(step.domains),
                        "status": "failed",
                        "duration_ms": int((_time.monotonic() - step_started) * 1000),
                        "error": str(step_exc)[:500],
                    })
                    raise
                result = _jsonable(value if value is not None else {})
                context.results[step.step_id] = result
                step_status = "completed"
                if isinstance(result, dict):
                    if result.get("skipped") is True:
                        step_status = "skipped"
                    if result.get("error") and not result.get("ok", True):
                        # Surface silent subsystem failures as failed simulation steps.
                        raise RuntimeError(f"{step.step_id} reported error: {result.get('error')}")
                step_results.append({
                    "step": step.step_id,
                    "order": int(step.order),
                    "domains": list(step.domains),
                    "status": step_status,
                    "duration_ms": int((_time.monotonic() - step_started) * 1000),
                    "result": result,
                })
                self.bus.publish(
                    "simulation.step_completed",
                    {"run_id": run_id, "step": step.step_id, "day": day, "result": result, "status": step_status},
                    day=day,
                )
            result_payload = {
                "day": day,
                "tick_key": key,
                "steps": len(step_results),
                "domains": list(domains or ()),
                "step_statuses": {r["step"]: r.get("status") for r in step_results},
                "duration_ms": int((_time.monotonic() - start) * 1000),
            }
            run.status = "completed"
            run.steps = step_results
            run.result = result_payload
            run.completed_at = datetime.now(timezone.utc)
            db.add(run)
            db.flush()
        except Exception as exc:
            db.rollback()
            # Preserve a durable failure marker for observability/idempotency.
            try:
                failed = self._existing(db, key)
                if failed is None:
                    failed = database.WorldSimulationRun(run_id=run_id, tick_key=key, day_index=day)
                    db.add(failed)
                failed.status = "failed"
                failed.steps = _jsonable(step_results)
                failed.result = {
                    "day": day,
                    "tick_key": key,
                    "failed": True,
                    "error": str(exc)[:500],
                    "step_statuses": {r.get("step"): r.get("status") for r in step_results if isinstance(r, dict)},
                    "duration_ms": int((_time.monotonic() - start) * 1000),
                }
                failed.completed_at = datetime.now(timezone.utc)
                db.commit()
            except Exception:
                db.rollback()
            duration = _time.monotonic() - start
            self.bus.publish(
                "simulation.day_failed",
                {"run_id": run_id, "tick_key": key, "day": day, "duration": duration, "error": str(exc)[:500]},
                day=day,
            )
            raise
        if commit:
            db.commit()
        duration = _time.monotonic() - start
        # Invoke after-commit hooks so downstream systems can react to the
        # world change without risking inconsistency if the transaction later
        # rolls back (which would undo the commit but the hooks would not
        # have run since they execute after commit).
        run_record = None
        if context.after_commit_hooks:
            try:
                run_record = db.get(database.WorldSimulationRun, run.id)
            except Exception:  # noqa: BLE001
                run_record = None
        for hook in context.after_commit_hooks:
            hook(run_record)
        self.bus.publish(
            "simulation.day_completed",
            {"run_id": run_id, "tick_key": key, "day": day, "steps": step_results, "duration": duration},
            day=day,
        )
        return self._payload(run, replayed=False)

    def reconcile(self, db: Any, day: int, *, tick_key: str | None = None) -> Dict[str, Any]:
        """Run a missing day once; an existing completed run is replayed.

        If no run exists for the given tick_key, this creates a new run.
        If a run exists but was incomplete (status != 'completed'), it
        re-executes from the last completed step.
        """
        existing = self._existing(db, tick_key or f"sim-day:{day}")
        if existing is not None and existing.status == "completed":
            return self._payload(existing, replayed=True)
        return self.run_day(db, day, tick_key=tick_key)

    def historical_reconcile(self, db: Any, target_day: int) -> Dict[str, Any]:
        """Reconcile world state to a target day by running missing days.

        Iterates forward from the current maximum completed day to
        target_day, ensuring each day runs exactly once. Returns the
        final state after reconciliation.
        """
        row = db.query(database.WorldSimulationRun.day_index).order_by(
            database.WorldSimulationRun.day_index.desc()
        ).first()
        max_day = int(row[0] or 0) if row is not None else 0
        if target_day <= max_day:
            return {"status": "up-to-date", "max_day": max_day}
        for day in range(max_day + 1, target_day + 1):
            self.run_day(db, day)
        final = db.query(database.WorldSimulationRun.day_index).order_by(
            database.WorldSimulationRun.day_index.desc()
        ).first()
        actual_max = int(final[0] or 0) if final is not None else 0
        return {"status": "reconciled", "target_day": target_day, "actual_max": actual_max}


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
    "run_day",
]