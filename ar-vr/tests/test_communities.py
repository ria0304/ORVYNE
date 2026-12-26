"""Community tests: visibility, roles, moderation, posts, notifications and isolation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy
from app import auth, database
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'communities.db'}",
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


def headers(user_id: str = "community-owner") -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def create_community(client, user: str, **overrides):
    payload = {"name": f"{user} circle", "description": "A place to gather", "category": "fashion", "visibility": "public", **overrides}
    response = client.post("/api/communities", headers=headers(user), json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def join(client, user: str, community_id: str):
    return client.post(f"/api/communities/{community_id}/join", headers=headers(user))


def test_community_endpoints_require_auth(isolated_client):
    assert isolated_client.get("/api/communities").status_code == 401
    assert isolated_client.post("/api/communities", json={"name": "abc"}).status_code == 401


def test_create_community_makes_owner_a_member(isolated_client):
    community = create_community(isolated_client, "owner-a")
    assert community["community_id"].startswith("com_")
    assert community["owner_id"] == "owner-a"
    assert community["my_role"] == "owner"
    assert community["member_count"] == 1
    listed = isolated_client.get("/api/communities", headers=headers("owner-a")).json()
    assert [c["community_id"] for c in listed["mine"]] == [community["community_id"]]
    assert listed["categories"]


@pytest.mark.parametrize("payload", [
    {"name": "ab"},
    {"name": "Valid name", "category": "underwater"},
    {"name": "Valid name", "visibility": "secret"},
    {"name": "Valid name", "color": "purple"},
    {"name": "Valid name", "unknown": 1},
])
def test_invalid_creation_is_rejected(isolated_client, payload):
    assert isolated_client.post("/api/communities", headers=headers(), json=payload).status_code == 422


def test_owner_limit(isolated_client):
    for index in range(3):
        create_community(isolated_client, "busy-owner", name=f"Club {index}")
    fourth = isolated_client.post("/api/communities", headers=headers("busy-owner"), json={"name": "Club 4"})
    assert fourth.status_code == 409


def test_visibility_controls_discovery_and_detail(isolated_client):
    public = create_community(isolated_client, "vis-owner", name="Open club", visibility="public")
    private = create_community(isolated_client, "vis-owner", name="Secret club", visibility="private")

    discover = isolated_client.get("/api/communities", headers=headers("vis-stranger")).json()["discover"]
    ids = {c["community_id"] for c in discover}
    assert public["community_id"] in ids
    assert private["community_id"] not in ids

    assert isolated_client.get(f"/api/communities/{private['community_id']}", headers=headers("vis-stranger")).status_code == 404
    assert isolated_client.get(f"/api/communities/{public['community_id']}", headers=headers("vis-stranger")).status_code == 200


def test_join_rules_for_public_invite_and_private(isolated_client):
    public = create_community(isolated_client, "join-owner", name="Public club", visibility="public")
    invite = create_community(isolated_client, "join-owner", name="Invite club", visibility="invite")
    private = create_community(isolated_client, "join-owner", name="Private club", visibility="private")

    assert join(isolated_client, "joiner", public["community_id"]).json()["status"] == "active"
    assert join(isolated_client, "joiner", public["community_id"]).json()["status"] == "active"
    assert join(isolated_client, "joiner", invite["community_id"]).json()["status"] == "pending"
    assert join(isolated_client, "joiner", private["community_id"]).status_code == 403

    approved = isolated_client.post(
        f"/api/communities/{invite['community_id']}/members/joiner/decide",
        headers=headers("join-owner"), json={"action": "approve"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "active"


def test_join_request_notifies_the_owner(isolated_client):
    invite = create_community(isolated_client, "notify-owner", name="Noticed", visibility="invite")
    join(isolated_client, "notify-joiner", invite["community_id"])
    notifications = isolated_client.get("/api/social/notifications", headers=headers("notify-owner")).json()
    entries = notifications.get("notifications", notifications) if isinstance(notifications, dict) else notifications
    assert any(entry.get("kind") == "community_join_request" for entry in entries)


def test_invited_users_join_immediately_and_banned_users_cannot(isolated_client):
    community = create_community(isolated_client, "inv-owner", name="Invite only", visibility="private")
    ensure_account("invited-user")
    invited = isolated_client.post(
        f"/api/communities/{community['community_id']}/invite",
        headers=headers("inv-owner"), json={"user_id": "invited-user"},
    )
    assert invited.status_code == 200, invited.text
    assert join(isolated_client, "invited-user", community["community_id"]).json()["status"] == "active"

    banned = isolated_client.post(
        f"/api/communities/{community['community_id']}/members/invited-user/decide",
        headers=headers("inv-owner"), json={"action": "ban"},
    )
    assert banned.status_code == 200
    assert join(isolated_client, "invited-user", community["community_id"]).status_code == 403


def test_roles_and_moderation_permissions(isolated_client):
    community = create_community(isolated_client, "role-owner", name="Role club")
    cid = community["community_id"]
    join(isolated_client, "mod-user", cid)
    join(isolated_client, "plain-user", cid)

    promote = isolated_client.put(f"/api/communities/{cid}/members/mod-user/role", headers=headers("role-owner"), json={"role": "moderator"})
    assert promote.status_code == 200
    assert isolated_client.put(f"/api/communities/{cid}/members/plain-user/role", headers=headers("mod-user"), json={"role": "moderator"}).status_code == 403

    description = isolated_client.put(f"/api/communities/{cid}", headers=headers("mod-user"), json={"description": "Moderated"})
    assert description.status_code == 200
    assert isolated_client.put(f"/api/communities/{cid}", headers=headers("mod-user"), json={"visibility": "private"}).status_code == 403
    assert isolated_client.put(f"/api/communities/{cid}", headers=headers("plain-user"), json={"description": "Nope"}).status_code == 403
    assert isolated_client.put(f"/api/communities/{cid}", headers=headers("role-owner"), json={"visibility": "private"}).status_code == 200

    assert isolated_client.delete(f"/api/communities/{cid}/members/plain-user", headers=headers("mod-user")).status_code == 200
    assert isolated_client.delete(f"/api/communities/{cid}/members/mod-user", headers=headers("mod-user")).status_code == 403


def test_posts_are_member_only_and_moderated(isolated_client):
    community = create_community(isolated_client, "post-owner", name="Post club")
    cid = community["community_id"]
    join(isolated_client, "poster", cid)
    join(isolated_client, "mod2", cid)
    isolated_client.put(f"/api/communities/{cid}/members/mod2/role", headers=headers("post-owner"), json={"role": "moderator"})

    outsider = isolated_client.post(f"/api/communities/{cid}/posts", headers=headers("outsider"), json={"body": "Hello?"})
    assert outsider.status_code == 403

    posted = isolated_client.post(f"/api/communities/{cid}/posts", headers=headers("poster"), json={"body": "First post"})
    assert posted.status_code == 201
    post_id = posted.json()["post_id"]
    listed = isolated_client.get(f"/api/communities/{cid}/posts", headers=headers("poster")).json()["posts"]
    assert listed[0]["post_id"] == post_id
    assert listed[0]["can_delete"] is True

    assert isolated_client.delete(f"/api/communities/{cid}/posts/{post_id}", headers=headers("mod2")).status_code == 200
    assert isolated_client.get(f"/api/communities/{cid}/posts", headers=headers("poster")).json()["posts"] == []


def test_member_list_is_private(isolated_client):
    community = create_community(isolated_client, "member-owner")
    cid = community["community_id"]
    assert isolated_client.get(f"/api/communities/{cid}/members", headers=headers("member-owner")).status_code == 200
    assert isolated_client.get(f"/api/communities/{cid}/members", headers=headers("member-outsider")).status_code == 403


def test_owner_cannot_leave_but_can_disband(isolated_client):
    community = create_community(isolated_client, "disband-owner")
    cid = community["community_id"]
    assert isolated_client.post(f"/api/communities/{cid}/leave", headers=headers("disband-owner")).status_code == 409
    assert isolated_client.delete(f"/api/communities/{cid}", headers=headers("other-user")).status_code == 403
    assert isolated_client.delete(f"/api/communities/{cid}", headers=headers("disband-owner")).status_code == 200
    assert isolated_client.get(f"/api/communities/{cid}", headers=headers("disband-owner")).status_code == 404


def test_members_can_leave(isolated_client):
    community = create_community(isolated_client, "leave-owner")
    cid = community["community_id"]
    join(isolated_client, "leaver", cid)
    assert isolated_client.post(f"/api/communities/{cid}/leave", headers=headers("leaver")).status_code == 200
    assert join(isolated_client, "leaver", cid).json()["status"] == "active"


def test_communities_are_isolated_between_owners(isolated_client):
    alice = create_community(isolated_client, "iso-alice", name="Alice club")
    bob = create_community(isolated_client, "iso-bob", name="Bob club")
    assert isolated_client.put(f"/api/communities/{alice['community_id']}", headers=headers("iso-bob"), json={"description": "hijack"}).status_code == 403
    assert isolated_client.delete(f"/api/communities/{alice['community_id']}", headers=headers("iso-bob")).status_code == 403
    mine = isolated_client.get("/api/communities", headers=headers("iso-alice")).json()["mine"]
    assert [c["community_id"] for c in mine] == [alice["community_id"]]
    assert bob["community_id"] not in {c["community_id"] for c in mine}


def test_community_events_governance_progress_and_participation(isolated_client):
    owner, member, other, outsider = "event-owner", "event-member", "event-other", "event-outsider"
    community = create_community(isolated_client, owner, name="Event Circle")
    community_id = community["community_id"]
    assert join(isolated_client, member, community_id).status_code == 200
    assert join(isolated_client, other, community_id).status_code == 200

    start = datetime.now(timezone.utc) + timedelta(hours=1)
    payload = {
        "title": "Open studio night", "description": "Bring a look.",
        "kind": "festival", "start_at": start.isoformat(),
        "end_at": (start + timedelta(hours=3)).isoformat(),
        "max_participants": 1,
    }
    assert isolated_client.post(f"/api/communities/{community_id}/events", headers=headers(outsider), json=payload).status_code == 403
    assert isolated_client.post(f"/api/communities/{community_id}/events", headers=headers(member), json=payload).status_code == 403
    created = isolated_client.post(f"/api/communities/{community_id}/events", headers=headers(owner), json=payload)
    assert created.status_code == 201, created.text
    event = created.json()
    event_id = event["event_id"]
    assert event["status"] == "scheduled"
    assert event["created_by"] == owner

    assert isolated_client.get(f"/api/communities/{community_id}/events", headers=headers(outsider)).status_code == 403
    listed = isolated_client.get(f"/api/communities/{community_id}/events", headers=headers(member)).json()
    assert [row["event_id"] for row in listed["events"]] == [event_id]

    joined = isolated_client.post(f"/api/communities/{community_id}/events/{event_id}/join", headers=headers(member)).json()
    assert joined["joined"] is True
    assert joined["current_participants"] == 1
    replayed = isolated_client.post(f"/api/communities/{community_id}/events/{event_id}/join", headers=headers(member)).json()
    assert replayed["replayed"] is True
    assert replayed["current_participants"] == 1
    assert isolated_client.post(f"/api/communities/{community_id}/events/{event_id}/join", headers=headers(other)).status_code == 409

    progress = isolated_client.get(f"/api/communities/{community_id}/progress", headers=headers(member)).json()
    assert progress["event_count"] == 1
    assert progress["member_count"] == 3
    assert progress["xp"] == 45
    assert progress["tier"] == "seed"
    assert progress["next_level_xp"] == 50

    assert isolated_client.post(f"/api/communities/{community_id}/events/{event_id}/leave", headers=headers(other)).status_code == 409
    assert isolated_client.post(f"/api/communities/{community_id}/events/{event_id}/leave", headers=headers(member)).status_code == 200
    assert isolated_client.post(f"/api/communities/{community_id}/events/{event_id}/join", headers=headers(other)).status_code == 200
    assert isolated_client.delete(f"/api/communities/{community_id}/events/{event_id}", headers=headers(member)).status_code == 403
    cancelled = isolated_client.delete(f"/api/communities/{community_id}/events/{event_id}", headers=headers(owner)).json()
    assert cancelled["status"] == "cancelled"
    assert isolated_client.post(f"/api/communities/{community_id}/events/{event_id}/join", headers=headers(member)).status_code == 409


def test_community_event_validation_isolation_and_visibility(isolated_client):
    owner = "event-val-owner"
    first = create_community(isolated_client, owner, name="First events")
    second = create_community(isolated_client, owner, name="Second events")
    private = create_community(isolated_client, owner, name="Private events", visibility="private")
    start = datetime.now(timezone.utc)
    base = {"title": "Valid event", "start_at": start.isoformat()}
    assert isolated_client.post(
        f"/api/communities/{first['community_id']}/events", headers=headers(owner),
        json={**base, "end_at": (start - timedelta(hours=1)).isoformat()},
    ).status_code == 422
    assert isolated_client.post(
        f"/api/communities/{first['community_id']}/events", headers=headers(owner),
        json={**base, "kind": "not-a-kind"},
    ).status_code == 422
    created = isolated_client.post(
        f"/api/communities/{first['community_id']}/events", headers=headers(owner), json=base,
    )
    assert created.status_code == 201, created.text
    event_id = created.json()["event_id"]
    assert isolated_client.post(
        f"/api/communities/{second['community_id']}/events/{event_id}/join", headers=headers(owner),
    ).status_code == 404

    assert isolated_client.get(
        f"/api/communities/{first['community_id']}/progress", headers=headers("event-stranger"),
    ).status_code == 200
    assert isolated_client.get(
        f"/api/communities/{private['community_id']}/progress", headers=headers("event-stranger"),
    ).status_code == 404
