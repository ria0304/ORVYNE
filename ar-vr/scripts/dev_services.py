from __future__ import annotations

import argparse
import importlib.util
import json
import logging
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

logger = logging.getLogger(__name__)

HOST = "127.0.0.1"


HEALTHY_STATUS_VALUES = frozenset({"ok", "ready", "healthy"})
# A gateway whose own process and database are healthy is ready even when
# optional downstream services are unreachable: /api/health reports that as
# "degraded" or "down" in the overall status. Downstream reachability is a
# runtime detail, not a startup gate.
READY_STATUS_VALUES = HEALTHY_STATUS_VALUES | frozenset({"degraded", "down"})


@dataclass(frozen=True)
class ServiceSpec:
    name: str
    cwd: Path
    command: tuple[str, ...]
    port: int
    health_path: str
    entrypoint: str
    required: bool
    description: str
    health_kind: str = "api"
    ready_statuses: frozenset[str] = HEALTHY_STATUS_VALUES

    def as_dict(self, repo_root: Path) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "cwd": str(self.cwd.relative_to(repo_root)),
            "command": list(self.command),
            "port": self.port,
            "health_path": self.health_path,
            "health_kind": self.health_kind,
            "entrypoint": self.entrypoint,
            "required": self.required,
        }


def health_is_ready(spec: ServiceSpec, probe: Mapping[str, Any]) -> bool:
    if not probe.get("reachable"):
        return False
    status = probe.get("status")
    if not isinstance(status, int) or not 200 <= status < 300:
        return False
    if spec.health_kind == "html":
        return True
    health = probe.get("json")
    if not isinstance(health, dict):
        return False
    seen = False
    if "status" in health:
        if not isinstance(health["status"], str) or health["status"].strip().lower() not in spec.ready_statuses:
            return False
        seen = True
    if "ready" in health:
        ready = health["ready"]
        if isinstance(ready, bool):
            if not ready:
                return False
        elif not isinstance(ready, str) or ready.strip().lower() not in HEALTHY_STATUS_VALUES:
            return False
        seen = True
    if "gateway" in health:
        gateway = health["gateway"]
        if not isinstance(gateway, str) or gateway.strip().lower() not in HEALTHY_STATUS_VALUES:
            return False
    if "database" in health:
        database = health["database"]
        if not isinstance(database, str) or database.strip().lower() not in HEALTHY_STATUS_VALUES:
            return False
    return seen


def default_repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def default_services(repo_root: Path | None = None) -> tuple[ServiceSpec, ...]:
    root = repo_root or default_repo_root()
    python = sys.executable
    return (
        ServiceSpec(
            name="gateway",
            cwd=root / "ar-vr" / "backend",
            command=(python, "-m", "uvicorn", "app.main:app", "--host", HOST, "--port", "8001", "--reload"),
            port=8001,
            health_path="/api/health",
            entrypoint="app/main.py",
            required=True,
            description="ORVYNE integration gateway",
            ready_statuses=READY_STATUS_VALUES,
        ),
        ServiceSpec(
            name="batisse",
            cwd=root / "batisse" / "backend",
            command=(python, "-m", "uvicorn", "app.main:app", "--host", HOST, "--port", "9001", "--reload"),
            port=9001,
            health_path="/api/health",
            entrypoint="app/main.py",
            required=True,
            description="3D home and environment service",
        ),
        ServiceSpec(
            name="frontend",
            cwd=root / "ar-vr" / "frontend",
            command=("npm", "run", "dev", "--", "--host", HOST),
            port=5173,
            health_path="/",
            health_kind="html",
            entrypoint="package.json",
            required=True,
            description="Unified ORVYNE frontend",
        ),
        ServiceSpec(
            name="wya",
            cwd=root / "WYA-Whats-Your-Aesthetic-main",
            command=(python, "-m", "uvicorn", "main:app", "--host", HOST, "--port", "9002", "--reload"),
            port=9002,
            health_path="/health/ready",
            entrypoint="main.py",
            required=False,
            description="Wardrobe and style service",
        ),
        ServiceSpec(
            name="tryon",
            cwd=root / "TryOn-main" / "backend",
            command=(python, "-m", "uvicorn", "main:app", "--host", HOST, "--port", "9003", "--reload"),
            port=9003,
            health_path="/api/health",
            entrypoint="main.py",
            required=False,
            description="Garment fitting and preview service",
        ),
        ServiceSpec(
            name="velaris",
            cwd=root / "Velaris-From-Inspiration-to-Jewellery-Design-main",
            command=(python, "-m", "uvicorn", "main:app", "--host", HOST, "--port", "9004", "--reload"),
            port=9004,
            health_path="/api/health",
            entrypoint="main.py",
            required=False,
            description="Jewellery design and mesh service",
        ),
    )


