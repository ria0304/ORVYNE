"""Creator discovery + moderation: public catalogue, publish validation and reports.

Only approved public creations are discoverable; publishing validates that a
destination has something in it; non-admins cannot moderate; creators cannot
report their own work; and approvals/rejections change discoverability.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import auth, config, database
from app.main import app
from auth_support import ensure_account


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path}/creation_discovery.db", future=True,
        connect_args={"check_same_thread": False},
    )
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(config, "ADMIN_USER_IDS", "moderator", raising=False)
    database.init_db()
    c = TestClient(app)
    yield c
    c.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def make_creation(client: TestClient, user: str, title: str, objects: list[dict]) -> str:
    created = client.post("/api/creations", headers=headers(user), json={
        "kind": "environment",
        "title": title,
        "data": {"objects": objects},
        "visibility": "private",
    })
    assert created.status_code == 201, created.text
    return created.json()["creation_id"]


def discover(client: TestClient, user: str, **params) -> dict:
    response = client.get("/api/creations/discover", headers=headers(user), params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_publish_requires_content_then_approval_before_discovery(client: TestClient):
    creator, visitor = "creator-a", "visitor-a"

    empty = client.post("/api/creations", headers=headers(creator), json={
        "kind": "environment", "title": "Empty shell", "data": {"objects": []},
    })
    assert empty.status_code == 201, empty.text
    empty_id = empty.json()["creation_id"]
    blocked = client.post(f"/api/creations/{empty_id}/publish", headers=headers(creator))
    assert blocked.status_code == 422, blocked.text

    creation_id = make_creation(client, creator, "Riverside Cafe", [
        {"asset_id": "furniture.table", "position": {"x": 0, "y": 0, "z": 0}},
    ])
    assert discover(client, visitor)["creations"] == []

    published = client.post(f"/api/creations/{creation_id}/publish", headers=headers(creator))
    assert published.status_code == 200, published.text
    assert published.json()["visibility"] == "public"
    assert published.json()["moderation_status"] == "unreviewed"
    # Public but unapproved: still not discoverable.
    assert discover(client, visitor)["creations"] == []

    forbidden = client.post(
        f"/api/creations/{creation_id}/moderate", headers=headers(visitor), json={"decision": "approve"},
    )
    assert forbidden.status_code == 403, forbidden.text

    approved = client.post(
        f"/api/creations/{creation_id}/moderate",
        headers=headers("moderator"),
        json={"decision": "approve"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["moderation_status"] == "approved"

    found = discover(client, visitor)
    assert [row["creation_id"] for row in found["creations"]] == [creation_id]
    assert found["creations"][0]["title"] == "Riverside Cafe"
    assert found["creations"][0]["role"] == "viewer"

    searched = discover(client, visitor, q="Riverside")
    assert [row["creation_id"] for row in searched["creations"]] == [creation_id]
    assert discover(client, visitor, q="nothing-matches")["creations"] == []


def test_rejection_hides_a_destination_again(client: TestClient):
    creator = "creator-b"
    creation_id = make_creation(client, creator, "Secret Club", [
        {"asset_id": "decor.lamp", "position": {"x": 1, "y": 0, "z": 1}},
    ])
    client.post(f"/api/creations/{creation_id}/publish", headers=headers(creator))
    client.post(
        f"/api/creations/{creation_id}/moderate",
        headers=headers("moderator"), json={"decision": "approve"},
    )
    assert discover(client, "visitor-b")["creations"]

    rejected = client.post(
        f"/api/creations/{creation_id}/moderate",
        headers=headers("moderator"), json={"decision": "reject", "reason": "unsafe layout"},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["visibility"] == "private"
    assert discover(client, "visitor-b")["creations"] == []


def test_reports_go_to_the_moderation_queue_and_not_self(client: TestClient):
    creator, visitor = "creator-c", "visitor-c"
    creation_id = make_creation(client, creator, "Reported Place", [
        {"asset_id": "decor.chair", "position": {"x": 0, "y": 0, "z": 2}},
    ])
    client.post(f"/api/creations/{creation_id}/publish", headers=headers(creator))

    self_report = client.post(
        f"/api/creations/{creation_id}/report", headers=headers(creator), json={"reason": "me"},
    )
    assert self_report.status_code == 422, self_report.text

    reported = client.post(
        f"/api/creations/{creation_id}/report",
        headers=headers(visitor),
        json={"category": "inappropriate", "reason": "bad content"},
    )
    assert reported.status_code == 200, reported.text
    assert reported.json()["success"] is True

    db = database.get_db_session()
    try:
        row = db.query(database.UserReport).filter_by(report_id=reported.json()["report_id"]).first()
        assert row is not None
        assert row.target_user_id == creator
        assert row.context["target_type"] == "creation"
        assert row.context["target_id"] == creation_id
    finally:
        db.close()


def test_discover_sorts_are_supported(client: TestClient):
    for sort in ("recent", "featured", "popular"):
        result = discover(client, "visitor-d", sort=sort)
        assert result["sort"] == sort
    bad = client.get("/api/creations/discover", headers=headers("visitor-d"), params={"sort": "bogus"})
    assert bad.status_code == 422, bad.text
