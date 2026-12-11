"""Loop-aware HTTP client for the downstream service adapters.

``httpx.AsyncClient`` is bound to the event loop it was created in. The gateway
runs a single loop in production, but test clients (and some embedding
scenarios) create a fresh loop per request, which makes a cached client raise
"Event loop is closed" on the next call. ``LoopBoundClient`` behaves like a
normal ``httpx.AsyncClient`` attribute while transparently recreating the
underlying client whenever the running loop changes.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from .. import config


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
