import pytest
from app import auth, database
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'wardrobe-meta.db'}",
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


def test_wardrobe_meta_upsert_and_list(isolated_client):
    headers = auth_headers("meta-user-a")
    response = isolated_client.put(
        "/api/wardrobe/items/wya-tee/meta",
        headers=headers,
        json={
            "favorite": True,
            "tags": ["summer", "Summer", "  cotton  "],
            "occasions": ["work"],
            "seasons": ["summer"],
            "notes": "  my   favourite tee ",
            "customization": {"color": "#ff0000", "print": "stripe", "extra": {"nested": "dropped"}},
        },
    )
    assert response.status_code == 200, response.text
    meta = response.json()["meta"]
    assert meta["favorite"] is True
    assert meta["tags"] == ["summer", "cotton"]
    assert meta["notes"] == "my favourite tee"
    assert meta["customization"] == {"color": "#ff0000", "print": "stripe"}

    listed = isolated_client.get("/api/wardrobe/meta", headers=headers)
    assert listed.status_code == 200, listed.text
    assert listed.json()["count"] == 1
    assert listed.json()["items"][0]["item_id"] == "wya-tee"

    partial = isolated_client.put(
        "/api/wardrobe/items/wya-tee/meta",
        headers=headers,
        json={"archived": True},
    )
    assert partial.status_code == 200, partial.text
    merged = partial.json()["meta"]
    assert merged["archived"] is True
    assert merged["favorite"] is True
    assert merged["tags"] == ["summer", "cotton"]


def test_wardrobe_meta_is_user_scoped(isolated_client):
    isolated_client.put(
        "/api/wardrobe/items/shared-id/meta",
        headers=auth_headers("meta-owner"),
        json={"favorite": True, "tags": ["mine"]},
    )
    other = isolated_client.get("/api/wardrobe/meta", headers=auth_headers("meta-other"))
    assert other.status_code == 200, other.text
    assert other.json()["items"] == []


