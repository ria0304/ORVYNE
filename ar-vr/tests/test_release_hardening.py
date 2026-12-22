from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
from app import auth, config, database, rate_limiter
from app.main import app
from app.routes import tryon as routes_tryon
from auth_support import ensure_account
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'hardening.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(config, "CAPTURES_DIR", str(tmp_path / "captures"), raising=True)
    monkeypatch.setattr(config, "GARMENTS_DIR", str(tmp_path / "garments"), raising=True)
    database.init_db()
    client = TestClient(app)
    yield client
    client.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def test_responses_carry_request_correlation_id(isolated_client):
    response = isolated_client.get("/api/health")
    assert response.status_code == 200
    assert response.headers.get("X-Request-Id")
    supplied = isolated_client.get("/api/health", headers={"X-Request-Id": "trace-123"})
    assert supplied.headers["X-Request-Id"] == "trace-123"


def test_tryon_garment_url_validator_rejects_path_traversal():
    for bad in (
        "x/static/uploads/../../config.py",
        "/static/uploads/../secret.png",
        "/static/cutouts/nested/shirt.png",
        "https://host.test/static/warped/a.png?raw=1",
        "ftp://host.test/static/uploads/a.png",
        "data:text/javascript;base64,YWxlcnQoMSk=",
    ):
        with pytest.raises(ValueError):
            routes_tryon.validate_tryon_garment_url(bad)
    assert routes_tryon.validate_tryon_garment_url("/static/uploads/shirt_1.png") == "/static/uploads/shirt_1.png"
    assert routes_tryon.validate_tryon_garment_url("https://example.test/jeans.png") == "https://example.test/jeans.png"
    data_url = "data:image/png;base64,iVBORw0KGgo="
    assert routes_tryon.validate_tryon_garment_url(data_url) == data_url


def test_tryon_generate_rejects_traversal_before_calling_downstream(isolated_client, monkeypatch):
    calls: list[str] = []

    async def fake_generate(url, avatar, category, user_id):
        calls.append(url)
        return {"url": "/static/tryon_results/fake.png"}

    monkeypatch.setattr(routes_tryon, "get_tryon_user_id", lambda _user: "guest-1", raising=True)
    monkeypatch.setattr(routes_tryon, "get_tryon_service", lambda: type("Svc", (), {"generate_tryon": fake_generate})(), raising=True)

    response = isolated_client.post(
        "/api/tryon/generate",
        headers=headers("tryon-validator"),
        json={"garment_image_url": "x/static/uploads/../../config.py"},
    )
    assert response.status_code == 422
    assert calls == []


def test_private_capture_image_is_not_cacheable(isolated_client):
    png = b"\x89PNG\r\n\x1a\n" + b"x" * 200
    data_url = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
    saved = isolated_client.post(
        "/api/captures",
        headers=headers("capture-private"),
        json={"name": "private", "data_url": data_url, "viewpoint": {}},
    )
    assert saved.status_code == 200, saved.text
    capture_id = saved.json()["capture_id"]
    image = isolated_client.get(f"/api/captures/{capture_id}/image", headers=headers("capture-private"))
    assert image.status_code == 200
    assert "private" in image.headers["Cache-Control"].lower()
    assert "no-store" in image.headers["Cache-Control"].lower()
    assert "authorization" in [v.strip().lower() for v in image.headers["Vary"].split(",")]


def test_missing_wya_expiry_receives_bounded_ttl(monkeypatch):
    monkeypatch.setattr(auth, "WYA_TOKEN_FALLBACK_TTL_SECONDS", 60, raising=True)
    expiry = auth._token_expiry("opaque-token")
    remaining = (expiry - datetime.now(timezone.utc)).total_seconds()
    assert 0 < remaining <= 61

    class Link:
        token = "opaque-token"
        token_expires_at = expiry

    assert auth._wya_token_valid(Link())
    Link.token_expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    assert not auth._wya_token_valid(Link())


def test_api_responses_carry_security_headers(isolated_client):
    response = isolated_client.get("/api/health")
    assert response.status_code == 200
    expected = {
        "x-content-type-options": "nosniff",
        "x-frame-options": "DENY",
        "referrer-policy": "no-referrer",
        "cross-origin-opener-policy": "same-origin",
        "cross-origin-resource-policy": "same-origin",
    }
    for header, value in expected.items():
        assert response.headers[header] == value
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]


