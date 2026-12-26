"""True multi-process presence test.

Starts two independent uvicorn gateway processes that share one coordination
database, connects one user to each, and verifies that presence, companion
state and connection replacement cross the process boundary for real.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import httpx
import pytest
from websockets.exceptions import ConnectionClosed
from ws_support import SocketRefused, _free_port, open_socket

BACKEND = Path(__file__).resolve().parents[1] / "backend"
SHARED_SECRET = "phase5-multiprocess-test-secret-0123456789"


def _start_gateway(port: int, env: dict[str, str]) -> subprocess.Popen:
    log_path = Path(tempfile.gettempdir()) / f"orvyne-presence-{port}.log"
    log = open(log_path, "wb")
    process_env = {
        **env,
        "ORVYNE_DELIVERY_ID": env.get("ORVYNE_DELIVERY_ID") or f"presence-test-{port}",
        "ORVYNE_PORT": env.get("ORVYNE_PORT") or str(port),
    }
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=str(BACKEND),
        env=process_env,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    process.log_path = log_path  # type: ignore[attr-defined]
    process.log_handle = log  # type: ignore[attr-defined]
    return process


def _wait_healthy(base_url: str, timeout: float = 40) -> None:
    deadline = time.time() + timeout
    last_error = ""
    while time.time() < deadline:
        try:
            response = httpx.get(f"{base_url}/api/health", timeout=2)
            if response.status_code == 200:
                return
            last_error = f"health {response.status_code}"
        except Exception as exc:  # server still booting
            last_error = str(exc)
        time.sleep(0.15)
    raise RuntimeError(f"gateway at {base_url} did not become healthy: {last_error}")


def _stop(process: subprocess.Popen) -> None:
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)
    try:
        process.log_handle.close()  # type: ignore[attr-defined]
    except Exception:
        pass


def _receive_until(socket, predicate, timeout: float = 25):
    deadline = time.time() + timeout
    while time.time() < deadline:
        message = socket.receive_json(timeout=max(0.5, deadline - time.time()))
        if predicate(message):
            return message
    raise AssertionError("expected message was not delivered")


def test_presence_crosses_two_real_gateway_processes():
    ports = [_free_port(), _free_port()]
    while ports[1] == ports[0]:
        ports[1] = _free_port()
    bases = [f"http://127.0.0.1:{port}" for port in ports]
    env = {
        **os.environ,
        "PYTHONPATH": str(BACKEND),
        "INTEGRATION_JWT_SECRET": SHARED_SECRET,
        "ORVYNE_ENV": "test",
    }
    processes = [_start_gateway(port, env) for port in ports]
    sockets: list = []
    try:
        for base in bases:
            _wait_healthy(base)
        http = httpx.Client(base_url=bases[0], timeout=30)

        def register(name: str) -> str:
            email = f"multiproc-{uuid.uuid4().hex[:10]}@example.com"
            response = http.post("/api/auth/register", json={"email": email, "password": "correct-horse-1", "full_name": name})
            assert response.status_code == 201, response.text
            return response.json()["access_token"]

        token_one = register("Process One")
        token_two = register("Process Two")

        ws_one = open_socket(bases[0], f"/api/world/presence?token={token_one}&scope=mall")
        sockets.append(ws_one)
        welcome_one = ws_one.receive_json()
        assert welcome_one["type"] == "welcome"
        user_one = welcome_one["self"]["user_id"]

        ws_two = open_socket(bases[1], f"/api/world/presence?token={token_two}&scope=mall")
        sockets.append(ws_two)
        welcome_two = ws_two.receive_json()
        assert welcome_two["type"] == "welcome"
        assert any(player["user_id"] == user_one for player in welcome_two["players"]), "shared store must seed the welcome snapshot"
        user_two = welcome_two["self"]["user_id"]

        # The join event from process B reaches the socket on process A.
        joined = _receive_until(ws_one, lambda m: m.get("type") == "join" and m.get("player", {}).get("user_id") == user_two)
        assert joined["player"]["user_id"] == user_two

        companion = {"name": "Nova", "shell_color": "#112233", "eye_color": "#00ffcc", "accent_color": "#5d5185", "accessory": "halo", "mode": "following"}
        ws_one.send_json({
            "type": "update", "position": {"x": 3, "y": 0, "z": 4}, "yaw": 0.5, "room": "mall",
            "display_name": "Process One", "avatar": {"type": "human", "primary": 1, "secondary": 2},
            "companion": companion,
        })
        update_two = _receive_until(ws_two, lambda m: m.get("type") == "update" and m.get("player", {}).get("user_id") == user_one)
        assert update_two["player"]["position"]["x"] == 3
        assert update_two["player"]["companion"]["name"] == "Nova"
        assert update_two["player"]["companion"]["accessory"] == "halo"

        # Reverse direction.
        ws_two.send_json({"type": "update", "position": {"x": -2, "y": 0, "z": 1}, "yaw": 0, "room": "mall", "display_name": "Process Two", "avatar": {"type": "elf", "primary": 3, "secondary": 4}})
        update_one = _receive_until(ws_one, lambda m: m.get("type") == "update" and m.get("player", {}).get("user_id") == user_two)
        assert update_one["player"]["position"]["x"] == -2
        assert update_one["player"]["companion"] is None

        # Both processes update at the same moment (within the speed guard's
        # single-step slack and within ACTIVITY_JOIN_RADIUS so the later
        # shared-activity join still has both players nearby): each side still
        # sees the other's write, so concurrent shared-store writes converge.
        ws_one.send_json({"type": "update", "position": {"x": 1, "y": 0, "z": 2}, "yaw": 0, "room": "mall", "display_name": "Process One"})
        ws_two.send_json({"type": "update", "position": {"x": -1, "y": 0, "z": 1}, "yaw": 0, "room": "mall", "display_name": "Process Two"})
        simultaneous_two = _receive_until(ws_two, lambda m: m.get("type") == "update" and m.get("player", {}).get("user_id") == user_one and m["player"]["position"]["x"] == 1)
        simultaneous_one = _receive_until(ws_one, lambda m: m.get("type") == "update" and m.get("player", {}).get("user_id") == user_two and m["player"]["position"]["x"] == -1)
        assert simultaneous_two["player"]["user_id"] == user_one
        assert simultaneous_one["player"]["user_id"] == user_two

        # Chat crosses the process boundary via the shared outbox.
        ws_one.send_json({"type": "chat", "text": "hello across workers"})
        chat_two = _receive_until(ws_two, lambda m: m.get("type") == "chat")
        assert chat_two["text"] == "hello across workers"
        assert chat_two["user_id"] == user_one

        # Shared activities are mirrored across workers: B sees A's start,
        # joins the mirrored activity, and finishing it completes A's copy.
        ws_one.send_json({"type": "activity_start", "activity": "dance_circle"})
        started_two = _receive_until(
            ws_two,
            lambda m: m.get("type") == "activity" and m.get("event") in ("started", "joined"),
        )
        activity_id = started_two["activity"]["activity_id"]
        assert started_two["activity"]["host_user_id"] == user_one
        # Drain A's own local started broadcast.
        _receive_until(ws_one, lambda m: m.get("type") == "activity" and m.get("activity", {}).get("activity_id") == activity_id)

        ws_two.send_json({"type": "activity_join", "activity_id": activity_id})
        joined_one = _receive_until(
            ws_one,
            lambda m: m.get("type") == "activity" and m.get("activity", {}).get("activity_id") == activity_id
            and len(m.get("activity", {}).get("participants") or []) >= 2,
        )
        assert joined_one["activity"]["state"] == "active"

        ws_two.send_json({"type": "activity_finish", "activity_id": activity_id})
        completed_one = _receive_until(
            ws_one,
            lambda m: m.get("type") == "activity" and m.get("event") == "completed"
            and m.get("activity", {}).get("activity_id") == activity_id,
        )
        assert completed_one["activity"]["state"] == "complete"

        # A second connection for the same user on the other process replaces the first.
        ws_replacement = open_socket(bases[1], f"/api/world/presence?token={token_one}&scope=mall")
        sockets.append(ws_replacement)
        ws_replacement.receive_json()
        with pytest.raises(ConnectionClosed):
            deadline = time.time() + 25
            while time.time() < deadline:
                ws_one.receive_json(timeout=max(0.5, deadline - time.time()))
        ws_replacement.close()

        ws_two.close()
        sockets.remove(ws_two)
    finally:
        for socket in sockets:
            socket.close()
        for process in processes:
            _stop(process)


def _user_id(token: str) -> str:
    import base64
    import json
    payload = token.split(".")[1]
    payload += "=" * (-len(payload) % 4)
    return json.loads(base64.urlsafe_b64decode(payload))["sub"]


def test_studio_collaboration_crosses_two_real_gateway_processes():
    ports = [_free_port(), _free_port()]
    while ports[1] == ports[0]:
        ports[1] = _free_port()
    bases = [f"http://127.0.0.1:{port}" for port in ports]
    env = {
        **os.environ,
        "PYTHONPATH": str(BACKEND),
        "INTEGRATION_JWT_SECRET": SHARED_SECRET,
        "ORVYNE_ENV": "test",
    }
    processes = [_start_gateway(port, env) for port in ports]
    sockets: list = []
    try:
        for base in bases:
            _wait_healthy(base)
        http = httpx.Client(base_url=bases[0], timeout=30)

        def register(name: str) -> str:
            email = f"studio-multiproc-{uuid.uuid4().hex[:10]}@example.com"
            response = http.post("/api/auth/register", json={"email": email, "password": "correct-horse-1", "full_name": name})
            assert response.status_code == 201, response.text
            return response.json()["access_token"]

        owner = register("Studio Owner")
        editor = register("Studio Editor")
        stranger = register("Studio Stranger")
        headers = {"Authorization": f"Bearer {owner}"}
        created = http.post("/api/creations", headers=headers, json={"kind": "environment", "title": "Cross-process studio", "data": {"objects": []}})
        assert created.status_code == 201, created.text
        creation_id = created.json()["creation_id"]
        invited = http.post(f"/api/creations/{creation_id}/collaborators", headers=headers, json={"user_id": _user_id(editor), "role": "editor"})
        assert invited.status_code == 200, invited.text

        ws_owner = open_socket(bases[0], f"/api/world/presence?token={owner}&scope=studio:{creation_id}")
        sockets.append(ws_owner)
        assert ws_owner.receive_json()["type"] == "welcome"
        ws_editor = open_socket(bases[1], f"/api/world/presence?token={editor}&scope=studio:{creation_id}")
        sockets.append(ws_editor)
        assert ws_editor.receive_json()["type"] == "welcome"

        # A live transform from the editor's process reaches the owner's socket.
        ws_editor.send_json({
            "type": "studio", "cursor": {"x": 2, "y": 0, "z": 3}, "selection": ["obj-1"],
            "transforms": [{"id": "obj-1", "position": {"x": 7, "y": 0, "z": 8}}],
        })
        update = _receive_until(ws_owner, lambda m: m.get("type") == "studio" and m.get("transforms"))
        assert update["cursor"] == {"x": 2.0, "y": 0.0, "z": 3.0}
        assert update["transforms"][0]["id"] == "obj-1"
        assert update["transforms"][0]["position"]["x"] == 7.0
        assert update["user_id"] == _user_id(editor)

        # A stranger cannot open the editing session at all.
        with pytest.raises(SocketRefused):
            open_socket(bases[1], f"/api/world/presence?token={stranger}&scope=studio:{creation_id}")
    finally:
        for socket in sockets:
            socket.close()
        for process in processes:
            _stop(process)


def test_gateway_crash_and_multiplayer_failover_recovery():
    """Kill one live gateway process and verify the surviving gateway recovers
    the orphaned multiplayer instance lease and resumes the displaced player."""
    ports = [_free_port(), _free_port()]
    while ports[1] == ports[0]:
        ports[1] = _free_port()
    bases = [f"http://127.0.0.1:{port}" for port in ports]
    env_a = {
        **os.environ,
        "PYTHONPATH": str(BACKEND),
        "INTEGRATION_JWT_SECRET": SHARED_SECRET,
        "ORVYNE_ENV": "test",
        "ORVYNE_INSTANCE_ID": "gw-failover-a",
        "ORVYNE_INSTANCE_LEASE_SECONDS": "2",
    }
    env_b = {
        **os.environ,
        "PYTHONPATH": str(BACKEND),
        "INTEGRATION_JWT_SECRET": SHARED_SECRET,
        "ORVYNE_ENV": "test",
        "ORVYNE_INSTANCE_ID": "gw-failover-b",
        "ORVYNE_INSTANCE_LEASE_SECONDS": "2",
    }
    proc_a = _start_gateway(ports[0], env_a)
    proc_b = _start_gateway(ports[1], env_b)
    sockets: list = []
    try:
        for base in bases:
            _wait_healthy(base)
        http_a = httpx.Client(base_url=bases[0], timeout=30)
        http_b = httpx.Client(base_url=bases[1], timeout=30)

        def register(client: httpx.Client, name: str) -> str:
            email = f"failover-{uuid.uuid4().hex[:10]}@example.com"
            response = client.post("/api/auth/register", json={"email": email, "password": "correct-horse-1", "full_name": name})
            assert response.status_code == 201, response.text
            return response.json()["access_token"]

        token_one = register(http_a, "Failover One")
        token_two = register(http_b, "Failover Two")
        h_one = {"Authorization": f"Bearer {token_one}"}
        h_two = {"Authorization": f"Bearer {token_two}"}

        # Player 1 enters a destination instance on Gateway A (claiming gw-failover-a lease).
        enter_one = http_a.post(
            "/api/world/multiplayer/sessions/enter",
            headers=h_one,
            json={"destination_id": "central-plaza", "kind": "public", "idempotency_key": f"enter-{uuid.uuid4().hex}"},
        )
        assert enter_one.status_code == 200, enter_one.text
        instance_id = enter_one.json()["instance"]["id"]
        instances_before = http_a.get("/api/world/multiplayer/instances/central-plaza", headers=h_one).json()["instances"]
        assert any(i["id"] == instance_id and i["gateway_id"] == "gw-failover-a" for i in instances_before)

        ws_one = open_socket(bases[0], f"/api/world/presence?token={token_one}&scope=mall")
        sockets.append(ws_one)
        assert ws_one.receive_json()["type"] == "welcome"
        ws_one.send_json({"type": "update", "position": {"x": 4, "y": 0, "z": 3}, "yaw": 0.4, "room": "mall", "display_name": "Failover One"})

        ws_two = open_socket(bases[1], f"/api/world/presence?token={token_two}&scope=mall")
        sockets.append(ws_two)
        assert ws_two.receive_json()["type"] == "welcome"
        _receive_until(ws_two, lambda m: m.get("type") == "update" and m.get("player", {}).get("position", {}).get("x") == 4)

        # Simulate Gateway A crashing hard.
        _stop(proc_a)
        proc_a = None  # type: ignore[assignment]
        ws_one.close()
        sockets.remove(ws_one)

        # Wait for the short 2s instance lease to expire, then Player 2 enters
        # the same destination via Gateway B — Gateway B must recover the
        # orphaned instance lease rather than leaving it stuck on dead gw-failover-a.
        time.sleep(2.4)
        enter_two = http_b.post(
            "/api/world/multiplayer/sessions/enter",
            headers=h_two,
            json={"destination_id": "central-plaza", "kind": "public", "idempotency_key": f"enter-{uuid.uuid4().hex}"},
        )
        assert enter_two.status_code == 200, enter_two.text
        assert enter_two.json()["instance"]["id"] == instance_id
        instances_after = http_b.get("/api/world/multiplayer/instances/central-plaza", headers=h_two).json()["instances"]
        assert any(i["id"] == instance_id and i["gateway_id"] == "gw-failover-b" for i in instances_after)

        # Player 1 reconnects to Gateway B and resumes cleanly (restoring position).
        ws_one_resumed = open_socket(bases[1], f"/api/world/presence?token={token_one}&scope=mall")
        sockets.append(ws_one_resumed)
        reconnect_resumed = ws_one_resumed.receive_json()
        assert reconnect_resumed["type"] == "reconnect"
        assert reconnect_resumed["player"]["position"]["x"] == 4
        welcome_resumed = ws_one_resumed.receive_json()
        assert welcome_resumed["type"] == "welcome"
        assert any(p["user_id"] == _user_id(token_two) for p in welcome_resumed["players"])
    finally:
        for socket in sockets:
            socket.close()
        if proc_a is not None:
            _stop(proc_a)
        _stop(proc_b)
