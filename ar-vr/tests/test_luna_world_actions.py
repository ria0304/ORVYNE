"""Luna game-state actions + NPC world-event memory."""

from __future__ import annotations

import asyncio

import sqlalchemy
from app import database, mall
from app.luna.tools import execute_tool
from app.npc import friendship as npc_friendship
from sqlalchemy.orm import sessionmaker


def _db(monkeypatch, tmp_path):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'luna-world.db'}",
        future=True, connect_args={"check_same_thread": False},
    )
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    return database.get_db_session()


def _confirmed(tool, user_id, db, args):
    staged = asyncio.run(execute_tool(tool, user_id, db, args))
    assert staged.confirmation_required is True
    assert staged.confirmation_token
    return asyncio.run(execute_tool(tool, user_id, db, {}, confirm_token=staged.confirmation_token))


def test_wear_outfit_replaces_shared_avatar_outfit(monkeypatch, tmp_path):
    db = _db(monkeypatch, tmp_path)
    try:
        db.add(database.AvatarEquippedItems(
            user_id="u", slot="top", source="custom", item_id="old", name="Old top", category="top",
        ))
        db.commit()
        result = _confirmed("wear_outfit", "u", db, {"items": [
            {"slot": "top", "source": "custom", "item_id": "new", "name": "Cream blouse", "category": "top", "color": "#eee"},
            {"slot": "shoes", "source": "custom", "item_id": "boots", "name": "Brown boots", "category": "shoes"},
        ]})
        assert result.ok is True, result.error
        rows = db.query(database.AvatarEquippedItems).filter_by(user_id="u").all()
        assert {row.slot for row in rows} == {"top", "shoes"}
        assert {row.item_id for row in rows} == {"new", "boots"}
    finally:
        db.close()


def test_place_furniture_and_style_home_persist(monkeypatch, tmp_path):
    db = _db(monkeypatch, tmp_path)
    try:
        placed = _confirmed("place_furniture", "u", db, {
            "kind": "lamp", "room_id": "living", "x": 2, "z": 2, "color": "#c49a6c",
        })
        assert placed.ok is True, placed.error
        assert placed.data["placed"][0]["kind"] == "lamp"

        styled = _confirmed("style_home", "u", db, {"lighting": "romantic", "wall_colors": {"living": "#8d3f3a"}})
        assert styled.ok is True, styled.error
        assert styled.data["lighting"] == "romantic"
        assert styled.data["wall_colors"]["living"] == "#8d3f3a"
    finally:
        db.close()


def test_place_furniture_requires_crafted_workbench_ownership(monkeypatch, tmp_path):
    from app.services import inventory_service

    db = _db(monkeypatch, tmp_path)
    try:
        args = {"kind": "workbench", "room_id": "living", "x": 2, "z": 2}
        blocked = _confirmed("place_furniture", "u", db, args)
        assert blocked.ok is False
        assert "Craft it first" in (blocked.error or "")

        inventory_service.record_craft_item(
            db, "u", "workbench", transaction_id="test-luna-craft-bench", commit=True,
        )
        placed = _confirmed("place_furniture", "u", db, args)
        assert placed.ok is True, placed.error
        assert placed.data["furniture"][0]["kind"] == "workbench"
    finally:
        db.close()


def test_place_furniture_reusing_id_cannot_bypass_crafted_gate(monkeypatch, tmp_path):
    db = _db(monkeypatch, tmp_path)
    try:
        placed = _confirmed("place_furniture", "u", db, {
            "id": "reuse-1", "kind": "sofa", "room_id": "living", "x": 2, "z": 2,
        })
        assert placed.ok is True, placed.error
        blocked = _confirmed("place_furniture", "u", db, {
            "id": "reuse-1", "kind": "workbench", "room_id": "living", "x": 2, "z": 2,
        })
        assert blocked.ok is False
        assert "Craft it first" in (blocked.error or "")
    finally:
        db.close()


