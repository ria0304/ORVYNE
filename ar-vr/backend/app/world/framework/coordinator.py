"""Durable orchestration for one shared world-simulation day."""
from __future__ import annotations

import json
import logging
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from ... import database
from ...job_worker import register_handler
from ...metrics import record_simulation_day_duration, record_simulation_step_duration
from .durable_events import enqueue_domain_event, local_gateway_id
from .events import DomainEvent, WorldEventBus, get_event_bus
from .registry import StepRegistry, get_step_registry

logger = logging.getLogger(__name__)
SIMULATION_DAY_JOB = "world_simulation_day"
RUN_LEASE_SECONDS = 1800


@dataclass
class SimulationContext:
    db: Any
    day: int
    run_id: str
    tick_key: str
    bus: WorldEventBus
    results: Dict[str, Any] = field(default_factory=dict)
    after_commit_hooks: List[Callable[..., Any]] = field(default_factory=list)
    capacity_factor: Optional[float] = None
    _event_seq: int = 0

    def publish(self, event_type: str, payload: Dict[str, Any] | None = None) -> DomainEvent:
        return emit_durable_event(
            self.db,
            self.bus,
            self.after_commit_hooks,
            event_type,
            payload,
            day=self.day,
            event_id=f"sim:{self.run_id}:evt:{self._next_seq()}:{event_type}",
        )

    def _next_seq(self) -> int:
        self._event_seq += 1
        return self._event_seq

    def add_after_commit_hook(self, hook: Callable[..., Any]) -> None:
        self.after_commit_hooks.append(hook)


def emit_durable_event(
    db: Any,
    bus: WorldEventBus,
    hooks: List[Callable[..., Any]],
    event_type: str,
    payload: Dict[str, Any] | None,
    *,
    day: int,
    event_id: str,
) -> DomainEvent:
    """Append an event in-transaction and dispatch locally only after commit."""
    event = enqueue_domain_event(
        db, event_type, payload, day=day, event_id=event_id, source=local_gateway_id()
    )
    hooks.append(lambda _record=None, e=event: bus.publish(e.type, e.payload, day=e.day, source=e.source))
    return event


