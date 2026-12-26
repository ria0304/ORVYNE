#!/usr/bin/env python3
"""Dependency-free HTTP load smoke for an ORVYNE gateway.

Sends a bounded number of requests across one or more paths with a fixed
concurrency, then reports status counts, latency percentiles and error rate.
Designed for CI/local baselines; exits non-zero when a threshold is breached.

Example:
    python scripts/load_test.py --base-url http://127.0.0.1:8001 \
        --path /api/health --path /api/world/state --token "$JWT" \
        --requests 200 --concurrency 20 --p95-ms 250 --max-error-rate 0.01
"""
from __future__ import annotations

import argparse
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Sequence


def percentile(values: Sequence[float], fraction: float) -> float:
    """Nearest-rank percentile (fraction in [0, 1]); 0.0 for an empty sample."""
    if not values:
        return 0.0
    ordered = sorted(float(value) for value in values)
    rank = max(1, min(len(ordered), int(math.ceil(fraction * len(ordered)))))
    return ordered[rank - 1]


def summarize(
    results: Sequence[dict[str, Any]],
    *,
    duration_seconds: float,
    max_error_rate: float = 0.01,
    max_p95_ms: float | None = None,
) -> dict[str, Any]:
    latencies = [float(item["latency_ms"]) for item in results if item["ok"]]
    all_latencies = [float(item["latency_ms"]) for item in results]
    status_counts: dict[str, int] = {}
    errors = 0
    for item in results:
        status_counts[str(item["status"])] = status_counts.get(str(item["status"]), 0) + 1
        if not item["ok"]:
            errors += 1
    total = len(results)
    error_rate = (errors / total) if total else 1.0
    duration = max(duration_seconds, 1e-9)
    p95 = percentile(latencies, 0.95) if latencies else 0.0
    summary = {
        "requests": total,
        "errors": errors,
        "error_rate": round(error_rate, 6),
        "status_counts": dict(sorted(status_counts.items())),
        "latency_ms": {
            "min": round(min(all_latencies), 3) if all_latencies else 0.0,
            "mean": round(sum(all_latencies) / len(all_latencies), 3) if all_latencies else 0.0,
            "p50": round(percentile(latencies, 0.50), 3),
            "p95": round(p95, 3),
            "p99": round(percentile(latencies, 0.99), 3),
            "max": round(max(all_latencies), 3) if all_latencies else 0.0,
        },
        "duration_seconds": round(duration, 3),
        "throughput_rps": round(total / duration, 2) if total else 0.0,
        "thresholds": {"max_error_rate": max_error_rate, "max_p95_ms": max_p95_ms},
    }
    failed = error_rate > max_error_rate or (max_p95_ms is not None and p95 > max_p95_ms)
    summary["passed"] = not failed
    return summary


def _request_once(url: str, headers: dict[str, str], timeout: float) -> dict[str, Any]:
    started = time.monotonic()
    status = 0
    try:
        request = urllib.request.Request(url, headers=headers, method="GET")
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = int(response.status)
            response.read()
        ok = 200 <= status < 400
    except urllib.error.HTTPError as exc:
        status = int(exc.code)
        ok = 200 <= status < 400
    except Exception:
        status = 0
        ok = False
    elapsed_ms = (time.monotonic() - started) * 1000.0
    return {"status": status, "ok": ok, "latency_ms": elapsed_ms}


def run_load(
    base_url: str,
    paths: Sequence[str],
    *,
    requests: int = 100,
    concurrency: int = 10,
    timeout: float = 10.0,
    token: str | None = None,
    max_error_rate: float = 0.01,
    max_p95_ms: float | None = None,
) -> dict[str, Any]:
    if not paths:
        raise ValueError("at least one path is required")
    if requests < 1 or concurrency < 1:
        raise ValueError("requests and concurrency must be >= 1")
    base = base_url.rstrip("/") + "/"
    urls = [urllib.parse.urljoin(base, path.lstrip("/")) for path in paths]
    headers = {"User-Agent": "orvyne-load-test/1.0", "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    def worker(index: int) -> dict[str, Any]:
        return _request_once(urls[index % len(urls)], headers, timeout)

    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=min(concurrency, requests)) as pool:
        results = list(pool.map(worker, range(requests)))
    duration = time.monotonic() - started
    return summarize(
        results,
        duration_seconds=duration,
        max_error_rate=max_error_rate,
        max_p95_ms=max_p95_ms,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://127.0.0.1:8001")
    parser.add_argument("--path", action="append", dest="paths", help="Request path (repeatable)")
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--token", default=None)
    parser.add_argument("--max-error-rate", type=float, default=0.01)
    parser.add_argument("--p95-ms", type=float, default=None)
    parser.add_argument("--json-out", default=None)
    args = parser.parse_args(argv)

    summary = run_load(
        args.base_url,
        args.paths or ["/api/health"],
        requests=args.requests,
        concurrency=args.concurrency,
        timeout=args.timeout,
        token=args.token,
        max_error_rate=args.max_error_rate,
        max_p95_ms=args.p95_ms,
    )
    rendered = json.dumps(summary, indent=2)
    print(rendered)
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as handle:
            handle.write(rendered + "\n")
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
