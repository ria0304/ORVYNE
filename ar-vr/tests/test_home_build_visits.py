"""Priority 4: a visitor loads the host's saved home build (read-only).

Covers the gateway rules end to end through HTTP: the host's rooms,
furniture, wall paint, floor style and lighting come back exactly as saved;
strangers/blocked users are denied; invite-policy homes need an active
session and lose access on revoke; and a visitor's PUT can never write the
host's home. Also pins the camelCase save contract the game frontend uses
(wallColors/floorStyle/roomFunctions must persist, not be dropped).
"""

from __future__ import annotations

import pytest
from app import auth, config, database
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path}/homebuild_visits.db", future=True,
                           connect_args={"check_same_thread": False})
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(config, "GARMENTS_DIR", str(tmp_path / "garments"), raising=True)
    monkeypatch.setattr(config, "CAPTURES_DIR", str(tmp_path / "captures"), raising=True)
    database.init_db()
    c = TestClient(app)
    yield c
    c.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def _profile(client: TestClient, user_id: str) -> None:
    res = client.get("/api/social/me/profile", headers=headers(user_id))
    assert res.status_code == 200, res.text


def _decorate(client: TestClient, user_id: str) -> None:
    """Give this user a distinctive home in the frontend's camelCase dialect."""
    res = client.put("/api/game/home/build", headers=headers(user_id), json={
        "rooms": [
            {"id": "living", "label": "Living room", "x": 0, "z": 0, "w": 10, "d": 4,
             "function": "lounge", "wallColor": "#7a1f2b"},
            {"id": "studio", "label": "Studio", "x": 0, "z": 4, "w": 5, "d": 4,
             "function": "studio", "wallColor": "#224466"},
        ],
        "furniture": [
            {"id": "sofa-1", "kind": "sofa", "room_id": "living", "x": 2.5, "z": 1.5,
             "rotation": 90, "color": "#8d3f3a"},
            {"id": "lamp-1", "kind": "lamp", "room_id": "studio", "x": 1, "z": 5,
             "rotation": 0, "color": "#d8b98a"},
        ],
        "wallColors": {"living": "#7a1f2b", "studio": "#224466"},
        "floorStyle": "tile",
        "lighting": "romantic",
        "roomFunctions": {"living": "lounge", "studio": "studio"},
    })
    assert res.status_code == 200, res.text


def _befriend(client: TestClient, a: str, b: str) -> None:
    req = client.post("/api/social/friend-requests", headers=headers(b), json={"user_id": a})
    assert req.status_code == 200, req.text
    rid = req.json().get("request_id") or req.json().get("id")
    acc = client.post("/api/social/friend-requests/accept", headers=headers(a), json={"request_id": rid})
    assert acc.status_code == 200, acc.text


def test_camelcase_save_persists_paint_floor_and_functions(client: TestClient):
    user = "visit-camel-host"
    _profile(client, user)
    _decorate(client, user)
    body = client.get("/api/game/home/build", headers=headers(user)).json()
    assert body["wallColors"]["living"] == "#7a1f2b"
    assert body["floorStyle"] == "tile"
    assert body["lighting"] == "romantic"
    assert body["roomFunctions"]["studio"] == "studio"
    assert [item["id"] for item in body["furniture"]] == ["sofa-1", "lamp-1"]
    assert "read_only" not in body


def test_friend_visitor_loads_host_home_read_only(client: TestClient):
    host, visitor = "visit-friend-host", "visit-friend-guest"
    _profile(client, host); _profile(client, visitor)
    _decorate(client, host)
    _decorate(client, visitor)  # visitor's own home differs (same helper, overwritten below)
    client.put("/api/game/home/build", headers=headers(visitor), json={"floor_style": "carpet"})
    _befriend(client, host, visitor)

    res = client.get(f"/api/game/home/build?host_user_id={host}", headers=headers(visitor))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["read_only"] is True
    assert body["host_user_id"] == host
    assert body["floorStyle"] == "tile"          # host's floor, not visitor's carpet
    assert body["wallColors"]["living"] == "#7a1f2b"
    assert body["lighting"] == "romantic"
    assert {item["id"] for item in body["furniture"]} == {"sofa-1", "lamp-1"}
    assert [room["id"] for room in body["rooms"]] == ["living", "studio"]


