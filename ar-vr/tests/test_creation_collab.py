"""Live collaboration: presence, active editors and three-way scene merge."""

from __future__ import annotations

import pytest
import sqlalchemy
from app import auth, creation_collab, database
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

SCENE = {
    "objects": [
        {"asset_id": "sofa-modern", "position": {"x": 1, "y": 0, "z": 2}},
        {"asset_id": "lamp-floor", "position": {"x": 0, "y": 0, "z": 0}},
    ],
}


@pytest.fixture(autouse=True)
def _reset_collab():
    creation_collab.reset_sessions()
    yield
    creation_collab.reset_sessions()


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'collab.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    from app.presence.store import DatabasePresenceStore
    monkeypatch.setattr(creation_collab, "_STORE", DatabasePresenceStore(), raising=True)
    client = TestClient(app)
    yield client
    creation_collab.reset_sessions()
    client.close()
    engine.dispose()


def auth_headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def seed_creation(owner: str) -> str:
    from app import creation_studio
    db = database.get_db_session()
    try:
        payload = creation_studio.create_creation(
            db, owner, kind="environment", title="Shared studio", description="", data=SCENE, visibility="private"
        )
        creation_id = payload["creation_id"]
        creation_studio.add_collaborator(db, owner, creation_id, "editor-user", "editor")
        return creation_id
    finally:
        db.close()


def test_collaborator_cursor_and_selection_are_shared(isolated_client):
    creation_id = seed_creation("owner-user")
    owner = auth_headers("owner-user")
    editor = auth_headers("editor-user")

    joined = isolated_client.post(
        f"/api/creations/{creation_id}/collab/join",
        headers=owner,
        json={"label": "Owner", "cursor": {"x": 1, "y": 0, "z": 2}, "selection": ["sofa"]},
    )
    assert joined.status_code == 200, joined.text
    assert joined.json()["active_editors"][0]["user_id"] == "owner-user"

    beat = isolated_client.post(
        f"/api/creations/{creation_id}/collab/heartbeat",
        headers=editor,
        json={"cursor": {"x": 3, "y": 0, "z": 4}, "selection": ["lamp"]},
    )
    assert beat.status_code == 200, beat.text
    peers = beat.json()["peers"]
    owner_peer = next(peer for peer in peers if peer["user_id"] == "owner-user")
    assert owner_peer["cursor"] == {"x": 1.0, "y": 0.0, "z": 2.0}
    assert owner_peer["selection"] == ["sofa"]

    editors = isolated_client.get(f"/api/creations/{creation_id}/collab/editors", headers=owner)
    assert {entry["user_id"] for entry in editors.json()["active_editors"]} == {"owner-user", "editor-user"}

    left = isolated_client.delete(f"/api/creations/{creation_id}/collab", headers=editor)
    assert left.status_code == 200
    remaining = isolated_client.get(f"/api/creations/{creation_id}/collab/editors", headers=owner).json()
    assert [entry["user_id"] for entry in remaining["active_editors"]] == ["owner-user"]


def test_viewer_cannot_join_the_editing_session(isolated_client):
    creation_id = seed_creation("owner-user")
    viewer = auth_headers("viewer-user")
    response = isolated_client.post(f"/api/creations/{creation_id}/collab/join", headers=viewer, json={})
    assert response.status_code == 403


def test_three_way_merge_keeps_disjoint_edits_and_reports_conflicts(isolated_client):
    creation_id = seed_creation("owner-user")
    headers = auth_headers("owner-user")
    base = {"objects": [{"id": "sofa", "x": 0}, {"id": "lamp", "x": 0}]}
    local = {"objects": [{"id": "sofa", "x": 5}, {"id": "lamp", "x": 0}]}
    remote = {"objects": [{"id": "sofa", "x": 0}, {"id": "lamp", "x": 9}]}
    response = isolated_client.post(f"/api/creations/{creation_id}/merge", headers=headers, json={"base": base, "local": local, "remote": remote})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["conflicts"] == []
    assert {item["id"]: item["x"] for item in body["data"]["objects"]} == {"sofa": 5, "lamp": 9}

    conflicting = {"objects": [{"id": "sofa", "x": 7}, {"id": "lamp", "x": 0}]}
    response = isolated_client.post(f"/api/creations/{creation_id}/merge", headers=headers, json={"base": base, "local": local, "remote": conflicting})
    assert response.json()["conflicts"] == ["sofa"]


