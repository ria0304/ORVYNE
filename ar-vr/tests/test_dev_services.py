import json
import os
import signal
import stat
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
AR_VR_ROOT = REPO_ROOT / "ar-vr"
SCRIPTS_DIR = AR_VR_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from dev_services import (
    ServiceManager,
    ServiceSpec,
    default_services,
    free_port,
    health_is_ready,
    parse_env,
    port_in_use,
)


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b'{"status":"ok","service":"test"}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        return


def start_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), HealthHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def wait_until(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


def process_alive(pid):
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        return stat.rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return False
    except PermissionError:
        return True
    except Exception:
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True


def make_test_spec(tmp_path, port, command=None):
    cwd = tmp_path / "workspace"
    cwd.mkdir(exist_ok=True)
    (cwd / "entrypoint").write_text("ready", encoding="utf-8")
    return ServiceSpec(
        name="test",
        cwd=cwd,
        command=command or (sys.executable, "-c", "import time; time.sleep(60)"),
        port=port,
        health_path="/api/health",
        entrypoint="entrypoint",
        required=True,
        description="Test service",
    )


def test_default_services_have_stable_ports_and_boundaries():
    specs = {spec.name: spec for spec in default_services(REPO_ROOT)}
    assert {spec.port for spec in specs.values()} == {8001, 9001, 5173, 9002, 9003, 9004}
    assert {name for name, spec in specs.items() if spec.required} == {"gateway", "batisse", "frontend"}
    assert {name for name, spec in specs.items() if not spec.required} == {"wya", "tryon", "velaris"}
    assert all(
        specs[name].health_path == expected
        for name, expected in {
            "gateway": "/api/health",
            "batisse": "/api/health",
            "wya": "/health/ready",
            "tryon": "/api/health",
            "velaris": "/api/health",
        }.items()
    )


def test_gateway_readiness_ignores_unreachable_downstream_services():
    specs = {spec.name: spec for spec in default_services(REPO_ROOT)}
    probe = {
        "reachable": True,
        "status": 200,
        "json": {
            "status": "down",
            "gateway": "ok",
            "database": "ok",
            "services": {"batisse": "unreachable", "wya": "unreachable"},
        },
    }
    # The gateway process itself is up and its database answers: optional
    # downstream services must not keep it from being considered ready.
    assert health_is_ready(specs["gateway"], probe) is True
    # A downstream service's own health still has to be ok.
    assert health_is_ready(specs["batisse"], probe) is False
    # A broken database is never ready, even with an ok gateway status.
    assert health_is_ready(specs["gateway"], {**probe, "json": {**probe["json"], "database": "unavailable"}}) is False


def test_validate_accepts_documented_environment():
    report = ServiceManager(repo_root=REPO_ROOT).validate()
    assert report["ok"] is True, report["errors"]
    assert report["environment"]["environment"] == "development"
    assert report["environment"]["cors_includes_frontend"] is True
    assert all(service["cwd_ok"] and service["entrypoint_ok"] for service in report["services"])


def test_stable_dev_secrets_are_reused_and_private(tmp_path, monkeypatch):
    monkeypatch.setenv("ORVYNE_ENV", "development")
    manager = ServiceManager(repo_root=REPO_ROOT, runtime_dir=tmp_path)
    first = manager.stable_dev_secret("gateway")
    second = manager.stable_dev_secret("gateway")
    assert first == second
    assert len(first) >= 32
    assert stat.S_IMODE((tmp_path / "gateway.secret").stat().st_mode) == 0o600
    assert set(manager.development_secrets()) == {"INTEGRATION_JWT_SECRET", "JWT_SECRET"}
    assert manager.development_env()["DB_PATH"] == str(tmp_path / "wya.db")


def test_parse_env_ignores_comments_and_quotes(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text('# comment\nORVYNE_ENV="development"\nINTEGRATION_JWT_SECRET=\'local\'\ninvalid\n', encoding="utf-8")
    values = parse_env(env_file)
    assert values == {"ORVYNE_ENV": "development", "INTEGRATION_JWT_SECRET": "local"}


def test_port_conflict_detection():
    assert port_in_use(free_port()) is False
    server, thread = start_server()
    try:
        assert port_in_use(server.server_address[1]) is True
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_status_distinguishes_reachability_ownership_and_health(tmp_path):
    server, thread = start_server()
    try:
        spec = make_test_spec(tmp_path, server.server_address[1])
        manager = ServiceManager(repo_root=tmp_path, services=[spec], runtime_dir=tmp_path / "runtime")
        report = manager.status()
        item = report["results"][0]
        assert report["ok"] is True
        assert item["reachable"] is True
        assert item["health_status"] == "ok"
        assert item["managed"] is False
        assert item["external_process_on_port"] is True
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_start_refuses_external_service_without_stopping_it(tmp_path):
    server, thread = start_server()
    managed_pid = None
    try:
        spec = make_test_spec(tmp_path, server.server_address[1])
        manager = ServiceManager(repo_root=tmp_path, services=[spec], runtime_dir=tmp_path / "runtime")
        report = manager.start(wait_seconds=0)
        item = report["results"][0]
        assert item["action"] == "skipped-existing-service"
        assert item["error"] is None
        assert report["ok"] is True
        assert manager.load_records() == {}
        assert server.server_address[1] == spec.port
    finally:
        if managed_pid:
            os.kill(managed_pid, signal.SIGTERM)
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_start_and_stop_only_owned_process(tmp_path):
    spec = make_test_spec(tmp_path, free_port())
    manager = ServiceManager(repo_root=tmp_path, services=[spec], runtime_dir=tmp_path / "runtime")
    start_report = manager.start(wait_seconds=0)
    assert start_report["ok"] is True
    pid = start_report["results"][0]["pid"]
    records = manager.load_records()
    assert records["test"]["pid"] == pid
    assert records["test"]["token"]

    try:
        spoofed = dict(records["test"])
        spoofed["token"] = "not-the-owned-token"
        assert manager.same_process(spoofed) is False
        manager.save_records({"test": spoofed})
        stale_report = manager.stop()
        assert stale_report["results"][0]["action"] == "removed-stale-record"
        assert os.kill(pid, 0) is None
        manager.save_records(records)
        stop_report = manager.stop()
        assert stop_report["ok"] is True
        assert stop_report["results"][0]["action"] == "stopped"
        assert wait_until(lambda: not process_alive(pid)) is True
        assert manager.load_records() == {}
    finally:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass


def test_cli_validate_outputs_json():
    script = SCRIPTS_DIR / "dev_services.py"
    result = subprocess.run([sys.executable, str(script), "validate"], capture_output=True, text=True, timeout=20)
    payload = json.loads(result.stdout)
    assert result.returncode == 0
    assert payload["ok"] is True
    assert payload["errors"] == []
