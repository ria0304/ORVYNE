"""Loop-aware HTTP client for the downstream service adapters.

``httpx.AsyncClient`` is bound to the event loop it was created in. The gateway
runs a single loop in production, but test clients (and some embedding
scenarios) create a fresh loop per request, which makes a cached client raise
"Event loop is closed" on the next call. ``LoopBoundClient`` behaves like a
normal ``httpx.AsyncClient`` attribute while transparently recreating the
underlying client whenever the running loop changes.

The shared event hooks also carry the gateway's request id downstream and record
per-service latency into the gateway metrics registry.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, Callable, Dict, List

import httpx

from ...app import config, metrics
from ..request_context import downstream_headers

# Well-known local ports -> stable service label for metrics.
_SERVICE_PORTS = {9001: "batissee", 9002: "wya", 9003: "tryon", 9004: "velaris"}
_STARTED_AT = "orvyne_started_at"


class LoopBoundClient:
    """Proxy that delegates to an ``httpx.AsyncClient`` for the current loop.

    Assigning a concrete client over this attribute (as tests do) simply
    replaces the proxy, so existing call sites keep working unchanged.
    """

    def __init__(self, **kwargs: Any) -> None:
        self._kwargs = kwargs
        self._loop: asyncio.AbstractEventLoop | None = None
        self._client: httpx.AsyncClient | None = None

    def _get(self) -> httpx.AsyncClient:
        loop = asyncio.get_running_loop()
        if self._client is None or self._client.is_closed or self._loop is not loop:
            self._client = httpx.AsyncClient(**self._kwargs)
            self._loop = loop
        return self._client

    def __getattr__(self, name: str) -> Any:
        return getattr(self._get(), name)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"LoopBoundClient({self._kwargs!r})"


async def forward_service_token(request: httpx.Request) -> None:
    """Attach the gateway's service credential to downstream requests."""
    token = config.SERVICE_AUTH_TOKEN
    if token:
        request.headers["X-Service-Token"] = token


async def forward_request_context(request: httpx.Request) -> None:
    """Carry the gateway request id (and client IP) into downstream calls."""
    for name, value in downstream_headers().items():
        request.headers.setdefault(name, value)
    request.extensions[_STARTED_AT] = time.perf_counter()


def _service_label(url: httpx.URL) -> str:
    port = url.port or (443 if url.scheme == "https" else 80)
    return _SERVICE_PORTS.get(port, url.host)


async def observe_downstream_response(response: httpx.Response) -> None:
    """Record one downstream call's status and latency."""
    started = response.request.extensions.get(_STARTED_AT)
    if started is None:
        return
    metrics.record_downstream_request(
        _service_label(response.request.url),
        str(response.status_code),
        time.perf_counter() - float(started),
    )


def downstream_event_hooks(
    *request_hooks: Callable[[httpx.Request], Any]
) -> Dict[str, List[Callable[..., Any]]]:
    """Event hooks shared by every downstream adapter.

    Extra request hooks (e.g. WYA's client-IP forwarder) run first; the request
    id propagates regardless because ``forward_request_context`` uses
    ``setdefault``.
    """
    return {
        "request": [*request_hooks, forward_request_context, forward_service_token],
        "response": [observe_downstream_response],
    }