def test_merge_keeps_two_objects_sharing_one_asset_separate(isolated_client):
    # Legacy scenes without ids: two sofas must not collapse into one key.
    creation_id = seed_creation("owner-user")
    headers = auth_headers("owner-user")
    def sofa(x):
        return {"asset_id": "sofa-modern", "position": {"x": x, "y": 0, "z": 0}}
    base = {"objects": [sofa(0), sofa(10)]}
    local = {"objects": [sofa(1), sofa(10)]}   # moved the first sofa only
    remote = {"objects": [sofa(0), sofa(11)]}  # moved the second sofa only
    response = isolated_client.post(f"/api/creations/{creation_id}/merge", headers=headers, json={"base": base, "local": local, "remote": remote})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["conflicts"] == []
    assert [item["position"]["x"] for item in body["data"]["objects"]] == [1, 11]


def test_scene_object_ids_are_validated_and_unique(isolated_client):
    from app import creation_studio
    ok = creation_studio.validate_scene({"objects": [
        {"id": "sofa-1", "asset_id": "sofa-modern"},
        {"id": "sofa-2", "asset_id": "sofa-modern"},
    ]})
    assert [item["id"] for item in ok["objects"]] == ["sofa-1", "sofa-2"]
    with pytest.raises(creation_studio.StudioError):
        creation_studio.validate_scene({"objects": [
            {"id": "dup", "asset_id": "sofa-modern"},
            {"id": "dup", "asset_id": "lamp-floor"},
        ]})
    with pytest.raises(creation_studio.StudioError):
        creation_studio.validate_scene({"objects": [{"id": "bad id!", "asset_id": "sofa-modern"}]})


def test_creation_presence_is_shared_through_the_store_and_expires(isolated_client):
    import time

    creation_id = seed_creation("owner-user")
    owner = auth_headers("owner-user")
    joined = isolated_client.post(
        f"/api/creations/{creation_id}/collab/join",
        headers=owner,
        json={"cursor": {"x": 3, "y": 1, "z": 2}, "selection": ["sofa"]},
    )
    assert joined.status_code == 200, joined.text

    # Presence is not process memory: it is a shared activity row that any
    # gateway can read.
    db = database.get_db_session()
    try:
        row = db.query(database.PresenceActivities).filter_by(kind="creation_collab").one()
        assert row.scope == f"creation-collab:{creation_id}"
        assert row.participants["owner-user"]["cursor"] == {"x": 3.0, "y": 1.0, "z": 2.0}
        participants = dict(row.participants)
        participants["owner-user"] = {
            **participants["owner-user"],
            "updated_at": time.time() - creation_collab.SESSION_TTL_SECONDS - 1,
        }
        row.participants = participants
        db.commit()
    finally:
        db.close()

    editors = isolated_client.get(f"/api/creations/{creation_id}/collab/editors", headers=owner).json()
    assert editors["active_editors"] == []


def test_creation_presence_crosses_gateway_process_boundary(isolated_client):
    """A collaborator on gateway B is visible to a reader on gateway A via the shared store."""
    creation_id = seed_creation("owner-user")
    owner = auth_headers("owner-user")
    auth_headers("editor-user")  # ensure account exists for the remote collaborator

    # Gateway A: owner joins through the normal API.
    assert isolated_client.post(f"/api/creations/{creation_id}/collab/join", headers=owner, json={"label": "Owner"}).status_code == 200

    # Gateway B: editor heartbeats through a separate store instance (different process).
    from app.presence.store import DatabasePresenceStore
    store_b = DatabasePresenceStore()
    now = __import__("time").time()
    store_b.upsert_activity({
        "activity_id": f"creation-collab:{creation_id}:editor-user",
        "kind": "creation_collab",
        "scope": f"creation-collab:{creation_id}",
        "host_user_id": "",
        "state": "active",
        "participants": {
            "editor-user": {
                "user_id": "editor-user",
                "label": "Editor B",
                "cursor": {"x": 9.0, "y": 0.0, "z": 1.0},
                "selection": ["remote-sofa"],
                "color": "#f472b6",
                "updated_at": now,
            }
        },
        "created_epoch": now,
    })

    # Gateway A reads shared presence and sees the remote editor.
    editors = isolated_client.get(f"/api/creations/{creation_id}/collab/editors", headers=owner).json()["active_editors"]
    by_id = {entry["user_id"]: entry for entry in editors}
    assert {"owner-user", "editor-user"} <= set(by_id)
    assert by_id["editor-user"]["label"] == "Editor B"

    beat = isolated_client.post(f"/api/creations/{creation_id}/collab/heartbeat", headers=owner, json={})
    peers = {peer["user_id"]: peer for peer in beat.json()["peers"]}
    assert peers["editor-user"]["cursor"] == {"x": 9.0, "y": 0.0, "z": 1.0}
    assert peers["editor-user"]["selection"] == ["remote-sofa"]
