"""VELARIS image classifiers: local CV features + gateway cascade.

Synthetic PIL drawings stand in for jewellery photos: a gold annulus reads
as a ring, an upper arc as a necklace, two drops as earrings, a saturated
red blob as a ruby. The classifier must read those pixels — keyword text is
deliberately misleading in the endpoint tests.
"""

from __future__ import annotations

import base64
import io

import pytest
from app import auth, database
from app import velaris_image_classifier as vic
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

GOLD = (212, 160, 32)
SILVER = (200, 205, 215)


def _png(image: Image.Image) -> str:
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def ring_image() -> str:
    img = Image.new("RGB", (240, 240), (250, 250, 250))
    draw = ImageDraw.Draw(img)
    draw.ellipse([60, 60, 180, 180], outline=GOLD, width=16)
    draw.ellipse([104, 38, 136, 70], fill=(200, 20, 30))  # ruby on top
    return _png(img)


def necklace_image() -> str:
    img = Image.new("RGB", (320, 240), (250, 250, 250))
    draw = ImageDraw.Draw(img)
    # Sagging chain: the lower arc of a tall ellipse, fully inside frame.
    draw.arc([30, -70, 290, 230], start=25, end=155, fill=GOLD, width=8)
    return _png(img)


def earrings_image() -> str:
    img = Image.new("RGB", (320, 240), (250, 250, 250))
    draw = ImageDraw.Draw(img)
    for cx in (110, 210):
        draw.ellipse([cx - 22, 90, cx + 22, 150], fill=(30, 90, 220))  # sapphires
        draw.line([(cx, 40), (cx, 90)], fill=SILVER, width=5)
    return _png(img)


def ornate_gold_image() -> str:
    img = Image.new("RGB", (240, 240), (250, 250, 250))
    draw = ImageDraw.Draw(img)
    draw.ellipse([50, 50, 190, 190], outline=GOLD, width=10)
    for i in range(14):
        import math

        x = 120 + 70 * math.cos(i * 0.9)
        y = 120 + 70 * math.sin(i * 0.9)
        draw.ellipse([x - 9, y - 9, x + 9, y + 9], fill=GOLD)
    return _png(img)


def minimal_silver_image() -> str:
    img = Image.new("RGB", (240, 240), (250, 250, 250))
    draw = ImageDraw.Draw(img)
    draw.ellipse([70, 70, 170, 170], outline=SILVER, width=7)
    return _png(img)


# ── Direct CV classifier ──────────────────────────────────────────────────────

def test_cv_classifies_ring_from_annulus_shape():
    result = vic.classify_type_from_image(ring_image())
    assert result is not None
    assert result["method"] == "local_cv_features"
    assert result["type"] in ("ring", "bracelet")
    assert result["features"]["hole_ratio"] > 0.05
    assert result["probabilities"][result["type"]] >= 0.3


def test_cv_classifies_necklace_arc_and_earring_pair():
    necklace = vic.classify_type_from_image(necklace_image())
    assert necklace is not None
    assert necklace["type"] == "necklace"
    earrings = vic.classify_type_from_image(earrings_image())
    assert earrings is not None
    assert earrings["type"] == "earrings"
    assert earrings["features"]["component_count"] >= 2


def test_cv_detects_ruby_and_sapphire_by_colour():
    ring = vic.detect_gemstones_from_image(ring_image())
    assert ring is not None
    labels = {d["label"] for d in ring["detections"]}
    assert "Ruby" in labels
    for det in ring["detections"]:
        assert len(det["box"]) == 4
        assert det["backend"] == "cv-color"
    earrings = vic.detect_gemstones_from_image(earrings_image())
    assert earrings is not None
    assert "Sapphire" in {d["label"] for d in earrings["detections"]}


def test_cv_style_distinguishes_ornate_gold_from_minimal_silver():
    ornate = vic.classify_style_from_image(ornate_gold_image())
    minimal = vic.classify_style_from_image(minimal_silver_image())
    assert ornate is not None and minimal is not None
    assert ornate["style"] == "Traditional"
    assert minimal["style"] == "Modern"
    assert ornate["features"]["warm_gold_fraction"] > minimal["features"]["warm_gold_fraction"]


