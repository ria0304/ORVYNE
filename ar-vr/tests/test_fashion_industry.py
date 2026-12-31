"""Fashion System 2.0: catalogue, careers, studio, runway, retail and market."""

from __future__ import annotations

import pytest
from app import database, mall
from app.fashion import industry
from app.fashion.common import FashionSystemError
from app.services import inventory_service
from fashion_support import grant_item, make_account, make_item, seed_wallet


def _brand(db, brand_id: str = "brand-aster", owner: str = "alice") -> database.FashionBrand:
    row = database.FashionBrand(
        brand_id=brand_id, owner_id=owner, name="Aster Atelier",
        slug=brand_id, tagline="Quiet structure", price_tier="luxury",
    )
    db.add(row)
    db.commit()
    return row


# ── Catalogue ──────────────────────────────────────────────────────────


def test_catalogue_seeds_once_and_filters(db_session):
    db = db_session
    assert industry.ensure_catalogue(db) == len(industry.CATALOGUE_SEED)
    assert industry.ensure_catalogue(db) == 0

    page = industry.list_catalogue(db)
    assert page["total"] == len(industry.CATALOGUE_SEED)
    assert page["collections"]

    dresses = industry.list_catalogue(db, category="dress")
    assert dresses["total"] == 2
    assert all(entry["category"] == "dress" for entry in dresses["items"])

    cheap = industry.list_catalogue(db, max_price=100)
    assert all(entry["price"] <= 100 for entry in cheap["items"])

    searched = industry.list_catalogue(db, query="silk")
    assert searched["total"] >= 1

    ascending = industry.list_catalogue(db, sort="price_asc")["items"]
    assert [entry["price"] for entry in ascending] == sorted(entry["price"] for entry in ascending)


def test_catalogue_ownership_collection_and_rarity(db_session):
    db = db_session
    grant_item(db, "alice", "look-linen-shirt", category="top")
    detail = industry.get_catalogue_item(db, "alice", "look-linen-shirt")
    assert detail["owned"] is True
    assert detail["collection_progress"]["owned"] >= 1

    progress = industry.collection_progress(db, "alice", "Everyday Atelier")
    assert progress["owned"] == 1
    assert progress["complete"] is False
    assert "look-linen-shirt" in progress["owned_item_ids"]

    summary = industry.rarity_summary(db, "alice")
    assert summary["tiers"]["common"]["owned"] >= 1
    assert summary["score"] >= 1

    with pytest.raises(FashionSystemError) as exc:
        industry.get_catalogue_item(db, "alice", "does-not-exist")
    assert exc.value.status_code == 404


def test_register_catalogue_item_validates(db_session):
    db = db_session
    created = industry.register_catalogue_item(
        db, name="Pleated midi skirt", category="bottom", rarity="rare",
        price=180, colors=["#223344"], materials=["wool"], tags=["tailored"],
        designer_id="alice",
    )
    assert created["item_id"].startswith("look-")
    assert created["rarity_badge"]

    with pytest.raises(FashionSystemError):
        industry.register_catalogue_item(db, name="Bad", category="top", rarity="mythic")
    with pytest.raises(FashionSystemError):
        industry.register_catalogue_item(db, name="", category="top")


# ── Brands ────────────────────────────────────────────────────────────


def test_brand_profile_identity_campaign_and_acquisition(db_session):
    db = db_session
    make_account(db, "alice")
    make_account(db, "bob")
    _brand(db)

    profile = industry.brand_profile(db, "brand-aster")
    assert profile["brand"]["name"] == "Aster Atelier"
    assert profile["rarity_of_house"] == "common"

    with pytest.raises(FashionSystemError) as exc:
        industry.update_brand_identity(db, "bob", "brand-aster", {"exclusivity": "invitation"})
    assert exc.value.status_code == 403

    updated = industry.update_brand_identity(db, "alice", "brand-aster", {
        "exclusivity": "invitation",
        "loyalty": {"programme": "Atelier Circle"},
        "reputation": {"craft": 80},
    })
    assert updated["exclusivity"] == "invitation"
    assert updated["loyalty"]["programme"] == "Atelier Circle"
    assert updated["reputation_dimensions"]["craft"] == 80
    assert updated["history"]

    campaign = industry.launch_campaign(db, "alice", "brand-aster", title="First light", kind="seasonal", budget=500)
    assert campaign["status"] == "planned"
    assert industry.list_campaigns(db, "brand-aster")[0]["title"] == "First light"

    seller_before = mall.get_wallet(db, "alice")["credits"]
    buyer_before = mall.get_wallet(db, "bob")["credits"]
    acquired = industry.acquire_brand(db, "bob", "brand-aster", price=100)
    assert acquired["brand"]["owner_id"] == "bob"
    assert acquired["acquired_from"] == "alice"
    assert mall.get_wallet(db, "alice")["credits"] == seller_before + 100
    assert mall.get_wallet(db, "bob")["credits"] == buyer_before - 100

    with pytest.raises(FashionSystemError):
        industry.acquire_brand(db, "bob", "brand-aster")


