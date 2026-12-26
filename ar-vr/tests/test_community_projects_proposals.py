"""Tests for collaborative community projects and governance proposals (Phase D)."""

from __future__ import annotations

from app import auth
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient


def _headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def test_community_projects_and_governance_proposals():
    client = TestClient(app)
    owner = _headers("comm_owner_p2")
    member = _headers("comm_member_p2")

    created = client.post(
        "/api/communities",
        headers=owner,
        json={"name": "Atelier Guild", "description": "Designers & builders", "category": "fashion", "visibility": "public"},
    )
    assert created.status_code == 201
    cid = created.json()["community_id"]

    joined = client.post(f"/api/communities/{cid}/join", headers=member)
    assert joined.status_code == 200

    # Collaborative project
    proj = client.post(
        f"/api/communities/{cid}/projects",
        headers=owner,
        json={"title": "Build Community Runway", "description": "Shared hall", "goal_points": 50},
    )
    assert proj.status_code == 201
    pid = proj.json()["project_id"]

    c1 = client.post(f"/api/communities/{cid}/projects/{pid}/contribute", headers=member, json={"points": 25})
    assert c1.status_code == 200
    assert c1.json()["status"] == "active"

    c2 = client.post(f"/api/communities/{cid}/projects/{pid}/contribute", headers=owner, json={"points": 30})
    assert c2.status_code == 200
    assert c2.json()["status"] == "completed"

    progress = client.get(f"/api/communities/{cid}/progress", headers=owner).json()
    assert progress["xp"] >= 20 + 25  # members + completed project reward

    # Governance proposal & voting
    prop = client.post(
        f"/api/communities/{cid}/proposals",
        headers=member,
        json={"title": "Host weekly Friday runway", "kind": "event"},
    )
    assert prop.status_code == 201
    prop_id = prop.json()["proposal_id"]

    v1 = client.post(f"/api/communities/{cid}/proposals/{prop_id}/vote", headers=member, json={"vote": "yes"})
    assert v1.status_code == 200
    assert v1.json()["yes_votes"] == 1

    v2 = client.post(f"/api/communities/{cid}/proposals/{prop_id}/vote", headers=owner, json={"vote": "yes"})
    assert v2.status_code == 200
    assert v2.json()["yes_votes"] == 2

    resolved = client.post(f"/api/communities/{cid}/proposals/{prop_id}/resolve", headers=owner)
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "passed"


def test_completed_project_marks_the_world_and_rewards_once():
    from app import communities as community_service
    from app import database

    client = TestClient(app)
    owner = _headers("comm_world_owner")
    member = _headers("comm_world_member")
    cid = client.post("/api/communities", headers=owner, json={"name": "World Builders"}).json()["community_id"]
    assert client.post(f"/api/communities/{cid}/join", headers=member).status_code == 200
    pid = client.post(
        f"/api/communities/{cid}/projects", headers=owner,
        json={"title": "Restore the plaza fountain", "goal_points": 10},
    ).json()["project_id"]

    done = client.post(f"/api/communities/{cid}/projects/{pid}/contribute", headers=member, json={"points": 10})
    assert done.status_code == 200, done.text
    body = done.json()
    assert body["status"] == "completed"
    effect = body["world_effect"]
    assert effect["members_recorded"] >= 2
    member_user_id = "comm_world_member"
    assert effect["contributor_rewards"][member_user_id] > 0

    db = database.get_db_session()
    try:
        mark = db.query(database.InteractiveObjectStates).filter_by(
            user_id=f"shared:{effect['location_id']}", object_key=effect["object_key"],
        ).one()
        assert mark.state["project_id"] == pid
        world = db.query(database.WorldStates).filter_by(user_id=member_user_id).one()
        assert any(hint.get("project_id") == pid for hint in world.event_hints)

        # A retry of the settlement replays instead of paying twice.
        row = db.query(database.CommunityProjects).filter_by(project_id=pid).one()
        replay = community_service.settle_project(db, row)
        db.commit()
        assert all(amount == 0 for amount in replay["contributor_rewards"].values())
    finally:
        db.close()


def test_passed_proposals_are_enacted():
    client = TestClient(app)
    owner = _headers("comm_enact_owner")
    member = _headers("comm_enact_member")
    cid = client.post("/api/communities", headers=owner, json={"name": "Enactment Guild"}).json()["community_id"]
    assert client.post(f"/api/communities/{cid}/join", headers=member).status_code == 200

    def pass_proposal(title: str, kind: str) -> dict:
        prop = client.post(
            f"/api/communities/{cid}/proposals", headers=member,
            json={"title": title, "kind": kind},
        )
        assert prop.status_code == 201, prop.text
        proposal_id = prop.json()["proposal_id"]
        assert client.post(
            f"/api/communities/{cid}/proposals/{proposal_id}/vote", headers=owner, json={"vote": "yes"},
        ).status_code == 200
        resolved = client.post(f"/api/communities/{cid}/proposals/{proposal_id}/resolve", headers=owner)
        assert resolved.status_code == 200, resolved.text
        assert resolved.json()["status"] == "passed"
        return resolved.json()

    rule = pass_proposal("Quiet hours after 10pm", "rule")
    assert rule["enacted"]["kind"] == "rule"
    detail = client.get(f"/api/communities/{cid}", headers=owner).json()
    assert "Quiet hours after 10pm" in detail["rules"]

    project = pass_proposal("Build a community stage", "project")
    assert project["enacted"]["kind"] == "project"
    projects = client.get(f"/api/communities/{cid}/projects", headers=owner).json()["projects"]
    assert project["enacted"]["project_id"] in {row["project_id"] for row in projects}

    event = pass_proposal("Weekly meetup", "event")
    assert event["enacted"]["kind"] == "event"
    events = client.get(f"/api/communities/{cid}/events", headers=owner).json()["events"]
    assert event["enacted"]["event_id"] in {row["event_id"] for row in events}

    hq = pass_proposal("Establish a headquarters", "hq")
    assert hq["enacted"]["kind"] == "hq"
    assert hq["enacted"]["object_key"].startswith("community:")
