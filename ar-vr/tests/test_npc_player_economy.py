"""NPC business ORV patronage and local stock purchases from player boutiques."""

from __future__ import annotations

from app import database, mall
from app.fashion import industry
from app.npc import life as npc_life
from app.npc import player_economy as npc_player_economy
from app.npc import society as npc_society
from fashion_support import make_account, seed_wallet


def test_patronage_funds_npc_business_purchases_from_player_boutique(db_session):
    db = db_session
    for user_id in ("loop-patron", "loop-owner", "loop-partner"):
        make_account(db, user_id)
    seed_wallet(db, "loop-patron", 1000)
    seed_wallet(db, "loop-owner", 500)

    boutique = industry.open_boutique(db, "loop-owner", name="Loop Rail")
    boutique_id = boutique["boutique_id"]
    industry.place_supply_order(db, "loop-owner", boutique_id, sku="silk-top", qty=2)
    industry.add_boutique_partner(
        db, "loop-owner", boutique_id, partner_id="loop-partner", share_percent=20,
    )

    juno = npc_life.load_or_create(db, "juno")
    npc_society.ensure_society(juno)
    opened = npc_society.open_business(juno, name="Juno's Window", kind="boutique", day=0.0, capital=10.0)
    assert opened["opened"] is True
    db.commit()

    patronage = npc_player_economy.patronize_business(
        db, "loop-patron", "juno", amount=100, day=1.0, idempotency_key="loop-patronage",
    )
    assert patronage["patronized"] is True
    assert patronage["npc_wallet_credits"] == 100

    owner_before = mall.get_wallet(db, "loop-owner")["credits"]
    partner_before = mall.get_wallet(db, "loop-partner")["credits"]
    shopping = npc_player_economy.shop_local_boutiques(db, "gateway-a", now=1.0, limit=5)
    assert shopping["count"] == 1
    purchase = shopping["purchased"][0]
    assert purchase["npc_id"] == "juno"
    assert purchase["paid"] == 95
    assert purchase["boutique_id"] == boutique_id

    assert mall.get_wallet(db, "juno")["credits"] == 5
    assert mall.get_wallet(db, "loop-owner")["credits"] == owner_before + 76
    assert mall.get_wallet(db, "loop-partner")["credits"] == partner_before + 19
    assert industry.get_boutique(db, boutique_id)["stock_units"] == 1

    sale = db.query(database.FashionBoutiqueSale).filter_by(buyer_id="juno").one()
    assert sale.price == 95
    assert sale.payouts == [
        {"user_id": "loop-owner", "amount": 76},
        {"user_id": "loop-partner", "amount": 19},
    ]

    db.expire_all()
    juno = npc_life.load_or_create(db, "juno")
    business = (juno.career or {})["business"]
    assert business["last_orv_purchase_day"] == 1
    assert business["orv_spent_total"] == 95.0
    assert business["stock"] == opened.get("stock", 10) + 1

    repeat = npc_player_economy.shop_local_boutiques(db, "gateway-a", now=1.0, limit=5)
    assert repeat["count"] == 0
