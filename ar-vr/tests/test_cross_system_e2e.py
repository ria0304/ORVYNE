"""End-to-end cross-system integration test across world, economy, NPCs,
multiplayer, vehicles, and Luna's shared-world awareness.
"""

from __future__ import annotations

import asyncio
import uuid
from unittest.mock import AsyncMock

import pytest
import sqlalchemy
from app import auth, config, database
from app.game import clock as game_clock
from app.luna.context import build_luna_context
from app.main import app
from app.npc import life as npc_life
from app.npc import runtime as npc_runtime
from app.presence import store as presence_store
from app.presence.core import core as presence
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture(autouse=True)
def _reset_presence():
    presence.reset_presence_hub()
    yield
    presence.reset_presence_hub()


@pytest.fixture
def e2e_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'cross_system.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(config, "GARMENTS_DIR", str(tmp_path / "garments"), raising=True)
    monkeypatch.setattr(config, "CAPTURES_DIR", str(tmp_path / "captures"), raising=True)
    monkeypatch.setattr(auth, "link_wya", AsyncMock(return_value="unavailable"), raising=True)
    monkeypatch.setattr(auth, "link_tryon", AsyncMock(return_value="unavailable"), raising=True)
    monkeypatch.setattr(
        presence_store,
        "create_presence_store",
        presence_store.DatabasePresenceStore,
        raising=True,
    )
    database.init_db()
    with TestClient(app) as client:
        yield client
    engine.dispose()


def _register(client: TestClient, name: str) -> tuple[str, dict[str, str]]:
    email = f"e2e-{uuid.uuid4().hex[:10]}@example.com"
    resp = client.post(
        "/api/auth/register",
        json={"email": email, "password": "correct-horse-1", "full_name": name},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["user"]["id"], {"Authorization": f"Bearer {data['access_token']}"}


def test_cross_system_world_economy_npcs_and_multiplayer(e2e_client: TestClient, monkeypatch):
    monkeypatch.setattr(game_clock, "current_hour", lambda db, user_id: 12.0)
    alice_id, h_alice = _register(e2e_client, "Alice E2E")
    bob_id, h_bob = _register(e2e_client, "Bob E2E")

    # 1. Multiplayer: both players enter the same destination instance.
    ent_a = e2e_client.post(
        "/api/world/multiplayer/sessions/enter",
        headers=h_alice,
        json={"destination_id": "central-plaza", "kind": "public", "idempotency_key": f"e2e-a-{uuid.uuid4().hex}"},
    )
    assert ent_a.status_code == 200, ent_a.text
    inst_id = ent_a.json()["instance"]["id"]

    ent_b = e2e_client.post(
        "/api/world/multiplayer/sessions/enter",
        headers=h_bob,
        json={"destination_id": "central-plaza", "kind": "public", "idempotency_key": f"e2e-b-{uuid.uuid4().hex}"},
    )
    assert ent_b.status_code == 200, ent_b.text
    assert ent_b.json()["instance"]["id"] == inst_id

    # 2. World shared objects: Alice toggles a shared plaza lamp; Bob sees it.
    inter = e2e_client.post(
        "/api/world/objects/interact",
        headers=h_alice,
        json={
            "object_key": "plaza:lamp:1",
            "kind": "streetlight",
            "location_id": "central-plaza",
            "action": "toggle",
            "shared": True,
        },
    )
    assert inter.status_code == 200, inter.text
    bob_objs = e2e_client.get("/api/world/objects?location_id=central-plaza", headers=h_bob)
    assert bob_objs.status_code == 200, bob_objs.text
    assert any(o["object_key"] == "plaza:lamp:1" for o in bob_objs.json().get("objects", []))

    # 3. NPCs: Create an NPC at central-plaza, run background tick, and interact.
    npc_id = f"npc-e2e-{uuid.uuid4().hex[:6]}"
    db = database.get_db_session()
    try:
        state = npc_life.load_or_create(db, npc_id, name="Sora", archetype="stylist", home_place="central-plaza")
        state.simulated_until = 0.0
        npc_life.save(db, state, commit=True)
        db.add(database.PlayerState(user_id=alice_id, current_room="central-plaza", pos_x=1.0, pos_y=0.0, pos_z=2.0))
        db.commit()
        tick_res = npc_runtime.run_npc_tick(db, gateway_id="e2e-gw", now=24.0, budget=5)
        assert tick_res["simulated"] >= 1
    finally:
        db.close()

    # 4. Economy & Player-operated business: Alice opens a boutique, orders wholesale supply, Bob buys.
    boutique_resp = e2e_client.post(
        "/api/fashion/boutiques",
        headers=h_alice,
        json={"name": "Plaza Atelier", "district": "central-plaza", "theme": "minimal"},
    )
    assert boutique_resp.status_code in (200, 201), boutique_resp.text
    boutique_id = boutique_resp.json()["boutique"]["boutique_id"]

    supply_resp = e2e_client.post(
        f"/api/fashion/boutiques/{boutique_id}/supply-orders",
        headers=h_alice,
        json={"sku": "silk-top", "quantity": 2},
    )
    assert supply_resp.status_code in (200, 201), supply_resp.text
    stocked_items = supply_resp.json().get("boutique", {}).get("stock") or []
    item_id = stocked_items[0]["item_id"]

    bob_wallet_before = e2e_client.get("/api/mall/wallet", headers=h_bob).json()["wallet"]["credits"]
    buy_resp = e2e_client.post(
        f"/api/fashion/boutiques/{boutique_id}/sales",
        headers=h_bob,
        json={"item_id": item_id, "qty": 1},
    )
    assert buy_resp.status_code == 200, buy_resp.text
    bob_wallet_after = e2e_client.get("/api/mall/wallet", headers=h_bob).json()["wallet"]["credits"]
    assert bob_wallet_after < bob_wallet_before

    # 5. Vehicles: Alice drives a shared shuttle, Bob boards as passenger.
    v_alice = e2e_client.post(
        "/api/vehicles/shuttle-e2e/session",
        headers=h_alice,
        json={"action": "enter", "position": [2.0, 0.0, 3.0], "yaw": 0.0},
    )
    assert v_alice.status_code == 200, v_alice.text
    assert v_alice.json()["session"]["driver_user_id"] == alice_id

    v_bob = e2e_client.post(
        "/api/vehicles/shuttle-e2e/session",
        headers=h_bob,
        json={"action": "enter"},
    )
    assert v_bob.status_code == 200, v_bob.text
    assert bob_id in v_bob.json()["session"]["occupants"]

    # 6. Presence WS + Luna world awareness: both connect to mall, Luna sees shared state.
    with e2e_client.websocket_connect(f"/api/world/presence?token={h_alice['Authorization'].split()[1]}&scope=mall"):
        with e2e_client.websocket_connect(f"/api/world/presence?token={h_bob['Authorization'].split()[1]}&scope=mall"):
            db2 = database.get_db_session()
            try:
                ctx = asyncio.run(build_luna_context(alice_id, db2, wya_token=None))
                world = ctx.world.value
                assert world["presence_scope"] == "mall"
                assert any(p["user_id"] == bob_id for p in world["nearby_players"])
                assert world["active_instance"]["id" if "id" in world["active_instance"] else "instance_id"] == inst_id
                assert world["active_vehicle"]["vehicle_id"] == "shuttle-e2e"
                assert any(n["name"] == "Sora" for n in world["nearby_npcs"])
                assert any(o["object_key"] == "plaza:lamp:1" for o in world["shared_objects"])
            finally:
                db2.close()
