from __future__ import annotations

import base64
import struct
import zlib
from concurrent.futures import ThreadPoolExecutor

import pytest
from app import auth, config, database
from app.services import crafting_service
from app.routes import commissions as routes_commissions
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def _make_png_data_url() -> str:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", 16, 16, 8, 2, 0, 0, 0)
    rows = b"".join(b"\x00" + bytes((x * 16 + y) % 256 for x in range(48)) for y in range(16))
    idat = zlib.compress(rows)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


PNG_DATA_URL = _make_png_data_url()


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'gamification.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    monkeypatch.setattr(config, "GARMENTS_DIR", str(tmp_path / "garments"), raising=True)
    monkeypatch.setattr(config, "CAPTURES_DIR", str(tmp_path / "captures"), raising=True)
    crafting_service._RATE_LIMITS.clear()
    crafting_service._LOCKS.clear()
    database.init_db()
    client = TestClient(app)
    yield client
    client.close()
    engine.dispose()


def headers(user_id: str) -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def test_unified_progression_and_idempotent_events(isolated_client):
    client = isolated_client
    u1 = "mastery-user-1"
    u2 = "mastery-user-2"

    # Discover two rooms; replaying same room list must not double-award XP
    r1 = client.put("/api/world/state", headers=headers(u1), json={"visited_rooms": ["living_1", "bed_1"]})
    assert r1.status_code == 200
    r2 = client.put("/api/world/state", headers=headers(u1), json={"visited_rooms": ["living_1", "bed_1"]})
    assert r2.status_code == 200

    # Save a look with VELARIS jewellery -> awards both stylist (+20) and jeweller (+10)
    look = client.post(
        "/api/integrate/save-look",
        headers=headers(u1),
        json={
            "look_id": "look-gala",
            "name": "Gala Look",
            "items": [
                {"kind": "wya_garment", "item_id": "g1", "name": "Silk Dress"},
                {"kind": "velaris_design", "jewelry_type": "ring", "gemstone": "emerald", "metal": "gold"},
            ],
        },
    )
    assert look.status_code == 200

    prog = client.get("/api/identity/progress", headers=headers(u1))
    assert prog.status_code == 200
    data = prog.json()
    mastery = data["mastery"]
    assert mastery["pillars"]["architect"]["xp"] == 20  # 2 rooms * 10
    assert mastery["pillars"]["stylist"]["xp"] == 20
    assert mastery["pillars"]["jeweller"]["xp"] == 10
    assert mastery["global_xp"] == 50

    # Title lock enforcement
    locked = client.put("/api/identity/title", headers=headers(u1), json={"title": "Curator of ORVYNE"})
    assert locked.status_code == 409

    # User 2 remains completely isolated
    prog2 = client.get("/api/identity/progress", headers=headers(u2))
    assert prog2.status_code == 200
    assert prog2.json()["mastery"]["global_xp"] == 0


def test_room_harmony_scoring_and_tier_unlocks(isolated_client):
    client = isolated_client
    u1 = "harmony-user"

    # Assign room function to wardrobe
    assign = client.post(
        "/api/integrate/assign-room-function",
        headers=headers(u1),
        json={"room_id": "room-w", "function": "wardrobe"},
    )
    assert assign.status_code == 200

    # The outfit mannequin is a crafted-only piece: seed its ownership.
    from app.services import inventory_service

    _db = database.get_db_session()
    try:
        inventory_service.record_craft_item(
            _db, u1, "outfit mannequin", transaction_id="test-craft-mannequin", commit=True,
        )
    finally:
        _db.close()

    # Place wardrobe + outfit mannequin + rug + lamp -> Dressing Suite (Tier 3)
    for idx, ftype in enumerate(["wardrobe", "outfit mannequin", "rug", "lamp"]):
        res = client.post(
            "/api/furniture/save",
            headers=headers(u1),
            json={
                "furniture_id": f"user-h-{idx}",
                "furniture_type": ftype,
                "room_id": "room-w",
                "position_x": float(idx),
                "position_y": 0.0,
                "position_z": 0.0,
                "rotation_y": 0.0,
                "world_state": {"placed_by_user": True},
            },
        )
        assert res.status_code == 200, res.text

    harmony = client.get("/api/world/harmony", headers=headers(u1))
    assert harmony.status_code == 200
    rooms = harmony.json()["rooms"]
    assert len(rooms) == 1
    assert rooms[0]["room_id"] == "room-w"
    assert rooms[0]["tier"] >= 2
    assert rooms[0]["score"] >= 75

    # Architect XP awarded only once per tier even on recompute
    before = client.get("/api/identity/progress", headers=headers(u1)).json()["mastery"]["pillars"]["architect"]["xp"]
    recompute = client.post(
        "/api/world/harmony/recompute",
        headers=headers(u1),
        json={"rooms": [{"room_id": "room-w", "room_function": "wardrobe"}]},
    )
    assert recompute.status_code == 200
    after = client.get("/api/identity/progress", headers=headers(u1)).json()["mastery"]["pillars"]["architect"]["xp"]
    assert after == before


