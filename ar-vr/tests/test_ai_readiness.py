"""AI readiness, model adapter and avatar reconstruction pipeline tests."""

from __future__ import annotations

import base64
import io
import json

import pytest
import sqlalchemy
from app import auth, database, ml_adapters, model_readiness
from app.avatar import reconstruction as avatar_reconstruction
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

CUBE_VERTICES = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]
CUBE_FACES = [
    (0, 1, 2), (0, 2, 3), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4),
    (2, 3, 7), (2, 7, 6), (1, 2, 6), (1, 6, 5), (0, 3, 7), (0, 7, 4),
]


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'ai-readiness.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    client = TestClient(app)
    yield client
    client.close()
    engine.dispose()


def headers(user_id: str = "ai-user") -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def image_data_url(size=(64, 64), color=(120, 30, 200), exif: bool = False) -> str:
    from PIL import Image
    image = Image.new("RGB", size, color)
    buffer = io.BytesIO()
    if exif:
        metadata = Image.Exif()
        metadata[0x0112] = 3
        image.save(buffer, format="JPEG", exif=metadata)
        mime = "image/jpeg"
    else:
        image.save(buffer, format="PNG")
        mime = "image/png"
    return f"data:{mime};base64,{base64.b64encode(buffer.getvalue()).decode()}"


# ── readiness ─────────────────────────────────────────────────────────

def test_readiness_requires_auth_and_reports_every_capability(isolated_client):
    assert isolated_client.get("/api/ai/readiness").status_code == 401
    report = isolated_client.get("/api/ai/readiness", headers=headers()).json()
    keys = {capability["key"] for capability in report["capabilities"]}
    assert keys == {"velaris_classifiers", "avatar_reconstruction", "luna_ai", "velaris_beauty"}
    for capability in report["capabilities"]:
        assert capability["status"] in model_readiness.STATUSES
        assert capability["inference_verified"] is False
        assert capability["status"] != "READY", "nothing was actually inferred in this environment"
    assert report["environment"]["gpu"]["available"] in (True, False)


