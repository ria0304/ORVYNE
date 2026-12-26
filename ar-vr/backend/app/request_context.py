"""Per-request context shared by the gateway and its downstream adapters.

The context carries two values across ``await`` boundaries:

* ``client_ip_var``  - the browser address behind the current request, forwarded
  downstream as ``X-Forwarded-For`` so a service's per-IP limits apply per user.
* ``request_id_var`` - the correlation id for the current request, echoed in the
  ``X-Request-Id`` response header and forwarded on every downstream call so one
  gateway request can be followed through BATISSE/WYA/TryOn/VELARIS logs.

Both are :mod:`contextvars`, so they follow asyncio tasks spawned while handling
the request without any explicit plumbing. This module also owns the structured
log formatter/filter that stamps each record with the current request id.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Dict

# Address of the browser behind the current request.
client_ip_var: ContextVar[str | None] = ContextVar("client_ip", default=None)
# Correlation id for the current request (gateway + downstream services).
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

REQUEST_ID_HEADER = "X-Request-Id"
_MAX_REQUEST_ID_LENGTH = 64
_ALLOWED_REQUEST_ID_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_")


def new_request_id() -> str:
    """A fresh correlation id (no dashes, so it is safe in headers and logs)."""
    return uuid.uuid4().hex


def sanitize_request_id(value: str | None) -> str | None:
    """Return a caller-supplied id only if it is short and log/header safe.

    The gateway accepts an inbound ``X-Request-Id`` so a browser or proxy can
    correlate its own logs, but it never reflects arbitrary bytes into logs or
    downstream headers.
    """
    if not value:
        return None
    value = value.strip()
    if not value or len(value) > _MAX_REQUEST_ID_LENGTH:
        return None
    if any(ch not in _ALLOWED_REQUEST_ID_CHARS for ch in value):
        return None
    return value


def set_request_id(value: str) -> Any:
    return request_id_var.set(value)


def reset_request_id(token: Any) -> None:
    request_id_var.reset(token)


def get_request_id() -> str | None:
    return request_id_var.get()


def downstream_headers() -> Dict[str, str]:
    """Headers every gateway -> downstream request should carry."""
    headers: Dict[str, str] = {}
    request_id = request_id_var.get()
    if request_id:
        headers[REQUEST_ID_HEADER] = request_id
    client_ip = client_ip_var.get()
    if client_ip:
        headers["X-Forwarded-For"] = client_ip
    return headers


class RequestContextFilter(logging.Filter):
    """Stamp every record with the request id active when it was emitted."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not getattr(record, "request_id", None):
            record.request_id = request_id_var.get() or "-"
        return True


class JsonLogFormatter(logging.Formatter):
    """One JSON object per line, including the request id and exception text."""

    def format(self, record: logging.LogRecord) -> str:
        payload: Dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        for key in ("method", "path", "status", "duration_ms", "service"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        return json.dumps(payload, ensure_ascii=False, default=str)


def _log_format() -> str:
    configured = os.getenv("ORVYNE_LOG_FORMAT", "").strip().lower()
    if configured:
        return configured
    # JSON by default outside development; readable lines while developing.
    environment = os.getenv("ORVYNE_ENV", "development").strip().lower()
    return "json" if environment in ("production", "staging") else "plain"


def configure_logging(level: int | str | None = None) -> None:
    """Install the request-aware formatter once per process.

    Idempotent: repeated calls (tests import the app many times) do not stack
    handlers. ``ORVYNE_LOG_FORMAT=json|plain`` selects the format;
    ``ORVYNE_LOG_LEVEL`` sets the level (default INFO).
    """
    root = logging.getLogger()
    if getattr(root, "_orvyne_configured", False):
        return
    resolved_level = level if level is not None else os.getenv("ORVYNE_LOG_LEVEL", "INFO").upper()
    formatter: logging.Formatter
    if _log_format() == "json":
        formatter = JsonLogFormatter()
    else:
        formatter = logging.Formatter(
            "%(asctime)s %(levelname)s [%(request_id)s] %(name)s: %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S",
        )
    existing = root.handlers
    if existing:
        # Do not duplicate uvicorn/pytest handlers: stamp their records with the
        # request id and only replace their format when explicitly requested.
        explicit_format = bool(os.getenv("ORVYNE_LOG_FORMAT", "").strip())
        for handler in existing:
            handler.addFilter(RequestContextFilter())
            if explicit_format:
                handler.setFormatter(formatter)
    else:
        handler = logging.StreamHandler(sys.stderr)
        handler.addFilter(RequestContextFilter())
        handler.setFormatter(formatter)
        root.addHandler(handler)
    root.setLevel(resolved_level)
    root._orvyne_configured = True  # type: ignore[attr-defined]
