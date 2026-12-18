import asyncio
import json
import time
from unittest.mock import AsyncMock, patch

import httpx
import jwt
import pytest
from app import config
from app.gateway_helpers import downstream_error
from app.main import app
from app.services.tryon_service import TryOnService
from app.services.wya_service import WYAService
from auth_support import ensure_account
from fastapi.testclient import TestClient


def _client(user="n12-user"):
    ensure_account(user)
    token = jwt.encode({"sub": user, "exp": int(time.time()) + 600}, config.INTEGRATION_JWT_SECRET, algorithm="HS256")
    return TestClient(app, headers={"Authorization": f"Bearer {token}"})


def _mock_service(service, handler):
    service.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return service


def test_wya_auth_contract_register_and_login():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={"access_token": "wya-token", "user": {"user_id": "wya-1"}})

    service = _mock_service(WYAService(base_url="http://wya.test"), handler)
    registered = asyncio.run(service.register({"email": "user@example.com", "password": "secret"}))
    logged_in = asyncio.run(service.login({"email": "user@example.com", "password": "secret"}))
    asyncio.run(service.client.aclose())
    assert registered["access_token"] == "wya-token"
    assert logged_in["user"]["user_id"] == "wya-1"
    assert [path for path, _ in seen] == ["/api/auth/register", "/api/auth/login"]


def test_wya_wardrobe_contract_requires_item_fields():
    service = _mock_service(
        WYAService(base_url="http://wya.test"),
        lambda request: httpx.Response(200, json=[{"id": "legacy", "name": "Shirt"}]),
    )
    with pytest.raises(ValueError, match="item_id"):
        asyncio.run(service.get_wardrobe("token"))
    asyncio.run(service.client.aclose())


def test_gateway_wardrobe_propagates_stored_wya_token_and_item_shape():
    items = [{"item_id": "item-1", "name": "Linen shirt", "category": "Top", "image_url": "/static/shirt.png"}]
    with patch("app.routes_wardrobe.get_wya_token", return_value="stored-wya-token") as token_lookup, patch(
        "app.services.wya_service.WYAService.get_wardrobe", new_callable=AsyncMock, return_value=items
    ) as browse:
        response = _client().post("/api/wardrobe/browse")
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 1
    assert body["items"] == items
    assert body["source"] in {"wya", "wya+mall", "wya+mall+thrift"}
    token_lookup.assert_called_once_with("n12-user")
    browse.assert_awaited_once_with("stored-wya-token")


def test_tryon_contract_builds_request_and_absolute_preview_url():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["user_id"] = request.headers.get("x-user-id")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"url": "/static/tryon_results/look.png"})

    service = _mock_service(TryOnService(base_url="http://tryon.test"), handler)
    result = asyncio.run(service.generate_tryon("http://wya.test/shirt.png", "feminine", "top", "guest-1"))
    asyncio.run(service.client.aclose())
    assert result["url"] == "http://tryon.test/static/tryon_results/look.png"
    assert seen["path"] == "/api/tryon"
    assert seen["user_id"] == "guest-1"
    assert seen["body"] == {
        "avatar": "feminine",
        "garmentImageUrl": "http://wya.test/shirt.png",
        "category": "top",
    }


def test_tryon_contract_rejects_missing_preview_url():
    service = _mock_service(
        TryOnService(base_url="http://tryon.test"),
        lambda request: httpx.Response(200, json={"status": "ok"}),
    )
    with pytest.raises(ValueError, match="no url"):
        asyncio.run(service.generate_tryon("http://wya.test/shirt.png", "feminine", "top", "guest-1"))
    asyncio.run(service.client.aclose())


def test_gateway_tryon_rejects_blank_garment_url():
    response = _client().post("/api/tryon/generate", json={"garment_image_url": "   "})
    assert response.status_code == 422


def test_gateway_tryon_maps_malformed_preview_to_502():
    with patch("app.routes_tryon.get_tryon_user_id", new_callable=AsyncMock, return_value="guest-1"), patch(
        "app.services.tryon_service.TryOnService.generate_tryon",
        new_callable=AsyncMock,
        side_effect=ValueError("TryOn preview response has no url"),
    ):
        response = _client().post("/api/tryon/generate", json={"garment_image_url": "http://wya.test/shirt.png"})
    assert response.status_code == 502
    assert "TryOn" in response.json()["detail"]


def test_gateway_velaris_design_generation_and_retrieval_shape():
    design = {"id": "design-1", "jewelry_type": "ring", "metal": "yellow gold"}
    designs = {"designs": [design]}
    with patch("app.services.velaris_service.VelarisService.generate_design", new_callable=AsyncMock, return_value=design), patch(
        "app.services.velaris_service.VelarisService.list_designs", new_callable=AsyncMock, return_value=designs
    ):
        client = _client()
        generated = client.post("/api/jewellery/generate-design", json={"prompt": "ruby ring"})
        listed = client.get("/api/jewellery/designs")
    assert generated.status_code == 200
    assert generated.json() == design
    assert listed.status_code == 200
    assert listed.json() == designs


def test_gateway_velaris_rejects_invalid_design_payloads():
    with patch("app.services.velaris_service.VelarisService.generate_design", new_callable=AsyncMock, return_value=[]):
        generated = _client().post("/api/jewellery/generate-design", json={"prompt": "ruby ring"})
    with patch("app.services.velaris_service.VelarisService.list_designs", new_callable=AsyncMock, return_value=[]):
        listed = _client().get("/api/jewellery/designs")
    assert generated.status_code == 502
    assert listed.status_code == 502
    assert "invalid design" in generated.json()["detail"]
    assert "invalid design list" in listed.json()["detail"]


def test_downstream_timeout_and_invalid_response_mapping():
    timeout_request = httpx.Request("GET", "http://wya.test/api/wardrobe")
    timeout = httpx.TimeoutException("timed out", request=timeout_request)
    mapped_timeout = downstream_error("WYA", timeout)
    assert mapped_timeout.status_code == 503
    assert "unavailable" in mapped_timeout.detail

    error_request = httpx.Request("POST", "http://tryon.test/api/tryon")
    error_response = httpx.Response(
        500,
        request=error_request,
        text=json.dumps({"error": {"message": "pipeline exploded"}}),
    )
    status_error = httpx.HTTPStatusError("failed", request=error_request, response=error_response)
    mapped_status = downstream_error("TryOn", status_error)
    assert mapped_status.status_code == 502
    assert "pipeline exploded" in mapped_status.detail
