from __future__ import annotations

import os

import httpx
import pytest

from app import config


pytestmark = pytest.mark.skipif(
    os.getenv("ORVYNE_LIVE_SMOKE") != "1",
    reason="Set ORVYNE_LIVE_SMOKE=1 to run optional live downstream smoke tests",
)


def _probe(url: str, expected_statuses: set[str]) -> None:
    try:
        response = httpx.get(url, timeout=5.0)
    except httpx.HTTPError as exc:
        pytest.skip(f"{url} is not running: {exc}")
    assert response.status_code < 400, f"{url} returned HTTP {response.status_code}"
    try:
        body = response.json()
    except ValueError:
        pytest.fail(f"{url} returned non-JSON health payload")
    assert isinstance(body, dict)
    assert str(body.get("status", "")).lower() in expected_statuses


def test_live_batisse_health():
    _probe(f"{config.BATISSE_BASE_URL}/api/health", {"ok"})


def test_live_wya_readiness():
    _probe(f"{config.WYA_BASE_URL}/health/ready", {"ready", "ok"})


def test_live_tryon_health():
    _probe(f"{config.TRYON_BASE_URL}/api/health", {"ok", "healthy"})


def test_live_velaris_health():
    _probe(f"{config.VELARIS_BASE_URL}/api/health", {"ok", "healthy"})