def test_diegetic_furniture_validation_and_isolation(isolated_client):
    client = isolated_client
    u1 = "diegetic-u1"
    u2 = "diegetic-u2"

    # User 1 creates a capture
    cap = client.post(
        "/api/captures",
        headers=headers(u1),
        json={"name": "Living View", "room_id": "room-1", "data_url": PNG_DATA_URL, "viewpoint": {}},
    )
    assert cap.status_code == 200, cap.text
    capture_id = cap.json()["capture_id"]

    # User 1 can bind their own capture to framed memory
    ok = client.post(
        "/api/furniture/save",
        headers=headers(u1),
        json={
            "furniture_id": "user-frame-1",
            "furniture_type": "framed memory",
            "room_id": "room-1",
            "world_state": {"placed_by_user": True, "capture_id": capture_id},
        },
    )
    assert ok.status_code == 200, ok.text

    # User 2 cannot bind User 1's capture
    denied = client.post(
        "/api/furniture/save",
        headers=headers(u2),
        json={
            "furniture_id": "user-frame-2",
            "furniture_type": "framed memory",
            "room_id": "room-1",
            "world_state": {"placed_by_user": True, "capture_id": capture_id},
        },
    )
    assert denied.status_code == 404

    # Raw GLB data URI in pedestal world_state is rejected
    bad_glb = client.post(
        "/api/furniture/save",
        headers=headers(u1),
        json={
            "furniture_id": "user-ped-1",
            "furniture_type": "atelier pedestal",
            "room_id": "room-1",
            "world_state": {"placed_by_user": True, "mesh": "data:model/gltf-binary;base64,AAAA"},
        },
    )
    assert bad_glb.status_code == 422

    # Locked lamp tint is rejected
    locked_tint = client.post(
        "/api/furniture/save",
        headers=headers(u1),
        json={
            "furniture_id": "user-lamp-1",
            "furniture_type": "lamp",
            "room_id": "room-1",
            "world_state": {"placed_by_user": True, "tint": "amber"},
        },
    )
    assert locked_tint.status_code == 403


def test_cross_app_crafting_framed_memory_unlock(isolated_client):
    client = isolated_client
    u1 = "craft-bridge-u1"
    client.put("/api/navigation/state", headers=headers(u1), json={"position": {"x": 0, "y": 1.6, "z": 0}})
    client.post(
        "/api/crafting/nodes/sync",
        headers=headers(u1),
        json={"nodes": [{"node_id": "n-wood", "resource_id": "wood", "position_x": 0, "position_y": 0, "position_z": 0}]},
    )
    client.post(
        "/api/crafting/stations/sync",
        headers=headers(u1),
        json={"stations": [{"station_id": "st-dec", "station": "decorative workshop", "position_x": 0, "position_y": 0, "position_z": 0}]},
    )
    client.post(
        "/api/crafting/collect",
        headers=headers(u1),
        json={"node_id": "n-wood", "request_id": "collect-wood-1", "quantity": 2},
    )

    # framed-memory is locked before any capture exists
    locked = client.post(
        "/api/crafting/craft",
        headers=headers(u1),
        json={"recipe_id": "framed-memory", "station_id": "st-dec", "request_id": "craft-fm-1"},
    )
    assert locked.status_code == 409

    # Taking a capture unlocks framed-memory
    cap = client.post(
        "/api/captures",
        headers=headers(u1),
        json={"name": "First Shot", "room_id": "r1", "data_url": PNG_DATA_URL, "viewpoint": {}},
    )
    assert cap.status_code == 200
    started = client.post(
        "/api/crafting/craft",
        headers=headers(u1),
        json={"recipe_id": "framed-memory", "station_id": "st-dec", "request_id": "craft-fm-2"},
    )
    assert started.status_code == 200, started.text