def test_buy_item_uses_orvyne_credits_and_shop_reads_wallet(monkeypatch, tmp_path):
    db = _db(monkeypatch, tmp_path)
    try:
        product = next(iter(mall.PRODUCTS.values()))
        shop = asyncio.run(execute_tool("get_shop", "u", db, {"query": product["name"]}))
        assert shop.ok is True
        assert shop.data["wallet"]["credits"] == 300
        assert any(row["product_id"] == product["id"] for row in shop.data["products"])

        bought = _confirmed("buy_item", "u", db, {"product_id": product["id"], "qty": 1})
        assert bought.ok is True, bought.error
        assert bought.data["wallet"]["credits"] < 300
    finally:
        db.close()


def test_missing_catalogue_product_is_refused(monkeypatch, tmp_path):
    db = _db(monkeypatch, tmp_path)
    try:
        staged = asyncio.run(execute_tool("buy_item", "u", db, {"product_id": "does-not-exist"}))
        assert staged.confirmation_required is True
        refused = asyncio.run(execute_tool(
            "buy_item", "u", db, {}, confirm_token=staged.confirmation_token,
        ))
        assert refused.ok is False
        assert "not sold" in (refused.error or "")
        assert db.query(database.MallOrders).filter_by(user_id="u").count() == 0
    finally:
        db.close()


def test_npc_remembers_world_events_once(monkeypatch, tmp_path):
    db = _db(monkeypatch, tmp_path)
    try:
        body = {
            "items": [], "hour": 14, "weather": "clear", "day_index": 3,
            "location_id": "lane-boutique", "location_label": "Lane Boutique",
            "scheduled_line": "", "activity": "welcoming visitors",
            "world_events": [{"kind": "purchase", "label": "bought a gold ring", "day": 3, "location": "Jewellery District"}],
        }
        first = npc_friendship.process_talk(db, "u", "mara", body)
        db.commit()
        labels = [event["label"] for event in first["memories"]]
        assert "bought a gold ring" in labels
        assert any(label.startswith("Talked at") for label in labels)
        assert "picked up bought a gold ring" in first["reply"]

        second = npc_friendship.process_talk(db, "u", "mara", body)
        db.commit()
        assert second["remembered"] == []
        assert len(second["memories"]) == len(first["memories"])

        row = db.query(database.NpcFriendship).filter_by(user_id="u", npc_id="mara").one()
        assert len(row.memories) <= npc_friendship.MAX_MEMORIES
        payload = npc_friendship.friendships_payload(db, "u")
        mara = next(entry for entry in payload if entry["npc_id"] == "mara")
        assert any(memory["label"] == "bought a gold ring" for memory in mara["memories"])
    finally:
        db.close()


def test_travel_to_records_session_visit_and_journey(monkeypatch, tmp_path):
    db = _db(monkeypatch, tmp_path)
    try:
        result = _confirmed("travel_to", "u", db, {"destination_id": "orvyne-beach"})
        assert result.ok is True, result.error
        assert result.data["destination"]["destination_id"] == "orvyne-beach"
        assert result.data["session"]["phase"] == "active"
        assert result.data["visit"]["visit_count"] == 1
        assert "discover" in result.data["journey_stages_completed"]

        session = db.query(database.WorldDestinationSessions).filter_by(
            user_id="u", destination_id="orvyne-beach",
        ).one()
        assert session.phase == "active"
        visits = db.query(database.WorldDestinationVisits).filter_by(
            user_id="u", destination_id="orvyne-beach",
        ).one()
        assert visits.visit_count == 1
        stages = {
            row.stage for row in db.query(database.WorldJourneyProgress).filter_by(user_id="u").all()
            if row.completed
        }
        assert "discover" in stages
    finally:
        db.close()


