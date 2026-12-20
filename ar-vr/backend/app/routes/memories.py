"""Memories, coordinated agents and AI readiness endpoints (extracted from main.py)."""
from __future__ import annotations

import logging
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException

from ...app import agents, database, ml_adapters, model_readiness
from ..avatar import reconstruction as avatar_reconstruction
from ..services import memory_service
from ..auth import get_current_user, get_wya_token
from ..schemas import AdapterInferBody, AvatarReconstructionBody, MemoryFavouriteBody

logger = logging.getLogger(__name__)

router = APIRouter()


# ── ORVYNE Memories ──────────────────────────────────────────────────────

@router.get("/api/memories/timeline", tags=["memories"], summary="The authenticated user's personal ORVYNE timeline")
async def memories_timeline(
    sources: str | None = None,
    limit: int = 40,
    before: str | None = None,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Merge the user's own history from every owning system into one feed.

    ``sources`` is a comma-separated subset of activity, capture, purchase, pet,
    reminder, achievement. ``before`` is an ISO timestamp for pagination.
    """
    db = database.get_db_session()
    try:
        requested = [part for part in (sources or "").split(",") if part.strip()] or None
        return {
            "memories": memory_service.collect_memories(db, auth_user_id, requested, limit, before),
            "sources": list(memory_service.MEMORY_SOURCES),
        }
    finally:
        db.close()


@router.get("/api/memories/favourites", tags=["memories"], summary="List saved favourite memories")
async def memories_favourites_list(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"favourites": memory_service.list_favourites(db, auth_user_id)}
    finally:
        db.close()


@router.post("/api/memories/favourites", status_code=201, tags=["memories"], summary="Save a favourite memory")
async def memories_favourites_add(body: MemoryFavouriteBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return memory_service.add_favourite(db, auth_user_id, body.memory_id, body.snapshot.model_dump())
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(e)) from e
    finally:
        db.close()


@router.delete("/api/memories/favourites/{memory_id}", tags=["memories"], summary="Remove a favourite memory")
async def memories_favourites_remove(memory_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        removed = memory_service.remove_favourite(db, auth_user_id, memory_id)
        if not removed:
            raise HTTPException(status_code=404, detail="Favourite not found")
        return {"success": True, "memory_id": memory_id}
    finally:
        db.close()


# ── Coordinated personal agents ─────────────────────────────────────────

@router.get("/api/agents", tags=["agents"], summary="List the coordinated personal agents")
async def agents_list(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return {"agents": agents.list_agents()}


@router.get("/api/agents/{name}/brief", tags=["agents"], summary="Build one agent's authorised brief")
async def agents_brief(name: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Return one agent's deterministic brief.

    The agent can only read the context domains and tools declared in its spec,
    all scoped to the authenticated user. Unavailable dependencies are reported
    as unavailable rather than filled in.
    """
    db = database.get_db_session()
    try:
        try:
            wya_token = get_wya_token(auth_user_id)
        except Exception:
            logger.warning("unexpected error in %s", "agents_brief", exc_info=True)
            wya_token = None
        return await agents.build_brief(name, auth_user_id, db, wya_token)
    except agents.AgentError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail) from e
    finally:
        db.close()


# ── AI readiness and model adapters ──────────────────────────────────────

@router.get("/api/ai/readiness", tags=["ai"], summary="Readiness of every optional AI capability")
async def ai_readiness(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Installed/configured/present status only; never a credential value."""
    return model_readiness.readiness_report()


@router.get("/api/ai/readiness/{capability}", tags=["ai"], summary="Readiness of one AI capability")
async def ai_readiness_one(capability: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    report = model_readiness.get_capability(capability)
    if report is None:
        raise HTTPException(status_code=404, detail="Unknown AI capability")
    return report


@router.get("/api/ai/adapters", tags=["ai"], summary="Registered model adapters and their versions")
async def ai_adapters(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return {"adapters": ml_adapters.REGISTRY.describe()}


@router.post("/api/ai/adapters/{key}/infer", tags=["ai"], summary="Validate and run one model adapter")
async def ai_adapter_infer(key: str, body: AdapterInferBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """An unready model returns a typed failure, never a fabricated prediction."""
    adapter = ml_adapters.REGISTRY.get(key)
    if adapter is None:
        raise HTTPException(status_code=404, detail="Unknown model adapter")
    try:
        adapter.validate_input(body.payload)
        adapter.preprocess(body.payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return adapter.infer(body.payload).public()


@router.post("/api/ai/avatar-reconstruction", tags=["ai"], summary="Run the consented avatar reconstruction pipeline")
async def ai_avatar_reconstruction(body: AvatarReconstructionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Returns an honest unavailable status while no trained model is installed."""
    try:
        return avatar_reconstruction.reconstruct(auth_user_id, body.image, body.consent)
    except avatar_reconstruction.ReconstructionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


