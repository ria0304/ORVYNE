"""Request context, metrics, capability matrix and feature-scope contracts."""

from __future__ import annotations

import asyncio
import logging

import httpx
from app import capabilities, feature_flags, metrics, request_context
from app.main import app
from app.services.http_client import downstream_event_hooks
from fastapi.testclient import TestClient


def test_sanitize_request_id_accepts_safe_ids_and_rejects_unsafe_ones():
    assert request_context.sanitize_request_id("abc-123_XYZ") == "abc-123_XYZ"
    assert request_context.sanitize_request_id("") is None
    assert request_context.sanitize_request_id("x" * 65) is None
    assert request_context.sanitize_request_id("bad id") is None
    assert request_context.sanitize_request_id("bad\nid") is None


def test_downstream_headers_carry_request_id_and_client_ip():
    request_token = request_context.set_request_id("req-42")
    ip_token = request_context.client_ip_var.set("203.0.113.9")
    try:
        headers = request_context.downstream_headers()
    finally:
        request_context.client_ip_var.reset(ip_token)
        request_context.reset_request_id(request_token)
    assert headers == {"X-Request-Id": "req-42", "X-Forwarded-For": "203.0.113.9"}


def test_downstream_hooks_forward_request_id_and_record_service_metrics():
    seen = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        seen["request_id"] = request.headers.get("X-Request-Id")
        return httpx.Response(200, request=request)

    async def run() -> None:
        token = request_context.set_request_id("req-downstream")
        try:
            transport = httpx.MockTransport(handler)
            async with httpx.AsyncClient(transport=transport, event_hooks=downstream_event_hooks()) as client:
                await client.get("http://127.0.0.1:9002/health")
        finally:
            request_context.reset_request_id(token)

    asyncio.run(run())
    assert seen["request_id"] == "req-downstream"
    assert 'orvyne_downstream_requests_total{service="wya",status="200"}' in metrics.METRICS.render()


def test_json_formatter_stamps_request_id_and_extra_fields():
    token = request_context.set_request_id("req-json")
    try:
        record = logging.LogRecord("app.test", logging.INFO, __file__, 1, "hello", (), None)
        record.request_id = request_context.get_request_id()
        record.status = 200
        output = request_context.JsonLogFormatter().format(record)
    finally:
        request_context.reset_request_id(token)
    assert '"request_id": "req-json"' in output
    assert '"status": 200' in output
    assert '"message": "hello"' in output


def test_metrics_registry_renders_prometheus_text():
    registry = metrics.MetricsRegistry()
    registry.declare("counter", "demo_total", "demo counter")
    registry.declare("gauge", "demo_backlog", "demo gauge")
    registry.declare("histogram", "demo_seconds", "demo histogram", buckets=(0.1, 1.0))
    registry.inc("demo_total", {"kind": "a"})
    registry.set_gauge("demo_backlog", 3, {"queue": "presence"})
    registry.observe("demo_seconds", 0.05, {"service": "wya"})
    registry.observe("demo_seconds", 2.0, {"service": "wya"})
    text = registry.render()
    assert "# TYPE demo_total counter" in text
    assert 'demo_total{kind="a"} 1' in text
    assert "# TYPE demo_backlog gauge" in text
    assert 'demo_backlog{queue="presence"} 3' in text
    assert registry.get_gauge("demo_backlog", {"queue": "presence"}) == 3.0
    assert 'demo_seconds_bucket{service="wya",le="0.1"} 1' in text
    assert 'demo_seconds_bucket{service="wya",le="1"} 1' in text
    assert 'demo_seconds_bucket{service="wya",le="+Inf"} 2' in text
    assert 'demo_seconds_count{service="wya"} 2' in text


def test_gateway_middleware_echoes_and_generates_request_ids():
    client = TestClient(app)
    try:
        echoed = client.get("/metrics", headers={"X-Request-Id": "caller-supplied-1"})
        generated = client.get("/metrics", headers={"X-Request-Id": "not allowed!"})
    finally:
        client.close()
    assert echoed.status_code == 200
    assert echoed.headers["X-Request-Id"] == "caller-supplied-1"
    assert generated.headers["X-Request-Id"] != "not allowed!"
    assert len(generated.headers["X-Request-Id"]) == 32 and generated.headers["X-Request-Id"].isalnum()


def test_metrics_endpoint_exposes_gateway_metrics():
    client = TestClient(app)
    try:
        # One request first so the duration histogram has an observation to
        # render (the middleware records after the response is produced).
        client.get("/metrics")
        response = client.get("/metrics")
    finally:
        client.close()
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert "orvyne_http_requests_total" in response.text
    assert "orvyne_http_request_duration_seconds_bucket" in response.text


