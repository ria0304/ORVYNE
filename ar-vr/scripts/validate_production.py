#!/usr/bin/env python3
"""Validate ORVYNE against its production transports (PostgreSQL + Redis).

What it proves, end to end:
  1. ``alembic upgrade head`` applies the full migration chain on PostgreSQL.
  2. The durable world history outbox writes and CAS-versions on PostgreSQL.
  3. The world scheduler records day ticks and the offline summary.
  4. Two independent OS processes entering the same destination share one
     instance (advisory-lock allocation, no lost population update).
  5. Two Redis-backed presence stores (two gateways) see each other's
     sessions and events.

Usage:
    python scripts/validate_production.py                # docker (postgres+redis images)
    DATABASE_URL=postgresql+psycopg2://... \
    REDIS_URL=redis://... python scripts/validate_production.py
"""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
PY = sys.executable
DOCKER = shutil.which("docker") or "docker"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _start_container(image: str, args: list[str]) -> str:
    name = f"orvyne-validate-{image.split(':')[0].replace('/', '-')}-{os.getpid()}"
    subprocess.run([DOCKER, "run", "-d", "--rm", "--name", name, *args, image], check=True, capture_output=True)  # noqa: S603
    return name


def _wait_port(port: int, timeout: float = 60.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket() as sock:
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.5)
    raise RuntimeError(f"port {port} did not open in {timeout}s")


def _wait_postgres(container: str, timeout: float = 60.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        res = subprocess.run(  # noqa: S603
            [DOCKER, "exec", container, "pg_isready", "-U", "orvyne", "-d", "orvyne"],
            capture_output=True,
            text=True,
        )
        if res.returncode == 0:
            return
        time.sleep(0.5)
    raise RuntimeError(f"postgres container {container} did not become ready in {timeout}s")


def _run(cmd: list[str], env: dict[str, str], *, cwd: Path = BACKEND_DIR) -> str:
    result = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)  # noqa: S603
    if result.returncode != 0:
        sys.stderr.write(result.stdout + result.stderr)
        raise RuntimeError(f"command failed: {' '.join(cmd)}")
    return result.stdout


