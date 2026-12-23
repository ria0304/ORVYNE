"""Tests for the Luna controlled tool registry."""

from __future__ import annotations

import json

import pytest
import sqlalchemy
from app import auth, database
from app.luna import memory as luna_memory
from app.luna.memory import MemoryCreateRequest, list_memory
from app.luna.tools import ToolPermission, execute_tool, list_tools
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'luna-tools.db'}",
        future=True, connect_args={"check_same_thread": False},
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


def auth_headers(user_id: str = "tools-user") -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def _db_session(monkeypatch, tmp_path):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'luna-tools-direct.db'}",
        future=True, connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    return database.get_db_session()


# ── Registry ───────────────────────────────────────────────────────────

def test_list_tools_includes_read_only_and_confirmation():
    tools = list_tools()
    names = {t.name for t in tools}
    assert "get_wardrobe" in names
    assert "get_home" in names
    assert "get_world" in names
    assert "get_inventory" in names
    assert "get_jewellery" in names
    assert "get_memory" in names
    assert "set_memory" in names
    read_only = [t for t in tools if t.permission == ToolPermission.READ_ONLY]
    confirm = [t for t in tools if t.permission == ToolPermission.CONFIRMATION_REQUIRED]
    assert len(read_only) >= 6
    assert len(confirm) >= 1
    for t in tools:
        assert t.name and t.description and t.input_schema and t.category


# ── Direct execution tests ─────────────────────────────────────────────

