"""Multiplayer parties: membership, permissions, coordinated travel, group rewards."""

from __future__ import annotations

import pytest
import sqlalchemy
from app import auth, database, world_parties
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'parties.db'}",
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


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def create_party(client: TestClient, user: str, name: str = "Lantern Walkers") -> dict:
    response = client.post("/api/parties", headers=headers(user), json={"name": name})
    assert response.status_code == 200, response.text
    return response.json()["party"]


def invite_and_accept(client: TestClient, party_id: str, inviter: str, invitee: str) -> dict:
    ensure_account(invitee)
    sent = client.post(
        f"/api/parties/{party_id}/invite",
        headers=headers(inviter),
        json={"user_id": invitee},
    )
    assert sent.status_code == 200, sent.text
    invite_id = sent.json()["invite"]["invite_id"]
    accepted = client.post(
        f"/api/parties/invites/{invite_id}/respond",
        headers=headers(invitee),
        json={"accept": True},
    )
    assert accepted.status_code == 200, accepted.text
    return accepted.json()["party"]


def test_party_endpoints_require_authentication(isolated_client):
    assert isolated_client.get("/api/parties/me").status_code in (401, 403)
    assert isolated_client.post("/api/parties", json={"name": "Nope"}).status_code in (401, 403)
    assert isolated_client.post("/api/parties/pid/invite", json={"user_id": "x"}).status_code in (401, 403)


def test_create_invite_accept_decline_and_one_active_party(isolated_client):
    party = create_party(isolated_client, "alice")
    party_id = party["party_id"]
    assert party["leader_id"] == "alice"
    assert party["travel_state"] == "idle"
    assert [m["user_id"] for m in party["members"]] == ["alice"]

    # A player cannot create a second active party.
    duplicate = isolated_client.post("/api/parties", headers=headers("alice"), json={"name": "Duplicate"})
    assert duplicate.status_code == 409
    assert "already" in duplicate.json()["detail"].lower()

    assert isolated_client.post(
        f"/api/parties/{party_id}/invite", headers=headers("alice"), json={"user_id": "ghost"}
    ).status_code == 404
    assert isolated_client.post(
        f"/api/parties/{party_id}/invite", headers=headers("alice"), json={"user_id": "alice"}
    ).status_code == 422

    touched = invite_and_accept(isolated_client, party_id, "alice", "bob")
    assert [m["user_id"] for m in touched["members"]] == ["alice", "bob"]
    assert touched["members"][1]["role"] == "member"
    assert touched["members"][0]["display_name"]

    # The accepted invite is listed as consumed and the member cannot be re-invited.
    duplicate_invite = isolated_client.post(
        f"/api/parties/{party_id}/invite", headers=headers("alice"), json={"user_id": "bob"}
    )
    assert duplicate_invite.status_code == 409

    # Carol declines, then can be invited again (the persisted invite is reused).
    ensure_account("carol")
    sent = isolated_client.post(
        f"/api/parties/{party_id}/invite", headers=headers("bob"), json={"user_id": "carol"}
    )
    assert sent.status_code == 200
    invite_id = sent.json()["invite"]["invite_id"]
    me_carol = isolated_client.get("/api/parties/me", headers=headers("carol")).json()
    assert len(me_carol["invites"]) == 1
    assert me_carol["invites"][0]["inviter_id"] == "bob"
    assert me_carol["invites"][0]["inviter_name"]
    declined = isolated_client.post(
        f"/api/parties/invites/{invite_id}/respond",
        headers=headers("carol"),
        json={"accept": False},
    )
    assert declined.status_code == 200
    assert declined.json()["status"] == "declined"
    assert declined.json()["party"] is None
    assert isolated_client.get("/api/parties/me", headers=headers("carol")).json()["invites"] == []
    assert isolated_client.post(
        f"/api/parties/invites/{invite_id}/respond",
        headers=headers("carol"),
        json={"accept": True},
    ).status_code == 409

    resent = isolated_client.post(
        f"/api/parties/{party_id}/invite", headers=headers("bob"), json={"user_id": "carol"}
    )
    assert resent.status_code == 200
    assert resent.json()["invite"]["invite_id"] == invite_id
    accepted = isolated_client.post(
        f"/api/parties/invites/{invite_id}/respond",
        headers=headers("carol"),
        json={"accept": True},
    )
    assert accepted.status_code == 200
    assert [m["user_id"] for m in accepted.json()["party"]["members"]] == ["alice", "bob", "carol"]

    # Dave cannot accept someone else's invite or act on a party he is not in.
    ensure_account("dave")
    other = isolated_client.post(
        f"/api/parties/{party_id}/invite", headers=headers("alice"), json={"user_id": "dave"}
    ).json()["invite"]["invite_id"]
    assert isolated_client.post(
        f"/api/parties/invites/{other}/respond", headers=headers("carol"), json={"accept": True}
    ).status_code == 404
    assert isolated_client.get("/api/parties/me", headers=headers("dave")).json()["party"] is None
    assert isolated_client.post(
        f"/api/parties/{party_id}/travel",
        headers=headers("dave"),
        json={"destination_id": "orvyne-museum"},
    ).status_code == 403


