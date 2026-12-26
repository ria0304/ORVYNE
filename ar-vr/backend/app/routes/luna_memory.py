"""Luna memory, proactive suggestions, tools, companion identity and reminders (extracted from main.py)."""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import database
from ..auth import get_current_user, get_wya_token
from ..gateway_helpers import _record_activity
from ..luna import briefing as luna_briefing
from ..luna import companion as luna_companion
from ..luna import context as luna_context
from ..luna import memory as luna_memory
from ..luna import proactive as luna_proactive_mod
from ..luna import reminders as luna_reminders
from ..luna import tools as luna_tools
from ..schemas import (
    LunaCompanionUpdate,
    MemoryCreateBody,
    MemoryOptOutBody,
    MemoryUpdateBody,
    ProactiveConfigBody,
    ReminderCreateBody,
    ToolExecuteBody,
)

logger = logging.getLogger(__name__)

router = APIRouter()

# ── Luna personal memory ───────────────────────────────────────────────

@router.get("/api/luna/memory", tags=["luna"], summary="List the authenticated user's Luna memories")
async def luna_list_memory(
    category: Optional[str] = None,
    approved_only: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        listed = luna_memory.list_memory(db, auth_user_id, category=category, approved_only=approved_only, limit=limit, offset=offset)
        return listed.model_dump()
    finally:
        db.close()


@router.post("/api/luna/memory", tags=["luna"], summary="Create a Luna personal memory")
async def luna_create_memory(
    body: MemoryCreateBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        from ..luna.memory import MemoryCreateRequest
        req = MemoryCreateRequest(
            category=body.category,
            content=body.content,
            source=body.source,
            confidence=body.confidence,
            importance=body.importance,
            expires_in_days=body.expires_in_days,
            approved=body.approved,
        )
        row = luna_memory.create_memory(db, auth_user_id, req)
        return row.model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        db.close()


@router.get("/api/luna/memory/opt-out", tags=["luna"], summary="Get Luna memory opt-out state")
async def luna_memory_opt_out_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        state = luna_memory.get_memory_opt_out(db, auth_user_id)
        return {"user_id": state.user_id, "memory_enabled": state.memory_enabled, "updated_at": state.updated_at}
    finally:
        db.close()


@router.put("/api/luna/memory/opt-out", tags=["luna"], summary="Set Luna memory opt-out state")
async def luna_memory_opt_out_set(
    body: MemoryOptOutBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        state = luna_memory.set_memory_opt_out(db, auth_user_id, body.memory_enabled)
        return {"user_id": state.user_id, "memory_enabled": state.memory_enabled, "updated_at": state.updated_at}
    finally:
        db.close()


@router.get("/api/luna/memory/{memory_id}", tags=["luna"], summary="Get a single Luna memory")
async def luna_get_memory(memory_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = luna_memory.get_memory(db, auth_user_id, memory_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Memory not found")
        return row.model_dump()
    finally:
        db.close()


@router.put("/api/luna/memory/{memory_id}", tags=["luna"], summary="Update (correct) a Luna memory")
async def luna_update_memory(
    memory_id: str,
    body: MemoryUpdateBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        from ..luna.memory import MemoryUpdateRequest
        req = MemoryUpdateRequest(
            content=body.content,
            category=body.category,
            confidence=body.confidence,
            importance=body.importance,
            expires_in_days=body.expires_in_days,
            approved=body.approved,
        )
        row = luna_memory.update_memory(db, auth_user_id, memory_id, req)
        if row is None:
            raise HTTPException(status_code=404, detail="Memory not found")
        return row.model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        db.close()


@router.delete("/api/luna/memory/{memory_id}", tags=["luna"], summary="Delete a Luna memory")
async def luna_delete_memory(memory_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        deleted = luna_memory.delete_memory(db, auth_user_id, memory_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Memory not found")
        return {"deleted": True}
    finally:
        db.close()


# ── Luna proactive suggestions ─────────────────────────────────────────

@router.get("/api/luna/proactive", tags=["luna"], summary="Get eligible proactive suggestions for the user")
async def luna_proactive(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        wya_token = None
        try:
            wya_token = get_wya_token(auth_user_id)
        except Exception:
            logger.warning("unexpected error in %s", "luna_proactive", exc_info=True)
            wya_token = None
        ctx = await luna_context.build_luna_context(auth_user_id, db, wya_token=wya_token)
        config = luna_proactive_mod.get_proactive_config(db, auth_user_id)
        engine = luna_proactive_mod.ProactiveEngine(auth_user_id, db, config=config)
        suggestions = engine.eligible(ctx)
        delivered = []
        for suggestion in suggestions:
            sid = engine.deliver(suggestion)
            if sid is not None:
                delivered.append({
                    "category": suggestion.category,
                    "title": suggestion.title,
                    "body": suggestion.body,
                    "relevance": suggestion.relevance,
                    "action": suggestion.action,
                    "action_args": suggestion.action_args,
                })
        return {"suggestions": delivered, "quiet_mode": config.quiet_mode, "enabled": config.enabled}
    finally:
        db.close()


@router.post("/api/luna/proactive/dismiss/{category}", tags=["luna"], summary="Dismiss a proactive suggestion category")
async def luna_proactive_dismiss(
    category: str,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    if category not in luna_proactive_mod.SUGGESTION_CATEGORIES:
        raise HTTPException(status_code=422, detail="Unknown suggestion category")
    db = database.get_db_session()
    try:
        engine = luna_proactive_mod.ProactiveEngine(auth_user_id, db)
        engine.dismiss(category)
        return {"dismissed": True, "category": category}
    finally:
        db.close()


@router.get("/api/luna/proactive/config", tags=["luna"], summary="Get proactive suggestion configuration")
async def luna_proactive_config_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        state = luna_memory.get_memory_opt_out(db, auth_user_id)
        config = luna_proactive_mod.get_proactive_config(db, auth_user_id)
        return {
            "enabled": config.enabled,
            "quiet_mode": config.quiet_mode,
            "categories": config.per_category,
            "memory_enabled": state.memory_enabled,
        }
    finally:
        db.close()


@router.put("/api/luna/proactive/config", tags=["luna"], summary="Set proactive suggestion configuration")
async def luna_proactive_config_set(
    body: ProactiveConfigBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        config = luna_proactive_mod.set_proactive_config(
            db,
            auth_user_id,
            enabled=body.enabled,
            quiet_mode=body.quiet_mode,
            categories=body.categories,
        )
        return {
            "enabled": config.enabled,
            "quiet_mode": config.quiet_mode,
            "categories": config.per_category,
        }
    finally:
        db.close()


@router.post("/api/luna/outfit-upload", tags=["luna"], summary="Upload an outfit through Luna")
async def luna_outfit_upload(
    body: ToolExecuteBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    wya_token = None
    try:
        wya_token = get_wya_token(auth_user_id)
    except Exception:
        logger.warning("unexpected error in %s", "luna_outfit_upload", exc_info=True)
        wya_token = None
    try:
        result = await luna_tools.execute_tool(
            "outfit_upload", auth_user_id, db, body.args, wya_token=wya_token, confirm_token=body.confirm_token
        )
        return result.model_dump()
    finally:
        db.close()


# ── Luna controlled tools ──────────────────────────────────────────────

@router.get("/api/luna/tools", tags=["luna"], summary="List available Luna tool actions")
async def luna_list_tools(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return {"tools": [t.model_dump() for t in luna_tools.list_tools()]}


@router.post("/api/luna/tools/{name}/execute", tags=["luna"], summary="Execute a Luna tool action")
async def luna_execute_tool(
    name: str,
    body: ToolExecuteBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        wya_token = None
        try:
            wya_token = get_wya_token(auth_user_id)
        except Exception:
            logger.warning("unexpected error in %s", "luna_execute_tool", exc_info=True)
            wya_token = None
        result = await luna_tools.execute_tool(name, auth_user_id, db, body.args, wya_token=wya_token, confirm_token=body.confirm_token)
        return result.model_dump()
    finally:
        db.close()


# ── Luna companion identity ──────────────────────────────────────────────

@router.get("/api/luna/companion", tags=["luna"], summary="Get the authenticated user's Luna companion")
async def luna_get_companion(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Return the caller's single Luna, provisioning it on first use.

    Identity is separate from transient state: this endpoint never returns
    another user's companion and never creates a second one for the caller.
    """
    db = database.get_db_session()
    try:
        row = luna_companion.get_or_create(db, auth_user_id)
        return luna_companion.companion_to_dict(row)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to load Luna companion: {str(e)[:100]}") from e
    finally:
        db.close()


@router.put("/api/luna/companion", tags=["luna"], summary="Update the authenticated user's Luna companion")
async def luna_update_companion(
    body: LunaCompanionUpdate,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Persist validated cosmetic changes (name, colours, theme, accessory)."""
    db = database.get_db_session()
    try:
        row = luna_companion.get_or_create(db, auth_user_id)
        row = luna_companion.apply_update(db, row, body.model_dump(exclude_none=True))
        return luna_companion.companion_to_dict(row)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to update Luna companion: {str(e)[:100]}") from e
    finally:
        db.close()


# ── Luna reminders ───────────────────────────────────────────────────────

@router.get("/api/luna/reminders", tags=["luna"], summary="List the authenticated user's reminders")
async def luna_list_reminders(
    include_completed: bool = False,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"reminders": luna_reminders.list_reminders(db, auth_user_id, include_completed=include_completed)}
    finally:
        db.close()


@router.post("/api/luna/reminders", status_code=201, tags=["luna"], summary="Create a personal reminder")
async def luna_create_reminder(body: ReminderCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        reminder = luna_reminders.create(db, auth_user_id, body.text, body.due_at)
        _record_activity(auth_user_id, "luna_reminder_created", {"reminder_id": reminder["reminder_id"]})
        return reminder
    except luna_reminders.ReminderError as e:
        db.rollback()
        raise HTTPException(status_code=e.status_code, detail=e.detail) from e
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to create reminder: {str(e)[:100]}") from e
    finally:
        db.close()


@router.get("/api/luna/briefing", tags=["luna"], summary="Cross-system daily briefing from Luna")
async def luna_daily_briefing(
    hour: int | None = Query(default=None, ge=0, le=23),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Summarise the owner's reminders, companions, career projects, community
    duties and recent memories. Read-only and strictly user-scoped."""
    db = database.get_db_session()
    try:
        return luna_briefing.build_briefing(db, auth_user_id, hour)
    finally:
        db.close()


@router.post("/api/luna/reminders/{reminder_id}/complete", tags=["luna"], summary="Mark a reminder complete")
async def luna_complete_reminder(reminder_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return luna_reminders.complete(db, auth_user_id, reminder_id)
    except luna_reminders.ReminderError as e:
        db.rollback()
        raise HTTPException(status_code=e.status_code, detail=e.detail) from e
    finally:
        db.close()


@router.delete("/api/luna/reminders/{reminder_id}", tags=["luna"], summary="Delete a reminder")
async def luna_delete_reminder(reminder_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return luna_reminders.delete(db, auth_user_id, reminder_id)
    except luna_reminders.ReminderError as e:
        db.rollback()
        raise HTTPException(status_code=e.status_code, detail=e.detail) from e
    finally:
        db.close()