# ── Careers and contracts ──────────────────────────────────────────────


def test_career_progression_and_leaderboard(db_session):
    db = db_session
    career = industry.get_career(db, "alice", "designer")
    assert career["rank"] == "aspirant"
    assert career["specialisations"]

    result = industry.award_career_xp(db, "alice", "designer", 120, reason="collection")
    assert result["rank"] == "professional"
    assert result["levelled_up"] is True
    assert result["career"]["salary"] == industry.salary_for("designer", "professional")

    with pytest.raises(FashionSystemError):
        industry.award_career_xp(db, "alice", "designer", 0)
    with pytest.raises(FashionSystemError):
        industry.award_career_xp(db, "alice", "pilot", 5)

    board = industry.career_leaderboard(db, "designer")
    assert board[0]["user_id"] == "alice"

    entry = industry.add_portfolio_entry(db, "alice", "designer", title="Silk gown", kind="collection")
    assert entry["title"] == "Silk gown"
    assert industry.get_progress(db, "alice")["xp"]["designer"] == 120


def test_contract_lifecycle_and_payment(db_session):
    db = db_session
    contract = industry.offer_contract(
        db, "alice", role="designer", title="Silk gown", brief={"theme": "midnight"},
        budget=100, deadline_day=5,
    )
    assert contract["status"] == "offered"

    industry.accept_contract(db, "alice", contract["contract_id"])
    submitted = industry.submit_contract(db, "alice", contract["contract_id"], deliverable={"sketch": "v1"}, day=4)
    assert submitted["status"] == "submitted"
    assert submitted["deliverable"]["late"] is False

    revision = industry.review_contract(db, "alice", contract["contract_id"], approve=False, feedback="Shorter hem")
    assert revision["status"] == "revision"
    assert revision["revisions"] == 1

    industry.submit_contract(db, "alice", contract["contract_id"], deliverable={"sketch": "v2"}, day=5)
    approved = industry.review_contract(db, "alice", contract["contract_id"], approve=True, rating=5)
    assert approved["status"] == "approved"
    assert approved["rating"] == 5

    before = mall.get_wallet(db, "alice")["credits"]
    payout = industry.claim_contract_reward(db, "alice", contract["contract_id"])
    assert payout["paid"] == 100
    assert mall.get_wallet(db, "alice")["credits"] == before + 100

    with pytest.raises(FashionSystemError):
        industry.claim_contract_reward(db, "alice", contract["contract_id"])


def test_late_contract_submission_is_penalised(db_session):
    db = db_session
    contract = industry.offer_contract(db, "alice", budget=100, deadline_day=2)
    industry.accept_contract(db, "alice", contract["contract_id"])
    submitted = industry.submit_contract(db, "alice", contract["contract_id"], day=5)
    assert submitted["deliverable"]["late"] is True
    industry.review_contract(db, "alice", contract["contract_id"], approve=True)
    payout = industry.claim_contract_reward(db, "alice", contract["contract_id"])
    assert payout["penalty"] == 30
    assert payout["paid"] == 70


# ── Studio and production ────────────────────────────────────────────


def test_studio_upgrade_and_production(db_session):
    db = db_session
    studio = industry.get_studio(db, "alice")
    assert studio["level"] == 1
    assert studio["materials"]["fabric"] == 20

    upgraded = industry.upgrade_studio(db, "alice")
    assert upgraded["level"] == 2
    assert upgraded["materials"]["fabric"] == 15
    assert upgraded["materials"]["thread"] == 17
    assert "overlocker" in upgraded["equipment"]

    order = industry.start_production(db, "alice", item_name="Silk top", category="top", quantity=2)
    assert order["status"] == "running"
    assert order["quality"] >= 40
    assert order["materials"] == {"fabric": 4, "thread": 2}

    first = industry.advance_production(db, "alice", order["order_id"], days=1)
    assert first["progress"] == 40
    finished = industry.advance_production(db, "alice", order["order_id"], days=2)
    assert finished["status"] == "completed"
    assert finished["progress"] == 100
    assert inventory_service.owns(db, "alice", f"atelier:{order['order_id']}")
    assert db.query(database.FashionCatalogueItem).filter_by(item_id=f"atelier:{order['order_id']}").first() is not None

    with pytest.raises(FashionSystemError):
        industry.advance_production(db, "alice", order["order_id"])
    assert len(industry.list_production_orders(db, "alice")) == 1

    industry.start_production(db, "alice", item_name="Line A")
    industry.start_production(db, "alice", item_name="Line B")
    industry.start_production(db, "alice", item_name="Line C")
    with pytest.raises(FashionSystemError):
        industry.start_production(db, "alice", item_name="Line D")


