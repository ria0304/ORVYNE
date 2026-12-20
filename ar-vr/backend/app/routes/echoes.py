"""ECHOES routes — capture, inspect, privacy, trends and nearby echoes."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ...app import database, echoes
from ..game import clock as game_clock
from ..world import signals as world_signals
from ..auth import get_current_user
from ..gateway_helpers import _record_activity

router = APIRouter(tags=["echoes"])

# NPC mood/outfit and Luna briefing bias off the district mood computed here
# (neutral default when no echoes exist yet).
world_signals.register_echoes_provider()


class EchoCaptureBody(BaseModel):
    anchor_id: str = Field(min_length=1, max_length=120)
    activity_id: str = Field(default="linger", max_length=40)
    pose_keyframes: list[Any] = Field(default_factory=list)


class EchoSettingsBody(BaseModel):
    enabled: bool | None = None
    home_enabled: bool | None = None
    reduced_motion: bool | None = None


class EchoSaveBody(BaseModel):
    saved: bool = True


class EchoReportBody(BaseModel):
    reason: str = Field(default="inappropriate", max_length=240)


def _handle(exc: echoes.EchoError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.get("/api/echoes/anchors", summary="Echo anchors across the Lane and venues")
async def echo_anchors(auth_user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    return {"anchors": echoes.anchor_payload()}


@router.get("/api/echoes/settings", summary="Echo privacy settings for the signed-in player")
async def echo_settings_get(auth_user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        return echoes.get_settings(db, auth_user_id)
    finally:
        db.close()


@router.put("/api/echoes/settings", summary="Opt in/out of echoes (default on)")
async def echo_settings_put(body: EchoSettingsBody, auth_user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        return echoes.set_settings(
            db, auth_user_id,
            enabled=body.enabled, home_enabled=body.home_enabled, reduced_motion=body.reduced_motion,
        )
    finally:
        db.close()


@router.post("/api/echoes/capture", summary="Record a consented echo at a world anchor")
async def echo_capture(body: EchoCaptureBody, auth_user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        try:
            result = echoes.capture(
                db, auth_user_id,
                anchor_id=body.anchor_id,
                activity_id=body.activity_id,
                pose_keyframes=body.pose_keyframes,
            )
        except echoes.EchoError as exc:
            raise _handle(exc) from exc
        if not result.get("deduplicated"):
            _record_activity(auth_user_id, "echo_made", {"anchor_id": body.anchor_id, "activity": body.activity_id}, db=db)
        return result
    finally:
        db.close()


@router.get("/api/echoes", summary="Anonymised echoes at an anchor or in a district")
async def echo_list(
    anchor_id: str | None = Query(default=None, max_length=120),
    district: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=20, ge=1, le=50),
    auth_user_id: str = Depends(get_current_user),
) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        return echoes.list_echoes(db, auth_user_id, anchor_id=anchor_id, district=district, limit=limit)
    finally:
        db.close()


@router.get("/api/echoes/nearby", summary="Echoes near a world position (Luna nudge)")
async def echo_nearby(
    x: float = Query(default=0.0),
    z: float = Query(default=0.0),
    radius: float = Query(default=30.0, ge=1, le=120),
    auth_user_id: str = Depends(get_current_user),
) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        return echoes.nearby(db, auth_user_id, x=x, z=z, radius=radius)
    finally:
        db.close()


@router.get("/api/echoes/trends", summary="Server-computed district style vectors from echoes")
async def echo_trends(auth_user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        day = game_clock.clock_payload(db, auth_user_id).get("day_index") or 0
        return echoes.district_trends(db, day_index=int(day))
    finally:
        db.close()


@router.get("/api/echoes/inspirations", summary="Residents your echoes really inspired (Book of Fate)")
async def echo_inspirations(auth_user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        return echoes.inspirations(db, auth_user_id)
    finally:
        db.close()


@router.post("/api/echoes/{echo_id}/inspect", summary="Inspect an echo and resolve its look against your inventory")
async def echo_inspect(echo_id: str, auth_user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        try:
            return echoes.inspect(db, auth_user_id, echo_id)
        except echoes.EchoError as exc:
            raise _handle(exc) from exc
    finally:
        db.close()


@router.post("/api/echoes/{echo_id}/save", summary="Save an inspected echo to Inspiration")
async def echo_save(echo_id: str, body: EchoSaveBody, auth_user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        try:
            return echoes.save_inspiration(db, auth_user_id, echo_id, body.saved)
        except echoes.EchoError as exc:
            raise _handle(exc) from exc
    finally:
        db.close()


@router.post("/api/echoes/{echo_id}/report", summary="Report an echo into the existing moderation path")
async def echo_report(echo_id: str, body: EchoReportBody, auth_user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        try:
            return echoes.report(db, auth_user_id, echo_id, body.reason)
        except echoes.EchoError as exc:
            raise _handle(exc) from exc
    finally:
        db.close()


@router.post("/api/echoes/forget", summary="Delete every echo this player left")
async def echo_forget(auth_user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        return echoes.forget(db, auth_user_id)
    finally:
        db.close()
