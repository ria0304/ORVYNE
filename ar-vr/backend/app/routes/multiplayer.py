"""Multiplayer world-session endpoints: instances, reconnection, quality, state.

The routes are thin adapters over ``app.world.multiplayer``. Authentication is
the normal ORVYNE bearer token; the user id always comes from the token, never
from the request body.
"""
from __future__ import annotations

import time
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import database
from ..auth import get_current_user
from ..presence.core import get_presence_hub
from ..rate_limiter import limiter
from ..world import multiplayer

router = APIRouter()


def _gateway_id() -> Optional[str]:
    try:
        return get_presence_hub().instance_id
    except Exception:  # noqa: BLE001 - an unavailable hub must not break the route
        return None


def _http_error(error: multiplayer.MultiplayerError) -> HTTPException:
    if isinstance(error, multiplayer.SessionExpired):
        return HTTPException(status_code=410, detail=str(error))
    if isinstance(error, multiplayer.SessionNotFound):
        return HTTPException(status_code=404, detail=str(error))
    if isinstance(error, multiplayer.DestinationAtCapacity):
        return HTTPException(status_code=503, detail=str(error))
    return HTTPException(status_code=422, detail=str(error))


class QualityBody(BaseModel):
    latency_ms: float = Field(default=0.0, ge=0, le=multiplayer.MAX_LATENCY_MS)
    packet_loss: float = Field(default=0.0, ge=0, le=1)
    jitter_ms: float = Field(default=0.0, ge=0, le=multiplayer.MAX_JITTER_MS)


class EnterBody(BaseModel):
    destination_id: str = Field(min_length=1, max_length=multiplayer.MAX_ID)
    kind: str = Field(default="public", pattern="^(public|private|friends|group|player)$")
    capacity: Optional[int] = Field(default=None, ge=multiplayer.MIN_CAPACITY, le=multiplayer.MAX_CAPACITY)
    position: Optional[Dict[str, Any]] = None
    idempotency_key: Optional[str] = Field(default=None, max_length=multiplayer.MAX_KEY)


class HeartbeatBody(BaseModel):
    input_sequence: Optional[int] = Field(default=None, ge=0)
    position: Optional[Dict[str, Any]] = None
    quality: Optional[QualityBody] = None


class StateBody(BaseModel):
    state: Dict[str, Any]
    sequence: Optional[int] = Field(default=None, ge=0)
    state_version: Optional[int] = Field(default=None, ge=0)


class LeaveBody(BaseModel):
    reason: str = Field(default="left", max_length=32)
    idempotency_key: Optional[str] = Field(default=None, max_length=multiplayer.MAX_KEY)


@router.post(
    "/api/world/multiplayer/sessions/enter",
    tags=["multiplayer"],
    summary="Join or resume a shared world instance",
)
@limiter.limit("240/minute")
def multiplayer_enter(
    request: Request,
    response: Response,
    body: EnterBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return multiplayer.enter(
            db,
            auth_user_id,
            body.destination_id,
            kind=body.kind,
            capacity=body.capacity,
            owner_id=auth_user_id if body.kind != "public" else None,
            gateway_id=_gateway_id(),
            position=body.position,
            idempotency_key=body.idempotency_key,
        )
    except multiplayer.MultiplayerError as error:
        raise _http_error(error) from error
    finally:
        db.close()


@router.post(
    "/api/world/multiplayer/sessions/heartbeat",
    tags=["multiplayer"],
    summary="Keep a session alive and reconcile client input",
)
@limiter.limit("600/minute")
def multiplayer_heartbeat(
    request: Request,
    response: Response,
    body: HeartbeatBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return multiplayer.heartbeat(
            db,
            auth_user_id,
            input_sequence=body.input_sequence,
            position=body.position,
            quality=body.quality.model_dump() if body.quality is not None else None,
            gateway_id=_gateway_id(),
        )
    except multiplayer.MultiplayerError as error:
        raise _http_error(error) from error
    finally:
        db.close()


@router.post(
    "/api/world/multiplayer/sessions/state",
    tags=["multiplayer"],
    summary="Apply an authoritative state revision",
)
@limiter.limit("600/minute")
def multiplayer_state(
    request: Request,
    response: Response,
    body: StateBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return multiplayer.apply_state(
            db,
            auth_user_id,
            state=body.state,
            sequence=body.sequence,
            state_version=body.state_version,
            gateway_id=_gateway_id(),
        )
    except multiplayer.MultiplayerError as error:
        raise _http_error(error) from error
    finally:
        db.close()


@router.post(
    "/api/world/multiplayer/sessions/leave",
    tags=["multiplayer"],
    summary="Leave the current world instance",
)
@limiter.limit("240/minute")
def multiplayer_leave(
    request: Request,
    response: Response,
    body: LeaveBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return multiplayer.leave(
            db,
            auth_user_id,
            reason=body.reason,
            idempotency_key=body.idempotency_key,
        )
    except multiplayer.MultiplayerError as error:
        raise _http_error(error) from error
    finally:
        db.close()


@router.get(
    "/api/world/multiplayer/sessions/current",
    tags=["multiplayer"],
    summary="Resynchronise the current session after a reconnect",
)
def multiplayer_current(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return multiplayer.snapshot(db, auth_user_id)
    except multiplayer.MultiplayerError as error:
        raise _http_error(error) from error
    finally:
        db.close()


@router.get(
    "/api/world/multiplayer/instances/{destination_id}",
    tags=["multiplayer"],
    summary="Instance discovery and capacity for a destination",
)
def multiplayer_instances(
    destination_id: str,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return multiplayer.destination_instances(db, destination_id, viewer_user_id=auth_user_id)
    except multiplayer.MultiplayerError as error:
        raise _http_error(error) from error
    finally:
        db.close()


@router.get(
    "/api/world/multiplayer/destinations/{destination_id}/players",
    tags=["multiplayer"],
    summary="Players visible in a destination across instances",
)
def multiplayer_players(destination_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {
            "destination_id": destination_id,
            "players": multiplayer.destination_players(
                db, destination_id, exclude_user_id=auth_user_id, viewer_user_id=auth_user_id,
            ),
            "server_time": time.time(),
        }
    except multiplayer.MultiplayerError as error:
        raise _http_error(error) from error
    finally:
        db.close()