# ── Runway shows ──────────────────────────────────────────────────────


def test_runway_show_session_permissions_and_replay(db_session):
    db = db_session
    show = industry.open_show_session(
        db, "host", title="Midnight", venue_id="runway-hall", judges=["judge"], lighting="neon",
    )
    show_id = show["show_id"]
    assert show["seating"]["vip"] == 10
    assert show["judges"] == [{"user_id": "judge", "role": "judge"}]

    with pytest.raises(FashionSystemError):
        industry.run_show(db, "host", show_id)

    look = [make_item("gown", "dress")]
    with pytest.raises(FashionSystemError) as exc:
        industry.cast_show_models(db, "fan", show_id, [{"user_id": "model-1", "look": look}])
    assert exc.value.status_code == 403

    cast = industry.cast_show_models(db, "host", show_id, [
        {"user_id": "model-1", "look": look},
        {"user_id": "model-2", "look": [make_item("suit", "top")]},
    ])
    assert len(cast["stage"]["cast"]) == 2

    prepared = industry.prepare_show_model(db, "host", show_id, "model-1", "fierce")
    assert prepared["stage"]["prepared"][0]["walk_style"] == "fierce"

    with pytest.raises(FashionSystemError):
        industry.join_show_audience(db, "host", show_id)
    audience = industry.join_show_audience(db, "fan", show_id, "vip")
    assert audience["audience"][0]["seat"] == "vip"

    with pytest.raises(FashionSystemError):
        industry.react_to_show(db, "model-3", show_id, "cheer")
    reacted = industry.react_to_show(db, "fan", show_id, "cheer")
    assert reacted["reactions"]["counts"]["cheer"] == 1

    with pytest.raises(FashionSystemError):
        industry.run_show(db, "fan", show_id)
    completed = industry.run_show(db, "host", show_id)
    assert completed["status"] == "completed"
    assert completed["awards"][0]["place"] == 1
    assert len(completed["replay"]["rankings"]) == 2

    replay = industry.show_replay(db, show_id)
    assert replay["deterministic"] is True
    with pytest.raises(FashionSystemError):
        industry.run_show(db, "host", show_id)


# ── Competitions ─────────────────────────────────────────────────────


def test_competition_entries_votes_and_results(db_session):
    db = db_session
    competition = industry.create_competition(
        db, "host", title="Spring Bloom", theme="floral romance",
        starts_day=0, ends_day=7, judges=["judge"],
    )
    competition_id = competition["competition_id"]
    assert round(sum(competition["criteria"].values()), 3) == 1.0

    look = {"items": [make_item("dress", "dress", "#ff88aa"), make_item("heels", "footwear")], "caption": "Bloom"}
    entry = industry.enter_competition(db, "alice", competition_id, look=look, day=0)
    assert entry["user_id"] == "alice"

    with pytest.raises(FashionSystemError):
        industry.enter_competition(db, "alice", competition_id, look=look, day=0)
    with pytest.raises(FashionSystemError):
        industry.enter_competition(db, "bob", competition_id, look=look, day=20)

    with pytest.raises(FashionSystemError):
        industry.vote_competition(db, "alice", competition_id, "alice")
    voted = industry.vote_competition(db, "bob", competition_id, "alice")
    assert voted["votes"] == 1
    with pytest.raises(FashionSystemError):
        industry.vote_competition(db, "bob", competition_id, "alice")

    board = industry.judge_competition(db, "judge", competition_id)
    assert board["entries"][0]["scores"]["judge"] > 0

    with pytest.raises(FashionSystemError):
        industry.close_competition(db, "alice", competition_id)
    closed = industry.close_competition(db, "host", competition_id)
    assert closed["competition"]["status"] == "closed"
    assert closed["competition"]["results"]["winner"] == "alice"


def test_competition_entry_fee_moves_credits(db_session):
    db = db_session
    competition = industry.create_competition(db, "host", title="Paid", entry_fee=50)
    before = mall.get_wallet(db, "alice")["credits"]
    industry.enter_competition(
        db, "alice", competition["competition_id"],
        look={"items": [make_item("tee", "top")]}, day=0,
    )
    assert mall.get_wallet(db, "alice")["credits"] == before - 50


# ── Boutiques ────────────────────────────────────────────────────────


