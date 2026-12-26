"""Tests for the Luna unified context aggregation engine."""

from __future__ import annotations

from unittest.mock import patch

import pytest
import sqlalchemy
from app import auth, config, database
from app.luna.context import LUNA_CONTEXT_SCHEMA_VERSION, ContextSource, RetrievalStatus, build_luna_context
from app.main import app
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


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

    from app.routes.luna import _luna_world_context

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


def test_world_context_includes_active_events_and_rsvp(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        db.add(database.PlayerState(user_id="ctx-user", current_room="bedroom"))
        db.add(database.WorldStates(user_id="ctx-user", weather="clear", time_of_day=0.5, season="spring"))
        db.add(database.GameInvitation(user_id="ctx-user", invitation_id="blossom-brunch", status="accepted", score={}))
        db.commit()
        ctx = asyncio.run(build_luna_context("ctx-user", db, wya_token=None))
        world = ctx.world.value
        assert world["event_season"] == "spring"
        assert world["trend"]
        event = next(item for item in world["active_events"] if item["id"] == "blossom-brunch")
        assert event["title"] == "Blossom Brunch"
        assert event["status"] == "accepted"
        assert event["dress_code"]
    finally:
        db.close()


def test_chat_context_uses_reported_zone_and_activity(isolated_client, monkeypatch):
    monkeypatch.setattr(config, "LUNA_CHAT_MODE", "mock", raising=True)
    hdrs = auth_headers("ctx-zone")
    r = isolated_client.post(
        "/api/luna/chat",
        headers=hdrs,
        json={
            "message": "where am I?",
            "zone": "venue:orvyne-museum",
            "activity": "visiting the museum",
        },
    )
    assert r.status_code == 200, r.text
    world = r.json()["context"]["world"]
    assert world["status"] == "available"
    assert world["value"]["zone"] == "venue:orvyne-museum"
    assert world["value"]["location_label"] == "Orvyne Museum"
    assert world["value"]["player_activity"] == "visiting the museum"


def test_activity_context_includes_active_missions(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        db.add(database.GameMissionProgress(user_id="ctx-user", mission_id="lane-welcome", status="active", step=1))
        db.add(database.GameMissionProgress(user_id="ctx-user", mission_id="cafe-colours", status="completed", step=2))
        db.commit()
        ctx = asyncio.run(build_luna_context("ctx-user", db, wya_token=None))
        missions = ctx.activity.value["active_missions"]
        assert [mission["id"] for mission in missions] == ["lane-welcome"]
        assert missions[0]["title"] == "First Impression"
        assert missions[0]["dress_code"]
        assert missions[0]["location_label"]
    finally:
        db.close()


def test_world_context_includes_shared_world_awareness(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio
        import time as _time

        db.add(database.PlayerState(user_id="ctx-user", current_room="central-plaza", pos_x=2.0, pos_y=0.0, pos_z=3.0))
        db.add(
            database.PresenceSessions(
                session_id="sess-ctx-1",
                user_id="ctx-user",
                scope="mall",
                instance_id="gw-1",
                display_name="Aria",
                state={"room": "central-plaza"},
                heartbeat_epoch=_time.time(),
            )
        )
        db.add(
            database.PresenceSessions(
                session_id="sess-ctx-2",
                user_id="peer-user",
                scope="mall",
                instance_id="gw-1",
                display_name="Milo",
                state={"room": "central-plaza", "vehicle": {"x": 1, "z": 2}},
                heartbeat_epoch=_time.time(),
            )
        )
        db.add(
            database.WorldInstances(
                id="inst-ctx-1",
                destination_id="central-plaza",
                kind="public",
                status="active",
                capacity=32,
                population=2,
                gateway_id="gw-1",
            )
        )
        db.add(
            database.WorldInstanceMembers(
                instance_id="inst-ctx-1",
                user_id="ctx-user",
                status="active",
            )
        )
        db.add(
            database.VehicleSessions(
                vehicle_id="shuttle-1",
                owner_user_id="orvyne-fleet",
                driver_user_id="ctx-user",
                parked=False,
                occupants=["ctx-user", "peer-user"],
                status="driving",
            )
        )
        db.add(
            database.NpcLifeState(
                npc_id="npc-ctx-1",
                name="Elena",
                archetype="stylist",
                home_place="central-plaza",
            )
        )
        db.add(
            database.InteractiveObjectStates(
                user_id="shared:central-plaza",
                object_key="fountain-1",
                kind="streetlight",
                location_id="central-plaza",
                state={"on": True},
            )
        )
        db.commit()

        ctx = asyncio.run(build_luna_context("ctx-user", db, wya_token=None))
        world = ctx.world.value
        assert world["presence_scope"] == "mall"
        assert [p["display_name"] for p in world["nearby_players"]] == ["Milo"]
        assert world["nearby_players"][0]["in_vehicle"] is True
        assert world["active_instance"]["destination_id"] == "central-plaza"
        assert world["active_vehicle"]["vehicle_id"] == "shuttle-1"
        assert world["active_vehicle"]["role"] == "driver"
        assert world["movement_state"] == "driver"
        assert [n["name"] for n in world["nearby_npcs"]] == ["Elena"]
        assert [o["object_key"] for o in world["shared_objects"]] == ["fountain-1"]
        assert world["shared_objects"][0]["shared"] is True
        assert ctx.service_status["world"] == "available"
    finally:
        db.close()


def test_world_context_reads_shared_presence_store(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        import asyncio

        from app.presence import core as presence

        class SharedPresenceStore:
            def recent_session(self, user_id, now=None):
                return {"user_id": user_id, "scope": "mall", "closed": False}

            def list_sessions(self, scope, now=None):
                return [
                    {"user_id": "ctx-user", "display_name": "Aria", "state": {}},
                    {
                        "user_id": "peer-user",
                        "display_name": "Milo",
                        "state": {"room": "central-plaza", "vehicle": {"id": "v1"}},
                    },
                ]

        monkeypatch.setattr(
            presence,
            "_hub",
            presence.PresenceHub(store=SharedPresenceStore()),
            raising=True,
        )
        ctx = asyncio.run(build_luna_context("ctx-user", db, wya_token=None))
        world = ctx.world.value
        assert world["presence_scope"] == "mall"
        assert world["nearby_players"] == [
            {
                "user_id": "peer-user",
                "display_name": "Milo",
                "room": "central-plaza",
                "in_vehicle": True,
            }
        ]
    finally:
        db.close()
