"""Tests for collaborative community projects and governance proposals (Phase D)."""

from __future__ import annotations

from auth_support import ensure_account
from fastapi.testclient import TestClient

from app import auth
from app.main import app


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
