import json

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
        f"sqlite:///{tmp_path / 'complete-looks.db'}",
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


def test_garment_only_complete_look_round_trip(isolated_client):
    look_id = "phase4-garment-only"
    response = isolated_client.post(
        "/api/integrate/save-look",
        headers=auth_headers("phase4-user-a"),
        json={
            "look_id": look_id,
            "name": "Garment only",
            "garment_type": "outfit",
            "rating": 4,
            "items": [
                {
                    "kind": "wya_garment",
                    "item_id": "wya-tee",
                    "name": "White Tee",
                    "category": "Tops",
                    "image_url": "https://example.test/tee.jpg",
                    "color": "White",
                    "fabric": "cotton",
                }
            ],
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["look_id"] == look_id
    assert response.json()["user_id"] == "phase4-user-a"

    listed = isolated_client.get("/api/integrate/looks", headers=auth_headers("phase4-user-a"))
    assert listed.status_code == 200, listed.text
    looks = listed.json()["looks"]
    assert len(looks) == 1
    assert looks[0]["look_id"] == look_id
    assert looks[0]["name"] == "Garment only"
    assert looks[0]["garment_type"] == "outfit"
    assert looks[0]["rating"] == 4
    assert looks[0]["version"] == 1
    assert looks[0]["items"][0]["item_id"] == "wya-tee"
    assert looks[0]["items"][0]["fabric"] == "cotton"


def test_complete_look_can_be_deleted_without_touching_other_users(isolated_client):
    for look_id, user_id in [
        ("phase4-delete-a", "phase4-user-a"),
        ("phase4-keep-a", "phase4-user-a"),
        ("phase4-keep-b", "phase4-user-b"),
    ]:
        saved = isolated_client.post(
            "/api/integrate/save-look",
            headers=auth_headers(user_id),
            json={"look_id": look_id, "name": look_id, "items": [{"kind": "wya_garment", "item_id": look_id}]},
        )
        assert saved.status_code == 200, saved.text

    deleted = isolated_client.delete(
        "/api/integrate/looks/phase4-delete-a", headers=auth_headers("phase4-user-a")
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json() == {"success": True, "look_id": "phase4-delete-a"}

    looks_a = isolated_client.get("/api/integrate/looks", headers=auth_headers("phase4-user-a")).json()["looks"]
    looks_b = isolated_client.get("/api/integrate/looks", headers=auth_headers("phase4-user-b")).json()["looks"]
    assert [look["look_id"] for look in looks_a] == ["phase4-keep-a"]
    assert [look["look_id"] for look in looks_b] == ["phase4-keep-b"]

    cross_user = isolated_client.delete(
        "/api/integrate/looks/phase4-keep-a", headers=auth_headers("phase4-user-b")
    )
    assert cross_user.status_code == 404


def test_optional_components_round_trip_with_user_isolation(isolated_client):
    payload_a = {
        "look_id": "phase4-full-look",
        "name": "Full look",
        "garment_type": "outfit",
        "rating": 5,
        "items": [
            {"kind": "wya_garment", "item_id": "wya-tee"},
            {"kind": "fabric_scan", "classification": {"fabric": "cotton", "pattern": "solid"}},
            {"kind": "tryon_preview", "url": "https://tryon.test/preview.png", "avatar": "feminine"},
            {
                "kind": "velaris_design",
                "design_id": "velaris-ring",
                "jewelry_type": "ring",
                "gemstone": "diamond",
                "metal": "yellow gold",
                "carat": 1.0,
                "shape": "round",
                "metadata": {"generation": {"style": "minimal"}},
            },
        ],
    }
    payload_b = {
        "look_id": "phase4-other-look",
        "name": "Other user",
        "items": [{"kind": "wya_garment", "item_id": "wya-other"}],
    }

    saved_a = isolated_client.post("/api/integrate/save-look", headers=auth_headers("phase4-user-a"), json=payload_a)
    saved_b = isolated_client.post("/api/integrate/save-look", headers=auth_headers("phase4-user-b"), json=payload_b)
    assert saved_a.status_code == 200, saved_a.text
    assert saved_b.status_code == 200, saved_b.text

    looks_a = isolated_client.get("/api/integrate/looks", headers=auth_headers("phase4-user-a")).json()["looks"]
    looks_b = isolated_client.get("/api/integrate/looks", headers=auth_headers("phase4-user-b")).json()["looks"]
    assert [look["look_id"] for look in looks_a] == ["phase4-full-look"]
    assert [look["look_id"] for look in looks_b] == ["phase4-other-look"]

    items_a = looks_a[0]["items"]
    assert [item["kind"] for item in items_a] == [
        "wya_garment", "fabric_scan", "tryon_preview", "velaris_design",
    ]
    assert items_a[1]["classification"] == {"fabric": "cotton", "pattern": "solid"}
    assert items_a[2]["url"] == "https://tryon.test/preview.png"
    assert items_a[3]["metadata"] == {"generation": {"style": "minimal"}}
    assert "data:model/" not in json.dumps(looks_a)


def test_raw_glb_data_uri_is_rejected_nested_and_not_persisted(isolated_client):
    response = isolated_client.post(
        "/api/integrate/save-look",
        headers=auth_headers("phase4-user-a"),
        json={
            "look_id": "phase4-raw-glb",
            "name": "Raw GLB",
            "items": [
                {
                    "kind": "velaris_design",
                    "metadata": {"mesh": {"url": "DATA:MODEL/GLTF-BINARY;BASE64,AAA"}},
                }
            ],
            "clothing_items": ["data:model/gltf-binary;base64,AAA"],
        },
    )
    assert response.status_code == 422, response.text
    assert "raw GLB data URI" in response.text

    looks = isolated_client.get("/api/integrate/looks", headers=auth_headers("phase4-user-a")).json()["looks"]
    assert looks == []


def test_legacy_saved_look_is_readable_in_isolated_database(isolated_client):
    db = database.get_db_session()
    try:
        db.add(
            database.OutfitSaves(
                user_id="phase4-user-a",
                outfit_name="Saved Look - phase4-legacy",
                garment_type="outfit",
                items_json=json.dumps(["Shirt", {"kind": "velaris_design", "value": "Ring"}]),
                rating=None,
            )
        )
        db.commit()
    finally:
        db.close()

    looks = isolated_client.get("/api/integrate/looks", headers=auth_headers("phase4-user-a")).json()["looks"]
    assert len(looks) == 1
    assert looks[0]["look_id"] == "phase4-legacy"
    assert looks[0]["version"] == 1
    assert looks[0]["items"] == ["Shirt", {"kind": "velaris_design", "value": "Ring"}]


def test_legacy_raw_glb_is_not_returned(isolated_client):
    headers = auth_headers("phase5-sanitize")
    db = database.get_db_session()
    try:
        db.add(
            database.OutfitSaves(
                user_id="phase5-sanitize",
                outfit_name="Saved Look - legacy-raw-glb",
                garment_type="outfit",
                items_json=json.dumps(
                    {
                        "version": 1,
                        "look_id": "legacy-raw-glb",
                        "items": [{"kind": "wya_garment", "url": "data:model/gltf-binary;base64,AAAA"}],
                    }
                ),
                rating=None,
            )
        )
        db.commit()
    finally:
        db.close()

    looks = isolated_client.get("/api/integrate/looks", headers=headers).json()["looks"]
    look = next(item for item in looks if item["look_id"] == "legacy-raw-glb")
    assert "data:model" not in json.dumps(look)
    assert look["items"] == [{"kind": "invalid", "reason": "omitted"}]


def test_delete_removes_all_duplicate_look_ids(isolated_client):
    headers = auth_headers("phase5-duplicates")
    for index in range(2):
        response = isolated_client.post(
            "/api/integrate/save-look",
            headers=headers,
            json={
                "look_id": "phase5-duplicate",
                "name": f"Duplicate {index}",
                "items": [{"kind": "wya_garment", "item_id": f"item-{index}"}],
            },
        )
        assert response.status_code == 200

    looks = isolated_client.get("/api/integrate/looks", headers=headers).json()["looks"]
    assert len([look for look in looks if look["look_id"] == "phase5-duplicate"]) == 2

    deleted = isolated_client.delete("/api/integrate/looks/phase5-duplicate", headers=headers)
    assert deleted.json() == {"success": True, "look_id": "phase5-duplicate"}
    looks = isolated_client.get("/api/integrate/looks", headers=headers).json()["looks"]
    assert all(look["look_id"] != "phase5-duplicate" for look in looks)


def test_complete_look_endpoints_require_authentication(isolated_client):
    assert isolated_client.get("/api/integrate/looks").status_code == 401
    assert isolated_client.post("/api/integrate/save-look", json={"items": []}).status_code == 401
    assert isolated_client.delete("/api/integrate/looks/any").status_code == 401
