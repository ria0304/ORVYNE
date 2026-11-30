"""Smoke tests for Velaris backend (no API keys needed)."""
import json
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

import main
from backend import storage

# Offline suite: python -m pytest tests/test_smoke.py tests/test_pipeline.py -k "not live and not ml_health and not gemstone_hint"
_ROOT = Path(__file__).resolve().parents[1]
storage.init_db()


def _client():
    return TestClient(main.app)


def test_health():
    c = _client()
    r = c.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "healthy"
    assert body["version"] == "2.0.0"
    assert set(body["ml_status"]) == {
        "type_classifier", "style_classifier", "gemstone_detector", "similarity_search"
    }
    assert all(value in {"deferred", "ready", "unavailable"} for value in body["ml_status"].values())


def test_health_before_ml_endpoints_in_fresh_process(tmp_path):
    health_file = tmp_path / "health.json"
    script = """
import json
import sys
from fastapi.testclient import TestClient
import main
for name in ("JewelryTypeClassifier", "JewelryStyleClassifier", "GemstoneDetector", "SimilaritySearch"):
    model = getattr(main, name, None)
    assert getattr(model, "_instance", None) is None, name
health = TestClient(main.app).get("/api/health").json()
with open(sys.argv[1], "w") as handle:
    json.dump(health, handle)
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(health_file)],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    body = json.loads(health_file.read_text())
    assert body["status"] == "healthy"
    assert set(body["ml_status"]) == {
        "type_classifier", "style_classifier", "gemstone_detector", "similarity_search"
    }
    assert all(value in {"deferred", "unavailable"} for value in body["ml_status"].values())
    for name in body["ml_status"]:
        assert body[name] is False


def test_save_list_delete_design():
    c = _client()
    design_id = "vel-test-001"
    payload = {"id": design_id, "name": "Test Ring", "spec": {"type": "Ring"}}
    r = c.post("/api/save-design", json=payload)
    assert r.status_code == 200
    assert r.json()["success"] is True
    assert r.json()["id"] == design_id

    r = c.get("/api/saved-designs?limit=10&offset=0")
    assert r.status_code == 200
    listed = r.json()
    assert isinstance(listed, list)
    assert any(item["id"] == design_id for item in listed)

    r = c.delete(f"/api/saved-designs/{design_id}")
    assert r.status_code == 200
    assert r.json()["success"] is True
    assert r.json()["id"] == design_id

    r = c.get("/api/saved-designs?limit=10&offset=0")
    assert r.status_code == 200
    assert all(item["id"] != design_id for item in r.json())
    assert storage.get_design_by_id(design_id) is None


def test_save_rejects_oversize():
    c = _client()
    big = "x" * (2_000_001)
    r = c.post("/api/save-design", json={"id": "vel-big", "blob": big})
    assert r.status_code == 413


def test_export_pdf_missing():
    c = _client()
    r = c.post("/api/export-pdf", json={"design_id": "nope"})
    assert r.status_code == 404
