from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import auth, database
from app.main import app
from auth_support import ensure_account


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'avatar-outfit.db'}",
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


def auth_headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def test_avatar_outfit_round_trip_is_user_scoped(isolated_client):
    client = isolated_client
    owner = auth_headers("outfit-owner")
    other = auth_headers("outfit-other")
    payload = {
        "items": [
            {
                "slot": "top",
                "source": "wya",
                "item_id": "wya-tee",
                "name": "Blue Tee",
                "category": "Tops",
                "color": "#123456",
                "preview_url": "https://example.test/tee.jpg",
                "asset_url": "/api/wardrobe/3d/wya-tee/model",
                "metadata": {"fidelity": "procedural"},
            },
            {
                "slot": "ring",
                "source": "velaris",
                "item_id": "velaris-ring-1",
                "name": "Diamond Ring",
                "category": "ring",
                "metadata": {"gemstone": "diamond", "metal": "yellow gold"},
            },
        ]
    }

    saved = client.put("/api/identity/outfit", headers=owner, json=payload)
    assert saved.status_code == 200, saved.text
    assert saved.json()["saved"] is True
    assert {item["slot"] for item in saved.json()["items"]} == {"top", "ring"}

    restored = client.get("/api/identity/outfit", headers=owner).json()
    assert restored["saved"] is True
    top = next(item for item in restored["items"] if item["slot"] == "top")
    assert top["source"] == "wya"
    assert top["asset_url"] == "/api/wardrobe/3d/wya-tee/model"
    assert top["metadata"]["fidelity"] == "procedural"

    assert client.get("/api/identity/outfit", headers=other).json() == {"saved": False, "items": []}


def test_avatar_outfit_replace_and_delete_slots(isolated_client):
    client = isolated_client
    headers = auth_headers("outfit-replace")
    assert client.put(
        "/api/identity/outfit",
        headers=headers,
        json={"items": [{"slot": "top", "source": "wya", "item_id": "tee-1"}, {"slot": "shoes", "item_id": "shoe-1"}]},
    ).status_code == 200

    replaced = client.put(
        "/api/identity/outfit",
        headers=headers,
        json={"items": [{"slot": "top", "source": "crafted", "item_id": "woven-tunic"}]},
    )
    assert replaced.status_code == 200, replaced.text
    assert [item["slot"] for item in replaced.json()["items"]] == ["top"]
    assert replaced.json()["items"][0]["item_id"] == "woven-tunic"

    cleared = client.delete("/api/identity/outfit/top", headers=headers)
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["removed"] is True
    assert client.get("/api/identity/outfit", headers=headers).json() == {"saved": False, "items": []}
    assert client.delete("/api/identity/outfit/bracelet", headers=headers).json()["removed"] is False


def test_complete_look_persists_equipped_outfit(isolated_client):
    client = isolated_client
    headers = auth_headers("outfit-look")
    saved = client.post(
        "/api/integrate/save-look",
        headers=headers,
        json={
            "look_id": "worn-look",
            "name": "Worn look",
            "items": [],
            "outfit": [
                {"slot": "top", "source": "wya", "item_id": "wya-tee", "name": "Blue Tee"},
                {"slot": "ring", "source": "velaris", "item_id": "velaris-ring", "metadata": {"gemstone": "ruby"}},
            ],
        },
    )
    assert saved.status_code == 200, saved.text

    look = client.get("/api/integrate/looks", headers=headers).json()["looks"][0]
    outfit_items = [item for item in look["items"] if item["kind"] == "avatar_outfit"]
    assert {item["slot"] for item in outfit_items} == {"top", "ring"}
    assert next(item for item in outfit_items if item["slot"] == "ring")["metadata"]["gemstone"] == "ruby"


def test_avatar_outfit_rejects_invalid_payloads(isolated_client):
    client = isolated_client
    headers = auth_headers("outfit-invalid")

    duplicate = client.put(
        "/api/identity/outfit",
        headers=headers,
        json={"items": [
            {"slot": "top", "item_id": "one"},
            {"slot": "top", "item_id": "two"},
        ]},
    )
    assert duplicate.status_code == 422

    inline_asset = client.put(
        "/api/identity/outfit",
        headers=headers,
        json={"items": [{"slot": "ring", "item_id": "bad", "asset_url": "data:model/gltf-binary;base64,Z2xURg=="}]},
    )
    assert inline_asset.status_code == 422

    unknown_slot = client.delete("/api/identity/outfit/helmet", headers=headers)
    assert unknown_slot.status_code == 422


def test_garment_model_url_only_when_cached_file_exists(isolated_client, tmp_path, monkeypatch):
    """model_url should be present only when a cached GLB file exists on disk."""
    from fastapi.testclient import TestClient
    from unittest.mock import patch

    client = isolated_client
    owner = auth_headers("outfit-model-test")

    # Create a dummy GLB file in the models directory used by the app.
    models_dir = pathlib.Path("ar-vr/backend/app/config.py").parent / "config.py"
    # We'll monkeypatch config.MODELS_DIR to a temp dir.
    import ar.vr.backend.app.main as main_mod
    import ar.vr.backend.app.config as cfg_mod

    tmp_models = tmp_path / "models"
    tmp_models.mkdir()

    # Patch both the config and the os.path.exists check.
    original_models_dir = cfg_mod.MODELS_DIR
    cfg_mod.MODELS_DIR = str(tmp_models)

    # Ensure the file does NOT exist initially.
    with patch("os.path.exists", return_value=False) as mock_exists:
        # First test: file missing → model_url should be None.
        r = client.get("/api/wardrobe/3d", headers=owner)
        assert r.status_code == 200
        body = r.json()
        # Find the wya-tee item (assuming it is present from earlier test setup).
        # Since we don't have a real DB, we just check the structure.
        # Look for an item with source "wya" and verify model_url is absent.
        wya_items = [it for it in body.get("items", []) if it.get("source") == "wya"]
        assert len(wya_items) > 0, "Expected a WYA garment in the response"
        # The test fixture may not have wya-tee; we simply verify that model_url is None when file missing.
        # The exact item depends on DB population; we assert the key is absent or None.
        for it in wya_items:
            assert it.get("model_url") is None, f"model_url should be None when cached file missing, got {it.get('model_url')}"
    # Now create the dummy file and re‑test.
    dummy_glb = tmp_models / "wya-test.glb"
    dummy_glb.write_bytes(b"fake glb data")
    with patch("os.path.exists", return_value=True) as mock_exists:
        r2 = client.get("/api/wardrobe/3d", headers=owner)
        body2 = r2.json()
        wya_items2 = [it for it in body2.get("items", []) if it.get("source") == "wya"]
        assert len(wya_items2) > 0
        for it in wya_items2:
            # model_url should now be present (a string) when the file exists.
            assert it.get("model_url") is not None, f"model_url should be present when cached file exists, got {it.get('model_url')}"
    # Restore original config.
    cfg_mod.MODELS_DIR = original_models_dir
