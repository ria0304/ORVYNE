"""Tests for the Luna unified context aggregation engine."""

from __future__ import annotations

import sqlalchemy
from sqlalchemy.orm import sessionmaker
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app import auth, config, database
from app.main import app
from auth_support import ensure_account
from app.luna_context import (
    build_luna_context, LunaContextEngine, LunaContext, RetrievalStatus,
    ContextSource, LUNA_CONTEXT_SCHEMA_VERSION,
)


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'luna-context.db'}",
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


def auth_headers(user_id: str = "ctx-user") -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def _db_session(monkeypatch, tmp_path):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'luna-ctx-direct.db'}",
        future=True, connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    return database.get_db_session()


async def _fake_wya_wardrobe(self, token):
    return [
        {"item_id": "i1", "name": "Linen shirt", "category": "Top", "color": "White", "fabric": "Linen", "image_url": "http://example.com/shirt.jpg"},
        {"item_id": "i2", "name": "Wool trousers", "category": "Pants", "color": "Gray", "fabric": "Wool", "image_url": "http://example.com/trousers.jpg"},
    ]


async def _fake_wya_preferences(self, user_id, token):
    return {"colors": ["White", "Gray"], "brands": []}


# ── Engine tests ───────────────────────────────────────────────────────

def test_context_schema_version_and_shape(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        ctx = asyncio.run(build_luna_context("ctx-user", db, wya_token=None))
        assert ctx.schema_version == LUNA_CONTEXT_SCHEMA_VERSION
        d = ctx.to_dict()
        for key in ("user", "world", "activity", "home", "wardrobe", "tryon", "jewellery", "core", "memory"):
            assert key in d
            assert "status" in d[key] and "source" in d[key] and "value" in d[key]
        assert ctx.wardrobe.status == RetrievalStatus.UNAVAILABLE
        assert ctx.wardrobe.source == ContextSource.WYA
    finally:
        db.close()


def test_world_available_from_gateway_db(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        db.add(database.PlayerState(user_id="ctx-user", current_room="bedroom", pos_x=1.0, pos_y=1.6, pos_z=0.0))
        w = database.WorldStates(user_id="ctx-user", weather="rain", time_of_day=0.6, season="winter")
        db.add(w)
        db.commit()
        ctx = asyncio.run(build_luna_context("ctx-user", db, wya_token=None))
        assert ctx.world.status == RetrievalStatus.AVAILABLE
        assert ctx.world.value["room"] == "bedroom"
        assert ctx.world.value["weather"] == "rain"
    finally:
        db.close()


def test_wardrobe_available_with_wya_token(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        with patch("app.services.wya_service.WYAService.get_wardrobe", new=_fake_wya_wardrobe), \
             patch("app.services.wya_service.WYAService.get_preferences", new=_fake_wya_preferences):
            ctx = asyncio.run(build_luna_context("ctx-user", db, wya_token="tok"))
        assert ctx.wardrobe.status == RetrievalStatus.AVAILABLE
        garments = ctx.wardrobe.value["garments"]
        assert len(garments) == 2
        assert garments[0]["name"] == "Linen shirt"
        assert ctx.wardrobe.value["style_preferences"]["colors"] == ["White", "Gray"]
    finally:
        db.close()


def test_wardrobe_unavailable_without_token(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        ctx = asyncio.run(build_luna_context("ctx-user", db, wya_token=None))
        assert ctx.wardrobe.status == RetrievalStatus.UNAVAILABLE
        assert "WYA session not linked" in (ctx.wardrobe.error or "")
    finally:
        db.close()


def test_context_user_isolation(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        db.add(database.PlayerState(user_id="a", current_room="bedroom"))
        db.add(database.PlayerState(user_id="b", current_room="atelier"))
        db.commit()
        ctx_a = asyncio.run(build_luna_context("a", db, wya_token=None))
        ctx_b = asyncio.run(build_luna_context("b", db, wya_token=None))
        assert ctx_a.world.value["room"] == "bedroom"
        assert ctx_b.world.value["room"] == "atelier"
    finally:
        db.close()


def test_distinguishes_unavailable_from_empty(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        ctx = asyncio.run(build_luna_context("ctx-user", db, wya_token=None))
        # No world rows -> empty (data shape present but no entries), distinct
        # from wardrobe which is unavailable without a linked WYA session.
        assert ctx.world.status == RetrievalStatus.EMPTY
        assert ctx.wardrobe.status == RetrievalStatus.UNAVAILABLE
    finally:
        db.close()


def test_legacy_world_context_includes_saved_looks_and_equipped_colours(monkeypatch, tmp_path):
    """The live (WYA-facing) Luna payload carries saved looks + equipped colours."""
    import json

    from app.main import _luna_world_context

    db = _db_session(monkeypatch, tmp_path)
    try:
        db.add(database.OutfitSaves(
            user_id="ctx-looks",
            outfit_name="Gallery evening",
            garment_type="outfit",
            items_json=json.dumps({
                "version": 1,
                "look_id": "gallery-evening",
                "items": [
                    {"kind": "wya_garment", "name": "Silk top", "category": "top"},
                    {"kind": "velaris_design", "name": "Gold band", "jewelry_type": "ring"},
                ],
            }),
        ))
        db.add(database.AvatarEquippedItems(
            user_id="ctx-looks", slot="top", source="wya", item_id="silk-top",
            name="Silk top", category="top", color="#654321",
        ))
        db.commit()
    finally:
        db.close()

    context = _luna_world_context("ctx-looks")
    assert context["saved_looks"] == [{"name": "Gallery evening", "items": ["Silk top", "Gold band"]}]
    assert context["equipped"] == [{"slot": "top", "name": "Silk top", "category": "top", "color": "#654321"}]
    assert _luna_world_context("ctx-other")["saved_looks"] == []


# ── API surface ────────────────────────────────────────────────────────

def test_context_in_chat_response(isolated_client, monkeypatch):
    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "mock", raising=True)
    hdrs = auth_headers("ctx-chat")
    r = isolated_client.post("/api/luna/chat", headers=hdrs, json={"message": "hello"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert "context" in body
    assert body["context"]["schema_version"] == LUNA_CONTEXT_SCHEMA_VERSION
    assert "intent" in body and body["intent"] == "conversation"
    assert "intent_detail" in body
    assert "memory" in body