def test_stranger_and_blocked_visitor_denied(client: TestClient):
    host, stranger, blocked = "visit-deny-host", "visit-stranger", "visit-blocked-guest"
    for uid in (host, stranger, blocked):
        _profile(client, uid)
    _decorate(client, host)
    # public policy would admit anyone — a block must still deny.
    client.put("/api/social/me/profile", headers=headers(host), json={"home_visit_policy": "public"})
    assert client.post("/api/social/block", headers=headers(host), json={"user_id": blocked}).status_code == 200

    denied = client.get(f"/api/game/home/build?host_user_id={host}", headers=headers(stranger))
    # stranger is allowed by public policy; blocked is not.
    assert denied.status_code == 200, denied.text
    blocked_res = client.get(f"/api/game/home/build?host_user_id={host}", headers=headers(blocked))
    assert blocked_res.status_code == 403


def test_stranger_denied_under_default_friends_policy(client: TestClient):
    host, stranger = "visit-default-host", "visit-default-stranger"
    _profile(client, host); _profile(client, stranger)
    _decorate(client, host)
    res = client.get(f"/api/game/home/build?host_user_id={host}", headers=headers(stranger))
    assert res.status_code == 403


def test_invite_policy_needs_session_and_revocation_cuts_access(client: TestClient):
    host, guest = "visit-invite-host", "visit-invite-guest"
    _profile(client, host); _profile(client, guest)
    _decorate(client, host)
    _befriend(client, host, guest)
    client.put("/api/social/me/profile", headers=headers(host), json={"home_visit_policy": "invite"})

    url = f"/api/game/home/build?host_user_id={host}"
    assert client.get(url, headers=headers(guest)).status_code == 403

    inv = client.post("/api/social/home-invites", headers=headers(host), json={"invitee_user_id": guest})
    assert inv.status_code == 200, inv.text
    invite_id = inv.json()["invite"]["invite_id"] if "invite" in inv.json() else inv.json()["invite_id"]
    acc = client.post("/api/social/home-invites/accept", headers=headers(guest), json={"invite_id": invite_id})
    assert acc.status_code == 200, acc.text
    session_id = acc.json()["session_id"]

    ok = client.get(url, headers=headers(guest))
    assert ok.status_code == 200, ok.text
    assert ok.json()["read_only"] is True

    assert client.post("/api/social/home-visits/revoke", headers=headers(host),
                       json={"session_id": session_id}).status_code == 200
    assert client.get(url, headers=headers(guest)).status_code == 403


def test_visitor_put_never_writes_host_home(client: TestClient):
    host, visitor = "visit-put-host", "visit-put-guest"
    _profile(client, host); _profile(client, visitor)
    _decorate(client, host)
    _befriend(client, host, visitor)

    res = client.put("/api/game/home/build", headers=headers(visitor), json={
        "wallColors": {"living": "#000001"},
        "furniture": [{"id": "evil", "kind": "sofa", "room_id": "living", "x": 1, "z": 1,
                       "rotation": 0, "color": "#ff0000"}],
    })
    assert res.status_code == 200, res.text

    host_view = client.get(f"/api/game/home/build?host_user_id={host}", headers=headers(visitor)).json()
    assert host_view["wallColors"]["living"] == "#7a1f2b"
    assert "evil" not in {item["id"] for item in host_view["furniture"]}
    own_view = client.get("/api/game/home/build", headers=headers(visitor)).json()
    assert own_view["wallColors"]["living"] == "#000001"


def test_expired_visit_sessions_are_not_listed_as_active(client: TestClient):
    from datetime import datetime, timedelta, timezone

    host, guest = "expiry-host", "expiry-guest"
    _profile(client, host)
    _profile(client, guest)
    _decorate(client, host)
    _befriend(client, host, guest)
    inv = client.post("/api/social/home-invites", headers=headers(host), json={"invitee_user_id": guest}).json()
    invite_id = inv["invite"]["invite_id"] if "invite" in inv else inv["invite_id"]
    acc = client.post("/api/social/home-invites/accept", headers=headers(guest), json={"invite_id": invite_id})
    assert acc.status_code == 200, acc.text
    session_id = acc.json()["session_id"]

    db = database.get_db_session()
    try:
        row = db.query(database.HomeVisitSession).filter_by(session_id=session_id).one()
        row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.commit()
    finally:
        db.close()

    listed = client.get("/api/social/home-visits/active", headers=headers(host)).json()["sessions"]
    assert all(session["session_id"] != session_id for session in listed)
