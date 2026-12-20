"""Cross-phase acceptance: the eight ORVYNE scenarios end to end.

Each test drives the real gateway HTTP API against an isolated database (or a
real uvicorn server for WebSockets) and asserts persisted state. External
services that are not running locally (WYA/TryOn) are either replaced by a
controlled outage to prove durable fallback, or exercised through their local
deterministic endpoints.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import httpx
import pytest
import sqlalchemy
from app import auth, config, database, job_worker, mall
from app.presence.core import core as presence
from app.world import simulation as world_simulation
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from ws_support import live_server, open_socket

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
}


@pytest.fixture(autouse=True)
def _reset_presence_hub():
    presence.reset_presence_hub()
    yield
    presence.reset_presence_hub()


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'scenarios.db'}",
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
    database.init_db()
    client = TestClient(app)
    yield client
    client.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def wallet_credits(client: TestClient, hdrs: dict[str, str]) -> int:
    return client.get("/api/mall/wallet", headers=hdrs).json()["wallet"]["credits"]


# ── Scenario 1 — Living world ────────────────────────────────────────────────

def test_scenario_1_living_world_progresses_and_persists(isolated_client):
    client = isolated_client
    user = "scenario1-player"
    h = headers(user)

    # 2. Time and weather load from the shared simulation.
    first = client.get("/api/world/state", headers=h)
    assert first.status_code == 200, first.text
    state = first.json()
    assert state["weather"] in world_simulation.WEATHER_TYPES
    assert state["season"] in world_simulation.SEASONS
    day_at_entry = state["simulation"]["day_index"]
    assert isinstance(day_at_entry, int)

    # 3. NPCs have a schedule, a destination and an activity.
    npcs = client.get("/api/npcs", headers=h, params={"hour": 12}).json()["npcs"]
    assert npcs and all(n["activity"] and n["room_id"] for n in npcs)

    # 4. Weather reaches NPC behaviour (rain changes the outfit hint).
    rainy = client.get(
        "/api/npc-depth/state", headers=h,
        params={"npc_id": "lumi", "hour": 12, "weather": "rain", "district": "lane"},
    )
    assert rainy.status_code == 200, rainy.text
    assert rainy.json()["outfit_hint"]["palette"] == "rainproof"
    clear = client.get(
        "/api/npc-depth/state", headers=h,
        params={"npc_id": "lumi", "hour": 12, "weather": "clear", "district": "lane"},
    )
    assert clear.json()["outfit_hint"]["palette"] != "rainproof"

    # 1 + 5 + 6. Enter a destination, pick rain, talk to an NPC, and save.
    saved = client.put(
        "/api/world/state", headers=h,
        json={"visited_rooms": ["lane", "gallery"], "weather": "rain"},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["weather"] == "rain"
    assert saved.json()["visited_rooms"] == ["lane", "gallery"]

    talked = client.post(
        "/api/npcs/lumi/interact", headers=h, params={"hour": 12, "luna_present": True},
    )
    assert talked.status_code == 200, talked.text
    assert talked.json()["familiarity"] == 1
    assert "Luna" in talked.json()["reply"]

    # 7 + 9. Leave (new client) and return: world and changes persisted.
    returning = TestClient(app)
    try:
        again = returning.get("/api/world/state", headers=h).json()
        assert again["visited_rooms"] == ["lane", "gallery"]
        assert again["weather"] == "rain"
        lumi = next(
            n for n in returning.get("/api/npcs", headers=h, params={"hour": 12}).json()["npcs"]
            if n["npc_id"] == "lumi"
        )
        assert lumi["familiarity"] == 1
    finally:
        returning.close()

    # 8. Time passed while offline: the world has advanced consistently.
    session = database.SessionLocal()
    try:
        row = session.query(database.WorldStates).filter_by(user_id=user).first()
        row.game_clock_anchor_at = datetime.now(timezone.utc) - timedelta(days=2, hours=1)
        session.commit()
    finally:
        session.close()
    resumed = client.get("/api/world/state", headers=h).json()
    assert resumed["simulation"]["day_index"] >= day_at_entry + 2
    assert resumed["visited_rooms"] == ["lane", "gallery"]
    # The world clock is deterministic: reading again in the same moment matches.
    assert client.get("/api/world/state", headers=h).json()["simulation"]["day_index"] == resumed["simulation"]["day_index"]


# ── Scenario 2 — Complete fashion experience ─────────────────────────────────

def test_scenario_2_complete_fashion_experience(isolated_client, monkeypatch):
    client = isolated_client
    user = "scenario2-player"
    h = headers(user)

    # 1. Discover an affordable piece through the authored catalogue.
    catalogue = client.get("/api/velaris/catalogue", headers=h).json()
    piece = min(catalogue["pieces"], key=lambda p: p["price"])
    assert piece["owned"] is False
    price = piece["price"]
    assert 0 < price <= 300

    # 2. TryOn's local parametric fit report works without the external service.
    fit = client.post(
        "/api/tryon/fit", headers=h,
        json={"garment": {"category": "top", "fabric": "silk", "size": "M"}, "avatar": {"build": 1.0}},
    )
    assert fit.status_code == 200, fit.text
    assert fit.json()["source"] == "local-deterministic"

    # 3 + 4. Buy once; marketplace transfer is ledgered and idempotent.
    buy_headers = {**h, "Idempotency-Key": "scenario2-buy-1"}
    bought = client.post(f"/api/velaris/catalogue/{piece['id']}/purchase", headers=buy_headers)
    assert bought.status_code == 200, bought.text
    assert bought.json()["total"] == price
    replay = client.post(f"/api/velaris/catalogue/{piece['id']}/purchase", headers=buy_headers)
    assert replay.status_code == 200 and replay.json()["replayed"] is True
    assert wallet_credits(client, h) == 300 - price
    ledger = client.get("/api/mall/transactions", headers=h).json()["transactions"]
    assert sum(1 for tx in ledger if tx["amount"] == -price) == 1

    # 5. Unified inventory receives the item.
    inventory = client.get("/api/inventory", headers=h).json()["items"]
    assert any(row["item_id"] == f"mall:{piece['id']}" for row in inventory)

    # 6. Wardrobe synchronizes: even with WYA unreachable, durable ownership shows.
    class DownWya:
        async def get_wardrobe(self, token):
            raise RuntimeError("wya offline")

    monkeypatch.setattr("app.routes.wardrobe.get_wya_service", lambda: DownWya())
    monkeypatch.setattr("app.routes.wardrobe.get_wya_token", lambda uid: "tok", raising=True)
    wardrobe = client.get("/api/wardrobe", headers=h)
    assert wardrobe.status_code == 200, wardrobe.text
    assert wardrobe.json()["wya_available"] is False
    assert any(row["item_id"] == f"mall:{piece['id']}" for row in wardrobe.json()["items"])

    # 7 + 8. Equip the owned item; appearance reflects ownership.
    outfit_item = {
        "slot": piece["slot"], "source": "velaris", "item_id": f"mall:{piece['id']}",
        "name": piece["name"], "category": piece["slot"],
    }
    equipped = client.put("/api/identity/outfit", headers=h, json={"items": [outfit_item]})
    assert equipped.status_code == 200, equipped.text
    appearance = client.get("/api/identity/appearance", headers=h).json()
    assert appearance["saved"] is True
    slot = appearance["slots"][piece["slot"]]
    assert slot["owned"] is True and slot["ownership"] == "gateway"
    assert slot["item_id"] == f"mall:{piece['id']}"

    # 9. Ownership and appearance survive reconnecting.
    reconnected = TestClient(app)
    try:
        again = reconnected.get("/api/identity/outfit", headers=h).json()
        assert any(i["item_id"] == f"mall:{piece['id']}" for i in again["items"])
    finally:
        reconnected.close()


# ── Scenario 3 — NPC relationship and memory ─────────────────────────────────

def test_scenario_3_npc_relationship_persists_and_is_private(isolated_client):
    client = isolated_client
    alice, bob = "scenario3-alice", "scenario3-bob"
    ha, hb = headers(alice), headers(bob)

    # 1 + 2. Meet and interact several times.
    first = client.post("/api/npcs/lumi/interact", headers=ha, params={"hour": 9}).json()
    second = client.post("/api/npcs/lumi/interact", headers=ha, params={"hour": 9}).json()
    third = client.post("/api/npcs/lumi/interact", headers=ha, params={"hour": 9}).json()
    assert first["familiarity"] == 1 and second["familiarity"] == 2 and third["familiarity"] == 3
    assert first["tier"] == "stranger" and third["tier"] == "acquaintance"
    # 3. The NPC recorded the visit history (memory is concrete, not invented).
    assert len({first["topic"], second["topic"], third["topic"]}) == 3
    assert "Last time you stopped by" in third["reply"]

    # 4 + 5. Relationship state and reactions change in later interactions.
    lumi = next(n for n in client.get("/api/npcs", headers=ha).json()["npcs"] if n["npc_id"] == "lumi")
    assert lumi["familiarity"] == 3
    assert lumi["interaction_count"] == 3
    assert len(lumi["history"]) == 3

    # 6. After a restart the relationship and memories are still there.
    restarted = TestClient(app)
    try:
        after = next(
            n for n in restarted.get("/api/npcs", headers=ha).json()["npcs"] if n["npc_id"] == "lumi"
        )
        assert after["familiarity"] == 3
        assert len(after["history"]) == 3
        fourth = restarted.post("/api/npcs/lumi/interact", headers=ha, params={"hour": 10}).json()
        assert fourth["familiarity"] == 4
    finally:
        restarted.close()

    # Privacy: another player's relationship is independent.
    bobs = next(n for n in client.get("/api/npcs", headers=hb).json()["npcs"] if n["npc_id"] == "lumi")
    assert bobs["familiarity"] == 0 and bobs["history"] == []


# ── Scenario 4 — Multiplayer home visit ──────────────────────────────────────

def _ws_connect(client: httpx.Client, token: str, scope: str):
    return open_socket(str(client.base_url), f"/api/world/presence?token={token}&scope={scope}")


def test_scenario_4_multiplayer_home_visit():
    host = f"scenario4-host-{uuid.uuid4().hex[:6]}"
    visitor = f"scenario4-visitor-{uuid.uuid4().hex[:6]}"
    hh, hv = headers(host), headers(visitor)

    with live_server(app) as base:
        with httpx.Client(base_url=base, timeout=30) as client:
            # 1 + 3. Host owns a home and invites a friend; permissions validate.
            assert client.get("/api/social/me/profile", headers=hh).status_code == 200
            assert client.get("/api/social/me/profile", headers=hv).status_code == 200
            req = client.post("/api/social/friend-requests", headers=hv, json={"user_id": host})
            rid = req.json()["request_id"]
            assert client.post("/api/social/friend-requests/accept", headers=hh, json={"request_id": rid}).status_code == 200
            assert client.put("/api/social/me/profile", headers=hh, json={"home_visit_policy": "invite"}).status_code == 200
            invite = client.post("/api/social/home-invites", headers=hh, json={"invitee_user_id": visitor})
            assert invite.status_code == 200, invite.text
            accepted = client.post(
                "/api/social/home-invites/accept", headers=hv,
                json={"invite_id": invite.json()["invite_id"]},
            )
            assert accepted.status_code == 200, accepted.text
            session_id = accepted.json()["session_id"]

            # 5. Host furnishes the home; state is durable.
            placed = client.post(
                "/api/furniture/save", headers=hh,
                json={
                    "furniture_type": "lamp", "room_id": "living",
                    "position_x": 1, "position_y": 0, "position_z": 2, "rotation_y": 0,
                },
            )
            assert placed.status_code == 200, placed.text
            furniture_id = placed.json()["furniture_id"]

            # 2 + 4. Visitor enters and sees synchronized home state.
            viewed = client.get("/api/furniture/restore", headers={**hv, "X-Visit-Host-Id": host})
            assert viewed.status_code == 200, viewed.text
            assert any(f["furniture_id"] == furniture_id for f in viewed.json()["furniture"])
            assert viewed.json()["visiting_host_id"] == host

            # 6. Shared presence and interaction in the home scope.
            host_token = auth.create_access_token(host)
            visitor_token = auth.create_access_token(visitor)
            ws_host = _ws_connect(client, host_token, f"home:{host}")
            ws_visitor = _ws_connect(client, visitor_token, f"home:{host}")
            try:
                assert ws_host.receive_json()["type"] == "welcome"
                assert ws_visitor.receive_json()["type"] == "welcome"
                assert ws_host.receive_json()["type"] == "join"
                ws_visitor.send_text('{"type":"update","position":{"x":1,"y":0,"z":2},"yaw":0.5,"room":"living"}')
                update = ws_host.receive_json()
                assert update["type"] == "update"
                assert update["player"]["position"]["x"] == 1.0

                # A visitor cannot mutate the host's furniture.
                blocked = client.post(
                    "/api/furniture/save", headers={**hv, "X-Visit-Host-Id": host},
                    json={
                        "furniture_type": "table", "room_id": "living",
                        "position_x": 0, "position_y": 0, "position_z": 0, "rotation_y": 0,
                    },
                )
                assert blocked.status_code == 403

                # 7 + 8. Visitor disconnects and reconnects; shared state stays consistent.
                ws_visitor.close()
                assert ws_host.receive_json()["type"] == "leave"
                ws_visitor = _ws_connect(client, visitor_token, f"home:{host}")
                resumed = ws_visitor.receive_json()
                assert resumed["type"] == "reconnect"
                assert resumed["player"]["position"]["x"] == 1.0  # resumed where they left
                assert ws_visitor.receive_json()["type"] == "welcome"
                assert ws_host.receive_json()["type"] == "join"
                ws_visitor.send_text('{"type":"update","position":{"x":2,"y":0,"z":2},"room":"living"}')
                again = ws_host.receive_json()
                assert again["type"] == "update" and again["player"]["position"]["x"] == 2.0

                after = client.get("/api/furniture/restore", headers={**hv, "X-Visit-Host-Id": host})
                assert after.status_code == 200
                assert any(f["furniture_id"] == furniture_id for f in after.json()["furniture"])
            finally:
                ws_host.close()
                ws_visitor.close()

            # 3. Revocation ends access for visitors and strangers.
            assert client.post(
                "/api/social/home-visits/revoke", headers=hh, json={"session_id": session_id},
            ).status_code == 200
            assert client.get(
                "/api/furniture/restore", headers={**hv, "X-Visit-Host-Id": host},
            ).status_code == 403


# ── Scenario 5 — Creator lifecycle ───────────────────────────────────────────

def _create_public_creation(client: TestClient, hdrs: dict[str, str]) -> str:
    created = client.post(
        "/api/creations", headers=hdrs,
        json={
            "kind": "environment", "title": "Harbour studio",
            "description": "A calm studio", "data": SCENE, "visibility": "public",
        },
    )
    assert created.status_code == 201, created.text
    creation_id = created.json()["creation_id"]
    published = client.post(f"/api/creations/{creation_id}/publish", headers=hdrs)
    assert published.status_code == 200, published.text
    return creation_id


def test_scenario_5_creator_lifecycle_with_earning_and_refund(isolated_client, monkeypatch):
    monkeypatch.setenv("ORVYNE_ADMIN_USER_IDS", "scenario5-admin")
    client = isolated_client
    seller, buyer, admin = headers("scenario5-creator"), headers("scenario5-buyer"), headers("scenario5-admin")

    # 1 + 2 + 4. Creator submits, validates and publishes a creation.
    creation_id = _create_public_creation(client, seller)

    # 3 + 4. Moderation approves the public creation; it becomes discoverable.
    approved = client.post(
        f"/api/creations/{creation_id}/moderate", headers=admin,
        json={"decision": "approve", "reason": "Looks good"},
    )
    assert approved.status_code == 200, approved.text
    discoverable = client.get("/api/creations/discover", headers=buyer).json()
    items = discoverable.get("creations") or discoverable.get("items") or []
    assert any(item.get("creation_id") == creation_id for item in items)

    # 5. Another player discovers and purchases a listing.
    listing = client.post(
        "/api/marketplace/listings", headers=seller,
        json={"creation_id": creation_id, "category": "home-designs", "price_credits": 25},
    )
    assert listing.status_code == 201, listing.text
    listing_id = listing.json()["listing_id"]
    assert listing.json()["status"] == "pending_review"
    moderated = client.post(
        f"/api/marketplace/listings/{listing_id}/moderate", headers=admin,
        json={"decision": "approve", "reason": "Approved"},
    )
    assert moderated.status_code == 200 and moderated.json()["status"] == "active"
    search = client.get("/api/marketplace/listings?category=home-designs", headers=buyer).json()
    assert any(row["listing_id"] == listing_id for row in search["listings"])

    seller_before = wallet_credits(client, seller)
    buyer_before = wallet_credits(client, buyer)
    purchase = client.post(f"/api/marketplace/listings/{listing_id}/purchase", headers=buyer)
    assert purchase.status_code == 200, purchase.text
    purchase_id = purchase.json()["purchase_id"]

    # 6 + 7 + 8. Ownership is recorded, usable, and creator earnings arrive.
    assert wallet_credits(client, buyer) == buyer_before - 25
    assert wallet_credits(client, seller) == seller_before + 25
    owned = client.get("/api/marketplace/owned", headers=buyer).json()["owned"]
    assert [row["purchase_id"] for row in owned] == [purchase_id]
    inventory = client.get("/api/inventory", headers=buyer).json()["items"]
    assert any(row["item_id"] == f"creation:{creation_id}" for row in inventory)
    assert client.get(f"/api/creations/{creation_id}", headers=buyer).status_code == 200
    detail = client.get(f"/api/marketplace/listings/{listing_id}", headers=buyer).json()
    assert detail["purchased"] is True
    review = client.post(
        f"/api/marketplace/listings/{listing_id}/reviews", headers=buyer,
        json={"rating": 5, "body": "Lovely studio"},
    )
    assert review.status_code == 200, review.text

    # 9. A refund is disputed, approved and executed exactly once.
    refund = client.post(
        f"/api/marketplace/purchases/{purchase_id}/refund", headers=buyer,
        json={"reason": "Changed my mind"},
    )
    assert refund.status_code == 200, refund.text
    refund_id = refund.json()["refund_id"]
    resolved = client.post(
        f"/api/marketplace/refunds/{refund_id}/resolve", headers=admin,
        json={"decision": "approve", "reason": "Refunded"},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "approved"
    assert wallet_credits(client, buyer) == buyer_before
    assert wallet_credits(client, seller) == seller_before
    assert client.get("/api/marketplace/owned", headers=buyer).json()["owned"] == []
    inventory = client.get("/api/inventory", headers=buyer).json()["items"]
    assert not any(row["item_id"] == f"creation:{creation_id}" for row in inventory)
    # The buyer can buy again after the refund and is charged again.
    again = client.post(f"/api/marketplace/listings/{listing_id}/purchase", headers=buyer)
    assert again.status_code == 200, again.text
    assert wallet_credits(client, buyer) == buyer_before - 25


# ── Scenario 6 — Luna action ─────────────────────────────────────────────────

def test_scenario_6_luna_understands_context_and_confirms_actions(isolated_client, monkeypatch):
    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "mock", raising=True)
    client = isolated_client
    user = "scenario6-player"
    h = headers(user)
    product = next(iter(mall.PRODUCTS.values()))

    # 1 + 2 + 3 + 4. A question is answered from real context; no action is taken.
    asked = client.post(
        "/api/luna/chat", headers=h,
        json={"message": "where am I right now?", "zone": "venue:velaris-atelier", "activity": "shopping"},
    )
    assert asked.status_code == 200, asked.text
    body = asked.json()
    assert body["tool_action"]["tool"] == "get_world"
    assert body["context"]["world"]["value"]["player_activity"] == "shopping"

    # A consequential request is staged and requires confirmation.
    wallet_before = wallet_credits(client, h)
    staged_res = client.post(
        "/api/luna/chat", headers=h, json={"message": f"buy me the {product['name']}"},
    )
    assert staged_res.status_code == 200, staged_res.text
    staged = staged_res.json()["tool_action"]
    assert staged["tool"] == "buy_item"
    assert staged["confirmation_required"] is True
    assert staged["confirmation_token"]
    # 5 + 6. Nothing changed before confirmation.
    assert wallet_credits(client, h) == wallet_before

    # The confirmation token is user-scoped: nobody else can execute it.
    other = headers("scenario6-other")
    stolen = client.post(
        "/api/luna/tools/buy_item/execute", headers=other,
        json={"args": staged["data"]["staged"], "confirm_token": staged["confirmation_token"]},
    )
    assert stolen.status_code == 200
    assert stolen.json()["ok"] is False
    assert wallet_credits(client, h) == wallet_before

    # 7 + 8 + 9. Confirming executes the real action and reports the real result.
    confirmed = client.post(
        "/api/luna/tools/buy_item/execute", headers=h,
        json={"args": staged["data"]["staged"], "confirm_token": staged["confirmation_token"]},
    )
    assert confirmed.status_code == 200, confirmed.text
    result = confirmed.json()
    assert result["ok"] is True
    assert result["confirmation_required"] is False
    assert result["data"]["success"] is True
    assert wallet_credits(client, h) == wallet_before - product["price"]
    owned = client.get("/api/inventory", headers=h).json()["items"]
    assert any(row["item_id"] == f"mall:{product['id']}" for row in owned)

    # Reusing the same confirmation token is refused and does not charge twice.
    replay = client.post(
        "/api/luna/tools/buy_item/execute", headers=h,
        json={"args": {}, "confirm_token": staged["confirmation_token"]},
    )
    assert replay.status_code == 200
    assert replay.json()["ok"] is False
    assert wallet_credits(client, h) == wallet_before - product["price"]


# ── Scenario 7 — Failure and recovery ────────────────────────────────────────

def test_scenario_7_job_failure_recovery_and_reconciliation(isolated_client, monkeypatch):
    client = isolated_client
    user = "scenario7-player"
    h = headers(user)
    baseline = wallet_credits(client, h)

    attempts = {"count": 0}

    def handler(session, payload):
        attempts["count"] += 1
        if attempts["count"] == 1:
            # Simulate the dependent service being unavailable.
            raise RuntimeError("upstream service unavailable")
        return mall.refund_credits(
            session, payload["user_id"], payload["amount"], "scenario 7 reward",
            idempotency_key=f"job-reward:{payload['job_id']}",
        )

    monkeypatch.setitem(job_worker._HANDLERS, "scenario_reward", handler)

    db = database.SessionLocal()
    try:
        job = job_worker.submit_job(
            db, job_id="scenario7-job", job_type="scenario_reward",
            payload={"user_id": user, "job_id": "scenario7-job", "amount": 15},
            idempotency_key="scenario7-key", max_retries=3,
        )
        assert job["job_id"] == "scenario7-job"
        # 1. Duplicate submission is deduplicated by idempotency key.
        duplicate = job_worker.submit_job(
            db, job_type="scenario_reward", payload={"user_id": user, "amount": 15},
            idempotency_key="scenario7-key",
        )
        assert duplicate["job_id"] == "scenario7-job"

        worker = job_worker.JobWorker("scenario7-worker")
        # 2 + 3 + 4. The job starts, the service is unavailable, it fails safely
        # and stays recoverable with backoff.
        assert worker.run_once() is True
        assert attempts["count"] == 1
        failed = job_worker.get_job(db, "scenario7-job")
        assert failed["status"] == "pending"
        assert failed["retry_count"] == 1
        assert failed["error_info"]["type"] == "RuntimeError"
        # Nothing was credited on the failed attempt.
        assert wallet_credits(client, h) == baseline
        assert worker.run_once() is False  # backoff is not due yet

        # 5 + 6. The service recovers; make the retry due and run again.
        db.execute(
            database.JOBS_TABLE.update()
            .where(database.JOBS_TABLE.c.job_id == "scenario7-job")
            .values(next_retry_at=datetime.now(timezone.utc) - timedelta(seconds=1))
        )
        db.commit()
        assert worker.run_once() is True
        assert attempts["count"] == 2
        done = job_worker.get_job(db, "scenario7-job")
        assert done["status"] == "succeeded"
        # 7. Exactly one reward was paid, despite the retry and duplicate submit.
        assert wallet_credits(client, h) == baseline + 15
        ledger = client.get("/api/mall/transactions", headers=h).json()["transactions"]
        rewards = [tx for tx in ledger if tx["amount"] == 15 and "scenario 7 reward" in (tx.get("description") or "")]
        assert len(rewards) == 1
        assert worker.run_once() is False  # nothing left to run; no duplicate execution

        # Worker crash: a claimed job whose lease expires is recovered, and the
        # crashed worker can no longer complete it.
        crash_calls = {"count": 0}

        def crash_handler(session, payload):
            crash_calls["count"] += 1
            return {"ok": True}

        monkeypatch.setitem(job_worker._HANDLERS, "scenario_crash", crash_handler)
        job_worker.submit_job(db, job_id="scenario7-crash", job_type="scenario_crash", payload={})
        claimed = job_worker.claim_job(db, "crashed-worker")
        assert claimed["job_id"] == "scenario7-crash"
        db.execute(
            database.JOBS_TABLE.update()
            .where(database.JOBS_TABLE.c.job_id == "scenario7-crash")
            .values(lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=5))
        )
        db.commit()
        assert job_worker.recover_expired_jobs(db) == 1
        recovered = job_worker.get_job(db, "scenario7-crash")
        assert recovered["status"] == "pending" and recovered["retry_count"] == 1
        assert job_worker.complete_job(db, "scenario7-crash", "crashed-worker", {}) is False
        healthy = job_worker.JobWorker("healthy-worker")
        assert healthy.run_once() is True
        assert crash_calls["count"] == 1
        assert job_worker.get_job(db, "scenario7-crash")["status"] == "succeeded"

        # 8. Reconciliation confirms the ledger and wallet agree.
        rows = db.query(database.MallTransactions).filter_by(user_id=user).all()
        assert sum(int(row.amount) for row in rows) == mall.get_wallet(db, user)["credits"]
        assert mall.get_wallet(db, user)["credits"] == baseline + 15
    finally:
        db.close()


# ── Scenario 8 — Returning player ────────────────────────────────────────────

def test_scenario_8_returning_player_keeps_everything(isolated_client, monkeypatch):
    client = isolated_client
    email = f"scenario8-{uuid.uuid4().hex[:8]}@example.com"
    password = "correct-horse-1"

    registered = client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "full_name": "Returning Player"},
    )
    assert registered.status_code == 201, registered.text
    token = registered.json()["access_token"]
    user_id = registered.json()["user"]["id"]
    h = {"Authorization": f"Bearer {token}"}

    # Build up persistent state across systems.
    assert client.put(
        "/api/world/state", headers=h, json={"visited_rooms": ["home", "lane"], "weather": "clear"},
    ).status_code == 200
    placed = client.post(
        "/api/furniture/save", headers=h,
        json={
            "furniture_type": "lamp", "room_id": "home",
            "position_x": 2, "position_y": 0, "position_z": 1, "rotation_y": 0,
        },
    )
    assert placed.status_code == 200, placed.text
    furniture_id = placed.json()["furniture_id"]
    talked = client.post("/api/npcs/lumi/interact", headers=h, params={"hour": 10})
    assert talked.status_code == 200 and talked.json()["familiarity"] == 1
    product = next(iter(mall.PRODUCTS.values()))
    bought = client.post(
        "/api/mall/purchase", headers=h,
        json={"store_id": product["storeId"], "items": [{"product_id": product["id"], "qty": 1}]},
    )
    assert bought.status_code == 200, bought.text
    credits_before = wallet_credits(client, h)

    # 1 + 2. The player leaves; time passes and the world keeps evolving.
    session = database.SessionLocal()
    try:
        row = session.query(database.WorldStates).filter_by(user_id=user_id).first()
        row.game_clock_anchor_at = datetime.now(timezone.utc) - timedelta(days=2, hours=1)
        session.commit()
    finally:
        session.close()
    client.close()

    # 3 + 4 + 5 + 6. Return and sign in again: every system loads correctly.
    returning = TestClient(app)
    try:
        login = returning.post("/api/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200, login.text
        token = login.json()["access_token"]
        h = {"Authorization": f"Bearer {token}"}
        assert returning.get("/api/auth/me", headers=h).json()["user"]["id"] == user_id

        world = returning.get("/api/world/state", headers=h).json()
        assert world["simulation"]["day_index"] >= 2
        assert world["visited_rooms"] == ["home", "lane"]

        furniture = returning.get("/api/furniture/restore", headers=h).json()
        assert any(f["furniture_id"] == furniture_id for f in furniture["furniture"])

        inventory = returning.get("/api/inventory", headers=h).json()["items"]
        assert any(row["item_id"] == f"mall:{product['id']}" for row in inventory)
        assert wallet_credits(returning, h) == credits_before

        lumi = next(
            n for n in returning.get("/api/npcs", headers=h, params={"hour": 10}).json()["npcs"]
            if n["npc_id"] == "lumi"
        )
        assert lumi["familiarity"] == 1

        # 7. Luna understands the returning player's real context.
        monkeypatch.setattr(config, "LUNA_CHAT_MODE", "mock", raising=True)
        chat = returning.post(
            "/api/luna/chat", headers=h,
            json={"message": "where am I right now?", "zone": "home", "activity": "decorating"},
        )
        assert chat.status_code == 200, chat.text
        world_context = chat.json()["context"]["world"]
        assert world_context["status"] == "available"
        assert world_context["value"]["weather"] == world["weather"]

        # 8. No duplicate state: repurchasing the same item is a new, charged order
        # only if intended; the existing balance and inventory are unchanged by login.
        assert wallet_credits(returning, h) == credits_before
    finally:
        returning.close()