def test_boutique_stock_sale_report_and_upgrade(db_session):
    db = db_session
    make_account(db, "buyer")
    grant_item(db, "owner", "mall:sold-top", category="top")
    seed_wallet(db, "buyer", 500)

    boutique = industry.open_boutique(db, "owner", name="Aster", kind="luxury", destination_id="luxury-shopping-avenue")
    boutique_id = boutique["boutique_id"]

    with pytest.raises(FashionSystemError):
        industry.stock_boutique(db, "buyer", boutique_id, item_id="mall:sold-top", price=100)
    stocked = industry.stock_boutique(db, "owner", boutique_id, item_id="mall:sold-top", name="Silk top", price=100)
    assert stocked["stock_units"] == 1

    industry.set_boutique_pricing(db, "owner", boutique_id, 1.5, {"open": 10, "close": 21})
    buyer_before = mall.get_wallet(db, "buyer")["credits"]
    owner_before = mall.get_wallet(db, "owner")["credits"]

    with pytest.raises(FashionSystemError):
        industry.boutique_sale(db, "owner", boutique_id, "mall:sold-top")
    sale = industry.boutique_sale(db, "buyer", boutique_id, "mall:sold-top")
    assert sale["paid"] == 150
    assert mall.get_wallet(db, "buyer")["credits"] == buyer_before - 150
    assert mall.get_wallet(db, "owner")["credits"] == owner_before + 150
    assert inventory_service.owns(db, "buyer", "mall:sold-top")
    assert not inventory_service.owns(db, "owner", "mall:sold-top")

    report = industry.boutique_report(db, boutique_id)
    assert report["units_sold"] == 1
    assert report["revenue"] == 150
    assert report["best_sellers"][0][0] == "mall:sold-top"

    upgraded = industry.upgrade_boutique(db, "owner", boutique_id)
    assert upgraded["interior"]["level"] == 2
    closed = industry.close_boutique(db, "owner", boutique_id)
    assert closed["status"] == "closed"

    other = industry.open_boutique(db, "owner", name="Branch")
    transferred = industry.transfer_boutique(db, "owner", other["boutique_id"], "buyer")
    assert transferred["owner_id"] == "buyer"


def test_boutique_stock_escrows_owned_units_and_blocks_overstocking(db_session):
    db = db_session
    grant_item(db, "owner", "mall:escrow-top", category="top", quantity=1)
    boutique = industry.open_boutique(db, "owner", name="Escrow")
    boutique_id = boutique["boutique_id"]

    with pytest.raises(FashionSystemError):
        industry.stock_boutique(db, "owner", boutique_id, item_id="mall:escrow-top", price=80, qty=2)
    assert industry.get_boutique(db, boutique_id)["stock_units"] == 0
    assert inventory_service.owns(db, "owner", "mall:escrow-top")

    stocked = industry.stock_boutique(db, "owner", boutique_id, item_id="mall:escrow-top", price=80, qty=1)
    assert stocked["stock_units"] == 1
    assert not inventory_service.owns(db, "owner", "mall:escrow-top")

    with pytest.raises(FashionSystemError):
        industry.stock_boutique(db, "owner", boutique_id, item_id="mall:escrow-top", price=80, qty=1)


def test_boutique_wholesale_supply_orders_charge_credits_and_fill_stock(db_session):
    db = db_session
    make_account(db, "buyer")
    seed_wallet(db, "owner", 500)
    seed_wallet(db, "buyer", 500)
    boutique = industry.open_boutique(db, "owner", name="Supply House")
    boutique_id = boutique["boutique_id"]

    catalogue = industry.list_supply_catalogue()
    silk = next(entry for entry in catalogue if entry["sku"] == "silk-top")
    assert silk["item_id"] == "supply:silk-top"

    owner_before = mall.get_wallet(db, "owner")["credits"]
    with pytest.raises(FashionSystemError):
        industry.place_supply_order(db, "buyer", boutique_id, sku="silk-top", qty=1)
    with pytest.raises(FashionSystemError):
        industry.place_supply_order(db, "owner", boutique_id, sku="not-a-sku", qty=1)

    placed = industry.place_supply_order(db, "owner", boutique_id, sku="silk-top", qty=2)
    assert placed["order"]["status"] == "delivered"
    assert placed["paid"] == silk["unit_cost"] * 2
    assert mall.get_wallet(db, "owner")["credits"] == owner_before - placed["paid"]
    assert placed["boutique"]["stock_units"] == 2
    shelf = next(item for item in placed["boutique"]["stock"] if item["item_id"] == "supply:silk-top")
    assert shelf["price"] == silk["suggested_price"]
    assert shelf["supplier_id"] == silk["supplier_id"]

    orders = industry.list_supply_orders(db, "owner", boutique_id)
    assert [order["order_id"] for order in orders] == [placed["order"]["order_id"]]
    with pytest.raises(FashionSystemError):
        industry.list_supply_orders(db, "buyer", boutique_id)

    buyer_before = mall.get_wallet(db, "buyer")["credits"]
    sale = industry.boutique_sale(db, "buyer", boutique_id, "supply:silk-top", qty=1)
    assert sale["paid"] == silk["suggested_price"]
    assert mall.get_wallet(db, "buyer")["credits"] == buyer_before - silk["suggested_price"]
    assert inventory_service.owns(db, "buyer", "supply:silk-top")
    assert not inventory_service.owns(db, "owner", "supply:silk-top")
    assert industry.get_boutique(db, boutique_id)["stock_units"] == 1

    report = industry.boutique_report(db, boutique_id)
    assert report["supply_spend"] == placed["paid"]
    assert report["profit_estimate"] == silk["suggested_price"] - report["boutique"]["rent_due"] - placed["paid"]