def test_capability_matrix_endpoint_is_generated_and_honest():
    client = TestClient(app)
    try:
        response = client.get("/api/capabilities")
    finally:
        client.close()
    assert response.status_code == 200
    body = response.json()
    assert body["core_loops"] == ["walk_lane", "enter_venue", "try_outfits", "talk_luna"]
    keys = {item["key"] for item in body["capabilities"]}
    assert {"downstream:batisse", "downstream:wya", "downstream:tryon", "downstream:velaris", "luna:chat", "presence:database"} <= keys
    for item in body["capabilities"]:
        assert item["status"] in capabilities.STATUSES
    assert sum(body["summary"].values()) == len(body["capabilities"])
    assert body["features"] and all("enabled" in feature for feature in body["features"])


def test_feature_scope_core_profile_keeps_only_the_four_loops():
    resolved = feature_flags.resolve(profile="core", env={})
    assert all(resolved[key] for key in feature_flags.CORE_LOOPS)
    frozen = [key for key, value in resolved.items() if not value]
    assert "crafting" in frozen and "pets" in frozen and "creation_studio" in frozen
    full = feature_flags.resolve(profile="full", env={})
    assert all(full.values())


def test_feature_scope_env_override_wins_over_profile():
    env = {"ORVYNE_FEATURE_PROFILE": "core", "ORVYNE_FEATURE_PETS": "on", "ORVYNE_FEATURE_TALK_LUNA": "off"}
    resolved = feature_flags.resolve(env=env)
    assert resolved["pets"] is True
    assert resolved["talk_luna"] is False


def test_feature_path_matching_uses_longest_prefix():
    feature = feature_flags.feature_for_path("/api/pets/123/care")
    assert feature is not None and feature.key == "pets"
    assert feature_flags.path_allowed("/api/health") == (True, None)
    resolved = feature_flags.resolve(profile="core", env={})
    allowed, frozen = feature_flags.path_allowed("/api/pets/123", resolved)
    assert (allowed, frozen) == (False, "pets")


def test_frozen_feature_is_refused_only_when_enforcement_is_on(monkeypatch):
    monkeypatch.setenv("ORVYNE_ENFORCE_FEATURE_FLAGS", "true")
    monkeypatch.setattr(feature_flags, "_RESOLVED", feature_flags.resolve(profile="core", env={}))
    client = TestClient(app)
    try:
        response = client.get("/api/pets/123")
    finally:
        client.close()
    assert response.status_code == 404
    assert response.json()["feature"] == "pets"
    assert response.json()["request_id"] == response.headers["X-Request-Id"]


def test_liveness_and_readiness_probes():
    client = TestClient(app)
    try:
        live = client.get("/livez")
        ready = client.get("/readyz")
    finally:
        client.close()
    assert live.status_code == 200
    assert live.json() == {"status": "ok"}
    assert ready.status_code == 200
    body = ready.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body.get("redis", "ok") in ("ok", "unavailable")


def test_readiness_fails_only_on_the_database(monkeypatch):
    from app import database

    class BrokenSession:
        def execute(self, *args, **kwargs):
            raise RuntimeError("database down")

        def close(self):
            pass

    monkeypatch.setattr(database, "get_db_session", lambda: BrokenSession())
    client = TestClient(app)
    try:
        ready = client.get("/readyz")
        live = client.get("/livez")
    finally:
        client.close()
    assert ready.status_code == 503
    assert ready.json()["database"] == "unavailable"
    assert live.status_code == 200


def test_record_helpers_update_every_declared_series():
    metrics.record_http_request("GET", "/boom", 500, 0.01)
    metrics.record_http_request("GET", "/fine", 200, 0.01)
    metrics.record_sync_job("wya", "wardrobe", "failed")
    metrics.record_sync_job("wya", "wardrobe", "succeeded")
    metrics.record_luna_call("live", "failure")
    metrics.record_luna_call("mock", "success")

    text = metrics.METRICS.render()
    assert 'orvyne_http_requests_failed_total{method="GET",path="/boom",status="500"}' in text
    assert 'orvyne_http_requests_failed_total{method="GET",path="/fine"' not in text, "2xx responses are not failures"
    assert 'orvyne_sync_jobs_failed_total{job_type="wardrobe",service="wya"}' in text
    assert 'orvyne_sync_jobs_succeeded_total{job_type="wardrobe",service="wya"}' in text
    assert 'orvyne_luna_calls_failed_total{mode="live"}' in text
    assert metrics.METRICS.get_gauge("orvyne_luna_provider_mode") == 0, "the last Luna call was mock"


def test_presence_connection_gauge_tracks_active_sockets():
    start = metrics.METRICS.get_gauge("orvyne_presence_connections_active") or 0
    metrics.record_presence_connection("connect")
    metrics.record_presence_connection("connect")
    assert metrics.METRICS.get_gauge("orvyne_presence_connections_active") == start + 2
    metrics.record_presence_connection("disconnect")
    assert metrics.METRICS.get_gauge("orvyne_presence_connections_active") == start + 1