def test_commissions_offline_fallback_and_idempotent_claim(isolated_client, monkeypatch):
    client = isolated_client
    u1 = "comm-user-1"
    u2 = "comm-user-2"

    # Simulate all downstream services offline
    for svc_name in ("get_wya_service", "get_tryon_service", "get_velaris_service"):
        class _Dead:
            async def ping(self):
                return False
        monkeypatch.setattr(routes_commissions, svc_name, lambda: _Dead())

    res = client.get("/api/commissions", headers=headers(u1))
    assert res.status_code == 200
    commissions = res.json()["commissions"]
    assert len(commissions) == 3
    assert all(c["mode"] == "offline_safe" for c in commissions)

    # Accept the cozy-living-glow commission (requires furniture_placed)
    target = next(c for c in commissions if c["requirements"].get("event") == "furniture_placed")
    acc = client.post(f"/api/commissions/{target['commission_id']}/accept", headers=headers(u1))
    assert acc.status_code == 200
    assert acc.json()["commission"]["status"] == "active"

    # User 2 cannot accept or claim User 1's commission
    assert client.post(f"/api/commissions/{target['commission_id']}/accept", headers=headers(u2)).status_code == 404

    # Placing furniture triggers server-authoritative completion -> ready
    placed = client.post(
        "/api/furniture/save",
        headers=headers(u1),
        json={"furniture_id": "user-c-lamp", "furniture_type": "lamp", "room_id": "r1", "world_state": {"placed_by_user": True}},
    )
    assert placed.status_code == 200

    # Concurrent / replayed claims only award XP once
    def do_claim():
        return client.post(
            f"/api/commissions/{target['commission_id']}/claim",
            headers=headers(u1),
            json={"request_id": "claim-comm-req-1"},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        r_a, r_b = [f.result() for f in (pool.submit(do_claim), pool.submit(do_claim))]

    assert r_a.status_code == 200 and r_b.status_code == 200
    assert sorted([r_a.json()["replayed"], r_b.json()["replayed"]]) == [False, True]
    assert r_a.json()["mastery"]["pillars"]["architect"]["xp"] == 25  # commission reward
    assert r_a.json()["mastery"]["pillars"]["artisan"]["xp"] == 5     # furniture_placed reward


def test_harmony_atrium_planter_no_double_counting():
    from app.services import harmony_service

    res = harmony_service.evaluate_room_harmony("living", ["atrium planter"])
    # function_fit=15, stations=10 (fallback non-empty), lighting=5 (has_atrium), decor=5 (1 distinct decor type)
    assert res["breakdown"]["decor"] == 5
    assert res["breakdown"]["lighting"] == 5
    assert res["score"] == 35


def test_contextual_commission_requires_weather_and_period(isolated_client, monkeypatch):
    client = isolated_client
    u1 = "ctx-comm-user"

    class _Alive:
        async def ping(self):
            return True

    for svc_name in ("get_wya_service", "get_tryon_service", "get_velaris_service"):
        monkeypatch.setattr(routes_commissions, svc_name, lambda: _Alive())

    # Set rainy evening in world state before listing commissions
    client.put("/api/world/state", headers=headers(u1), json={"weather": "rain", "time_of_day": 0.85})
    res = client.get("/api/commissions", headers=headers(u1))
    assert res.status_code == 200
    rainy = next(c for c in res.json()["commissions"] if c["template_id"] == "luna-rainy-evening-look")
    assert client.post(f"/api/commissions/{rainy['commission_id']}/accept", headers=headers(u1)).status_code == 200

    # Switch weather to clear -> saving a look must NOT mark rainy-evening commission ready
    client.put("/api/world/state", headers=headers(u1), json={"weather": "clear", "time_of_day": 0.85})
    client.post("/api/integrate/save-look", headers=headers(u1), json={"look_id": "clear-look", "name": "Clear", "items": []})
    after_clear = client.get("/api/commissions", headers=headers(u1)).json()["commissions"]
    assert next(c for c in after_clear if c["commission_id"] == rainy["commission_id"])["status"] == "active"

    # Switch back to rainy evening -> saving a look marks it ready
    client.put("/api/world/state", headers=headers(u1), json={"weather": "rain", "time_of_day": 0.85})
    client.post("/api/integrate/save-look", headers=headers(u1), json={"look_id": "rain-look", "name": "Rainy", "items": []})
    after_rain = client.get("/api/commissions", headers=headers(u1)).json()["commissions"]
    assert next(c for c in after_rain if c["commission_id"] == rainy["commission_id"])["status"] == "ready"


def test_n26_database_upgrade_preserves_existing_data(tmp_path, monkeypatch):
    import sqlite3

    db_path = tmp_path / "legacy_n26.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE accounts (
            id VARCHAR(64) PRIMARY KEY,
            email VARCHAR(255) NOT NULL UNIQUE,
            full_name VARCHAR(255) NOT NULL DEFAULT '',
            password_hash VARCHAR(512) NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            last_login_at DATETIME
        );
        CREATE TABLE world_states (
            id INTEGER PRIMARY KEY,
            user_id VARCHAR(255) NOT NULL UNIQUE,
            visited_rooms JSON NOT NULL DEFAULT '[]',
            weather VARCHAR(16) NOT NULL DEFAULT 'clear',
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
        CREATE TABLE crafting_progress (
            id INTEGER PRIMARY KEY,
            user_id VARCHAR(64) NOT NULL UNIQUE,
            resources_collected INTEGER NOT NULL DEFAULT 0,
            items_crafted INTEGER NOT NULL DEFAULT 0,
            xp INTEGER NOT NULL DEFAULT 0,
            level INTEGER NOT NULL DEFAULT 1,
            recipes_discovered JSON NOT NULL DEFAULT '[]',
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
        INSERT INTO accounts (id, email, full_name, password_hash)
            VALUES ('legacy-u1', 'legacy@example.com', 'Legacy User', 'hash');
        INSERT INTO world_states (user_id, visited_rooms, weather)
            VALUES ('legacy-u1', '["room-a"]', 'rain');
        INSERT INTO crafting_progress (user_id, resources_collected, items_crafted, xp, level, recipes_discovered)
            VALUES ('legacy-u1', 7, 2, 42, 2, '["woven-rug"]');
        """
    )
    conn.commit()
    conn.close()

    engine = create_engine(f"sqlite:///{db_path}", future=True, connect_args={"check_same_thread": False})
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()

    client = TestClient(app)
    try:
        hdrs = {"Authorization": f"Bearer {auth.create_access_token('legacy-u1')}"}
        world = client.get("/api/world/state", headers=hdrs)
        assert world.status_code == 200
        assert world.json()["visited_rooms"] == ["room-a"]
        assert world.json()["weather"] == "rain"

        prog = client.get("/api/identity/progress", headers=hdrs)
        assert prog.status_code == 200
        assert prog.json()["counts"]["rooms_discovered"] == 1
        assert prog.json()["mastery"]["global_level"] >= 1

        harmony = client.get("/api/world/harmony", headers=hdrs)
        assert harmony.status_code == 200

        comm = client.get("/api/commissions", headers=hdrs)
        assert comm.status_code == 200
        assert len(comm.json()["commissions"]) == 3
    finally:
        client.close()
        engine.dispose()


def test_multi_step_district_mission_lifecycle(isolated_client, monkeypatch):
    client = isolated_client
    u1 = "gta-mission-u1"

    class _Dead:
        async def ping(self):
            return False

    for svc_name in ("get_wya_service", "get_tryon_service", "get_velaris_service"):
        monkeypatch.setattr(routes_commissions, svc_name, lambda: _Dead())

    # Dismiss 1 existing offered commission so story-district-tour is seeded on next list
    initial = client.get("/api/commissions", headers=headers(u1)).json()["commissions"]
    client.post(f"/api/commissions/{initial[0]['commission_id']}/dismiss", headers=headers(u1))
    listed = client.get("/api/commissions", headers=headers(u1)).json()["commissions"]
    story = next(c for c in listed if c["template_id"] == "story-district-tour")
    assert story["total_steps"] == 2
    assert story["current_step"] == 0
    assert story["waypoint"]["label"] == "Jewellery District (VELARIS Atelier door)"

    assert client.post(f"/api/commissions/{story['commission_id']}/accept", headers=headers(u1)).status_code == 200

    # Step 1: entering the Jewellery District through the world session
    # (the real game path) advances current_step to 1.
    visit = client.post("/api/world/sessions/enter", headers=headers(u1), json={"destination_id": "jewellery-district", "destination_kind": "interior"})
    assert visit.status_code == 200, visit.text
    mid = next(c for c in client.get("/api/commissions", headers=headers(u1)).json()["commissions"] if c["commission_id"] == story["commission_id"])
    assert mid["status"] == "active"
    assert mid["current_step"] == 1
    assert mid["waypoint"]["label"] == "Home"

    # Step 2: place furniture in home -> completes step 2 and transitions to ready
    client.post(
        "/api/furniture/save",
        headers=headers(u1),
        json={"furniture_id": "user-gta-lamp", "furniture_type": "lamp", "room_id": "r1", "world_state": {"placed_by_user": True}},
    )
    done = next(c for c in client.get("/api/commissions", headers=headers(u1)).json()["commissions"] if c["commission_id"] == story["commission_id"])
    assert done["status"] == "ready"
    assert done["current_step"] == 2

    claimed = client.post(
        f"/api/commissions/{story['commission_id']}/claim",
        headers=headers(u1),
        json={"request_id": "claim-story-1"},
    )
    assert claimed.status_code == 200
    assert claimed.json()["mastery"]["pillars"]["architect"]["xp"] >= 40