def _seed_tier_reputation(db, user_id: str, *, tier: str = "connector") -> None:
    if db.query(database.Communities).filter_by(owner_id=user_id).first() is None:
        for index in range(3):
            community_id = f"rep-{user_id}-c{index}"
            db.add(database.Communities(community_id=community_id, owner_id=user_id, name=f"{user_id} circle {index}"))
        for index in range(20):
            db.add(database.CommunityPosts(
                post_id=f"rep-{user_id}-p{index}", community_id=f"rep-{user_id}-c0",
                user_id=user_id, body=f"post {index}",
            ))
    if tier == "patron":
        for index in range(16):
            db.add(database.Creations(
                creation_id=f"rep-{user_id}-cr{index}", creator_id=user_id, kind="object",
                title=f"Creation {index}", visibility="public", moderation_status="approved",
            ))
        for index in range(30):
            db.add(database.WorldActivityCompletions(
                user_id=user_id, destination_id="orvyne-beach", activity_id=f"rep-{user_id}-act-{index}",
            ))
    db.commit()


def test_boutique_supply_orders_unlock_premium_skus_and_tier_discounts(db_session):
    db = db_session
    make_account(db, "owner")
    seed_wallet(db, "owner", 2000)
    boutique = industry.open_boutique(db, "owner", name="Tier House")
    boutique_id = boutique["boutique_id"]

    catalogue = {entry["sku"]: entry for entry in industry.list_supply_catalogue()}
    assert catalogue["atelier-coat"]["min_tier"] == "connector"
    assert catalogue["runway-gown"]["min_tier"] == "patron"

    with pytest.raises(FashionSystemError) as exc:
        industry.place_supply_order(db, "owner", boutique_id, sku="atelier-coat", qty=1)
    assert exc.value.status_code == 403

    _seed_tier_reputation(db, "owner", tier="connector")
    with pytest.raises(FashionSystemError) as exc:
        industry.place_supply_order(db, "owner", boutique_id, sku="runway-gown", qty=1)
    assert exc.value.status_code == 403

    coat = industry.place_supply_order(db, "owner", boutique_id, sku="atelier-coat", qty=1)
    assert coat["reputation_tier"] == "connector"
    assert coat["discount_percent"] == 5
    assert coat["list_cost"] == 120
    assert coat["paid"] == 114
    assert next(item for item in coat["boutique"]["stock"] if item["item_id"] == "supply:atelier-coat")["qty"] == 1

    _seed_tier_reputation(db, "owner", tier="patron")
    from app import reputation
    rep = reputation.reputation_for(db, "owner")
    assert rep["tier"]["key"] == "patron", rep
    gown = industry.place_supply_order(db, "owner", boutique_id, sku="runway-gown", qty=1)
    assert gown["reputation_tier"] == "patron"
    assert gown["discount_percent"] == 10
    assert gown["list_cost"] == 210
    assert gown["paid"] == 189


# ── Marketplace ─────────────────────────────────────────────────────


