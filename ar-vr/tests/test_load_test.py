"""HTTP load-smoke tooling: percentile math, thresholds and a live server run."""

from __future__ import annotations

import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import load_test  # noqa: E402


def test_percentile_uses_nearest_rank():
    assert load_test.percentile([], 0.95) == 0.0
    assert load_test.percentile([1, 2, 3, 4, 100], 0.50) == 3
    assert load_test.percentile([1, 2, 3, 4, 100], 0.95) == 100


def test_summary_fails_on_error_rate_and_p95():
    results = [
        {"status": 200, "ok": True, "latency_ms": 10},
        {"status": 500, "ok": False, "latency_ms": 500},
        {"status": 0, "ok": False, "latency_ms": 20},
        {"status": 200, "ok": True, "latency_ms": 30},
    ]
    failed = load_test.summarize(results, duration_seconds=1.0, max_error_rate=0.01, max_p95_ms=100)
    assert failed["passed"] is False
    assert failed["errors"] == 2
    assert failed["status_counts"]["500"] == 1
    assert failed["latency_ms"]["p95"] == 30

    healthy = load_test.summarize(
        [{"status": 200, "ok": True, "latency_ms": 12}] * 10,
        duration_seconds=0.5,
        max_error_rate=0.01,
        max_p95_ms=50,
    )
    assert healthy["passed"] is True
    assert healthy["throughput_rps"] == 20.0


def test_run_load_against_live_http_server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/slow":
                self.send_response(503)
                self.end_headers()
                return
            body = b'{"status":"ok"}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        ok = load_test.run_load(base, ["/api/health"], requests=12, concurrency=4, max_p95_ms=2000)
        assert ok["passed"] is True
        assert ok["requests"] == 12
        assert ok["errors"] == 0
        bad = load_test.run_load(base, ["/slow"], requests=4, concurrency=2, max_error_rate=0.0)
        assert bad["passed"] is False
        assert bad["status_counts"]["503"] == 4
    finally:
        server.shutdown()
        server.server_close()
