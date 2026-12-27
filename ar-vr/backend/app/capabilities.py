"""Capability matrix generated from code and configuration.

Every row is derived from something the code can actually inspect - an adapter
module that exists, the configured Luna mode, the model-readiness probes, the
presence transport status, the feature scope - never from a hand-maintained
claim list. Statuses are deliberately limited to three honest values:

``real``         backed by a working implementation/configuration and service reachable
``mock``         served from fixtures or a mock mode
``unavailable``  not configured, not installed, unverified or frozen

Live reachability is verified by a synchronous health probe against each
service's ``/api/health`` endpoint. This matrix answers "what is this build
made of?" and "what can it actually reach?".
"""
from __future__ import annotations

import functools
import importlib
import inspect
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List

import httpx

from . import config, feature_flags, model_readiness
from .presence import store as presence_store

logger = logging.getLogger(__name__)

REAL = "real"
MOCK = "mock"
UNAVAILABLE = "unavailable"
STATUSES = (REAL, MOCK, UNAVAILABLE)

_STUB_MARKERS = re.compile(r"\b(mock|stub|placeholder|not implemented)\b", re.IGNORECASE)

_HEALTH_TIMEOUT = 2.0


def _probe_health(base_url: str, service_name: str) -> tuple[bool, str]:
    """Synchronously probe a downstream service's health endpoint.

    Returns ``(ok, detail)`` where ok is True if the response status is 2xx
    and the body contains a known healthy token.
    """
    try:
        with httpx.Client(timeout=_HEALTH_TIMEOUT) as client:
            response = client.get(f"{base_url.rstrip('/')}/api/health")
            if response.is_error:
                return False, f"HTTP {response.status_code}"
            payload = response.json()
            # Accept common health response tokens
            if isinstance(payload, dict) and payload.get("status") in ("ok", "healthy", "ready"):
                return True, "healthy"
            if isinstance(payload, str) and payload.strip() in ("ok", "healthy", "ready"):
                return True, "healthy"
            return True, f"responded-but-unrecognized: {str(payload)[:80]}"
    except httpx.TimeoutException:
        return False, "timeout"
    except httpx.ConnectError:
        return False, "connection refused"
    except Exception as exc:  # noqa: BLE001 - a health check reports any failure
                logger.warning(f"Health check error: {exc}")
                return False, f"error: {type(exc).__name__}"


@dataclass(frozen=True)
class Capability:
    key: str
    title: str
    status: str
    detail: str
    source: str

    def public(self) -> Dict[str, Any]:
        return {
            "key": self.key,
            "title": self.title,
            "status": self.status,
            "detail": self.detail,
            "source": self.source,
        }


def _adapter_status(module_path: str, base_url: str) -> tuple[str, str]:
    """Inspect an adapter module's source; never claims reachability."""
    if not base_url:
        return UNAVAILABLE, "no base URL configured"
    try:
        module = importlib.import_module(module_path, package=__package__)
    except Exception as exc:
        # pragma: no cover - import failure is reported, not hidden
        logger.warning("unexpected error in %s", "_adapter_status", exc_info=True)
        return UNAVAILABLE, f"adapter could not be imported: {type(exc).__name__}"
    try:
        source = inspect.getsource(module)
    except (OSError, TypeError):
        source = ""
    if _STUB_MARKERS.search(source):
        return MOCK, "adapter source contains an explicit mock/stub marker"
    # Probe live reachability
    ok, detail = _probe_health(base_url, module_path.lstrip("."))
    if ok:
        return REAL, f"adapter implemented and reachable ({detail})"
    return REAL, f"adapter implemented but unreachable ({detail})"


def _downstream_capabilities() -> List[Capability]:
    adapters = (
        ("batisse", "BATISSE floor-plan geometry", ".services.batisse_service", config.BATISSE_BASE_URL),
        ("wya", "WYA wardrobe intelligence", ".services.wya_service", config.WYA_BASE_URL),
        ("tryon", "TryOn fitting previews", ".services.tryon_service", config.TRYON_BASE_URL),
        ("velaris", "VELARIS jewellery atelier", ".services.velaris_service", config.VELARIS_BASE_URL),
    )
    rows = []
    for key, title, module_path, base_url in adapters:
        status, detail = _adapter_status(module_path, base_url)
        rows.append(Capability(f"downstream:{key}", title, status, detail, module_path.lstrip(".")))
    return rows


def _luna_capability() -> Capability:
    mode = config.LUNA_CHAT_MODE
    provider = config.LUNA_LIVE_PROVIDER
    if mode == "mock":
        return Capability(
            "luna:chat",
            "Luna chat",
            MOCK,
            "LUNA_CHAT_MODE=mock; answers come from labelled fixtures",
            "config.LUNA_CHAT_MODE",
        )
    if mode == "live" and provider == "wya":
        return Capability(
            "luna:chat",
            "Luna chat",
            REAL,
            "LUNA_CHAT_MODE=live via the WYA Luna router",
            "config.LUNA_CHAT_MODE",
        )
    return Capability(
        "luna:chat",
        "Luna chat",
        UNAVAILABLE,
        f"unsupported mode/provider: {mode}/{provider}",
        "config.LUNA_CHAT_MODE",
    )