def test_marketplace_listing_sale_and_ownership_transfer(db_session):
    db = db_session
    make_account(db, "buyer")
    make_account(db, "other")
    grant_item(db, "seller", "mall:resale-dress", category="dress")
    seed_wallet(db, "buyer", 500)

    listing = industry.create_listing(
        db, "seller", ref_id="mall:resale-dress", title="Slip dress", price=100, rarity="rare",
    )
    listing_id = listing["listing_id"]
    with pytest.raises(FashionSystemError):
        industry.create_listing(db, "seller", ref_id="mall:resale-dress")

    with pytest.raises(FashionSystemError):
        industry.place_market_bid(db, "seller", listing_id, 50)
    bid = industry.place_market_bid(db, "buyer", listing_id, 50)
    assert bid["amount"] == 50
    with pytest.raises(FashionSystemError):
        industry.place_market_bid(db, "buyer", listing_id, 40)
    raised = industry.place_market_bid(db, "buyer", listing_id, 80)
    assert raised["amount"] == 80

    industry.add_wishlist(db, "buyer", "mall:resale-dress", alert_price=150)
    wishlist = industry.list_wishlist(db, "buyer")
    assert wishlist["alerts"][0]["listing_id"] == listing_id

    with pytest.raises(FashionSystemError):
        industry.buy_listing(db, "seller", listing_id)

    buyer_before = mall.get_wallet(db, "buyer")["credits"]
    seller_before = mall.get_wallet(db, "seller")["credits"]
    sold = industry.buy_listing(db, "buyer", listing_id)
    commission = industry.marketplace_commission(100)
    assert sold["paid"] == 100
    assert sold["commission"] == commission
    assert mall.get_wallet(db, "buyer")["credits"] == buyer_before - 100
    assert mall.get_wallet(db, "seller")["credits"] == seller_before + 100 - commission
    assert inventory_service.owns(db, "buyer", "mall:resale-dress")
    assert not inventory_service.owns(db, "seller", "mall:resale-dress")

    assert industry.buy_listing(db, "buyer", listing_id)["replayed"] is True
    with pytest.raises(FashionSystemError):
        industry.buy_listing(db, "other", listing_id)

    history = industry.price_history(db, "mall:resale-dress")
    assert history["count"] == 2
    assert history["high"] == 100


def test_marketplace_offer_accept_and_cancel(db_session):
    db = db_session
    make_account(db, "buyer")
    grant_item(db, "seller", "mall:offer-item", category="top")
    seed_wallet(db, "buyer", 200)
    listing = industry.create_listing(db, "seller", ref_id="mall:offer-item", price=200)

    with pytest.raises(FashionSystemError):
        industry.accept_market_offer(db, "seller", listing["listing_id"], "buyer")

    industry.place_market_bid(db, "buyer", listing["listing_id"], 120, kind="offer")
    sold = industry.accept_market_offer(db, "seller", listing["listing_id"], "buyer")
    assert sold["paid"] == 120
    assert inventory_service.owns(db, "buyer", "mall:offer-item")

    grant_item(db, "seller", "mall:offer-item-2", category="top")
    second = industry.create_listing(db, "seller", ref_id="mall:offer-item-2", price=50)
    cancelled = industry.cancel_listing(db, "seller", second["listing_id"])
    assert cancelled["status"] == "cancelled"
    with pytest.raises(FashionSystemError):
        industry.cancel_listing(db, "seller", second["listing_id"])


def test_counterfeit_report_is_deduplicated(db_session):
    db = db_session
    report = industry.report_counterfeit(db, "alice", target_kind="listing", target_id="lst-1")
    assert report["status"] == "open"
    with pytest.raises(FashionSystemError):
        industry.report_counterfeit(db, "alice", target_kind="listing", target_id="lst-1")


# ── Economy helpers ──────────────────────────────────────────────────


def test_economy_rules_are_transparent_and_bounded(db_session):
    assert industry.marketplace_commission(0) == 0
    assert industry.marketplace_commission(100) == 5
    assert industry.marketplace_commission(10_000) == 500

    common = industry.price_breakdown(100, rarity="common")
    legendary = industry.price_breakdown(100, rarity="legendary")
    assert legendary["retail"] > common["retail"]
    assert common["designer_net"] == common["retail"] - common["manufacturing_cost"] - common["marketplace_commission"]

    guard = industry.inflation_guard([100, 100, 100, 100, 100, 500])
    assert guard["capped"] is True
    assert guard["outliers"] == [500]

    split = industry.royalty_split(1000)
    assert split["total"] == 1000
    assert split["designer"] + split["brand"] + split["platform"] + split["creator"] == 1000


def test_catalogue_preview_tries_on_without_purchasing(db_session):
    db = db_session
    preview = industry.preview_catalogue_item(db, "alice", "look-wedding-gown")
    assert preview["item"]["owned"] is False
    assert preview["fit"]["verdict"]
    assert len(preview["rating"]["dimensions"]) == 11
    assert preview["pricing"]["retail"] > 0
    assert inventory_service.owns(db, "alice", "look-wedding-gown") is False

    with pytest.raises(FashionSystemError):
        industry.preview_catalogue_item(db, "alice", "no-such-piece")