def test_coordinated_travel_requires_ready_members_and_valid_token(isolated_client):
    alice = headers("alice")
    bob = headers("bob")
    party = create_party(isolated_client, "alice")
    party_id = party["party_id"]
    invite_and_accept(isolated_client, party_id, "alice", "bob")

    # Members cannot lead; invalid destinations are rejected.
    assert isolated_client.post(
        f"/api/parties/{party_id}/travel",
        headers=bob,
        json={"destination_id": "orvyne-museum"},
    ).status_code == 403
    assert isolated_client.post(
        f"/api/parties/{party_id}/travel",
        headers=alice,
        json={"destination_id": "not a destination"},
    ).status_code == 422

    proposed = isolated_client.post(
        f"/api/parties/{party_id}/travel",
        headers=alice,
        json={"destination_id": "orvyne-museum", "destination_kind": "interior"},
    )
    assert proposed.status_code == 200, proposed.text
    trip = proposed.json()["party"]
    travel_id = trip["travel_id"]
    assert travel_id.startswith("ptrv_")
    assert trip["destination_id"] == "orvyne-museum"
    assert trip["travel_state"] == "gathering"
    assert trip["members"][0]["travel_ready"] is True
    assert trip["members"][1]["travel_ready"] is False

    # Nobody may arrive until everyone is ready.
    early = isolated_client.post(
        f"/api/parties/{party_id}/travel/arrive",
        headers=alice,
        json={"travel_id": travel_id},
    )
    assert early.status_code == 409
    not_ready = isolated_client.post(
        f"/api/parties/{party_id}/travel/arrive",
        headers=bob,
        json={"travel_id": travel_id},
    )
    assert not_ready.status_code == 409

    # A stale token cannot ready or arrive on a newer plan.
    stale_ready = isolated_client.post(
        f"/api/parties/{party_id}/travel/ready",
        headers=bob,
        json={"ready": True, "travel_id": "ptrv_other"},
    )
    assert stale_ready.status_code == 409
    ready = isolated_client.post(
        f"/api/parties/{party_id}/travel/ready",
        headers=bob,
        json={"ready": True, "travel_id": travel_id},
    )
    assert ready.status_code == 200
    assert ready.json()["party"]["travel_state"] == "ready"
    unready = isolated_client.post(
        f"/api/parties/{party_id}/travel/ready",
        headers=bob,
        json={"ready": False, "travel_id": travel_id},
    )
    assert unready.status_code == 200
    assert unready.json()["party"]["travel_state"] == "gathering"
    again = isolated_client.post(
        f"/api/parties/{party_id}/travel/ready",
        headers=bob,
        json={"ready": True, "travel_id": travel_id},
    )
    assert again.json()["party"]["travel_state"] == "ready"

    bad_token = isolated_client.post(
        f"/api/parties/{party_id}/travel/arrive",
        headers=bob,
        json={"travel_id": "ptrv_wrong"},
    )
    assert bad_token.status_code == 409
    arrived_b = isolated_client.post(
        f"/api/parties/{party_id}/travel/arrive",
        headers=bob,
        json={"travel_id": travel_id},
    )
    assert arrived_b.status_code == 200, arrived_b.text
    arrival = arrived_b.json()
    assert arrival["arrived"] is True and arrival["already"] is False
    assert arrival["world_session"]["destination_id"] == "orvyne-museum"
    assert arrival["party"]["travel_state"] == "ready"
    assert {m["user_id"]: m["arrived"] for m in arrival["party"]["members"]} == {
        "alice": False,
        "bob": True,
    }

    # Repeated arrival is idempotent and does not double-record the session.
    repeat = isolated_client.post(
        f"/api/parties/{party_id}/travel/arrive",
        headers=bob,
        json={"travel_id": travel_id},
    )
    assert repeat.status_code == 200
    assert repeat.json()["already"] is True
    sessions = isolated_client.get("/api/world/sessions", headers=bob).json()
    assert sessions["active"] == "orvyne-museum"
    match = [s for s in sessions["sessions"] if s["destination_id"] == "orvyne-museum"]
    assert len(match) == 1 and match[0]["entered_count"] == 1

    arrived_a = isolated_client.post(
        f"/api/parties/{party_id}/travel/arrive",
        headers=alice,
        json={"travel_id": travel_id},
    )
    assert arrived_a.status_code == 200
    assert arrived_a.json()["party"]["travel_state"] == "arrived"

    # A cancelled/replaced plan invalidates old tokens.
    assert isolated_client.post(
        f"/api/parties/{party_id}/travel/cancel", headers=alice
    ).status_code == 200
    assert isolated_client.get("/api/parties/me", headers=alice).json()["party"]["travel_state"] == "idle"
    assert isolated_client.post(
        f"/api/parties/{party_id}/travel/arrive",
        headers=alice,
        json={"travel_id": travel_id},
    ).status_code == 409


