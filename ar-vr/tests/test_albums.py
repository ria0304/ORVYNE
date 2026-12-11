"""Phase 6 photo album privacy and curation tests."""

from __future__ import annotations

import pytest
import sqlalchemy
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import auth, database
from app.main import app
from auth_support import ensure_account


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'albums.db'}",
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


def add_capture(user_id: str, capture_id: str, name: str = "Harbour view") -> None:
    db = database.get_db_session()
    try:
        db.add(database.Captures(
            user_id=user_id,
            capture_id=capture_id,
            name=name,
            room_id="living",
            filename=f"{capture_id}.png",
            byte_size=128,
            viewpoint={"mode": "walk"},
        ))
        db.commit()
    finally:
        db.close()


def make_friends(a: str, b: str) -> None:
    db = database.get_db_session()
    try:
        database.set_friends(db, a, b)
        db.commit()
    finally:
        db.close()


def create_album(client, headers, visibility="private"):
    response = client.post(
        "/api/albums",
        headers=headers,
        json={"title": "Harbour memories", "description": "A day by the water", "visibility": visibility},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_album_curation_and_owner_scope(isolated_client):
    owner = auth_headers("album-owner")
    add_capture("album-owner", "cap-1")
    add_capture("album-owner", "cap-2")
    album = create_album(isolated_client, owner)
    album_id = album["album_id"]

    added = isolated_client.post(
        f"/api/albums/{album_id}/items",
        headers=owner,
        json={"capture_id": "cap-1", "caption": "First light", "location_tag": "waterfront"},
    )
    assert added.status_code == 200, added.text
    assert added.json()["item_count"] == 1
    assert added.json()["cover_capture_id"] == "cap-1"

    duplicate = isolated_client.post(
        f"/api/albums/{album_id}/items",
        headers=owner,
        json={"capture_id": "cap-1"},
    )
    assert duplicate.status_code == 409

    foreign = isolated_client.post(
        f"/api/albums/{album_id}/items",
        headers=auth_headers("album-other"),
        json={"capture_id": "cap-2"},
    )
    assert foreign.status_code == 403

    exported = isolated_client.get(f"/api/albums/{album_id}/export", headers=owner)
    assert exported.status_code == 200
    assert exported.json()["exported_items"][0]["caption"] == "First light"

    removed = isolated_client.delete(f"/api/albums/{album_id}/items/cap-1", headers=owner)
    assert removed.status_code == 200
    assert removed.json()["item_count"] == 0


def test_private_album_is_invisible_to_others(isolated_client):
    owner = auth_headers("album-owner")
    add_capture("album-owner", "cap-1")
    album = create_album(isolated_client, owner, visibility="private")
    isolated_client.post(f"/api/albums/{album['album_id']}/items", headers=owner, json={"capture_id": "cap-1"})
    other = auth_headers("album-other")
    assert isolated_client.get(f"/api/albums/{album['album_id']}", headers=other).status_code == 404
    assert isolated_client.get(f"/api/albums/{album['album_id']}/export", headers=other).status_code == 404


def test_friends_album_requires_friendship(isolated_client):
    owner = auth_headers("album-owner")
    friend = auth_headers("album-friend")
    stranger = auth_headers("album-stranger")
    add_capture("album-owner", "cap-1")
    album = create_album(isolated_client, owner, visibility="friends")
    isolated_client.post(f"/api/albums/{album['album_id']}/items", headers=owner, json={"capture_id": "cap-1"})

    assert isolated_client.get(f"/api/albums/{album['album_id']}", headers=stranger).status_code == 404
    make_friends("album-owner", "album-friend")
    assert isolated_client.get(f"/api/albums/{album['album_id']}", headers=friend).status_code == 200

    shared = isolated_client.get("/api/albums", headers=friend).json()["shared"]
    assert shared[0]["album_id"] == album["album_id"]
    assert shared[0]["is_owner"] is False


def test_public_album_is_read_only_for_visitors(isolated_client):
    owner = auth_headers("album-owner")
    viewer = auth_headers("album-viewer")
    add_capture("album-owner", "cap-1")
    album = create_album(isolated_client, owner, visibility="public")
    isolated_client.post(f"/api/albums/{album['album_id']}/items", headers=owner, json={"capture_id": "cap-1"})

    assert isolated_client.get(f"/api/albums/{album['album_id']}", headers=viewer).status_code == 200
    denied = isolated_client.delete(f"/api/albums/{album['album_id']}", headers=viewer)
    assert denied.status_code == 403