def test_gift_item_moves_ownership_without_creating_currency(db_session):
    db = db_session
    make_account(db, "friend")
    grant_item(db, "alice", "mall:giftable", category="top")

    gifted = industry.gift_item(db, "alice", recipient_id="friend", item_id="mall:giftable", message="For you")
    assert gifted["from"] == "alice"
    assert gifted["to"] == "friend"
    assert inventory_service.owns(db, "friend", "mall:giftable")
    assert not inventory_service.owns(db, "alice", "mall:giftable")

    with pytest.raises(FashionSystemError):
        industry.gift_item(db, "alice", recipient_id="friend", item_id="mall:giftable")
    with pytest.raises(FashionSystemError):
        industry.gift_item(db, "friend", recipient_id="friend", item_id="mall:giftable")
    with pytest.raises(FashionSystemError):
        industry.gift_item(db, "friend", recipient_id="ghost", item_id="mall:giftable")

    grant_item(db, "alice", "mall:listed", category="top")
    industry.create_listing(db, "alice", ref_id="mall:listed")
    with pytest.raises(FashionSystemError):
        industry.gift_item(db, "alice", recipient_id="friend", item_id="mall:listed")


def test_shared_boutique_ownership_splits_sales_and_allows_partner_operations(db_session):
    db = db_session
    for user_id in ("owner", "partner", "buyer", "outsider"):
        make_account(db, user_id)
    seed_wallet(db, "owner", 500)
    seed_wallet(db, "buyer", 5000)
    boutique = industry.open_boutique(db, "owner", name="Shared House")
    boutique_id = boutique["boutique_id"]
    industry.place_supply_order(db, "owner", boutique_id, sku="silk-top", qty=1)

    with pytest.raises(FashionSystemError):
        industry.add_boutique_partner(db, "owner", boutique_id, partner_id="owner", share_percent=10)
    with pytest.raises(FashionSystemError):
        industry.add_boutique_partner(db, "owner", boutique_id, partner_id="missing-player", share_percent=10)
    with pytest.raises(FashionSystemError):
        industry.add_boutique_partner(db, "outsider", boutique_id, partner_id="partner", share_percent=10)

    shared = industry.add_boutique_partner(db, "owner", boutique_id, partner_id="partner", share_percent=25)
    assert shared["partners"][0]["user_id"] == "partner"
    assert shared["partners"][0]["share_percent"] == 25
    with pytest.raises(FashionSystemError):
        industry.add_boutique_partner(db, "owner", boutique_id, partner_id="outsider", share_percent=70)

    industry.set_boutique_pricing(db, "partner", boutique_id, 1.0)
    industry.hire_boutique_staff(db, "partner", boutique_id, name="Aide")
    with pytest.raises(FashionSystemError):
        industry.set_boutique_pricing(db, "outsider", boutique_id, 1.0)
    with pytest.raises(FashionSystemError):
        industry.add_boutique_partner(db, "partner", boutique_id, partner_id="outsider", share_percent=5)
    with pytest.raises(FashionSystemError):
        industry.boutique_sale(db, "partner", boutique_id, "supply:silk-top", qty=1)

    owner_before = mall.get_wallet(db, "owner")["credits"]
    partner_before = mall.get_wallet(db, "partner")["credits"]
    buyer_before = mall.get_wallet(db, "buyer")["credits"]
    sale = industry.boutique_sale(db, "buyer", boutique_id, "supply:silk-top", qty=1)
    assert sale["paid"] == 95
    assert sale["payouts"] == [
        {"user_id": "owner", "amount": 72},
        {"user_id": "partner", "amount": 23},
    ]
    assert mall.get_wallet(db, "owner")["credits"] == owner_before + 72
    assert mall.get_wallet(db, "partner")["credits"] == partner_before + 23
    assert mall.get_wallet(db, "buyer")["credits"] == buyer_before - 95

    report = industry.boutique_report(db, boutique_id)
    assert report["partner_payouts"] == {"partner": 23}

    with pytest.raises(FashionSystemError):
        industry.remove_boutique_partner(db, "partner", boutique_id, "partner")
    removed = industry.remove_boutique_partner(db, "owner", boutique_id, "partner")
    assert removed["partners"] == []

    industry.add_boutique_partner(db, "owner", boutique_id, partner_id="partner", share_percent=10)
    transferred = industry.transfer_boutique(db, "owner", boutique_id, "partner")
    assert transferred["owner_id"] == "partner"
    assert all(entry["user_id"] != "partner" for entry in transferred["partners"])