def parse_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def port_in_use(port: int, host: str = HOST) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((host, port))
        except OSError:
            return True
    return False


def free_port(host: str = HOST) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind((host, 0))
        return int(probe.getsockname()[1])


def probe_http(url: str, timeout: float = 1.5, spec: ServiceSpec | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "url": url,
        "reachable": False,
        "healthy": None,
        "status": None,
        "json": None,
        "text": None,
        "error": None,
    }
    body = None
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310 - local health-check URLs only
            body = response.read(4096).decode("utf-8", "replace")
            result["reachable"] = True
            result["status"] = int(response.status)
    except urllib.error.HTTPError as error:
        body = error.read(4096).decode("utf-8", "replace")
        result["reachable"] = True
        result["status"] = int(error.code)
    except Exception as error:
        logger.warning("unexpected error in %s", "probe_http", exc_info=True)
        result["error"] = f"{type(error).__name__}: {error}"
    if body is not None:
        result["text"] = body[:512]
        try:
            result["json"] = json.loads(body)
        except (TypeError, ValueError):
            pass
    if spec is not None:
        result["healthy"] = health_is_ready(spec, result)
    return result


def process_start_time(pid: int) -> str | None:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        return stat.rsplit(")", 1)[1].split()[19]
    except Exception:
        logger.warning("unexpected error in %s", "process_start_time", exc_info=True)
        return None


def process_command(pid: int) -> str | None:
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
        return raw.replace(b"\x00", b" ").decode("utf-8", "replace").strip()
    except Exception:
        logger.warning("unexpected error in %s", "process_command", exc_info=True)
        return None


def process_has_token(pid: int, token: str) -> bool:
    try:
        environ = Path(f"/proc/{pid}/environ").read_bytes().split(b"\x00")
        expected = f"ORVYNE_DEV_SERVICE_TOKEN={token}".encode()
        return expected in environ or token.encode() in environ
    except Exception:
        logger.warning("unexpected error in %s", "process_has_token", exc_info=True)
        return False


def process_exists(pid: int) -> bool:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        return stat.rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return False
    except PermissionError:
        return True
    except Exception:
        logger.warning("unexpected error in %s", "process_exists", exc_info=True)
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True


