from __future__ import annotations

import os

import httpx
import pytest

from app import config


pytestmark = pytest.mark.skipif(
    os.getenv("ORVYNE_LIVE_SMOKE") != "1",
    reason="Set ORVYNE_LIVE_SMOKE=1 to run optional live downstream smoke tests",
)


def _require_env(*names: str) -> dict[str, str]:
    missing = [name for name in names if not os.getenv(name)]
    if missing:
        pytest.skip(f"Missing live credentials: {', '.join(missing)}")
    return {name: os.environ[name] for name in names}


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


def test_live_wya_health():
    _probe(f"{config.WYA_BASE_URL}/health/ready", {"ready", "ok"})


def test_live_wya_auth_and_wardrobe_schema():
    values = _require_env("ORVYNE_LIVE_WYA_EMAIL", "ORVYNE_LIVE_WYA_PASSWORD")
    _probe(f"{config.WYA_BASE_URL}/health/ready", {"ready", "ok"})
    with httpx.Client(base_url=config.WYA_BASE_URL, timeout=15.0) as client:
        login = client.post(
            "/api/auth/login",
            json={"email": values["ORVYNE_LIVE_WYA_EMAIL"], "password": values["ORVYNE_LIVE_WYA_PASSWORD"]},
        )
        assert login.status_code == 200, login.text
        token = login.json().get("access_token")
        assert isinstance(token, str) and token
        wardrobe = client.get("/api/wardrobe", headers={"Authorization": f"Bearer {token}"})
        assert wardrobe.status_code == 200, wardrobe.text
        items = wardrobe.json()
    assert isinstance(items, list)
    for item in items:
        assert isinstance(item, dict)
        assert isinstance(item.get("item_id"), str) and item["item_id"]
        assert isinstance(item.get("name"), str)
        assert item.get("category") is None or isinstance(item["category"], str)
        assert item.get("image_url") is None or isinstance(item["image_url"], str)


def test_live_tryon_health_and_pipeline_status():
    _probe(f"{config.TRYON_BASE_URL}/api/health", {"ok", "healthy"})
    with httpx.Client(base_url=config.TRYON_BASE_URL, timeout=10.0) as client:
        status = client.get("/api/tryon/status")
    assert status.status_code == 200, status.text
    assert isinstance(status.json(), dict)


def test_live_tryon_request_validation_and_preview():
    values = _require_env("ORVYNE_LIVE_TRYON_USER_ID", "ORVYNE_LIVE_TRYON_GARMENT_URL")
    with httpx.Client(base_url=config.TRYON_BASE_URL, timeout=60.0) as client:
        invalid = client.post(
            "/api/tryon",
            headers={"X-User-Id": values["ORVYNE_LIVE_TRYON_USER_ID"]},
            json={"avatar": "feminine", "garmentImageUrl": "", "category": "top"},
        )
        assert invalid.status_code in (400, 422)
        generated = client.post(
            "/api/tryon",
            headers={"X-User-Id": values["ORVYNE_LIVE_TRYON_USER_ID"]},
            json={
                "avatar": "feminine",
                "garmentImageUrl": values["ORVYNE_LIVE_TRYON_GARMENT_URL"],
                "category": "top",
            },
        )
    if generated.status_code == 503:
        pytest.skip(f"TryOn pipeline is not ready: {generated.text[:160]}")
    assert generated.status_code == 200, generated.text
    body = generated.json()
    assert isinstance(body.get("url"), str) and body["url"]


def test_live_velaris_health_and_design_retrieval():
    _probe(f"{config.VELARIS_BASE_URL}/api/health", {"ok", "healthy"})
    with httpx.Client(base_url=config.VELARIS_BASE_URL, timeout=30.0) as client:
        designs = client.get("/api/saved-designs", params={"limit": 1, "offset": 0})
        trends = client.get("/api/trends")
    assert designs.status_code == 200, designs.text
    assert isinstance(designs.json(), list)
    assert trends.status_code == 200, trends.text
    assert isinstance(trends.json(), dict)


def test_live_velaris_design_generation():
    values = _require_env("ORVYNE_LIVE_VELARIS_PROMPT")
    with httpx.Client(base_url=config.VELARIS_BASE_URL, timeout=90.0) as client:
        generated = client.post("/api/generate-design", json={"prompt": values["ORVYNE_LIVE_VELARIS_PROMPT"]})
    if generated.status_code in (500, 503):
        pytest.skip(f"VELARIS design model is not available: {generated.text[:160]}")
    assert generated.status_code == 200, generated.text
    body = generated.json()
    assert isinstance(body, dict) and body


def test_live_gateway_auth_propagation():
    values = _require_env("ORVYNE_LIVE_GATEWAY_EMAIL", "ORVYNE_LIVE_GATEWAY_PASSWORD")
    with httpx.Client(base_url="http://127.0.0.1:8001", timeout=30.0) as client:
        login = client.post(
            "/api/auth/login",
            json={"email": values["ORVYNE_LIVE_GATEWAY_EMAIL"], "password": values["ORVYNE_LIVE_GATEWAY_PASSWORD"]},
        )
        assert login.status_code == 200, login.text
        token = login.json().get("access_token")
        assert isinstance(token, str) and token
        headers = {"Authorization": f"Bearer {token}"}
        me = client.get("/api/auth/me", headers=headers)
        wardrobe = client.post("/api/wardrobe/browse", headers=headers)
    assert me.status_code == 200, me.text
    assert wardrobe.status_code in (200, 424, 503), wardrobe.text
    if wardrobe.status_code == 200:
        body = wardrobe.json()
        # The gateway merges WYA items with mall purchases, so the source is
        # "wya" or "wya+mall" depending on what the user owns.
        assert str(body.get("source", "")).startswith("wya")
        assert isinstance(body["items"], list)