def test_boutique_rejects_ghost_stock_that_could_never_be_delivered(db_session):
    db = db_session
    make_account(db, "buyer")
    seed_wallet(db, "buyer", 500)
    boutique = industry.open_boutique(db, "owner", name="Ghost Rail")
    boutique_id = boutique["boutique_id"]

    # Unknown ids used to be accepted, took the buyer's credits and delivered
    # no inventory at all.
    with pytest.raises(FashionSystemError):
        industry.stock_boutique(db, "owner", boutique_id, item_id="not-an-inventory-id", price=50)
    with pytest.raises(FashionSystemError):
        industry.stock_boutique(db, "owner", boutique_id, item_id="supply:silk-top", price=50)
    assert industry.get_boutique(db, boutique_id)["stock_units"] == 0


def test_boutique_sale_refuses_legacy_ghost_stock(db_session):
    db = db_session
    make_account(db, "buyer")
    seed_wallet(db, "buyer", 500)
    boutique = industry.open_boutique(db, "owner", name="Legacy Rail")
    boutique_id = boutique["boutique_id"]
    row = db.query(database.FashionBoutique).filter_by(boutique_id=boutique_id).one()
    row.stock = [{"item_id": "legacy-ghost", "name": "Ghost", "price": 10, "qty": 1}]
    db.commit()

    buyer_before = mall.get_wallet(db, "buyer")["credits"]
    with pytest.raises(FashionSystemError):
        industry.boutique_sale(db, "buyer", boutique_id, "legacy-ghost")
    assert mall.get_wallet(db, "buyer")["credits"] == buyer_before


def test_supply_order_idempotency_replays_without_double_charge(db_session):
    db = db_session
    seed_wallet(db, "owner", 500)
    boutique = industry.open_boutique(db, "owner", name="Retry House")
    boutique_id = boutique["boutique_id"]

    first = industry.place_supply_order(db, "owner", boutique_id, sku="silk-top", qty=1, idempotency_key="retry-1")
    after_first = mall.get_wallet(db, "owner")["credits"]
    replay = industry.place_supply_order(db, "owner", boutique_id, sku="silk-top", qty=1, idempotency_key="retry-1")
    assert replay["replayed"] is True
    assert mall.get_wallet(db, "owner")["credits"] == after_first
    assert industry.get_boutique(db, boutique_id)["stock_units"] == first["boutique"]["stock_units"]


def test_boutique_sales_respect_opening_hours(db_session):
    db = db_session
    make_account(db, "buyer")
    seed_wallet(db, "buyer", 500)
    grant_item(db, "owner", "mall:hour-top", category="top")
    boutique = industry.open_boutique(db, "owner", name="Hour House")
    boutique_id = boutique["boutique_id"]
    industry.stock_boutique(db, "owner", boutique_id, item_id="mall:hour-top", price=10)

    # Default trading is 9:00-20:00.
    with pytest.raises(FashionSystemError):
        industry.boutique_sale(db, "buyer", boutique_id, "mall:hour-top", now_hour=22.0)
    sale = industry.boutique_sale(db, "buyer", boutique_id, "mall:hour-top", now_hour=10.0)
    assert sale["paid"] == 10


def test_boutique_opening_hours_handle_overnight_trading(db_session):
    db = db_session
    make_account(db, "buyer")
    seed_wallet(db, "buyer", 500)
    grant_item(db, "owner", "mall:night-top", category="top", quantity=2)
    boutique = industry.open_boutique(db, "owner", name="Night Owl")
    boutique_id = boutique["boutique_id"]
    industry.stock_boutique(db, "owner", boutique_id, item_id="mall:night-top", price=10, qty=2)
    industry.set_boutique_pricing(db, "owner", boutique_id, 1.0, {"open": 20, "close": 2})

    assert industry.boutique_sale(db, "buyer", boutique_id, "mall:night-top", now_hour=23.5)["paid"] == 10
    assert industry.boutique_sale(db, "buyer", boutique_id, "mall:night-top", now_hour=1.0)["paid"] == 10
    with pytest.raises(FashionSystemError):
        industry.boutique_sale(db, "buyer", boutique_id, "mall:night-top", now_hour=12.0)


def test_cancel_production_refunds_unused_materials(db_session):
    db = db_session
    studio = industry.get_studio(db, "canceller")
    fabric_before = studio["materials"]["fabric"]
    order = industry.start_production(db, "canceller", item_name="Scrap coat", quantity=3)
    started = industry.get_studio(db, "canceller")
    assert started["materials"]["fabric"] == fabric_before - 6

    industry.advance_production(db, "canceller", order["order_id"], days=1)
    cancelled = industry.cancel_production(db, "canceller", order["order_id"])
    assert cancelled["status"] == "cancelled"

    refunded = industry.get_studio(db, "canceller")
    assert refunded["materials"]["fabric"] > started["materials"]["fabric"]
    assert refunded["materials"]["fabric"] <= fabric_before

    with pytest.raises(FashionSystemError):
        industry.cancel_production(db, "canceller", order["order_id"])
