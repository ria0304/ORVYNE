"""Fashion System 2.0 API tests: wardrobe, industry, society and routes.

Each test runs against an isolated SQLite database and the real FastAPI app,
so ownership, wallet settlement, idempotency and permission rules are checked
through the same HTTP surface players use. The service-level tests live in
``test_fashion_system.py``; this module covers the routes and cross-system
flows.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from app import auth, database, mall
from app.main import app
from app.services import inventory_service
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'fashion-system-api.db'}",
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


# ── Helpers ─────────────────────────────────────────────────────────────


def hdrs(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def item(
    item_id: str,
    category: str = "top",
    slot: str | None = None,
    layer: str | None = None,
    color: str = "#ffffff",
    name: str = "Piece",
    side: str | None = None,
) -> dict:
    data = {"item_id": item_id, "name": name, "category": category, "color": color}
    if slot:
        data["slot"] = slot
    if layer:
        data["layer"] = layer
    if side:
        data["side"] = side
    return data


def core_items(prefix: str = "") -> list[dict]:
    return [
        item(f"{prefix}t1", "top", "top", "top", "#ffffff"),
        item(f"{prefix}b1", "bottom", "bottom", "bottom", "#222222"),
        item(f"{prefix}s1", "footwear", "shoes", "shoes", "#111111"),
    ]


def grant_item(
    user_id: str,
    item_id: str,
    *,
    name: str = "Piece",
    category: str = "top",
    color: str = "#112233",
    brand: str = "",
    price: int = 0,
    rarity: str = "common",
) -> None:
    session = database.SessionLocal()
    try:
        inventory_service.grant(
            session, user_id, item_id=item_id, source="mall", kind="garment", name=name,
            appearance={"category": category, "color": color},
            details={"brand": brand, "price": price, "rarity": rarity},
            transaction_id=f"test:{user_id}:{item_id}",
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
            row.version = int(row.version or 0) + 1
        session.commit()
    finally:
        session.close()


def make_outfit(client: TestClient, headers: dict, name: str = "Look", **overrides) -> dict:
    payload = {"name": name, "items": core_items(), **overrides}
    response = client.post("/api/fashion/outfits", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    return response.json()["outfit"]


def create_brand(client: TestClient, headers: dict, name: str = "Atelier Nyx") -> dict:
    response = client.post("/api/fashion/brands", headers=headers, json={
        "name": name,
        "tagline": "Quiet structure",
        "description": "Tailoring for the night.",
        "aesthetic": "minimal tailoring",
        "price_tier": "luxury",
        "palette": ["#101010", "#d8b98a"],
        "logo": {"text": "AN", "color": "#d8b98a", "shape": "monogram"},
    })
    assert response.status_code == 200, response.text
    return response.json()["brand"]


# ── Authentication ──────────────────────────────────────────────────────


def test_fashion_system_endpoints_require_authentication(client: TestClient):
    assert client.get("/api/fashion/outfits").status_code == 401
    assert client.get("/api/fashion/social/profile").status_code == 401
    assert client.post("/api/fashion/outfits", json={"name": "No auth"}).status_code == 401
    # The public catalogue and locations stay readable without an account.
    assert client.get("/api/fashion/catalogue").status_code == 200
    assert client.get("/api/fashion/locations").status_code == 200


# ── Wardrobe and outfits ────────────────────────────────────────────────


def test_outfit_lifecycle_filters_and_wear_history(client: TestClient):
    headers = hdrs("outfit-a")
    outfit = make_outfit(
        client, headers, name="Gallery night",
        tags=["art", "night"], occasion="evening", season="autumn",
    )
    assert outfit["version"] == 1
    assert outfit["layers"]["top"] == ["t1"]
    assert outfit["preview"]["silhouette"] == "separates"

    listed = client.get("/api/fashion/outfits?occasion=evening", headers=headers).json()
    assert listed["total"] == 1
    assert client.get("/api/fashion/outfits?tag=art", headers=headers).json()["total"] == 1
    assert client.get("/api/fashion/outfits?tag=missing", headers=headers).json()["total"] == 0

    renamed = client.patch(
        f"/api/fashion/outfits/{outfit['outfit_id']}", headers=headers, json={"name": "Gallery opening"},
    ).json()["outfit"]
    assert renamed["name"] == "Gallery opening"
    assert renamed["version"] == 2

    copied = client.post(
        f"/api/fashion/outfits/{outfit['outfit_id']}/duplicate", headers=headers, json={"name": "Copy"},
    ).json()["outfit"]
    assert copied["source_outfit_id"] == outfit["outfit_id"]

    worn = client.post(
        f"/api/fashion/outfits/{outfit['outfit_id']}/wear", headers=headers, json={"occasion": "evening"},
    ).json()["outfit"]
    assert worn["wear_count"] == 1 and worn["last_worn_at"]

    recent = client.get("/api/fashion/outfits/recently-worn", headers=headers).json()["outfits"]
    assert recent[0]["outfit_id"] == outfit["outfit_id"]
    history = client.get("/api/fashion/outfits/history", headers=headers).json()["history"]
    assert history[0]["occasion"] == "evening"

    comparison = client.post(
        "/api/fashion/outfits/compare", headers=headers,
        json={"outfit_ids": [outfit["outfit_id"], copied["outfit_id"]]},
    ).json()
    assert comparison["shared_item_ids"] == ["b1", "s1", "t1"]
    assert comparison["outfits"][0]["rating"]["stars"] >= 1

    preview = client.get(f"/api/fashion/outfits/{outfit['outfit_id']}/preview", headers=headers).json()
    assert preview["ownership_complete"] is True
    assert preview["validation"]["compatible"] is True


def test_outfit_validation_rejects_layer_conflicts(client: TestClient):
    headers = hdrs("outfit-b")
    dress_and_top = client.post("/api/fashion/outfits", headers=headers, json={
        "name": "Clash", "items": [item("d1", "dress", "dress", "dress"), item("t1", "top", "top", "top")],
    })
    assert dress_and_top.status_code == 422
    assert "dress" in dress_and_top.text

    two_tops = client.post("/api/fashion/outfits", headers=headers, json={
        "name": "Double top", "items": [item("t1", "top", "top", "top"), item("t2", "top", "top", "top")],
    })
    assert two_tops.status_code == 422

    rings = client.post("/api/fashion/outfits", headers=headers, json={
        "name": "Rings", "items": [
            item("r1", "jewellery", "ring", "jewellery"),
            item("r2", "jewellery", "ring", "jewellery"),
        ],
    })
    assert rings.status_code == 422

    paired = client.post("/api/fashion/outfits", headers=headers, json={
        "name": "Stacked rings", "items": [
            item("r1", "jewellery", "ring", "jewellery", side="left"),
            item("r2", "jewellery", "ring", "jewellery", side="right"),
        ],
    })
    assert paired.status_code == 200, paired.text


def test_share_outfit_copies_to_recipient_only(client: TestClient):
    sender = hdrs("share-a")
    hdrs("share-b")
    outfit = make_outfit(client, sender, name="Wrapped in wool")
    response = client.post(
        f"/api/fashion/outfits/{outfit['outfit_id']}/share",
        headers=sender, json={"recipient_id": "share-b"},
    )
    assert response.status_code == 200, response.text
    shared = response.json()["outfit"]
    assert shared["shared"] is True
    assert shared["source_outfit_id"] == outfit["outfit_id"]
    recipient = hdrs("share-b")
    assert client.get("/api/fashion/outfits", headers=recipient).json()["total"] == 1
    assert client.get("/api/fashion/outfits", headers=sender).json()["total"] == 1


def test_wardrobe_search_filters_facets_and_organisation(client: TestClient):
    headers = hdrs("ward-a")
    grant_item("ward-a", "mall:coat-1", name="Wool coat", category="outerwear", color="#333333", brand="Nyx", price=300, rarity="rare")
    grant_item("ward-a", "mall:tee-1", name="White tee", category="top", color="#ffffff", brand="Basic", price=40)
    meta = client.put("/api/wardrobe/items/mall:coat-1/meta", headers=headers, json={
        "occasions": ["winter"], "seasons": ["winter"], "tags": ["warm"], "favorite": True,
    })
    assert meta.status_code == 200, meta.text

    result = client.get("/api/fashion/wardrobe/search?category=outerwear", headers=headers).json()
    assert result["total"] == 1
    assert result["items"][0]["item_id"] == "mall:coat-1"
    assert result["facets"]["categories"]["outerwear"] == 1

    assert client.get("/api/fashion/wardrobe/search?occasion=winter", headers=headers).json()["total"] == 1
    cheap = client.get("/api/fashion/wardrobe/search?max_price=100", headers=headers).json()
    assert [entry["item_id"] for entry in cheap["items"]] == ["mall:tee-1"]
    favourite = client.get("/api/fashion/wardrobe/search?favorite=true", headers=headers).json()
    assert [entry["item_id"] for entry in favourite["items"]] == ["mall:coat-1"]

    organised = client.get("/api/fashion/wardrobe/organise", headers=headers).json()
    assert "outerwear" in organised["shelves"]
    assert organised["favorites"] == ["mall:coat-1"]


def test_wardrobe_backup_restore_is_idempotent_and_scoped(client: TestClient):
    headers = hdrs("backup-a")
    outfit = make_outfit(client, headers, name="Backup look")
    backup = client.get("/api/fashion/wardrobe/backup", headers=headers).json()["backup"]
    assert backup["schema"] == 1

    assert client.delete(f"/api/fashion/outfits/{outfit['outfit_id']}", headers=headers).status_code == 200
    assert client.get("/api/fashion/outfits", headers=headers).json()["total"] == 0

    restored = client.post("/api/fashion/wardrobe/restore", headers=headers, json={"backup": backup}).json()
    assert restored["restored"]["outfits"] == 1
    again = client.post("/api/fashion/wardrobe/restore", headers=headers, json={"backup": backup}).json()
    assert again["restored"]["outfits"] == 0

    other = hdrs("backup-b")
    denied = client.post("/api/fashion/wardrobe/restore", headers=other, json={"backup": backup})
    assert denied.status_code == 403


# ── Customisation, body, beauty, ratings ───────────────────────────────


def test_design_versions_restore_and_ownership(client: TestClient):
    headers = hdrs("design-a")
    grant_item("design-a", "mall:jacket-1", name="Jacket", category="outerwear", color="#222222")
    first = client.post("/api/fashion/designs", headers=headers, json={
        "item_id": "mall:jacket-1", "name": "Gold buttons",
        "fields": {"color": "#c8a24a", "buttons": "gold"},
    }).json()["design"]
    assert first["cost"] > 20
    second = client.post("/api/fashion/designs", headers=headers, json={
        "design_id": first["design_id"], "item_id": "mall:jacket-1",
        "fields": {"color": "#c8a24a", "embroidery": "ivy"},
    }).json()["design"]
    assert second["version"] == 2

    versions = client.get(f"/api/fashion/designs/{first['design_id']}/versions", headers=headers).json()["versions"]
    assert [entry["version"] for entry in versions] == [2, 1]

    restored = client.post(
        f"/api/fashion/designs/{first['design_id']}/versions/1/restore", headers=headers,
    ).json()["design"]
    assert restored["version"] == 3
    assert restored["fields"]["buttons"] == "gold"

    denied = client.post("/api/fashion/designs", headers=headers, json={
        "item_id": "mall:not-owned", "fields": {"color": "#112233"},
    })
    assert denied.status_code == 409

    invalid = client.post("/api/fashion/designs", headers=headers, json={
        "item_id": "mall:jacket-1", "fields": {"not_a_field": "x"},
    })
    assert invalid.status_code == 422


def test_body_profile_presets_blend_and_fit_quality(client: TestClient):
    headers = hdrs("body-a")
    default = client.get("/api/fashion/body", headers=headers).json()["body"]
    assert default["preset"] == "default"

    updated = client.put("/api/fashion/body", headers=headers, json={"preset": "petite"}).json()["body"]
    assert updated["proportions"]["height_cm"] == 155.0
    assert updated["measurements_cm"]["bust"] > 40
    assert updated["version"] == 1

    presets = client.get("/api/fashion/body/presets").json()["presets"]
    assert {entry["name"] for entry in presets} >= {"petite", "curvy", "tall"}

    blended = client.post("/api/fashion/body/blend", json={
        "first": {"height_cm": 150}, "second": {"height_cm": 190}, "weight": 0.5,
    }).json()["proportions"]
    assert blended["height_cm"] == 170.0

    fit = client.post("/api/fashion/fit", headers=headers, json={
        "garment": {"category": "dress", "fabric": "silk", "size": "M"},
    }).json()
    assert 0 <= fit["score"] <= 100
    assert fit["physically_accurate"] is False
    assert fit["penetration_risk"] in ("low", "medium", "high")


def test_beauty_profile_presets_and_salon_history(client: TestClient):
    headers = hdrs("beauty-a")
    profile = client.patch("/api/fashion/beauty", headers=headers, json={
        "hair": {"style": "bob", "color": "#112233"},
        "makeup": {"lipstick": "#aa2233"},
        "nails": {"polish": "#ffffff"},
    }).json()["beauty"]
    assert profile["hair"]["color"] == "#112233"

    saved = client.post("/api/fashion/beauty/presets", headers=headers, json={"name": "Gallery"}).json()
    assert saved["presets"][0]["name"] == "Gallery"

    client.patch("/api/fashion/beauty", headers=headers, json={"hair": {"style": "pixie"}})
    applied = client.post("/api/fashion/beauty/presets/apply", headers=headers, json={"name": "Gallery"}).json()
    assert applied["beauty"]["hair"]["style"] == "bob"

    salon = client.post("/api/fashion/beauty/salon", headers=headers, json={
        "service": "hair_colour", "style": "waves", "colour": "#445566",
    }).json()
    assert salon["profile"]["hair"]["color"] == "#445566"
    assert len(salon["profile"]["history"]) >= 3

    assert client.patch("/api/fashion/beauty", headers=headers, json={"hair": {"color": "red"}}).status_code == 422


def test_rating_is_multi_dimensional_transparent_and_price_blind(client: TestClient):
    items = core_items()
    rating = client.post("/api/fashion/rate", json={
        "items": items, "context": {"occasion": "work", "season": "winter"},
    }).json()["rating"]
    assert len(rating["dimensions"]) == 11
    assert abs(sum(entry["weight"] for entry in rating["dimensions"]) - 1.0) < 1e-9
    assert rating["bias_guards"] == [
        "price is not an input", "rarity is not an input", "popularity is not an input",
    ]
    assert all(entry["explanation"] for entry in rating["dimensions"])

    priced = [dict(entry, price=9999, rarity="legendary") for entry in items]
    second = client.post("/api/fashion/rate", json={
        "items": priced, "context": {"occasion": "work", "season": "winter"},
    }).json()["rating"]
    assert second["total"] == rating["total"]


def test_outfit_recommendations_use_owned_wardrobe(client: TestClient):
    headers = hdrs("rec-a")
    assert client.get("/api/fashion/recommendations", headers=headers).json()["suggestions"] == []
    grant_item("rec-a", "mall:top-1", name="Silk blouse", category="top", color="#f2ead8")
    grant_item("rec-a", "mall:bottom-1", name="Wide trousers", category="bottom", color="#2b2b2b")
    grant_item("rec-a", "mall:shoes-1", name="Loafers", category="footwear", color="#111111")
    suggestions = client.get("/api/fashion/recommendations?occasion=work", headers=headers).json()["suggestions"]
    assert suggestions
    assert suggestions[0]["rating"]["stars"] >= 1
    assert "explanation" in suggestions[0]


# ── Catalogue, brands, careers, studio ─────────────────────────────────


def test_catalogue_seed_filters_collections_and_rarity(client: TestClient):
    listing = client.get("/api/fashion/catalogue").json()
    assert listing["total"] >= 17
    dresses = client.get("/api/fashion/catalogue?category=dress").json()
    assert dresses["total"] == 2
    assert all(entry["category"] == "dress" for entry in dresses["items"])

    headers = hdrs("cat-a")
    wedding = client.get("/api/fashion/catalogue/collections/Wedding%20Atelier", headers=headers).json()
    assert wedding["total"] == 2
    assert wedding["complete"] is False

    detail = client.get("/api/fashion/catalogue/look-wedding-gown", headers=headers).json()["item"]
    assert detail["rarity"] == "legendary"
    assert detail["limited"] is True
    assert detail["edition_size"] == 3

    summary = client.get("/api/fashion/rarity", headers=headers).json()
    assert summary["tiers"]["legendary"]["total"] >= 2


def test_brand_profile_campaign_identity_and_acquisition(client: TestClient):
    owner = hdrs("brand-owner")
    brand = create_brand(client, owner)
    profile = client.get(f"/api/fashion/brands/{brand['brand_id']}/profile").json()
    assert profile["brand"]["name"] == "Atelier Nyx"
    assert profile["rarity_of_house"] == "common"

    patched = client.patch(
        f"/api/fashion/brands/{brand['brand_id']}/identity", headers=owner,
        json={"exclusivity": "invitation", "reputation": {"craft": 88}, "loyalty": {"programme": "Atelier Circle"}},
    ).json()["brand"]
    assert patched["exclusivity"] == "invitation"
    assert patched["reputation_dimensions"]["craft"] == 88
    assert patched["loyalty"]["programme"] == "Atelier Circle"

    campaign = client.post(
        f"/api/fashion/brands/{brand['brand_id']}/campaigns", headers=owner,
        json={"title": "Midnight launch", "kind": "launch", "budget": 500},
    ).json()["campaign"]
    assert campaign["status"] == "planned"
    assert len(client.get(f"/api/fashion/brands/{brand['brand_id']}/campaigns").json()["campaigns"]) == 1

    buyer = hdrs("brand-buyer")
    acquired = client.post(
        f"/api/fashion/brands/{brand['brand_id']}/acquire", headers=buyer, json={"price": 0},
    ).json()["brand"]
    assert acquired["brand"]["owner_id"] == "brand-buyer"
    assert acquired["acquired_from"] == "brand-owner"


def test_career_xp_rank_leaderboard_contract_and_payout(client: TestClient):
    headers = hdrs("career-a")
    career = client.get("/api/fashion/careers/designer", headers=headers).json()["career"]
    assert career["rank"] == "aspirant"
    assert "couture" in career["specialisations"]

    gained = client.post(
        "/api/fashion/careers/designer/xp", headers=headers,
        json={"amount": 150, "reason": "First collection", "achievement": "Debut collection"},
    ).json()
    assert gained["levelled_up"] is True
    assert gained["rank"] == "professional"
    assert gained["career"]["next_rank"] == "elite"

    board = client.get("/api/fashion/careers/designer/leaderboard").json()["leaders"]
    assert board[0]["user_id"] == "career-a"

    portfolio = client.post("/api/fashion/careers/designer/portfolio", headers=headers, json={
        "title": "Bridal capsule", "kind": "collection", "ref_id": "col-1",
    }).json()["entry"]
    assert portfolio["title"] == "Bridal capsule"

    contract = client.post("/api/fashion/contracts", headers=headers, json={
        "role": "designer", "title": "Bridal capsule", "budget": 100, "deadline_day": 5,
    }).json()["contract"]
    assert client.post(f"/api/fashion/contracts/{contract['contract_id']}/accept", headers=headers).status_code == 200

    submitted = client.post(
        f"/api/fashion/contracts/{contract['contract_id']}/submit", headers=headers,
        json={"deliverable": {"sketches": 3}, "day": 3},
    ).json()["contract"]
    assert submitted["status"] == "submitted"

    reviewed = client.post(
        f"/api/fashion/contracts/{contract['contract_id']}/review", headers=headers,
        json={"approve": True, "rating": 5, "feedback": "Lovely line"},
    ).json()["contract"]
    assert reviewed["status"] == "approved"

    payout = client.post(f"/api/fashion/contracts/{contract['contract_id']}/claim", headers=headers).json()
    assert payout["paid"] == 100
    assert payout["contract"]["deliverable"]["paid"] is True
    assert client.post(f"/api/fashion/contracts/{contract['contract_id']}/claim", headers=headers).status_code == 409

    progress = client.get("/api/fashion/progress", headers=headers).json()
    assert progress["xp"]["designer"] == 150
    assert "Debut collection" in progress["achievements"]


def test_studio_upgrade_materials_and_production(client: TestClient):
    headers = hdrs("studio-a")
    studio = client.get("/api/fashion/studio", headers=headers).json()["studio"]
    assert studio["level"] == 1
    assert studio["materials"]["fabric"] == 20

    upgraded = client.post("/api/fashion/studio/upgrade", headers=headers).json()["studio"]
    assert upgraded["level"] == 2
    assert upgraded["materials"]["fabric"] == 15

    order = client.post("/api/fashion/studio/production", headers=headers, json={
        "item_name": "Atelier coat", "category": "outerwear", "quantity": 2,
    }).json()["order"]
    assert order["status"] == "running"
    assert order["quality"] >= 40

    progressed = order
    for _ in range(3):
        progressed = client.post(
            f"/api/fashion/studio/production/{order['order_id']}/advance",
            headers=headers, json={"days": 1},
        ).json()["order"]
    assert progressed["status"] == "completed"
    owned = {row["item_id"] for row in client.get("/api/inventory", headers=headers).json()["items"]}
    assert f"atelier:{order['order_id']}" in owned


# ── Shows, competitions, boutiques, marketplace ───────────────────────


def test_runway_session_cast_audience_reactions_and_replay(client: TestClient):
    host = hdrs("show-host")
    audience = hdrs("show-aud")
    show = client.post("/api/fashion/shows", headers=host, json={
        "title": "Midnight runway", "venue_id": "runway-hall", "judges": ["judge-a"],
    }).json()["show"]
    show_id = show["show_id"]

    cast = client.post(f"/api/fashion/shows/{show_id}/cast", headers=host, json={
        "models": [{"user_id": "model-a", "look": core_items()}],
    }).json()["show"]
    assert cast["stage"]["cast"][0]["user_id"] == "model-a"

    prepared = client.post(f"/api/fashion/shows/{show_id}/prepare", headers=host, json={
        "model_user_id": "model-a", "walk_style": "fierce",
    }).json()["show"]
    assert prepared["stage"]["prepared"][0]["walk_style"] == "fierce"

    joined = client.post(f"/api/fashion/shows/{show_id}/join", headers=audience, json={"seat": "vip"}).json()["show"]
    assert joined["audience"][0]["seat"] == "vip"
    reacted = client.post(f"/api/fashion/shows/{show_id}/react", headers=audience, json={"reaction": "cheer"}).json()["show"]
    assert reacted["reactions"]["counts"]["cheer"] == 1

    ran = client.post(f"/api/fashion/shows/{show_id}/run", headers=host).json()["show"]
    assert ran["status"] == "completed"
    assert ran["awards"][0]["place"] == 1

    replay = client.get(f"/api/fashion/shows/{show_id}/replay").json()
    assert replay["audience"] == 1
    assert replay["deterministic"] is True


def test_competition_entry_vote_judging_and_close(client: TestClient):
    host = hdrs("comp-host")
    voter = hdrs("voter-a")
    judge = hdrs("judge-a")
    hdrs("entry-a")
    hdrs("entry-b")
    competition = client.post("/api/fashion/competitions", headers=host, json={
        "title": "Winter white", "theme": "winter white", "kind": "styling", "judges": ["judge-a"],
    }).json()["competition"]
    competition_id = competition["competition_id"]

    for user_id in ("entry-a", "entry-b"):
        response = client.post(
            f"/api/fashion/competitions/{competition_id}/enter", headers=hdrs(user_id),
            json={"look": {"items": [item(f"{user_id}-top", "top", "top", "top", "#ffffff")]}},
        )
        assert response.status_code == 200, response.text

    assert client.post(
        f"/api/fashion/competitions/{competition_id}/vote", headers=voter,
        json={"entry_user_id": "entry-a"},
    ).status_code == 200
    assert client.post(
        f"/api/fashion/competitions/{competition_id}/vote", headers=voter,
        json={"entry_user_id": "entry-b"},
    ).status_code == 409
    assert client.post(
        f"/api/fashion/competitions/{competition_id}/vote", headers=hdrs("entry-a"),
        json={"entry_user_id": "entry-a"},
    ).status_code == 422

    judged = client.post(f"/api/fashion/competitions/{competition_id}/judge", headers=judge).json()
    assert judged["ranked"] is True
    assert judged["entries"][0]["scores"]["judge"] >= 0

    closed = client.post(f"/api/fashion/competitions/{competition_id}/close", headers=host).json()
    assert closed["competition"]["status"] == "closed"
    assert closed["competition"]["results"]["winner"] in ("entry-a", "entry-b")


def test_boutique_stock_sale_report_and_ownership(client: TestClient):
    owner = hdrs("btq-owner")
    buyer = hdrs("btq-buyer")
    grant_item("btq-owner", "mall:btq-coat", name="Camel coat", category="outerwear", price=120)
    fund_wallet("btq-buyer", 5000)

    boutique = client.post("/api/fashion/boutiques", headers=owner, json={
        "name": "Rue Coat", "kind": "clothing",
    }).json()["boutique"]
    boutique_id = boutique["boutique_id"]
    stocked = client.post(f"/api/fashion/boutiques/{boutique_id}/stock", headers=owner, json={
        "item_id": "mall:btq-coat", "name": "Camel coat", "price": 100, "qty": 1,
    }).json()["boutique"]
    assert stocked["stock_units"] == 1

    sale = client.post(f"/api/fashion/boutiques/{boutique_id}/sales", headers=buyer, json={
        "item_id": "mall:btq-coat", "qty": 1,
    }).json()
    assert sale["paid"] == 100
    assert sale["boutique"]["stock_units"] == 0

    report = client.get(f"/api/fashion/boutiques/{boutique_id}/report", headers=buyer).json()
    assert report["units_sold"] == 1
    assert report["revenue"] == 100

    buyer_items = {row["item_id"] for row in client.get("/api/inventory", headers=buyer).json()["items"]}
    assert "mall:btq-coat" in buyer_items
    owner_items = {row["item_id"] for row in client.get("/api/inventory", headers=owner).json()["items"]}
    assert "mall:btq-coat" not in owner_items


def test_boutique_partner_api_shares_revenue_and_enforces_owner_controls(client: TestClient):
    owner = hdrs("shared-owner")
    partner = hdrs("shared-partner")
    buyer = hdrs("shared-buyer")
    grant_item("shared-owner", "mall:shared-jacket", name="Shared jacket", category="outerwear")
    fund_wallet("shared-buyer", 5000)

    boutique = client.post("/api/fashion/boutiques", headers=owner, json={
        "name": "Shared Rail", "kind": "clothing",
    }).json()["boutique"]
    boutique_id = boutique["boutique_id"]
    assert client.post(f"/api/fashion/boutiques/{boutique_id}/stock", headers=owner, json={
        "item_id": "mall:shared-jacket", "name": "Shared jacket", "price": 100, "qty": 1,
    }).status_code == 200

    added = client.post(f"/api/fashion/boutiques/{boutique_id}/partners", headers=owner, json={
        "user_id": "shared-partner", "share_percent": 40,
    })
    assert added.status_code == 200, added.text
    assert added.json()["boutique"]["partners"][0]["share_percent"] == 40
    assert client.post(f"/api/fashion/boutiques/{boutique_id}/partners", headers=partner, json={
        "user_id": "shared-buyer", "share_percent": 10,
    }).status_code == 403

    sale = client.post(f"/api/fashion/boutiques/{boutique_id}/sales", headers=buyer, json={
        "item_id": "mall:shared-jacket", "qty": 1,
    }).json()
    assert sale["paid"] == 100
    assert sale["payouts"] == [
        {"user_id": "shared-owner", "amount": 60},
        {"user_id": "shared-partner", "amount": 40},
    ]
    detail = client.get(f"/api/fashion/boutiques/{boutique_id}", headers=buyer).json()["boutique"]
    assert detail["partners"][0]["user_id"] == "shared-partner"

    removed = client.delete(f"/api/fashion/boutiques/{boutique_id}/partners/shared-partner", headers=owner)
    assert removed.status_code == 200, removed.text
    assert removed.json()["boutique"]["partners"] == []


def test_boutique_mine_lists_owned_and_partnered_shops(client: TestClient):
    owner = hdrs("mine-owner")
    partner = hdrs("mine-partner")
    boutique = client.post("/api/fashion/boutiques", headers=owner, json={
        "name": "Mine Rail", "kind": "clothing",
    }).json()["boutique"]
    boutique_id = boutique["boutique_id"]
    assert client.post(f"/api/fashion/boutiques/{boutique_id}/partners", headers=owner, json={
        "user_id": "mine-partner", "share_percent": 20,
    }).status_code == 200

    owner_view = client.get("/api/fashion/boutiques/mine", headers=owner)
    assert owner_view.status_code == 200, owner_view.text
    assert owner_view.json()["owned"][0]["boutique_id"] == boutique_id
    assert owner_view.json()["owned"][0]["share_percent"] == 80
    partner_view = client.get("/api/fashion/boutiques/mine", headers=partner)
    assert partner_view.status_code == 200, partner_view.text
    assert partner_view.json()["partnered"][0]["share_percent"] == 20
    assert client.get("/api/fashion/boutiques/mine").status_code == 401


def test_marketplace_resale_bids_commission_history_wishlist_and_report(client: TestClient):
    seller = hdrs("mk-seller")
    buyer = hdrs("mk-buyer")
    grant_item("mk-seller", "mall:mk-bag", name="Tote", category="bag", price=150)
    grant_item("mk-seller", "mall:mk-hat", name="Beret", category="headwear", price=80)
    fund_wallet("mk-buyer", 5000)

    listing = client.post("/api/fashion/market/listings", headers=seller, json={
        "kind": "item", "ref_id": "mall:mk-bag", "title": "Canvas tote", "price": 200,
    }).json()["listing"]
    listing_id = listing["listing_id"]
    assert client.post("/api/fashion/market/listings", headers=seller, json={
        "kind": "item", "ref_id": "mall:mk-bag", "title": "Duplicate",
    }).status_code == 409

    bid = client.post(f"/api/fashion/market/listings/{listing_id}/bids", headers=buyer, json={"amount": 180}).json()
    assert bid["amount"] == 180
    assert client.post(
        f"/api/fashion/market/listings/{listing_id}/bids", headers=buyer, json={"amount": 170},
    ).status_code == 409

    purchase = client.post(f"/api/fashion/market/listings/{listing_id}/buy", headers=buyer).json()
    assert purchase["paid"] == 200
    assert purchase["commission"] == 10
    assert purchase["seller_received"] == 190
    assert purchase["listing"]["status"] == "sold"

    replay = client.post(f"/api/fashion/market/listings/{listing_id}/buy", headers=buyer).json()
    assert replay["replayed"] is True
    assert client.post(f"/api/fashion/market/listings/{listing_id}/buy", headers=hdrs("mk-other")).status_code == 409

    buyer_items = {row["item_id"] for row in client.get("/api/inventory", headers=buyer).json()["items"]}
    assert "mall:mk-bag" in buyer_items
    seller_items = {row["item_id"] for row in client.get("/api/inventory", headers=seller).json()["items"]}
    assert "mall:mk-bag" not in seller_items

    history = client.get("/api/fashion/market/prices/mall:mk-bag").json()
    assert history["count"] == 2
    assert history["high"] == 200

    second = client.post("/api/fashion/market/listings", headers=seller, json={
        "kind": "item", "ref_id": "mall:mk-hat", "title": "Beret", "price": 120,
    }).json()["listing"]
    client.post("/api/fashion/market/wishlist", headers=buyer, json={"ref_id": "mall:mk-hat", "alert_price": 150})
    wishlist = client.get("/api/fashion/market/wishlist", headers=buyer).json()
    assert wishlist["alerts"][0]["listing_id"] == second["listing_id"]

    report = client.post("/api/fashion/market/reports", headers=buyer, json={
        "target_kind": "listing", "target_id": second["listing_id"], "reason": "counterfeit",
    }).json()
    assert report["status"] == "open"


# ── Social, trends, NPCs, events ────────────────────────────────────────


def test_social_profile_follow_post_feed_like_comment_bookmark(client: TestClient):
    author = hdrs("soc-a")
    hdrs("soc-b")
    client.get("/api/fashion/social/profile", headers=author)
    updated = client.patch("/api/fashion/social/profile", headers=author, json={
        "handle": "style-a", "bio": "Tailoring and tea",
        "style_identity": {"aesthetic": "quiet_luxury", "palette": ["#101010"]},
    }).json()["profile"]
    assert updated["handle"] == "style-a"
    assert updated["style_identity"]["palette"] == ["#101010"]

    followed = client.post("/api/fashion/social/follow/soc-b", headers=author).json()
    assert followed["following"] is True

    post = client.post("/api/fashion/social/posts", headers=hdrs("soc-b"), json={
        "kind": "outfit", "caption": "Winter layers",
        "look": {"items": core_items("b-")}, "hashtags": ["minimal", "winter"],
    }).json()["post"]
    feed = client.get("/api/fashion/social/feed?scope=following", headers=author).json()
    assert [entry["post_id"] for entry in feed["posts"]] == [post["post_id"]]

    like = client.post(f"/api/fashion/social/posts/{post['post_id']}/like", headers=author).json()
    assert like["likes"] == 1
    comment = client.post(
        f"/api/fashion/social/posts/{post['post_id']}/comments", headers=author, json={"text": "Love the layers"},
    ).json()
    assert comment["comments"] == 1
    bookmark = client.post(f"/api/fashion/social/posts/{post['post_id']}/bookmark", headers=author).json()
    assert bookmark["bookmarked"] is True

    detail = client.get(f"/api/fashion/social/posts/{post['post_id']}", headers=author).json()["post"]
    assert detail["liked"] is True and detail["bookmarked"] is True
    assert detail["comment_list"][0]["text"] == "Love the layers"

    trending = client.get("/api/fashion/social/trending").json()
    assert trending["hashtags"]
    assert client.get("/api/fashion/social/discover?kind=designer", headers=author).status_code == 200


def test_trends_lifecycle_forecast_report_and_player_boost(client: TestClient):
    headers = hdrs("trend-a")
    seeded = client.get("/api/fashion/trends").json()["trends"]
    assert len(seeded) >= 6

    advanced = client.post("/api/fashion/trends/advance", json={"week_index": 1}).json()
    assert advanced["week"] == 1
    assert advanced["advanced"]

    idempotent = client.post("/api/fashion/trends/advance", json={"week_index": 1}).json()
    assert idempotent["advanced"] == []

    created = client.post("/api/fashion/trends", headers=headers, json={
        "name": "Test runway red", "tags": ["red", "drama"], "regions": {"paris": 0.5},
    }).json()["trend"]
    assert created["status"] == "emerging"

    client.post("/api/fashion/social/posts", headers=headers, json={
        "kind": "outfit", "caption": "Minimal layers",
        "look": {"items": core_items()}, "hashtags": ["minimal"],
    })
    boosted = client.post("/api/fashion/trends/trend-quiet-luxury/boost", headers=headers).json()
    assert boosted["boost"] > 0
    assert client.post("/api/fashion/trends/trend-quiet-luxury/boost", headers=headers).status_code == 429

    forecast = client.get("/api/fashion/trends/forecast?weeks=3").json()["forecast"]
    assert forecast[0]["path"]
    report = client.get("/api/fashion/trends/report").json()
    assert report["trends"]
    region = client.get("/api/fashion/trends/regions/paris").json()
    assert region["known"] is True


def test_npc_fashion_identity_daily_life_and_community(client: TestClient):
    first = client.get("/api/fashion/npcs/npc-1").json()["npc"]
    second = client.get("/api/fashion/npcs/npc-1").json()["npc"]
    assert first["style_identity"] == second["style_identity"]
    assert first["role"] == second["role"]

    day = client.post("/api/fashion/npcs/npc-1/day", json={"day": 0, "weather": "rain"}).json()
    assert day["outfit"]["items"]
    assert day["outfit"]["weather"] == "rain"

    reaction = client.post("/api/fashion/npcs/npc-1/react", json={"items": core_items()}).json()
    assert 0 <= reaction["affinity"] <= 1
    assert reaction["quote"]

    recommended = client.post("/api/fashion/npcs/npc-1/recommend", json={"designers": ["atelier-nyx", "maison-or"]}).json()
    assert recommended["designer_id"] in ("atelier-nyx", "maison-or")

    relation = client.post("/api/fashion/npcs/npc-1/relationships", json={
        "other_npc_id": "npc-2", "kind": "mentor",
    }).json()
    assert relation["relationships"]["npc-2"]["kind"] == "mentor"

    community = client.get("/api/fashion/npcs/community").json()
    assert community["npcs"] >= 2
    assert community["relationships"] >= 2


def test_fashion_events_invite_register_attend_close_and_history(client: TestClient):
    host = hdrs("event-host")
    guest = hdrs("event-guest")
    event = client.post("/api/fashion/events", headers=host, json={
        "kind": "fashion_week", "title": "Orvyne Fashion Week", "description": "A week of shows",
        "venue_id": "runway-hall", "starts_day": 0, "ends_day": 2, "capacity": 10,
    }).json()["event"]
    event_id = event["event_id"]

    invited = client.post(f"/api/fashion/events/{event_id}/invite", headers=host, json={
        "invitee_ids": ["event-guest"],
    }).json()["event"]
    assert "event-guest" in invited["invitations"]

    registered = client.post(f"/api/fashion/events/{event_id}/register", headers=guest).json()
    assert registered["status"] == "registered"
    attended = client.post(f"/api/fashion/events/{event_id}/attend", headers=guest, json={"day": 1}).json()
    assert attended["status"] == "attended"

    closed = client.post(f"/api/fashion/events/{event_id}/close", headers=host).json()["event"]
    assert closed["status"] == "completed"
    assert closed["results"]["attended"] == 1

    calendar = client.get("/api/fashion/events/calendar?from_day=0&to_day=3").json()
    assert [entry["event_id"] for entry in calendar["events"]] == [event_id]
    history = client.get("/api/fashion/events/history", headers=guest).json()["history"]
    assert history[0]["event_id"] == event_id


# ── AI, multiplayer, advanced differentiators ─────────────────────────


def test_ai_assistance_is_honest_and_offline_safe(client: TestClient):
    headers = hdrs("ai-a")
    status = client.get("/api/fashion/ai").json()
    assert status["live_model"] is False
    assert status["provider"] == "local-deterministic"
    assert "outfit_suggestions" in status["features"]

    grant_item("ai-a", "mall:ai-top", category="top", color="#f2ead8")
    grant_item("ai-a", "mall:ai-bottom", category="bottom", color="#2b2b2b")
    grant_item("ai-a", "mall:ai-shoes", category="footwear", color="#111111")

    suggestion = client.post("/api/fashion/ai/suggest-outfit", headers=headers, json={"occasion": "work"}).json()
    assert suggestion["mode"]["live_model"] is False
    assert suggestion["suggestions"]

    assert client.post("/api/fashion/ai/colour", json={"colours": ["#f2ead8", "#2b2b2b"]}).json()["harmony"] > 0
    analysis = client.post("/api/fashion/ai/style-analysis", json={"items": core_items()}).json()
    assert analysis["summary"].startswith("Strongest:")
    inspiration = client.post("/api/fashion/ai/design-inspiration", json={"prompt": "winter tailoring"}).json()
    assert inspiration["keywords"]
    feedback = client.post("/api/fashion/ai/design-feedback", json={
        "fields": {"color": "#112233", "print": "stripe", "embroidery": "ivy"},
    }).json()
    assert feedback["advice"]
    described = client.post("/api/fashion/ai/describe", json={"items": core_items()}).json()
    assert described["description"].startswith("A look with")
    assert client.post("/api/fashion/ai/photo-composition", json={"items": core_items()}).json()["framing"] == "full-body"
    accessibility = client.post("/api/fashion/ai/accessibility", json={"items": core_items()}).json()
    assert accessibility["alt_text"].startswith("Outfit:")
    unsafe = client.post("/api/fashion/ai/content-safety", json={"text": "I hate this"}).json()
    assert unsafe["allowed"] is False and "hate" in unsafe["flags"]
    support = client.post("/api/fashion/ai/support", json={"question": "How does fit work?"}).json()
    assert support["matched"] == "fit"
    judging = client.post("/api/fashion/ai/judging", json={
        "entries": [{"user_id": "u1", "items": core_items()}],
    }).json()
    assert judging["advisory"] is True and judging["ranking"][0]["user_id"] == "u1"

    brand = create_brand(client, headers, name="Maison Mode")
    campaign = client.get(f"/api/fashion/ai/campaign/{brand['brand_id']}", headers=headers).json()
    assert campaign["headline"].startswith("Maison Mode:")
    lookbook = client.get("/api/fashion/ai/lookbook", headers=headers).json()
    assert lookbook["pages"] == []


def test_multiplayer_session_revisions_reconnect_and_close(client: TestClient):
    host = hdrs("ses-host")
    guest = hdrs("ses-guest")
    session = client.post("/api/fashion/sessions", headers=host, json={
        "kind": "styling", "state": {"look": []},
    }).json()["session"]
    session_id = session["session_id"]
    assert session["revision"] == 1

    joined = client.post(f"/api/fashion/sessions/{session_id}/join", headers=guest).json()["session"]
    assert joined["revision"] == 2
    assert len(joined["participants"]) == 2

    stale = client.patch(f"/api/fashion/sessions/{session_id}", headers=guest, json={
        "state": {"look": ["t1"]}, "revision": 1,
    })
    assert stale.status_code == 409

    saved = client.patch(f"/api/fashion/sessions/{session_id}", headers=guest, json={
        "state": {"look": ["t1"]}, "revision": 2,
    }).json()["session"]
    assert saved["revision"] == 3
    assert client.get(f"/api/fashion/sessions/{session_id}").json()["session"]["state"] == {"look": ["t1"]}

    left = client.post(f"/api/fashion/sessions/{session_id}/leave", headers=guest).json()["session"]
    assert left["revision"] == 4
    closed = client.post(f"/api/fashion/sessions/{session_id}/close", headers=host).json()["session"]
    assert closed["status"] == "closed"


def test_identity_editorial_calendar_culture_and_industry_summary(client: TestClient):
    headers = hdrs("identity-a")
    make_outfit(client, headers, name="Street uniform", occasion="street")
    client.post("/api/fashion/social/posts", headers=headers, json={
        "kind": "outfit", "caption": "Street",
        "look": {"items": core_items()}, "hashtags": ["streetwear"],
    })
    client.post("/api/fashion/careers/stylist/xp", headers=headers, json={"amount": 120})
    identity = client.get("/api/fashion/identity", headers=headers).json()
    assert identity["dominant"]
    assert identity["evidence"]["outfits"] == 1
    assert "style reads as" in identity["summary"]

    editorial = client.post("/api/fashion/editorial", headers=headers, json={
        "title": "The Red Issue",
        "sections": [{"title": "Editor's letter", "body": "Why red returns."}],
        "hashtags": ["editorial"],
    }).json()["post"]
    assert editorial["kind"] == "editorial"
    assert editorial["look"]["sections"][0]["title"] == "Editor's letter"

    assert client.get("/api/fashion/calendar?day=0").json()["trends"] is not None
    culture = client.get("/api/fashion/culture").json()
    assert culture["regions"]
    summary = client.get("/api/fashion/industry-summary", headers=headers).json()
    assert summary["careers"]["stylist"] == 120


def test_fashion_locations_catalogue() -> None:
    from app.fashion.society import FASHION_LOCATIONS, get_fashion_location, list_fashion_locations

    assert len(FASHION_LOCATIONS) >= 17
    assert len(list_fashion_locations("runway")) == 1
    assert get_fashion_location("runway-hall")["kind"] == "runway"