def test_cv_rejects_non_images():
    assert vic.classify_type_from_image("not-base64") is None
    assert vic.classify_type_from_image(None) is None
    assert vic.detect_gemstones_from_image("") is None


# ── Gateway cascade ───────────────────────────────────────────────────────────

@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path}/velaris-cls.db", future=True,
                           connect_args={"check_same_thread": False})
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    c = TestClient(app)
    yield c
    c.close()
    engine.dispose()


def hdrs(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


class UnavailableVelaris:
    async def classify_type(self, req):
        return {"available": False, "message": "checkpoint not found"}

    async def classify_style(self, req):
        return {"available": False, "message": "checkpoint not found"}

    async def detect_gemstones(self, req):
        return {"available": False, "message": "weights not found"}


class TrainedVelaris:
    async def classify_type(self, req):
        return {"available": True, "type": "Ring", "confidence": 0.93, "probabilities": {"Ring": 0.93}}

    async def classify_style(self, req):
        return {"available": True, "style": "Modern", "confidence": 0.9}

    async def detect_gemstones(self, req):
        return {"available": True, "detections": [{"label": "Ruby", "confidence": 0.8, "box": [1, 2, 3, 4]}]}


def test_gateway_falls_back_to_cv_not_keywords(client: TestClient, monkeypatch):
    monkeypatch.setattr("app.routes.velaris.get_velaris_service", lambda: UnavailableVelaris())
    user = hdrs("velaris-cv-1")
    # Misleading text on purpose: the pixels say necklace.
    res = client.post("/api/velaris/classify-type", headers=user,
                      json={"image": necklace_image(), "image_description": "a gold ring"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["method"] == "local_cv_features"
    assert body["type"] == "necklace"


def test_gateway_prefers_trained_cnn_when_available(client: TestClient, monkeypatch):
    monkeypatch.setattr("app.routes.velaris.get_velaris_service", lambda: TrainedVelaris())
    user = hdrs("velaris-cv-2")
    res = client.post("/api/velaris/classify-type", headers=user, json={"image": necklace_image()})
    assert res.status_code == 200
    assert res.json()["type"] == "Ring"  # the trained service's answer wins


def test_gateway_style_and_gemstone_endpoints_use_cv_when_cnn_unavailable(client: TestClient, monkeypatch):
    monkeypatch.setattr("app.routes.velaris.get_velaris_service", lambda: UnavailableVelaris())
    user = hdrs("velaris-cv-3")
    style = client.post("/api/velaris/classify-style", headers=user, json={"image": ornate_gold_image()})
    assert style.status_code == 200, style.text
    assert style.json()["style"] == "Traditional"
    assert style.json()["method"] == "local_cv_features"
    gems = client.post("/api/velaris/detect-gemstones", headers=user, json={"image": ring_image()})
    assert gems.status_code == 200, gems.text
    assert "Ruby" in {d["label"] for d in gems.json()["detections"]}
    # No image at all: honest 422, no fabricated classification.
    missing = client.post("/api/velaris/classify-style", headers=user, json={})
    assert missing.status_code == 422


def test_gateway_keyword_fallback_only_without_image(client: TestClient, monkeypatch):
    monkeypatch.setattr("app.routes.velaris.get_velaris_service", lambda: UnavailableVelaris())
    user = hdrs("velaris-cv-4")
    res = client.post("/api/velaris/classify-type", headers=user,
                      json={"image_description": "silver bracelet bangle"})
    assert res.status_code == 200
    assert res.json()["method"] == "keyword_fallback"
    assert res.json()["type"] == "bracelet"


def test_gateway_keyword_fallback_recognises_watches(client: TestClient, monkeypatch):
    monkeypatch.setattr("app.routes.velaris.get_velaris_service", lambda: UnavailableVelaris())
    user = hdrs("velaris-cv-5")
    res = client.post("/api/velaris/classify-type", headers=user,
                      json={"image_description": "rose gold wristwatch with a diamond bezel"})
    assert res.status_code == 200, res.text
    assert res.json()["type"] == "watch"
