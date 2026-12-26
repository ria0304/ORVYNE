"""Real WebSocket test support.

Starlette's ``TestClient`` nests one blocking portal per WebSocket, which
deadlocks as soon as a test needs two concurrent connections. These helpers run
the real app under uvicorn on an ephemeral port and use the ``websockets`` sync
client, so every connection has its own thread exactly like production.
"""

from __future__ import annotations

import json
import socket
import threading
import time
from contextlib import contextmanager
from typing import Any, Iterator

import uvicorn
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import connect as ws_connect


class SocketRefused(Exception):
    """The server rejected the WebSocket handshake or closed it immediately."""


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@contextmanager
def live_server(app: Any, startup_timeout: float = 20) -> Iterator[str]:
    """Run the app under uvicorn and yield its HTTP base URL."""
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", lifespan="on")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name=f"orvyne-test-server-{port}", daemon=True)
    thread.start()
    deadline = time.monotonic() + startup_timeout
    while not server.started and time.monotonic() < deadline:
        if not thread.is_alive():
            raise RuntimeError("uvicorn test server exited during startup")
        time.sleep(0.02)
    if not server.started:
        raise RuntimeError("uvicorn test server did not start in time")
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=20)


class Socket:
    """Synchronous wrapper around one websockets client connection."""

    def __init__(self, url: str, timeout: float = 20) -> None:
        self._ws = ws_connect(url, open_timeout=timeout, close_timeout=2, max_size=2 ** 20, legacy=True)

    def send_text(self, text: str) -> None:
        self._ws.send(text)

    def send_json(self, payload: dict) -> None:
        self.send_text(json.dumps(payload))

    def receive_json(self, timeout: float = 20):
        return json.loads(self._ws.recv(timeout=timeout))

    def close(self) -> None:
        try:
            self._ws.close()
        except Exception:
            pass


def open_socket(base_url: str, path: str) -> Socket:
    """Connect to ``base_url`` + ``path`` or raise ``SocketRefused``."""
    url = base_url.replace("http://", "ws://").replace("https://", "wss://") + path
    try:
        return Socket(url)
    except (InvalidStatus, ConnectionClosed, OSError, TimeoutError) as exc:
        raise SocketRefused(str(exc)) from exc
