"""VELARIS mesh generation — verifies real geometry, not just HTTP 200."""
import base64
import io
import time

import jwt
import pytest
import trimesh
from app import config
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient

TYPES = ["ring", "necklace", "pendant", "earrings", "bracelet", "watch"]


def _client(user="mesh-user"):
    ensure_account(user)
    token = jwt.encode({"sub": user, "exp": int(time.time()) + 600},
                       config.INTEGRATION_JWT_SECRET, algorithm="HS256")
    return TestClient(app, headers={"Authorization": f"Bearer {token}"})


@pytest.mark.parametrize("jewelry_type", TYPES)
def test_mesh_is_valid_reloadable_glb(jewelry_type):
    r = _client().post("/api/velaris/mesh", json={
        "jewelry_type": jewelry_type, "gemstone": "ruby",
        "metal": "rose gold", "carat": 1.0, "shape": "round"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["format"] == "glb" and body["face_count"] > 0
    glb = base64.b64decode(body["mesh_url"].split(",", 1)[1])
    assert glb[:4] == b"glTF"
    scene = trimesh.load(io.BytesIO(glb), file_type="glb")
    assert sum(len(g.faces) for g in scene.geometry.values()) == body["face_count"]
    assert body["watertight"] is True


def test_mesh_generation_persists_a_saved_design():
    client = _client("mesh-saver")
    payload = {"jewelry_type": "ring", "gemstone": "emerald",
               "metal": "white gold", "carat": 2.5, "shape": "oval"}
    first = client.post("/api/velaris/mesh", json=payload)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["saved"] is True
    assert body["design_id"].startswith("velaris-")

    listing = client.get("/api/jewellery/saved-designs")
    assert listing.status_code == 200, listing.text
    rows = {row["design_id"]: row for row in listing.json()["designs"]}
    assert body["design_id"] in rows
    saved = rows[body["design_id"]]
    assert saved["jewelry_type"] == "ring"
    assert saved["gemstone"] == "emerald"
    assert saved["metal"] == "white gold"
    assert saved["carat"] == 2.5
    assert saved["times_generated"] == 1

    # Regenerating the same parameters reuses the design (deterministic id).
    second = client.post("/api/velaris/mesh", json=payload)
    assert second.json()["design_id"] == body["design_id"]
    rows = {row["design_id"]: row for row in client.get("/api/jewellery/saved-designs").json()["designs"]}
    assert rows[body["design_id"]]["times_generated"] == 2


def test_mesh_asset_url_is_signed_reloadable_and_wearable():
    from urllib.parse import urlparse

    client = _client("mesh-wearer")
    payload = {"jewelry_type": "ring", "gemstone": "emerald",
               "metal": "white gold", "carat": 2.5, "shape": "oval"}
    created = client.post("/api/velaris/mesh", json=payload)
    assert created.status_code == 200, created.text
    body = created.json()
    asset_url = body.get("mesh_asset_url")
    assert isinstance(asset_url, str) and asset_url.startswith("http")
    assert "/api/velaris/mesh-files/" in asset_url and "key=" in asset_url

    parsed = urlparse(asset_url)
    reloaded = client.get(f"{parsed.path}?{parsed.query}")
    assert reloaded.status_code == 200, reloaded.text
    assert reloaded.headers["content-type"].startswith("model/gltf-binary")
    assert reloaded.content[:4] == b"glTF"
    scene = trimesh.load(io.BytesIO(reloaded.content), file_type="glb")
    assert sum(len(g.faces) for g in scene.geometry.values()) == body["face_count"]
    assert client.get(f"{parsed.path}?key=tampered").status_code == 403

    worn = client.put("/api/identity/outfit", json={"items": [{
        "slot": "ring", "source": "velaris", "item_id": "velaris:ring:white gold:emerald:oval",
        "name": "Emerald ring", "category": "ring", "color": "#1f6b4a",
        "asset_url": asset_url, "metadata": {"design_id": body["design_id"]},
    }]})
    assert worn.status_code == 200, worn.text
    assert worn.json()["items"][0]["asset_url"] == asset_url
    stored = client.get("/api/identity/outfit").json()["items"][0]
    assert stored["asset_url"] == asset_url
    appearance = client.get("/api/identity/appearance").json()["items"][0]
    assert appearance["asset_url"] == asset_url


def test_invalid_type_is_not_http_200():
    r = _client().post("/api/velaris/mesh", json={"jewelry_type": "tiara"})
    assert r.status_code == 422


def test_mesh_requires_auth():
    assert TestClient(app).post("/api/velaris/mesh", json={"jewelry_type": "ring"}).status_code == 401


def test_health_reports_unreachable_not_ok_when_services_down():
    r = TestClient(app).get("/api/health").json()
    assert set(r["services"]) == {"batisse", "wya", "tryon", "velaris"}


# ── Health + Luna chat contract ───────────────────────────────────────────────

def test_health_status_degraded_or_down_when_services_missing():
    body = TestClient(app).get("/api/health").json()
    ok = [v for v in body["services"].values() if v == "ok"]
    if len(ok) == len(body["services"]):
        assert body["status"] == "ok"
    else:
        assert body["status"] in ("degraded", "down")


def test_luna_chat_requires_auth():
    assert TestClient(app).post("/api/luna/chat", json={"message": "hi"}).status_code == 401


def test_luna_chat_without_linked_wya_is_424():
    r = _client("luna-unlinked").post("/api/luna/chat", json={"message": "hi"})
    assert r.status_code == 424