def test_read_only_tool_wardrobe_without_token(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        res = asyncio.run(execute_tool("get_wardrobe", "tools-user", db, {}, wya_token=None))
        assert res.ok is False
        assert "WYA session not linked" in (res.data.get("error") or "")
    finally:
        db.close()


def test_get_home_and_world_from_db(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        db.add(database.PlayerState(user_id="tools-user", current_room="bedroom", pos_x=1.0, pos_y=1.6, pos_z=0.0))
        w = database.WorldStates(user_id="tools-user", weather="clear", time_of_day=0.5, season="spring")
        db.add(w)
        db.add(database.FurnitureSaves(user_id="tools-user", furniture_id="f1", furniture_type="chair", room_id="bedroom", position_x=0, position_y=0, position_z=0))
        db.commit()
        res = asyncio.run(execute_tool("get_home", "tools-user", db, {}, wya_token=None))
        assert res.ok is True
        assert res.data["current_room"] == "bedroom"
        assert len(res.data["furniture"]) == 1
        res = asyncio.run(execute_tool("get_world", "tools-user", db, {}, wya_token=None))
        assert res.ok is True
        assert res.data["room"] == "bedroom"
        assert res.data["weather"] == "clear"
    finally:
        db.close()


def test_get_jewellery_from_db(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        db.add(database.DesignSaves(user_id="tools-user", design_id="d1", jewelry_type="ring", gemstone="diamond", metal="gold", carat=1.0, shape="round"))
        db.add(database.AvatarEquippedItems(user_id="tools-user", slot="necklace", source="velaris", item_id="j1", name="Gold chain", category="jewellery"))
        db.commit()
        res = asyncio.run(execute_tool("get_jewellery", "tools-user", db, {}, wya_token=None))
        assert res.ok is True
        assert len(res.data["saved_designs"]) == 1
        assert res.data["saved_designs"][0]["design_id"] == "d1"
        assert len(res.data["equipped_items"]) == 1
    finally:
        db.close()


def test_get_npc_isolation(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        db.add(database.NpcStates(user_id="a", npc_id="n1", last_dialogue="hello a", interaction_count=1))
        db.add(database.NpcStates(user_id="b", npc_id="n1", last_dialogue="hello b", interaction_count=2))
        db.commit()
        res = asyncio.run(execute_tool("get_npc", "a", db, {"npc_id": "n1"}, wya_token=None))
        assert res.ok is True
        assert res.data["last_dialogue"] == "hello a"
        res = asyncio.run(execute_tool("get_npc", "b", db, {"npc_id": "n1"}, wya_token=None))
        assert res.data["last_dialogue"] == "hello b"
    finally:
        db.close()


def test_get_memory_tool(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        luna_memory.create_memory(db, "tools-user", MemoryCreateRequest(category="long_term", content="fact", source="user", approved=True))
        res = asyncio.run(execute_tool("get_memory", "tools-user", db, {"limit": 5}, wya_token=None))
        assert res.ok is True
        assert res.data["total"] == 1
        assert res.data["memories"][0]["content"] == "fact"
    finally:
        db.close()


def test_unknown_tool_rejected(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        res = asyncio.run(execute_tool("not_a_tool", "tools-user", db, {}, wya_token=None))
        assert res.ok is False
        assert "Unknown tool" in (res.error or "")
    finally:
        db.close()


def test_missing_required_input_rejected(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        res = asyncio.run(execute_tool("get_npc", "tools-user", db, {}, wya_token=None))
        assert res.ok is False
        assert "Missing required input" in (res.error or "")
    finally:
        db.close()


def test_get_looks_returns_gateway_saved_looks_without_wya_token(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        db.add(database.OutfitSaves(
            user_id="tools-user",
            outfit_name="Gallery evening",
            garment_type="outfit",
            items_json=json.dumps({
                "version": 1,
                "look_id": "gallery-evening",
                "items": [
                    {"kind": "wya_garment", "item_id": "silk-top", "name": "Silk top", "category": "top", "color": "#654321", "url": "https://example.invalid/top.png"},
                    {"kind": "velaris_design", "name": "Gold band", "jewelry_type": "ring", "gemstone": "diamond", "metal": "gold"},
                ],
            }),
            rating=5,
        ))
        db.add(database.OutfitSaves(
            user_id="other-user",
            outfit_name="Not yours",
            garment_type="outfit",
            items_json=json.dumps({"version": 1, "look_id": "not-yours", "items": []}),
        ))
        db.commit()

        res = asyncio.run(execute_tool("get_looks", "tools-user", db, {}, wya_token=None))
        assert res.ok is True
        assert res.data["source"] == "gateway-saved-looks"
        assert res.data["total"] == 1
        look = res.data["looks"][0]
        assert look["look_id"] == "gallery-evening"
        assert look["name"] == "Gallery evening"
        assert look["rating"] == 5
        assert look["items"][0]["name"] == "Silk top"
        assert look["items"][1]["gemstone"] == "diamond"
        # Bounded summaries only: raw item URLs/metadata are not relayed.
        assert "url" not in look["items"][0]

        empty = asyncio.run(execute_tool("get_looks", "no-looks-user", db, {}, wya_token=None))
        assert empty.ok is True and empty.data["looks"] == []
    finally:
        db.close()


# ── Confirmation flow ──────────────────────────────────────────────────

def test_set_memory_requires_confirmation_when_not_approved(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        res = asyncio.run(execute_tool("set_memory", "tools-user", db, {
            "content": "I like minimalist jewellery", "category": "long_term", "approved": False,
        }, wya_token=None))
        assert res.ok is True
        assert res.confirmation_required is True
        assert res.confirmation_token is not None
        from app.luna.memory import get_memory
        assert get_memory(db, "tools-user", res.confirmation_token) is None
    finally:
        db.close()


def test_set_memory_confirmed_executes(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        staged = asyncio.run(execute_tool("set_memory", "tools-user", db, {
            "content": "I like minimalist jewellery", "category": "long_term", "approved": False,
        }, wya_token=None))
        token = staged.confirmation_token
        res = asyncio.run(execute_tool("set_memory", "tools-user", db, {}, wya_token=None, confirm_token=token))
        assert res.ok is True
        assert res.confirmation_required is False
        memories = list_memory(db, "tools-user")
        assert memories.total == 1
        assert memories.memories[0].content == "I like minimalist jewellery"
        res2 = asyncio.run(execute_tool("set_memory", "tools-user", db, {}, wya_token=None, confirm_token=token))
        assert res2.ok is False
    finally:
        db.close()


def test_confirmation_token_is_user_scoped(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        staged = asyncio.run(execute_tool("set_memory", "user-a", db, {
            "content": "a's fact", "category": "long_term", "approved": False,
        }, wya_token=None))
        token = staged.confirmation_token
        res = asyncio.run(execute_tool("set_memory", "user-b", db, {}, wya_token=None, confirm_token=token))
        assert res.ok is False
    finally:
        db.close()


def test_set_memory_refused_when_memory_disabled(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        # Stage a memory while enabled, then disable memory before confirming.
        staged = asyncio.run(execute_tool("set_memory", "tools-user", db, {
            "content": "staged before opt-out", "category": "long_term", "approved": False,
        }, wya_token=None))
        assert staged.ok is True and staged.confirmation_required is True
        luna_memory.set_memory_opt_out(db, "tools-user", False)

        refused_stage = asyncio.run(execute_tool("set_memory", "tools-user", db, {
            "content": "must not be staged", "category": "long_term", "approved": False,
        }, wya_token=None))
        assert refused_stage.ok is False
        assert "disabled" in (refused_stage.error or "")
        assert refused_stage.confirmation_token is None

        refused_confirm = asyncio.run(execute_tool(
            "set_memory", "tools-user", db, {}, wya_token=None,
            confirm_token=staged.confirmation_token,
        ))
        assert refused_confirm.ok is False
        assert "disabled" in (refused_confirm.error or "")
        assert list_memory(db, "tools-user").total == 0

        with pytest.raises(ValueError, match="disabled"):
            luna_memory.create_memory(db, "tools-user", MemoryCreateRequest(
                content="direct create while disabled", category="long_term", approved=True,
            ))
    finally:
        db.close()


# ── API routes ─────────────────────────────────────────────────────────

def test_api_list_tools_requires_auth(isolated_client):
    assert isolated_client.get("/api/luna/tools").status_code == 401


def test_api_list_tools(isolated_client):
    hdrs = auth_headers("tools-api")
    r = isolated_client.get("/api/luna/tools", headers=hdrs)
    assert r.status_code == 200
    assert len(r.json()["tools"]) >= 7


def test_api_execute_tool_requires_auth(isolated_client):
    assert isolated_client.post("/api/luna/tools/get_wardrobe/execute").status_code == 401


def test_api_execute_unknown_tool(isolated_client):
    hdrs = auth_headers("tools-api")
    r = isolated_client.post("/api/luna/tools/nope/execute", headers=hdrs, json={})
    assert r.status_code == 200
    assert r.json()["ok"] is False


def test_api_execute_read_only_tool(isolated_client, monkeypatch):
    hdrs = auth_headers("tools-api")
    db = database.get_db_session()
    try:
        db.add(database.PlayerState(user_id="tools-api", current_room="bedroom"))
        db.add(database.WorldStates(user_id="tools-api", weather="clear"))
        db.commit()
    finally:
        db.close()
    r = isolated_client.post("/api/luna/tools/get_world/execute", headers=hdrs, json={})
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True
    assert r.json()["data"]["room"] == "bedroom"


def test_pets_and_reminders_tools_are_registered():
    names = {t.name for t in list_tools()}
    assert {"get_pets", "get_reminders"} <= names


def test_get_pets_and_reminders_are_user_scoped(monkeypatch, tmp_path):
    import asyncio
    from datetime import datetime, timedelta, timezone

    from app.luna import reminders as luna_reminders
    from app.services import pet_service

    db = _db_session(monkeypatch, tmp_path)
    try:
        pet_service.adopt(db, "tools-user", "dog", "Biscuit")
        pet_service.adopt(db, "other-user", "cat", "Mochi")
        luna_reminders.create(db, "tools-user", "Stretch", datetime.now(timezone.utc) + timedelta(minutes=5))

        pets = asyncio.run(execute_tool("get_pets", "tools-user", db, {}))
        assert pets.ok is True
        assert [p["name"] for p in pets.data["pets"]] == ["Biscuit"]

        reminders = asyncio.run(execute_tool("get_reminders", "tools-user", db, {}))
        assert reminders.ok is True
        assert [r["text"] for r in reminders.data["reminders"]] == ["Stretch"]

        other = asyncio.run(execute_tool("get_pets", "other-user", db, {}))
        assert [p["name"] for p in other.data["pets"]] == ["Mochi"]
        assert asyncio.run(execute_tool("get_reminders", "other-user", db, {})).data["reminders"] == []
    finally:
        db.close()


def test_wrong_argument_type_is_rejected_before_the_handler(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        res = asyncio.run(execute_tool("get_memory", "tools-user", db, {"limit": "many"}, wya_token=None))
        assert res.ok is False
        assert "limit must be a integer" in (res.error or "")
    finally:
        db.close()


def test_out_of_range_argument_is_rejected(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        res = asyncio.run(execute_tool("get_memory", "tools-user", db, {"limit": 10_000}, wya_token=None))
        assert res.ok is False
        assert "limit must be at most 50" in (res.error or "")
    finally:
        db.close()