def test_readiness_never_exposes_credential_values(isolated_client, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-super-secret-value")
    report = isolated_client.get("/api/ai/readiness", headers=headers()).json()
    serialized = json.dumps(report)
    assert "sk-super-secret-value" not in serialized
    luna = next(capability for capability in report["capabilities"] if capability["key"] == "luna_ai")
    openrouter = next(check for check in luna["checks"] if check["name"] == "OPENROUTER_API_KEY")
    assert openrouter["ok"] is True
    assert openrouter["detail"] == "configured"
    # A configured key does not make the integration ready.
    assert luna["status"] != "READY"


def test_unknown_capability_and_adapter_are_404(isolated_client):
    assert isolated_client.get("/api/ai/readiness/hologram", headers=headers()).status_code == 404
    assert isolated_client.post("/api/ai/adapters/ghost/infer", headers=headers(), json={"payload": {}}).status_code == 404


def test_checks_are_real_probes():
    assert model_readiness.package_check("definitely-not-an-installed-package").ok is False
    assert model_readiness.package_check("json").ok is True
    env = model_readiness.env_check("ORVYNE_READINESS_TEST_SECRET")
    assert env.ok is False and env.detail == "not configured"


# ── adapters ─────────────────────────────────────────────────────────

def test_registry_has_unique_versioned_adapters():
    described = ml_adapters.REGISTRY.describe()
    keys = [adapter["key"] for adapter in described]
    assert len(keys) == len(set(keys))
    assert {"avatar_reconstruction", "velaris_type_classifier"} <= set(keys)
    for adapter in described:
        assert adapter["version"]
        assert adapter["status"] in model_readiness.STATUSES
    with pytest.raises(ValueError):
        ml_adapters.REGISTRY.register(ml_adapters.VelarisImageClassifierAdapter("velaris_type_classifier", "Duplicate"))


def test_unready_adapter_returns_a_typed_failure_not_a_prediction():
    adapter = ml_adapters.REGISTRY.get("velaris_type_classifier")
    assert adapter is not None
    result = adapter.infer({"image": image_data_url()})
    assert result.ok is False
    assert result.output is None
    assert result.status in model_readiness.STATUSES
    assert result.status != "READY"
    assert "not ready" in (result.error or "")


def test_adapter_validates_and_preprocesses_images():
    adapter = ml_adapters.REGISTRY.get("velaris_type_classifier")
    assert adapter is not None
    prepared = adapter.preprocess({"image": image_data_url()})
    assert prepared.width == 300 and prepared.height == 300
    assert prepared.mode == "RGB"
    with pytest.raises(ValueError):
        adapter.validate_input({"image": "data:text/html;base64,aGVsbG8="})
    with pytest.raises(ValueError):
        adapter.validate_input({})
    with pytest.raises(ValueError):
        adapter.validate_input({"image": "not-a-data-url"})


def test_inference_logging_has_no_payload(caplog):
    adapter = ml_adapters.REGISTRY.get("velaris_type_classifier")
    assert adapter is not None
    image = image_data_url()
    with caplog.at_level("INFO", logger="app.ml_adapters"):
        adapter.infer({"image": image})
    messages = [record.getMessage() for record in caplog.records]
    assert any("ml_inference" in message for message in messages)
    assert all("data:image" not in message for message in messages)


# ── avatar reconstruction pipeline ───────────────────────────────────

def test_preprocess_strips_metadata():
    prepared = avatar_reconstruction.preprocess(image_data_url(exif=True))
    from PIL import Image
    with Image.open(io.BytesIO(prepared.png_bytes)) as restored:
        assert restored.format == "PNG"
        assert not restored.getexif()
    assert prepared.summary()["metadata_stripped"] is True


def test_reconstruction_requires_explicit_consent(isolated_client):
    response = isolated_client.post(
        "/api/ai/avatar-reconstruction", headers=headers(),
        json={"image": image_data_url(), "consent": False},
    )
    assert response.status_code == 422
    assert "consent" in response.json()["detail"].lower()


def test_reconstruction_without_a_provider_creates_no_avatar(isolated_client):
    response = isolated_client.post(
        "/api/ai/avatar-reconstruction", headers=headers(),
        json={"image": image_data_url(), "consent": True},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["available"] is False
    assert body["avatar_created"] is False
    assert body["status"] in model_readiness.STATUSES
    assert body["status"] != "READY"
    assert "parametric avatar remains in use" in body["message"]

    db = database.get_db_session()
    try:
        assert db.query(database.AvatarProfiles).filter_by(user_id="ai-user").count() == 0
    finally:
        db.close()


def test_invalid_reconstruction_image_is_rejected(isolated_client):
    response = isolated_client.post(
        "/api/ai/avatar-reconstruction", headers=headers(),
        json={"image": "data:image/png;base64,bm90IGFuIGltYWdl", "consent": True},
    )
    assert response.status_code == 422


def test_mesh_validation_accepts_a_cube_and_rejects_bad_meshes():
    report = avatar_reconstruction.validate_mesh(CUBE_VERTICES, CUBE_FACES)
    assert report["vertex_count"] == 8
    assert report["face_count"] == 12
    for vertices, faces in [
        ([], CUBE_FACES),
        (CUBE_VERTICES, []),
        ([(0, 0, float("nan"))] + CUBE_VERTICES[1:], CUBE_FACES),
        (CUBE_VERTICES, [(0, 1, 999)]),
        (CUBE_VERTICES, [(0, 1)]),
        ("nope", CUBE_FACES),
    ]:
        with pytest.raises(avatar_reconstruction.ReconstructionError):
            avatar_reconstruction.validate_mesh(vertices, faces)


def test_glb_export_produces_a_real_glb():
    glb = avatar_reconstruction.export_glb(CUBE_VERTICES, CUBE_FACES)
    assert glb.startswith(b"glTF")
    assert len(glb) > 100


def test_a_registered_provider_still_needs_to_be_available():
    class UnavailableProvider:
        key = "never-ready"
        version = "1"
        def available(self) -> bool:
            return False
        def reconstruct(self, image, *, subject_hint=""):
            raise AssertionError("must not be called when unavailable")

    avatar_reconstruction.register_provider(UnavailableProvider())
    outcome = avatar_reconstruction.reconstruct("", image_data_url(), consent=True)
    assert outcome["available"] is False
    assert outcome["provider"] == "unavailable"  # not selected without configuration


def test_a_configured_provider_runs_the_full_pipeline(isolated_client, monkeypatch):
    class CubeProvider:
        key = "cube-test"
        version = "1.0"
        def available(self) -> bool:
            return True
        def reconstruct(self, image, *, subject_hint=""):
            return avatar_reconstruction.ReconstructionOutput(
                vertices=list(CUBE_VERTICES), faces=list(CUBE_FACES),
                provider=self.key, provider_version=self.version, metadata={"hint": subject_hint},
            )

    avatar_reconstruction.register_provider(CubeProvider())
    monkeypatch.setenv("AVATAR_RECONSTRUCTION_PROVIDER", "cube-test")
    response = isolated_client.post(
        "/api/ai/avatar-reconstruction", headers=headers(),
        json={"image": image_data_url(), "consent": True},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["available"] is True
    assert body["status"] == "READY"
    assert body["validation"]["vertex_count"] == 8
    assert body["avatar_saved"] is True

    db = database.get_db_session()
    try:
        row = db.query(database.AvatarProfiles).filter_by(user_id="ai-user").one()
        assert row.model_format == "reconstruction-glb-v1"
        assert row.generation_status == "ready"
    finally:
        db.close()


def test_adapter_payloads_are_validated_by_the_api(isolated_client):
    ok = isolated_client.post(
        "/api/ai/adapters/velaris_type_classifier/infer", headers=headers(),
        json={"payload": {"image": image_data_url()}},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["ok"] is False
    assert ok.json()["output"] is None

    bad = isolated_client.post(
        "/api/ai/adapters/velaris_type_classifier/infer", headers=headers(),
        json={"payload": {"image": "nope"}},
    )
    assert bad.status_code == 422