def test_travel_to_rejects_unknown_destination(monkeypatch, tmp_path):
    db = _db(monkeypatch, tmp_path)
    try:
        staged = asyncio.run(execute_tool("travel_to", "u", db, {"destination_id": "not-a-place"}))
        assert staged.confirmation_required is True
        result = asyncio.run(execute_tool(
            "travel_to", "u", db, {}, confirm_token=staged.confirmation_token,
        ))
        assert result.ok is False
        assert "Unknown destination" in (result.error or "")
    finally:
        db.close()


def test_interact_with_object_persists_and_queues_history(monkeypatch, tmp_path):
    db = _db(monkeypatch, tmp_path)
    try:
        result = _confirmed("interact_with_object", "u", db, {
            "object_key": "home:kitchen:door", "kind": "door", "action": "open",
        })
        assert result.ok is True, result.error
        assert result.data["state"]["open"] is True
        jobs = db.execute(
            database.JOBS_TABLE.select().where(database.JOBS_TABLE.c.job_type == "world_history_write")
        ).mappings().all()
        assert jobs
        assert any(dict(job)["payload"]["change_type"] == "object" for job in jobs)
    finally:
        db.close()


def test_chat_travel_request_resolves_known_destination():
    from app.luna.chat_actions import detect_chat_tool, resolve_chat_tool_plan

    plan = detect_chat_tool("take me to the orvyne beach")
    assert plan["tool"] == "travel_to"
    resolved = resolve_chat_tool_plan(plan, {}, destinations=[
        {"destination_id": "orvyne-beach", "name": "ORVYNE Beach"},
    ])
    assert resolved["args"] == {"destination_id": "orvyne-beach"}

    unknown = resolve_chat_tool_plan(
        detect_chat_tool("go to the moon"), {}, destinations=[
            {"destination_id": "orvyne-beach", "name": "ORVYNE Beach"},
        ],
    )
    assert unknown["tool"] == "get_destinations"


def test_luna_reads_reputation_and_shared_businesses(monkeypatch, tmp_path):
    from app.fashion import industry

    db = _db(monkeypatch, tmp_path)
    try:
        for user_id in ("luna-owner", "luna-partner"):
            db.add(database.Account(
                id=user_id, email=f"{user_id}@example.invalid", full_name=user_id,
                username=user_id, password_hash="x",
            ))
        db.commit()
        boutique = industry.open_boutique(db, "luna-owner", name="Luna Rail")
        industry.add_boutique_partner(
            db, "luna-owner", boutique["boutique_id"],
            partner_id="luna-partner", share_percent=30,
        )

        owned = asyncio.run(execute_tool("get_my_businesses", "luna-owner", db, {}))
        assert owned.ok is True, owned.error
        assert owned.data["owned"][0]["role"] == "owner"
        assert owned.data["owned"][0]["share_percent"] == 70
        assert owned.data["partnered"] == []

        partnered = asyncio.run(execute_tool("get_my_businesses", "luna-partner", db, {}))
        assert partnered.ok is True, partnered.error
        assert partnered.data["partnered"][0]["role"] == "partner"
        assert partnered.data["partnered"][0]["share_percent"] == 30

        reputation = asyncio.run(execute_tool("get_reputation", "luna-owner", db, {}))
        assert reputation.ok is True, reputation.error
        assert reputation.data["tier"]["key"] == "newcomer"
        assert reputation.data["perks"]["wholesale_discount_percent"] == 0
        assert "breakdown" in reputation.data
    finally:
        db.close()


def test_chat_routes_reputation_and_business_questions_to_tools():
    from app.luna.chat_actions import detect_chat_tool

    assert detect_chat_tool("what is my reputation?")["tool"] == "get_reputation"
    assert detect_chat_tool("show my business report")["tool"] == "get_my_businesses"
    assert detect_chat_tool("open my boutique")["tool"] == "get_my_businesses"
    assert detect_chat_tool("what businesses are open?")["tool"] == "get_npc_businesses"
    assert detect_chat_tool("who is driving the shared ride?")["tool"] == "get_vehicle"
    support = detect_chat_tool("support Juno's shop with 50 ORV")
    assert support["tool"] == "patronize_npc_business"
    assert support["args"] == {"npc_id": "juno", "amount": 50}