def test_leave_promotes_next_member_and_disband_clears_everyone(isolated_client):
    party_id = create_party(isolated_client, "alice")["party_id"]
    invite_and_accept(isolated_client, party_id, "alice", "bob")
    invite_and_accept(isolated_client, party_id, "alice", "carol")

    assert isolated_client.post(
        f"/api/parties/{party_id}/kick", headers=headers("bob"), json={"user_id": "carol"}
    ).status_code == 403
    assert isolated_client.request(
        "DELETE", f"/api/parties/{party_id}", headers=headers("bob")
    ).status_code == 403
    assert isolated_client.post(
        f"/api/parties/{party_id}/promote", headers=headers("bob"), json={"user_id": "carol"}
    ).status_code == 403

    promoted = isolated_client.post(
        f"/api/parties/{party_id}/promote",
        headers=headers("alice"),
        json={"user_id": "bob"},
    )
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["party"]["leader_id"] == "bob"
    assert {m["user_id"]: m["role"] for m in promoted.json()["party"]["members"]}["alice"] == "member"

    # The former leader cannot kick; the new leader can.
    assert isolated_client.post(
        f"/api/parties/{party_id}/kick", headers=headers("alice"), json={"user_id": "carol"}
    ).status_code == 403
    kicked = isolated_client.post(
        f"/api/parties/{party_id}/kick", headers=headers("bob"), json={"user_id": "carol"}
    )
    assert kicked.status_code == 200
    assert [m["user_id"] for m in kicked.json()["party"]["members"]] == ["alice", "bob"]
    assert isolated_client.get("/api/parties/me", headers=headers("carol")).json()["party"] is None

    # If the leader leaves, leadership passes to the next member.
    left_leader = isolated_client.post(f"/api/parties/{party_id}/leave", headers=headers("bob"))
    assert left_leader.status_code == 200
    assert left_leader.json()["disbanded"] is False
    remaining = left_leader.json()["party"]
    assert remaining["leader_id"] == "alice"
    assert remaining["members"][0]["role"] == "leader"
    assert remaining["members"][0]["user_id"] == "alice"

    # The last member leaving disbands the party and cancels invites.
    ensure_account("dave")
    pending = isolated_client.post(
        f"/api/parties/{party_id}/invite", headers=headers("alice"), json={"user_id": "dave"}
    )
    assert pending.status_code == 200
    left_last = isolated_client.post(f"/api/parties/{party_id}/leave", headers=headers("alice"))
    assert left_last.status_code == 200
    assert left_last.json()["disbanded"] is True
    assert left_last.json()["party"] is None
    assert isolated_client.get("/api/parties/me", headers=headers("dave")).json()["invites"] == []
    assert isolated_client.get("/api/parties/me", headers=headers("alice")).json()["party"] is None

    # Disbanding an active party removes all memberships at once.
    fresh = create_party(isolated_client, "erin")
    invite_and_accept(isolated_client, fresh["party_id"], "erin", "frank")
    disbanded = isolated_client.delete(f"/api/parties/{fresh['party_id']}", headers=headers("erin"))
    assert disbanded.status_code == 200
    assert disbanded.json()["disbanded"] is True
    assert isolated_client.get("/api/parties/me", headers=headers("frank")).json()["party"] is None


def test_shared_activity_party_reward_is_idempotent_and_requires_two_members(isolated_client):
    party_id = create_party(isolated_client, "alice")["party_id"]
    invite_and_accept(isolated_client, party_id, "alice", "bob")
    ensure_account("carol")
    ensure_account("dave")

    # A party member paired with a non-member earns no party bonus.
    none = world_parties.settle_shared_activity_rewards("act-solo", "dance_circle", ["alice", "carol"])
    assert none["awarded"] == []

    first = world_parties.settle_shared_activity_rewards("act-1", "dance_circle", ["alice", "bob", "carol"])
    assert {r["user_id"] for r in first["awarded"]} == {"alice", "bob"}
    assert all(r["party_id"] == party_id for r in first["awarded"])
    assert all(r["xp"] == world_parties.PARTY_XP_REWARD for r in first["awarded"])
    assert all(r["credits"] == world_parties.PARTY_CREDIT_REWARD for r in first["awarded"])

    db = database.get_db_session()
    try:
        for uid in ("alice", "bob"):
            events = (
                db.query(database.ProgressionEvent)
                .filter_by(user_id=uid, source_kind="party_activity_completed")
                .all()
            )
            assert len(events) == 1
            txns = (
                db.query(database.MallTransactions)
                .filter_by(user_id=uid, type="party_bonus")
                .all()
            )
            assert len(txns) == 1
            assert txns[0].amount == world_parties.PARTY_CREDIT_REWARD
    finally:
        db.close()

    # A reconnect/retry neither duplicates rewards nor reports fresh awards.
    replay = world_parties.settle_shared_activity_rewards("act-1", "dance_circle", ["alice", "bob"])
    assert all(r["xp"] == 0 and r["credits"] == 0 for r in replay["awarded"])
    db = database.get_db_session()
    try:
        assert db.query(database.ProgressionEvent).filter_by(source_kind="party_activity_completed").count() == 2
        assert db.query(database.MallTransactions).filter_by(type="party_bonus").count() == 2
    finally:
        db.close()
