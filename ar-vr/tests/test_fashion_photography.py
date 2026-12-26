"""Fashion photography: consent, capture, editing, editorial publishing, API."""

from __future__ import annotations

import pytest
from app import auth, config, database
from app.fashion import photography
from app.fashion.common import FashionSystemError
from app.main import app
from auth_support import ensure_account
from fashion_support import make_account, make_item
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path}/photo.db", future=True,
        connect_args={"check_same_thread": False},
    )
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(config, "GARMENTS_DIR", str(tmp_path / "garments"), raising=True)
    monkeypatch.setattr(config, "CAPTURES_DIR", str(tmp_path / "captures"), raising=True)
    database.init_db()
    test_client = TestClient(app)
    yield test_client
    test_client.close()
    engine.dispose()


def _headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


# ── Service ───────────────────────────────────────────────────────────


def test_photo_session_consent_capture_and_publish(db_session):
    db = db_session
    make_account(db, "model")

    with pytest.raises(FashionSystemError):
        photography.open_photo_session(db, "photographer", model_id="ghost")

    session = photography.open_photo_session(
        db, "photographer", model_id="model",
        setup={"lighting": "neon", "lens": "50mm", "background": "street"},
    )
    session_id = session["session_id"]
    assert session["consent"] is False
    assert session["status"] == "awaiting_consent"
    assert session["setup"]["lighting"] == "neon"

    with pytest.raises(FashionSystemError):
        photography.open_photo_session(db, "photographer", setup={"lighting": "laser"})

    with pytest.raises(FashionSystemError) as exc:
        photography.get_photo_session(db, "stranger", session_id)
    assert exc.value.status_code == 403

    with pytest.raises(FashionSystemError):
        photography.set_photo_consent(db, "photographer", session_id)

    with pytest.raises(FashionSystemError) as exc:
        photography.capture_photos(db, "photographer", session_id)
    assert exc.value.status_code == 409

    consent = photography.set_photo_consent(db, "model", session_id, True)
    assert consent["consent"] is True
    assert consent["status"] == "ready"

    with pytest.raises(FashionSystemError):
        photography.capture_photos(db, "model", session_id)

    with pytest.raises(FashionSystemError):
        photography.capture_photos(db, "photographer", session_id, poses=["moonwalk"])

    captured = photography.capture_photos(
        db, "photographer", session_id,
        poses=["walk", "editorial"], expression="fierce",
        look=[make_item("coat", "outerwear")],
    )
    assert len(captured["taken"]) == 2
    shot = captured["taken"][0]
    assert shot["owner_id"] == "photographer"
    assert shot["model_id"] == "model"
    assert shot["composition"]["framing"]

    with pytest.raises(FashionSystemError):
        photography.edit_photo(db, "model", session_id, shot["shot_id"], {"filter": "mono"})
    edited = photography.edit_photo(
        db, "photographer", session_id, shot["shot_id"],
        {"filter": "mono", "crop": "portrait", "caption": "Night walk"},
    )
    assert edited["shot"]["edits"] == {"filter": "mono", "crop": "portrait", "caption": "Night walk"}

    with pytest.raises(FashionSystemError):
        photography.publish_photo_editorial(db, "photographer", session_id, title="")

    published = photography.publish_photo_editorial(
        db, "photographer", session_id, title="Midnight Issue",
    )
    assert published["session"]["status"] == "published"
    assert published["post"]["kind"] == "editorial"
    assert published["session"]["editorial"]["post_id"] == published["post"]["post_id"]

    with pytest.raises(FashionSystemError):
        photography.capture_photos(db, "photographer", session_id)

    summary = photography.shoot_summary(db, "model", session_id)
    assert summary["shots"] == 2
    assert summary["published"] is True
    assert summary["owned_by_photographer"] is True
    assert summary["credits"] == {"photographer": "photographer", "model": "model"}

    assert len(photography.list_photo_sessions(db, "model")) == 1
    assert len(photography.list_photo_sessions(db, "photographer")) == 1
    assert photography.list_photo_sessions(db, "stranger") == []


def test_photo_session_limits_and_consent_withdrawal(db_session):
    db = db_session
    make_account(db, "model")
    session = photography.open_photo_session(db, "shooter", model_id="model")
    session_id = session["session_id"]

    with pytest.raises(FashionSystemError):
        photography.capture_photos(db, "shooter", session_id, poses=["walk"] * 9)

    photography.set_photo_consent(db, "model", session_id, True)
    for _ in range(3):
        photography.capture_photos(db, "shooter", session_id, poses=["walk"] * 8)
    with pytest.raises(FashionSystemError):
        photography.capture_photos(db, "shooter", session_id, poses=["walk"])

    photography.set_photo_consent(db, "model", session_id, False)
    with pytest.raises(FashionSystemError):
        photography.publish_photo_editorial(db, "shooter", session_id, title="No consent")


# ── API ──────────────────────────────────────────────────────────────


def test_photography_routes(client: TestClient):
    headers = _headers("shooter")
    model_headers = _headers("model")

    opened = client.post(
        "/api/fashion/photos",
        json={"model_id": "model", "setup": {"lighting": "golden_hour"}},
        headers=headers,
    )
    assert opened.status_code == 200, opened.text
    session_id = opened.json()["session"]["session_id"]

    assert client.get("/api/fashion/photos", headers=headers).json()["sessions"]

    consented = client.post(
        f"/api/fashion/photos/{session_id}/consent", json={"consent": True}, headers=model_headers,
    )
    assert consented.status_code == 200, consented.text
    assert consented.json()["session"]["consent"] is True

    captured = client.post(
        f"/api/fashion/photos/{session_id}/capture",
        json={"poses": ["walk"], "expression": "serene", "look": [make_item("gown", "dress")]},
        headers=headers,
    )
    assert captured.status_code == 200, captured.text
    shot_id = captured.json()["taken"][0]["shot_id"]

    edited = client.patch(
        f"/api/fashion/photos/{session_id}/shots/{shot_id}",
        json={"filter": "film", "caption": "Golden hour"},
        headers=headers,
    )
    assert edited.status_code == 200, edited.text

    published = client.post(
        f"/api/fashion/photos/{session_id}/publish",
        json={"title": "Golden Hour"}, headers=headers,
    )
    assert published.status_code == 200, published.text
    assert published.json()["post"]["kind"] == "editorial"

    summary = client.get(f"/api/fashion/photos/{session_id}/summary", headers=headers)
    assert summary.status_code == 200
    assert summary.json()["summary"]["shots"] == 1