def test_luna_lists_and_patronizes_npc_businesses(monkeypatch, tmp_path):
    from app.npc import life as npc_life
    from app.npc import society as npc_society

    db = _db(monkeypatch, tmp_path)
    try:
        db.add(database.Account(
            id="luna-patron", email="luna-patron@example.invalid", full_name="Patron",
            username="luna-patron", password_hash="x",
        ))
        db.commit()
        mall.apply_credit_delta(
            db, "luna-patron", amount=100, kind="test_seed", description="patronage",
            idempotency_key="seed:luna-patron",
        )
        juno = npc_life.load_or_create(db, "juno")
        npc_society.ensure_society(juno)
        assert npc_society.open_business(juno, name="Juno's Window", kind="boutique", day=0.0, capital=10.0)["opened"] is True
        db.commit()

        listed = asyncio.run(execute_tool("get_npc_businesses", "luna-patron", db, {}))
        assert listed.ok is True, listed.error
        assert any(row["npc_id"] == "juno" and row["business_name"] == "Juno's Window" for row in listed.data["businesses"])

        supported = _confirmed("patronize_npc_business", "luna-patron", db, {"npc_id": "juno", "amount": 50})
        assert supported.ok is True, supported.error
        assert supported.data["patronized"] is True
        assert supported.data["npc_wallet_credits"] == 50
        assert mall.get_wallet(db, "luna-patron")["credits"] == 350
        assert mall.get_wallet(db, "juno")["credits"] == 50
    finally:
        db.close()


def test_luna_reads_and_changes_shared_vehicle_seats(monkeypatch, tmp_path):
    from app import vehicle_sessions

    db = _db(monkeypatch, tmp_path)
    try:
        vehicle_sessions.enter(db, "lane-shuttle", "neighbour")
        listed = asyncio.run(execute_tool("get_vehicle", "u", db, {}))
        assert listed.ok is True, listed.error
        shuttle = next(row for row in listed.data["shared"] if row["vehicle_id"] == "lane-shuttle")
        assert shuttle["driver_user_id"] == "neighbour"

        seated = _confirmed("set_vehicle_seat", "u", db, {"vehicle_id": "lane-shuttle", "action": "enter"})
        assert seated.ok is True, seated.error
        assert "u" in seated.data["session"]["occupants"]

        left = _confirmed("set_vehicle_seat", "u", db, {"vehicle_id": "lane-shuttle", "action": "exit"})
        assert left.ok is True, left.error
        assert "u" not in left.data["session"]["occupants"]
    finally:
        db.close()


def test_luna_reports_production_orders(monkeypatch, tmp_path):
    from app.fashion.industry import studio as fashion_studio
    from app.luna.chat_actions import detect_chat_tool

    assert detect_chat_tool("what's in production?")["tool"] == "get_production"
    assert detect_chat_tool("show my studio orders")["tool"] == "get_production"
    assert detect_chat_tool("what am I making")["tool"] == "get_production"

    db = _db(monkeypatch, tmp_path)
    try:
        fashion_studio.get_studio(db, "luna-maker")
        first = fashion_studio.start_production(db, "luna-maker", item_name="Luna Coat", day=2)
        second = fashion_studio.start_production(db, "luna-maker", item_name="Luna Scarf", day=2)
        fashion_studio.advance_production(db, "luna-maker", first["order_id"], days=10)

        result = asyncio.run(execute_tool("get_production", "luna-maker", db, {}))
        assert result.ok is True, result.error
        assert result.data["total"] == 2
        assert result.data["counts"] == {"completed": 1, "running": 1}
        assert [order["order_id"] for order in result.data["active"]] == [second["order_id"]]
        assert result.data["active"][0]["progress"] == 0
    finally:
        db.close()
