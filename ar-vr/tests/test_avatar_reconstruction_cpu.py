"""Photo-replica avatar reconstruction: CPU provider, privacy, consent, versions, deletion."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path

import numpy as np
import pytest
import sqlalchemy
from app import auth, config, database
from app.avatar import cpu_provider as avatar_cpu_provider
from app.avatar import reconstruction as avatar_reconstruction
from app.avatar import store as avatar_store
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from PIL import Image, ImageFilter
from sqlalchemy.orm import sessionmaker

FIXTURE = Path(__file__).resolve().parents[1] / "frontend" / "tests" / "e2e" / "fixtures" / "fullbody.png"


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'avatar-cpu.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(config, "AVATAR_ASSETS_DIR", str(tmp_path / "avatar_assets"), raising=True)
    monkeypatch.delenv("AVATAR_RECONSTRUCTION_PROVIDER", raising=False)
    database.init_db()
    client = TestClient(app)
    yield client
    client.close()
    engine.dispose()


def headers(user_id: str = "avatar-user") -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def data_url(image: Image.Image, mime: str = "image/png", **save_kwargs) -> str:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG" if mime == "image/png" else "JPEG", **save_kwargs)
    return f"data:{mime};base64,{base64.b64encode(buffer.getvalue()).decode()}"


def fixture_rgb() -> np.ndarray:
    with Image.open(FIXTURE) as img:
        return np.array(img.convert("RGB"))


def fixture_url() -> str:
    return "data:image/png;base64," + base64.b64encode(FIXTURE.read_bytes()).decode()


def reconstruct(client, user_id: str = "avatar-user", **overrides):
    payload = {"full_body_image": fixture_url(), "consent": True}
    payload.update(overrides)
    return client.post("/api/avatar/reconstruct", headers=headers(user_id), json=payload)


def test_same_photo_reconstructs_to_identical_avatar():
    provider = avatar_cpu_provider.CPUReconstructionProvider()
    prepared = avatar_reconstruction.preprocess(fixture_url())
    first = provider.reconstruct(prepared)
    second = provider.reconstruct(prepared)
    assert first.metadata["spec"]["fingerprint"] == second.metadata["spec"]["fingerprint"]
    assert first.metadata["spec"]["reconstruction"]["asset_sha256"] == second.metadata["spec"]["reconstruction"]["asset_sha256"]
    assert first.vertices == second.vertices


# ── quality gate ───────────────────────────────────────────────────────

def test_quality_gate_rejects_unusable_photos():
    rgb = fixture_rgb()
    with pytest.raises(avatar_cpu_provider.CPUProviderError) as tiny:
        avatar_cpu_provider.quality_gate(np.array(Image.fromarray(rgb).resize((200, 400))))
    assert tiny.value.status_code == 422 and "too small" in tiny.value.detail

    rng = np.random.default_rng(7)
    blank = np.clip(np.full(rgb.shape, 226.0) + rng.normal(0, 7.0, rgb.shape), 0, 255).astype(np.uint8)
    with pytest.raises(avatar_cpu_provider.CPUProviderError) as nobody:
        avatar_cpu_provider.quality_gate(blank)
    assert "No person" in nobody.value.detail or "No clear person" in nobody.value.detail

    blurred = np.array(Image.fromarray(rgb).filter(ImageFilter.GaussianBlur(7)))
    with pytest.raises(avatar_cpu_provider.CPUProviderError) as blurry:
        avatar_cpu_provider.quality_gate(blurred)
    assert "blurry" in blurry.value.detail.lower()

    cropped_feet = rgb[:880]
    with pytest.raises(avatar_cpu_provider.CPUProviderError) as feet:
        avatar_cpu_provider.quality_gate(cropped_feet)
    assert "feet are cropped" in feet.value.detail.lower()

    cropped_head = rgb[120:]
    with pytest.raises(avatar_cpu_provider.CPUProviderError) as head:
        avatar_cpu_provider.quality_gate(cropped_head)
    assert "head is cropped" in head.value.detail.lower()

    # two people side by side in one portrait photo with a clear gap
    wide = np.full((rgb.shape[0], rgb.shape[1], 3), 226, dtype=np.uint8)
    scaled = np.array(Image.fromarray(rgb).resize((230, 490)))
    wide[250:740, 5:235] = scaled
    wide[250:740, 245:475] = scaled
    with pytest.raises(avatar_cpu_provider.CPUProviderError) as two:
        avatar_cpu_provider.quality_gate(wide)
    assert "More than one person" in two.value.detail

    landscape = np.array(Image.fromarray(rgb).resize((900, 700)))
    with pytest.raises(avatar_cpu_provider.CPUProviderError) as portrait:
        avatar_cpu_provider.quality_gate(landscape)
    assert "portrait" in portrait.value.detail.lower()


def test_reconstruct_rejects_bad_requests_and_keeps_previous_avatar(isolated_client):
    h = headers()
    assert isolated_client.post("/api/avatar/reconstruct", headers=h, json={"full_body_image": fixture_url(), "consent": False}).status_code == 422
    assert isolated_client.post("/api/avatar/reconstruct", headers=h, json={"consent": True}).status_code == 422
    bad = isolated_client.post(
        "/api/avatar/reconstruct", headers=h,
        json={"full_body_image": "data:image/png;base64,bm90IGFuIGltYWdl", "consent": True},
    )
    assert bad.status_code == 422

    blurry_url = data_url(Image.fromarray(fixture_rgb()).filter(ImageFilter.GaussianBlur(7)))
    rejected = isolated_client.post("/api/avatar/reconstruct", headers=h, json={"full_body_image": blurry_url, "consent": True})
    assert rejected.status_code == 422
    assert "blurry" in rejected.json()["detail"].lower()
    db = database.get_db_session()
    try:
        assert db.query(database.AvatarProfiles).filter_by(user_id="avatar-user").count() == 0
    finally:
        db.close()


def test_exif_is_stripped_before_reconstruction():
    rgb = fixture_rgb()
    exif = Image.Exif()
    exif[0x0112] = 6
    exif[0x010F] = "SecretCam"
    url = data_url(Image.fromarray(rgb), mime="image/jpeg", quality=95, exif=exif)
    prepared = avatar_reconstruction.preprocess(url)
    with Image.open(io.BytesIO(prepared.png_bytes)) as restored:
        assert restored.format == "PNG"
        assert not restored.getexif()


# ── null provider compatibility / readiness ────────────────────────────

def test_default_env_still_has_no_provider_but_cpu_is_registered(isolated_client):
    response = isolated_client.post(
        "/api/ai/avatar-reconstruction", headers=headers("ai-user"),
        json={"image": data_url(Image.new("RGB", (64, 64), (120, 30, 200))), "consent": True},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["available"] is False and body["avatar_created"] is False
    assert body["status"] != "READY"

    status = isolated_client.get("/api/avatar/readiness").json()
    assert status["provider"] == "cpu"
    assert status["provider_available"] is True
    assert status["status"] != "READY"  # fresh-process status stays unverified
    assert status["gpu_provider"]["status"] == "BLOCKED"


def test_cpu_provider_failure_keeps_previous_avatar(isolated_client, monkeypatch):
    first = reconstruct(isolated_client)
    assert first.status_code == 200, first.text
    previous_spec = first.json()["model_spec"]

    def boom(self, image, *, subject_hint=""):
        raise avatar_cpu_provider.CPUProviderError(422, "simulated provider failure")

    monkeypatch.setattr(avatar_cpu_provider.CPUReconstructionProvider, "reconstruct", boom)
    failed = reconstruct(isolated_client)
    assert failed.status_code == 422
    after = isolated_client.get("/api/avatar/model", headers=headers()).json()
    assert after["generation_status"] == "ready"
    assert after["model_spec"]["glb_url"] == previous_spec["glb_url"]


# ── full CPU reconstruction ────────────────────────────────────────────

def test_cpu_reconstruction_creates_valid_rigged_glb_and_profile(isolated_client):
    response = reconstruct(isolated_client)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["available"] is True
    assert body["status"] == "READY"
    assert body["avatar_created"] is not False
    assert body["avatar_saved"] is True
    assert body["provider"] == "cpu"
    assert body["validation"]["vertex_count"] > 100
    assert body["validation"]["face_count"] > 100
    assert set(body["asset_validation"]["joints"]) >= {"hips", "spine", "head", "leftarm", "rightarm", "leftupleg", "rightupleg"}
    assert body["glb_url"].startswith("/api/avatar/assets/") and body["glb_url"].endswith(".glb")
    fidelity = body["fidelity"]
    assert fidelity["passed"] is True, fidelity
    assert fidelity["silhouette_iou"] >= fidelity["thresholds"]["silhouette_iou_min"]
    assert fidelity["landmark_reprojection_error"] <= fidelity["thresholds"]["landmark_reprojection_error_max"]
    assert fidelity["proportion_error"] <= fidelity["thresholds"]["proportion_error_max"]
    assert fidelity["color_delta_e"]["outfit_max"] <= fidelity["thresholds"]["outfit_delta_e_max"]
    assert fidelity["face_likeness"]["status"] == "NOT TESTED"
    assert "back" in body["estimated_regions"]
    spec = body["model_spec"]
    assert spec["model_format"] == "reconstruction-glb-v1"
    assert spec["reconstruction"]["provider"] == "cpu"
    assert spec["reconstruction"]["raw_photo_retained"] is False
    assert spec["glb_url"] == body["glb_url"]

    profile = isolated_client.get("/api/identity/avatar", headers=headers()).json()
    assert profile["saved"] is True
    assert profile["generation_status"] == "ready"
    assert profile["model_format"] == "reconstruction-glb-v1"
    assert profile["full_body_image"] is None
    assert profile["has_full_body_image"] is False
    assert profile["model_spec"]["glb_url"] == body["glb_url"]
    assert profile["raw_photo_retained"] is False
    assert profile["consent"]["consented"] is True

    asset_id = body["asset_id"]
    public = isolated_client.get(f"/api/avatar/assets/{asset_id}.glb")  # no auth: render-only asset
    assert public.status_code == 200
    assert public.headers["content-type"] == "model/gltf-binary"
    assert public.content.startswith(b"glTF")
    assert public.content == isolated_client.get(f"/api/avatar/assets/{asset_id}.glb").content
    assert isolated_client.get("/api/avatar/photo", headers=headers()).status_code == 404  # raw deleted by default
    assert not (Path(config.AVATAR_ASSETS_DIR) / "private").exists() or not any((Path(config.AVATAR_ASSETS_DIR) / "private").rglob("raw.png"))

    versions = isolated_client.get("/api/avatar/versions", headers=headers()).json()
    assert len(versions["versions"]) == 1 and versions["versions"][0]["active"] is True


def test_raw_photo_opt_in_download_and_delete(isolated_client):
    response = reconstruct(isolated_client, keep_raw_photo=True)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["model_spec"]["reconstruction"]["raw_photo_retained"] is True
    photo = isolated_client.get("/api/avatar/photo", headers=headers())
    assert photo.status_code == 200
    assert photo.content.startswith(b"\x89PNG")
    assert photo.headers["cache-control"] == "no-store"
    assert isolated_client.get("/api/avatar/photo", headers=headers("other-user")).status_code == 404
    assert isolated_client.get("/api/avatar/photo").status_code == 401

    deleted = isolated_client.delete("/api/avatar/photo", headers=headers())
    assert deleted.status_code == 200 and deleted.json()["deleted"] is True
    assert isolated_client.get("/api/avatar/photo", headers=headers()).status_code == 404
    consent = isolated_client.get("/api/avatar/consent", headers=headers()).json()
    assert consent["keep_raw_photo"] is False


def test_fine_tune_preserves_photo_base_and_reset_restores_it(isolated_client):
    body = reconstruct(isolated_client).json()
    original = body["model_spec"]
    edited = json.loads(json.dumps(original))
    edited["palette"]["top"] = "#112233"
    edited["body"]["height_m"] = 1.8
    edited["hair"]["style"] = "long"
    edited["adjustments"] = {"height": 0.3}
    adjusted = isolated_client.put("/api/avatar/adjust", headers=headers(), json={"model_spec": edited})
    assert adjusted.status_code == 200, adjusted.text
    spec = adjusted.json()["model_spec"]
    assert spec["palette"]["top"] == "#112233"
    assert spec["body"]["height_m"] == 1.8
    assert spec["hair"]["style"] == "long"
    assert spec["glb_url"] == original["glb_url"]
    assert spec["reconstruction"]["asset_id"] == original["reconstruction"]["asset_id"]
    assert spec["fidelity"]["silhouette_iou"] == original["fidelity"]["silhouette_iou"]
    assert spec["estimated_regions"] == original["estimated_regions"]
    assert spec["fingerprint"] != original["fingerprint"]

    reset = isolated_client.post("/api/avatar/reset", headers=headers())
    assert reset.status_code == 200, reset.text
    restored = reset.json()["model_spec"]
    assert restored["palette"]["top"] == original["palette"]["top"]
    assert restored["glb_url"] == original["glb_url"]
    assert restored["fingerprint"] == original["fingerprint"]

    missing = isolated_client.get("/api/avatar/model", headers=headers("no-avatar-user")).json()
    assert missing["saved"] is False


def test_versions_rollback_and_retention(isolated_client):
    first = reconstruct(isolated_client).json()
    json.loads(json.dumps(first["model_spec"]))
    # second reconstruction uses a differently-coloured photo so the spec fingerprint changes
    rgb = fixture_rgb()
    tint = rgb.copy()
    tint[..., 0] = np.clip(tint[..., 0].astype(np.int16) + 35, 0, 255).astype(np.uint8)
    tint[..., 2] = np.clip(tint[..., 2].astype(np.int16) - 15, 0, 255).astype(np.uint8)
    second = reconstruct(isolated_client, full_body_image=data_url(Image.fromarray(tint))).json()
    assert second["version"] == 2
    assert second["model_spec"]["fingerprint"] != first["model_spec"]["fingerprint"]
    versions = isolated_client.get("/api/avatar/versions", headers=headers()).json()
    assert [v["version"] for v in versions["versions"]] == [2, 1]

    rolled = isolated_client.post("/api/avatar/versions/1/rollback", headers=headers())
    assert rolled.status_code == 200, rolled.text
    restored = rolled.json()["spec"]
    assert restored["glb_url"] == first["glb_url"]
    assert restored["palette"]["top"] == first["model_spec"]["palette"]["top"]
    profile = isolated_client.get("/api/avatar/model", headers=headers()).json()
    assert profile["model_spec"]["glb_url"] == first["glb_url"]
    versions = isolated_client.get("/api/avatar/versions", headers=headers()).json()["versions"]
    assert next(v for v in versions if v["version"] == 1)["active"] is True
    assert isolated_client.post("/api/avatar/versions/99/rollback", headers=headers()).status_code == 404


def test_per_user_isolation_and_hard_delete(isolated_client):
    a = reconstruct(isolated_client, user_id="user-a").json()
    asset_a = a["asset_id"]
    a_glb = a["glb_url"]

    hb = headers("user-b")
    profile_b = isolated_client.get("/api/identity/avatar", headers=hb).json()
    assert profile_b["saved"] is False
    assert isolated_client.get("/api/avatar/versions", headers=hb).json()["versions"] == []
    assert isolated_client.post("/api/avatar/reset", headers=hb).status_code == 404
    assert isolated_client.delete("/api/avatar/photo", headers=hb).json()["deleted"] is False

    deleted_b = isolated_client.delete("/api/avatar", headers=hb)
    assert deleted_b.status_code == 200
    assert isolated_client.get(f"/api/avatar/assets/{asset_a}.glb").status_code == 200
    profile_a = isolated_client.get("/api/identity/avatar", headers=headers("user-a")).json()
    assert profile_a["saved"] is True and profile_a["model_spec"]["glb_url"] == a_glb

    deleted_a = isolated_client.delete("/api/avatar", headers=headers("user-a"))
    assert deleted_a.status_code == 200 and deleted_a.json()["deleted"] is True
    assert isolated_client.get(a_glb).status_code == 404
    profile_a = isolated_client.get("/api/identity/avatar", headers=headers("user-a")).json()
    assert profile_a["saved"] is True  # profile row reset, avatar data gone
    assert profile_a["generation_status"] == "none"
    assert profile_a["model_spec"] is None
    assert isolated_client.get("/api/avatar/versions", headers=headers("user-a")).json()["versions"] == []
    assert isolated_client.get("/api/avatar/consent", headers=headers("user-a")).json()["consented"] is False


def test_public_asset_ids_are_strictly_validated(isolated_client):
    for bad in ["not-an-id", "0" * 31, "0" * 33, "..%2F..", "ABCDEF0123456789ABCDEF0123456789"]:
        assert isolated_client.get(f"/api/avatar/assets/{bad}.glb").status_code == 404
    assert avatar_store.valid_asset_id("a" * 32) is True


def test_validate_glb_asset_rejects_broken_assets():
    with pytest.raises(avatar_reconstruction.ReconstructionError):
        avatar_reconstruction.validate_glb_asset(b"not a glb")
    with pytest.raises(avatar_reconstruction.ReconstructionError):
        avatar_reconstruction.validate_glb_asset(b"glTF" + b"\x00" * 40)