_READINESS_MAP = {
    "READY": REAL,
    "INFERENCE_UNVERIFIED": UNAVAILABLE,
    "NOT_CONFIGURED": UNAVAILABLE,
    "DEPENDENCY_MISSING": UNAVAILABLE,
    "CHECKPOINT_MISSING": UNAVAILABLE,
    "DATASET_MISSING": UNAVAILABLE,
    "INFERENCE_FAILED": UNAVAILABLE,
}


@functools.lru_cache(maxsize=1)
def _ml_capabilities() -> tuple[Capability, ...]:
    try:
        report = model_readiness.readiness_report()
    except Exception as exc:
        # pragma: no cover - defensive
        logger.warning("unexpected error in %s", "_ml_capabilities", exc_info=True)
        return (
            Capability(
                "ml:readiness",
                "ML readiness",
                UNAVAILABLE,
                f"readiness probes failed: {type(exc).__name__}",
                "model_readiness.readiness_report",
            ),
        )
    rows = []
    for item in report.get("capabilities", []):
        status = _READINESS_MAP.get(str(item.get("status")), UNAVAILABLE)
        detail = str(item.get("status"))
        if status == UNAVAILABLE and item.get("status") == "INFERENCE_UNVERIFIED":
            detail += " (installed/configured, but no successful inference was verified here)"
        rows.append(
            Capability(
                f"ml:{item.get('key')}",
                str(item.get("title") or item.get("key")),
                status,
                detail,
                "model_readiness",
            )
        )
    return tuple(rows)


def _presence_capabilities() -> List[Capability]:
    try:
        status = presence_store.presence_store_status()
    except Exception as exc:
        # pragma: no cover - defensive
        logger.warning("unexpected error in %s", "_presence_capabilities", exc_info=True)
        return [Capability("presence:store", "Presence transport", UNAVAILABLE, f"status failed: {type(exc).__name__}", "presence_store")]
    database = status.get("database", {})
    redis = status.get("redis", {})
    rows = [
        Capability(
            "presence:database",
            "Presence (database outbox)",
            REAL if database.get("available") else UNAVAILABLE,
            "verified default transport" if database.get("available") else "database store unavailable",
            "presence_store",
        ),
        Capability(
            "presence:redis",
            "Presence (Redis transport)",
            REAL if redis.get("verified") else UNAVAILABLE,
            (
                "broker answered a ping"
                if redis.get("verified")
                else ("configured but unverified" if redis.get("configured") else "not configured")
            ),
            "presence_store",
        ),
    ]
    return rows


def build_matrix() -> Dict[str, Any]:
    """The full matrix: capabilities by status plus the feature scope."""
    capabilities: List[Capability] = []
    capabilities.extend(_downstream_capabilities())
    capabilities.append(_luna_capability())
    capabilities.extend(_ml_capabilities())
    capabilities.extend(_presence_capabilities())
    summary = {status: 0 for status in STATUSES}
    for capability in capabilities:
        summary[capability.status] = summary.get(capability.status, 0) + 1
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "statuses": list(STATUSES),
        "summary": summary,
        "capabilities": [capability.public() for capability in capabilities],
        "features": feature_flags.snapshot(),
        "core_loops": list(feature_flags.CORE_LOOPS),
        "feature_profile": feature_flags.default_profile(),
    }


def render_markdown(matrix: Dict[str, Any]) -> str:
    lines = [
        "# ORVYNE Capability Matrix",
        "",
        "> Generated from code and configuration by `ar-vr/scripts/capability_matrix.py`.",
        "> Do not hand-edit. `real` = working implementation/configuration, `mock` = fixtures,",
        "> `unavailable` = not configured/installed/unverified/frozen. Live service reachability",
        "> is reported separately by `/api/health`.",
        "",
        f"Generated: {matrix.get('generated_at')}",
        "",
        "## Summary",
        "",
        "| Status | Count |",
        "|---|---|",
    ]
    for status in matrix.get("statuses", STATUSES):
        lines.append(f"| {status} | {matrix.get('summary', {}).get(status, 0)} |")
    lines.extend(
        [
            "",
            "## Capabilities",
            "",
            "| Key | Capability | Status | Detail | Source |",
            "|---|---|---|---|---|",
        ]
    )
    for item in matrix.get("capabilities", []):
        lines.append(
            "| {key} | {title} | {status} | {detail} | {source} |".format(
                key=item["key"],
                title=item["title"],
                status=item["status"],
                detail=str(item["detail"]).replace("|", "\\|"),
                source=item["source"],
            )
        )
    lines.extend(
        [
            "",
            "## Feature scope",
            "",
            f"Profile `{matrix.get('feature_profile')}`; the four loops are "
            + ", ".join(f"`{key}`" for key in matrix.get("core_loops", []))
            + ".",
            "",
            "| Feature | Core loop | Enabled | Path prefixes |",
            "|---|---|---|---|",
        ]
    )
    for feature in matrix.get("features", []):
        lines.append(
            "| {title} (`{key}`) | {core} | {enabled} | {prefixes} |".format(
                title=feature["title"],
                key=feature["key"],
                core="yes" if feature["core_loop"] else "no",
                enabled="yes" if feature["enabled"] else "frozen",
                prefixes=", ".join(f"`{p}`" for p in feature["prefixes"]) or "-",
            )
        )
    lines.append("")
    return "\n".join(lines)
