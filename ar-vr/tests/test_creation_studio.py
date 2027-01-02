"""Phase 6 creator studio, versions, permissions and marketplace tests."""

from __future__ import annotations

import pytest
import sqlalchemy
from app import auth, creation_studio, database
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

SCENE = {
    "theme": "coastal",
    "lighting": {"preset": "evening", "intensity": 1.2},
    "objects": [
        {
            "asset_id": "sofa-modern",
            "position": {"x": 1, "y": 0, "z": 2},
            "rotation": {"x": 0, "y": 90, "z": 0},
            "scale": {"x": 1, "y": 1, "z": 1},
            "color": "#aabbcc",
        }
    ],
    "vegetation": ["palm-01"],
}


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'studio.db'}",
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


def create(client, headers, **overrides):
    body = {"kind": "environment", "title": "Seaside studio", "description": "A calm studio", "data": SCENE, "visibility": "private", **overrides}
    response = client.post("/api/creations", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_create_and_read_creation(isolated_client):
    headers = auth_headers("creator-a")
    creation = create(isolated_client, headers)
    assert creation["current_version"] == 1
    assert creation["data"]["theme"] == "coastal"

    fetched = isolated_client.get(f"/api/creations/{creation['creation_id']}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["title"] == "Seaside studio"
    assert fetched.json()["data"]["objects"][0]["asset_id"] == "sofa-modern"


def test_embedded_data_urls_are_rejected(isolated_client):
    headers = auth_headers("creator-a")
    response = isolated_client.post(
        "/api/creations",
        headers=headers,
        json={"kind": "environment", "title": "Upload", "data": {"objects": [{"asset_id": "sofa", "label": "data:image/png;base64,AAAA"}]}},
    )
    assert response.status_code == 422


def test_unsupported_scene_fields_are_rejected(isolated_client):
    headers = auth_headers("creator-a")
    response = isolated_client.post(
        "/api/creations",
        headers=headers,
        json={"kind": "environment", "title": "Script", "data": {"objects": [], "script": "alert(1)"}},
    )
    assert response.status_code == 422


def test_edit_creates_versions_and_restore(isolated_client):
    headers = auth_headers("creator-a")
    creation = create(isolated_client, headers)
    cid = creation["creation_id"]
    edited = isolated_client.put(
        f"/api/creations/{cid}",
        headers=headers,
        json={"title": "Seaside studio v2", "data": {**SCENE, "theme": "tropical"}, "note": "Changed theme"},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["current_version"] == 2

    versions = isolated_client.get(f"/api/creations/{cid}/versions", headers=headers).json()["versions"]
    assert [item["version"] for item in versions] == [2, 1]

    restored = isolated_client.post(f"/api/creations/{cid}/versions/1/restore", headers=headers)
    assert restored.status_code == 200
    assert restored.json()["current_version"] == 3
    assert restored.json()["data"]["theme"] == "coastal"


def test_collaborator_permissions(isolated_client):
    owner = auth_headers("creator-a")
    editor = auth_headers("creator-b")
    outsider = auth_headers("creator-c")
    creation = create(isolated_client, owner)
    cid = creation["creation_id"]

    assert isolated_client.get(f"/api/creations/{cid}", headers=outsider).status_code == 403

    invited = isolated_client.post(
        f"/api/creations/{cid}/collaborators",
        headers=owner,
        json={"user_id": "creator-b", "role": "editor"},
    )
    assert invited.status_code == 200, invited.text

    assert isolated_client.get(f"/api/creations/{cid}", headers=editor).status_code == 200
    saved = isolated_client.put(f"/api/creations/{cid}", headers=editor, json={"description": "Edited by collaborator"})
    assert saved.status_code == 200

    assert isolated_client.delete(f"/api/creations/{cid}", headers=editor).status_code == 403
    removed = isolated_client.delete(f"/api/creations/{cid}/collaborators/creator-b", headers=owner)
    assert removed.status_code == 200
    assert isolated_client.get(f"/api/creations/{cid}", headers=editor).status_code == 403


def test_marketplace_publish_moderate_buy_review_and_wishlist(isolated_client, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "market-admin")
    seller = auth_headers("creator-a")
    buyer = auth_headers("creator-b")
    admin = auth_headers("market-admin")
    creation = create(isolated_client, seller, visibility="public")

    listing = isolated_client.post(
        "/api/marketplace/listings",
        headers=seller,
        json={"creation_id": creation["creation_id"], "category": "home-designs", "price_credits": 25},
    )
    assert listing.status_code == 201, listing.text
    listing_id = listing.json()["listing_id"]
    assert listing.json()["status"] == "pending_review"

    assert isolated_client.get("/api/marketplace/listings", headers=buyer).json()["total"] == 0

    approved = isolated_client.post(
        f"/api/marketplace/listings/{listing_id}/moderate",
        headers=admin,
        json={"decision": "approve", "reason": "Looks good"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "active"

    search = isolated_client.get("/api/marketplace/listings?category=home-designs", headers=buyer).json()
    assert search["total"] == 1

    wish = isolated_client.post(f"/api/marketplace/listings/{listing_id}/wishlist", headers=buyer)
    assert wish.status_code == 200
    assert isolated_client.get("/api/marketplace/wishlist", headers=buyer).json()["listings"][0]["listing_id"] == listing_id

    wallet_before = isolated_client.get("/api/mall/wallet", headers=seller)
    purchase = isolated_client.post(f"/api/marketplace/listings/{listing_id}/purchase", headers=buyer)
    assert purchase.status_code == 200, purchase.text
    assert purchase.json()["price_credits"] == 25
    wallet_after = isolated_client.get("/api/mall/wallet", headers=seller)
    if wallet_before.status_code == 200 and wallet_after.status_code == 200:
        assert wallet_after.json()["wallet"]["credits"] == wallet_before.json()["wallet"]["credits"] + 25

    review = isolated_client.post(
        f"/api/marketplace/listings/{listing_id}/reviews",
        headers=buyer,
        json={"rating": 5, "body": "Lovely studio"},
    )
    assert review.status_code == 200, review.text
    detail = isolated_client.get(f"/api/marketplace/listings/{listing_id}", headers=buyer).json()
    assert detail["rating"] == 5.0
    assert detail["review_count"] == 1
    assert detail["purchased"] is True

    assert isolated_client.post(f"/api/marketplace/listings/{listing_id}/purchase", headers=buyer).status_code == 409
    assert isolated_client.get(f"/api/creations/{creation['creation_id']}", headers=buyer).status_code == 200


def test_non_buyer_cannot_review(isolated_client):
    headers = auth_headers("creator-a")
    creation = create(isolated_client, headers)
    listing = isolated_client.post(
        "/api/marketplace/listings",
        headers=headers,
        json={"creation_id": creation["creation_id"], "category": "artwork", "price_credits": 5},
    )
    listing_id = listing.json()["listing_id"]
    response = isolated_client.post(
        f"/api/marketplace/listings/{listing_id}/reviews",
        headers=headers,
        json={"rating": 4},
    )
    assert response.status_code == 403


def _approved_listing(client, seller, admin, creation_id, price=25):
    listing = client.post(
        "/api/marketplace/listings",
        headers=seller,
        json={"creation_id": creation_id, "category": "artwork", "price_credits": price},
    )
    listing_id = listing.json()["listing_id"]
    approved = client.post(
        f"/api/marketplace/listings/{listing_id}/moderate",
        headers=admin,
        json={"decision": "approve"},
    )
    assert approved.status_code == 200, approved.text
    return listing_id


def test_listing_report_enters_the_existing_moderation_queue(isolated_client, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "market-admin")
    seller = auth_headers("creator-a")
    buyer = auth_headers("creator-b")
    admin = auth_headers("market-admin")
    creation = create(isolated_client, seller)
    listing_id = _approved_listing(isolated_client, seller, admin, creation["creation_id"])

    report = isolated_client.post(
        f"/api/marketplace/listings/{listing_id}/report",
        headers=buyer,
        json={"category": "copyright", "reason": "This copies my design"},
    )
    assert report.status_code == 200, report.text
    report_id = report.json()["report_id"]

    db = database.get_db_session()
    try:
        row = db.query(database.UserReport).filter_by(report_id=report_id).one()
        assert row.target_user_id == "creator-a"
        assert row.context["target_type"] == "marketplace_listing"
        assert row.context["target_id"] == listing_id
    finally:
        db.close()

    queue = isolated_client.get("/api/moderation/reports?status=open", headers=admin)
    assert queue.status_code == 200
    assert any(item["report_id"] == report_id for item in queue.json()["reports"])


def test_blocked_creator_is_hidden_and_cannot_be_bought(isolated_client, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "market-admin")
    seller = auth_headers("creator-a")
    buyer = auth_headers("creator-b")
    admin = auth_headers("market-admin")
    creation = create(isolated_client, seller)
    listing_id = _approved_listing(isolated_client, seller, admin, creation["creation_id"])

    db = database.get_db_session()
    try:
        db.add(database.UserBlock(blocker_id="creator-b", blocked_id="creator-a"))
        db.commit()
    finally:
        db.close()

    search = isolated_client.get("/api/marketplace/listings", headers=buyer).json()
    assert search["total"] == 0
    assert isolated_client.get(f"/api/marketplace/listings/{listing_id}", headers=buyer).status_code == 404
    assert isolated_client.post(f"/api/marketplace/listings/{listing_id}/purchase", headers=buyer).status_code == 403


def test_venue_creations_are_filtered_and_user_scoped(isolated_client):
    owner = auth_headers("creator-a")
    other = auth_headers("creator-b")
    museum = create(isolated_client, owner, venue_id="orvyne-museum", title="Museum overlay")
    create(isolated_client, owner, venue_id="wellness-centre", title="Wellness overlay")

    listed = isolated_client.get("/api/creations?venue_id=orvyne-museum", headers=owner).json()["creations"]
    assert [item["creation_id"] for item in listed] == [museum["creation_id"]]
    assert listed[0]["venue_id"] == "orvyne-museum"

    others = isolated_client.get("/api/creations?venue_id=orvyne-museum", headers=other).json()["creations"]
    assert others == []
    assert isolated_client.get(f"/api/creations/{museum['creation_id']}", headers=other).status_code == 403

    invited = isolated_client.post(
        f"/api/creations/{museum['creation_id']}/collaborators",
        headers=owner,
        json={"user_id": "creator-b", "role": "editor"},
    )
    assert invited.status_code == 200, invited.text
    assert listed[0]["role"] == "owner"
    shared = isolated_client.get("/api/creations?venue_id=orvyne-museum", headers=other).json()["creations"]
    assert [item["creation_id"] for item in shared] == [museum["creation_id"]]
    assert shared[0]["role"] == "editor"


def test_stale_editor_cannot_overwrite_a_newer_version(isolated_client):
    owner = auth_headers("creator-a")
    creation = create(isolated_client, owner)
    cid = creation["creation_id"]
    first = isolated_client.put(f"/api/creations/{cid}", headers=owner, json={"description": "first save", "base_version": 1})
    assert first.status_code == 200, first.text
    assert first.json()["current_version"] == 2

    stale = isolated_client.put(f"/api/creations/{cid}", headers=owner, json={"description": "stale save", "base_version": 1})
    assert stale.status_code == 409
    assert "version 2" in stale.json()["detail"]

    fresh = isolated_client.put(f"/api/creations/{cid}", headers=owner, json={"description": "fresh save", "base_version": 2})
    assert fresh.status_code == 200
    assert fresh.json()["current_version"] == 3


def test_scene_preview_summarises_the_scene(isolated_client):
    headers = auth_headers("creator-a")
    creation = create(isolated_client, headers)

    preview = isolated_client.get(f"/api/creations/{creation['creation_id']}/preview", headers=headers)
    assert preview.status_code == 200, preview.text
    payload = preview.json()
    assert payload["theme"] == "coastal"
    assert payload["lighting"]["preset"] == "evening"
    assert payload["object_count"] == 1
    assert payload["objects"][0]["asset_id"] == "sofa-modern"
    assert payload["version"] == creation["current_version"]

    other = auth_headers("creator-b")
    assert isolated_client.get(f"/api/creations/{creation['creation_id']}/preview", headers=other).status_code == 403


def test_approved_creation_integrates_into_a_destination(isolated_client, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "studio-admin")
    owner = auth_headers("creator-a")
    admin = auth_headers("studio-admin")
    creation = create(isolated_client, owner)
    cid = creation["creation_id"]

    early = isolated_client.post(f"/api/creations/{cid}/integrate", headers=owner, json={"destination_id": "orvyne-museum"})
    assert early.status_code == 409

    assert isolated_client.post(f"/api/creations/{cid}/publish", headers=owner).status_code == 200
    approved = isolated_client.post(f"/api/creations/{cid}/moderate", headers=admin, json={"decision": "approve", "reason": "Looks good"})
    assert approved.status_code == 200, approved.text

    integrated = isolated_client.post(f"/api/creations/{cid}/integrate", headers=owner, json={"destination_id": "orvyne-museum"})
    assert integrated.status_code == 200, integrated.text
    assert integrated.json()["venue_id"] == "orvyne-museum"

    visitor = auth_headers("creator-b")
    listed = isolated_client.get("/api/destinations/orvyne-museum/creations", headers=visitor).json()["creations"]
    assert [item["creation_id"] for item in listed] == [cid]
    # The destination filter of discovery sees the same integrated place.
    discovered = isolated_client.get("/api/creations/discover?venue_id=orvyne-museum", headers=visitor).json()
    assert [item["creation_id"] for item in discovered["creations"]] == [cid]


def test_creator_reputation_summarises_published_work(isolated_client):
    headers = auth_headers("creator-a")
    create(isolated_client, headers)
    reputation = isolated_client.get("/api/creators/creator-a", headers=headers)
    assert reputation.status_code == 200, reputation.text
    payload = reputation.json()
    assert payload["user_id"] == "creator-a"
    assert payload["creation_count"] == 1
    assert payload["published_creations"] == 0
    assert payload["tier"] == "newcomer"


def test_creation_like_is_idempotent_and_blocks_self_likes(isolated_client, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "like-admin")
    creator = auth_headers("like-creator")
    liker = auth_headers("like-fan")
    admin = auth_headers("like-admin")
    creation = create(isolated_client, creator)
    cid = creation["creation_id"]

    denied = isolated_client.post(f"/api/creations/{cid}/like", headers=liker)
    assert denied.status_code == 403

    publish = isolated_client.post(f"/api/creations/{cid}/publish", headers=creator)
    assert publish.status_code == 200, publish.text
    approve = isolated_client.post(f"/api/creations/{cid}/moderate", headers=admin, json={"decision": "approve"})
    assert approve.status_code == 200, approve.text

    self_like = isolated_client.post(f"/api/creations/{cid}/like", headers=creator)
    assert self_like.status_code == 400

    first = isolated_client.post(f"/api/creations/{cid}/like", headers=liker)
    assert first.status_code == 200, first.text
    assert first.json()["total_likes"] == 1

    second = isolated_client.post(f"/api/creations/{cid}/like", headers=liker)
    assert second.status_code == 200, second.text
    assert second.json()["total_likes"] == 1

    profile = isolated_client.get("/api/creators/like-creator", headers=admin)
    assert profile.status_code == 200, profile.text
    assert profile.json()["total_likes"] == 1


def test_record_creation_sale_increments_total_sales(db_session):
    creation = database.Creations(
        creation_id="cr_sale_test",
        creator_id="seller",
        kind="object",
        title="Sale test",
        data={"objects": []},
        visibility="private",
        moderation_status="unreviewed",
    )
    db_session.add(creation)
    db_session.commit()

    assert creation_studio.record_creation_sale(db_session, "seller", "buyer", "cr_sale_test", 10) is True
    profile = db_session.query(database.CreatorProfiles).filter_by(user_id="seller").one()
    assert profile.total_sales == 1

    assert creation_studio.record_creation_sale(db_session, "seller", "seller", "cr_sale_test", 10) is False
    assert creation_studio.record_creation_sale(db_session, "seller", "buyer", "missing", 10) is False
