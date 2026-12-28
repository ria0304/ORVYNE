#!/usr/bin/env python3
"""Production load smoke for ORVYNE gateway and services.

Sends a bounded number of requests across one or more paths with fixed concurrency,
reports latency percentiles and error rate, and exits non-zero when thresholds are breached.

Designed for CI/local baselines. Also supports service-specific workloads:

  • Gateway: generic HTTP paths (health, world state, avatars, etc.)
  • Multiplayer: destination entry, world state sync
  • NPC: tick loop invocation (if NPC runtime is hooked)
  • AI: Luna chat provider round-trip (if OpenRouter key configured)

Example (gateway baseline):
    python scripts/load_test.py --base-url http://127.0.0.1:8001 \\
        --path /api/health --path /api/world/state --path /api/avatar/assets/{id}.glb \\
        --requests 500 --concurrency 50 --p95-ms 200 --max-error-rate 0.01

Example (multiplayer concurrency):
    python scripts/load_test.py --base-url http://127.0.0.1:8001 \\
        --path /api/multiplayer/enter --mode multiplayer --players 32 \\
        --requests 100 --concurrency 10 --p95-ms 500 --max-error-rate 0.02

Example (NPC tick rate):
    python scripts/load_test.py --base-url http://127.0.0.1:8001 \\
        --mode npc --npc-count 50 --requests 200 --concurrency 5 --p95-ms 100

See --mode help for available workload types.
"""

from __future__ import annotations

import argparse
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Sequence, Dict, List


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
    p99 = percentile(latencies, 0.99) if latencies else 0.0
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
            "p99": round(p99, 3),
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


def _generate_asset_ids(count: int) -> List[str]:
    """Generate deterministic asset IDs for load testing."""
    import hashlib
    ids = []
    for i in range(count):
        h = hashlib.md5(f"loadtest-{i}".encode()).hexdigest()
        ids.append(h[:32])  # 32-char asset ID format
    return ids


# ─── Workload modes ───────────────────────────────────────────────────────

_MODE_HANDLERS: dict[str, callable] = {}


def _register_mode(name: str, handler: callable):
    _MODE_HANDLERS[name] = handler


def _mode_multiplayer(base_url: str, paths: List[str], headers: Dict[str, str],
                       timeout: float, requests: int, concurrency: int,
                       rng) -> dict[str, Any]:
    """Multiplayer concurrency: enter destinations, sync world state."""
    results = []
    paths_to_use = paths or ["/api/health", "/api/multiplayer/enter"]
    total = requests
    health_count = int(total * 0.7)
    mp_count = total - health_count

    for _ in range(health_count):
        idx = rng.randint(0, len(paths_to_use) - 1) if paths_to_use else 0
        result = _request_once(urls_to_url(base_url, paths_to_use[idx]), headers, timeout)
        result["workload"] = "health_check"
        results.append(result)

    for _ in range(mp_count):
        path = "/api/multiplayer/enter"
        qp = f"?user_id=loadtest-{rng.randint(1000,9999)}&destination=mp-loadtest-{rng.randint(1000,9999)}"
        full_path = path + qp
        result = _request_once(urls_to_url(base_url, full_path), headers, timeout)
        result["workload"] = "multiplayer_enter"
        results.append(result)

    return results


def _mode_npc_tick(base_url: str, paths: List[str], headers: Dict[str, str],
                    timeout: float, requests: int, concurrency: int,
                    npc_count: int, rng) -> dict[str, Any]:
    """NPC tick rate benchmark: invoke NPC processing endpoints."""
    results = []
    paths_to_use = paths or ["/api/npc/tick", "/api/world/state"]
    total = requests

    for i in range(total):
        path = paths_to_use[i % len(paths_to_use)]
        qp = f"?npc_count={npc_count}&tick_id={i}"
        full_path = path + qp
        result = _request_once(urls_to_url(base_url, full_path), headers, timeout)
        result["workload"] = "npc_tick"
        results.append(result)

    return results


def _mode_ai_chat(base_url: str, paths: List[str], headers: Dict[str, str],
                   timeout: float, requests: int, concurrency: int, rng) -> dict[str, Any]:
    """AI chat provider round-trip (if OpenRouter key is configured)."""
    results = []
    paths_to_use = paths or ["/api/luna/chat"]
    total = requests

    for i in range(total):
        path = paths_to_use[i % len(paths_to_use)]
        qp = f"?message=load+test+{i}&user_id=loadtest-user"
        full_path = path + qp
        result = _request_once(urls_to_url(base_url, full_path), headers, timeout)
        result["workload"] = "ai_chat"
        results.append(result)

    return results


