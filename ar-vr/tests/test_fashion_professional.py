"""Fashion professional layer: licences, awards, agencies, styling, media, auctions.

Covers the roadmap items that used to be partial: design licensing, awards and
career reward items, modelling agencies, dedicated styling requests,
influencer analytics and livestreams, NPC-run fashion businesses, event
auctions and stolen-account purchase holds.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from app import auth, database, mall
from app.main import app
from app.models.accounts import Permission
from app.services import inventory_service
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'fashion-professional.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    test_client = TestClient(app)
    yield test_client
    test_client.close()
    engine.dispose()


def hdrs(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def item(item_id: str, category: str = "top", slot: str | None = None) -> dict:
    data = {"item_id": item_id, "name": item_id, "category": category, "color": "#112233"}
    if slot:
        data["slot"] = slot
    return data


def grant_item(user_id: str, item_id: str, *, category: str = "outerwear", price: int = 100) -> None:
    session = database.SessionLocal()
    try:
        inventory_service.grant(
            session, user_id, item_id=item_id, source="mall", kind="garment", name=item_id,
            appearance={"category": category, "color": "#112233"},
            details={"price": price}, transaction_id=f"pro-test:{user_id}:{item_id}",
        )
        session.commit()
    finally:
        session.close()


def fund_wallet(user_id: str, credits: int = 5000) -> None:
    session = database.SessionLocal()
    try:
        row = session.query(database.MallWallets).filter_by(user_id=user_id).first()
        if row is None:
            row = database.MallWallets(
                user_id=user_id, credits=credits, currency="ORV",
                stock=dict(mall.INITIAL_STOCK), owned={}, version=0,
            )
            session.add(row)
            session.flush()
            session.add(database.MallTransactions(
                user_id=user_id, wallet_id=row.id, type="initial_allocation",
                amount=credits, balance_after=credits, currency="ORV",
                description="Test seed", created_at=datetime.now(timezone.utc),
            ))
        else:
            row.credits = credits
        session.commit()
    finally:
        session.close()


def make_admin(user_id: str) -> None:
    session = database.SessionLocal()
    try:
        session.add(Permission(
            resource_type="system", resource_id="*",
            grantee_user_id=user_id, role="administrator",
        ))
        session.commit()
    finally:
        session.close()


def owned_ids(client: TestClient, headers: dict) -> set[str]:
    return {row["item_id"] for row in client.get("/api/inventory", headers=headers).json()["items"]}


# ── Auth and licensing ──────────────────────────────────────────────────


def test_professional_writes_require_authentication(client: TestClient):
    assert client.post("/api/fashion/licences", json={}).status_code == 401
    assert client.post("/api/fashion/agencies", json={"name": "No auth"}).status_code == 401
    assert client.get("/api/fashion/agencies").status_code == 200


def test_design_licensing_scopes_and_revocation(client: TestClient):
    owner = hdrs("lic-owner")
    hdrs("lic-buyer")
    hdrs("lic-buyer-2")
    grant_item("lic-owner", "mall:lic-jacket")
    design = client.post("/api/fashion/designs", headers=owner, json={
        "item_id": "mall:lic-jacket", "name": "Gold work", "fields": {"color": "#c8a24a"},
    }).json()["design"]

    first = client.post("/api/fashion/licences", headers=owner, json={
        "design_id": design["design_id"], "licensee_id": "lic-buyer",
        "scope": "personal", "royalty_percent": 10,
    })
    assert first.status_code == 200, first.text
    licence = first.json()["licence"]
    assert licence["scope"] == "personal"
    assert licence["royalty_percent"] == 10
    assert licence["terms"]["attribution_required"] is True

    duplicate = client.post("/api/fashion/licences", headers=owner, json={
        "design_id": design["design_id"], "licensee_id": "lic-buyer", "scope": "personal",
    })
    assert duplicate.status_code == 409

    second = client.post("/api/fashion/licences", headers=owner, json={
        "design_id": design["design_id"], "licensee_id": "lic-buyer-2", "scope": "commercial",
    })
    assert second.status_code == 200
    exclusive = client.post("/api/fashion/licences", headers=owner, json={
        "design_id": design["design_id"], "licensee_id": "lic-buyer", "scope": "exclusive",
    })
    assert exclusive.status_code == 409

    listed = client.get("/api/fashion/licences", headers=owner).json()["licences"]
    assert len(listed) == 2
    assert client.get("/api/fashion/licences", headers=hdrs("lic-buyer")).json()["licences"][0]["licensee_id"] == "lic-buyer"

    revoked = client.delete(f"/api/fashion/licences/{licence['licence_id']}", headers=owner).json()["licence"]
    assert revoked["status"] == "revoked"
    assert client.delete(f"/api/fashion/licences/{licence['licence_id']}", headers=owner).status_code == 409


# ── Awards and career rewards ──────────────────────────────────────────


def test_awards_require_authority_and_are_unique(client: TestClient):
    make_admin("award-admin")
    admin = hdrs("award-admin")
    hdrs("award-winner")
    payload = {
        "recipient_id": "award-winner", "title": "Designer of the Year",
        "category": "design", "year": 2026,
    }
    created = client.post("/api/fashion/awards", headers=admin, json=payload)
    assert created.status_code == 200, created.text
    assert created.json()["award"]["rank"] == 1
    assert client.post("/api/fashion/awards", headers=admin, json=payload).status_code == 409

    listed = client.get("/api/fashion/awards/award-winner").json()["awards"]
    assert listed[0]["title"] == "Designer of the Year"

    unauthorised = client.post("/api/fashion/awards", headers=hdrs("award-winner"), json={
        **payload, "title": "Self-award",
    })
    assert unauthorised.status_code == 403


def test_career_reward_items_are_rank_gated_and_idempotent(client: TestClient):
    headers = hdrs("reward-a")
    client.get("/api/fashion/careers/designer", headers=headers)
    assert client.post("/api/fashion/careers/designer/rewards/claim", headers=headers).status_code == 409

    client.post("/api/fashion/careers/designer/xp", headers=headers, json={"amount": 150})
    table = client.get("/api/fashion/careers/designer/rewards").json()
    assert len(table["rewards"]) == 3

    claimed = client.post("/api/fashion/careers/designer/rewards/claim", headers=headers).json()
    assert claimed["rank"] == "professional"
    assert claimed["reward"]["item_id"] == "career:designer:professional"
    assert "career:designer:professional" in owned_ids(client, headers)
    assert client.post("/api/fashion/careers/designer/rewards/claim", headers=headers).status_code == 409


# ── Modelling agencies ────────────────────────────────────────────────


def test_modelling_agency_application_review_and_booking(client: TestClient):
    owner = hdrs("agn-owner")
    model = hdrs("agn-model")
    agency = client.post("/api/fashion/agencies", headers=owner, json={
        "name": "North Light Models", "commission": 20,
    }).json()["agency"]
    agency_id = agency["agency_id"]

    application = client.post(f"/api/fashion/agencies/{agency_id}/apply", headers=model, json={
        "portfolio": {"looks": ["editorial-1", "runway-2"], "experience": "2 seasons"},
    }).json()["application"]
    assert application["status"] == "pending"
    assert client.post(f"/api/fashion/agencies/{agency_id}/apply", headers=model, json={}).status_code == 409

    profile = client.get(f"/api/fashion/agencies/{agency_id}").json()["agency"]
    assert profile["pending"] == 1

    reviewed = client.post(
        f"/api/fashion/agencies/{agency_id}/applications/{application['application_id']}/review",
        headers=owner, json={"approve": True},
    ).json()["application"]
    assert reviewed["status"] == "approved"
    roster = client.get(f"/api/fashion/agencies/{agency_id}").json()["agency"]["roster"]
    assert "agn-model" in roster

    booking = client.post(f"/api/fashion/agencies/{agency_id}/bookings", headers=owner, json={
        "model_id": "agn-model", "title": "Campaign", "fee": 250,
    }).json()["booking"]
    assert booking["fee"] == 250
    assert client.post(f"/api/fashion/agencies/{agency_id}/bookings", headers=owner, json={
        "model_id": "not-rostered", "title": "Nope",
    }).status_code == 404


# ── Styling requests ──────────────────────────────────────────────────


def test_styling_request_full_flow(client: TestClient):
    client_h = hdrs("sty-client")
    stylist_h = hdrs("sty-stylist")
    request = client.post("/api/fashion/styling-requests", headers=client_h, json={
        "kind": "celebrity", "title": "Red carpet",
        "brief": {"occasion": "gala", "preferences": ["drama", "jewellery"], "deadline_day": 4},
        "budget": 500,
    }).json()["request"]
    request_id = request["request_id"]
    assert request["status"] == "open"

    accepted = client.post(f"/api/fashion/styling-requests/{request_id}/accept", headers=stylist_h).json()["request"]
    assert accepted["status"] == "active" and accepted["stylist_id"] == "sty-stylist"

    submitted = client.post(f"/api/fashion/styling-requests/{request_id}/submit", headers=stylist_h, json={
        "deliverable": {"items": [item("t1"), item("s1", "footwear")], "notes": "Drama at the shoulder."},
    }).json()["request"]
    assert submitted["status"] == "submitted"

    reviewed = client.post(f"/api/fashion/styling-requests/{request_id}/review", headers=client_h, json={
        "approve": True, "feedback": "Perfect", "rating": 5,
    }).json()["request"]
    assert reviewed["status"] == "approved" and reviewed["rating"] == 5
    assert client.post(f"/api/fashion/styling-requests/{request_id}/review", headers=client_h, json={}).status_code == 409
    assert client.post(f"/api/fashion/styling-requests/{request_id}/cancel", headers=client_h).status_code == 409

    mine = client.get("/api/fashion/styling-requests?role=client", headers=client_h).json()["requests"]
    assert mine[0]["status"] == "approved"
    theirs = client.get("/api/fashion/styling-requests?role=stylist", headers=stylist_h).json()["requests"]
    assert theirs[0]["request_id"] == request_id


# ── Influencer media ─────────────────────────────────────────────────


def test_influencer_analytics_and_sponsored_livestream(client: TestClient):
    host = hdrs("inf-a")
    fan = hdrs("inf-fan")
    client.post("/api/fashion/social/follow/inf-a", headers=fan)

    analytics = client.get("/api/fashion/influencer/analytics", headers=host).json()
    assert analytics["followers"] == 1
    assert analytics["privacy"] == "public"
    assert analytics["disclosure_required"] is True
    assert set(analytics["regions"]) >= {"paris", "tokyo"}
    assert analytics["note"].startswith("Audience splits")

    undisclosed = client.post("/api/fashion/livestreams", headers=host, json={
        "title": "Winter drops",
        "sponsorship": {"brand_id": "brand-1", "disclosed": False},
    })
    assert undisclosed.status_code == 422

    stream = client.post("/api/fashion/livestreams", headers=host, json={
        "title": "Winter drops",
        "products": [{"item_id": "look-trench-coat", "name": "Trench", "price": 260}],
        "sponsorship": {"brand_id": "brand-1", "disclosed": True, "label": "Presented by Brand One"},
    }).json()["stream"]
    assert stream["disclosed"] is True
    assert stream["viewers"] == 1

    joined = client.post(f"/api/fashion/livestreams/{stream['stream_id']}/join", headers=fan).json()["stream"]
    assert joined["viewers"] == 2
    ended = client.post(f"/api/fashion/livestreams/{stream['stream_id']}/end", headers=host).json()["stream"]
    assert ended["status"] == "ended"
    assert client.post(f"/api/fashion/livestreams/{stream['stream_id']}/join", headers=fan).status_code == 409
    assert client.get("/api/fashion/livestreams").json()["streams"][0]["stream_id"] == stream["stream_id"]


# ── NPC-owned businesses ─────────────────────────────────────────────


def test_npc_runs_boutique_show_and_collection(client: TestClient):
    boutique = client.post("/api/fashion/npcs/npc-biz/boutique", json={}).json()["business"]
    assert boutique["kind"] == "boutique"
    show = client.post("/api/fashion/npcs/npc-biz/shows", json={"day": 0}).json()["business"]
    assert show["kind"] == "show"
    collection = client.post("/api/fashion/npcs/npc-biz/collections", json={"season": "summer"}).json()["business"]
    assert collection["kind"] == "collection"

    day = client.post("/api/fashion/npcs/npc-biz/business-day", json={"day": 1}).json()
    kinds = {activity["kind"] for activity in day["activities"]}
    assert "boutique_sales" in kinds
    assert "show" in kinds

    snapshot = client.get("/api/fashion/npc-businesses").json()
    assert snapshot["businesses"] >= 3
    assert snapshot["by_kind"]["boutique"] == 1
    assert snapshot["revenue"] >= 0

    # The NPC's label and collection exist in the world tables.
    session = database.SessionLocal()
    try:
        label = session.query(database.FashionBrand).filter_by(owner_id="npc:npc-biz").first()
        assert label is not None
        assert session.query(database.FashionCollection).filter_by(brand_id=label.brand_id).count() == 1
    finally:
        session.close()


# ── Event auctions ───────────────────────────────────────────────────


def test_event_auction_settles_once_through_the_marketplace(client: TestClient):
    host = hdrs("auc-host")
    bidder = hdrs("auc-bidder")
    fund_wallet("auc-bidder", 5000)
    grant_item("auc-host", "mall:auc-coat")
    event = client.post("/api/fashion/events", headers=host, json={
        "kind": "auction", "title": "Archive auction", "starts_day": 0, "ends_day": 5,
    }).json()["event"]
    listing = client.post("/api/fashion/market/listings", headers=host, json={
        "kind": "item", "ref_id": "mall:auc-coat", "title": "Archive coat", "price": 100,
    }).json()["listing"]

    lot = client.post(f"/api/fashion/events/{event['event_id']}/auction-lots", headers=host, json={
        "listing_id": listing["listing_id"], "reserve_price": 100,
    }).json()["lot"]
    lot_id = lot["lot_id"]

    assert client.post(f"/api/fashion/auction-lots/{lot_id}/bids", headers=bidder, json={"amount": 80}).status_code == 409
    bid = client.post(f"/api/fashion/auction-lots/{lot_id}/bids", headers=bidder, json={"amount": 120}).json()["lot"]
    assert bid["highest_bid"] == 120 and bid["highest_bidder"] == "auc-bidder"
    assert client.post(f"/api/fashion/auction-lots/{lot_id}/bids", headers=bidder, json={"amount": 110}).status_code == 409

    settled = client.post(f"/api/fashion/auction-lots/{lot_id}/close", headers=host).json()
    assert settled["lot"]["status"] == "sold"
    assert settled["settlement"]["paid"] == 120
    assert "mall:auc-coat" in owned_ids(client, bidder)
    assert client.post(f"/api/fashion/auction-lots/{lot_id}/close", headers=host).status_code == 409


# ── Stolen-account purchase holds ────────────────────────────────────


def test_purchase_hold_requires_moderator_and_releases(client: TestClient):
    seller = hdrs("hold-seller")
    buyer = hdrs("hold-buyer")
    fund_wallet("hold-buyer", 5000)
    grant_item("hold-seller", "mall:hold-bag")
    listing = client.post("/api/fashion/market/listings", headers=seller, json={
        "kind": "item", "ref_id": "mall:hold-bag", "title": "Held bag", "price": 150,
    }).json()["listing"]
    client.post(f"/api/fashion/market/listings/{listing['listing_id']}/buy", headers=buyer)

    assert client.post(f"/api/fashion/market/listings/{listing['listing_id']}/hold", headers=buyer, json={}).status_code == 403

    make_admin("hold-admin")
    admin = hdrs("hold-admin")
    held = client.post(f"/api/fashion/market/listings/{listing['listing_id']}/hold", headers=admin, json={
        "reason": "Stolen account claim",
    }).json()["listing"]
    assert held["status"] == "held"
    assert held["provenance"][-1]["event"] == "held"

    released = client.post(f"/api/fashion/market/listings/{listing['listing_id']}/release", headers=admin, json={
        "release": True,
    }).json()["listing"]
    assert released["status"] == "sold"
    assert client.post(f"/api/fashion/market/listings/{listing['listing_id']}/release", headers=admin, json={}).status_code == 409
