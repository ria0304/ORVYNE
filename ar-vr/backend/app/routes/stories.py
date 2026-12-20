"""Story progress endpoints (extracted from main.py)."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends

from ...app import database
from ..services import story_service
from ..auth import get_current_user
from ..gateway_helpers import _record_activity
from ..schemas import StoryAdvanceBody, StoryStartBody

router = APIRouter()


# ── Phase 6: optional stories and exploration quests ────────────────────────

@router.get("/api/stories", tags=["stories"], summary="Story catalogue with my progress")
async def stories_catalog(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"stories": story_service.catalog(db, auth_user_id)}
    finally:
        db.close()


@router.get("/api/stories/achievements", tags=["stories"], summary="Achievements earned from completed stories")
async def stories_achievements(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"achievements": story_service.achievements(db, auth_user_id)}
    finally:
        db.close()


@router.get("/api/stories/{story_id}", tags=["stories"], summary="One story, its chapters and my progress")
async def story_detail(story_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return story_service.get_story(db, auth_user_id, story_id)
    finally:
        db.close()


@router.post("/api/stories/{story_id}/start", tags=["stories"], summary="Start or replay a story")
async def story_start(story_id: str, body: StoryStartBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = story_service.start(db, auth_user_id, story_id, replay=body.replay)
        _record_activity(auth_user_id, "story_started", {"story_id": story_id}, db=db)
        return result
    finally:
        db.close()


@router.post("/api/stories/{story_id}/advance", tags=["stories"], summary="Complete the current story objective")
async def story_advance(story_id: str, body: StoryAdvanceBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = story_service.advance(db, auth_user_id, story_id, body.objective_id, body.detail)
        _record_activity(auth_user_id, "story_advanced", {"story_id": story_id, "objective_id": body.objective_id}, db=db)
        return result
    finally:
        db.close()


@router.post("/api/stories/ambient/check", tags=["stories"], summary="Advance ambient story objectives whose conditions now hold")
async def stories_ambient_check(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Let the world nudge ambient stories: location, hour, owned items and
    relationships are all resolved server-side from the player's own records.
    """
    db = database.get_db_session()
    try:
        return {"advanced": story_service.check_ambient(db, auth_user_id)}
    finally:
        db.close()


@router.post("/api/stories/{story_id}/reset", tags=["stories"], summary="Reset a story so it can be replayed")
async def story_reset(story_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return story_service.reset(db, auth_user_id, story_id)
    finally:
        db.close()


