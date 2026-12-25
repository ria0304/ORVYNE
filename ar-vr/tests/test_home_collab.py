"""Live home co-building presence: permissions, cursor/selection sharing, TTL leave."""

from __future__ import annotations

import pytest
from app import auth, config, database
from app.home import collab as home_collab
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture(autouse=True)
def _reset_collab():
    home_collab.reset_sessions()
    yield
    home_collab.reset_sessions()


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path}/homecollab.db", future=True,
                           connect_args={"check_same_thread": False})
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(config, "GARMENTS_DIR", str(tmp_path / "garments"), raising=True)
    monkeypatch.setattr(config, "CAPTURES_DIR", str(tmp_path / "captures"), raising=True)
    database.init_db()
    from app.presence.store import DatabasePresenceStore
    monkeypatch.setattr(home_collab, "_STORE", DatabasePresenceStore(), raising=True)
    c = TestClient(app)
    yield c
    home_collab.reset_sessions()
    c.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def _profile(client: TestClient, user_id: str) -> None:
    assert client.get("/api/social/me/profile", headers=headers(user_id)).status_code == 200


def _invite_session(client: TestClient, host: str, visitor: str, role: str = "visitor") -> dict:
    for uid in (host, visitor):
        _profile(client, uid)
    req = client.post("/api/social/friend-requests", headers=headers(visitor), json={"user_id": host})
    assert req.status_code == 200, req.text
    rid = req.json()["request_id"]
    assert client.post("/api/social/friend-requests/accept", headers=headers(host),
                       json={"request_id": rid}).status_code == 200
    inv = client.post("/api/social/home-invites", headers=headers(host),
                      json={"invitee_user_id": visitor, "role": role})
    assert inv.status_code == 200, inv.text
    acc = client.post("/api/social/home-invites/accept", headers=headers(visitor),
                      json={"invite_id": inv.json()["invite_id"]})
    assert acc.status_code == 200, acc.text
    return acc.json()


def test_collaborator_and_host_share_cursor_and_selection(client: TestClient):
    host, collab = "collab-host", "collab-editor"
    _invite_session(client, host, collab, role="collaborator")

    joined = client.post("/api/game/home/build/collab/join", headers=headers(host), json={
        "label": "Host", "cursor": {"x": 2.5, "z": 1.25}, "selection": ["sofa-1"],
    })
    assert joined.status_code == 200, joined.text
    body = joined.json()
    assert body["host_user_id"] == host
    assert body["self"] == host
    assert body["active_editors"][0]["user_id"] == host

    beat = client.post("/api/game/home/build/collab/heartbeat", headers=headers(collab), json={
        "host_user_id": host, "cursor": {"x": 99, "z": -4}, "selection": ["living", "lamp-1"],
    })
    assert beat.status_code == 200, beat.text
    data = beat.json()
    assert data["self"] == collab
    peer = next(p for p in data["peers"] if p["user_id"] == host)
    assert peer["cursor"] == {"x": 2.5, "z": 1.25}
    assert peer["selection"] == ["sofa-1"]
    host_beat = client.post("/api/game/home/build/collab/heartbeat", headers=headers(host), json={})
    assert host_beat.status_code == 200, host_beat.text
    own = next(p for p in host_beat.json()["peers"] if p["user_id"] == collab)
    assert own["cursor"] == {"x": 10.0, "z": 0.0}
    assert own["selection"] == ["living", "lamp-1"]

    editors = client.get(f"/api/game/home/build/collab/editors?host_user_id={host}", headers=headers(host))
    assert editors.status_code == 200, editors.text
    assert {e["user_id"] for e in editors.json()["active_editors"]} == {host, collab}

    left = client.delete(f"/api/game/home/build/collab?host_user_id={host}", headers=headers(collab))
    assert left.status_code == 200, left.text
    remaining = client.get(f"/api/game/home/build/collab/editors?host_user_id={host}", headers=headers(host)).json()
    assert [e["user_id"] for e in remaining["active_editors"]] == [host]