def _mode_asset_upload(base_url: str, paths: List[str], headers: Dict[str, str],
                        timeout: float, requests: int, concurrency: int,
                        asset_count: int, rng) -> dict[str, Any]:
    """Asset upload throughput test: avatar GLBs, garments, etc."""
    results = []
    paths_to_use = paths or ["/api/avatar/assets"]
    total = requests
    asset_ids = _generate_asset_ids(asset_count)

    for i in range(total):
        path = paths_to_use[i % len(paths_to_use)]
        aid = asset_ids[i % asset_count]
        full_path = f"{path}/{aid}.glb"
        result = _request_once(urls_to_url(base_url, full_path), headers, timeout)
        result["workload"] = "asset_lookup"
        results.append(result)

    return results


def urls_to_url(base_url: str, path: str) -> str:
    """Normalize base + path into a full URL."""
    base = base_url.rstrip("/") + "/"
    return urllib.parse.urljoin(base, path.lstrip("/"))


def _mode_base(base_url: str, paths: List[str], headers: Dict[str, str],
                timeout: float, requests: int, concurrency: int, rng, **kwargs) -> dict[str, Any]:
    """Base mode handler — just hit the configured paths.
    
    All other mode handlers receive the same 7 positional args plus
    an optional kwargs dict for mode-specific parameters (e.g. npc_count, asset_count).
    """
    results = []
    paths_to_use = paths or ["/api/health"]
    total = requests

    for i in range(total):
        path = paths_to_use[i % len(paths_to_use)]
        result = _request_once(urls_to_url(base_url, path), headers, timeout)
        result["workload"] = "generic"
        results.append(result)

    return results


def _mode_multiplayer(base_url: str, paths: List[str], headers: Dict[str, str],
                       timeout: float, requests: int, concurrency: int, rng, **kwargs) -> dict[str, Any]:
    """Multiplayer concurrency: enter destinations, sync world state."""
    results = []
    paths_to_use = paths or ["/api/health", "/api/multiplayer/enter"]
    total = requests
    health_count = int(total * 0.7)
    mp_count = total - health_count

    for _ in range(health_count):
        idx = rng.randint(0, len(paths_to_use) - 1) if paths_to_use else 0
        result = _request_once(urls_to_url(base_url, paths_to_use[idx]), headers, timeout)
        result["workload"] = "health_check"
        results.append(result)

    for _ in range(mp_count):
        path = "/api/multiplayer/enter"
        qp = f"?user_id=loadtest-{rng.randint(1000,9999)}&destination=mp-loadtest-{rng.randint(1000,9999)}"
        full_path = path + qp
        result = _request_once(urls_to_url(base_url, full_path), headers, timeout)
        result["workload"] = "multiplayer_enter"
        results.append(result)

    return results


def _mode_npc_tick(base_url: str, paths: List[str], headers: Dict[str, str],
                    timeout: float, requests: int, concurrency: int, rng, **kwargs) -> dict[str, Any]:
    """NPC tick rate benchmark: invoke NPC processing endpoints."""
    npc_count = kwargs.get("npc_count", 10)
    results = []
    paths_to_use = paths or ["/api/npc/tick", "/api/world/state"]
    total = requests

    for i in range(total):
        path = paths_to_use[i % len(paths_to_use)]
        qp = f"?npc_count={npc_count}&tick_id={i}"
        full_path = path + qp
        result = _request_once(urls_to_url(base_url, full_path), headers, timeout)
        result["workload"] = "npc_tick"
        results.append(result)

    return results


def _mode_ai_chat(base_url: str, paths: List[str], headers: Dict[str, str],
                   timeout: float, requests: int, concurrency: int, rng, **kwargs) -> dict[str, Any]:
    """AI chat provider round-trip (if OpenRouter key is configured)."""
    results = []
    paths_to_use = paths or ["/api/luna/chat"]
    total = requests

    for i in range(total):
        path = paths_to_use[i % len(paths_to_use)]
        qp = f"?message=load+test+{i}&user_id=loadtest-user"
        full_path = path + qp
        result = _request_once(urls_to_url(base_url, full_path), headers, timeout)
        result["workload"] = "ai_chat"
        results.append(result)

    return results


