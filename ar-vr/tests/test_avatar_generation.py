from __future__ import annotations

import base64
import io

import pytest
from app import auth, config, database
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'avatar_generation.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(config, "GARMENTS_DIR", str(tmp_path / "garments"), raising=True)
    database.init_db()
    client = TestClient(app)
    yield client
    client.close()
    engine.dispose()


def auth_headers(user_id: str):
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def photo_data_url() -> str:
    from PIL import Image

    image = Image.new("RGB", (140, 320), (236, 240, 245))
    pixels = image.load()
    # Skin-toned head, dark hair and a coloured torso/legs silhouette.
    for y in range(20, 80):
        for x in range(52, 88):
            pixels[x, y] = (221, 172, 138)
    for y in range(18, 40):
        for x in range(50, 90):
            pixels[x, y] = (48, 36, 30)
    for y in range(80, 190):
        for x in range(38, 102):
            pixels[x, y] = (54, 92, 160)
    for y in range(190, 285):
        for x in range(48, 92):
            pixels[x, y] = (64, 64, 78)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def test_avatar_generation_requires_authentication(isolated_client):
    assert isolated_client.post("/api/avatar/generate", json={}).status_code == 401


def test_generated_avatar_spec_is_persisted_and_user_scoped(isolated_client):
    headers = auth_headers("avatar-gen-u1")
    res = isolated_client.post(
        "/api/avatar/generate",
        headers=headers,
        json={"full_body_image": photo_data_url()},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    spec = body["model_spec"]
    assert body["generation_status"] == "ready"
    assert spec["schema"] == "orvyne.avatar/1"
    assert spec["method"] in {"photo-derived-parametric-v1", "deterministic-fallback"}
    assert spec["body"]["height_m"] > 1.5
    for key in ("skin", "hair", "top", "bottom", "accent"):
        assert spec["palette"][key].startswith("#") and len(spec["palette"][key]) == 7
    assert isinstance(spec["limitations"], list) and spec["limitations"]

    got = isolated_client.get("/api/avatar/model", headers=headers)
    assert got.status_code == 200
    assert got.json()["model_spec"]["fingerprint"] == spec["fingerprint"]

    identity = isolated_client.get("/api/identity/avatar", headers=headers).json()
    assert identity["generation_status"] == "ready"
    assert identity["model_spec"]["fingerprint"] == spec["fingerprint"]

    other = isolated_client.get("/api/avatar/model", headers=auth_headers("avatar-gen-u2"))
    assert other.status_code == 200
    assert other.json()["model_spec"] is None
    assert other.json()["generation_status"] == "none"


def test_identity_put_generates_a_spec_automatically(isolated_client):
    headers = auth_headers("avatar-gen-u3")
    res = isolated_client.put(
        "/api/identity/avatar",
        headers=headers,
        json={
            "display_name": "Ada", "avatar_type": "human",
            "primary_color": "#6c5ce7", "secondary_color": "#a29bfe",
            "full_body_image": photo_data_url(),
        },
    )
    assert res.status_code == 200, res.text
    assert res.json()["generation_status"] == "ready"
    assert res.json()["model_spec"]["schema"] == "orvyne.avatar/1"


def test_avatar_generation_rejects_missing_photo(isolated_client):
    res = isolated_client.post("/api/avatar/generate", headers=auth_headers("avatar-gen-u4"), json={})
    assert res.status_code == 422


def test_starter_home_is_deterministic_and_persistent(isolated_client):
    headers = auth_headers("home-assign-u1")
    first = isolated_client.get("/api/home/starter", headers=headers)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["ready_for_3d"] is True
    assert body["source"] == "starter-fallback"
    geometry = body["geometry"]
    assert geometry["units"] == "m"
    assert len(geometry["floors"][0]["rooms"]) >= 3
    assert any(w["exterior"] for w in geometry["floors"][0]["walls"])
    assert body["assignment"]["address"].endswith("Orvyne Lane")
    assert 0 <= body["assignment"]["lot_index"] < body["assignment"]["lot_count"]

    second = isolated_client.get("/api/home/starter", headers=headers).json()
    assert second["assignment"] == body["assignment"]
    assert second["geometry"] == geometry

    other = isolated_client.get("/api/home/starter", headers=auth_headers("home-assign-u2")).json()
    assert other["assignment"]["address"].endswith("Orvyne Lane")
    # Both accounts must still resolve to their own row (not a shared global house).
    assert other["geometry"]["source"] == "starter-fallback"


def test_glb_avatar_url_is_validated_stored_and_removable(isolated_client):
    headers = auth_headers("avatar-glb-u1")
    ok = isolated_client.put("/api/avatar/glb", headers=headers, json={"glb_url": "https://cdn.example/me.glb"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["has_glb"] is True
    assert ok.json()["model_spec"]["glb_url"] == "https://cdn.example/me.glb"
    assert ok.json()["model_spec"]["schema"] == "orvyne.avatar/1"
    got = isolated_client.get("/api/avatar/model", headers=headers).json()
    assert got["model_spec"]["glb_url"] == "https://cdn.example/me.glb"
    other = isolated_client.get("/api/avatar/model", headers=auth_headers("avatar-glb-u2")).json()
    assert other["model_spec"] is None

    removed = isolated_client.put("/api/avatar/glb", headers=headers, json={"glb_url": None})
    assert removed.status_code == 200
    assert "glb_url" not in removed.json()["model_spec"]


@pytest.mark.parametrize("bad", ["http://insecure.example/a.glb", "javascript:alert(1)", "https://x.example/../../a.glb", "//evil.example/a.glb", "file:///etc/passwd", "https://x.example/a b.glb"])
def test_glb_avatar_url_rejects_unsafe_values(isolated_client, bad):
    res = isolated_client.put("/api/avatar/glb", headers=auth_headers("avatar-glb-u3"), json={"glb_url": bad})
    assert res.status_code == 422


def test_glb_avatar_requires_authentication(isolated_client):
    assert isolated_client.put("/api/avatar/glb", json={"glb_url": "https://cdn.example/me.glb"}).status_code == 401


def test_photo_regeneration_keeps_an_uploaded_glb(isolated_client):
    headers = auth_headers("avatar-glb-u4")
    isolated_client.put("/api/avatar/glb", headers=headers, json={"glb_url": "https://cdn.example/keep.glb"})
    res = isolated_client.post("/api/avatar/generate", headers=headers, json={"full_body_image": photo_data_url()})
    assert res.status_code == 200, res.text
    assert res.json()["model_spec"]["glb_url"] == "https://cdn.example/keep.glb"


def _manual_avatar_spec(**overrides):
    spec = {
        "schema": "orvyne.avatar/1",
        "method": "manual-parametric-v1",
        "model_format": "parametric-v1",
        "body": {"height_m": 1.9, "build": 1.1, "shoulder_width": 1.05, "head_scale": 1.0, "leg_length": 1.0},
        "palette": {"skin": "#8d5524", "hair": "#191414", "top": "#6c5ce7", "bottom": "#23283a", "accent": "#a29bfe"},
        "hair": {"style": "long", "color": "#191414"},
        "outfit": {"top": "#6c5ce7", "bottom": "#23283a"},
        "limitations": [],
    }
    spec.update(overrides)
    return spec


def test_manual_avatar_model_is_canonicalized_persisted_and_user_scoped(isolated_client):
    headers = auth_headers("avatar-manual-u1")
    isolated_client.put("/api/avatar/glb", headers=headers, json={"glb_url": "https://cdn.example/manual.glb"})

    payload = _manual_avatar_spec(fingerprint="client-supplied", glb_url="http://insecure.example/evil.glb")
    payload["body"]["height_m"] = 3.5
    payload["body"]["build"] = 0.1
    payload["palette"]["skin"] = "not-a-colour"
    payload["hair"]["style"] = "mohawk"
    res = isolated_client.put("/api/avatar/model", headers=headers, json={"model_spec": payload})
    assert res.status_code == 200, res.text
    spec = res.json()["model_spec"]
    assert spec["body"]["height_m"] == 2.1
    assert spec["body"]["build"] == 0.8
    assert spec["palette"]["skin"].startswith("#") and len(spec["palette"]["skin"]) == 7
    assert spec["hair"]["style"] == "medium"
    assert spec["fingerprint"] != "client-supplied" and len(spec["fingerprint"]) == 24
    # A manual edit must not replace or drop the separately validated GLB body.
    assert spec["glb_url"] == "https://cdn.example/manual.glb"

    got = isolated_client.get("/api/avatar/model", headers=headers).json()
    assert got["model_spec"]["fingerprint"] == spec["fingerprint"]
    assert got["model_spec"]["body"]["height_m"] == 2.1
    identity = isolated_client.get("/api/identity/avatar", headers=headers).json()
    assert identity["model_spec"]["fingerprint"] == spec["fingerprint"]

    other = isolated_client.get("/api/avatar/model", headers=auth_headers("avatar-manual-u2")).json()
    assert other["model_spec"] is None


def test_manual_avatar_model_preserves_generated_provenance(isolated_client):
    headers = auth_headers("avatar-manual-u3")
    generated = isolated_client.post(
        "/api/avatar/generate", headers=headers, json={"full_body_image": photo_data_url()},
    )
    assert generated.status_code == 200, generated.text
    original = generated.json()["model_spec"]

    payload = _manual_avatar_spec(method="manual-parametric-v1")
    payload["body"]["height_m"] = 1.62
    res = isolated_client.put("/api/avatar/model", headers=headers, json={"model_spec": payload})
    assert res.status_code == 200, res.text
    spec = res.json()["model_spec"]
    assert spec["method"] == original["method"]
    assert spec["generated_from"] == "photograph"
    assert spec["source"] == original["source"]
    assert spec["body"]["height_m"] == 1.62
    assert spec["fingerprint"] != original["fingerprint"]


def test_manual_avatar_face_is_canonicalized_and_persisted(isolated_client):
    headers = auth_headers("avatar-face-u1")
    payload = _manual_avatar_spec()
    payload["face"] = {
        "brow": "arched", "nose_scale": 1.22, "mouth": "full",
        "eye_color": "#2E4A6B", "blush": True,
    }
    res = isolated_client.put("/api/avatar/model", headers=headers, json={"model_spec": payload})
    assert res.status_code == 200, res.text
    face = res.json()["model_spec"]["face"]
    assert face == {
        "brow": "arched", "nose_scale": 1.22, "mouth": "full",
        "eye_color": "#2e4a6b", "blush": True,
    }
    got = isolated_client.get("/api/identity/avatar", headers=headers).json()
    assert got["model_spec"]["face"] == face

    # Optional cheek/jaw details persist when supplied and survive later saves.
    payload_adv = _manual_avatar_spec()
    payload_adv["face"] = {
        **payload["face"], "cheek_color": "#D98F8F", "jaw_definition": True, "jaw_color": "#B9A27E",
    }
    res_adv = isolated_client.put("/api/avatar/model", headers=headers, json={"model_spec": payload_adv})
    assert res_adv.status_code == 200, res_adv.text
    face_adv = res_adv.json()["model_spec"]["face"]
    assert face_adv["cheek_color"] == "#d98f8f"
    assert face_adv["jaw_definition"] is True
    assert face_adv["jaw_color"] == "#b9a27e"
    payload_keep = _manual_avatar_spec()
    payload_keep["face"] = {"brow": "strong", "eye_color": "#2e4a6b"}
    res_keep = isolated_client.put("/api/avatar/model", headers=headers, json={"model_spec": payload_keep})
    assert res_keep.status_code == 200, res_keep.text
    face_keep = res_keep.json()["model_spec"]["face"]
    assert face_keep["brow"] == "strong"
    assert face_keep["cheek_color"] == "#d98f8f"
    assert face_keep["jaw_definition"] is True
    assert face_keep["jaw_color"] == "#b9a27e"

    # Out-of-range / bogus face values are clamped to the canonical bands.
    payload2 = _manual_avatar_spec()
    payload2["face"] = {"brow": "worried", "nose_scale": 9, "mouth": "grin", "eye_color": "blue", "blush": "yes"}
    res2 = isolated_client.put("/api/avatar/model", headers=headers, json={"model_spec": payload2})
    assert res2.status_code == 200, res2.text
    face2 = res2.json()["model_spec"]["face"]
    assert face2["brow"] in {"soft", "strong", "arched"}
    assert face2["nose_scale"] == 1.3
    assert face2["mouth"] in {"soft", "full", "wide"}
    assert face2["eye_color"].startswith("#") and len(face2["eye_color"]) == 7
    assert face2["blush"] is False

    # A spec saved without any face section gains the canonical defaults.
    headers3 = auth_headers("avatar-face-u3")
    res3 = isolated_client.put(
        "/api/avatar/model", headers=headers3, json={"model_spec": _manual_avatar_spec()},
    )
    assert res3.status_code == 200, res3.text
    assert res3.json()["model_spec"]["face"] == {
        "brow": "soft", "nose_scale": 1.0, "mouth": "soft",
        "eye_color": "#33241a", "blush": False,
    }


def test_manual_avatar_model_rejects_invalid_specs(isolated_client):
    headers = auth_headers("avatar-manual-u4")
    assert isolated_client.put(
        "/api/avatar/model", headers=headers,
        json={"model_spec": {"schema": "orvyne.avatar/2", "palette": {}, "body": {}, "hair": {}, "outfit": {}}},
    ).status_code == 422
    assert isolated_client.put(
        "/api/avatar/model", headers=headers,
        json={"model_spec": {"schema": "orvyne.avatar/1", "palette": {}}},
    ).status_code == 422
    assert isolated_client.put("/api/avatar/model", json={"model_spec": _manual_avatar_spec()}).status_code == 401