class ServiceManager:
    def __init__(
        self,
        repo_root: Path | None = None,
        services: Sequence[ServiceSpec] | None = None,
        runtime_dir: Path | None = None,
    ) -> None:
        self.repo_root = (repo_root or default_repo_root()).resolve()
        self.services = tuple(services or default_services(self.repo_root))
        self.runtime_dir = (runtime_dir or (self.repo_root / "ar-vr" / ".dev-runtime")).resolve()

    @property
    def pid_path(self) -> Path:
        return self.runtime_dir / "pids.json"

    @property
    def log_dir(self) -> Path:
        return self.runtime_dir / "logs"

    def service_map(self) -> dict[str, ServiceSpec]:
        return {spec.name: spec for spec in self.services}

    def select(self, names: Iterable[str] | None = None, all_services: bool = False) -> list[ServiceSpec]:
        registry = self.service_map()
        if all_services:
            return list(self.services)
        if not names:
            return [spec for spec in self.services if spec.required]
        selected: list[ServiceSpec] = []
        for name in names:
            if name not in registry:
                raise ValueError(f"Unknown service: {name}")
            selected.append(registry[name])
        return selected

    def load_records(self) -> dict[str, dict[str, Any]]:
        try:
            data = json.loads(self.pid_path.read_text(encoding="utf-8"))
        except (FileNotFoundError, TypeError, ValueError):
            return {}
        if not isinstance(data, dict):
            return {}
        return {str(key): value for key, value in data.items() if isinstance(value, dict)}

    def save_records(self, records: Mapping[str, dict[str, Any]]) -> None:
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.pid_path.write_text(json.dumps(records, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def stable_dev_secret(self, name: str) -> str:
        path = self.runtime_dir / f"{name}.secret"
        if path.exists():
            existing = path.read_text(encoding="utf-8").strip()
            if len(existing) >= 32:
                path.chmod(0o600)
                return existing
        value = secrets.token_urlsafe(48)
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(value + "\n", encoding="utf-8")
        path.chmod(0o600)
        return value

    def development_secrets(self) -> dict[str, str]:
        environment = os.getenv("ORVYNE_ENV", "development").strip().lower()
        if environment != "development":
            return {}
        result: dict[str, str] = {}
        gateway_env = self.repo_root / "ar-vr" / "backend" / ".env"
        gateway_values = parse_env(gateway_env if gateway_env.exists() else self.repo_root / "ar-vr" / "backend" / "env.example")
        gateway_secret = gateway_values.get("INTEGRATION_JWT_SECRET", "").strip()
        if (
            len(gateway_secret) < 32
            or gateway_secret.startswith("replace-with-")
            or gateway_secret.lower() in {
                "ar-vr-dev-secret-change-in-production",
                "replace-with-a-long-random-local-development-secret",
            }
        ):
            result["INTEGRATION_JWT_SECRET"] = self.stable_dev_secret("gateway")
        wya_env = self.repo_root / "WYA-Whats-Your-Aesthetic-main" / ".env"
        wya_secret = parse_env(wya_env).get("JWT_SECRET", "").strip() if wya_env.exists() else ""
        if len(wya_secret) < 32:
            result["JWT_SECRET"] = self.stable_dev_secret("wya")
        return result

    def development_env(self, spec: ServiceSpec | None = None) -> dict[str, str]:
        environment = os.getenv("ORVYNE_ENV", "development").strip().lower()
        if environment != "development":
            return {}
        result = self.development_secrets()
        wya_env = self.repo_root / "WYA-Whats-Your-Aesthetic-main" / ".env"
        wya_values = parse_env(wya_env) if wya_env.exists() else {}
        if not wya_values.get("DB_PATH", "").strip():
            result["DB_PATH"] = str(self.runtime_dir / "wya.db")
        if spec is not None and spec.name == "wya":
            configured = os.getenv("TRUSTED_PROXY_IPS", "").strip() or wya_values.get("TRUSTED_PROXY_IPS", "").strip()
            result["TRUSTED_PROXY_IPS"] = configured or HOST
        return result

    def same_process(self, record: Mapping[str, Any]) -> bool:
        pid = record.get("pid")
        if not isinstance(pid, int) or pid <= 0:
            return False
        if process_start_time(pid) != record.get("start_time"):
            return False
        token = record.get("token")
        if isinstance(token, str) and token and not process_has_token(pid, token):
            return False
        return process_exists(pid)

    def validate(self) -> dict[str, Any]:
        errors: list[str] = []
        warnings: list[str] = []
        env_path = self.repo_root / "ar-vr" / "backend" / ".env"
        example_path = self.repo_root / "ar-vr" / "backend" / "env.example"
        source_path = env_path if env_path.exists() else example_path
        values = parse_env(source_path)
        expected_urls = {
            "BATISSE_BASE_URL": "http://127.0.0.1:9001",
            "WYA_BASE_URL": "http://127.0.0.1:9002",
            "TRYON_BASE_URL": "http://127.0.0.1:9003",
            "VELARIS_BASE_URL": "http://127.0.0.1:9004",
            "WYA_APP_BASE_URL": "http://127.0.0.1:9002",
        }
        environment_report: dict[str, Any] = {
            "source": str(source_path.relative_to(self.repo_root)),
            "uses_example": source_path == example_path,
            "environment": values.get("ORVYNE_ENV", ""),
        }
        for key, expected in expected_urls.items():
            actual = values.get(key)
            environment_report[key] = {"expected": expected, "actual": actual, "matches": actual == expected}
            if actual != expected:
                errors.append(f"{key} must be {expected} for the documented local port map")
        cors = {item.strip() for item in values.get("CORS_ORIGINS", "").split(",") if item.strip()}
        frontend_origins = {"http://localhost:5173", "http://127.0.0.1:5173"}
        environment_report["cors_includes_frontend"] = bool(cors & frontend_origins)
        if not environment_report["cors_includes_frontend"]:
            errors.append("CORS_ORIGINS must include the unified frontend origin")
        secret = values.get("INTEGRATION_JWT_SECRET", "")
        environment_report["jwt_secret_present"] = bool(secret)
        environment_report["jwt_secret_is_example"] = secret.startswith("replace-with-")
        if environment_report["environment"].lower() in {"staging", "production"}:
            if not secret or environment_report["jwt_secret_is_example"]:
                errors.append("INTEGRATION_JWT_SECRET must be a real secret outside development")
        elif environment_report["jwt_secret_is_example"]:
            warnings.append("Local development is using the example JWT secret")

        service_reports: list[dict[str, Any]] = []
        for spec in self.services:
            cwd_ok = spec.cwd.is_dir()
            entrypoint_ok = (spec.cwd / spec.entrypoint).exists()
            command_ok = bool(shutil.which(spec.command[0])) or Path(spec.command[0]).is_file()
            if spec.command[1:3] == ("-m", "uvicorn") and importlib.util.find_spec("uvicorn") is None:
                command_ok = False
            if not cwd_ok:
                errors.append(f"{spec.name}: working directory is missing: {spec.cwd}")
            if not entrypoint_ok:
                errors.append(f"{spec.name}: entrypoint is missing: {spec.entrypoint}")
            if not command_ok:
                errors.append(f"{spec.name}: command is unavailable: {spec.command[0]}")
            service_reports.append(
                {
                    **spec.as_dict(self.repo_root),
                    "cwd_ok": cwd_ok,
                    "entrypoint_ok": entrypoint_ok,
                    "command_ok": command_ok,
                    "port_in_use": port_in_use(spec.port),
                }
            )
        return {
            "ok": not errors,
            "repo_root": str(self.repo_root),
            "environment": environment_report,
            "services": service_reports,
            "errors": errors,
            "warnings": warnings,
        }

    def start(
        self,
        names: Iterable[str] | None = None,
        all_services: bool = False,
        wait_seconds: float = 10.0,
    ) -> dict[str, Any]:
        records = self.load_records()
        results: list[dict[str, Any]] = []
        for spec in self.select(names, all_services):
            record = records.get(spec.name)
            if record and self.same_process(record):
                results.append(
                    {
                        "service": spec.name,
                        "action": "already-managed",
                        "pid": record.get("pid"),
                        "port": spec.port,
                        "error": None,
                    }
                )
                continue
            if record:
                records.pop(spec.name, None)
            if port_in_use(spec.port):
                existing_probe = probe_http(f"http://{HOST}:{spec.port}{spec.health_path}", spec=spec)
                existing_ready = bool(existing_probe["healthy"])
                results.append(
                    {
                        "service": spec.name,
                        "action": "skipped-existing-service" if existing_ready else "skipped",
                        "pid": None,
                        "port": spec.port,
                        "probe": existing_probe,
                        "error": None if existing_ready else f"Port {spec.port} is in use but {spec.health_path} is not healthy",
                    }
                )
                continue
            if not spec.cwd.is_dir() or not (spec.cwd / spec.entrypoint).exists():
                results.append(
                    {
                        "service": spec.name,
                        "action": "failed",
                        "pid": None,
                        "port": spec.port,
                        "error": f"Missing working directory or entrypoint under {spec.cwd}",
                    }
                )
                continue
            if not shutil.which(spec.command[0]) and not Path(spec.command[0]).is_file():
                results.append(
                    {
                        "service": spec.name,
                        "action": "failed",
                        "pid": None,
                        "port": spec.port,
                        "error": f"Command is unavailable: {spec.command[0]}",
                    }
                )
                continue
            self.log_dir.mkdir(parents=True, exist_ok=True)
            token = uuid.uuid4().hex
            child_env = os.environ.copy()
            for key, value in self.development_env(spec).items():
                child_env.setdefault(key, value)
            child_env["ORVYNE_DEV_SERVICE_TOKEN"] = token
            child_env["PYTHONUNBUFFERED"] = "1"
            log_path = self.log_dir / f"{spec.name}.log"
            try:
                with log_path.open("ab") as log_file:
                    process = subprocess.Popen(  # noqa: S603 - fixed local command specs, no shell
                        list(spec.command),
                        cwd=str(spec.cwd),
                        env=child_env,
                        stdout=log_file,
                        stderr=subprocess.STDOUT,
                        stdin=subprocess.DEVNULL,
                        start_new_session=True,
                    )
            except Exception as error:
                logger.warning("unexpected error in %s", "ServiceManager.start", exc_info=True)
                results.append(
                    {
                        "service": spec.name,
                        "action": "failed",
                        "pid": None,
                        "port": spec.port,
                        "error": f"{type(error).__name__}: {error}",
                    }
                )
                continue
            record = {
                "pid": int(process.pid),
                "pgid": int(process.pid),
                "token": token,
                "start_time": process_start_time(process.pid),
                "command": list(spec.command),
                "cwd": str(spec.cwd),
                "port": spec.port,
                "started_at": datetime.now(timezone.utc).isoformat(),
            }
            records[spec.name] = record
            self.save_records(records)
            probe: dict[str, Any] | None = None
            error: str | None = None
            if wait_seconds > 0:
                probe, alive = self.wait_for_ready(spec, wait_seconds)
                if not alive:
                    error = f"Process exited during startup; see {log_path}"
                elif not probe["healthy"]:
                    error = f"Process started but {spec.health_path} was not healthy in {wait_seconds:g}s"
            results.append(
                {
                    "service": spec.name,
                    "action": "started" if error is None else "started-not-ready",
                    "pid": int(process.pid),
                    "port": spec.port,
                    "log": str(log_path),
                    "probe": probe,
                    "error": error,
                }
            )
        self.save_records(records)
        required_names = {spec.name for spec in self.services if spec.required}
        required_failures = [item for item in results if item["service"] in required_names and item["error"]]
        return {
            "ok": not required_failures,
            "runtime_dir": str(self.runtime_dir),
            "results": results,
            "required_failures": [item["service"] for item in required_failures],
        }

    def wait_for_ready(self, spec: ServiceSpec, timeout: float) -> tuple[dict[str, Any], bool]:
        deadline = time.monotonic() + timeout
        url = f"http://{HOST}:{spec.port}{spec.health_path}"
        probe = probe_http(url, timeout=min(1.0, timeout), spec=spec)
        while time.monotonic() < deadline:
            owner = probe_port_owner(self, spec)
            if owner is None or not process_exists(owner):
                probe["healthy"] = health_is_ready(spec, probe)
                return probe, False
            probe["healthy"] = health_is_ready(spec, probe)
            if probe["healthy"]:
                return probe, True
            time.sleep(0.25)
            probe = probe_http(url, timeout=min(1.0, max(0.1, deadline - time.monotonic())), spec=spec)
        probe["healthy"] = health_is_ready(spec, probe)
        record = self.load_records().get(spec.name, {})
        return probe, self.same_process(record)

    def stop(self, names: Iterable[str] | None = None) -> dict[str, Any]:
        records = self.load_records()
        selected = self.select(names, names is None)
        selected_names = {spec.name for spec in selected}
        results: list[dict[str, Any]] = []
        for name, record in list(records.items()):
            if name not in selected_names:
                continue
            if not self.same_process(record):
                records.pop(name, None)
                results.append({"service": name, "action": "removed-stale-record", "pid": record.get("pid"), "error": None})
                continue
            pid = int(record["pid"])
            try:
                os.killpg(int(record.get("pgid", pid)), signal.SIGTERM)
            except (ProcessLookupError, PermissionError, OSError):
                try:
                    os.kill(pid, signal.SIGTERM)
                except (ProcessLookupError, PermissionError, OSError):
                    pass
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline and self.same_process(record):
                time.sleep(0.1)
            if self.same_process(record):
                try:
                    os.killpg(int(record.get("pgid", pid)), signal.SIGKILL)
                except (ProcessLookupError, PermissionError, OSError):
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except (ProcessLookupError, PermissionError, OSError):
                        pass
                time.sleep(0.2)
            stopped = not self.same_process(record)
            records.pop(name, None)
            results.append(
                {
                    "service": name,
                    "action": "stopped" if stopped else "stop-failed",
                    "pid": pid,
                    "error": None if stopped else "Process did not terminate",
                }
            )
        self.save_records(records)
        return {"ok": all(item["error"] is None for item in results), "runtime_dir": str(self.runtime_dir), "results": results}

    def status(self, names: Iterable[str] | None = None) -> dict[str, Any]:
        records = self.load_records()
        results: list[dict[str, Any]] = []
        selected = self.select(names) if names else self.select(None, True)
        for spec in selected:
            record = records.get(spec.name)
            managed = bool(record and self.same_process(record))
            probe = probe_http(f"http://{HOST}:{spec.port}{spec.health_path}")
            health = probe.get("json") if isinstance(probe.get("json"), dict) else None
            # compute per‑service healthy flag using the service's expected health semantics
            result_healthy = health_is_ready(spec, probe) if spec else None
            results.append(
                {
                    "service": spec.name,
                    "required": spec.required,
                    "port": spec.port,
                    "reachable": probe["reachable"],
                    "http_status": probe["status"],
                    "health_status": health.get("status") if health else None,
                    "healthy": result_healthy,
                    "managed": managed,
                    "pid": record.get("pid") if managed else None,
                    "external_process_on_port": port_in_use(spec.port) and not managed,
                    "probe": probe,
                }
            )
        core_ready = all(item["reachable"] for item in results if item["required"])
        return {
            "ok": core_ready,
            "degraded": not all(item["reachable"] for item in results),
            "runtime_dir": str(self.runtime_dir),
            "results": results,
        }


def probe_port_owner(manager: ServiceManager, spec: ServiceSpec) -> int | None:
    record = manager.load_records().get(spec.name)
    if not record or not manager.same_process(record):
        return None
    pid = record.get("pid")
    return pid if isinstance(pid, int) else None


def split_names(value: str | None) -> list[str] | None:
    if not value:
        return None
    return [item.strip() for item in value.split(",") if item.strip()]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Manage local ORVYNE development services")
    parser.add_argument("--runtime-dir", type=Path, help="Runtime directory for PID records and logs")
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser("validate", help="Validate environment, entrypoints, commands and ports")
    validate.add_argument("--repo-root", type=Path)

    start = subparsers.add_parser("start", help="Start managed development services")
    start.add_argument("--repo-root", type=Path)
    start.add_argument("--services", help="Comma-separated service names")
    start.add_argument("--all", action="store_true", dest="all_services", help="Include optional downstream services")
    start.add_argument("--wait", type=float, default=10.0, help="Seconds to wait for health readiness")

    stop = subparsers.add_parser("stop", help="Stop only services started by this manager")
    stop.add_argument("--repo-root", type=Path)
    stop.add_argument("--services", help="Comma-separated service names")

    status = subparsers.add_parser("status", help="Report service reachability and managed processes")
    status.add_argument("--repo-root", type=Path)
    status.add_argument("--services", help="Comma-separated service names")

    return parser


def make_manager(args: argparse.Namespace, repo_override: Path | None = None) -> ServiceManager:
    repo_root = (repo_override or getattr(args, "repo_root", None) or default_repo_root()).resolve()
    return ServiceManager(repo_root=repo_root, runtime_dir=args.runtime_dir)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        manager = make_manager(args)
        if args.command == "validate":
            result = manager.validate()
            return 0 if result["ok"] else 1
        if args.command == "start":
            result = manager.start(split_names(args.services), args.all_services, args.wait)
            return 0 if result["ok"] else 1
        if args.command == "stop":
            result = manager.stop(split_names(args.services))
            return 0 if result["ok"] else 1
        result = manager.status(split_names(args.services))
        return 0
    except ValueError as error:
        print(json.dumps({"ok": False, "error": str(error)}, indent=2))
        return 2
    finally:
        if "result" in locals():
            print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    raise SystemExit(main())
