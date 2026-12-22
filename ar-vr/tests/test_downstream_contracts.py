from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from app import config, database
from app import main as main_module
from app.routes import meta as routes_meta
from app.services.batisse_service import BatisseService
from app.services.tryon_service import TryOnService
from app.services.velaris_service import VelarisService
from app.services.wya_service import WYAService
from fastapi.testclient import TestClient


def _with_transport(service, handler):
    service.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return service


def test_env_example_matches_active_service_ports():
    env_example = Path(__file__).resolve().parents[1] / "backend" / "env.example"
    text = env_example.read_text(encoding="utf-8")
    assert "BATISSE_BASE_URL=http://127.0.0.1:9001" in text
    assert "WYA_BASE_URL=http://127.0.0.1:9002" in text
    assert "TRYON_BASE_URL=http://127.0.0.1:9003" in text
    assert "VELARIS_BASE_URL=http://127.0.0.1:9004" in text
    assert "http://127.0.0.1:8000" not in text


def test_batisse_ping_rejects_error_status():
    service = _with_transport(
        BatisseService(base_url="http://batisse.test"),
        lambda request: httpx.Response(404, json={"status": "not found"}),
    )
    assert asyncio.run(service.ping()) is False
    asyncio.run(service.client.aclose())


def test_wya_ping_requires_ready_payload():
    service = _with_transport(
        WYAService(base_url="http://wya.test"),
        lambda request: httpx.Response(200, json={"status": "ready"}),
    )
    assert asyncio.run(service.ping()) is True
    asyncio.run(service.client.aclose())


def test_wya_ping_rejects_malformed_payload():
    service = _with_transport(
        WYAService(base_url="http://wya.test"),
        lambda request: httpx.Response(200, text="not json"),
    )
    assert asyncio.run(service.ping()) is False
    asyncio.run(service.client.aclose())


def test_tryon_ping_rejects_401():
    service = _with_transport(
        TryOnService(base_url="http://tryon.test"),
        lambda request: httpx.Response(401, json={"status": "healthy"}),
    )
    assert asyncio.run(service.ping()) is False
    asyncio.run(service.client.aclose())


def test_velaris_ping_requires_healthy_payload():
    service = VelarisService(base_url="http://velaris.test")
    service.client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"status": "healthy"})
        )
    )
    assert asyncio.run(service.ping()) is True
    asyncio.run(service.client.aclose())


def test_wya_contract_get_wardrobe():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["authorization"] = request.headers.get("authorization")
        return httpx.Response(200, json=[{"item_id": "item-1", "name": "Linen shirt"}])

    service = _with_transport(WYAService(base_url="http://wya.test"), handler)
    result = asyncio.run(service.get_wardrobe("token-123"))
    asyncio.run(service.client.aclose())
    assert result == [{"item_id": "item-1", "name": "Linen shirt"}]
    assert seen["path"] == "/api/wardrobe"
    assert seen["authorization"] == "Bearer token-123"


def test_tryon_contract_generate_tryon():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["user_id"] = request.headers.get("x-user-id")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"url": "/results/look.png"})

    service = _with_transport(TryOnService(base_url="http://tryon.test"), handler)
    result = asyncio.run(
        service.generate_tryon(
            "http://garments.test/shirt.png", "stand-in", "tops", "tryon-user-1"
        )
    )
    asyncio.run(service.client.aclose())
    assert result["url"] == "http://tryon.test/results/look.png"
    assert seen["path"] == "/api/tryon"
    assert seen["user_id"] == "tryon-user-1"
    assert seen["body"]["avatar"] == "stand-in"
    assert seen["body"]["garmentImageUrl"] == "http://garments.test/shirt.png"
    assert seen["body"]["category"] == "tops"


def test_tryon_retries_same_origin_url_with_local_static_path():
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        if len(bodies) == 1:
            return httpx.Response(400, json={"detail": "Unrecognized garment image URL"})
        return httpx.Response(200, json={"url": "/static/tryon_results/look.png"})

    service = _with_transport(TryOnService(base_url="http://tryon.test"), handler)
    result = asyncio.run(
        service.generate_tryon(
            "http://tryon.test/static/uploads/shirt.png", "stand-in", "top", "tryon-user-1"
        )
    )
    asyncio.run(service.client.aclose())
    assert result["url"] == "http://tryon.test/static/tryon_results/look.png"
    assert bodies[0]["garmentImageUrl"] == "http://tryon.test/static/uploads/shirt.png"
    assert bodies[1]["garmentImageUrl"] == "/static/uploads/shirt.png"