def test_plain_visitor_and_stranger_cannot_join(client: TestClient):
    host, plain, stranger = "collab-deny-host", "collab-plain", "collab-stranger"
    _invite_session(client, host, plain, role="visitor")
    _profile(client, stranger)

    denied_plain = client.post("/api/game/home/build/collab/join", headers=headers(plain),
                               json={"host_user_id": host})
    assert denied_plain.status_code == 403
    denied_stranger = client.post("/api/game/home/build/collab/join", headers=headers(stranger),
                                  json={"host_user_id": host})
    assert denied_stranger.status_code == 403
    denied_heartbeat = client.post("/api/game/home/build/collab/heartbeat", headers=headers(plain),
                                   json={"host_user_id": host, "cursor": {"x": 1, "z": 1}})
    assert denied_heartbeat.status_code == 403


def test_revoked_collaborator_loses_co_building_access(client: TestClient):
    host, collab = "collab-revoke-host", "collab-revoke-editor"
    accepted = _invite_session(client, host, collab, role="collaborator")
    assert client.post("/api/game/home/build/collab/join", headers=headers(collab),
                       json={"host_user_id": host}).status_code == 200
    revoke = client.post("/api/social/home-visits/revoke", headers=headers(host),
                         json={"session_id": accepted["session_id"]})
    assert revoke.status_code == 200, revoke.text
    beat = client.post("/api/game/home/build/collab/heartbeat", headers=headers(collab),
                       json={"host_user_id": host, "cursor": {"x": 1, "z": 1}})
    assert beat.status_code == 403


def test_invalid_cursor_and_selection_are_rejected(client: TestClient):
    host = "collab-validation-host"
    _profile(client, host)
    bad_cursor = client.post("/api/game/home/build/collab/heartbeat", headers=headers(host),
                             json={"cursor": {"x": "left", "z": 1}})
    assert bad_cursor.status_code == 422
    bad_selection = client.post("/api/game/home/build/collab/heartbeat", headers=headers(host),
                                json={"selection": ["ok", ""]})
    assert bad_selection.status_code == 422


def test_cursor_presence_is_shared_through_the_store_and_expires(client: TestClient):
    import time

    from app import database

    host = "collab-shared-host"
    _profile(client, host)
    joined = client.post("/api/game/home/build/collab/join", headers=headers(host),
                         json={"cursor": {"x": 3, "z": 2}, "selection": ["lamp-1"]})
    assert joined.status_code == 200, joined.text

    # Presence is not process memory: it is a shared activity row that any
    # gateway can read.
    db = database.get_db_session()
    try:
        row = db.query(database.PresenceActivities).filter_by(kind="home_collab").one()
        assert row.participants[host]["cursor"] == {"x": 3.0, "z": 2.0}
        participants = dict(row.participants)
        participants[host] = {
            **participants[host],
            "updated_at": time.time() - home_collab.SESSION_TTL_SECONDS - 1,
        }
        row.participants = participants
        db.commit()
    finally:
        db.close()

    editors = client.get(f"/api/game/home/build/collab/editors?host_user_id={host}", headers=headers(host)).json()
    assert editors["active_editors"] == []


def test_home_collab_presence_crosses_gateway_process_boundary(client: TestClient):
    """A collaborator on gateway B is visible to a reader on gateway A via the shared store."""
    import time

    from app.presence.store import DatabasePresenceStore

    host, collab = "collab-xgw-host", "collab-xgw-editor"
    _invite_session(client, host, collab, role="collaborator")
    assert client.post("/api/game/home/build/collab/join", headers=headers(host), json={"label": "Host"}).status_code == 200

    store_b = DatabasePresenceStore()
    now = time.time()
    store_b.upsert_activity({
        "activity_id": f"home-collab:{host}:{collab}",
        "kind": "home_collab",
        "scope": f"home-collab:{host}",
        "host_user_id": host,
        "state": "active",
        "participants": {
            collab: {
                "user_id": collab,
                "label": "Editor B",
                "cursor": {"x": 4.0, "z": 2.0},
                "selection": ["remote-chair"],
                "color": "#f472b6",
                "updated_at": now,
            }
        },
        "created_epoch": now,
    })

    editors = client.get(f"/api/game/home/build/collab/editors?host_user_id={host}", headers=headers(host)).json()["active_editors"]
    by_id = {entry["user_id"]: entry for entry in editors}
    assert {host, collab} <= set(by_id)
    assert by_id[collab]["label"] == "Editor B"

    beat = client.post("/api/game/home/build/collab/heartbeat", headers=headers(host), json={})
    peers = {peer["user_id"]: peer for peer in beat.json()["peers"]}
    assert peers[collab]["cursor"] == {"x": 4.0, "z": 2.0}
    assert peers[collab]["selection"] == ["remote-chair"]
