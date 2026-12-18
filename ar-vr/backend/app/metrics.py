"""Dependency-free Prometheus-compatible metrics for the ORVYNE gateway.

The project deliberately keeps its runtime dependencies small, so this module
implements just the two primitives it needs (counters and histograms) and
renders the Prometheus text exposition format at ``GET /metrics``.

Everything is process-local and in-memory: metrics reset on restart and are not
aggregated across workers. That is the honest trade-off of not adding a metrics
backend; scrape each worker (or run one gateway process) until one is
introduced.
"""
from __future__ import annotations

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
    """Thread-safe counters and histograms rendered as Prometheus text."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._order: list[Tuple[str, str]] = []  # (kind, name) in declaration order
        self._help: Dict[str, str] = {}
        self._counters: Dict[Tuple[str, Tuple[Tuple[str, str], ...]], float] = defaultdict(float)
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
            self._histograms.clear()


METRICS = MetricsRegistry()

# Gateway request metrics.
METRICS.declare("counter", "orvyne_http_requests_total", "HTTP requests handled by the gateway.", )
METRICS.declare(
    "histogram",
    "orvyne_http_request_duration_seconds",
    "Gateway request latency in seconds.",
)
# Downstream adapter metrics.
METRICS.declare("counter", "orvyne_downstream_requests_total", "Requests sent to downstream ORVYNE services.")
METRICS.declare(
    "histogram",
    "orvyne_downstream_request_duration_seconds",
    "Downstream service call latency in seconds.",
)
# Feature-scope metrics.
METRICS.declare("counter", "orvyne_feature_frozen_total", "Requests refused because a feature is frozen by scope.")


def record_http_request(method: str, path: str, status: int, duration_seconds: float) -> None:
    labels = {"method": method.upper(), "path": path, "status": str(status)}
    METRICS.inc("orvyne_http_requests_total", labels)
    METRICS.observe("orvyne_http_request_duration_seconds", duration_seconds, {"method": method.upper(), "path": path})


def record_downstream_request(service: str, status: str, duration_seconds: float) -> None:
    METRICS.inc("orvyne_downstream_requests_total", {"service": service, "status": status})
    METRICS.observe(
        "orvyne_downstream_request_duration_seconds",
        duration_seconds,
        {"service": service},
    )


def record_frozen_feature(feature: str) -> None:
    METRICS.inc("orvyne_feature_frozen_total", {"feature": feature})


class Timer:
    """Small context manager returning elapsed seconds."""

    def __enter__(self) -> "Timer":
        self._start = time.perf_counter()
        self.elapsed = 0.0
        return self

    def __exit__(self, *exc: object) -> None:
        self.elapsed = time.perf_counter() - self._start
