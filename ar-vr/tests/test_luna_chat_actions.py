"""Luna chat requests routed through the shared tool registry."""

from __future__ import annotations

import asyncio

import sqlalchemy
from app import auth, config, database, mall
from app.luna.chat_actions import detect_chat_tool, resolve_chat_tool_plan
from app.main import app
from app.routes.luna import _run_luna_chat_tool
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


def _db(monkeypatch, tmp_path):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'luna-chat-actions.db'}",
        future=True, connect_args={"check_same_thread": False},
    )
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    return database.get_db_session()


def _context(**values):
    return {name: {"status": "available", "value": value} for name, value in values.items()}


def test_detects_explicit_state_changes_and_reads():
    assert detect_chat_tool("wear my cream blouse")["tool"] == "wear_outfit"
    assert detect_chat_tool("buy me the linen shirt")["tool"] == "buy_item"
    assert detect_chat_tool("place a lamp in the bedroom")["furniture_kind"] == "lamp"
    assert detect_chat_tool("paint the bedroom sage")["args"]["wall_colors"] == {"bedroom": "#9caf88"}
    assert detect_chat_tool("set the lighting to romantic")["args"] == {"lighting": "romantic"}
    assert detect_chat_tool("who is Juno")["args"] == {"npc_id": "juno"}
    assert detect_chat_tool("what's in my wardrobe")["tool"] == "get_wardrobe"
    assert detect_chat_tool("where am I")["tool"] == "get_world"


def test_wear_request_resolves_a_real_wardrobe_garment():
    context = _context(wardrobe={
        "garments": [
            {"item_id": "g1", "name": "Cream silk blouse", "category": "top", "color": "#efe6d5"},
            {"item_id": "g2", "name": "Brown boots", "category": "shoes", "color": "#7a5c43"},
        ],
        "saved_outfits": [{"look_id": "look-1", "name": "Saved Look - Gallery", "items": []}],
    })
    plan = detect_chat_tool("wear the cream blouse", context)
    resolved = resolve_chat_tool_plan(plan, context)
    assert resolved["args"]["items"][0]["item_id"] == "g1"
    assert resolved["args"]["items"][0]["kind"] == "wya_garment"

    saved = resolve_chat_tool_plan(detect_chat_tool("wear my gallery look", context), context)
    assert saved["args"] == {"look_id": "look-1"}


def test_missing_target_redirects_to_read_only_catalogue():
    context = _context(wardrobe={"garments": [], "saved_outfits": []})
    resolved = resolve_chat_tool_plan(detect_chat_tool("wear a red cape", context), context)
    assert resolved["tool"] == "get_wardrobe"
    assert "No wardrobe item" in resolved["note"]

    shop = resolve_chat_tool_plan(
        detect_chat_tool("buy a moonstone crown"),
        _context(),
        [{"product_id": "p1", "name": "Linen shirt"}],
    )
    assert shop["tool"] == "get_shop"


def test_chat_tool_stages_confirmation_then_executes(monkeypatch, tmp_path):
    db = _db(monkeypatch, tmp_path)
    try:
        context = _context(
            home={"current_room": "living_room", "room_functions": {"living_room": "living"}, "furniture": []},
        )
        staged = asyncio.run(_run_luna_chat_tool("u", "place a lamp in the living room", context, None))
        assert staged["confirmation_required"] is True
        assert staged["tool"] == "place_furniture"
        assert staged["confirmation_token"]

        confirmed = asyncio.run(_run_luna_chat_tool(
            "u", "place a lamp in the living room", context, None,
        ))
        assert confirmed["confirmation_required"] is True
    finally:
        db.close()


def test_chat_shop_request_stages_real_product(monkeypatch, tmp_path):
    db = _db(monkeypatch, tmp_path)
    try:
        product = next(iter(mall.PRODUCTS.values()))
        action = asyncio.run(_run_luna_chat_tool("u", f"buy me the {product['name']}", _context(), None))
        assert action["ok"] is True
        assert action["tool"] == "buy_item"
        assert action["confirmation_required"] is True
        assert action["data"]["staged"]["product_id"] == product["id"]
    finally:
        db.close()


def test_luna_chat_returns_executed_tool_and_current_activity(monkeypatch, tmp_path):
    _db(monkeypatch, tmp_path)
    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "mock", raising=True)
    ensure_account("chat-actions-user")
    headers = {"Authorization": f"Bearer {auth.create_access_token('chat-actions-user')}"}
    client = TestClient(app)
    try:
        response = client.post(
            "/api/luna/chat",
            headers=headers,
            json={"message": "where am I right now?", "zone": "venue:velaris-atelier", "activity": "shopping"},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["tool_action"]["tool"] == "get_world"
        assert body["tool_action"]["data"]["status"] == "empty"
        assert body["context"]["world"]["value"]["player_activity"] == "shopping"
        assert body["context"]["activity"]["value"]["current_activity"] == "shopping"
    finally:
        client.close()


def test_failed_tool_never_claims_success(monkeypatch, tmp_path):
    _db(monkeypatch, tmp_path)
    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "mock", raising=True)

    async def failed_tool(*args, **kwargs):
        return {"ok": False, "tool": "buy_item", "error": "out of stock", "confirmation_required": False}

    monkeypatch.setattr("app.routes.luna._run_luna_chat_tool", failed_tool)
    ensure_account("chat-actions-failure")
    headers = {"Authorization": f"Bearer {auth.create_access_token('chat-actions-failure')}"}
    client = TestClient(app)
    try:
        response = client.post("/api/luna/chat", headers=headers, json={"message": "buy me the linen shirt"})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["reply"].startswith("I couldn't do that")
        assert "out of stock" in body["reply"]
        assert "Nothing was changed" in body["reply"]
    finally:
        client.close()