def test_oversized_request_is_rejected_before_handling(isolated_client, monkeypatch):
    monkeypatch.setattr(config, "MAX_REQUEST_BYTES", 32, raising=True)
    response = isolated_client.post(
        "/api/auth/login",
        json={"email": "a" * 100 + "@example.test", "password": "WrongPassword1"},
    )
    assert response.status_code == 413
    assert response.json()["detail"] == "Request body too large"
    assert response.headers["X-Request-Id"]


def _proxy_request(forwarded: str) -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "client": ("127.0.0.1", 12345),
            "headers": [(b"x-forwarded-for", forwarded.encode())],
        }
    )


def test_client_key_trusts_only_valid_forwarded_addresses(monkeypatch):
    monkeypatch.setattr(rate_limiter, "_TRUSTED_PROXIES", {"127.0.0.1"}, raising=True)
    assert rate_limiter.client_key(_proxy_request("198.51.100.7, 10.0.0.1")) == "198.51.100.7"
    assert rate_limiter.client_key(_proxy_request("not-an-ip")) == "127.0.0.1"
    assert rate_limiter.client_key(_proxy_request("")) == "127.0.0.1"


def test_cookie_session_is_http_only_and_mutations_require_csrf(isolated_client):
    ensure_account("cookie-user")
    db = database.get_db_session()
    try:
        acct = db.query(database.Account).filter_by(id="cookie-user").first()
        acct.password_hash = auth.hash_password("correct-horse-1")
        db.commit()
    finally:
        db.close()

    with patch("app.auth.link_wya", new=AsyncMock(return_value="unavailable")), \
         patch("app.auth.link_tryon", new=AsyncMock(return_value="unavailable")):
        login = isolated_client.post(
            "/api/auth/login",
            headers={"X-ORVYNE-SESSION": "cookie"},
            json={"email": "cookie-user@example.invalid", "password": "correct-horse-1"},
        )
    assert login.status_code == 200, login.text
    set_cookie = login.headers.get("set-cookie", "")
    assert f"{config.AUTH_COOKIE_NAME}=" in set_cookie
    assert "httponly" in set_cookie.lower()
    assert "samesite=lax" in set_cookie.lower()
    assert "path=/" in set_cookie.lower()

    # The cookie alone authenticates GET /me (no Bearer token in the browser).
    me = isolated_client.get("/api/auth/me")
    assert me.status_code == 200, me.text
    assert me.json()["user"]["id"] == "cookie-user"

    # Cookie-authenticated state changes need the CSRF marker and an allowed Origin.
    assert isolated_client.post("/api/auth/logout").status_code == 403
    assert isolated_client.get("/api/auth/me").status_code == 200
    origin = config.CORS_ORIGINS[0]
    bad_origin = isolated_client.post(
        "/api/auth/logout",
        headers={"X-ORVYNE-CSRF": "1", "Origin": "https://evil.example"},
    )
    assert bad_origin.status_code == 403
    assert isolated_client.get("/api/auth/me").status_code == 200
    logout = isolated_client.post(
        "/api/auth/logout",
        headers={"X-ORVYNE-CSRF": "1", "Origin": origin},
    )
    assert logout.status_code == 200, logout.text
    assert "max-age=0" in logout.headers.get("set-cookie", "").lower()
    assert isolated_client.get("/api/auth/me").status_code == 401


def test_plain_register_keeps_stateless_bearer_clients_cookieless(isolated_client):
    with patch("app.auth.link_wya", new=AsyncMock(return_value="unavailable")), \
         patch("app.auth.link_tryon", new=AsyncMock(return_value="unavailable")):
        response = isolated_client.post(
            "/api/auth/register",
            json={"email": "cookieless@example.test", "password": "correct-horse-1", "full_name": "Cookie Less"},
        )
    assert response.status_code == 201, response.text
    assert "set-cookie" not in response.headers
    assert isolated_client.get("/api/auth/me", headers={"Authorization": f"Bearer {response.json()['access_token']}"}).status_code == 200


def test_cors_origin_validation_rejects_permissive_or_invalid_values():
    assert config._resolve_cors_origins("https://app.example/", "production") == ["https://app.example"]
    for raw in ("*", "null", "https://app.example/path", "ftp://app.example", ""):
        with pytest.raises(RuntimeError):
            config._resolve_cors_origins(raw, "production")
    assert "http://localhost:5173" in config._resolve_cors_origins(None, "development")


def test_global_default_rate_limit_is_configured():
    assert rate_limiter._DEFAULT_LIMIT.endswith("/minute")
    assert rate_limiter.limiter._default_limits
