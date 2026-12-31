"""Dependency-free Prometheus-compatible metrics for the ORVYNE gateway.

The project deliberately keeps its runtime dependencies small, so this module
implements just the primitives it needs (counters, gauges and histograms) and
renders the Prometheus text exposition format at ``GET /metrics``.

Everything is process-local and in-memory: metrics reset on restart and are not
aggregated across workers. That is the honest trade-off of not adding a metrics
backend; scrape each worker (or run one gateway process) until one is
introduced.

Simulation profiling: per-day and per-step timing metrics for long-running
world session observability.
"""
from __future__ import annotations

import contextlib
import threading
import time
from collections import defaultdict
from typing import Dict, Mapping, Sequence, Tuple

DEFAULT_BUCKETS: Tuple[float, ...] = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
    10.0,
)

Labels = Mapping[str, str] | None


def _label_key(labels: Labels) -> Tuple[Tuple[str, str], ...]:
    if not labels:
        return ()
    return tuple(sorted((str(k), str(v)) for k, v in labels.items()))


def _escape(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _format_labels(labels: Tuple[Tuple[str, str], ...], extra: str | None = None) -> str:
    parts = [f'{name}="{_escape(value)}"' for name, value in labels]
    if extra:
        parts.append(extra)
    return "{" + ",".join(parts) + "}" if parts else ""


class MetricsRegistry:
    """Thread-safe counters, gauges and histograms rendered as Prometheus text."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._order: list[Tuple[str, str]] = []  # (kind, name) in declaration order
        self._help: Dict[str, str] = {}
        self._counters: Dict[Tuple[str, Tuple[Tuple[str, str], ...]], float] = defaultdict(float)
        self._gauges: Dict[Tuple[str, Tuple[Tuple[str, str], ...]], float] = {}
        self._histograms: Dict[
            Tuple[str, Tuple[Tuple[str, str], ...]],
            Dict[str, object],
        ] = {}
        self._buckets: Dict[str, Tuple[float, ...]] = {}

    # ── declaration ──────────────────────────────────────────────────────
    def declare(self, kind: str, name: str, help_text: str, buckets: Sequence[float] | None = None) -> None:
        with self._lock:
            self._help[name] = help_text
            if (kind, name) not in self._order:
                self._order.append((kind, name))
            if kind == "histogram":
                self._buckets[name] = tuple(buckets or DEFAULT_BUCKETS)

    # ── recording ───────────────────────────────────────────────────────
    def inc(self, name: str, labels: Labels = None, amount: float = 1.0) -> None:
        key = (name, _label_key(labels))
        with self._lock:
            self._counters[key] += amount

    def set_gauge(self, name: str, value: float, labels: Labels = None) -> None:
        key = (name, _label_key(labels))
        with self._lock:
            self._gauges[key] = float(value)

    def get_gauge(self, name: str, labels: Labels = None) -> float | None:
        with self._lock:
            return self._gauges.get((name, _label_key(labels)))

    def observe(self, name: str, value: float, labels: Labels = None) -> None:
        key = (name, _label_key(labels))
        with self._lock:
            entry = self._histograms.get(key)
            if entry is None:
                buckets = self._buckets.get(name, DEFAULT_BUCKETS)
                entry = {"bucket_counts": [0] * len(buckets), "sum": 0.0, "count": 0}
                self._histograms[key] = entry
            bucket_counts = entry["bucket_counts"]  # type: ignore[assignment]
            for index, bound in enumerate(self._buckets.get(name, DEFAULT_BUCKETS)):
                if value <= bound:
                    bucket_counts[index] += 1  # type: ignore[index]
            entry["sum"] = float(entry["sum"]) + value  # type: ignore[arg-type]
            entry["count"] = int(entry["count"]) + 1  # type: ignore[arg-type]

    # ── rendering ───────────────────────────────────────────────────────
    def render(self) -> str:
        lines: list[str] = []
        with self._lock:
            for kind, name in self._order:
                help_text = self._help.get(name, "")
                if help_text:
                    lines.append(f"# HELP {name} {help_text}")
                lines.append(f"# TYPE {name} {kind}")
                if kind == "counter":
                    for (metric, labels), value in sorted(self._counters.items()):
                        if metric != name:
                            continue
                        lines.append(f"{name}{_format_labels(labels)} {value:g}")
                elif kind == "gauge":
                    for (metric, labels), value in sorted(self._gauges.items()):
                        if metric != name:
                            continue
                        lines.append(f"{name}{_format_labels(labels)} {value:g}")
                elif kind == "histogram":
                    buckets = self._buckets.get(name, DEFAULT_BUCKETS)
                    for (metric, labels), entry in sorted(self._histograms.items()):
                        if metric != name:
                            continue
                        bucket_counts = entry["bucket_counts"]  # type: ignore[assignment]
                        for bound, count in zip(buckets, bucket_counts, strict=False):  # type: ignore[arg-type]
                            lines.append(
                                f"{name}_bucket{_format_labels(labels, f'le=\"{bound:g}\"')} {count}"
                            )
                        lines.append(
                            f"{name}_bucket{_format_labels(labels, 'le=\"+Inf\"')} {entry['count']}"
                        )
                        lines.append(f"{name}_sum{_format_labels(labels)} {float(entry['sum']):g}")
                        lines.append(f"{name}_count{_format_labels(labels)} {entry['count']}")
        return "\n".join(lines) + "\n"

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._gauges.clear()
            self._histograms.clear()


METRICS = MetricsRegistry()

# Gateway request metrics.
METRICS.declare("counter", "orvyne_http_requests_total", "Total HTTP requests by method, path and status code")
METRICS.declare("counter", "orvyne_http_requests_failed_total", "Failed HTTP requests before reconciliation")
METRICS.declare("histogram", "orvyne_http_request_duration_seconds", "HTTP request duration in seconds", buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0))
METRICS.declare("counter", "orvyne_sync_jobs_total", "Synchronization jobs across services (wya, velaris, tryon, batisse)")
METRICS.declare("counter", "orvyne_sync_jobs_failed_total", "Failed sync jobs before reconciliation")
METRICS.declare("counter", "orvyne_sync_jobs_succeeded_total", "Sync jobs that succeeded via reconciliation")
METRICS.declare("gauge", "orvyne_luna_provider_mode", "Live vs mock Luna provider mode: 1=live, 0=mock")
METRICS.declare("counter", "orvyne_luna_calls_total", "Total Luna provider calls (live+mock)")
METRICS.declare("counter", "orvyne_luna_calls_failed_total", "Luna provider calls that failed/errored")
# Presence WebSocket metrics.
METRICS.declare(
    "counter",
    "orvyne_presence_connections_total",
    "WebSocket presence connection lifecycle events (connect/disconnect).",
)
METRICS.declare(
    "gauge",
    "orvyne_presence_connections_active",
    "Presence WebSocket connections currently open in this process.",
)
METRICS.declare(
    "gauge",
    "orvyne_presence_outbox_backlog",
    "Undelivered presence outbox events for this consumer (tail minus cursor).",
)
METRICS.declare(
    "gauge",
    "orvyne_presence_dead_letter_events",
    "Presence outbox events dead-lettered for this consumer.",
)
METRICS.declare("gauge", "orvyne_job_queue_pending", "Pending durable jobs visible to this worker.")
METRICS.declare("gauge", "orvyne_job_queue_running", "Jobs currently being processed by workers")
METRICS.declare("gauge", "orvyne_job_queue_dead_letter", "Dead-lettered jobs awaiting operator review")
METRICS.declare("gauge", "orvyne_worker_active", "1 if a job worker is currently active, 0 otherwise")
METRICS.declare("gauge", "orvyne_job_lease_stale", "Count of jobs whose lease has expired but still show as running")
METRICS.declare("counter", "orvyne_job_reconciliations_total", "Job reconciliations (startup, deadline, crash recovery) by outcome")
METRICS.declare("counter", "orvyne_job_heartbeats_total", "Heartbeat renewals by outcome (success/stale/dead_letter)")
# Inventory sync job metrics.
METRICS.declare(
    "counter",
    "orvyne_sync_reconciliation_retries_total",
    "Inventory sync job reconciliation retries by service, job type and outcome.",
)
# Luna provider metrics.
METRICS.declare("counter", "orvyne_downstream_requests_total", "Downstream requests by service and status")
METRICS.declare("histogram", "orvyne_downstream_request_duration_seconds", "Downstream request duration in seconds", buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0))
METRICS.declare("counter", "orvyne_feature_frozen_total", "Frozen features by feature name")
METRICS.declare("counter", "orvyne_audit_events_total", "Audit events by event type and outcome")
# Simulation performance profiling.
METRICS.declare("histogram", "orvyne_simulation_day_duration_seconds", "World simulation day duration in seconds", buckets=(0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0, 120.0, 300.0, 600.0, 1800.0))
METRICS.declare("histogram", "orvyne_simulation_step_duration_seconds", "World simulation step duration in seconds", buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0))
METRICS.declare("counter", "orvyne_simulation_steps_total", "Total simulation steps executed")
METRICS.declare("counter", "orvyne_simulation_steps_failed_total", "Simulation steps that failed")
METRICS.declare("gauge", "orvyne_simulation_running", "1 if simulation is currently running, 0 otherwise")
METRICS.declare("counter", "orvyne_simulation_days_total", "Total simulation days advanced")
METRICS.declare("counter", "orvyne_simulation_days_failed_total", "Simulation days that failed")


def record_http_request(method: str, path: str, status: int, duration_seconds: float) -> None:
    labels = {"method": method.upper(), "path": path, "status": str(status)}
    METRICS.inc("orvyne_http_requests_total", labels)
    if int(status) >= 500:
        METRICS.inc("orvyne_http_requests_failed_total", labels)
    METRICS.observe("orvyne_http_request_duration_seconds", duration_seconds, {"method": method.upper(), "path": path})


def record_downstream_request(service: str, status: str, duration_seconds: float) -> None:
    METRICS.inc("orvyne_downstream_requests_total", {"service": service, "status": status})
    METRICS.observe(
        "orvyne_downstream_request_duration_seconds",
        duration_seconds,
        {"service": service},
    )


def record_audit_event(event_type: str, outcome: str) -> None:
    with contextlib.suppress(Exception):
        METRICS.inc(
            "orvyne_audit_events_total",
            {"event_type": event_type, "outcome": outcome},
        )


def record_frozen_feature(feature: str) -> None:
    METRICS.inc("orvyne_feature_frozen_total", {"feature": feature})


_ACTIVE_PRESENCE_CONNECTIONS = {"count": 0}


def record_presence_connection(event: str) -> None:
    with contextlib.suppress(Exception):
        METRICS.inc("orvyne_presence_connections_total", {"event": event})
        if event == "connect":
            _ACTIVE_PRESENCE_CONNECTIONS["count"] += 1
        elif event == "disconnect":
            _ACTIVE_PRESENCE_CONNECTIONS["count"] = max(0, _ACTIVE_PRESENCE_CONNECTIONS["count"] - 1)
        METRICS.set_gauge("orvyne_presence_connections_active", _ACTIVE_PRESENCE_CONNECTIONS["count"])


def record_sync_job(service: str, job_type: str, outcome: str) -> None:
    with contextlib.suppress(Exception):
        labels = {"service": service, "job_type": job_type}
        METRICS.inc("orvyne_sync_jobs_total", {**labels, "outcome": outcome})
        if outcome == "succeeded":
            METRICS.inc("orvyne_sync_jobs_succeeded_total", labels)
        elif outcome == "failed":
            METRICS.inc("orvyne_sync_jobs_failed_total", labels)


def record_sync_reconciliation(service: str, job_type: str, outcome: str) -> None:
    with contextlib.suppress(Exception):
        METRICS.inc(
            "orvyne_sync_reconciliation_retries_total",
            {"service": service, "job_type": job_type, "outcome": outcome},
        )


def record_luna_call(mode: str, outcome: str) -> None:
    with contextlib.suppress(Exception):
        METRICS.inc("orvyne_luna_calls_total", {"mode": mode, "outcome": outcome})
        METRICS.set_gauge("orvyne_luna_provider_mode", 1 if mode == "live" else 0)
        if outcome not in ("success", "ok"):
            METRICS.inc("orvyne_luna_calls_failed_total", {"mode": mode})


def record_simulation_day_duration(duration_seconds: float) -> None:
    METRICS.observe("orvyne_simulation_day_duration_seconds", duration_seconds)


def record_simulation_step_duration(duration_seconds: float) -> None:
    METRICS.observe("orvyne_simulation_step_duration_seconds", duration_seconds)


def record_simulation_steps_total() -> None:
    METRICS.inc("orvyne_simulation_steps_total")


def record_simulation_steps_failed() -> None:
    METRICS.inc("orvyne_simulation_steps_failed_total")


def record_npc_processing_total() -> None:
    METRICS.inc("orvyne_npc_processing_total")


def record_npc_processing_failed() -> None:
    METRICS.inc("orvyne_npc_processing_failed_total")


def record_simulation_memory_usage(bytes: int) -> None:
    METRICS.observe("orvyne_simulation_memory_bytes", float(bytes))


def record_graceful_degradation(event: str, outcome: str) -> None:
    METRICS.inc("orvyne_graceful_degradation_total", {"event": event, "outcome": outcome})


def increment_simulation_steps() -> None:
    METRICS.inc("orvyne_simulation_steps_total")


def increment_simulation_steps_failed() -> None:
    METRICS.inc("orvyne_simulation_steps_failed_total")


def set_simulation_running(running: bool) -> None:
    METRICS.set_gauge("orvyne_simulation_running", 1.0 if running else 0.0)


def increment_simulation_days(total: int = 1, failed: int = 0) -> None:
    METRICS.inc("orvyne_simulation_days_total", {"count": total})
    if failed:
        METRICS.inc("orvyne_simulation_days_failed_total", {"count": failed})


class Timer:
    """Small context manager returning elapsed seconds and recording metrics."""

    def __init__(self, metric_name: str) -> None:
        self._metric_name = metric_name
        self._start = time.perf_counter()
        self.elapsed = 0.0

    def __enter__(self) -> "Timer":
        self._start = time.perf_counter()
        return self

    def __exit__(self, *exc: object) -> None:
        self.elapsed = time.perf_counter() - self._start
        record_simulation_step_duration(self.elapsed)