def test_wardrobe_meta_delete_resets(isolated_client):
    headers = auth_headers("meta-delete")
    isolated_client.put(
        "/api/wardrobe/items/tee/meta",
        headers=headers,
        json={"favorite": True},
    )
    deleted = isolated_client.delete("/api/wardrobe/items/tee/meta", headers=headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["removed"] is True
    assert isolated_client.get("/api/wardrobe/meta", headers=headers).json()["items"] == []


def test_wardrobe_meta_requires_authentication(isolated_client):
    assert isolated_client.get("/api/wardrobe/meta").status_code == 401
    assert isolated_client.put("/api/wardrobe/items/tee/meta", json={"favorite": True}).status_code == 401
    assert isolated_client.get("/api/wardrobe/wear-history").status_code == 401


def test_saved_look_rename_tag_and_duplicate(isolated_client):
    headers = auth_headers("look-meta-user")
    saved = isolated_client.post(
        "/api/integrate/save-look",
        headers=headers,
        json={
            "look_id": "look-meta-1",
            "name": "Evening",
            "items": [{"kind": "wya_garment", "item_id": "wya-tee"}],
        },
    )
    assert saved.status_code == 200, saved.text

    patched = isolated_client.patch(
        "/api/integrate/looks/look-meta-1",
        headers=headers,
        json={"name": "Evening (gold)", "tags": ["evening", "Evening", "gold"], "favorite": True},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["meta"]["favorite"] is True

    looks = isolated_client.get("/api/integrate/looks", headers=headers).json()["looks"]
    assert looks[0]["name"] == "Evening (gold)"
    assert looks[0]["meta"]["tags"] == ["evening", "gold"]

    duplicated = isolated_client.post("/api/integrate/looks/look-meta-1/duplicate", headers=headers)
    assert duplicated.status_code == 200, duplicated.text
    copy_id = duplicated.json()["look_id"]
    assert copy_id != "look-meta-1"
    looks = isolated_client.get("/api/integrate/looks", headers=headers).json()["looks"]
    assert {look["look_id"] for look in looks} == {"look-meta-1", copy_id}
    assert all(look["meta"]["favorite"] is True for look in looks)


def test_saved_look_meta_is_bounded_at_creation(isolated_client):
    headers = auth_headers("look-create-meta")
    saved = isolated_client.post(
        "/api/integrate/save-look",
        headers=headers,
        json={
            "look_id": "look-with-meta",
            "name": "Tagged at save",
            "items": [],
            "meta": {
                "tags": ["  Evening ", "evening", "gold"],
                "seasons": ["winter"],
                "favorite": True,
                "notes": "  kept  tidy ",
                "occasions": "not-a-list",
            },
        },
    )
    assert saved.status_code == 200, saved.text
    look = isolated_client.get("/api/integrate/looks", headers=headers).json()["looks"][0]
    assert look["meta"]["tags"] == ["Evening", "gold"]
    assert look["meta"]["seasons"] == ["winter"]
    assert look["meta"]["favorite"] is True
    assert look["meta"]["notes"] == "kept tidy"
    assert "occasions" not in look["meta"]


def test_look_sharing_requires_a_social_link_and_is_idempotent(isolated_client):
    owner = "share-owner"
    friend = "share-friend"
    stranger = "share-stranger"
    owner_headers = auth_headers(owner)
    ensure_account(friend)
    ensure_account(stranger)
    saved = isolated_client.post(
        "/api/integrate/save-look",
        headers=owner_headers,
        json={
            "look_id": "share-me",
            "name": "Share me",
            "meta": {"tags": ["gold"]},
            "items": [{"kind": "wya_garment", "item_id": "wya-tee"}],
        },
    )
    assert saved.status_code == 200, saved.text

    denied = isolated_client.post(
        "/api/integrate/looks/share-me/share",
        headers=owner_headers,
        json={"target_user_id": stranger},
    )
    assert denied.status_code == 403

    to_self = isolated_client.post(
        "/api/integrate/looks/share-me/share",
        headers=owner_headers,
        json={"target_user_id": owner},
    )
    assert to_self.status_code == 422

    db = database.get_db_session()
    try:
        database.set_friends(db, owner, friend)
        db.commit()
    finally:
        db.close()

    first = isolated_client.post(
        "/api/integrate/looks/share-me/share",
        headers=owner_headers,
        json={"target_user_id": friend, "note": "for the gala"},
    )
    assert first.status_code == 200, first.text
    assert first.json()["replayed"] is False
    shared_id = first.json()["look_id"]

    second = isolated_client.post(
        "/api/integrate/looks/share-me/share",
        headers=owner_headers,
        json={"target_user_id": friend},
    )
    assert second.status_code == 200, second.text
    assert second.json()["replayed"] is True
    assert second.json()["look_id"] == shared_id

    friend_looks = isolated_client.get("/api/integrate/looks", headers=auth_headers(friend)).json()["looks"]
    assert [look["look_id"] for look in friend_looks] == [shared_id]
    assert friend_looks[0]["meta"]["shared_from"] == owner
    assert friend_looks[0]["meta"]["shared_look_id"] == "share-me"
    assert friend_looks[0]["meta"]["tags"] == ["gold"]

    owner_looks = isolated_client.get("/api/integrate/looks", headers=owner_headers).json()["looks"]
    assert [look["look_id"] for look in owner_looks] == ["share-me"]


def test_patch_and_duplicate_are_user_scoped(isolated_client):
    isolated_client.post(
        "/api/integrate/save-look",
        headers=auth_headers("look-owner"),
        json={"look_id": "private-look", "name": "Private", "items": []},
    )
    other = auth_headers("look-intruder")
    assert isolated_client.patch(
        "/api/integrate/looks/private-look", headers=other, json={"favorite": True}
    ).status_code == 404
    assert isolated_client.post(
        "/api/integrate/looks/private-look/duplicate", headers=other
    ).status_code == 404