def main() -> int:
    containers: list[str] = []
    database_url = os.getenv("DATABASE_URL", "")
    redis_url = os.getenv("REDIS_URL", "")
    docker_available = shutil.which("docker") is not None

    try:
        if not database_url:
            if not docker_available:
                raise RuntimeError("No DATABASE_URL and docker is unavailable")
            port = _free_port()
            pg_name = _start_container(
                "postgres:16-alpine",
                ["-e", "POSTGRES_PASSWORD=orvyne", "-e", "POSTGRES_USER=orvyne",
                 "-e", "POSTGRES_DB=orvyne", "-p", f"127.0.0.1:{port}:5432"],
            )
            containers.append(pg_name)
            _wait_postgres(pg_name)
            database_url = f"postgresql+psycopg2://orvyne:orvyne@127.0.0.1:{port}/orvyne"
        if not redis_url:
            if not docker_available:
                raise RuntimeError("No REDIS_URL and docker is unavailable")
            port = _free_port()
            containers.append(_start_container("redis:7-alpine", ["-p", f"127.0.0.1:{port}:6379"]))
            _wait_port(port)
            redis_url = f"redis://127.0.0.1:{port}/0"

        env = {**os.environ, "DATABASE_URL": database_url, "REDIS_URL": redis_url, "PYTHONPATH": "."}

        print(f"→ migrations on {database_url.split('@')[-1]}")
        _run(["alembic", "upgrade", "head"], env)
        heads = _run(["alembic", "heads"], env).strip()
        assert heads.count("(head)") == 1, f"expected one head, got: {heads}"

        print("→ in-process smoke (history, scheduler, instances, redis presence)")
        smoke = r'''
import os
import uuid
from sqlalchemy import inspect
from app import database
from app.world import history, scheduler, multiplayer
from app.presence.store import RedisPresenceStore

db = database.get_db_session()
try:
    inspector = inspect(db.get_bind())
    home_columns = {col["name"] for col in inspector.get_columns("home_build_states")}
    assert "crdt_meta" in home_columns, home_columns
    uid = f"validate-user-{os.getpid()}"
    job = history.enqueue_world_change(db, uid, "weather", {"weather": "snow"}, {"weather": "clear"})
    assert history.handle_world_history_write(db, job["payload"])["version"] == 1
    scheduler.handle_world_day_tick(db, scheduler.day_summary(uid, 9))
    assert history.offline_summary(db, uid)["count"] >= 1
    snap = history.enqueue_snapshot(db, uid, "economy", {"credits": 42})
    history.handle_world_snapshot(db, snap["payload"])
    assert history.latest_snapshot(db, uid, "economy")["state_data"] == {"credits": 42}
    a = multiplayer.enter(db, "validate-a", f"validate-venue-{os.getpid()}", gateway_id="gw-a")
    b = multiplayer.enter(db, "validate-b", f"validate-venue-{os.getpid()}", gateway_id="gw-b")
    assert a["instance"]["id"] == b["instance"]["id"]
    # Crash drill: a dead gateway's lease is taken over by a healthy one.
    db.query(database.WorldInstances).filter_by(id=a["instance"]["id"]).update(
        {"gateway_id": "gw-a", "lease_expires_epoch": 0}
    )
    db.commit()
    recovered = multiplayer.recover_orphaned_instances(db, "gw-b", now_epoch=1.0, commit=True)
    assert recovered["recovered_count"] >= 1, recovered
    assert db.get(database.WorldInstances, a["instance"]["id"]).gateway_id == "gw-b"
    ra = RedisPresenceStore(os.environ["REDIS_URL"])
    rb = RedisPresenceStore(os.environ["REDIS_URL"])
    assert ra.available(), "redis unavailable"
    ra.upsert_session(user_id="va", scope="venue:plaza", instance_id="gw-a", display_name="A", state={})
    rb.upsert_session(user_id="vb", scope="venue:plaza", instance_id="gw-b", display_name="B", state={})
    assert {"va", "vb"} <= {s["user_id"] for s in rb.list_sessions("venue:plaza")}
    ev = ra.publish("venue:plaza", "va", "chat", {"text": "hi"})
    assert any(e["kind"] == "chat" for e in rb.read_events(after_id=ev - 1))
    from app.npc import life as npc_life, runtime as npc_runtime
    npc_id = f"validate-npc-{uuid.uuid4().hex[:10]}"
    npc_life.load_or_create(db, npc_id)
    db.commit()
    npc_outcome = npc_runtime.run_npc_tick(db, "gw-a", now=1.0, budget=1)
    assert npc_outcome["simulated"] >= 1, npc_outcome
    npc_state = npc_life.load_or_create(db, npc_id)
    assert npc_state.simulated_until == 1.0
    assert (npc_state.runtime or {}).get("environment")
    # Cross-gateway collaboration presence is a shared-store contract too.
    ra.upsert_activity({
        "activity_id": "creation-collab:validate-c:editor-v",
        "kind": "creation_collab",
        "scope": "creation-collab:validate-c",
        "host_user_id": "",
        "state": "active",
        "participants": {"editor-v": {"user_id": "editor-v", "label": "V", "cursor": None, "selection": [], "color": "#fff", "updated_at": 9999999999.0}},
        "created_epoch": 1.0,
    })
    rows = rb.list_activities("creation-collab:validate-c")
    assert any("editor-v" in (r.get("participants") or {}) for r in rows), rows
    ra.upsert_activity({
        "activity_id": "home-collab:validate-host:editor-h",
        "kind": "home_collab",
        "scope": "home-collab:validate-host",
        "host_user_id": "validate-host",
        "state": "active",
        "participants": {"editor-h": {"user_id": "editor-h", "label": "H", "cursor": {"x": 1.0, "z": 2.0}, "selection": ["chair"], "color": "#fff", "updated_at": 9999999999.0}},
        "created_epoch": 1.0,
    })
    home_rows = rb.list_activities("home-collab:validate-host")
    assert any("editor-h" in (r.get("participants") or {}) for r in home_rows), home_rows
    print("SMOKE OK")
finally:
    db.close()
'''
        out = _run([PY, "-c", smoke], env)
        assert "SMOKE OK" in out, out

        print("→ multi-process concurrent instance allocation")
        with tempfile.TemporaryDirectory() as tmp:
            worker = Path(tmp) / "enter.py"
            worker.write_text(
                "import os, sys\n"
                "from app import database\n"
                "from app.world import multiplayer\n"
                "user, gateway, destination, capacity = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])\n"
                "db = database.get_db_session()\n"
                "try:\n"
                "    p = multiplayer.enter(db, user, destination, gateway_id=gateway, capacity=capacity)\n"
                "    print(p['instance']['id'], p['instance']['population'])\n"
                "finally:\n"
                "    db.close()\n"
            )
            def spawn(user: str, gateway: str, destination: str, capacity: int) -> subprocess.Popen:
                return subprocess.Popen(  # noqa: S603
                    [PY, str(worker), user, gateway, destination, str(capacity)],
                    cwd=BACKEND_DIR, env=env, stdout=subprocess.PIPE, text=True,
                )
            run_id = os.getpid()
            one, two = spawn("mp-a", "gw-a", f"mp-race-{run_id}", 32), spawn("mp-b", "gw-b", f"mp-race-{run_id}", 32)
            out_one, out_two = one.communicate()[0].split(), two.communicate()[0].split()
            assert out_one[0] == out_two[0], f"concurrent joins split instances: {out_one} vs {out_two}"
            # The process that reserves second observes population 2; the first
            # legitimately observed 1 before the other joined. A lost update
            # would leave both at 1.
            assert max(int(out_one[1]), int(out_two[1])) == 2, f"lost population update: {out_one} {out_two}"
            solo_a, solo_b = spawn("mp-c", "gw-a", f"mp-solo-{run_id}", 1), spawn("mp-d", "gw-b", f"mp-solo-{run_id}", 1)
            solo_a_out, solo_b_out = solo_a.communicate()[0].split(), solo_b.communicate()[0].split()
            assert solo_a_out[0] != solo_b_out[0], "capacity-1 destination must isolate instances"

        print("PASS: production validation (PostgreSQL migrations + Redis presence + multi-process)")
        return 0
    finally:
        for name in containers:
            subprocess.run([DOCKER, "rm", "-f", name], capture_output=True)  # noqa: S603


if __name__ == "__main__":
    raise SystemExit(main())