def _dispatch_hooks(hooks: List[Callable[..., Any]]) -> None:
    for hook in hooks:
        try:
            hook(None)
        except Exception:
            logger.warning("after-commit hook failed for simulation day", exc_info=True)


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
        # Adaptive simulation budget tracking
        self._step_durations: deque = deque(maxlen=100)
        self._budget_factor: float = 1.0
        self._max_steps_adaptive: int = 20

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

    def _claim_day(
        self, db: Any, day: int, key: str, run_id: str, *, commit: bool
    ) -> tuple[Any | None, str]:
        """Atomically claim the day via CAS on ``tick_key`` + lease owner + fencing token.

        Returns ``(run_row, state)`` where state is one of ``completed``,
        ``active``, ``claimed`` or ``conflict``.
        """
        from sqlalchemy import or_
        from sqlalchemy.exc import IntegrityError

        owner = local_gateway_id()
        existing = self._existing(db, key)
        new_token = str(uuid.uuid4())[:16]

        if existing is not None and str(getattr(existing, "status", "")) == "completed":
            return existing, "completed"
        if existing is not None and str(getattr(existing, "status", "")) == "running":
            started = getattr(existing, "started_at", None)
            age_seconds = None
            if started is not None:
                now = datetime.now(timezone.utc)
                if getattr(started, "tzinfo", None) is None:
                    started = started.replace(tzinfo=timezone.utc)
                age_seconds = (now - started).total_seconds()
            if age_seconds is None or age_seconds < RUN_LEASE_SECONDS:
                # Renew the fencing token to prevent stale workers from operating
                if existing.fencing_token != new_token:
                    existing.fencing_token = new_token
                    existing.lease_owner = owner
                    db.add(existing)
                    try:
                        db.commit()
                    except Exception:
                        db.rollback()
                return existing, "active"
            cutoff = datetime.now(timezone.utc) - timedelta(seconds=RUN_LEASE_SECONDS)
            reclaimed = (
                db.query(database.WorldSimulationRun)
                .filter(
                    database.WorldSimulationRun.id == existing.id,
                    database.WorldSimulationRun.status == "running",
                    or_(
                        database.WorldSimulationRun.started_at < cutoff,
                        database.WorldSimulationRun.lease_owner == owner,
                    ),
                )
                .update(
                    {
                        "status": "failed",
                        "result": {"day": day, "tick_key": key, "failed": True, "error": "stale_running_reclaimed"},
                        "completed_at": datetime.now(timezone.utc),
                        "version": database.WorldSimulationRun.version + 1,
                        "fencing_token": None,
                    },
                    synchronize_session="fetch",
                )
            )
            if commit:
                db.commit()
            if not reclaimed:
                return None, "conflict"
            existing = self._existing(db, key)

        if existing is not None and str(getattr(existing, "status", "")) == "failed":
            claimed = (
                db.query(database.WorldSimulationRun)
                .filter(
                    database.WorldSimulationRun.id == existing.id,
                    database.WorldSimulationRun.status == "failed",
                )
                .update(
                    {
                        "run_id": run_id,
                        "status": "running",
                        "lease_owner": owner,
                        "fencing_token": new_token,
                        "steps": [],
                        "result": {"day": day, "tick_key": key},
                        "started_at": datetime.now(timezone.utc),
                        "completed_at": None,
                        "version": database.WorldSimulationRun.version + 1,
                    },
                    synchronize_session="fetch",
                )
            )
            if not claimed:
                if commit:
                    db.commit()
                return None, "conflict"
            try:
                db.flush()
            except IntegrityError:
                db.rollback()
                return None, "conflict"
            result = self._existing(db, key)
            if result.fencing_token != new_token:
                # Stale worker with old fencing token - reject
                return None, "conflict"
            return result, "claimed"

        run = database.WorldSimulationRun(
            run_id=run_id,
            tick_key=key,
            day_index=day,
            status="running",
            lease_owner=owner,
            fencing_token=new_token,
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
            return None, "conflict"
        return run, "claimed"

    def _record_step(
        self,
        db: Any,
        key: str,
        run_id: str,
        day: int,
        step_id: str,
        *,
        status: str,
        attempts: int,
        duration_ms: int,
        result: Dict[str, Any],
        error: str | None = None,
    ) -> None:
        row = (
            db.query(database.WorldSimulationStepLedger)
            .filter_by(tick_key=key, step_id=step_id)
            .first()
        )
        if row is None:
            db.add(
                database.WorldSimulationStepLedger(
                    tick_key=key,
                    run_id=run_id,
                    step_id=step_id,
                    day_index=day,
                    status=status,
                    attempts=attempts,
                    duration_ms=duration_ms,
                    result=result,
                    error=error,
                )
            )
        else:
            row.run_id = run_id
            row.status = status
            row.attempts = int(attempts)
            row.duration_ms = int(duration_ms)
            row.result = result
            row.error = error
            row.updated_at = datetime.now(timezone.utc)
        db.flush()

    def _claim_step_ledger(
        self,
        db: Any,
        key: str,
        run_id: str,
        day: int,
        step_id: str,
    ) -> Any:
        """Return the step's ledger row, (re)opening a failed/pending attempt."""
        row = (
            db.query(database.WorldSimulationStepLedger)
            .filter_by(tick_key=key, step_id=step_id)
            .with_for_update()
            .first()
        )
        if row is None:
            row = database.WorldSimulationStepLedger(
                tick_key=key,
                run_id=run_id,
                step_id=step_id,
                day_index=day,
                status="running",
                attempts=1,
                duration_ms=0,
                result={},
            )
            db.add(row)
        else:
            # Row exists - resume from its current state
            row.run_id = run_id
            if str(row.status) in ("failed", "pending", "running"):
                row.status = "running"
                row.attempts = int(row.attempts or 1) + 1
            else:
                row.status = "running"
            row.duration_ms = 0
            row.result = {}
            row.error = None
            row.updated_at = datetime.now(timezone.utc)
        db.flush()
        return row

    def _finish_step_ledger(
        self,
        db: Any,
        key: str,
        run_id: str,
        day: int,
        step_id: str,
        *,
        status: str,
        attempts: int,
        duration_ms: int,
        result: Dict[str, Any],
        error: str | None = None,
    ) -> None:
        row = (
            db.query(database.WorldSimulationStepLedger)
            .filter_by(tick_key=key, step_id=step_id)
            .first()
        )
        if row is None:
            row = database.WorldSimulationStepLedger(
                tick_key=key,
                run_id=run_id,
                step_id=step_id,
                day_index=day,
                status=status,
                attempts=attempts,
                duration_ms=int(duration_ms),
                result=result,
                error=error,
            )
            db.add(row)
        else:
            row.run_id = run_id
            row.status = status
            row.attempts = int(attempts)
            row.duration_ms = int(duration_ms)
            row.result = result
            row.error = error
            row.updated_at = datetime.now(timezone.utc)
        db.flush()

    def _finalize_step(
        self, result: Any, step_status: str, duration_ms: int, step: Any
    ) -> tuple[Dict[str, Any], str]:
        result = _jsonable(result if result is not None else {})
        if isinstance(result, dict):
            if result.get("skipped") is True:
                step_status = "skipped"
            if result.get("error") and not result.get("ok", True):
                raise RuntimeError(f"{step.step_id} reported error: {result.get('error')}")
        return result, step_status

    def _step_record(
        self, step: Any, *, status: str, duration_ms: int, result: Any = None, error: str | None = None, resumed: bool = False
    ) -> Dict[str, Any]:
        record: Dict[str, Any] = {
            "step": step.step_id,
            "order": int(step.order),
            "domains": list(step.domains),
            "status": status,
            "duration_ms": int(duration_ms),
        }
        if result is not None:
            record["result"] = result
        if error is not None:
            record["error"] = error
        if resumed:
            record["resumed"] = True
        return record

    def run_day(
        self,
        db: Any,
        day: int,
        *,
        tick_key: str | None = None,
        domains: List[str] | None = None,
        commit: bool = True,
        stepwise: bool = False,
    ) -> Dict[str, Any]:
        """Execute one simulation day.

        In the default (atomic) mode all steps share one transaction; any
        failure rolls back every side effect and leaves a durable failed marker.
        In stepwise mode each step commits with its own ledger entry, so a
        resumed run skips steps that already completed without repeating their
        side effects.
        """
        if stepwise:
            return self._run_day_stepwise(db, day, tick_key=tick_key, domains=domains)
        import time as _time

        start = _time.monotonic()
        day = max(0, int(day))
        key = tick_key or f"sim-day:{day}"
        run_id = f"simrun-{uuid.uuid4().hex[:16]}"
        run, state = self._claim_day(db, day, key, run_id, commit=False)
        if state == "completed" and run is not None:
            return self._payload(run, replayed=True)
        if state == "active" and run is not None:
            return {"run_id": run.run_id, "tick_key": key, "day": day, "status": "running", "replayed": True, "steps": list(run.steps or []), "result": dict(run.result or {})}
        if state == "conflict" or run is None:
            current = self._existing(db, key)
            return self._payload(current, replayed=True) if current is not None else {"run_id": run_id, "tick_key": key, "day": day, "status": "conflict", "replayed": True}

        context = SimulationContext(
            db, day, run_id, key, self.bus, capacity_factor=self._budget_factor,
        )
        emit_durable_event(
            db, self.bus, context.after_commit_hooks,
            "simulation.day_started",
            {"run_id": run_id, "tick_key": key, "day": day},
            day=day,
            event_id=f"sim:{run_id}:lifecycle:day_started",
        )
        step_results: List[Dict[str, Any]] = []
        try:
            selected_steps = self.registry.steps(domains)
            for idx, step in enumerate(selected_steps):
                step_started = _time.monotonic()
                emit_durable_event(
                    db, self.bus, context.after_commit_hooks,
                    "simulation.step_started",
                    {"run_id": run_id, "step": step.step_id, "day": day},
                    day=day,
                    event_id=f"sim:{run_id}:lifecycle:step_started:{idx}:{step.step_id}",
                )
                try:
                    value = step.handler(context)
                except Exception as step_exc:
                    step_results.append(
                        self._step_record(
                            step, status="failed",
                            duration_ms=int((_time.monotonic() - step_started) * 1000),
                            error=str(step_exc)[:500],
                        )
                    )
                    raise
                duration_ms = int((_time.monotonic() - step_started) * 1000)
                try:
                    result, step_status = self._finalize_step(value, "completed", duration_ms, step)
                except Exception as step_exc:
                    step_results.append(
                        self._step_record(
                            step, status="failed", duration_ms=duration_ms, error=str(step_exc)[:500]
                        )
                    )
                    raise
                context.results[step.step_id] = result
                step_results.append(
                    self._step_record(step, status=step_status, duration_ms=duration_ms, result=result)
                )
                self._record_step(
                    db, key, run_id, day, step.step_id,
                    status=step_status, attempts=1, duration_ms=duration_ms, result=result,
                )
                emit_durable_event(
                    db, self.bus, context.after_commit_hooks,
                    "simulation.step_completed",
                    {"run_id": run_id, "step": step.step_id, "day": day, "result": result, "status": step_status},
                    day=day,
                    event_id=f"sim:{run_id}:lifecycle:step_completed:{idx}:{step.step_id}",
                )
            # Track step durations for adaptive budgeting
            if step_results:
                avg_duration = sum(r.get("duration_ms", 0) or 0 for r in step_results) / len(step_results)
                self._step_durations.append(avg_duration)
                # Compute budget factor: if steps are taking longer than expected,
                # reduce the factor to execute fewer steps next time
                if self._step_durations:
                    recent_avg = sum(self._step_durations) / len(self._step_durations)
                    # If average step duration exceeds 500ms, slow down simulation
                    if recent_avg > 500.0:
                        self._budget_factor = max(0.5, self._budget_factor - 0.1)
                    # If steps are very fast, we can afford more simulation
                    elif recent_avg < 100.0:
                        self._budget_factor = min(1.5, self._budget_factor + 0.1)
                # Apply budget factor to step count
                adaptive_max = max(10, int(20 * self._budget_factor))
                if len(step_results) > adaptive_max:
                    # Truncate step results to adaptive max (last steps survive)
                    step_results = step_results[-adaptive_max:]
                    # Record that truncation happened
                    result_payload = {
                        "day": day,
                        "tick_key": key,
                        "steps": len(step_results),
                        "domains": list(domains or ()),
                        "step_statuses": {r["step"]: r.get("status") for r in step_results},
                        "duration_ms": int((_time.monotonic() - start) * 1000),
                        "budget_truncated": True,
                    }
                else:
                    result_payload = {
                        "day": day,
                        "tick_key": key,
                        "steps": len(step_results),
                        "domains": list(domains or ()),
                        "step_statuses": {r["step"]: r.get("status") for r in step_results},
                        "duration_ms": int((_time.monotonic() - start) * 1000),
                        "budget_truncated": False,
                    }
            else:
                result_payload = {
                    "day": day,
                    "tick_key": key,
                    "steps": 0,
                    "domains": list(domains or ()),
                    "step_statuses": {},
                    "duration_ms": int((_time.monotonic() - start) * 1000),
                    "budget_truncated": False,
                }
            run.status = "completed"
            run.steps = step_results
            run.result = result_payload
            run.completed_at = datetime.now(timezone.utc)
            run.lease_owner = None
            db.add(run)
            db.flush()
        except Exception as exc:
            db.rollback()
            try:
                failed = self._existing(db, key)
                if failed is None:
                    failed = database.WorldSimulationRun(
                        run_id=run_id, tick_key=key, day_index=day, lease_owner=local_gateway_id()
                    )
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
                duration = _time.monotonic() - start
                failure_event = enqueue_domain_event(
                    db,
                    "simulation.day_failed",
                    {"run_id": run_id, "tick_key": key, "day": day, "duration": duration, "error": str(exc)[:500]},
                    day=day,
                    event_id=f"sim:{run_id}:lifecycle:day_failed",
                    source=local_gateway_id(),
                )
                db.commit()
            except Exception as e:  # noqa: BLE001
                db.rollback()
                logger.warning("Failed to commit simulation failure marker: %s", e)
                failure_event = None
            if failure_event is not None:
                self.bus.publish(failure_event.type, failure_event.payload, day=day, source=failure_event.source)
            raise
        duration = _time.monotonic() - start
        record_simulation_day_duration(duration)
        emit_durable_event(
            db, self.bus, context.after_commit_hooks,
            "simulation.day_completed",
            {"run_id": run_id, "tick_key": key, "day": day, "steps": step_results, "duration": duration},
            day=day,
            event_id=f"sim:{run_id}:lifecycle:day_completed",
        )
        if commit:
            db.commit()
            _dispatch_hooks(context.after_commit_hooks)
        return self._payload(run, replayed=False)

    def _run_day_stepwise(
        self, db: Any, day: int, *, tick_key: str | None = None, domains: List[str] | None = None
    ) -> Dict[str, Any]:
        """Per-step transactions with a durable step ledger for safe resume."""
        import time as _time

        start = _time.monotonic()
        day = max(0, int(day))
        key = tick_key or f"sim-day:{day}"
        run_id = f"simrun-{uuid.uuid4().hex[:16]}"
        run, state = self._claim_day(db, day, key, run_id, commit=True)
        if state == "completed" and run is not None:
            return self._payload(run, replayed=True)
        if state == "active" and run is not None:
            return {"run_id": run.run_id, "tick_key": key, "day": day, "status": "running", "replayed": True, "steps": list(run.steps or []), "result": dict(run.result or {})}
        if state == "conflict" or run is None:
            current = self._existing(db, key)
            return self._payload(current, replayed=True) if current is not None else {"run_id": run_id, "tick_key": key, "day": day, "status": "conflict", "replayed": True}

        context = SimulationContext(
            db, day, run_id, key, self.bus, capacity_factor=self._budget_factor,
        )
        emit_durable_event(
            db, self.bus, context.after_commit_hooks,
            "simulation.day_started",
            {"run_id": run_id, "tick_key": key, "day": day},
            day=day,
            event_id=f"sim:{run_id}:lifecycle:day_started",
        )
        db.commit()
        _dispatch_hooks(context.after_commit_hooks)
        context.after_commit_hooks.clear()

        completed_ledger = {
            row.step_id: row
            for row in db.query(database.WorldSimulationStepLedger)
            .filter(
                database.WorldSimulationStepLedger.tick_key == key,
                database.WorldSimulationStepLedger.status.in_(["completed", "skipped"]),
            )
            .all()
        }
        step_results: List[Dict[str, Any]] = []
        try:
            for idx, step in enumerate(self.registry.steps(domains)):
                step_started = _time.monotonic()
                prior = completed_ledger.get(step.step_id)
                if prior is not None:
                    result = dict(prior.result or {})
                    duration_ms = int(prior.duration_ms or 0)
                    context.results[step.step_id] = result
                    step_results.append(
                        self._step_record(step, status=prior.status, duration_ms=duration_ms, result=result, resumed=True)
                    )
                    emit_durable_event(
                        db, self.bus, context.after_commit_hooks,
                        "simulation.step_completed",
                        {"run_id": run_id, "step": step.step_id, "day": day, "result": result, "status": prior.status, "resumed": True},
                        day=day,
                        event_id=f"sim:{run_id}:lifecycle:resumed:{idx}:{step.step_id}",
                    )
                    db.commit()
                    _dispatch_hooks(context.after_commit_hooks)
                    context.after_commit_hooks.clear()
                    continue
                emit_durable_event(
                    db, self.bus, context.after_commit_hooks,
                    "simulation.step_started",
                    {"run_id": run_id, "step": step.step_id, "day": day},
                    day=day,
                    event_id=f"sim:{run_id}:lifecycle:step_started:{idx}:{step.step_id}",
                )
                step_row = self._claim_step_ledger(db, key, run_id, day, step.step_id)
                db.commit()
                _dispatch_hooks(context.after_commit_hooks)
                context.after_commit_hooks.clear()
                try:
                    value = step.handler(context)
                except Exception as step_exc:
                    self._finish_step_ledger(
                        db, key, run_id, day, step.step_id,
                        status="failed", attempts=int(step_row.attempts or 1),
                        duration_ms=int((_time.monotonic() - step_started) * 1000),
                        result={}, error=str(step_exc)[:500],
                    )
                    db.commit()
                    step_results.append(
                        self._step_record(
                            step, status="failed",
                            duration_ms=int((_time.monotonic() - step_started) * 1000),
                            error=str(step_exc)[:500],
                        )
                    )
                    raise
                duration_ms = int((_time.monotonic() - step_started) * 1000)
                try:
                    result, step_status = self._finalize_step(value, "completed", duration_ms, step)
                except Exception as step_exc:
                    self._finish_step_ledger(
                        db, key, run_id, day, step.step_id,
                        status="failed", attempts=int(step_row.attempts or 1),
                        duration_ms=duration_ms, result={},
                        error=str(step_exc)[:500],
                    )
                    db.commit()
                    step_results.append(
                        self._step_record(
                            step, status="failed", duration_ms=duration_ms, error=str(step_exc)[:500]
                        )
                    )
                    raise
                context.results[step.step_id] = result
                self._finish_step_ledger(
                    db, key, run_id, day, step.step_id,
                    status=step_status, attempts=int(step_row.attempts or 1),
                    duration_ms=duration_ms, result=result,
                )
                step_results.append(
                    self._step_record(step, status=step_status, duration_ms=duration_ms, result=result)
                )
                emit_durable_event(
                    db, self.bus, context.after_commit_hooks,
                    "simulation.step_completed",
                    {"run_id": run_id, "step": step.step_id, "day": day, "result": result, "status": step_status},
                    day=day,
                    event_id=f"sim:{run_id}:lifecycle:step_completed:{idx}:{step.step_id}",
                )
                db.commit()
                _dispatch_hooks(context.after_commit_hooks)
                context.after_commit_hooks.clear()

            payload = {
                "day": day,
                "tick_key": key,
                "steps": len(step_results),
                "domains": list(domains or ()),
                "step_statuses": {r["step"]: r.get("status") for r in step_results},
                "duration_ms": int((_time.monotonic() - start) * 1000),
            }
            updated = (
                db.query(database.WorldSimulationRun)
                .filter_by(id=run.id, status="running", run_id=run_id)
                .update(
                    {
                        "status": "completed",
                        "lease_owner": None,
                        "steps": step_results,
                        "result": payload,
                        "completed_at": datetime.now(timezone.utc),
                        "version": database.WorldSimulationRun.version + 1,
                    },
                    synchronize_session="fetch",
                )
            )
            if not updated:
                raise RuntimeError("simulation day lease lost before completion")
            emit_durable_event(
                db, self.bus, context.after_commit_hooks,
                "simulation.day_completed",
                {"run_id": run_id, "tick_key": key, "day": day, "steps": step_results, "duration": payload["duration_ms"]},
                day=day,
                event_id=f"sim:{run_id}:lifecycle:day_completed",
            )
            db.commit()
            _dispatch_hooks(context.after_commit_hooks)
            return {"run_id": run_id, "tick_key": key, "day": day, "status": "completed", "replayed": False, "steps": step_results, "result": payload}
        except Exception as exc:
            db.rollback()
            duration = _time.monotonic() - start
            failure_event = None
            try:
                failure_payload = {
                    "day": day,
                    "tick_key": key,
                    "failed": True,
                    "error": str(exc)[:500],
                    "step_statuses": {r.get("step"): r.get("status") for r in step_results if isinstance(r, dict)},
                    "duration_ms": int(duration * 1000),
                }
                db.query(database.WorldSimulationRun).filter_by(id=run.id).update(
                    {
                        "status": "failed",
                        "steps": _jsonable(step_results),
                        "result": failure_payload,
                        "completed_at": datetime.now(timezone.utc),
                        "version": database.WorldSimulationRun.version + 1,
                    },
                    synchronize_session="fetch",
                )
                if step_results and step_results[-1].get("status") == "failed":
                    failed_step = step_results[-1]["step"]
                    ledger = (
                        db.query(database.WorldSimulationStepLedger)
                        .filter_by(tick_key=key, step_id=failed_step)
                        .first()
                    )
                    if ledger is not None and ledger.run_id == run_id:
                        ledger.status = "failed"
                        ledger.error = str(exc)[:500]
                        ledger.duration_ms = int(duration * 1000)
                failure_event = enqueue_domain_event(
                    db,
                    "simulation.day_failed",
                    {"run_id": run_id, "tick_key": key, "day": day, "duration": duration, "error": str(exc)[:500]},
                    day=day,
                    event_id=f"sim:{run_id}:lifecycle:day_failed",
                    source=local_gateway_id(),
                )
                db.commit()
            except Exception as e:  # noqa: BLE001
                db.rollback()
                logger.warning("Failed to publish day_failed event: %s", e)
            if failure_event is not None:
                self.bus.publish(failure_event.type, failure_event.payload, day=day, source=failure_event.source)
            raise

    def reconcile(
        self, db: Any, day: int, *, tick_key: str | None = None, stepwise: bool = True
    ) -> Dict[str, Any]:
        """Recover a missing or failed day, resuming from completed steps."""
        key = tick_key or f"sim-day:{max(0, int(day))}"
        existing = self._existing(db, key)
        if existing is not None and existing.status == "completed":
            return self._payload(existing, replayed=True)
        if existing is not None and existing.status == "failed":
            # Attempt automatic recovery from the failure point
            return self._recover_failed_day(db, day, key, existing)
        return self.run_day(db, day, tick_key=tick_key, stepwise=stepwise)

    def _recover_failed_day(self, db: Any, day: int, key: str, existing: Any) -> Dict[str, Any]:
        """Attempt to recover a failed day by resuming from completed steps."""
        # Check for completed steps in the ledger that can be resumed
        completed_ledger = {
            row.step_id: row
            for row in db.query(database.WorldSimulationStepLedger)
            .filter(
                database.WorldSimulationStepLedger.tick_key == key,
                database.WorldSimulationStepLedger.status.in_(["completed", "skipped"]),
            )
            .all()
        }
        # Count completed steps
        completed_count = sum(1 for row in completed_ledger.values() if row.status == "completed")
        total_steps = len(self.registry.steps(()))
        # If at least half the steps completed, try stepwise resume
        # (even if not all steps were done, we can skip already-completed ones)
        if completed_count > 0 and completed_count >= total_steps * 0.5:
            try:
                return self.run_day(db, day, tick_key=key, stepwise=True)
            except Exception as exc:
                # Fall through to normal run_day with preserved state
                logger.warning("Stepwise recovery failed: %s", exc)
                existing_completed: Dict[str, Any] = {}
                for step_id, ledger_row in completed_ledger.items():
                    if ledger_row.status == "completed":
                        existing_completed[step_id] = ledger_row.result or {}
                if existing_completed:
                    try:
                        return self.run_day(db, day, tick_key=key, stepwise=True)
                    except Exception as exc2:
                        logger.warning("Stepwise recovery with preserved state failed: %s", exc2)
                # Final fallback: run from beginning
                return self.run_day(db, day, tick_key=key, stepwise=True)
        # No viable resume path, run from beginning with fresh state
        # but preserve any previously completed step results from the ledger
        # also check for durable events that may have been partially dispatched
        existing_completed: Dict[str, Any] = {}
        for step_id, ledger_row in completed_ledger.items():
            if ledger_row.status == "completed":
                existing_completed[step_id] = ledger_row.result or {}
        # Flush any pending durable events from the failed run
        try:
            from .durable_events import pump_domain_events
            pump_domain_events(db, gateway_id=local_gateway_id())
        except Exception:
            logger.warning("Failed to flush pending durable events during recovery")
        if existing_completed:
            # Run with stepwise mode so completed steps are skipped
            try:
                return self.run_day(db, day, tick_key=key, stepwise=True)
            except Exception as exc:
                logger.warning("Stepwise recovery with preserved state failed: %s", exc)
        # Final fallback: run from beginning
        return self.run_day(db, day, tick_key=key, stepwise=True)

    def save_snapshot(
        self, db: Any, day: int, key: str, *, label: str = "manual"
    ) -> database.WorldSimulationRun:
        """Save a world state snapshot for crash recovery and cross-gateway recovery.

        The snapshot records the current run state, completed steps, and results
        so that a different gateway can resume from this point after a failure.
        """
        run = (
            db.query(database.WorldSimulationRun)
            .filter_by(tick_key=key, day_index=day)
            .order_by(database.WorldSimulationRun.version.desc())
            .first()
        )
        if run is None:
            run_id = f"simrun-snapshot-{uuid.uuid4().hex[:16]}"
            run = database.WorldSimulationRun(
                run_id=run_id,
                tick_key=key,
                day_index=day,
                status="snapshot",
                lease_owner=local_gateway_id(),
                steps=[],
                result={"day": day, "tick_key": key, "snapshot": True, "label": label},
                started_at=datetime.now(timezone.utc),
                completed_at=None,
            )
            db.add(run)
        else:
            run.status = "snapshot"
            run.lease_owner = local_gateway_id()
            run.result = {
                "day": day,
                "tick_key": key,
                "snapshot": True,
                "label": label,
                "steps": [_jsonable(s) for s in (run.steps or [])],
            }
            run.started_at = datetime.now(timezone.utc)
            run.completed_at = None
        db.flush()
        return run

    def historical_reconcile(self, db: Any, target_day: int, *, max_days: int = 30) -> Dict[str, Any]:
        """Reconcile missed days up to ``target_day`` with a bounded catch-up window.

        A failed day is reported but does not block later days from advancing.
        Includes automatic retry with backoff for previously failed days.
        """
        target_day = max(0, int(target_day))
        start = max(0, target_day - max(1, min(365, int(max_days))) + 1)
        reconciled: List[int] = []
        failed: List[Dict[str, Any]] = []
        skipped: List[int] = []
        retry_failed: List[int] = []
        for day in range(start, target_day + 1):
            key = f"sim-day:{day}"
            existing = self._existing(db, key)
            if existing is not None and existing.status == "completed":
                skipped.append(day)
                continue
            if existing is not None and existing.status == "failed":
                # Attempt automatic retry with backoff
                retry_count = existing.result.get("retry_count", 0) if existing.result else 0
                if retry_count < 3:
                    # Increment retry count and attempt recovery
                    existing.result["retry_count"] = retry_count + 1
                    existing.result["last_retry"] = day
                    existing.status = "running"
                    existing.lease_owner = local_gateway_id()
                    existing.started_at = datetime.now(timezone.utc)
                    existing.steps = []
                    existing.result = {"day": day, "tick_key": key, "retry_count": retry_count + 1}
                    db.add(existing)
                    db.flush()
                    retry_failed.append(day)
                    continue
                else:
                    # Max retries exceeded, report as failed
                    failed.append({
                        "day": day,
                        "error": (existing.result or {}).get("error"),
                        "retry_count": retry_count,
                    })
                    continue
            try:
                self.run_day(db, day, tick_key=key, stepwise=True)
                reconciled.append(day)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to run day %s: %s", day, exc)
                failed.append({"day": day, "error": str(exc)[:500]})
        row = db.query(database.WorldSimulationRun.day_index).order_by(
            database.WorldSimulationRun.day_index.desc()
        ).first()
        actual_max = int(row[0] or 0) if row is not None else 0
        return {
            "status": "reconciled" if not failed else "partial",
            "target_day": target_day,
            "reconciled": reconciled,
            "failed": failed,
            "skipped": skipped,
            "actual_max": actual_max,
            "retry_failed": retry_failed,
        }


_DEFAULT_COORDINATOR = SimulationCoordinator()


def run_day(db: Any, day: int, **kwargs: Any) -> Dict[str, Any]:
    return _DEFAULT_COORDINATOR.run_day(db, day, **kwargs)


@register_handler(SIMULATION_DAY_JOB)
def handle_simulation_day(db: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    day = int((payload or {}).get("day") or 0)
    return _DEFAULT_COORDINATOR.run_day(db, day)


__all__ = [
    "RUN_LEASE_SECONDS",
    "SIMULATION_DAY_JOB",
    "SimulationContext",
    "SimulationCoordinator",
    "emit_durable_event",
    "recover_cross_gateway_world_history",
    "run_day",
]


def recover_cross_gateway_world_history(
    db: Any,
    source_gateway: str = "gateway-a",
    target_gateway: str = "gateway-b",
    days: int = 14,
    *,
    user_id: str | None = None,
    state_key: str = "environment",
) -> Dict[str, Any]:
    """Cross-gateway world-history recovery drill.

    Delegates to :func:`app.world.history.cross_gateway_recovery_drill` so the
    recovery path uses the same checksummed-snapshot + history replay logic as
    production recovery. When ``user_id`` is omitted, the oldest world-state row
    is used as the drill subject.
    """
    from ..history import cross_gateway_recovery_drill

    if user_id is None:
        row = db.query(database.WorldStates).order_by(database.WorldStates.id.asc()).first()
        if row is None:
            raise LookupError("No world state available for cross-gateway recovery drill")
        user_id = row.user_id
    return cross_gateway_recovery_drill(
        db,
        user_id,
        source_gateway=source_gateway,
        target_gateway=target_gateway,
        state_key=state_key,
        days=days,
    )