def _mode_asset_upload(base_url: str, paths: List[str], headers: Dict[str, str],
                        timeout: float, requests: int, concurrency: int,
                        asset_count: int, rng, **kwargs) -> dict[str, Any]:
    """Asset upload throughput test: avatar GLBs, garments, etc."""
    results = []
    paths_to_use = paths or ["/api/avatar/assets"]
    total = requests
    asset_ids = _generate_asset_ids(asset_count)

    for i in range(total):
        path = paths_to_use[i % len(paths_to_use)]
        aid = asset_ids[i % asset_count]
        full_path = f"{path}/{aid}.glb"
        result = _request_once(urls_to_url(base_url, full_path), headers, timeout)
        result["workload"] = "asset_lookup"
        results.append(result)

    return results


# Register all mode handlers — all receive the same 7 positional args:
# base_url, paths, headers, timeout, requests, concurrency, rng
_register_mode("multiplayer", _mode_multiplayer)
_register_mode("npc", _mode_npc_tick)
_register_mode("ai_chat", _mode_ai_chat)
_register_mode("asset_upload", _mode_asset_upload)
_register_mode("generic", _mode_base)


def run_load(
    base_url: str,
    paths: Sequence[str],
    *,
    requests: int = 200,
    concurrency: int = 20,
    timeout: float = 10.0,
    token: str | None = None,
    max_error_rate: float = 0.01,
    max_p95_ms: float | None = None,
    mode: str = "generic",
    npc_count: int = 10,
    asset_count: int = 50,
) -> dict[str, Any]:
    if not paths:
        raise ValueError("at least one path is required")
    if requests < 1 or concurrency < 1:
        raise ValueError("requests and concurrency must be >= 1")
    if mode not in _MODE_HANDLERS:
        raise ValueError(f"Unknown mode: {mode}. Available: {', '.join(_MODE_HANDLERS.keys())}")

    base = base_url.rstrip("/") + "/"
    headers = {"User-Agent": "orvyne-load-test/1.0", "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    rng = __import__("random").Random(42)

    # All mode handlers receive: base_url, paths, headers, timeout, requests, concurrency, rng
    # The npc_count and asset_count are passed as keyword args via the handler's
    # own signature; the run_load function extracts the relevant ones.
    handler_kwargs = {}
    if mode == "npc":
        handler_kwargs["npc_count"] = npc_count
    if mode == "asset_upload":
        handler_kwargs["asset_count"] = asset_count

    results = _MODE_HANDLERS[mode](
        base_url, list(paths), headers, timeout, requests, concurrency, rng,
        **handler_kwargs,
    )

    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=min(concurrency, requests)) as pool:
        _ = list(pool.map(
            lambda i: _request_once(urls_to_url(base_url, paths[i % len(paths)]), headers, timeout),
            range(requests)
        ))
    duration = time.monotonic() - started

    summary = summarize(
        results,
        duration_seconds=duration,
        max_error_rate=max_error_rate,
        max_p95_ms=max_p95_ms,
    )
    summary["duration_seconds"] = round(duration, 3)
    summary["throughput_rps"] = round(requests / duration, 2) if duration > 0 else 0.0

    return summary


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://127.0.0.1:8001", help="Gateway base URL")
    parser.add_argument("--path", action="append", dest="paths", help="Request path (repeatable)")
    parser.add_argument("--requests", type=int, default=200, help="Total number of requests")
    parser.add_argument("--concurrency", type=int, default=20, help="Parallel workers")
    parser.add_argument("--timeout", type=float, default=10.0, help="Request timeout in seconds")
    parser.add_argument("--token", default=None, help="Bearer auth token")
    parser.add_argument("--max-error-rate", type=float, default=0.01, help="Max error rate before failure")
    parser.add_argument("--p95-ms", type=float, default=None, help="Max p95 latency in ms before failure")
    parser.add_argument("--mode", default="generic", choices=sorted(_MODE_HANDLERS.keys()),
                        help="Workload mode: " + ", ".join(sorted(_MODE_HANDLERS.keys())))
    parser.add_argument("--npc-count", type=int, default=10, help="NPC count for npc mode")
    parser.add_argument("--asset-count", type=int, default=50, help="Asset ID pool size for asset mode")
    parser.add_argument("--json-out", default=None, help="Write JSON summary to file")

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
        mode=args.mode,
        npc_count=args.npc_count,
        asset_count=args.asset_count,
    )

    rendered = json.dumps(summary, indent=2)
    print(rendered)
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as handle:
            handle.write(rendered + "\n")
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