def test_tryon_imports_data_url_after_downstream_rejection():
    bodies = []
    uploads = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/uploads/garment":
            uploads.append(request)
            return httpx.Response(
                200,
                json={"url": "/static/uploads/imported.png", "cutoutUrl": "/static/cutouts/imported.png"},
            )
        body = json.loads(request.content)
        bodies.append(body)
        if len(bodies) == 1:
            return httpx.Response(400, json={"detail": "Unrecognized garment image URL"})
        return httpx.Response(200, json={"url": "/static/tryon_results/look.png"})

    service = _with_transport(TryOnService(base_url="http://tryon.test"), handler)
    data_url = "data:image/png;base64,iVBORw0KGgo="
    result = asyncio.run(service.generate_tryon(data_url, "stand-in", "top", "tryon-user-2"))
    asyncio.run(service.client.aclose())
    assert result["url"] == "http://tryon.test/static/tryon_results/look.png"
    assert bodies[0]["garmentImageUrl"] == data_url
    assert bodies[1]["garmentImageUrl"] == "/static/cutouts/imported.png"
    assert uploads[0].headers["x-user-id"] == "tryon-user-2"
    assert b"gateway-garment.png" in uploads[0].content


def test_velaris_contract_list_designs():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        return httpx.Response(200, json={"designs": []})

    service = VelarisService(base_url="http://velaris.test")
    service.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    result = asyncio.run(service.list_designs())
    asyncio.run(service.client.aclose())
    assert result == {"designs": []}
    assert seen["path"] == "/api/trends"


def test_velaris_contract_generate_design():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"id": "design-1"})

    service = VelarisService(base_url="http://velaris.test")
    service.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    result = asyncio.run(service.generate_design({"prompt": "ruby ring"}))
    asyncio.run(service.client.aclose())
    assert result == {"id": "design-1"}
    assert seen["path"] == "/api/generate-design"
    assert seen["body"] == {"prompt": "ruby ring"}


class _PingService:
    def __init__(self, ok: bool):
        self.ok = ok

    async def ping(self) -> bool:
        return self.ok


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        ({"batisse": True, "wya": True, "tryon": True, "velaris": True}, "ok"),
        ({"batisse": True, "wya": False, "tryon": True, "velaris": False}, "degraded"),
        ({"batisse": False, "wya": False, "tryon": False, "velaris": False}, "down"),
    ],
)
def test_health_reports_mocked_downstream_states(monkeypatch, states, expected):
    for service, ok in states.items():
        monkeypatch.setattr(
            routes_meta,
            f"get_{service}_service",
            lambda ok=ok: _PingService(ok),
        )
    monkeypatch.setattr(config, "APP_VERSION", "9.9.9-test")

    response = TestClient(main_module.app).get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == expected
    assert body["gateway"] == "ok"
    assert body["database"] == "ok"
    assert body["version"] == "9.9.9-test"
    assert set(body["services"]) == {"batisse", "wya", "tryon", "velaris"}
    assert body["services"] == {
        name: ("ok" if ok else "unreachable") for name, ok in states.items()
    }


def test_health_strict_reports_database_failure(monkeypatch):
    class BrokenSession:
        def execute(self, _statement):
            raise RuntimeError("database unavailable")

        def close(self):
            return None

    monkeypatch.setattr(database, "get_db_session", lambda: BrokenSession(), raising=True)
    for service in ("batisse", "wya", "tryon", "velaris"):
        monkeypatch.setattr(routes_meta, f"get_{service}_service", lambda: _PingService(True), raising=True)

    client = TestClient(main_module.app)
    relaxed = client.get("/api/health")
    assert relaxed.status_code == 200
    assert relaxed.json()["database"] == "unavailable"
    assert relaxed.json()["gateway"] == "unavailable"
    assert relaxed.json()["status"] == "degraded"

    strict = client.get("/api/health?strict=1")
    assert strict.status_code == 503
    assert strict.json()["database"] == "unavailable"
