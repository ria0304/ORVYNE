"""Luna companion state endpoints extracted from main.py."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, Form, HTTPException
from sqlalchemy import func

from ...app import database
from ..auth import get_current_user
from ..schemas import LunaExpression, LunaStateUpdate

router = APIRouter()

# ── Luna state ───────────────────────────────────────────────────────────

_LUNA_EXPRESSIONS = {"idle", "happy", "thinking", "walking", "sleepy"}
_LUNA_INTERACTIONS = {"none", "idle", "providing_help"}


def _luna_read_value(state: Any, field: str, default: Any) -> Any:
    value = getattr(state, field, default)
    return default if value is None else value


def _sanitize_luna_state(state: Any | None) -> Dict[str, Any]:
    if state is None:
        return {
            "state": "idle",
            "is_following": True,
            "following_offset": {"x": 0, "y": 0, "z": 0},
            "voice_volume": 0.8,
            "voice_muted": False,
            "battery": 100,
            "zone": "",
            "interaction_status": "idle",
            "speech_active": False,
            "speech_text": "",
            "dismissible": True,
            "last_seen": None,
        }

    expression = _luna_read_value(state, "current_expression", "idle")
    interaction = _luna_read_value(state, "interaction_status", "idle")
    volume = _luna_read_value(state, "voice_volume", 0.8)
    battery = _luna_read_value(state, "battery", 100)
    following_offset = _luna_read_value(state, "following_offset", {})
    zone = _luna_read_value(state, "zone", "")
    speech_text = _luna_read_value(state, "speech_text", "")
    is_following = _luna_read_value(state, "is_following", True)
    voice_muted = _luna_read_value(state, "voice_muted", False)
    speech_active = _luna_read_value(state, "speech_active", False)
    dismissible = _luna_read_value(state, "dismissible", True)
    last_seen = getattr(state, "last_seen", None)

    return {
        "state": expression if expression in _LUNA_EXPRESSIONS else "idle",
        "is_following": is_following if isinstance(is_following, bool) else True,
        "following_offset": following_offset if isinstance(following_offset, dict) else {},
        "voice_volume": min(1.0, max(0.0, float(volume))) if isinstance(volume, (int, float)) and not isinstance(volume, bool) else 0.8,
        "voice_muted": voice_muted if isinstance(voice_muted, bool) else False,
        "battery": min(100, max(0, int(battery))) if isinstance(battery, (int, float)) and not isinstance(battery, bool) else 100,
        "zone": zone if isinstance(zone, str) else "",
        "interaction_status": interaction if interaction in _LUNA_INTERACTIONS else "idle",
        "speech_active": speech_active if isinstance(speech_active, bool) else False,
        "speech_text": speech_text if isinstance(speech_text, str) else "",
        "dismissible": dismissible if isinstance(dismissible, bool) else True,
        "last_seen": last_seen,
    }


@router.get("/api/luna/state/get_state", tags=["luna"], summary="Get Luna state")
async def luna_get_state(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Get current Luna companion state for the authenticated user."""
    db = database.get_db_session()
    try:
        state = db.query(database.LunaState).filter_by(user_id=auth_user_id).first()
        return _sanitize_luna_state(state)
    finally:
        db.close()


@router.post("/api/luna/state/toggle_following", tags=["luna"], summary="Toggle Luna following")
async def luna_toggle_following(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Toggle Luna following preference for the authenticated user."""
    db = database.get_db_session()
    try:
        state = db.query(database.LunaState).filter_by(user_id=auth_user_id).first()
        if state:
            # Toggle existing state
            state.is_following = not state.is_following
        else:
            # For new users: default is True, toggle to False
            state = database.LunaState(user_id=auth_user_id, is_following=False)
            db.add(state)
        db.commit()
        return {"is_following": state.is_following}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to toggle following: {str(e)[:100]}") from e
    finally:
        db.close()


@router.post("/api/luna/state/set_expression", tags=["luna"], summary="Set Luna expression")
async def luna_set_expression(
    expression: LunaExpression = Form(...),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Set Luna's current expression for the authenticated user."""
    db = database.get_db_session()
    try:
        state = db.query(database.LunaState).filter_by(user_id=auth_user_id).first()
        if not state:
            state = database.LunaState(user_id=auth_user_id)
            db.add(state)
        state.current_expression = expression
        state.last_seen = func.now()
        db.commit()
        return {"expression": state.current_expression}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to set expression: {str(e)[:100]}") from e
    finally:
        db.close()


@router.post("/api/luna/state/set_state", tags=["luna"], summary="Update Luna full state")
async def luna_set_state(
    body: LunaStateUpdate,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Update full Luna state for the authenticated user (voice, battery, zone, etc)."""
    db = database.get_db_session()
    try:
        state = db.query(database.LunaState).filter_by(user_id=auth_user_id).first()
        if not state:
            state = database.LunaState(user_id=auth_user_id)
            db.add(state)

        updates = body.model_dump(exclude_none=True)
        field_map = {
            "state": "current_expression",
            "is_following": "is_following",
            "voice_volume": "voice_volume",
            "voice_muted": "voice_muted",
            "battery": "battery",
            "zone": "zone",
            "interaction_status": "interaction_status",
            "speech_active": "speech_active",
            "speech_text": "speech_text",
        }
        for field, value in updates.items():
            setattr(state, field_map[field], value)

        state.last_seen = func.now()
        db.commit()
        return {"success": True, "state": state.current_expression}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to update Luna state: {str(e)[:100]}") from e
    finally:
        db.close()


