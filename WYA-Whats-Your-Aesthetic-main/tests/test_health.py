"""
test_health.py
──────────────
Tests for GET /health, /health/ready, /health/info
"""

import pytest

import routers.health_router as health_router


class TestLiveness:

    def test_liveness_returns_200(self, client):
        res = client.get("/health")
        assert res.status_code == 200

    def test_liveness_returns_ok(self, client):
        res = client.get("/health")
        assert res.json()["status"] == "ok"


class TestReadiness:

    def test_readiness_returns_200_with_working_db(self, client):
        res = client.get("/health/ready")
        assert res.status_code == 200
        assert res.json()["status"] == "ready"

    def test_readiness_returns_503_with_degraded_body_when_db_fails(self, client, monkeypatch):
        def broken_db():
            raise RuntimeError("database unavailable")

        monkeypatch.setattr(health_router, "get_db", broken_db)
        res = client.get("/health/ready")
        assert res.status_code == 503
        body = res.json()
        assert body["status"] == "degraded"
        assert body["checks"]["database"] == "unavailable"
        assert body["database"] == "unavailable"
        assert "uptime_seconds" in body

    def test_liveness_stays_200_when_db_fails(self, client, monkeypatch):
        def broken_db():
            raise RuntimeError("database unavailable")

        monkeypatch.setattr(health_router, "get_db", broken_db)
        assert client.get("/health").status_code == 200

    def test_readiness_has_database_check(self, client):
        """Response must include a database field in checks."""
        res = client.get("/health/ready")
        body = res.json()
        assert "checks" in body
        assert "database" in body["checks"]

    def test_readiness_has_uptime(self, client):
        """Response must include uptime_seconds."""
        res = client.get("/health/ready")
        assert "uptime_seconds" in res.json()

    def test_readiness_db_ok_with_test_db(self, client):
        """With our patched test DB in place, readiness should return 200."""
        res = client.get("/health/ready")
        assert res.status_code == 200
        assert res.json()["checks"]["database"] == "ok"


class TestInfo:

    def test_info_returns_200(self, client):
        res = client.get("/health/info")
        assert res.status_code == 200

    def test_info_has_app_name(self, client):
        res = client.get("/health/info")
        assert "WYA" in res.json()["app"]

    def test_info_has_version(self, client):
        res = client.get("/health/info")
        assert "version" in res.json()

    def test_info_has_uptime(self, client):
        res = client.get("/health/info")
        assert "uptime_seconds" in res.json()
        assert res.json()["uptime_seconds"] >= 0

    def test_info_has_environment(self, client):
        res = client.get("/health/info")
        assert "environment" in res.json()


class TestDiscovery:
    def test_root_advertises_real_health_paths(self, client):
        body = client.get("/").json()
        assert body["health"] == "/health"
        assert body["health_ready"] == "/health/ready"
        assert "/api/health" not in str(body)
        assert client.get(body["health"]).status_code == 200
        assert client.get(body["health_ready"]).status_code == 200
