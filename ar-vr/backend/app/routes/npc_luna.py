"""Agent 2 routes: NPC depth (A3) + Luna autonomy context (A4).

All state is server-authoritative and persisted in ``npc_depth_states`` /
existing Luna tables. Dialogue is deterministic local composition from real
state (``llm_used: false``); there is no live-LLM path here.
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ...app import database
from ..game import clock as game_clock
from ..luna import autonomy as luna_autonomy
from ..npc import depth as npc_depth
from ..auth import get_current_user
from ..world.signals import get_world_signals

router = APIRouter(tags=["npc-depth", "luna-autonomy"])


class NpcInteractBody(BaseModel):
    kind: str = Field(default="chat", max_length=24)
    outfit: str = Field(default="", max_length=120)
    gift: bool = False
    hour: float = 12.0
    weather: str = Field(default="clear", max_length=24)


class LunaContextBody(BaseModel):
    activity: str = Field(default="on_foot", max_length=32)
    location: str = Field(default="lane", max_length=64)
    place_name: Optional[str] = Field(default=None, max_length=120)
    weather: str = Field(default="clear", max_length=24)
    hour: Optional[float] = None
    distance: float = 0.0
    same_place: bool = True
    mission_title: Optional[str] = Field(default=None, max_length=200)


@router.get("/api/npc-depth/personas", summary="Agent2: 24 NPC personas with traits/goals")
async def npc_personas(auth_user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    return {"personas": npc_depth.personas(), "count": len(npc_depth.personas())}


@router.get("/api/npc-depth/state", summary="Agent2: NPC depth state for one persona")
async def npc_state(npc_id: str = Query(...), hour: float = 12.0, weather: str = "clear",
                    district: str = "lane", auth_user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        try:
            return npc_depth.state_payload(db, auth_user_id, npc_id, hour=hour, weather=weather, district=district)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        db.close()


@router.post("/api/npc-depth/interact", summary="Agent2: record an interaction; dialogue from real state")
async def npc_interact(body: NpcInteractBody, npc_id: str = Query(...),
                       auth_user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        day = game_clock.resolve_day(db, auth_user_id, 0)
        try:
            return npc_depth.interact(db, auth_user_id, npc_id, kind=body.kind, outfit=body.outfit,
                                      gift=body.gift, hour=body.hour, weather=body.weather, day=day)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        db.close()


@router.post("/api/luna/autonomy/context", summary="Agent2: Luna behaviour+speech from real context")
async def luna_autonomy_context(body: LunaContextBody, auth_user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        clock = game_clock.clock_payload(db, auth_user_id)
        signals = get_world_signals(db, auth_user_id, body.location)
        ctx: dict[str, Any] = body.model_dump()  # hour may legitimately be None (unknown)
        behaviour = luna_autonomy.resolve_behaviour(ctx)
        facts: dict[str, Any] = {}
        if clock.get("day_index") is not None:
            facts["day_index"] = clock["day_index"]
        if body.mission_title:
            facts["mission_title"] = body.mission_title
        return {
            "behaviour": behaviour,
            "speech": luna_autonomy.context_speech(ctx, known_facts=facts),
            "world_signals": signals,
            "clock": clock,
            "llm_used": False,
        }
    finally:
        db.close()
