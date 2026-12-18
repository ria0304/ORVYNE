"""ar-vr Integration Layer — FastAPI entrypoint.

Run: uvicorn app.main:app --reload from the ./backend directory.

This is the integration hub that connects BATISSE, WYA, TryOn, and VELARIS
into a unified virtual experience. Each project remains independent; this
layer coordinates API communication without merging databases or business logic.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import math
import os
import re
import time
import uuid
import jwt  # PyJWT for token validation
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, Generator, Optional
from urllib.parse import quote, urlparse
import httpx
from httpx import AsyncClient
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, HTTPException, Form, Depends, File, Header, UploadFile, Query, Body, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from slowapi.middleware import SlowAPIMiddleware
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, text

from . import config
from . import database  # noqa: F401
from . import avatar_generation
from . import avatar_store
from . import agents
from . import home_generation
from . import home_glb_export
from . import crafting_service
from . import commission_service
from . import communities
from . import careers
from . import harmony_service
from . import luna_service
from . import luna_companion
from . import luna_context
from . import luna_memory
from . import luna_chat_actions, luna_intent
from . import luna_tools
from . import luna_proactive as luna_proactive_mod
from . import luna_reminders
from . import luna_briefing
from . import mall
from . import inventory_service
from .inventory_service import _clean
from . import appearance_service
from . import velaris_catalogue
from . import velaris_image_classifier
from . import fitting_service
from . import memory_service
from . import ml_adapters
from . import model_readiness
from . import avatar_reconstruction
from . import npc_dialogue
from . import pet_service
from . import progression_service
from . import presence
from . import presence_store
from . import album_service
from . import creation_collab
from . import creation_studio
from . import experience_ai
from . import story_service
from . import world_objects
from . import world_sessions
from . import vehicle_sessions
from .rate_limiter import client_key, init_rate_limiter, limiter
from .schemas import (
    COMPLETE_LOOK_VERSION,
    AvatarAdjustBody,
    AvatarConsentBody,
    AvatarGenerateBody,
    AvatarModelBody,
    AvatarReconstructBody,
    AvatarOutfitBody,
    AvatarOutfitResponse,
    AvatarProfileBody,
    CommissionClaimBody,
    CompleteLookEnvelope,
    CompleteLookItem,
    CompleteLookListResponse,
    CaptureSaveBody,
    CompleteLookSaveBody,
    DesignCollectionPayload,
    DesignCollectionSaveBody,
    FurnitureSaveBody,
    HarmonyRecomputeBody,
    IntegrationHealth,
    InventoryStateBody,
    MallPurchaseBody,
    LunaChatBody,
    MuteUserBody,
    ReportUserBody,
    ReportResolveBody,
    GiftSendBody,
    TradeOfferBody,
    TradeActionBody,
    CreditAdjustmentBody,
    DailyEarnBody,
    LunaExpression,
    LunaCompanionUpdate,
    LunaStateUpdate,
    MemoryCreateBody,
    MemoryUpdateBody,
    MemoryOptOutBody,
    PetAdoptBody,
    PetUpdateBody,
    PetCareBody,
    ReminderCreateBody,
    MemoryFavouriteBody,
    CommunityCreateBody,
    CommunityUpdateBody,
    CommunityPostBody,
    CommunityInviteBody,
    CommunityMemberDecisionBody,
    CommunityRoleBody,
    CareerStartBody,
    AdapterInferBody,
    AvatarReconstructionBody,
    ProactiveConfigBody,
    RoomFunctionAssignmentBody,
    CraftActionBody,
    CraftStartBody,
    CraftingStationSyncBody,
    ResourceCollectBody,
    ResourceSyncBody,
    TitleUpdateBody,
    VenueVisitBody,
    WorldStateBody,
    VehicleSessionBody,
    ToolExecuteBody,
    ProfileUpdateBody,
    FriendRequestCreateBody,
    FriendRequestActionBody,
    BlockUserBody,
    InviteCreateBody,
    InviteActionBody,
    HomeVisitRevokeAllBody, HomeVisitRevokeBody,
    reject_glb_data_uri,
    WorldObjectInteractBody,
    DestinationVisitBody,
    CreationCreateBody,
    CreationUpdateBody,
    CreationCollaboratorBody,
    CreationCollabPresenceBody,
    CreationMergeBody,
    ListingCreateBody,
    ListingModerateBody,
    ListingReviewBody,
    CreatorProfileBody,
    StoryStartBody,
    StoryAdvanceBody,
    AlbumCreateBody,
    AlbumUpdateBody,
    AlbumItemBody,
    ExperienceAIBody,
    ListingReportBody,
)
from .services import batisse_service, wya_service, tryon_service, velaris_service  # noqa: F401
from .request_context import client_ip_var
from .auth import get_current_user, get_wya_token, clear_wya_token, get_tryon_user_id, user_id_from_token, router as auth_router
from .gateway_helpers import _activity_dedupe, _advance_story_for_activity, _is_admin_user, _record_activity, _require_admin
from . import game as game_router
from . import capsule as capsule_router
from . import style_features as style_router
from .services.batisse_service import get_batisse_service
from .services.wya_service import get_wya_service
from .services.tryon_service import get_tryon_service
from .services.velaris_service import get_velaris_service
from .services import garment_geometry

logger = logging.getLogger(__name__)




# ── Lifespan ──────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(_: FastAPI):
    """Startup and shutdown for the integration service."""
    if config.USING_DEV_JWT_SECRET:
        if config.ORVYNE_ENV == "production":
            raise RuntimeError("INTEGRATION_JWT_SECRET must be set in production; refusing to use the public dev secret")
        logger.warning("Using an ephemeral development JWT secret; tokens will invalidate on restart. Set INTEGRATION_JWT_SECRET before deploying.")
    # Startup
    config.ensure_dirs()
    database.init_db()
    logger.info("ar-vr integration service starting up (v%s)", config.APP_VERSION)

    # Initialize service singletons
    from app.services.tryon_service import get_tryon_service, _tryon_service
    from app.services.batisse_service import get_batisse_service, _batisse_service
    from app.services.wya_service import get_wya_service, _wya_service
    from app.services.velaris_service import get_velaris_service, _velaris_service

    # Initialize tryon singleton
    tryon_svc = get_tryon_service()

    # Verify downstream service connectivity
    db = database.get_db_session()
    services_check: Dict[str, bool] = {}

    try:
        # Check BATISSE
        try:
            svc = get_batisse_service()
            ping_result = await svc.ping()
            services_check["batisse"] = ping_result
            if ping_result:
                logger.info("BATISSE service reachable")
            else:
                logger.warning("BATISSE service not reachable: ping returned False")
        except Exception as e:
            services_check["batisse"] = False
            logger.warning(f"BATISSE service not reachable: {e}")

        # Check WYA
        try:
            svc = get_wya_service()
            ping_result = await svc.ping()
            services_check["wya"] = ping_result
            if ping_result:
                logger.info("WYA service reachable")
            else:
                logger.warning("WYA service not reachable: ping returned False")
        except Exception as e:
            services_check["wya"] = False
            logger.warning(f"WYA service not reachable: {e}")

        # Check TryOn
        try:
            from app.services.tryon_service import get_tryon_service
            svc = get_tryon_service()
            status = await svc.ping()
            services_check["tryon"] = status
            if status:
                logger.info("TryOn service reachable")
            else:
                logger.warning("TryOn service not reachable: ping failed")
        except Exception as e:
            services_check["tryon"] = False
            logger.warning(f"TryOn service not reachable: {e}")

        # Check VELARIS
        try:
            svc = get_velaris_service()
            ping_result = await svc.ping()
            services_check["velaris"] = ping_result
            if ping_result:
                logger.info("VELARIS service reachable")
            else:
                logger.warning("VELARIS service not reachable: ping returned False")
        except Exception as e:
            services_check["velaris"] = False
            logger.warning(f"VELARIS service not reachable: {e}")
    finally:
        db.close()

    logger.info("Downstream service health: %s", services_check)

    # Distributed presence: the hub keeps owning sockets, the store shares
    # sessions/events with other gateway instances, and the bridge delivers them.
    hub = presence.get_presence_hub()
    store = presence_store.create_presence_store()
    hub.attach_store(store)

    def _cross_worker_delivery_allowed(sender_id: str, recipient_id: str, kind: str) -> bool:
        # Remote chat/emote delivery honours the same block/mute rules as the
        # local loop in the WebSocket handler.
        db2 = database.get_db_session()
        try:
            return not _is_blocked(db2, recipient_id, sender_id) and not _is_muted(db2, recipient_id, sender_id, "chat")
        finally:
            db2.close()

    hub.delivery_filter = _cross_worker_delivery_allowed
    bridge = presence.PresenceBridge(hub, store)
    try:
        await bridge.start()
    except Exception:
        logger.warning("Presence bridge could not start; presence stays process-local", exc_info=True)
        bridge = None
    app.state.presence_bridge = bridge
    app.state.presence_store = store

    yield
    # Shutdown
    if bridge is not None:
        await bridge.stop()
    logger.info("ar-vr integration service shutting down")


# ── App ───────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="ar-vr Integration Layer",
    version=config.APP_VERSION,
    description="Integration layer connecting BATISSE + WYA + TryOn + VELARIS",
    lifespan=lifespan,
)

init_rate_limiter(app)
app.add_middleware(SlowAPIMiddleware)

# CORS — allow origins from config
allowed_origins = config.CORS_ORIGINS if isinstance(config.CORS_ORIGINS, list) else [config.CORS_ORIGINS]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "X-User-Id", "X-Visit-Host-Id", "Idempotency-Key", "X-ORVYNE-CSRF", "X-ORVYNE-SESSION", "X-Request-Id"],
    expose_headers=["X-Request-Id"],
    max_age=3600,
)


app.include_router(auth_router)
app.include_router(world_sessions.router)
app.include_router(game_router.router)
app.include_router(style_router.router)
app.include_router(capsule_router.router)
from . import routes_communities as communities_router
from . import routes_creations as creations_router
from . import routes_marketplace as marketplace_router
from . import routes_memories as memories_router
from . import routes_pets as pets_router
from . import routes_photo_albums as albums_router
from . import routes_stories as stories_router
from . import routes_world_objects as world_objects_router
from . import routes_echoes as echoes_router

app.include_router(communities_router.router)
app.include_router(creations_router.router)
app.include_router(marketplace_router.router)
app.include_router(memories_router.router)
app.include_router(pets_router.router)
app.include_router(albums_router.router)
app.include_router(stories_router.router)
app.include_router(world_objects_router.router)
app.include_router(echoes_router.router)
from . import routes_npc_luna as npc_luna_router  # NPC depth + Luna autonomy

app.include_router(npc_luna_router.router)


def _json_safe(value: Any) -> Any:
    if isinstance(value, float) and not math.isfinite(value):
        return "non-finite number"
    if isinstance(value, BaseException):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _json_safe(nested) for key, nested in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(nested) for nested in value]
    return value


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    """Return JSON-safe validation details without echoing submitted values."""
    errors = [
        {key: value for key, value in error.items() if key not in {"input", "ctx"}}
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": _json_safe(errors)})


@app.exception_handler(communities.CommunityError)
async def community_error_handler(_: Request, exc: communities.CommunityError) -> JSONResponse:
    """One consistent error shape for community permission and validation failures."""
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(careers.CareerError)
async def career_error_handler(_: Request, exc: careers.CareerError) -> JSONResponse:
    """One consistent error shape for career permission, progress and reward failures."""
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(world_objects.WorldObjectError)
async def world_object_error_handler(_: Request, exc: world_objects.WorldObjectError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(creation_studio.StudioError)
async def studio_error_handler(_: Request, exc: creation_studio.StudioError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(story_service.StoryError)
async def story_error_handler(_: Request, exc: story_service.StoryError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(album_service.AlbumError)
async def album_error_handler(_: Request, exc: album_service.AlbumError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


# ── Request Logging Middleware ────────────────────────────────────────────────

def _apply_security_headers(request: Request, response: JSONResponse) -> None:
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    if request.url.path.startswith("/api"):
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'",
        )
    if config.SECURITY_HSTS_ENABLED and request.url.scheme == "https":
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )


@app.middleware("http")
async def log_requests(request: Request, call_next):
    client_ip_var.set(client_key(request))
    supplied_id = request.headers.get("X-Request-Id", "")
    request_id = supplied_id if supplied_id and len(supplied_id) <= 64 and all(
        ch.isalnum() or ch in "-_" for ch in supplied_id
    ) else uuid.uuid4().hex
    request.state.request_id = request_id
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if (
        request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}
        and origin
        and origin not in config.CORS_ORIGINS
    ):
        response = JSONResponse(status_code=403, content={"detail": "Origin not allowed"})
        response.headers["X-Request-Id"] = request_id
        _apply_security_headers(request, response)
        return response
    content_length = request.headers.get("content-length", "")
    if (
        content_length.isdigit()
        and len(content_length) <= 20
        and int(content_length) > config.MAX_REQUEST_BYTES
    ):
        response = JSONResponse(status_code=413, content={"detail": "Request body too large"})
        response.headers["X-Request-Id"] = request_id
        _apply_security_headers(request, response)
        return response

    start = time.perf_counter()
    response = await call_next(request)
    duration_ms = (time.perf_counter() - start) * 1000
    response.headers.setdefault("X-Request-Id", request_id)
    _apply_security_headers(request, response)
    logger.info(
        "[%s] %s %s → %s (%.1fms)",
        request_id,
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
    )
    return response


# ── Health Check ───────────────────────────────────────────────────────────────

@app.get("/api/health", response_model=IntegrationHealth, tags=["meta"])
async def health(strict: bool = False) -> IntegrationHealth:
    """Integration service health with an explicit database probe and downstream readiness."""
    db = database.get_db_session()
    try:
        try:
            db.execute(text("SELECT 1"))
            database_status = "ok"
        except Exception:
            database_status = "unavailable"

        services: Dict[str, str] = {}

        # Check BATISSE
        try:
            svc = get_batisse_service()
            services["batisse"] = "ok" if await svc.ping() else "unreachable"
        except Exception:
            services["batisse"] = "unreachable"

        # Check WYA
        try:
            svc = get_wya_service()
            services["wya"] = "ok" if await svc.ping() else "unreachable"
        except Exception:
            services["wya"] = "unreachable"

        # Check TryOn
        try:
            svc = get_tryon_service()
            services["tryon"] = "ok" if await svc.ping() else "unreachable"
        except Exception:
            services["tryon"] = "unreachable"

        # Check VELARIS
        try:
            svc = get_velaris_service()
            services["velaris"] = "ok" if await svc.ping() else "unreachable"
        except Exception:
            services["velaris"] = "unreachable"
    finally:
        db.close()

    up = sum(1 for v in services.values() if v == "ok")
    if database_status != "ok":
        overall = "down" if up == 0 else "degraded"
        gateway_status = "unavailable"
    else:
        overall = "ok" if up == len(services) else ("down" if up == 0 else "degraded")
        gateway_status = "ok"
    body = IntegrationHealth(
        status=overall,
        gateway=gateway_status,
        database=database_status,
        services=services,
        version=config.APP_VERSION,
    )
    if strict and overall != "ok":
        return JSONResponse(status_code=503, content=body.model_dump())
    return body


# ── Real-time world presence ──────────────────────────────────────────────────

@app.get("/api/presence/status", tags=["meta"], summary="Presence transport and connection metrics (admin)")
def presence_status(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Aggregate presence health. No user identifiers or broker credentials are returned."""
    _require_admin(auth_user_id)
    hub = presence.get_presence_hub()
    bridge = getattr(app.state, "presence_bridge", None)
    return {
        "hub": hub.metrics(),
        "store": presence_store.presence_store_status(),
        "bridge_running": bridge is not None,
    }


def _server_presence_avatar(user_id: str) -> Dict[str, Any] | None:
    """The avatar other players see: resolved server-side from durable records.

    Presence never trusts the client-sent avatar — the canonical appearance
    resolver is the only source, exactly as for pets/companion visibility.
    Returns None on failure so the caller can fall back to the sanitized
    client payload rather than break the session.
    """
    db = database.get_db_session()
    try:
        raw = appearance_service.presence_avatar(db, user_id)
        return presence.sanitize_avatar(raw)
    except Exception:
        logger.warning("Failed to resolve server presence avatar for %s", user_id, exc_info=True)
        return None
    finally:
        db.close()


@app.websocket("/api/world/presence")
async def world_presence(
    websocket: WebSocket,
    token: str | None = Query(default=None),
    scope: str | None = Query(default=None),
) -> None:
    """Share coarse avatar position/heading with users in the same public space.

    The browser cannot attach an Authorization header to a WebSocket handshake,
    so the ORVYNE JWT travels as the Sec-WebSocket-Protocol value (echoed on
    accept) and is validated exactly like an HTTP request. The legacy
    ``?token=`` query parameter is still accepted for non-browser clients.
    Only allowed public scopes (currently the mall) are shared:
    private homes never enter presence, so home data cannot leak to other users.
    """
    origin = (websocket.headers.get("origin") or "").strip().rstrip("/")
    if origin and origin not in config.CORS_ORIGINS:
        await websocket.close(code=1008)
        return
    header_protocols = [
        part.strip()
        for part in (websocket.headers.get("sec-websocket-protocol") or "").split(",")
        if part.strip()
    ]
    header_token = header_protocols[0] if header_protocols else None
    cookie_token = websocket.cookies.get(config.AUTH_COOKIE_NAME)
    user_id = None
    subprotocol_echo: str | None = None
    for candidate, from_header in ((header_token, True), (cookie_token, False), (token, False)):
        if not candidate:
            continue
        try:
            user_id = user_id_from_token(candidate)
            subprotocol_echo = candidate if from_header else None
            break
        except HTTPException:
            continue
    if user_id is None:
        await websocket.close(code=1008)
        return
    safe_scope = presence.sanitize_scope(scope)
    if safe_scope is None:
        await websocket.close(code=1008)
        return

    # Studio editing sessions are private to a creation's owner, editors and
    # viewers; a stranger is rejected before the handshake completes.
    if safe_scope.startswith("studio:"):
        access_db = database.get_db_session()
        try:
            row = creation_studio._creation_row(access_db, safe_scope[7:])
            allowed = creation_studio._role(access_db, row, user_id) is not None
        except creation_studio.StudioError:
            allowed = False
        finally:
            access_db.close()
        if not allowed:
            await websocket.close(code=1008)
            return

    db = database.get_db_session()
    companion_shared = True
    my_pets: list[Dict[str, Any]] = []
    server_avatar: Dict[str, Any] | None = None
    try:
        try:
            server_avatar = presence.sanitize_avatar(appearance_service.presence_avatar(db, user_id))
        except Exception:
            logger.warning("Failed to resolve server presence avatar for %s", user_id, exc_info=True)
            server_avatar = None
        account = db.query(database.Account).filter_by(id=user_id).first()
        pet_rows = db.query(database.Pets).filter_by(user_id=user_id).order_by(database.Pets.id.asc()).limit(2).all()
        my_pets = [
            {"species": row.species, "name": row.name, "coat_color": row.coat_color, "accessory": row.accessory}
            for row in pet_rows
        ]
        display_name = ((account.full_name if account else "") or "").strip()
        companion = db.query(database.LunaCompanion).filter_by(user_id=user_id).first()
        if companion is not None:
            companion_shared = bool(companion.share_in_presence)
        if safe_scope.startswith("home:"):
            host_user_id = safe_scope[5:]
            if host_user_id != user_id:
                if _is_blocked(db, user_id, host_user_id) or _is_blocked(db, host_user_id, user_id):
                    await websocket.close(code=1008)
                    return
                has_active = _active_home_visit_session(db, host_user_id, user_id) is not None
                if not _home_visit_allowed(db, host_user_id, user_id, has_accepted_invite=has_active):
                    await websocket.close(code=1008)
                    return
    finally:
        db.close()

    await websocket.accept(subprotocol=subprotocol_echo)
    hub = presence.get_presence_hub()
    try:
        self_payload, others = await hub.join(
            user_id, websocket, display_name=display_name, scope=safe_scope
        )
    except RuntimeError:
        await websocket.close(code=1013)
        return
    except Exception as e:
        logger.error("Presence join failed: %s", e, exc_info=True)
        await websocket.close(code=1011)
        return

    # Remote Luna/pet state is server-enriched: pets come from the owner's rows,
    # never from the client payload. The avatar is likewise server-resolved
    # (and overrides any resumed client-asserted session avatar).
    await hub.set_pets(user_id, my_pets)
    self_payload["pets"] = my_pets
    if server_avatar is not None:
        await hub.set_avatar(user_id, server_avatar)
        self_payload["avatar"] = server_avatar
    last_client_avatar_sig: str | None = None
    last_chat_at = 0.0
    last_emote_at = 0.0
    last_update_at = 0.0

    # Add friend information to welcome payloads. The pre-accept session was
    # already closed, so use a short-lived session here instead of reusing it
    # (reusing a closed Session leaks a pooled connection).
    friend_db = database.get_db_session()
    try:
        self_payload_with_friend = {**self_payload, "is_friend": _are_friends(friend_db, user_id, user_id)}
        others_with_friend = [
            {**player, "is_friend": _are_friends(friend_db, user_id, player["user_id"])} for player in others
        ]
    finally:
        friend_db.close()

    try:
        await websocket.send_json({
            "type": "welcome",
            "self": self_payload_with_friend,
            "players": others_with_friend,
            "activities": hub.activities_in_scope(safe_scope),
        })
        await hub.publish({"type": "join", "player": self_payload}, exclude=user_id, scope=safe_scope, kind="join")
    except Exception as e:
        logger.error("Presence welcome/broadcast failed: %s", e, exc_info=True)
        await websocket.close(code=1011)
        return

    try:
        while True:
            text = await websocket.receive_text()
            message = presence.parse_client_message(text)
            if not message:
                continue
            kind = message.get("type")
            if safe_scope.startswith("home:"):
                host_user_id = safe_scope[5:]
                if host_user_id != user_id:
                    db = database.get_db_session()
                    try:
                        if _is_blocked(db, user_id, host_user_id) or _is_blocked(db, host_user_id, user_id):
                            await websocket.close(code=1008)
                            return
                        has_active = _active_home_visit_session(db, host_user_id, user_id) is not None
                        prof = db.query(database.UserProfile).filter_by(user_id=host_user_id).first()
                        policy = (prof.home_visit_policy if prof else "friends") or "friends"
                        if policy == "invite":
                            allowed = has_active
                        else:
                            allowed = _home_visit_allowed(db, host_user_id, user_id, has_accepted_invite=has_active)
                        if not allowed:
                            await websocket.close(code=1008)
                            return
                    finally:
                        db.close()
            if kind == "ping":
                await websocket.send_json({"type": "pong"})
                continue
            if kind == "chat":
                if time.time() - last_chat_at < 0.5:
                    continue
                last_chat_at = time.time()
                text = presence.sanitize_chat(message.get("text"))
                if text is not None:
                    chat_msg = {"type": "chat", "user_id": user_id, "display_name": display_name or "Neighbour", "text": text, "at": time.time()}
                    recipients = await hub.recipients(scope=safe_scope)
                    dead = []
                    for rid, ws in recipients:
                        db2 = database.get_db_session()
                        try:
                            if _is_blocked(db2, rid, user_id) or _is_muted(db2, rid, user_id, "chat"):
                                continue
                        finally:
                            db2.close()
                        try:
                            await ws.send_json(chat_msg)
                        except Exception:
                            dead.append(rid)
                    for rid in dead:
                        removed_d, ds, _ = await hub.leave(rid)
                        if removed_d and ds is not None:
                            await hub.broadcast({"type": "leave", "user_id": rid}, scope=ds)
                    await hub.publish_event("chat", safe_scope, chat_msg)
                continue
            if kind == "emote":
                if time.time() - last_emote_at < 0.3:
                    continue
                last_emote_at = time.time()
                emote = presence.sanitize_emote(message.get("emote"))
                if emote is not None:
                    emote_msg = {"type": "emote", "user_id": user_id, "display_name": display_name or "Neighbour", "emote": emote, "at": time.time()}
                    recipients = await hub.recipients(scope=safe_scope)
                    dead = []
                    for rid, ws in recipients:
                        db2 = database.get_db_session()
                        try:
                            if _is_blocked(db2, rid, user_id) or _is_muted(db2, rid, user_id, "chat"):
                                continue
                        finally:
                            db2.close()
                        try:
                            await ws.send_json(emote_msg)
                        except Exception:
                            dead.append(rid)
                    for rid in dead:
                        removed_d, ds, _ = await hub.leave(rid)
                        if removed_d and ds is not None:
                            await hub.broadcast({"type": "leave", "user_id": rid}, scope=ds)
                    await hub.publish_event("emote", safe_scope, emote_msg)
                continue
            if kind == "studio":
                payload = presence.sanitize_studio_message(message)
                if payload is not None:
                    await hub.publish(
                        {"type": "studio", **payload, "user_id": user_id, "at": time.time()},
                        exclude=user_id, scope=safe_scope, kind="studio",
                    )
                continue
            if kind == "object":
                update = presence.sanitize_object_update(message)
                if update is not None:
                    await hub.publish(
                        {"type": "object", **update, "user_id": user_id, "at": time.time()},
                        exclude=user_id, scope=safe_scope, kind="object",
                    )
                continue
            if kind == "activity_start":
                payload, error = await hub.start_activity(user_id, message.get("activity"), safe_scope)
                if payload is not None:
                    _activity_msg = {"type": "activity", "event": "started", "activity": payload}
                    await hub.broadcast(_activity_msg, scope=safe_scope)
                    await hub.publish_event("activity", safe_scope, _activity_msg)
                elif error and error not in ("invalid_kind", "not_in_scope"):
                    await websocket.send_json({"type": "activity_error", "action": "start", "error": error})
                continue
            if kind == "activity_join":
                payload, error = await hub.join_activity(user_id, message.get("activity_id"))
                if payload is not None:
                    event = "started" if (payload.get("state") == "active" and payload.get("started_at")) else "joined"
                    _activity_msg = {"type": "activity", "event": event, "activity": payload}
                    await hub.broadcast(_activity_msg, scope=safe_scope)
                    await hub.publish_event("activity", safe_scope, _activity_msg)
                elif error and error not in ("invalid_activity", "not_in_scope"):
                    await websocket.send_json({"type": "activity_error", "action": "join", "error": error})
                continue
            if kind == "activity_leave":
                payload, error = await hub.leave_activity(user_id, message.get("activity_id"))
                if payload is not None:
                    _activity_msg = {"type": "activity", "event": error or "left", "activity": payload}
                    await hub.broadcast(_activity_msg, scope=safe_scope)
                    await hub.publish_event("activity", safe_scope, _activity_msg)
                elif error and error not in ("invalid_activity", "not_in_scope"):
                    await websocket.send_json({"type": "activity_error", "action": "leave", "error": error})
                continue
            if kind == "activity_finish":
                payload, error, newly_completed = await hub.finish_activity(user_id, message.get("activity_id"))
                if payload is not None:
                    _activity_msg = {"type": "activity", "event": "completed", "activity": payload}
                    await hub.broadcast(_activity_msg, scope=safe_scope)
                    await hub.publish_event("activity", safe_scope, _activity_msg)
                    participant_ids = [
                        str(p.get("user_id") or "")
                        for p in payload.get("participants", [])
                        if isinstance(p, dict) and p.get("user_id")
                    ]
                    if newly_completed:
                        for participant_id in participant_ids:
                            _record_activity(
                                participant_id,
                                "shared_activity_completed",
                                {
                                    "activity_id": payload.get("activity_id"),
                                    "kind": payload.get("kind"),
                                    "participants": participant_ids,
                                },
                                dedupe_key=f"shared-{payload.get('activity_id')}-{participant_id}",
                            )
                elif error and error not in ("invalid_activity", "not_in_scope"):
                    await websocket.send_json({"type": "activity_error", "action": "finish", "error": error})
                continue
            if kind != "update":
                continue
            # Flood guard: legitimate clients report at ~150 ms cadence;
            # faster than 20 ms per socket is dropped (first frame passes).
            if time.time() - last_update_at < 0.02:
                continue
            last_update_at = time.time()
            if not companion_shared:
                # The owner's saved privacy setting decides what leaves the server.
                message = {key: value for key, value in message.items() if key != "companion"}
            # Remote avatar is server-resolved: ignore the client-sent avatar.
            # Recompute only when the client avatar payload changes (an outfit
            # or profile save), not on bare movement updates.
            client_avatar_sig = (
                json.dumps(message.get("avatar"), sort_keys=True, default=str)
                if "avatar" in message else None
            )
            if client_avatar_sig is not None and client_avatar_sig != last_client_avatar_sig:
                last_client_avatar_sig = client_avatar_sig
                refreshed = _server_presence_avatar(user_id)
                if refreshed is not None:
                    server_avatar = refreshed
            if server_avatar is not None:
                message = {**message, "avatar": server_avatar}
            player = await hub.update(user_id, message)
            if player is not None:
                friend_db = database.get_db_session()
                try:
                    is_friend = _are_friends(friend_db, user_id, player["user_id"])
                finally:
                    friend_db.close()
                player_with_friend = {**player, "is_friend": is_friend}
                await hub.publish(
                    {"type": "update", "player": player_with_friend}, exclude=user_id, scope=safe_scope, kind="update"
                )
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.debug("world presence socket closed unexpectedly", exc_info=True)
    finally:
        activity_updates = await hub.detach_user_activities(user_id)
        for activity_scope, activity_payload, activity_event in activity_updates:
            _activity_msg = {"type": "activity", "event": activity_event, "activity": activity_payload}
            await hub.broadcast(_activity_msg, scope=activity_scope)
            await hub.publish_event("activity", activity_scope, _activity_msg)
        removed, left_scope, shared_closed = await hub.leave(user_id, websocket)
        if removed and left_scope is not None:
            await hub.broadcast({"type": "leave", "user_id": user_id}, scope=left_scope)
            if shared_closed:
                await hub.publish_event("leave", left_scope, {"type": "leave", "user_id": user_id})


# ── Downstream error mapping ──────────────────────────────────────────────────

def downstream_error(service: str, exc: Exception) -> HTTPException:
    """Map a failed downstream call to an honest HTTP error (never a 200)."""
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        detail = f"{service} returned {code}"
        try:
            body = exc.response.json()
            msg = body.get("detail") or body.get("message") or (body.get("error") or {}).get("message")
            if isinstance(msg, str):
                detail += f": {msg[:160]}"
        except (json.JSONDecodeError, ValueError):
            pass  # unable to parse error body; detail already contains status code
        if code in (400, 404, 409, 413, 415, 422):
            return HTTPException(status_code=code, detail=detail)
        if code in (401, 403):
            return HTTPException(status_code=424, detail=f"{detail} (the {service} session was rejected; sign in again)")
        if code == 503:
            return HTTPException(status_code=503, detail=detail)
        if code == 429:
            # Preserve 429 with Retry‑After when available; do not convert to 502.
            retry_after = exc.response.headers.get("retry-after")
            if retry_after:
                return HTTPException(status_code=429, detail=detail, headers={"Retry-After": retry_after})
            return HTTPException(status_code=429, detail=detail)
        return HTTPException(status_code=502, detail=detail)
    if isinstance(exc, (httpx.TransportError, httpx.TimeoutException)):
        return HTTPException(status_code=503, detail=f"{service} is unavailable")
    return HTTPException(status_code=502, detail=f"{service} call failed: {str(exc)[:100]}")


# ── BATISSE — Floor plan to virtual home ──────────────────────────────────────

def _linked_project_id(user_id: str) -> int | None:
    db = database.get_db_session()
    try:
        meta = db.query(database.IntegrationMetadata).filter_by(user_id=user_id).first()
        return meta.batisse_project_id if meta else None
    finally:
        db.close()


def _require_project(user_id: str) -> int:
    pid = _linked_project_id(user_id)
    if pid is None:
        raise HTTPException(status_code=404, detail="No BATISSE home yet: upload a floor plan first")
    return pid


def _link_project(user_id: str, project_id: int) -> None:
    db = database.get_db_session()
    try:
        meta = db.query(database.IntegrationMetadata).filter_by(user_id=user_id).first()
        if meta is None:
            meta = database.IntegrationMetadata(user_id=user_id, room_assignments={})
            db.add(meta)
        meta.batisse_project_id = project_id
        db.commit()
    finally:
        db.close()


MAX_PLAN_BYTES = 25 * 1024 * 1024


@app.post("/api/batisse/upload", tags=["batisse"], summary="Upload a floor plan and generate the user's home")
async def batisse_upload(
    request: Request,
    file: UploadFile = File(...),
    name: str = Form(""),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Create (or reuse) the user's BATISSE project, upload the plan image/PDF and run detection."""
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot upload floor plans while visiting a host home")
    content = await file.read(MAX_PLAN_BYTES + 1)
    if not content:
        raise HTTPException(status_code=422, detail="The uploaded file is empty")
    if len(content) > MAX_PLAN_BYTES:
        raise HTTPException(status_code=413, detail="Floor plan exceeds the 25 MB limit")
    svc = get_batisse_service()
    try:
        project_id = _linked_project_id(auth_user_id)
        if project_id is None:
            project = await svc.create_project(name.strip() or "My ORVYNE home")
            project_id = project["id"]
            _link_project(auth_user_id, project_id)
        upload = await svc.upload_plan(project_id, file.filename or "plan.png", content, file.content_type or "")
        processed = await svc.process_plan(project_id, upload["id"], replace_existing=True)
    except Exception as e:
        logger.error("BATISSE upload failed: %s", e)
        raise downstream_error("BATISSE", e)
    geometry = processed.get("geometry", {})   # BATISSE returns the FloorPlanGeometry itself
    return {
        "success": True,
        "project_id": project_id,
        "upload_id": upload["id"],
        "units": geometry.get("units"),
        # 3D needs real-world metres; pixel geometry still needs a scale (see /api/batisse/scale-from-longest-wall)
        "ready_for_3d": geometry.get("units") == "m",
        "room_count": sum(len(f.get("rooms", [])) for f in geometry.get("floors", [])),
        # The game client builds its draft rooms from this geometry
        # (floors[].rooms polygons); without it the upload could never
        # produce a usable home in the client.
        "geometry": geometry,
    }


@app.get("/api/batisse/geometry", tags=["batisse"], summary="Validated geometry of the signed-in user's home (or visited host)")
async def batisse_get_geometry_default(request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    owner_id, visit = _resolve_home_owner(request, auth_user_id)
    project_id = _linked_project_id(owner_id)
    if project_id is None:
        if visit:
            raise HTTPException(status_code=404, detail="Host has no BATISSE home yet")
        raise HTTPException(status_code=404, detail="No BATISSE home yet: upload a floor plan first")
    try:
        geom = await get_batisse_service().get_geometry(project_id)
        if visit and isinstance(geom, dict):
            geom = dict(geom)
            geom["visiting_host_id"] = visit.host_user_id
        return geom
    except Exception as e:
        raise downstream_error("BATISSE", e)


@app.get("/api/home/batisse-geometry/{host_user_id}", tags=["home"], summary="View a host's BATISSE geometry if allowed")
async def home_batisse_geometry_for_host(request: Request, host_user_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if host_user_id == auth_user_id:
        return await batisse_get_geometry_default(request, auth_user_id)
    db = database.get_db_session()
    try:
        if _is_blocked(db, auth_user_id, host_user_id) or _is_blocked(db, host_user_id, auth_user_id):
            raise HTTPException(status_code=403, detail="Access denied")
        has_active = _active_home_visit_session(db, host_user_id, auth_user_id) is not None
        prof = db.query(database.UserProfile).filter_by(user_id=host_user_id).first()
        policy = (prof.home_visit_policy if prof else "friends") or "friends"
        allowed = has_active if policy == "invite" else _home_visit_allowed(db, host_user_id, auth_user_id, has_accepted_invite=has_active)
        if not allowed:
            raise HTTPException(status_code=403, detail="You do not have permission to visit this home")
        project_id = _linked_project_id(host_user_id)
        if project_id is None:
            raise HTTPException(status_code=404, detail="Host has no BATISSE home yet")
    finally:
        db.close()
    try:
        geom = await get_batisse_service().get_geometry(project_id)
        geom = dict(geom) if isinstance(geom, dict) else {"geometry": geom}
        geom["visiting_host_id"] = host_user_id
        return geom
    except HTTPException:
        raise
    except Exception as e:
        raise downstream_error("BATISSE", e)


@app.get("/api/batisse/projects/{project_id}/geometry", tags=["batisse"],
         summary="Geometry for a project (only the user's own)")
async def batisse_get_geometry(project_id: int, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if project_id != _linked_project_id(auth_user_id):
        raise HTTPException(status_code=403, detail="That BATISSE project does not belong to you")
    try:
        return await get_batisse_service().get_geometry(project_id)
    except Exception as e:
        raise downstream_error("BATISSE", e)


class ScaleReferenceBody(BaseModel):
    p1: list[float] = Field(min_length=2, max_length=2)
    p2: list[float] = Field(min_length=2, max_length=2)
    length: float = Field(gt=0)
    unit: str = "m"


@app.post("/api/batisse/scale-reference", tags=["batisse"], summary="Set the real-world scale of the user's plan")
async def batisse_set_scale_reference(body: ScaleReferenceBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot modify home scale while visiting another home")
    project_id = _require_project(auth_user_id)
    try:
        return await get_batisse_service().set_scale_reference(project_id, body.p1, body.p2, body.length, body.unit)
    except Exception as e:
        raise downstream_error("BATISSE", e)


class ScaleFromWallBody(BaseModel):
    length: float = Field(gt=0, le=1000)
    unit: str = "m"


@app.post("/api/batisse/scale-from-longest-wall", tags=["batisse"],
          summary="Set scale by giving the real length of the plan's longest wall")
async def batisse_scale_from_longest_wall(body: ScaleFromWallBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot modify home scale while visiting another home")
    project_id = _require_project(auth_user_id)
    svc = get_batisse_service()
    try:
        current = await svc.get_geometry(project_id)
        floors = current.get("geometry", {}).get("floors", [])
        walls = [w for f in floors for w in f.get("walls", [])]
        if not walls:
            raise HTTPException(status_code=422, detail="No walls were detected in your floor plan")
        longest = max(walls, key=lambda w: ((w["end"][0] - w["start"][0]) ** 2 + (w["end"][1] - w["start"][1]) ** 2))
        await svc.set_scale_reference(project_id, longest["start"], longest["end"], body.length, body.unit)
        return await svc.get_geometry(project_id)
    except Exception as e:
        raise downstream_error("BATISSE", e)


# ── Room-level permissions and editing ──────────────────────────────────────

class RoomUpdateBody(BaseModel):
    room_id: str = Field(..., max_length=255)
    function: str | None = None
    name: str | None = None


_BATISSE_ROOM_TYPES = {
    "living", "bedroom", "kitchen", "bathroom", "dining", "hallway",
    "balcony", "utility", "storage", "other",
}


async def _batisse_load_geometry(auth_user_id: str) -> tuple[int, Dict[str, Any]]:
    project_id = _require_project(auth_user_id)
    try:
        raw = await get_batisse_service().get_geometry(project_id)
    except httpx.HTTPStatusError as exc:
        raise downstream_error("BATISSE", exc) from exc
    except Exception as exc:
        raise downstream_error("BATISSE", exc) from exc
    geometry = raw.get("geometry") if isinstance(raw, dict) else None
    if not isinstance(geometry, dict) or not isinstance(geometry.get("floors"), list):
        raise HTTPException(status_code=502, detail="BATISSE returned geometry without floors")
    return project_id, geometry


async def _batisse_save_geometry(project_id: int, geometry: Dict[str, Any]) -> Dict[str, Any]:
    try:
        raw = await get_batisse_service().put_geometry(project_id, geometry)
    except httpx.HTTPStatusError as exc:
        raise downstream_error("BATISSE", exc) from exc
    except Exception as exc:
        raise downstream_error("BATISSE", exc) from exc
    saved = raw.get("geometry") if isinstance(raw, dict) else None
    return saved if isinstance(saved, dict) else geometry


def _batisse_find_room(geometry: Dict[str, Any], room_id: str) -> tuple[Dict[str, Any] | None, Dict[str, Any] | None]:
    for floor in geometry.get("floors", []):
        for room in floor.get("rooms", []):
            if room.get("id") == room_id:
                return floor, room
    return None, None


def _batisse_room_centroid(room: Dict[str, Any]) -> tuple[float, float]:
    points = [p for p in (room.get("polygon") or []) if isinstance(p, (list, tuple)) and len(p) == 2]
    if not points:
        return 0.0, 0.0
    return (
        sum(float(p[0]) for p in points) / len(points),
        sum(float(p[1]) for p in points) / len(points),
    )


@app.post("/api/batisse/rooms/{room_id}/function", tags=["batisse"], summary="Set room function for navigation")
async def batisse_set_room_function(room_id: str, body: RoomUpdateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    project_id, geometry = await _batisse_load_geometry(auth_user_id)
    _floor, room = _batisse_find_room(geometry, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    if body.name:
        room["name"] = body.name
    # BATISSE rooms carry room_type (no free-form function): map known values.
    function = str(body.function or "").strip().lower()
    if function:
        room["room_type"] = function if function in _BATISSE_ROOM_TYPES else "other"
        room["function"] = function
    saved = await _batisse_save_geometry(project_id, geometry)
    _f, saved_room = _batisse_find_room(saved, room_id)
    return {
        "success": True, "room_id": room_id,
        "function": (saved_room or {}).get("room_type") or function or None,
        "name": (saved_room or {}).get("name"),
        "room": saved_room,
    }


# ── Enhanced home navigation with room awareness ────────────────────────────

class HomeNavigationBody(BaseModel):
    """Body for Luna 'come home' navigation with room specification."""
    target_room: str | None = None


@app.post("/api/luna/come_home", tags=["luna"], summary="Navigate user to their personal home with room")
async def come_home_with_room(auth_user_id: str = Depends(get_current_user), body: HomeNavigationBody = ...) -> Dict[str, Any]:
    """Navigate the user to their assigned home room, optionally targeting a specific room."""
    db = database.get_db_session()
    try:
        # Ensure the user has a house assignment; create starter home if not
        ha = db.query(database.HouseAssignments).filter_by(user_id=auth_user_id).first()
        if ha is None:
            # Assign deterministic starter home
            lot = home_generation.assign_lot(auth_user_id)
            ha = database.HouseAssignments(
                user_id=auth_user_id,
                lot_index=lot["lot_index"],
                street=lot["street"],
                address=lot["address"],
                house_seed=lot["house_seed"],
                source="starter",
                detail={},
            )
            db.add(ha)
            db.commit()
            db.refresh(ha)

        # Set player state to the home position (centre of the starter home lot)
        home_pos_x = 4.0  # centre of 8m wide home
        home_pos_z = 0.0  # centre of 5m deep home
        home_rot_y = 0.0  # face positive z

        ps = db.query(database.PlayerState).filter_by(user_id=auth_user_id).first()
        if ps is None:
            ps = database.PlayerState(user_id=auth_user_id)
            db.add(ps)
        ps.pos_x = home_pos_x
        ps.pos_y = 1.6  # eye level
        ps.pos_z = home_pos_z
        ps.rot_y = home_rot_y
        ps.current_room = body.target_room or "home"
        db.commit()
        db.refresh(ps)

        result = _player_to_dict(ps)
        result["house_assignment"] = {
            "address": ha.address,
            "lot_index": ha.lot_index,
            "street": ha.street,
        }
        if body.target_room:
            result["target_room"] = body.target_room
        return {"success": True, "user_id": auth_user_id, **result}
    except Exception as e:
        db.rollback()
        logger.error("come_home navigation failed: %s", e)
        raise HTTPException(status_code=500, detail=f"Home navigation failed: {str(e)[:200]}")
    finally:
        db.close()




_NOT_IMPLEMENTED_GLB = ("BATISSE has no server-side GLB export (its viewer exports in the browser). "
                        "Build the scene from GET /api/batisse/geometry instead.")


def _glb_response(glb: bytes, report: Dict[str, Any]) -> Response:
    return Response(
        content=glb,
        media_type="model/gltf-binary",
        headers={
            "Content-Disposition": 'attachment; filename="orvyne-home.glb"',
            "X-Export-Walls": str(report.get("walls", 0)),
            "X-Export-Floor-Slabs": str(report.get("floor_slabs", 0)),
            "X-Export-Floors": str(report.get("floors", 0)),
        },
    )


@app.post("/api/batisse/export-glb", tags=["batisse"], summary="Export the signed-in user's home geometry as GLB")
async def batisse_export_glb_default(request: Request, auth_user_id: str = Depends(get_current_user)) -> Response:
    owner_id, _visit = _resolve_home_owner(request, auth_user_id)
    project_id = _linked_project_id(owner_id)
    if project_id is None:
        raise HTTPException(status_code=404, detail="No BATISSE home yet: upload a floor plan first")
    try:
        geometry = await get_batisse_service().get_geometry(project_id)
    except Exception as e:
        raise downstream_error("BATISSE", e)
    try:
        glb, report = home_glb_export.geometry_to_glb(geometry)
    except home_glb_export.ExportError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return _glb_response(glb, report)


@app.post("/api/batisse/projects/{project_id}/geometry/export-glb", tags=["batisse"], summary="Export a project's geometry as GLB")
async def batisse_export_glb(project_id: int, auth_user_id: str = Depends(get_current_user)) -> Response:
    if project_id != _linked_project_id(auth_user_id):
        raise HTTPException(status_code=403, detail="That BATISSE project does not belong to you")
    try:
        geometry = await get_batisse_service().get_geometry(project_id)
    except Exception as e:
        raise downstream_error("BATISSE", e)
    try:
        glb, report = home_glb_export.geometry_to_glb(geometry)
    except home_glb_export.ExportError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return _glb_response(glb, report)


class RoomCreateBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str | None = Field(default=None, max_length=120)
    room_type: str | None = Field(default=None, max_length=32)
    polygon: list[list[float]] = Field(..., min_length=3, max_length=64)


class RoomDimensionsBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    width: float | None = Field(default=None, gt=0, le=1000)
    depth: float | None = Field(default=None, gt=0, le=1000)
    polygon: list[list[float]] | None = Field(default=None, min_length=3, max_length=64)


class RoomConnectBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    room_a_id: str | None = Field(default=None, max_length=255)
    room_b_id: str | None = Field(default=None, max_length=255)
    from_room_id: str | None = Field(default=None, max_length=255)
    to_room_id: str | None = Field(default=None, max_length=255)
    a: str | None = Field(default=None, max_length=255)
    b: str | None = Field(default=None, max_length=255)


def _batisse_valid_polygon(raw: Any) -> list[list[float]]:
    points: list[list[float]] = []
    for point in raw or []:
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise HTTPException(status_code=422, detail="Polygon points must be [x, y] pairs")
        x, y = float(point[0]), float(point[1])
        if not (math.isfinite(x) and math.isfinite(y)):
            raise HTTPException(status_code=422, detail="Polygon coordinates must be finite")
        points.append([x, y])
    if len(points) < 3:
        raise HTTPException(status_code=422, detail="A room polygon needs at least 3 points")
    return points


@app.post("/api/batisse/rooms", tags=["batisse"], summary="Add a room to the first floor of the linked plan")
async def batisse_create_room(body: RoomCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    project_id, geometry = await _batisse_load_geometry(auth_user_id)
    floors = geometry.setdefault("floors", [])
    if not floors:
        floors.append({"id": "floor-0", "name": "Ground floor", "rooms": [], "walls": [], "openings": []})
    floor = floors[0]
    room_id = f"room-{uuid.uuid4().hex[:8]}"
    room_type = str(body.room_type or "").strip().lower()
    room = {
        "id": room_id,
        "name": (body.name or "Room").strip() or "Room",
        "room_type": room_type if room_type in _BATISSE_ROOM_TYPES else "other",
        "polygon": _batisse_valid_polygon(body.polygon),
        "source": "manual",
        "confidence": 1.0,
    }
    floor.setdefault("rooms", []).append(room)
    saved = await _batisse_save_geometry(project_id, geometry)
    _f, saved_room = _batisse_find_room(saved, room_id)
    # Mirror the edit into the playable home model so the player sees it in
    # their house, not only in the plan viewer. Best-effort by design.
    try:
        from . import home_build
        home_mirror = home_build.mirror_batisse_room(
            auth_user_id, room_id=room_id, label=str((saved_room or room).get("name") or room_id),
            polygon=(saved_room or room).get("polygon"), floor_id=str(floor.get("id") or ""),
        )
    except Exception as exc:
        logger.warning("Home mirror failed for BATISSE room create %s: %s", room_id, exc)
        home_mirror = {"mirrored": False, "reason": "home mirror unavailable"}
    return {"success": True, "room_id": room_id, "room": saved_room or room, "home": home_mirror}


@app.delete("/api/batisse/rooms/{room_id}", tags=["batisse"], summary="Remove a room from the linked plan")
async def batisse_delete_room(room_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    project_id, geometry = await _batisse_load_geometry(auth_user_id)
    floor, room = _batisse_find_room(geometry, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    floor["rooms"] = [r for r in floor.get("rooms", []) if r.get("id") != room_id]
    # Prune door/window openings that sat inside the deleted room: the
    # builder would otherwise snap them onto unrelated walls.
    polygon = [p for p in (room.get("polygon") or []) if isinstance(p, (list, tuple)) and len(p) == 2]

    def _inside(px: float, py: float) -> bool:
        inside = False
        count = len(polygon)
        for i in range(count):
            x1, y1 = float(polygon[i][0]), float(polygon[i][1])
            x2, y2 = float(polygon[(i + 1) % count][0]), float(polygon[(i + 1) % count][1])
            if (y1 > py) != (y2 > py) and px < (x2 - x1) * (py - y1) / (y2 - y1) + x1:
                inside = not inside
        return inside

    pruned_openings = 0
    kept_openings = []
    for opening in floor.get("openings", []):
        pos = opening.get("position") if isinstance(opening, dict) else None
        if isinstance(pos, (list, tuple)) and len(pos) == 2 and polygon and _inside(float(pos[0]), float(pos[1])):
            pruned_openings += 1
            continue
        kept_openings.append(opening)
    floor["openings"] = kept_openings
    await _batisse_save_geometry(project_id, geometry)
    try:
        from . import home_build
        home_mirror = home_build.forget_batisse_room(auth_user_id, room_id)
    except Exception as exc:
        logger.warning("Home mirror failed for BATISSE room delete %s: %s", room_id, exc)
        home_mirror = {"mirrored": False, "reason": "home mirror unavailable"}
    return {"success": True, "room_id": room_id, "deleted": True, "pruned_openings": pruned_openings, "home": home_mirror}


@app.put("/api/batisse/rooms/{room_id}/dimensions", tags=["batisse"], summary="Resize a room (polygon or width/depth scaling)")
async def batisse_update_room_dimensions(room_id: str, body: RoomDimensionsBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    project_id, geometry = await _batisse_load_geometry(auth_user_id)
    _floor, room = _batisse_find_room(geometry, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    if body.polygon is not None:
        room["polygon"] = _batisse_valid_polygon(body.polygon)
    else:
        if body.width is None and body.depth is None:
            raise HTTPException(status_code=422, detail="Provide polygon, width, or depth")
        points = _batisse_valid_polygon(room.get("polygon"))
        xs = [p[0] for p in points]
        zs = [p[1] for p in points]
        cur_w = max(xs) - min(xs)
        cur_d = max(zs) - min(zs)
        if cur_w <= 0 or cur_d <= 0:
            raise HTTPException(status_code=422, detail="Current room has no measurable width/depth")
        cx, cz = _batisse_room_centroid(room)
        fx = (body.width / cur_w) if body.width else 1.0
        fz = (body.depth / cur_d) if body.depth else 1.0
        room["polygon"] = [[cx + (x - cx) * fx, cz + (y - cz) * fz] for x, y in points]
    saved = await _batisse_save_geometry(project_id, geometry)
    _f, saved_room = _batisse_find_room(saved, room_id)
    try:
        from . import home_build
        home_mirror = home_build.mirror_batisse_room(
            auth_user_id, room_id=room_id,
            label=str((saved_room or room).get("name") or room_id),
            polygon=(saved_room or room).get("polygon"),
        )
    except Exception as exc:
        logger.warning("Home mirror failed for BATISSE room resize %s: %s", room_id, exc)
        home_mirror = {"mirrored": False, "reason": "home mirror unavailable"}
    return {"success": True, "room_id": room_id, "room": saved_room, "home": home_mirror}


@app.post("/api/batisse/rooms/connect", tags=["batisse"], summary="Open a doorway between two rooms")
async def batisse_connect_rooms(body: RoomConnectBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    room_a_id = body.room_a_id or body.from_room_id or body.a or ""
    room_b_id = body.room_b_id or body.to_room_id or body.b or ""
    if not room_a_id or not room_b_id:
        raise HTTPException(status_code=422, detail="Two room ids are required (room_a_id and room_b_id)")
    if room_a_id == room_b_id:
        raise HTTPException(status_code=422, detail="Cannot connect a room to itself")
    project_id, geometry = await _batisse_load_geometry(auth_user_id)
    floor_a, room_a = _batisse_find_room(geometry, room_a_id)
    _floor_b, room_b = _batisse_find_room(geometry, room_b_id)
    if room_a is None or room_b is None:
        raise HTTPException(status_code=404, detail="Room not found")
    ax, ay = _batisse_room_centroid(room_a)
    bx, by = _batisse_room_centroid(room_b)
    opening = {
        "id": f"door-{uuid.uuid4().hex[:8]}",
        "type": "door",
        "position": [(ax + bx) / 2, (ay + by) / 2],
        # Opening width is in plan units: ~0.9 m, or ~90 px on pixel plans.
        "width": 0.9 if geometry.get("units") == "m" else 90.0,
        "height": 2.1,
        "source": "manual",
        "confidence": 1.0,
    }
    floor_a.setdefault("openings", []).append(opening)
    saved = await _batisse_save_geometry(project_id, geometry)
    _f, saved_floor = _batisse_find_room(saved, room_a_id)
    saved_opening = opening
    if saved_floor is not None:
        for candidate in saved_floor.get("openings", []):
            if candidate.get("id") == opening["id"]:
                saved_opening = candidate
                break
    # The doorway must exist in the home the player lives in, not just the
    # linked plan: record it as a floor opening on the gateway home model.
    # Plan extents normalise the position into the playable 10x8 plan.
    xs: list[float] = []
    zs: list[float] = []
    for plan_floor in geometry.get("floors", []):
        for plan_room in plan_floor.get("rooms", []):
            for point in plan_room.get("polygon") or []:
                if isinstance(point, (list, tuple)) and len(point) == 2:
                    try:
                        xs.append(float(point[0]))
                        zs.append(float(point[1]))
                    except (TypeError, ValueError):
                        continue
    source_bounds = (min(xs), min(zs), max(xs), max(zs)) if xs and zs else None
    try:
        from . import home_build
        home_mirror = home_build.mirror_batisse_opening(
            auth_user_id, opening=saved_opening,
            floor_id=str((floor_a or {}).get("id") or ""),
            source_bounds=source_bounds,
        )
    except Exception as exc:
        logger.warning("Home mirror failed for BATISSE doorway %s: %s", opening["id"], exc)
        home_mirror = {"mirrored": False, "reason": "home mirror unavailable"}
    return {"success": True, "opening": saved_opening, "room_a_id": room_a_id, "room_b_id": room_b_id, "home": home_mirror}


# ── Navigation (persisted per user in player_state) ───────────────────────────

class Vec3(BaseModel):
    x: float
    y: float
    z: float


class Quat(BaseModel):
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    w: float = 1.0


class NavigationBody(BaseModel):
    position: Vec3 | None = None
    rotation: Quat | None = None
    room_id: str | None = Field(default=None, max_length=255)


class HomeNavigationBody(BaseModel):
    """Body for Luna 'come home' navigation."""
    pass


def _finite(*vals: float) -> bool:
    return all(isinstance(v, (int, float)) and v == v and abs(v) != float("inf") for v in vals)


def _player_to_dict(ps) -> Dict[str, Any]:
    if ps is None:
        return {"position": {"x": 0.0, "y": 1.6, "z": 0.0}, "rotation": {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0},
                "room_id": None, "saved": False}
    return {"position": {"x": ps.pos_x, "y": ps.pos_y, "z": ps.pos_z},
            "rotation": {"x": ps.rot_x, "y": ps.rot_y, "z": ps.rot_z, "w": ps.rot_w},
            "room_id": ps.current_room, "saved": True}


def _save_player(user_id: str, body: NavigationBody) -> Dict[str, Any]:
    if body.position and not _finite(body.position.x, body.position.y, body.position.z):
        raise HTTPException(status_code=422, detail="position must be finite numbers")
    if body.rotation and not _finite(body.rotation.x, body.rotation.y, body.rotation.z, body.rotation.w):
        raise HTTPException(status_code=422, detail="rotation must be finite numbers")
    db = database.get_db_session()
    try:
        ps = db.query(database.PlayerState).filter_by(user_id=user_id).first()
        if ps is None:
            ps = database.PlayerState(user_id=user_id)
            db.add(ps)
        if body.position:
            ps.pos_x, ps.pos_y, ps.pos_z = body.position.x, body.position.y, body.position.z
        if body.rotation:
            ps.rot_x, ps.rot_y, ps.rot_z, ps.rot_w = body.rotation.x, body.rotation.y, body.rotation.z, body.rotation.w
        if body.room_id is not None:
            ps.current_room = body.room_id
        db.commit()
        db.refresh(ps)
        return _player_to_dict(ps)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _load_player(user_id: str) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return _player_to_dict(db.query(database.PlayerState).filter_by(user_id=user_id).first())
    finally:
        db.close()


@app.get("/api/navigation/state", tags=["navigation"], summary="Saved position, rotation and room")
async def get_navigation_state(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return {"success": True, "user_id": auth_user_id, **_load_player(auth_user_id)}


@app.put("/api/navigation/state", tags=["navigation"], summary="Save position, rotation and/or room")
async def put_navigation_state(body: NavigationBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if (request.headers.get("X-Visit-Host-Id") or "").strip():
        # Ignore position saves while client is in visitor mode; don't corrupt host/visitor state.
        return {"success": True, "user_id": auth_user_id, "ignored": True}
    return {"success": True, "user_id": auth_user_id, **_save_player(auth_user_id, body)}


@app.post("/api/luna/come_home", tags=["luna"], summary="Navigate user to their personal home")
async def come_home(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Navigate the user to their assigned home room and reset position to the starter home."""
    db = database.get_db_session()
    try:
        # Ensure the user has a house assignment; create starter home if not
        ha = db.query(database.HouseAssignments).filter_by(user_id=auth_user_id).first()
        if ha is None:
            # Assign deterministic starter home
            lot = home_generation.assign_lot(auth_user_id)
            ha = database.HouseAssignments(
                user_id=auth_user_id,
                lot_index=lot["lot_index"],
                street=lot["street"],
                address=lot["address"],
                house_seed=lot["house_seed"],
                source="starter",
                detail={},
            )
            db.add(ha)
            db.commit()
            db.refresh(ha)

        # Set player state to the home position (centre of the starter home lot)
        home_pos_x = 4.0  # centre of 8m wide home
        home_pos_z = 0.0  # centre of 5m deep home
        home_rot_y = 0.0  # face positive z

        ps = db.query(database.PlayerState).filter_by(user_id=auth_user_id).first()
        if ps is None:
            ps = database.PlayerState(user_id=auth_user_id)
            db.add(ps)
        ps.pos_x = home_pos_x
        ps.pos_y = 1.6  # eye level
        ps.pos_z = home_pos_z
        ps.rot_y = home_rot_y
        ps.current_room = "home"
        db.commit()
        db.refresh(ps)

        result = _player_to_dict(ps)
        result["house_assignment"] = {
            "address": ha.address,
            "lot_index": ha.lot_index,
            "street": ha.street,
        }
        return {"success": True, "user_id": auth_user_id, **result}
    except Exception as e:
        db.rollback()
        logger.error("come_home navigation failed: %s", e)
        raise HTTPException(status_code=500, detail=f"Home navigation failed: {str(e)[:200]}")
    finally:
        db.close()


# Legacy path-style routes. The {user_id} segment is ignored: the signed-in
# user (from the token) is always the owner.

@app.post("/api/navigation/set-position/{user_id}", tags=["navigation"], summary="Set position (legacy path)")
async def set_navigation_position(user_id: str, position: Vec3, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        return {"success": True, "user_id": auth_user_id, "ignored": True}
    return {"success": True, "user_id": auth_user_id, **_save_player(auth_user_id, NavigationBody(position=position))}


@app.post("/api/navigation/set-room/{user_id}/{room_id}", tags=["navigation"], summary="Set current room (legacy path)")
async def set_current_room(user_id: str, room_id: str, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        return {"success": True, "user_id": auth_user_id, "ignored": True}
    return {"success": True, "user_id": auth_user_id, **_save_player(auth_user_id, NavigationBody(room_id=room_id))}


@app.get("/api/navigation/get-position/{user_id}", tags=["navigation"], summary="Get position (legacy path)")
async def get_navigation_position(user_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return {"success": True, "user_id": auth_user_id, **_load_player(auth_user_id)}


# ── Social: profiles, friends, blocks, notifications, home visits ─────────────

def _norm_username(value: str) -> str:
    return (value or "").strip().lower()


def _profile_row(db: Any, user_id: str) -> Any:
    row = db.query(database.UserProfile).filter_by(user_id=user_id).first()
    if row is None:
        row = database.UserProfile(user_id=user_id)
        db.add(row)
        db.flush()
    return row


def _account_public(db: Any, user_id: str) -> Dict[str, Any] | None:
    acc = db.query(database.Account).filter_by(id=user_id, is_active=True).first()
    if not acc:
        return None
    prof = db.query(database.UserProfile).filter_by(user_id=user_id).first()
    avatar = db.query(database.AvatarProfiles).filter_by(user_id=user_id).first()
    friends_count = db.query(database.Friendship).filter(
        (database.Friendship.user_a_id == user_id) | (database.Friendship.user_b_id == user_id)
    ).count()
    # The email is private: never let it surface as a public handle or display name,
    # even for legacy rows that stored it in ``username``.
    email = (acc.email or "").strip().lower()
    raw_username = (acc.username or "").strip()
    public_username = "" if (not raw_username or "@" in raw_username or raw_username.lower() == email) else raw_username
    display_name = (
        (prof.display_name if prof and prof.display_name else "")
        or (acc.full_name or "")
        or public_username
        or f"Resident {str(acc.id)[:6]}"
    )
    online_visible = bool(prof.is_online_visible) if prof else True
    try:
        is_online = bool(presence.get_presence_hub().is_online(user_id)) if online_visible else False
    except Exception as e:
        logger.warning("Failed to check presence online status for user %s: %s", user_id, e)
        is_online = False
    return {
        "user_id": acc.id,
        "username": public_username,
        "display_name": display_name,
        "email": None,  # never expose email publicly
        "bio": (prof.bio if prof else "") or "",
        "status": (prof.status if prof else "") or "",
        "profile_photo_url": (prof.profile_photo_url if prof else None),
        "interests": list((prof.interests if prof and prof.interests else []) or []),
        "friends_count": int(friends_count),
        "home_visit_policy": (prof.home_visit_policy if prof else "friends") or "friends",
        "show_in_discovery": bool(prof.show_in_discovery) if prof else True,
        "allow_friend_requests": bool(prof.allow_friend_requests) if prof else True,
        "is_online_visible": online_visible,
        "is_online": is_online,
        "is_admin": _is_admin_user(acc.id),
        "avatar": {
            "avatar_type": (avatar.avatar_type if avatar else "human"),
            "primary_color": (avatar.primary_color if avatar else "#6c5ce7"),
            "secondary_color": (avatar.secondary_color if avatar else "#a29bfe"),
            "generation_status": (avatar.generation_status if avatar else "none"),
        } if avatar else {"avatar_type": "human", "primary_color": "#6c5ce7", "secondary_color": "#a29bfe", "generation_status": "none"},
    }


def _is_blocked(db: Any, a: str, b: str) -> bool:
    return db.query(database.UserBlock).filter(
        ((database.UserBlock.blocker_id == a) & (database.UserBlock.blocked_id == b)) |
        ((database.UserBlock.blocker_id == b) & (database.UserBlock.blocked_id == a))
    ).first() is not None


def _is_muted(db: Any, muter_id: str, muted_id: str, scope: str = "all") -> bool:
    q = db.query(database.UserMute).filter_by(muter_id=muter_id, muted_id=muted_id)
    if scope != "all":
        q = q.filter(database.UserMute.scope.in_([scope, "all"]))
    return q.first() is not None


def _are_friends(db: Any, a: str, b: str) -> bool:
    ua, ub = (a, b) if a < b else (b, a)
    return db.query(database.Friendship).filter_by(user_a_id=ua, user_b_id=ub).first() is not None


def _create_notification(db: Any, user_id: str, kind: str, title: str, body: str = "", payload: Dict[str, Any] | None = None) -> None:
    db.add(database.Notification(user_id=user_id, kind=kind, title=title, body=body or "", payload=payload or {}))


def _home_visit_allowed(db: Any, host_user_id: str, visitor_user_id: str, *, has_accepted_invite: bool = False) -> bool:
    if host_user_id == visitor_user_id:
        return True
    prof = db.query(database.UserProfile).filter_by(user_id=host_user_id).first()
    policy = (prof.home_visit_policy if prof else "friends") or "friends"
    if policy == "private":
        return False
    if policy == "public":
        return True
    if policy == "invite":
        return has_accepted_invite
    # friends
    return _are_friends(db, host_user_id, visitor_user_id)

class VisitContext:
    __slots__ = ("host_user_id", "visitor_user_id", "session_id", "role")
    def __init__(self, host_user_id: str, visitor_user_id: str, session_id: str = "", role: str = "visitor"):
        self.host_user_id = host_user_id
        self.visitor_user_id = visitor_user_id
        self.session_id = session_id
        self.role = role or "visitor"

    @property
    def can_edit(self) -> bool:
        """Collaborators may modify the host's home (furniture); plain visitors may not."""
        return self.role == "collaborator"

    @property
    def can_moderate(self) -> bool:
        """Moderators may end other visitors' sessions in the host's home."""
        return self.role == "moderator"


def _active_home_visit_session(db: Any, host_user_id: str, visitor_user_id: str):
    row = db.query(database.HomeVisitSession).filter(
        database.HomeVisitSession.host_user_id == host_user_id,
        database.HomeVisitSession.visitor_user_id == visitor_user_id,
        database.HomeVisitSession.status == "active",
    ).order_by(database.HomeVisitSession.id.desc()).first()
    if row is not None and getattr(row, "expires_at", None) is not None:
        expires_at = row.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at < datetime.now(timezone.utc):
            row.status = "expired"
            db.flush()
            return None
    return row


def get_visit_context(request: Request, auth_user_id: str, db: Any = None) -> VisitContext | None:
    """Validate X-Visit-Host-Id against an active session / permitted policy.

    Returns a VisitContext only when the authenticated user is allowed to view the
    host home. Mutations must still reject any non-None context. This is checked on
    every request so revocation takes effect immediately.
    """
    host = (request.headers.get("X-Visit-Host-Id") or "").strip()
    if not host or host == auth_user_id:
        return None
    owns = db is None
    if owns:
        db = database.get_db_session()
    try:
        if _is_blocked(db, auth_user_id, host) or _is_blocked(db, host, auth_user_id):
            raise HTTPException(status_code=403, detail="Access denied")
        sess = _active_home_visit_session(db, host, auth_user_id)
        if sess is not None:
            return VisitContext(
                host_user_id=host, visitor_user_id=auth_user_id, session_id=sess.session_id,
                role=str(getattr(sess, "role", "") or "visitor"),
            )
        prof = db.query(database.UserProfile).filter_by(user_id=host).first()
        policy = (prof.home_visit_policy if prof else "friends") or "friends"
        # Invite-accepted is not enough; invite policy requires an active session.
        if policy == "invite":
            raise HTTPException(status_code=403, detail="An active home visit session is required")
        if _home_visit_allowed(db, host, auth_user_id, has_accepted_invite=False):
            return VisitContext(host_user_id=host, visitor_user_id=auth_user_id, session_id="")
        raise HTTPException(status_code=403, detail="You do not have permission to visit this home")
    finally:
        if owns:
            db.close()


def _require_visit_context(request: Request, auth_user_id: str) -> str | None:
    ctx = get_visit_context(request, auth_user_id)
    return ctx.host_user_id if ctx else None


def _resolve_home_owner(request: Request, auth_user_id: str) -> tuple[str, VisitContext | None]:
    ctx = get_visit_context(request, auth_user_id)
    if ctx is None:
        return auth_user_id, None
    return ctx.host_user_id, ctx



# ── Room interactions (persisted per user) ────────────────────────────────────

def _world_row(db: Any, user_id: str) -> Any:
    row = db.query(database.WorldStates).filter_by(user_id=user_id).first()
    if row is None:
        row = database.WorldStates(user_id=user_id, visited_rooms=[], weather="clear")
        db.add(row)
    return row


def _bool_map(value: Any) -> Dict[str, bool]:
    if not isinstance(value, dict):
        return {}
    return {
        str(key): bool(item) for key, item in value.items()
        if isinstance(key, str) and len(key) <= 120 and isinstance(item, bool)
    }


def _npc_destinations(value: Any) -> Dict[str, str]:
    """Normalise the persisted npc_id -> venue posting map."""
    if not isinstance(value, dict):
        return {}
    clean: Dict[str, str] = {}
    for npc_id, destination_id in value.items():
        key = str(npc_id).strip()
        venue = str(destination_id).strip()
        if not key or not venue or len(key) > 80 or len(venue) > 80:
            continue
        clean[key] = venue
        if len(clean) >= 40:
            break
    return clean


def _venue_npc_state(value: Any) -> Dict[str, Any]:
    """Normalise per-user venue NPC snapshots: destination:npc -> agent state."""
    if not isinstance(value, dict):
        return {}
    clean: Dict[str, Any] = {}

    def _num(raw: Any) -> float | None:
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            return None
        out = float(raw)
        return round(out, 3) if math.isfinite(out) and abs(out) <= 10_000 else None

    for key, entry in value.items():
        key_text = str(key).strip()
        if not key_text or len(key_text) > 120 or not isinstance(entry, dict):
            continue
        x_val, z_val = _num(entry.get("x")), _num(entry.get("z"))
        if x_val is None or z_val is None:
            continue
        target_raw = entry.get("target")
        target = None
        if isinstance(target_raw, (list, tuple)) and len(target_raw) == 2:
            tx, tz = _num(target_raw[0]), _num(target_raw[1])
            if tx is not None and tz is not None:
                target = [tx, tz]
        memories_raw = entry.get("memories") if isinstance(entry.get("memories"), list) else []
        memories = [str(m)[:160] for m in memories_raw[:6]]
        clean[key_text] = {
            "x": x_val, "z": z_val, "target": target,
            "greeted": bool(entry.get("greeted")), "memories": memories,
        }
        if len(clean) >= 200:
            break
    return clean


def _vehicle_state_payload(value: Any) -> Dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    raw_pos = value.get("position")
    if not isinstance(raw_pos, (list, tuple)) or len(raw_pos) != 3:
        return None
    try:
        pos = [round(float(raw_pos[0]), 4), round(float(raw_pos[1]), 4), round(float(raw_pos[2]), 4)]
        yaw = round(float(value.get("yaw", 0.0)), 6)
        speed = round(float(value.get("speed", 0.0)), 4)
    except (TypeError, ValueError):
        return None
    if any(not math.isfinite(n) or abs(n) > 5000 for n in [*pos, yaw, speed]):
        return None
    # The personal cruiser is user-owned; clamp to a safe world envelope and recover to dock when invalid.
    if abs(pos[0]) > 500 or abs(pos[2]) > 500:
        pos = [0.0, 0.0, 0.0]
        yaw = 0.0
        speed = 0.0
    vehicle_id = "personal-cruiser"
    parked = bool(value.get("parked", True))
    return {
        "vehicle_id": vehicle_id,
        "position": pos,
        "yaw": max(-math.pi * 4, min(math.pi * 4, yaw)),
        "speed": 0.0 if parked else max(-30.0, min(30.0, speed)),
        "parked": parked,
        "owner_scope": "user",
    }


def _mutate_world_map(user_id: str, field: str, key: str, action: str) -> Dict[str, Any]:
    if action not in ("open", "close", "toggle", "inspect"):
        raise HTTPException(status_code=422, detail="action must be open, close, toggle or inspect")
    db = database.get_db_session()
    try:
        row = _world_row(db, user_id)
        states = _bool_map(getattr(row, field, None))
        if action != "inspect":
            current = states.get(key, True)
            states[key] = not current if action == "toggle" else action == "open"
            setattr(row, field, states)
            db.commit()
        return {
            "success": True,
            "room_id": key,
            "field": field,
            "open": states.get(key, True),
            "states": states,
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to update room state: {str(e)[:100]}")
    finally:
        db.close()


@app.post("/api/room/interact/{room_id}/{action}", tags=["room"], summary="Open, close or inspect a room's door")
def room_interact(room_id: str, action: str, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot modify a visited home")
    return _mutate_world_map(auth_user_id, "door_states", room_id, action)


@app.post("/api/room/door/open/{from_room}/{to_room}", tags=["room"], summary="Open the door between two rooms")
def open_door(from_room: str, to_room: str, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot modify a visited home")
    return _mutate_world_map(auth_user_id, "door_states", f"{from_room}:{to_room}", "open")


@app.post("/api/room/window/toggle/{room_id}", tags=["room"], summary="Toggle a room's window")
def toggle_window(room_id: str, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot modify a visited home")
    return _mutate_world_map(auth_user_id, "window_states", room_id, "toggle")


# ── Social: profiles, friends, blocks, notifications, home visits ─────────────

@app.get("/api/social/profile/me", tags=["social"], summary="Get my social profile")
@app.get("/api/social/me/profile", tags=["social"], summary="Get my social profile (legacy)")
def social_my_profile(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        prof = _profile_row(db, auth_user_id)
        acc = db.query(database.Account).filter_by(id=auth_user_id).first()
        payload = _account_public(db, auth_user_id) or {"user_id": auth_user_id}
        payload["username"] = (acc.username if acc else "") or ""
        payload["email"] = (acc.email if acc else None)
        payload["profile"] = {
            "display_name": prof.display_name,
            "bio": prof.bio,
            "status": prof.status,
            "profile_photo_url": prof.profile_photo_url,
            "is_online_visible": prof.is_online_visible,
            "allow_friend_requests": prof.allow_friend_requests,
            "allow_invites": prof.allow_invites,
            "show_in_discovery": prof.show_in_discovery,
            "home_visit_policy": prof.home_visit_policy,
            "interests": prof.interests or [],
        }
        return payload
    finally:
        db.close()


@app.put("/api/social/me/profile", tags=["social"], summary="Update my social profile")
def social_update_profile(body: ProfileUpdateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        prof = _profile_row(db, auth_user_id)
        if body.display_name is not None:
            prof.display_name = body.display_name.strip()[:80]
        if body.bio is not None:
            prof.bio = body.bio.strip()[:500]
        if body.status is not None:
            prof.status = body.status.strip()[:160]
        if body.profile_photo_url is not None:
            prof.profile_photo_url = body.profile_photo_url.strip()[:4000] or None
        if body.is_online_visible is not None:
            prof.is_online_visible = body.is_online_visible
        if body.allow_friend_requests is not None:
            prof.allow_friend_requests = body.allow_friend_requests
        if body.allow_invites is not None:
            prof.allow_invites = body.allow_invites
        if body.show_in_discovery is not None:
            prof.show_in_discovery = body.show_in_discovery
        if body.home_visit_policy is not None:
            prof.home_visit_policy = body.home_visit_policy
        if body.interests is not None:
            prof.interests = [str(i).strip()[:40] for i in body.interests if str(i).strip()][:30]
        db.commit()
        return {"success": True}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to update profile: {str(e)[:120]}")
    finally:
        db.close()


@app.get("/api/social/search", tags=["social"], summary="Search users by username or display name (compat)")
@app.get("/api/social/users/search", tags=["social"], summary="Search users by username or display name")
def social_search_users(q: str = Query(..., min_length=1, max_length=64), auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        term = q.strip().lower()
        if not term:
            return {"users": []}
        # Search by username
        accs = db.query(database.Account).filter(database.Account.is_active == True).all()
        results = []
        for acc in accs:
            if acc.id == auth_user_id:
                continue
            uname = (acc.username or "").lower()
            prof = db.query(database.UserProfile).filter_by(user_id=acc.id).first()
            dname = (prof.display_name if prof and prof.display_name else (acc.full_name or "")).lower()
            if term in uname or term in dname:
                if _is_blocked(db, auth_user_id, acc.id):
                    continue
                if prof and not prof.show_in_discovery:
                    continue
                pub = _account_public(db, acc.id)
                if pub:
                    results.append(pub)
            if len(results) >= 20:
                break
        return {"users": results}
    finally:
        db.close()


@app.get("/api/social/users/{user_id}", tags=["social"], summary="Public profile by user id")
def social_get_user(user_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        if _is_blocked(db, auth_user_id, user_id):
            raise HTTPException(status_code=404, detail="User not found")
        pub = _account_public(db, user_id)
        if not pub:
            raise HTTPException(status_code=404, detail="User not found")
        pub["is_friend"] = _are_friends(db, auth_user_id, user_id)
        # friendship status
        fr = db.query(database.FriendRequest).filter(
            ((database.FriendRequest.sender_id == auth_user_id) & (database.FriendRequest.receiver_id == user_id)) |
            ((database.FriendRequest.sender_id == user_id) & (database.FriendRequest.receiver_id == auth_user_id))
        ).order_by(database.FriendRequest.id.desc()).first()
        pub["friend_request_status"] = fr.status if fr else None
        pub["friend_request_direction"] = ("outgoing" if fr and fr.sender_id == auth_user_id else "incoming") if fr else None
        return pub
    finally:
        db.close()


@app.get("/api/social/friends", tags=["social"], summary="List my friends")
def social_list_friends(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.Friendship).filter(
            (database.Friendship.user_a_id == auth_user_id) | (database.Friendship.user_b_id == auth_user_id)
        ).all()
        friends = []
        for r in rows:
            other = r.user_b_id if r.user_a_id == auth_user_id else r.user_a_id
            pub = _account_public(db, other)
            if pub:
                pub["friendship_id"] = r.id
                friends.append(pub)
        return {"friends": friends}
    finally:
        db.close()


@app.get("/api/social/suggestions", tags=["social"], summary="Get friend suggestions for the current user")
def social_list_suggestions(limit: int = Query(default=10, ge=1, le=50), auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        # Get users who have sent friend requests but aren't yet mutual friends
        requested = db.query(database.FriendRequest).filter(
            database.FriendRequest.receiver_id == auth_user_id,
            database.FriendRequest.status == "pending"
        ).all()
        requested_senders = set(r.sender_id for r in requested)

        # Get users who received requests from auth_user but not yet accepted
        sent_requests = db.query(database.FriendRequest).filter(
            database.FriendRequest.sender_id == auth_user_id,
            database.FriendRequest.status == "pending"
        ).all()
        sent_receivers = set(r.receiver_id for r in sent_requests)

        # Get users already friends
        existing_friends = set()
        rows = db.query(database.Friendship).filter(
            (database.Friendship.user_a_id == auth_user_id) | (database.Friendship.user_b_id == auth_user_id)
        ).all()
        for r in rows:
            other = r.user_b_id if r.user_a_id == auth_user_id else r.user_a_id
            existing_friends.add(other)

        # Build suggestions: users who have mutual connection or sent request
        # Exclude already friends, self, and pending request participants
        all_users = db.query(database.Account).filter(database.Account.is_active == True).all()
        suggestions = []
        for user in all_users:
            user_id = user.id
            if user_id == auth_user_id:
                continue
            if user_id in existing_friends:
                continue
            if user_id in requested_senders or user_id in sent_receivers:
                continue
            # Check if they have mutual friends with anyone already known
            # Simple approach: just include active users not already connected
            pub = _account_public(db, user_id)
            if pub:
                suggestions.append(pub)
            if len(suggestions) >= limit:
                break

        return {"suggestions": suggestions}
    finally:
        db.close()


@app.post("/api/social/friends/request", tags=["social"], summary="Send a friend request (compat)")
@app.post("/api/social/friend-requests", tags=["social"], summary="Send a friend request")
def social_send_friend_request(body: FriendRequestCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        target_id = (body.user_id or "").strip()
        if not target_id and body.username:
            acc = db.query(database.Account).filter(database.Account.username == _norm_username(body.username)).first()
            target_id = acc.id if acc else ""
        if not target_id:
            raise HTTPException(status_code=404, detail="User not found")
        if target_id == auth_user_id:
            raise HTTPException(status_code=422, detail="Cannot friend yourself")
        if _is_blocked(db, auth_user_id, target_id):
            raise HTTPException(status_code=403, detail="Cannot send request due to block")
        target_acc = db.query(database.Account).filter_by(id=target_id, is_active=True).first()
        if not target_acc:
            raise HTTPException(status_code=404, detail="User not found")
        tprof = db.query(database.UserProfile).filter_by(user_id=target_id).first()
        if tprof and not tprof.allow_friend_requests:
            raise HTTPException(status_code=403, detail="User does not accept friend requests")
        if _are_friends(db, auth_user_id, target_id):
            raise HTTPException(status_code=409, detail="Already friends")
        # existing request?
        existing = db.query(database.FriendRequest).filter(
            ((database.FriendRequest.sender_id == auth_user_id) & (database.FriendRequest.receiver_id == target_id)) |
            ((database.FriendRequest.sender_id == target_id) & (database.FriendRequest.receiver_id == auth_user_id))
        ).order_by(database.FriendRequest.id.desc()).first()
        if existing and existing.status == "pending":
            raise HTTPException(status_code=409, detail="Friend request already pending")
        fr = database.FriendRequest(sender_id=auth_user_id, receiver_id=target_id, status="pending", message=(body.message or "")[:240])
        db.add(fr)
        db.flush()
        _create_notification(db, target_id, "friend_request", "New friend request", body.message or "", {"request_id": fr.id, "sender_id": auth_user_id})
        db.commit()
        return {"success": True, "request_id": fr.id, "status": "pending"}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to send request: {str(e)[:120]}")
    finally:
        db.close()


@app.get("/api/social/friend-requests", tags=["social"], summary="List friend requests (incoming/outgoing)")
def social_list_friend_requests(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        incoming = db.query(database.FriendRequest).filter_by(receiver_id=auth_user_id, status="pending").order_by(database.FriendRequest.id.desc()).all()
        outgoing = db.query(database.FriendRequest).filter_by(sender_id=auth_user_id, status="pending").order_by(database.FriendRequest.id.desc()).all()
        def pack(fr):
            other_id = fr.sender_id if fr.receiver_id == auth_user_id else fr.receiver_id
            pub = _account_public(db, other_id) or {"user_id": other_id, "username": "", "display_name": other_id}
            return {"id": fr.id, "sender_id": fr.sender_id, "receiver_id": fr.receiver_id, "message": fr.message, "created_at": fr.created_at.isoformat() if fr.created_at else None, "user": pub}
        return {"incoming": [pack(fr) for fr in incoming], "outgoing": [pack(fr) for fr in outgoing]}
    finally:
        db.close()


@app.post("/api/social/friends/request/{request_id}/accept", tags=["social"], summary="Accept a friend request (compat)")
def social_accept_friend_request_path(request_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return social_accept_friend_request(FriendRequestActionBody(request_id=request_id), auth_user_id)

@app.post("/api/social/friend-requests/accept", tags=["social"], summary="Accept a friend request")
def social_accept_friend_request(body: FriendRequestActionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        fr = db.query(database.FriendRequest).filter_by(id=body.request_id, receiver_id=auth_user_id, status="pending").first()
        if not fr:
            raise HTTPException(status_code=404, detail="Friend request not found")
        if _is_blocked(db, auth_user_id, fr.sender_id):
            raise HTTPException(status_code=403, detail="Blocked")
        fr.status = "accepted"
        ua, ub = (fr.sender_id, fr.receiver_id) if fr.sender_id < fr.receiver_id else (fr.receiver_id, fr.sender_id)
        exists = db.query(database.Friendship).filter_by(user_a_id=ua, user_b_id=ub).first()
        if not exists:
            db.add(database.Friendship(user_a_id=ua, user_b_id=ub))
        _create_notification(db, fr.sender_id, "friend_request_accepted", "Friend request accepted", "", {"user_id": auth_user_id})
        db.commit()
        return {"success": True}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to accept: {str(e)[:120]}")
    finally:
        db.close()


@app.post("/api/social/friends/request/{request_id}/decline", tags=["social"], summary="Decline a friend request (compat)")
def social_decline_friend_request_path(request_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return social_decline_friend_request(FriendRequestActionBody(request_id=request_id), auth_user_id)

@app.post("/api/social/friend-requests/decline", tags=["social"], summary="Decline a friend request")
def social_decline_friend_request(body: FriendRequestActionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        fr = db.query(database.FriendRequest).filter_by(id=body.request_id, receiver_id=auth_user_id, status="pending").first()
        if not fr:
            raise HTTPException(status_code=404, detail="Friend request not found")
        fr.status = "declined"
        db.commit()
        return {"success": True}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@app.post("/api/social/friends/request/{request_id}/cancel", tags=["social"], summary="Cancel an outgoing friend request (compat)")
def social_cancel_friend_request_path(request_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return social_cancel_friend_request(FriendRequestActionBody(request_id=request_id), auth_user_id)

@app.post("/api/social/friend-requests/cancel", tags=["social"], summary="Cancel an outgoing friend request")
def social_cancel_friend_request(body: FriendRequestActionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        fr = db.query(database.FriendRequest).filter_by(id=body.request_id, sender_id=auth_user_id, status="pending").first()
        if not fr:
            raise HTTPException(status_code=404, detail="Friend request not found")
        fr.status = "cancelled"
        db.commit()
        return {"success": True}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@app.delete("/api/social/friends/{user_id}", tags=["social"], summary="Remove a friend")
def social_remove_friend(user_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        ua, ub = (auth_user_id, user_id) if auth_user_id < user_id else (user_id, auth_user_id)
        frd = db.query(database.Friendship).filter_by(user_a_id=ua, user_b_id=ub).first()
        if not frd:
            raise HTTPException(status_code=404, detail="Friendship not found")
        db.delete(frd)
        db.commit()
        return {"success": True}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@app.post("/api/social/block", tags=["social"], summary="Block a user")
def social_block_user(body: BlockUserBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if body.user_id == auth_user_id:
        raise HTTPException(status_code=422, detail="Cannot block yourself")
    db = database.get_db_session()
    try:
        exists = db.query(database.UserBlock).filter_by(blocker_id=auth_user_id, blocked_id=body.user_id).first()
        if not exists:
            db.add(database.UserBlock(blocker_id=auth_user_id, blocked_id=body.user_id))
        # remove friendship if any
        ua, ub = (auth_user_id, body.user_id) if auth_user_id < body.user_id else (body.user_id, auth_user_id)
        frd = db.query(database.Friendship).filter_by(user_a_id=ua, user_b_id=ub).first()
        if frd:
            db.delete(frd)
        db.commit()
        return {"success": True}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to block: {str(e)[:120]}")
    finally:
        db.close()


@app.post("/api/social/unblock", tags=["social"], summary="Unblock a user")
def social_unblock_user(body: BlockUserBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = db.query(database.UserBlock).filter_by(blocker_id=auth_user_id, blocked_id=body.user_id).first()
        if row:
            db.delete(row)
            db.commit()
        return {"success": True}
    finally:
        db.close()


@app.get("/api/social/blocks", tags=["social"], summary="List blocked users")
def social_list_blocks(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.UserBlock).filter_by(blocker_id=auth_user_id).all()
        users = []
        for r in rows:
            pub = _account_public(db, r.blocked_id)
            if pub:
                users.append(pub)
        return {"blocked": users}
    finally:
        db.close()


@app.post("/api/social/mute", tags=["social"], summary="Mute a user")
def social_mute_user(body: MuteUserBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if body.user_id == auth_user_id:
        raise HTTPException(status_code=422, detail="Cannot mute yourself")
    db = database.get_db_session()
    try:
        exists = db.query(database.UserMute).filter_by(muter_id=auth_user_id, muted_id=body.user_id, scope=body.scope).first()
        if not exists:
            db.add(database.UserMute(muter_id=auth_user_id, muted_id=body.user_id, scope=body.scope))
            db.commit()
        return {"success": True}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to mute: {str(e)[:120]}")
    finally:
        db.close()


@app.post("/api/social/unmute", tags=["social"], summary="Unmute a user")
def social_unmute_user(body: MuteUserBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = db.query(database.UserMute).filter_by(muter_id=auth_user_id, muted_id=body.user_id, scope=body.scope).first()
        if row:
            db.delete(row)
            db.commit()
        return {"success": True}
    finally:
        db.close()


@app.get("/api/social/mutes", tags=["social"], summary="List muted users")
def social_list_mutes(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.UserMute).filter_by(muter_id=auth_user_id).all()
        out = []
        for r in rows:
            pub = _account_public(db, r.muted_id) or {"user_id": r.muted_id}
            pub["scope"] = r.scope
            out.append(pub)
        return {"muted": out}
    finally:
        db.close()


@app.post("/api/social/report", tags=["social"], summary="Report a user for moderation review")
@limiter.limit("5/minute")
def social_report_user(
    request: Request, body: ReportUserBody, auth_user_id: str = Depends(get_current_user)
) -> Dict[str, Any]:
    if body.target_user_id == auth_user_id:
        raise HTTPException(status_code=422, detail="Cannot report yourself")
    db = database.get_db_session()
    try:
        target = db.query(database.Account).filter_by(id=body.target_user_id, is_active=True).first()
        if not target:
            raise HTTPException(status_code=404, detail="User not found")
        report = database.UserReport(
            report_id=uuid.uuid4().hex,
            reporter_id=auth_user_id,
            target_user_id=body.target_user_id,
            category=body.category,
            reason=(body.reason or "").strip()[:1000],
            context=dict(body.context or {}),
            status="open",
        )
        db.add(report)
        db.commit()
        return {"success": True, "report_id": report.report_id, "status": report.status}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to submit report: {str(e)[:120]}")
    finally:
        db.close()


@app.get("/api/moderation/reports", tags=["moderation"], summary="List moderation reports (admin)")
def moderation_list_reports(status: str | None = Query(default=None), limit: int = Query(default=50, ge=1, le=200), auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    _require_admin(auth_user_id)
    db = database.get_db_session()
    try:
        q = db.query(database.UserReport)
        if status:
            q = q.filter_by(status=status)
        rows = q.order_by(database.UserReport.id.desc()).limit(limit).all()
        return {"reports": [{
            "report_id": r.report_id,
            "reporter": _account_public(db, r.reporter_id) or {"user_id": r.reporter_id},
            "target": _account_public(db, r.target_user_id) or {"user_id": r.target_user_id},
            "category": r.category,
            "reason": r.reason,
            "context": r.context or {},
            "status": r.status,
            "resolution_note": r.resolution_note,
            "resolved_by": r.resolved_by,
            "resolved_at": r.resolved_at.isoformat() if r.resolved_at else None,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        } for r in rows]}
    finally:
        db.close()


@app.post("/api/moderation/reports/{report_id}/resolve", tags=["moderation"], summary="Resolve a moderation report (admin)")
def moderation_resolve_report(report_id: str, body: ReportResolveBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    _require_admin(auth_user_id)
    db = database.get_db_session()
    try:
        row = db.query(database.UserReport).filter_by(report_id=report_id).first()
        if not row:
            raise HTTPException(status_code=404, detail="Report not found")
        row.status = body.status
        row.resolution_note = (body.resolution_note or "")[:1000]
        row.resolved_by = auth_user_id
        row.resolved_at = datetime.now(timezone.utc) if body.status in ("resolved", "dismissed") else None
        db.commit()
        return {"success": True, "report_id": row.report_id, "status": row.status}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@app.get("/api/social/notifications", tags=["social"], summary="List notifications")
def social_list_notifications(unread_only: bool = False, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        q = db.query(database.Notification).filter_by(user_id=auth_user_id)
        if unread_only:
            q = q.filter(database.Notification.read_at == None)  # noqa: E711
        rows = q.order_by(database.Notification.id.desc()).limit(100).all()
        return {"notifications": [{
            "id": r.id, "kind": r.kind, "title": r.title, "body": r.body, "payload": r.payload or {},
            "read_at": r.read_at.isoformat() if r.read_at else None, "created_at": r.created_at.isoformat() if r.created_at else None
        } for r in rows]}
    finally:
        db.close()


@app.post("/api/social/notifications/{nid}/read", tags=["social"], summary="Mark notification read")
def social_mark_notification_read(nid: int, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = db.query(database.Notification).filter_by(id=nid, user_id=auth_user_id).first()
        if not row:
            raise HTTPException(status_code=404, detail="Notification not found")
        if not row.read_at:
            row.read_at = datetime.now(timezone.utc)
            db.commit()
        return {"success": True}
    finally:
        db.close()


# ── Home visit invites/sessions ───────────────────────────────────────────

@app.post("/api/social/home-invites", tags=["social"], summary="Invite a friend to my home")
def social_create_home_invite(body: InviteCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        if body.invitee_user_id == auth_user_id:
            raise HTTPException(status_code=422, detail="Cannot invite yourself")
        if _is_blocked(db, auth_user_id, body.invitee_user_id):
            raise HTTPException(status_code=403, detail="Blocked")
        if not _are_friends(db, auth_user_id, body.invitee_user_id):
            raise HTTPException(status_code=403, detail="Only friends can be invited (or adjust home policy)")
        invitee_acc = db.query(database.Account).filter_by(id=body.invitee_user_id, is_active=True).first()
        if not invitee_acc:
            raise HTTPException(status_code=404, detail="User not found")
        prof = _profile_row(db, auth_user_id)
        if not prof.allow_invites:
            raise HTTPException(status_code=403, detail="Invites are disabled for your account")
        expires = datetime.now(timezone.utc) + timedelta(minutes=body.expires_in_minutes)
        inv = database.HomeVisitInvite(
            invite_id=uuid.uuid4().hex,
            host_user_id=auth_user_id,
            invitee_user_id=body.invitee_user_id,
            status="pending",
            role=body.role or "visitor",
            expires_at=expires,
        )
        db.add(inv)
        db.flush()
        _create_notification(db, body.invitee_user_id, "home_invite", "Home visit invite", "A friend invited you to visit their home.", {"invite_id": inv.invite_id, "host_user_id": auth_user_id})
        db.commit()
        _advance_story_for_activity(auth_user_id, "social", text="friend-invite")
        return {"success": True, "invite_id": inv.invite_id, "expires_at": expires.isoformat(), "role": inv.role}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to create invite: {str(e)[:120]}")
    finally:
        db.close()


@app.get("/api/social/home-invites", tags=["social"], summary="List home invites (incoming/outgoing)")
def social_list_home_invites(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        incoming = db.query(database.HomeVisitInvite).filter_by(invitee_user_id=auth_user_id).order_by(database.HomeVisitInvite.id.desc()).limit(50).all()
        outgoing = db.query(database.HomeVisitInvite).filter_by(host_user_id=auth_user_id).order_by(database.HomeVisitInvite.id.desc()).limit(50).all()
        def pack(inv):
            other_id = inv.host_user_id if inv.invitee_user_id == auth_user_id else inv.invitee_user_id
            pub = _account_public(db, other_id) or {"user_id": other_id, "username": "", "display_name": other_id}
            return {
                "invite_id": inv.invite_id, "host_user_id": inv.host_user_id, "invitee_user_id": inv.invitee_user_id,
                "status": inv.status, "role": getattr(inv, "role", None) or "visitor",
                "expires_at": inv.expires_at.isoformat() if inv.expires_at else None,
                "created_at": inv.created_at.isoformat() if inv.created_at else None, "user": pub,
            }
        return {"incoming": [pack(i) for i in incoming], "outgoing": [pack(i) for i in outgoing]}
    finally:
        db.close()


@app.post("/api/social/home-invites/accept", tags=["social"], summary="Accept a home visit invite and start a session")
def social_accept_home_invite(body: InviteActionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        inv = db.query(database.HomeVisitInvite).filter_by(invite_id=body.invite_id, invitee_user_id=auth_user_id, status="pending").first()
        if not inv:
            raise HTTPException(status_code=404, detail="Invite not found")
        now = datetime.now(timezone.utc)
        expires_at = inv.expires_at
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at is not None and expires_at < now:
            inv.status = "expired"
            db.commit()
            raise HTTPException(status_code=410, detail="Invite expired")
        if _is_blocked(db, auth_user_id, inv.host_user_id):
            raise HTTPException(status_code=403, detail="Blocked")
        inv.status = "accepted"
        session_expires_at = now + timedelta(hours=4)
        session = database.HomeVisitSession(
            session_id=uuid.uuid4().hex,
            invite_id=inv.invite_id,
            host_user_id=inv.host_user_id,
            visitor_user_id=auth_user_id,
            status="active",
            role=str(getattr(inv, "role", "") or "visitor"),
            expires_at=session_expires_at,
        )
        db.add(session)
        _create_notification(db, inv.host_user_id, "home_invite_accepted", "Home invite accepted", "", {"invite_id": inv.invite_id, "visitor_id": auth_user_id, "session_id": session.session_id})
        db.commit()
        return {
            "success": True, "session_id": session.session_id, "host_user_id": inv.host_user_id,
            "role": session.role, "expires_at": session_expires_at.isoformat(),
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to accept invite: {str(e)[:120]}")
    finally:
        db.close()


@app.post("/api/social/home-invites/decline", tags=["social"], summary="Decline a home visit invite")
def social_decline_home_invite(body: InviteActionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        inv = db.query(database.HomeVisitInvite).filter_by(invite_id=body.invite_id, invitee_user_id=auth_user_id, status="pending").first()
        if not inv:
            raise HTTPException(status_code=404, detail="Invite not found")
        inv.status = "declined"
        _create_notification(db, inv.host_user_id, "home_invite_declined", "Home invite declined", "", {"invite_id": inv.invite_id})
        db.commit()
        return {"success": True}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@app.post("/api/social/home-invites/cancel", tags=["social"], summary="Cancel an outgoing home invite")
def social_cancel_home_invite(body: InviteActionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        inv = db.query(database.HomeVisitInvite).filter_by(invite_id=body.invite_id, host_user_id=auth_user_id, status="pending").first()
        if not inv:
            raise HTTPException(status_code=404, detail="Invite not found")
        inv.status = "cancelled"
        db.commit()
        return {"success": True}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@app.get("/api/social/home-visits/active", tags=["social"], summary="List active home visit sessions involving me")
def social_active_home_visits(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.HomeVisitSession).filter(
            database.HomeVisitSession.status == "active",
            (database.HomeVisitSession.host_user_id == auth_user_id) | (database.HomeVisitSession.visitor_user_id == auth_user_id),
        ).order_by(database.HomeVisitSession.id.desc()).limit(50).all()
        out = []
        for r in rows:
            other_id = r.visitor_user_id if r.host_user_id == auth_user_id else r.host_user_id
            out.append({
                "session_id": r.session_id, "invite_id": r.invite_id,
                "host_user_id": r.host_user_id, "visitor_user_id": r.visitor_user_id,
                "status": r.status, "role": getattr(r, "role", None) or "visitor",
                "expires_at": r.expires_at.isoformat() if getattr(r, "expires_at", None) else None,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "other_user": _account_public(db, other_id) or {"user_id": other_id, "username": "", "display_name": other_id},
            })
        return {"sessions": out}
    finally:
        db.close()


@app.post("/api/social/home-visits/revoke", tags=["social"], summary="Revoke/end a home visit session (host or visitor)")
async def social_revoke_home_visit(body: HomeVisitRevokeBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        sess = db.query(database.HomeVisitSession).filter_by(session_id=body.session_id).first()
        if not sess or sess.status != "active":
            raise HTTPException(status_code=404, detail="Active session not found")
        if sess.host_user_id != auth_user_id and sess.visitor_user_id != auth_user_id:
            # A moderator for this host may end another visitor's session.
            mod = _active_home_visit_session(db, sess.host_user_id, auth_user_id)
            if mod is None or str(getattr(mod, "role", "") or "") != "moderator":
                raise HTTPException(status_code=403, detail="Not allowed")
        sess.status = "revoked"
        sess.ended_at = datetime.now(timezone.utc)
        visitor_id = sess.visitor_user_id
        host_id = sess.host_user_id
        if sess.host_user_id == auth_user_id:
            _create_notification(db, sess.visitor_user_id, "home_visit_revoked", "Home visit ended", "The host ended the visit.", {"session_id": sess.session_id})
        else:
            _create_notification(db, sess.host_user_id, "home_visit_ended", "Visitor left", "The visitor ended the visit.", {"session_id": sess.session_id})
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()
    # Proactively close the visitor's home-presence socket so revocation is immediate.
    try:
        hub = presence.get_presence_hub()
        await hub.close_user(visitor_id, code=1008, scope=f'home:{host_id}')
        await hub.publish_event(
            "force_close", f"home:{host_id}",
            {"type": "force_close", "user_id": visitor_id},
        )
    except Exception as e:
        logger.debug("Error during home visit session close: %s", e)
    return {"success": True}


@app.post("/api/social/home-visits/revoke-all", tags=["social"], summary="End every active visit to a home (host or moderator)")
async def social_revoke_all_home_visits(body: HomeVisitRevokeAllBody | None = None, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    visitor_ids: list[str] = []
    revoked = 0
    try:
        # Host defaults to the caller; body.host_user_id names the home for a
        # moderator caller (validated against their moderator session below).
        requested_host = (body.host_user_id or "").strip() if body else ""
        if requested_host and requested_host != auth_user_id:
            mod = _active_home_visit_session(db, requested_host, auth_user_id)
            if mod is None or str(getattr(mod, "role", "") or "") != "moderator":
                raise HTTPException(status_code=403, detail="Only the host or a home moderator can end visits")
            target_host = requested_host
        else:
            target_host = auth_user_id
        sessions = db.query(database.HomeVisitSession).filter_by(host_user_id=target_host, status="active").all()
        now = datetime.now(timezone.utc)
        for sess in sessions:
            if sess.visitor_user_id == auth_user_id:
                continue
            sess.status = "revoked"
            sess.ended_at = now
            visitor_ids.append(sess.visitor_user_id)
            _create_notification(db, sess.visitor_user_id, "home_visit_revoked", "Home visit ended", "The host ended the visit.", {"session_id": sess.session_id})
            revoked += 1
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()
    try:
        hub = presence.get_presence_hub()
        for visitor_id in visitor_ids:
            await hub.close_user(visitor_id, code=1008, scope=f'home:{target_host}')
            await hub.publish_event("force_close", f"home:{target_host}", {"type": "force_close", "user_id": visitor_id})
    except Exception:
        pass
    return {"success": True, "revoked": revoked, "host_user_id": target_host}


@app.get("/api/social/home-access/{host_user_id}", tags=["social"], summary="Check if I can access a host's home")
def social_home_access(host_user_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        if _is_blocked(db, auth_user_id, host_user_id):
            return {"allowed": False, "reason": "blocked"}
        has_active = _active_home_visit_session(db, host_user_id, auth_user_id) is not None
        prof = db.query(database.UserProfile).filter_by(user_id=host_user_id).first()
        policy = (prof.home_visit_policy if prof else "friends") or "friends"
        # Accepted invite is not enough when policy is invite-only.
        allowed = host_user_id == auth_user_id or (has_active if policy == "invite" else _home_visit_allowed(db, host_user_id, auth_user_id, has_accepted_invite=has_active))
        return {"allowed": allowed, "policy": policy, "has_active_session": has_active}
    finally:
        db.close()


@app.get("/api/social/activities/recent", tags=["social"], summary="Recent completed shared activities")
def social_recent_shared_activities(limit: int = Query(default=10, ge=1, le=50), auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.ActivityEvents).filter(
            database.ActivityEvents.user_id == auth_user_id,
            database.ActivityEvents.kind == "shared_activity_completed",
        ).order_by(database.ActivityEvents.id.desc()).limit(limit).all()
        activities = []
        for row in rows:
            detail = row.detail if isinstance(row.detail, dict) else {}
            activities.append({
                "event_id": row.event_id,
                "activity_id": detail.get("activity_id"),
                "kind": detail.get("kind"),
                "participants": detail.get("participants") if isinstance(detail.get("participants"), list) else [],
                "completed_at": row.created_at.isoformat() if row.created_at else None,
            })
        return {"activities": activities}
    finally:
        db.close()


# ── Economy: gifting, trading, earn paths, admin adjustments ─────────────

@app.post("/api/economy/gift", tags=["economy"], summary="Gift credits or an owned mall item to a friend")
def economy_gift(body: GiftSendBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        receiver = db.query(database.Account).filter_by(id=body.receiver_user_id, is_active=True).first()
        if not receiver:
            raise HTTPException(status_code=404, detail="Recipient not found")
        if _is_blocked(db, auth_user_id, body.receiver_user_id):
            raise HTTPException(status_code=403, detail="Cannot gift due to block")
        if not _are_friends(db, auth_user_id, body.receiver_user_id):
            raise HTTPException(status_code=403, detail="Gifts are limited to friends")
        # A client-supplied idempotency key makes the whole gift replay-safe:
        # the gift id derives from it, so a retry returns the same receipt
        # instead of a second transfer/notification.
        if body.idempotency_key:
            gift_id = hashlib.sha256(f"{auth_user_id}:{body.idempotency_key}".encode()).hexdigest()
        else:
            gift_id = uuid.uuid4().hex
        idem = body.idempotency_key or f"gift:{gift_id}"
        if body.kind == "credits":
            if body.amount < 1:
                raise HTTPException(status_code=422, detail="Credit gift amount must be >= 1")
            transfer = mall.transfer_credits(db, sender_id=auth_user_id, receiver_id=body.receiver_user_id, amount=body.amount, kind="gift_sent", description=f"Gift to {body.receiver_user_id}", idempotency_key=idem, details={"gift_kind":"credits"})
            db2 = database.get_db_session()
            try:
                if db2.query(database.GiftTransfer).filter_by(gift_id=gift_id).first() is None:
                    db2.add(database.GiftTransfer(gift_id=gift_id, sender_id=auth_user_id, receiver_id=body.receiver_user_id, kind="credits", amount=body.amount, note=(body.note or "")[:240], status="completed"))
                    _create_notification(db2, body.receiver_user_id, "gift_received", "You received a gift", f"{body.amount} ORV credits", {"gift_id": gift_id, "sender_id": auth_user_id, "kind": "credits", "amount": body.amount})
                    db2.commit()
            finally:
                db2.close()
            return {"success": True, "gift_id": gift_id, "kind": "credits", "amount": body.amount, **transfer}
        # item
        if not body.product_id:
            raise HTTPException(status_code=422, detail="product_id is required for item gifts")
        transfer = mall.transfer_owned_item(db, sender_id=auth_user_id, receiver_id=body.receiver_user_id, product_id=body.product_id, qty=1, inventory_transaction_id=idem)
        db2 = database.get_db_session()
        try:
            if db2.query(database.GiftTransfer).filter_by(gift_id=gift_id).first() is None:
                db2.add(database.GiftTransfer(gift_id=gift_id, sender_id=auth_user_id, receiver_id=body.receiver_user_id, kind="item", amount=1, product_id=body.product_id, note=(body.note or "")[:240], status="completed"))
                _create_notification(db2, body.receiver_user_id, "gift_received", "You received a gift", f"Item: {body.product_id}", {"gift_id": gift_id, "sender_id": auth_user_id, "kind": "item", "product_id": body.product_id})
                db2.commit()
        finally:
            db2.close()
        return {"success": True, "gift_id": gift_id, "kind": "item", "product_id": body.product_id, **transfer}
    except HTTPException:
        raise
    except mall.MallError as e:
        _raise_mall_error(e)
    finally:
        db.close()


@app.get("/api/economy/gifts", tags=["economy"], summary="List sent/received gifts")
def economy_list_gifts(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.GiftTransfer).filter((database.GiftTransfer.sender_id == auth_user_id) | (database.GiftTransfer.receiver_id == auth_user_id)).order_by(database.GiftTransfer.id.desc()).limit(100).all()
        return {"gifts": [{
            "gift_id": r.gift_id, "sender_id": r.sender_id, "receiver_id": r.receiver_id, "kind": r.kind, "amount": r.amount,
            "product_id": r.product_id, "note": r.note, "status": r.status, "created_at": r.created_at.isoformat() if r.created_at else None,
            "sender": _account_public(db, r.sender_id), "receiver": _account_public(db, r.receiver_id),
        } for r in rows]}
    finally:
        db.close()


@app.post("/api/economy/trades", tags=["economy"], summary="Create a trade offer for a friend")
def economy_create_trade(body: TradeOfferBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        if body.receiver_user_id == auth_user_id:
            raise HTTPException(status_code=422, detail="Cannot trade with yourself")
        if not _are_friends(db, auth_user_id, body.receiver_user_id):
            raise HTTPException(status_code=403, detail="Trades are limited to friends")
        if _is_blocked(db, auth_user_id, body.receiver_user_id):
            raise HTTPException(status_code=403, detail="Cannot trade due to block")
        if body.offer_credits == 0 and body.request_credits == 0 and not body.offer_items and not body.request_items:
            raise HTTPException(status_code=422, detail="Trade must include credits or items")
        trade = database.TradeOffer(
            trade_id=uuid.uuid4().hex,
            sender_id=auth_user_id,
            receiver_id=body.receiver_user_id,
            offer_credits=body.offer_credits,
            offer_items=[i.model_dump() for i in body.offer_items],
            request_credits=body.request_credits,
            request_items=[i.model_dump() for i in body.request_items],
            note=(body.note or "")[:240],
            status="pending",
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
        )
        db.add(trade)
        db.flush()
        _create_notification(db, body.receiver_user_id, "trade_offer", "New trade offer", body.note or "", {"trade_id": trade.trade_id, "sender_id": auth_user_id})
        db.commit()
        return {"success": True, "trade_id": trade.trade_id}
    except HTTPException:
        db.rollback(); raise
    except Exception as e:
        db.rollback(); raise HTTPException(status_code=500, detail=f"Failed to create trade: {str(e)[:120]}")
    finally:
        db.close()


@app.get("/api/economy/trades", tags=["economy"], summary="List trade offers")
def economy_list_trades(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.TradeOffer).filter((database.TradeOffer.sender_id == auth_user_id) | (database.TradeOffer.receiver_id == auth_user_id)).order_by(database.TradeOffer.id.desc()).limit(100).all()
        def pack(r):
            return {
                "trade_id": r.trade_id, "sender_id": r.sender_id, "receiver_id": r.receiver_id,
                "offer_credits": r.offer_credits, "offer_items": r.offer_items or [], "request_credits": r.request_credits, "request_items": r.request_items or [],
                "note": r.note, "status": r.status, "created_at": r.created_at.isoformat() if r.created_at else None,
                "expires_at": r.expires_at.isoformat() if getattr(r, "expires_at", None) else None,
                "sender": _account_public(db, r.sender_id), "receiver": _account_public(db, r.receiver_id),
            }
        return {"trades": [pack(r) for r in rows]}
    finally:
        db.close()


@app.post("/api/economy/trades/accept", tags=["economy"], summary="Accept a trade offer")
def economy_accept_trade(body: TradeActionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = mall.execute_trade(db, trade_id=body.trade_id, receiver_id=auth_user_id)
        trade = db.query(database.TradeOffer).filter_by(trade_id=body.trade_id).first()
        if trade is not None:
            _create_notification(db, trade.sender_id, "trade_accepted", "Trade accepted", "", {"trade_id": body.trade_id})
            db.commit()
        return {"success": True, "trade_id": body.trade_id, "status": "accepted",
                "sender_wallet": result["sender_wallet"], "receiver_wallet": result["receiver_wallet"]}
    except mall.MallError as e:
        _raise_mall_error(e)
    finally:
        db.close()


@app.post("/api/economy/trades/decline", tags=["economy"], summary="Decline a trade offer")
def economy_decline_trade(body: TradeActionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        trade = db.query(database.TradeOffer).filter_by(trade_id=body.trade_id, receiver_id=auth_user_id, status="pending").first()
        if not trade:
            raise HTTPException(status_code=404, detail="Trade not found")
        trade.status = "declined"
        db.commit()
        return {"success": True}
    finally:
        db.close()


@app.post("/api/economy/trades/cancel", tags=["economy"], summary="Cancel a trade offer")
def economy_cancel_trade(body: TradeActionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        trade = db.query(database.TradeOffer).filter_by(trade_id=body.trade_id, sender_id=auth_user_id, status="pending").first()
        if not trade:
            raise HTTPException(status_code=404, detail="Trade not found")
        trade.status = "cancelled"
        db.commit()
        return {"success": True}
    finally:
        db.close()


@app.post("/api/economy/daily-claim", tags=["economy"], summary="Claim a daily social/visit credit reward")
def economy_daily_claim(body: DailyEarnBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        # The idempotency key is derived server-side: a client-supplied key would
        # let the same reward be claimed repeatedly under fresh keys.
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        key = f"daily:{auth_user_id}:{today}"
        amount = 25
        result = mall.apply_credit_delta(db, auth_user_id, amount=amount, kind="earn_daily", description="Daily visit reward", idempotency_key=key, details={"date": today})
        return {"success": True, "amount": amount, "date": today, **result}
    except mall.MallError as e:
        _raise_mall_error(e)
    finally:
        db.close()


@app.post("/api/economy/weekly-claim", tags=["economy"], summary="Claim a weekly social credit reward")
def economy_weekly_claim(body: DailyEarnBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        this_week = datetime.now(timezone.utc).strftime("%Y-%W")
        key = f"weekly:{auth_user_id}:{this_week}"
        amount = 100
        result = mall.apply_credit_delta(db, auth_user_id, amount=amount, kind="earn_weekly", description="Weekly visit reward", idempotency_key=key, details={"week": this_week})
        return {"success": True, "amount": amount, "week": this_week, **result}
    except mall.MallError as e:
        _raise_mall_error(e)
    finally:
        db.close()


@app.post("/api/economy/admin/adjust-credits", tags=["economy"], summary="Admin credit adjustment/refund (append-only ledger)")
def economy_admin_adjust_credits(body: CreditAdjustmentBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    _require_admin(auth_user_id)
    db = database.get_db_session()
    try:
        target = db.query(database.Account).filter_by(id=body.user_id, is_active=True).first()
        if not target:
            raise HTTPException(status_code=404, detail="User not found")
        kind = body.kind
        desc = f"{kind}: {body.reason}".strip()
        result = mall.apply_credit_delta(db, body.user_id, amount=body.amount, kind=kind, description=desc, idempotency_key=body.idempotency_key, details={"reason": body.reason, "admin_user_id": auth_user_id})
        return {"success": True, "user_id": body.user_id, "amount": body.amount, "kind": kind, **result}
    except mall.MallError as e:
        _raise_mall_error(e)
    finally:
        db.close()


# ── WYA — Wardrobe integration ────────────────────────────────────────────────

async def _wya_call(user_id: str, fn):
    """Run `fn(token)` with the user's stored WYA session, mapping failures honestly."""
    token = get_wya_token(user_id)
    try:
        return await fn(token)
    except Exception as e:
        err = downstream_error("WYA", e)
        if err.status_code == 424:
            clear_wya_token(user_id)
        raise err


def _mall_owned_wardrobe_items(db: Any, user_id: str) -> list[Dict[str, Any]]:
    # The unified inventory is authoritative; the legacy wallet projection is
    # unioned in for any purchase made by an older process after startup (so a
    # mirror that has not caught up yet never hides real ownership).
    merged = inventory_service.mall_wardrobe_projection(db, user_id)
    seen = {str(row.get("item_id")) for row in merged}
    wallet = mall.get_wallet(db, user_id)
    owned = wallet.get("owned", {}) if isinstance(wallet, dict) else {}
    for product_id, qty in owned.items():
        product = mall.PRODUCTS.get(product_id)
        if not product or not isinstance(qty, int) or qty < 1:
            continue
        dest = str(product.get("destination") or "")
        cat = str(product.get("category") or "")
        if dest not in ("tryon", "avatar", "velaris") and cat not in ("clothing", "footwear", "accessories", "jewellery"):
            continue
        item_id = f"mall:{product_id}"
        if item_id in seen:
            continue
        seen.add(item_id)
        merged.append({
            "item_id": item_id,
            "name": product.get("name"),
            "category": product.get("subcategory") or product.get("category") or "clothing",
            "color": (product.get("colors") or [None])[0],
            "fabric": "Mall purchase",
            "brand": str(product.get("storeId", "")).replace("mall-", "").replace("-", " ").title(),
            "image_url": product.get("image"),
            "source": "mall_purchase",
            "mall_product_id": product_id,
            "owned_qty": qty,
            "destination": dest,
            "preview_type": product.get("previewType"),
            "price": product.get("price"),
            "description": product.get("description"),
            # Authored VELARIS metadata (Priority 3) so purchased jewellery is
            # wearable from the one wardrobe with its design fields intact.
            "slot": product.get("slot"),
            "metal": product.get("metal"),
            "gemstone": product.get("gemstone"),
            "carat": product.get("carat"),
            "shape": product.get("shape"),
            "collection": product.get("collection"),
        })
    return merged


def _thrift_wardrobe_items(db: Any, user_id: str) -> list[Dict[str, Any]]:
    """Purchased Thrift Market pieces, projected into the one wardrobe so they
    can be worn and styled like any other garment (Green Score already paid)."""
    rows = (
        db.query(database.ThriftPurchases)
        .filter_by(user_id=user_id)
        .order_by(database.ThriftPurchases.id.asc())
        .all()
    )
    items: list[Dict[str, Any]] = []
    for row in rows:
        item = row.item or {}
        seller = str(item.get("seller") or "").strip()
        condition = str(item.get("condition") or "").strip()
        items.append({
            "item_id": item.get("item_id") or f"thrift:{row.listing_id}",
            "name": item.get("name") or "Thrifted piece",
            "category": item.get("slot") or item.get("category") or "clothing",
            "color": item.get("color"),
            "fabric": f"Thrifted · {condition}" if condition else "Thrifted",
            "brand": f"Thrift · {seller}" if seller else "Thrift Market",
            "source": "thrift_purchase",
            "listing_id": row.listing_id,
            "condition": condition or None,
            "sustainability_score": item.get("sustainability_score"),
        })
    return items


@app.get("/api/inventory", tags=["inventory"], summary="The signed-in user's unified owned items")
def inventory_list(
    kind: str | None = None,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Authoritative ownership list (one record per owned item).

    This is the unified inventory introduced ahead of the wardrobe/mall
    migration. Legacy paths still serve their existing routes until each is
    validated and removed.
    """
    db = database.get_db_session()
    try:
        items = inventory_service.list_owned(db, auth_user_id, kind=kind)
        return {"items": items, "count": len(items)}
    finally:
        db.close()


@app.get("/api/inventory/reconciliation", tags=["inventory"], summary="Audit unified inventory against legacy ownership records (read-only)")
def inventory_reconciliation(
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return inventory_service.reconciliation_report(db, auth_user_id)
    finally:
        db.close()


@app.post("/api/inventory/degrade", tags=["inventory"], summary="Decrease an item's durability by an amount")
def inventory_degrade(
    item_id: str = Body(..., embed=True),
    amount: int = Body(1, embed=True),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        new_durability = inventory_service.degrade_item(db, auth_user_id, item_id, amount=amount)
        return {"ok": True, "item_id": item_id, "new_durability": new_durability}
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)[:120])
    finally:
        db.close()


@app.post("/api/inventory/repair", tags=["inventory"], summary="Restore durability on an item, charging coins from the user's wallet")
def inventory_repair(
    item_id: str = Body(..., embed=True),
    amount: int = Body(1, embed=True),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = inventory_service.repair_item(db, auth_user_id, item_id, amount=amount)
        if not result["success"]:
            return {"ok": False, "item_id": item_id, "error": "Item already at maximum durability or insufficient coins"}
        return {"ok": True, "item_id": item_id, "new_durability": result["new_durability"], "coins_charged": result["coins_charged"]}
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)[:120])
    finally:
        db.close()


@app.get("/api/wardrobe", tags=["wardrobe"], summary="The signed-in user's WYA wardrobe")
@app.post("/api/wardrobe/browse", tags=["wardrobe"], summary="The signed-in user's WYA wardrobe")
async def wardrobe_browse(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        owned_items = _mall_owned_wardrobe_items(db, auth_user_id)
        thrift_items = _thrift_wardrobe_items(db, auth_user_id)
    finally:
        db.close()
    wya_available = True
    try:
        items = await _wya_call(auth_user_id, lambda t: get_wya_service().get_wardrobe(t))
    except HTTPException as exc:
        # A not-linked account still gets the honest 424 so the client can
        # prompt linking. A downstream outage must not hide ownership the
        # gateway already holds durably.
        if exc.status_code == 424 or not (owned_items or thrift_items):
            raise
        items = []
        wya_available = False
    if wya_available:
        # Converge the unified mirror with the live WYA wardrobe.
        # Track sync attempts so failed mirrors can be automatically reconciled.
        sync_db = database.get_db_session()
        try:
            inventory_service.sync_wya_wardrobe(sync_db, auth_user_id, items)
            sync_db.commit()
            # Record success so reconciliation doesn't retry indefinitely
            from . import inventory_service as _is
            _is._record_sync_job(sync_db, auth_user_id, service="wya", job_type="wardrobe_sync", details={"status": "succeeded"})
        except Exception as exc:
            sync_db.rollback()
            # Record the failure for automatic later reconciliation
            from . import inventory_service as _is
            _is._record_sync_job(sync_db, auth_user_id, service="wya", job_type="wardrobe_sync", details={"status": "failed", "error": str(exc)[:200]})
            logger.warning("Failed to sync the WYA wardrobe mirror", exc_info=True)
        finally:
            sync_db.close()
        # Automatic reconciliation: if the mirror failed, try to repair it
        # without requiring the user to browse again.
        recon_db = database.get_db_session()
        try:
            recon_result = inventory_service.reconcile_sync_jobs(recon_db, auth_user_id)
            if recon_result["still_failed"] > 0:
                logger.info(
                    "Auto-reconciliation: %d of %d WYA sync jobs still need attention",
                    recon_result["still_failed"], recon_result["total"],
                )
        except Exception as exc:
            logger.warning("Auto-reconciliation failed: %s", exc)
        finally:
            recon_db.close()
    # A clothing purchase is written into WYA first, then also appears in the
    # mall-owned projection. Keep one wardrobe card per real garment.
    seen_ids = {str(existing.get('item_id')) for existing in items}
    seen_pairs = {
        (str(existing.get('name') or '').strip().lower(), str(existing.get('category') or '').strip().lower())
        for existing in items
    }
    merged = list(items)
    for candidate in owned_items + thrift_items:
        cid = str(candidate.get('item_id'))
        pair = (str(candidate.get('name') or '').strip().lower(), str(candidate.get('category') or '').strip().lower())
        if cid in seen_ids or (pair[0] and pair in seen_pairs):
            continue
        seen_ids.add(cid)
        seen_pairs.add(pair)
        merged.append(candidate)
    return {"source": "wya+mall+thrift" if wya_available else "mall+thrift",
            "wya_available": wya_available,
            "count": len(merged), "items": merged,
            "owned_mall_count": len(owned_items), "owned_thrift_count": len(thrift_items)}


class OutfitRecommendBody(BaseModel):
    items: list[dict] | None = None  # defaults to the user's whole WYA wardrobe


@app.post("/api/wardrobe/outfit-recommendations", tags=["wardrobe"], summary="Outfit recommendations from WYA")
async def wardrobe_outfit_recommendations(
    body: OutfitRecommendBody | None = None,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    async def run(token: str):
        items = (body.items if body and body.items else None) or await get_wya_service().get_wardrobe(token)
        if not items:
            raise HTTPException(status_code=422, detail="Your WYA wardrobe is empty; add items first")
        return await get_wya_service().curate_outfits(token, items)
    return {"source": "wya", "recommendations": await _wya_call(auth_user_id, run)}


class OutfitScoreBody(BaseModel):
    outfit: dict
    style_dna: dict | None = None
    wear_history: list[dict] | None = None
    color_preferences: list[str] | None = None


@app.post("/api/wardrobe/outfit-score", tags=["wardrobe"], summary="Score an outfit with WYA")
async def wardrobe_outfit_score(body: OutfitScoreBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    payload = body.model_dump(exclude_none=True)
    result = await _wya_call(auth_user_id, lambda t: get_wya_service().score_outfit(t, payload))
    _record_activity(auth_user_id, "outfit_scored", {"source": "wya"},
                     dedupe_key=_activity_dedupe("outfit_scored", payload))
    return {"source": "wya", "score": result}


class FabricScanBody(BaseModel):
    image: str = Field(min_length=20, max_length=12_000_000)   # data URL or base64 of the garment photo


@app.post("/api/wardrobe/fabric-scan", tags=["wardrobe"], summary="Classify a garment photo with WYA (fabric, colour, category)")
async def wardrobe_fabric_scan(body: FabricScanBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    result = await _wya_call(auth_user_id, lambda t: get_wya_service().scan_fabric(t, body.image))
    _record_activity(auth_user_id, "fabric_scanned", {"source": "wya"},
                     dedupe_key=_activity_dedupe("fabric_scanned", body.image))
    return {"source": "wya", "classification": result}


_WARDROBE_ITEM_FIELDS = ("name", "category", "color", "fabric", "brand")


class WardrobeItemUpdateBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str | None = Field(default=None, max_length=160)
    category: str | None = Field(default=None, max_length=60)
    color: str | None = Field(default=None, max_length=80)
    fabric: str | None = Field(default=None, max_length=80)
    brand: str | None = Field(default=None, max_length=80)


def _wya_owned_item_id(item_id: str) -> str:
    """Only genuine WYA wardrobe ids can be edited/deleted/worn via WYA.

    Mall/thrift pieces are ownership projections in the gateway (their ids
    are ``mall:…`` / ``thrift:…``); they have no WYA row to mutate, and
    pretending otherwise would corrupt ownership. Refuse honestly.
    """
    cleaned = str(item_id or "").strip()
    if not cleaned or cleaned.startswith(("mall:", "thrift:")):
        raise HTTPException(
            status_code=422,
            detail="Purchased pieces are owned in your inventory and cannot be edited or deleted from the wardrobe list.",
        )
    return cleaned


@app.put("/api/wardrobe/items/{item_id}", tags=["wardrobe"], summary="Correct a WYA wardrobe item (classification fix)")
async def wardrobe_item_update(item_id: str, body: WardrobeItemUpdateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    fields = {k: v for k, v in body.model_dump(exclude_none=True).items() if k in _WARDROBE_ITEM_FIELDS and str(v).strip()}
    if not fields:
        raise HTTPException(status_code=422, detail="Nothing to update — name, category, color, fabric or brand is needed.")
    target = _wya_owned_item_id(item_id)
    result = await _wya_call(auth_user_id, lambda t: get_wya_service().update_wardrobe_item(t, target, fields))
    _record_activity(auth_user_id, "wardrobe_item_updated", {"item_id": target, "fields": sorted(fields)})
    return {"success": True, "item_id": target, "updated": fields, "wya": result}


@app.delete("/api/wardrobe/items/{item_id}", tags=["wardrobe"], summary="Remove a garment from the WYA wardrobe")
async def wardrobe_item_delete(item_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    target = _wya_owned_item_id(item_id)
    result = await _wya_call(auth_user_id, lambda t: get_wya_service().delete_wardrobe_item(t, target))
    db = database.get_db_session()
    try:
        inventory_service.revoke_wya_item(db, auth_user_id, target)
        db.commit()
    except Exception:
        db.rollback()
        logger.warning("Failed to revoke a deleted WYA garment from the unified inventory", exc_info=True)
    finally:
        db.close()
    _record_activity(auth_user_id, "wardrobe_item_deleted", {"item_id": target})
    return {"success": True, "item_id": target, "wya": result}


class WardrobeWearBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    occasion: str | None = Field(default=None, max_length=80)
    weather: str | None = Field(default=None, max_length=40)


@app.post("/api/wardrobe/items/{item_id}/wear", tags=["wardrobe"], summary="Record a wear of a WYA garment")
async def wardrobe_item_wear(item_id: str, body: WardrobeWearBody | None = None, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    target = _wya_owned_item_id(item_id)
    payload = body.model_dump(exclude_none=True) if body else {}
    result = await _wya_call(auth_user_id, lambda t: get_wya_service().record_wear(t, target, payload))
    # Mirror into the gateway's durable wear log so ORVYNE-side history
    # (most-worn insights, progress) sees shell wears too, not just direct
    # /api/identity/wear posts. Best-effort: WYA already recorded the wear.
    db = database.get_db_session()
    try:
        row = db.query(database.GarmentWears).filter_by(user_id=auth_user_id, item_id=target).first()
        if row is None:
            row = database.GarmentWears(user_id=auth_user_id, item_id=target, count=0)
            db.add(row)
        row.count = int(row.count or 0) + 1
        row.last_worn_at = datetime.now(timezone.utc).isoformat()
        db.commit()
    except Exception:
        db.rollback()
        logger.warning("Failed to mirror a WYA wear into the gateway wear log", exc_info=True)
    finally:
        db.close()
    return {"success": True, "item_id": target, "wya": result}


# ── Wardrobe Permission Endpoints ───────────────────────────────────────────

class ShareWardrobeBody(BaseModel):
    target_user_id: str = Field(..., description="User ID to share wardrobe with")
    can_modify: bool = Field(False, description="Allow target to modify the wardrobe")


class UnshareWardrobeBody(BaseModel):
    target_user_id: str = Field(..., description="User ID to unshare wardrobe with")


@app.post("/api/wardrobe/share", tags=["wardrobe"], summary="Share your wardrobe with another user")
async def wardrobe_share(body: ShareWardrobeBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        # Check target user exists
        target = db.query(database.Account).filter_by(id=body.target_user_id).first()
        if not target:
            raise HTTPException(status_code=404, detail="Target user not found")
        
        # Create or update permission
        perm = db.query(database.WardrobePermission).filter_by(
            owner_user_id=auth_user_id, guest_user_id=body.target_user_id
        ).first()
        
        if perm is None:
            perm = database.WardrobePermission(
                owner_user_id=auth_user_id,
                guest_user_id=body.target_user_id,
                can_read=True,
                can_modify=body.can_modify,
            )
            db.add(perm)
        else:
            perm.can_read = True
            perm.can_modify = body.can_modify
            perm.granted_at = datetime.now(timezone.utc)
        
        db.commit()
        return {"success": True, "can_modify": body.can_modify, "granted_at": perm.granted_at.isoformat()}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to share wardrobe: {str(e)[:120]}")
    finally:
        db.close()


@app.post("/api/wardrobe/unshare", tags=["wardrobe"], summary="Remove wardrobe sharing with user")
async def wardrobe_unshare(body: UnshareWardrobeBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        perm = db.query(database.WardrobePermission).filter_by(
            owner_user_id=auth_user_id, guest_user_id=body.target_user_id
        ).first()
        
        if perm is None:
            raise HTTPException(status_code=404, detail="No active wardrobe sharing with this user")
        
        perm.revoked_at = datetime.now(timezone.utc)
        db.commit()
        return {"success": True, "revoked_at": perm.revoked_at.isoformat()}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to unshare wardrobe: {str(e)[:120]}")
    finally:
        db.close()


@app.get("/api/wardrobe/permissions", tags=["wardrobe"], summary="Get wardrobe sharing permissions")
async def wardrobe_permissions(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        perms = db.query(database.WardrobePermission).filter_by(owner_user_id=auth_user_id).all()
        result = []
        for perm in perms:
            result.append({
                "target_user_id": perm.guest_user_id,
                "can_read": perm.can_read,
                "can_modify": perm.can_modify,
                "granted_at": perm.granted_at.isoformat() if perm.granted_at else None,
                "revoked_at": perm.revoked_at.isoformat() if perm.revoked_at else None,
            })
        return {"permissions": result}
    finally:
        db.close()


# ── Updated wardrobe browse to respect permissions ──────────────────────────

async def _wardrobe_with_permissions(auth_user_id: str, target_user_id: str | None = None) -> list:
    """Get wardrobe items respecting permission rules.
    
    If target_user_id is specified, only show items the auth user is permitted to view.
    If None, show the signed-in user's wardrobe (default behavior).
    """
    from .services.wya_service import get_wya_service
    
    svc = get_wya_service()
    wya_token = await get_wya_token(auth_user_id)
    
    # Get the base wardrobe
    wya_items = await svc.get_wardrobe(wya_token)
    
    db = database.get_db_session()
    try:
        # If viewing another user's wardrobe, check permissions
        if target_user_id and target_user_id != auth_user_id:
            # Check if auth user has permission to view this user's wardrobe
            perm = db.query(database.WardrobePermission).filter_by(
                owner_user_id=target_user_id,
                guest_user_id=auth_user_id
            ).first()
            
            if perm is None or not perm.can_read:
                # No permission - return empty wardrobe
                return []
            
            # User has permission - fetch their wardrobe
            wya_token_target = await get_wya_token(target_user_id)
            if wya_token_target:
                wya_items = await svc.get_wardrobe(wya_token_target)
        
        # Process items
        items = wya_items if isinstance(wya_items, list) else []
        
        # Filter out items from users without permission
        # (items already filtered above if target_user_id was specified)
        
        # Add permission metadata
        for item in items:
            item['_permission_status'] = 'allowed'
        
        return items
    finally:
        db.close()


def _garment_user_dir(user_id: str) -> str:
    safe = "".join(ch for ch in user_id if ch.isalnum() or ch in "-_")[:64] or "unknown"
    path = os.path.join(config.GARMENTS_DIR, safe)
    os.makedirs(path, exist_ok=True)
    return path


def _garment_representation(item: Dict[str, Any], row: Any) -> Dict[str, Any]:
    fidelity = row.fidelity or garment_geometry.UNAVAILABLE
    model_url = None
    if not row.stale and row.filename:
        # Only expose a model URL when a cached GLB actually exists on disk.
        # Source‑URL‑only garments fall back to procedural geometry; do not advertise
        # a gateway‑owned URL that the gateway cannot serve.
        cache_path = os.path.join(config.MODELS_DIR, row.filename) if row.filename else None
        if cache_path and os.path.exists(cache_path):
            model_url = f"/api/wardrobe/3d/{quote(str(row.item_id), safe='')}/model"
    return {
        "item_id": row.item_id,
        "fidelity": fidelity,
        "fidelity_label": garment_geometry.FIDELITY_LABELS.get(fidelity, fidelity),
        "garment_kind": row.garment_kind,
        "category": row.category or "",
        "color": row.color,
        "model_url": model_url,
        "source_model_url": row.source_url,
        "detail": row.detail or {},
        "stale": bool(row.stale),
        "physically_accurate_fit": False,
    }


@app.get(
    "/api/wardrobe/3d",
    tags=["wardrobe"],
    summary="Genuine WYA garments with their in-world 3D representation report",
)
@app.post(
    "/api/wardrobe/3d/sync",
    tags=["wardrobe"],
    summary="Synchronise genuine WYA garments into the in-world 3D wardrobe",
)
async def wardrobe_3d_sync(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    items = await _wya_call(auth_user_id, lambda t: get_wya_service().get_wardrobe(t))
    if not isinstance(items, list):
        raise HTTPException(status_code=502, detail="WYA returned an invalid wardrobe payload")
    db = database.get_db_session()
    results = []
    try:
        seen = set()
        for raw in items:
            if not isinstance(raw, dict):
                continue
            item_id = str(raw.get("item_id") or raw.get("id") or "").strip()
            if not item_id:
                continue
            seen.add(item_id)
            fingerprint = garment_geometry.source_fingerprint(raw)
            row = db.query(database.GarmentRepresentations).filter_by(
                user_id=auth_user_id, item_id=item_id
            ).first()
            source_url = garment_geometry.source_model_url(raw)
            color_value = raw.get("color") or raw.get("colour")
            color = color_value if isinstance(color_value, str) else None
            category = str(raw.get("category") or "")
            if row is None:
                row = database.GarmentRepresentations(user_id=auth_user_id, item_id=item_id)
                db.add(row)
            row.stale = False
            row.source_hash = fingerprint
            row.category = category
            row.color = color
            row.source_url = source_url
            if source_url:
                row.fidelity = garment_geometry.GENUINE
                row.garment_kind = garment_geometry.garment_kind(category)
                row.filename = None
                row.detail = {"source_image": raw.get("image_url"), "physically_accurate_fit": False}
            elif row.filename and row.source_hash == fingerprint and os.path.isfile(
                os.path.join(_garment_user_dir(auth_user_id), row.filename)
            ):
                pass
            else:
                glb, fidelity, detail = garment_geometry.build_garment_glb(raw)
                filename = f"{uuid.uuid4().hex}.glb"
                with open(os.path.join(_garment_user_dir(auth_user_id), filename), "wb") as handle:
                    handle.write(glb)
                row.filename = filename
                row.fidelity = fidelity
                row.garment_kind = detail["kind"]
                row.detail = detail
            results.append({"item": raw, "row": row})
        stale_rows = db.query(database.GarmentRepresentations).filter_by(
            user_id=auth_user_id, stale=False
        ).all()
        for row in stale_rows:
            if row.item_id not in seen:
                row.stale = True
        db.commit()
        _record_activity(
            auth_user_id, "wardrobe_synced", {"item_count": len(results)}, db=db,
            dedupe_key=_activity_dedupe("wardrobe_synced", sorted(
                str(entry["item"].get("item_id") or entry["item"].get("id") or entry["row"].item_id)
                for entry in results
            )),
        )
        return {
            "source": "wya",
            "count": len(results),
            "items": [
                {
                    "item": entry["item"],
                    "item_id": str(entry["item"].get("item_id") or entry["item"].get("id") or entry["row"].item_id),
                    "representation": _garment_representation(entry["item"], entry["row"]),
                }
                for entry in results
            ],
            "note": "WYA remains authoritative; representations are procedural approximations unless marked genuine source models.",
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Wardrobe synchronisation failed: {str(e)[:100]}")
    finally:
        db.close()


@app.get(
    "/api/wardrobe/3d/{item_id}/model",
    tags=["wardrobe"],
    summary="Stream one user's cached in-world garment GLB",
)
def wardrobe_garment_model(item_id: str, auth_user_id: str = Depends(get_current_user)):
    db = database.get_db_session()
    try:
        row = db.query(database.GarmentRepresentations).filter_by(
            user_id=auth_user_id, item_id=item_id
        ).first()
        if row is None or row.stale or not row.filename:
            raise HTTPException(status_code=404, detail="Garment representation not found")
        path = os.path.join(_garment_user_dir(auth_user_id), row.filename)
        if not os.path.isfile(path):
            raise HTTPException(status_code=404, detail="Garment representation is missing")
        return FileResponse(
            path,
            media_type="model/gltf-binary",
            filename=f"{row.item_id}.glb",
            headers={"Cache-Control": "no-store, private", "Vary": "Authorization"},
        )
    finally:
        db.close()


# ── TryOn — Virtual fitting room ──────────────────────────────────────────────

_TRYON_STATIC_PREFIXES = ("/static/cutouts/", "/static/uploads/", "/static/warped/", "/static/")
_TRYON_ASSET_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,180}$")
_TRYON_DATA_IMAGE = re.compile(r"^data:image/(?:png|jpeg|webp);base64,[A-Za-z0-9+/=]+$", re.IGNORECASE)
_MAX_TRYON_DATA_URL = 16 * 1024 * 1024


def validate_tryon_garment_url(value: str) -> str:
    """Reject static URLs that could resolve outside TryOn's asset directories."""
    url = value.strip()
    if not url:
        raise ValueError("garment_image_url must not be empty")
    if url.lower().startswith("data:"):
        if len(url) > _MAX_TRYON_DATA_URL or not _TRYON_DATA_IMAGE.fullmatch(url):
            raise ValueError("garment_image_url must be a supported base64 image data URL")
        return url
    parsed = urlparse(url)
    if parsed.scheme and parsed.scheme not in ("http", "https"):
        raise ValueError("garment_image_url must be an http(s) URL or a local static path")
    if parsed.query or parsed.fragment:
        raise ValueError("garment_image_url must not contain a query or fragment")
    if not parsed.scheme:
        prefix = next((item for item in _TRYON_STATIC_PREFIXES if parsed.path.startswith(item)), None)
        if prefix is None:
            raise ValueError("garment_image_url must be a TryOn local static path")
        name = parsed.path[len(prefix):]
        if not _TRYON_ASSET_NAME.fullmatch(name):
            raise ValueError("garment_image_url must name a single file inside TryOn's static directory")
    return url


class TryOnBody(BaseModel):
    garment_image_url: str = Field(min_length=1, max_length=16 * 1024 * 1024)
    avatar: str = "feminine"        # feminine | masculine | neutral
    category: str = "top"           # top | dress | jacket | bottom

    @field_validator("garment_image_url")
    @classmethod
    def _validate_garment_url(cls, value: str) -> str:
        return validate_tryon_garment_url(value)


def _tryon_garment_payload(body: TryOnBody) -> dict[str, Any]:
    """Build a minimal garment payload from a try-on request for inventory recording."""
    item_id = _clean(f"tryon:{body.garment_image_url or 'unknown'}")
    return {
        "item_id": item_id,
        "category": body.category or "top",
        "name": _clean(body.garment_image_url or "TryOn garment"),
        "imageUrl": body.garment_image_url or "",
        "colors": [],
        "sizes": [],
        "previewType": body.category or "top",
        "fabric": "",
        "style": "",
    }


@app.post("/api/tryon/generate", tags=["tryon"], summary="Generate an image-based try-on preview (deprecated: stand-in body)", deprecated=True)
async def tryon_generate(body: TryOnBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Image-based try-on on TryOn's stand-in body (not a 3D cloth simulation)."""
    if not body.garment_image_url.strip():
        raise HTTPException(status_code=422, detail="garment_image_url must not be empty")
    svc = get_tryon_service()
    try:
        tryon_id = await get_tryon_user_id(auth_user_id)
        try:
            result = await svc.generate_tryon(body.garment_image_url, body.avatar, body.category, tryon_id)
        except httpx.HTTPStatusError as e:
            if e.response.status_code != 401:
                raise
            # TryOn forgot this guest (e.g. its DB was reset): re-create once and retry.
            tryon_id = await get_tryon_user_id(auth_user_id, force_new=True)
            result = await svc.generate_tryon(body.garment_image_url, body.avatar, body.category, tryon_id)
    except Exception as e:
        raise downstream_error("TryOn", e)
    _record_activity(auth_user_id, "tryon_generated", {"category": body.category},
                     dedupe_key=_activity_dedupe("tryon_generated", {
                          "garment": body.garment_image_url, "avatar": body.avatar, "category": body.category,
                      }))
    from . import inventory_service
    from .inventory_service import _clean
    garment = _tryon_garment_payload(body)
    inventory_service.record_tryon_garment(
        db=database.get_db_session(),
        user_id=auth_user_id,
        garment=garment,
        category=body.category,
        commit=True,
    )
    return {"source": "tryon", "pipeline": "image-based", **result}


@app.get("/api/tryon/status", tags=["tryon"], summary="TryOn pipeline readiness")
async def tryon_status(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    try:
        return {"source": "tryon", "pipeline": "image-based", **await get_tryon_service().get_tryon_status()}
    except Exception as e:
        raise downstream_error("TryOn", e)


class TryOnFitBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    garment: dict[str, Any] = Field(default_factory=dict, max_length=40)
    avatar: dict[str, Any] = Field(default_factory=dict, max_length=40)
    size: str | None = Field(default=None, max_length=8)
    ease_preference: str | None = Field(default=None, max_length=24)


@app.post("/api/tryon/fit", tags=["tryon"], summary="Parametric fit report for a garment on the shared avatar")
def tryon_fit(body: TryOnFitBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Size/ease/fabric-behaviour report (Priority 3).

    Deterministic and body-neutral: estimates from the avatar spec's build
    signals and the garment size chart. The live drape itself is simulated
    on the shared avatar in 3D; this endpoint never claims photoreal cloth.
    """
    report = fitting_service.fit_report(body.garment, body.avatar, body.size, body.ease_preference)
    _record_activity(auth_user_id, "tryon_fit_reported", {"category": report["category"], "size": report["size"]})
    return report


# ── VELARIS — Jewellery boutique ──────────────────────────────────────────────

def _persist_design_save(db: Any, user_id: str, design: Dict[str, Any], req: Dict[str, Any]) -> None:
    """Mirror a generated VELARIS design into the gateway's per-user design saves."""
    spec = design.get("spec") if isinstance(design.get("spec"), dict) else {}
    design_id = str(design.get("id") or "").strip()[:255]
    if not design_id:
        return
    row = db.query(database.DesignSaves).filter_by(user_id=user_id, design_id=design_id).first()
    if row is None:
        row = database.DesignSaves(user_id=user_id, design_id=design_id, times_generated=0)
        db.add(row)
    try:
        carat = float(spec.get("carat") or req.get("carat") or 0) or None
    except (TypeError, ValueError):
        carat = None
    row.jewelry_type = str(spec.get("type") or req.get("jewelry_type") or "")[:50] or None
    row.gemstone = str(spec.get("stone") or req.get("gemstone") or "")[:50] or None
    row.metal = str(spec.get("metal") or req.get("metal") or "")[:50] or None
    row.shape = str(spec.get("shape") or req.get("shape") or "")[:50] or None
    row.carat = carat
    row.times_generated = int(row.times_generated or 0) + 1

    # ─── also mirror the design into the unified owned_items table ──────────────
    # so the user can wear the designed jewellery on their shared avatar
    from .inventory_service import record_velaris_design_purchase  # type: ignore
    try:
        record_velaris_design_purchase(db, user_id, design, req)
    except Exception as exc:
        db.rollback()
        logger.warning("Failed to mirror VELARIS design to owned_items: %s", exc)
        raise

    # Commit both the design save and the ownership mirror as one atomic transaction
    db.commit()


@app.post("/api/jewellery/generate-design", tags=["jewellery"], summary="Generate a jewellery design via VELARIS AI")
async def jewellery_generate_design(req: dict, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    try:
        design = await get_velaris_service().generate_design(req)
        if not isinstance(design, dict) or not design:
            raise HTTPException(status_code=502, detail="VELARIS returned an invalid design response")
        db = database.get_db_session()
        try:
            _persist_design_save(db, auth_user_id, design, req)
        except Exception as exc:
            db.rollback()
            logger.warning("Failed to persist jewellery design save: %s", exc)
        finally:
            db.close()
        _design_id = str(design.get("id") or "").strip()
        _dedupe = (
            f"velaris_design_generated:{_design_id}" if _design_id
            else _activity_dedupe("velaris_design_generated", {
                "type": req.get("jewelry_type"), "gemstone": req.get("gemstone"),
                "metal": req.get("metal"), "shape": req.get("shape"), "carat": req.get("carat"),
            })
        )
        _record_activity(auth_user_id, "velaris_design_generated", {"source": "velaris", "design_id": _design_id},
                         dedupe_key=_dedupe)
        return design
    except HTTPException:
        raise
    except Exception as e:
        raise downstream_error("VELARIS", e)


@app.get("/api/jewellery/saved-designs", tags=["jewellery"], summary="List the signed-in user's saved jewellery designs")
def jewellery_saved_designs(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = (
            db.query(database.DesignSaves)
            .filter_by(user_id=auth_user_id)
            .order_by(database.DesignSaves.generated_at.desc())
            .limit(100)
            .all()
        )
        return {"designs": [{
            "design_id": r.design_id,
            "jewelry_type": r.jewelry_type,
            "gemstone": r.gemstone,
            "metal": r.metal,
            "carat": r.carat,
            "shape": r.shape,
            "generated_at": r.generated_at.isoformat() if r.generated_at else None,
            "times_generated": int(r.times_generated or 0),
        } for r in rows]}
    finally:
        db.close()


@app.get("/api/velaris/catalogue", tags=["velaris"], summary="Authored VELARIS jewellery catalogue (priced pieces)")
def velaris_catalogue_list(
    slot: str | None = Query(default=None, max_length=24),
    q: str | None = Query(default=None, max_length=80),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """The real VELARIS catalogue: authored pieces with prices, stock and the
    signed-in user's ownership. Distinct from trends, which are inspiration
    only and carry no price/stock/ownership."""
    db = database.get_db_session()
    try:
        return velaris_catalogue.catalogue_payload(db, auth_user_id, slot=slot, query=q)
    finally:
        db.close()


@app.post("/api/velaris/catalogue/{product_id}/purchase", tags=["velaris"], summary="Buy one VELARIS catalogue piece (idempotent)")
def velaris_catalogue_purchase(
    product_id: str,
    idempotency_header: str | None = Header(default=None, alias="Idempotency-Key"),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Purchase via the server-authoritative wallet; the piece lands in the
    user's wardrobe/inventory projection and can then be worn on the shared
    avatar. Replays with the same key charge nothing twice."""
    db = database.get_db_session()
    try:
        result = velaris_catalogue.purchase_piece(db, auth_user_id, product_id, idempotency_header)
        _record_activity(auth_user_id, "velaris_piece_purchased", {"product_id": product_id}, db=db)
        return result
    except mall.MallError as error:
        db.rollback()
        _raise_mall_error(error)
    finally:
        db.close()


@app.get("/api/jewellery/designs", tags=["jewellery"], summary="VELARIS design trends (inspiration, not a catalogue)")
async def jewellery_list_designs(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    try:
        designs = await get_velaris_service().list_designs()
        if not isinstance(designs, dict):
            raise HTTPException(status_code=502, detail="VELARIS returned an invalid design list")
        return designs
    except HTTPException:
        raise
    except Exception as e:
        raise downstream_error("VELARIS", e)


# ── VELARIS — 3D jewellery mesh generation ──────────────────────────────────

def _velaris_mesh_signature(design_id: str) -> str:
    return hmac.new(
        config.INTEGRATION_JWT_SECRET.encode("utf-8"),
        f"velaris-mesh:{design_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _velaris_mesh_file_url(request: Request, design_id: str) -> str:
    base = str(request.base_url).rstrip("/")
    return (
        f"{base}/api/velaris/mesh-files/{quote(design_id, safe='')}"
        f"?key={_velaris_mesh_signature(design_id)}"
    )


@app.post(
    "/api/velaris/mesh",
    tags=["velaris"],
    summary="Generate 3D jewellery mesh",
)
async def velaris_generate_3d_mesh(req: dict, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Generate a 3D jewellery mesh via VELARIS rendering pipeline.

    Uses trimesh + PBR-inspired material parameters to produce a watertight
    triangle mesh exported as a GLTF data URI. This enables web-based 3D
    viewing of VELARIS designs in three.js, React Three Fiber, or any GLTF
    viewer.

    Design parameters (gemstone, metal, carat, shape, jewelry type) may be
    supplied in the request body; if omitted, the method will first call
    /api/generate-design to infer them.
    """
    from app.services.velaris_service import get_velaris_service
    svc = get_velaris_service()
    result = await svc.generate_3d_mesh(req)
    if "error" in result:
        # Never report a failed generation as HTTP 200.
        raise HTTPException(status_code=result.get("status_code", 502), detail=result["error"])
    _record_activity(auth_user_id, "velaris_mesh_generated", {"jewelry_type": str(req.get("jewelry_type") or "")[:40]},
                     dedupe_key=_activity_dedupe("velaris_mesh_generated", req))
    # Workshop designs persist (deterministic id from the parameters), so the
    # atelier can list "my designs" and regenerate/wear them later. Inferred
    # designs without explicit parameters are not saved — they cannot be
    # reproduced faithfully.
    jewelry_type = str(req.get("jewelry_type") or "").strip().lower()
    if jewelry_type:
        import hashlib
        gemstone = str(req.get("gemstone") or "diamond").strip().lower()
        metal = str(req.get("metal") or "yellow gold").strip().lower()
        shape = str(req.get("shape") or "round").strip().lower()
        try:
            carat = float(req.get("carat") or 1.0)
        except (TypeError, ValueError):
            carat = 1.0
        design_id = "velaris-" + hashlib.sha1(
            f"{jewelry_type}|{metal}|{gemstone}|{shape}|{carat:.2f}".encode("utf-8")
        ).hexdigest()[:16]
        db = database.get_db_session()
        try:
            _persist_design_save(db, auth_user_id, {
                "id": design_id,
                "spec": {
                    "type": jewelry_type, "stone": gemstone, "metal": metal,
                    "shape": shape, "carat": carat,
                },
            }, req)
            result["design_id"] = design_id
            result["saved"] = True
            result["mesh_asset_url"] = _velaris_mesh_file_url(request, design_id)
        except Exception as exc:  # best-effort mirror; the mesh itself succeeded
            db.rollback()
            logger.warning("Failed to persist velaris mesh design save: %s", exc)
        finally:
            db.close()
    return result


@app.get(
    "/api/velaris/mesh-files/{design_id}",
    tags=["velaris"],
    summary="Reload a generated VELARIS mesh as GLB by signed reference",
)
async def velaris_mesh_file(design_id: str, key: str = Query(default="")) -> Response:
    """Serve a deterministic generated mesh for a saved design.

    The signed URL (returned as ``mesh_asset_url``) lets the avatar GLTF loader
    wear the real piece across reloads and sessions without storing raw GLB
    data URIs in outfit records. The design id encodes the parameters, and
    the saved row supplies them for regeneration; no private account data is
    exposed by the mesh itself.
    """
    if not re.fullmatch(r"velaris-[0-9a-f]{16}", design_id or ""):
        raise HTTPException(status_code=404, detail="VELARIS mesh not found")
    expected = _velaris_mesh_signature(design_id)
    if not hmac.compare_digest(str(key or ""), expected):
        raise HTTPException(status_code=403, detail="Invalid VELARIS mesh reference")
    db = database.get_db_session()
    try:
        row = db.query(database.DesignSaves).filter_by(design_id=design_id).first()
        if row is None:
            raise HTTPException(status_code=404, detail="VELARIS design not found")
        payload = {
            "jewelry_type": row.jewelry_type or "ring",
            "gemstone": row.gemstone or "diamond",
            "metal": row.metal or "yellow gold",
            "shape": row.shape or "round",
            "carat": float(row.carat or 1.0),
        }
    finally:
        db.close()
    result = await get_velaris_service().generate_3d_mesh(payload)
    mesh_url = str(result.get("mesh_url") or "")
    prefix = "data:model/gltf-binary;base64,"
    if "error" in result or not mesh_url.startswith(prefix):
        raise HTTPException(status_code=502, detail="VELARIS mesh could not be rendered")
    try:
        glb = base64.b64decode(mesh_url[len(prefix):], validate=True)
    except (ValueError, binascii.Error):
        raise HTTPException(status_code=502, detail="VELARIS mesh encoding was invalid")
    if not glb.startswith(b"glTF"):
        raise HTTPException(status_code=502, detail="VELARIS mesh was not a valid GLB")
    return Response(
        content=glb,
        media_type="model/gltf-binary",
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


# ── VELARIS — Jewellery type classification (with local fallback) ───────────

_JEWELRY_TYPE_KEYWORDS = {
    "ring": ["ring", "band", "wedding", "engagement"],
    "necklace": ["necklace", "chain", "pendant", "choker"],
    "bracelet": ["bracelet", "bangle", "cuff"],
    "earrings": ["earring", "stud", "hoop", "drop"],
}


def _classify_type_from_text(text: str) -> str:
    """Keyword-based jewelry type classification fallback."""
    lowered = (text or "").lower()
    for jtype, keywords in _JEWELRY_TYPE_KEYWORDS.items():
        if any(kw in lowered for kw in keywords):
            return jtype
    return "ring"


@app.post("/api/velaris/classify-type", tags=["velaris"], summary="Classify jewellery type (with local fallback)")
async def velaris_classify_type(req: dict, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Classify a jewellery design type from sketch/photo.

    Tries the VELARIS backend first (uses trained type classifier if available).
    Falls back to keyword-based classification from the image description or
    filename when the backend classifier is unavailable.
    """
    image_desc = req.get("image_description") or req.get("filename") or req.get("name") or ""
    try:
        result = await get_velaris_service().classify_type(req)
        # VELARIS answers 200 with available=false when its checkpoint is missing;
        # that is not a classification and must fall through to the local path.
        if isinstance(result, dict) and "error" not in result and result.get("available") is not False and result.get("type"):
            _record_activity(auth_user_id, "velaris_classify_type", {"source": "velaris", "type": str(result.get("type", ""))[:40]})
            # The standalone CNN temperature-scales confidences down (~0.3 is
            # typical even when right), so never discard its top-1 — but when
            # it is unsure, attach the local CV reading for transparency.
            confidence = result.get("confidence")
            if isinstance(confidence, (int, float)) and confidence < 0.45:
                local_cv = velaris_image_classifier.classify_type_from_image(_velaris_image_from(req))
                if local_cv is not None:
                    return {
                        **result,
                        "local_cv": {"type": local_cv["type"], "confidence": local_cv["confidence"]},
                        "note": "Trained CNN top-1 kept; low CNN confidence, so the local CV reading is attached for comparison.",
                    }
            return result
    except (KeyError, TypeError):
        pass  # fall through to local fallback
    # Real image-feature classification when an image was supplied — this
    # reads pixels (shape/hole/components), it does not guess from keywords.
    local_cv = velaris_image_classifier.classify_type_from_image(_velaris_image_from(req))
    if local_cv is not None:
        _record_activity(auth_user_id, "velaris_classify_type", {"source": "local-cv", "type": local_cv["type"]})
        return {**local_cv, "available": True}
    predicted = _classify_type_from_text(image_desc)
    _record_activity(auth_user_id, "velaris_classify_type", {"source": "local", "type": predicted})
    return {
        "type": predicted,
        "confidence": 0.5,
        "method": "keyword_fallback",
        "note": "No image supplied and trained classifier unavailable; classified from text keywords.",
    }


def _velaris_image_from(req: dict) -> Any:
    for key in ("image", "image_data", "sketch", "photo", "image_url"):
        value = req.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return None


@app.post("/api/velaris/classify-style", tags=["velaris"], summary="Classify jewellery style (CNN, else local CV features)")
async def velaris_classify_style(req: dict, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Traditional vs Modern: standalone style CNN first, then local image
    features (warm gold / ornateness vs cool minimal metal)."""
    try:
        result = await get_velaris_service().classify_style(req)
        if isinstance(result, dict) and "error" not in result and result.get("available") is not False and result.get("style"):
            _record_activity(auth_user_id, "velaris_classify_style", {"source": "velaris", "style": str(result.get("style", ""))[:40]})
            return {**result, "source": "velaris-cnn", "method": "trained_cnn"}
    except Exception:
        pass
    local = velaris_image_classifier.classify_style_from_image(_velaris_image_from(req))
    if local is not None:
        _record_activity(auth_user_id, "velaris_classify_style", {"source": "local-cv", "style": local["style"]})
        return {**local, "available": True}
    raise HTTPException(status_code=422, detail="A jewellery image is needed for style classification. Nothing was classified.")


@app.post("/api/velaris/detect-gemstones", tags=["velaris"], summary="Detect gemstones in an image (detector, else local colour CV)")
async def velaris_detect_gemstones(req: dict, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Gemstone boxes: standalone detector (YOLO/OWL-ViT) first, then local
    colour-blob CV (saturated hue clusters + bright sparkle)."""
    standalone_empty: Dict[str, Any] | None = None
    try:
        result = await get_velaris_service().detect_gemstones(req)
        if isinstance(result, dict) and "error" not in result and result.get("available") is not False:
            if result.get("detections"):
                _record_activity(auth_user_id, "velaris_detect_gemstones", {"source": "velaris", "count": len(result.get("detections") or [])})
                return result
            standalone_empty = result  # detector ran but found nothing: let CV try
    except Exception:
        pass
    local = velaris_image_classifier.detect_gemstones_from_image(_velaris_image_from(req))
    if local is not None and local["detections"]:
        _record_activity(auth_user_id, "velaris_detect_gemstones", {"source": "local-cv", "count": len(local["detections"])})
        return local
    if standalone_empty is not None:
        return standalone_empty
    if local is not None:
        return local
    raise HTTPException(status_code=422, detail="A jewellery image is needed for gemstone detection. Nothing was detected.")


# ── VELARIS — Similar design search (with local fallback) ───────────────────

@app.post("/api/velaris/find-similar", tags=["velaris"], summary="Find similar jewellery designs (with local fallback)")
async def velaris_find_similar(req: dict, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Find similar jewellery designs.

    Tries the VELARIS backend first (uses trained similarity index if available).
    Falls back to returning the user's own saved designs when the backend
    similarity search is unavailable.
    """
    try:
        result = await get_velaris_service().find_similar(req)
        # available=false (similarity index not built) is not a result — fall
        # through to the user's own saved designs like the classify cascade.
        if isinstance(result, dict) and "error" not in result and result.get("available") is not False and (result.get("matches") or result.get("similar")):
            _record_activity(auth_user_id, "velaris_find_similar", {"source": "velaris"})
            return result
    except Exception:
        pass  # fall through to local fallback

    # Local fallback: return user's own saved designs as "similar"
    db = database.get_db_session()
    try:
        designs = db.query(database.DesignSaves).filter_by(user_id=auth_user_id).order_by(
            database.DesignSaves.generated_at.desc()
        ).limit(5).all()
        similar = [
            {
                "design_id": d.design_id,
                "jewelry_type": d.jewelry_type,
                "gemstone": d.gemstone,
                "metal": d.metal,
                "carat": d.carat,
                "shape": d.shape,
                "similarity": 1.0,
                "source": "local_fallback",
            }
            for d in designs
        ]
        _record_activity(auth_user_id, "velaris_find_similar", {"source": "local", "count": len(similar)})
        return {"similar": similar, "method": "local_fallback", "note": "Trained similarity index unavailable; returning your own saved designs."}
    finally:
        db.close()


# ── VELARIS — Jewellery advisor (with local fallback) ───────────────────────

@app.post("/api/jewellery-advisor", tags=["jewellery"], summary="Jewellery advice (with local fallback)")
async def jewellery_advisor(req: dict, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Get gemstone recommendations and gifting advice.

    Tries the VELARIS backend first. Falls back to local advice based on
    gemstone/metal preferences when the backend advisor is unavailable.
    """
    try:
        result = await get_velaris_service().jewellery_advisor(req)
        if isinstance(result, dict) and "error" not in result:
            _record_activity(auth_user_id, "velaris_advisor", {"source": "velaris"})
            return result
    except Exception:
        pass  # fall through to local fallback

    gemstone = (req.get("gemstone") or "diamond").lower()
    metal = (req.get("metal") or "yellow gold").lower()
    occasion = (req.get("occasion") or "general").lower()

    local_advice = {
        "diamond": "Timeless and versatile — suitable for any occasion.",
        "ruby": "Passionate and bold — ideal for anniversaries and romantic gifts.",
        "sapphire": "Wise and loyal — perfect for September birthdays and engagements.",
        "emerald": "Rich and vibrant — a classic choice for May birthdays.",
        "pearl": "Elegant and understated — wonderful for weddings and formal events.",
        "moissanite": "Brilliant and durable — an excellent diamond alternative.",
    }.get(gemstone, "A beautiful choice for any jewellery collection.")

    metal_advice = {
        "yellow gold": "Warm and traditional — pairs well with most gemstones.",
        "white gold": "Modern and sleek — enhances the brilliance of clear stones.",
        "rose gold": "Romantic and trendy — complements all skin tones.",
        "platinum": "Luxurious and durable — the premium choice for heirloom pieces.",
        "sterling silver": "Accessible and versatile — great for everyday wear.",
    }.get(metal, "A fine metal choice for jewellery.")

    _record_activity(auth_user_id, "velaris_advisor", {"source": "local", "gemstone": gemstone, "metal": metal})
    return {
        "advice": f"{local_advice} {metal_advice} Consider this {gemstone} in {metal} for a {occasion} piece.",
        "gemstone": gemstone,
        "metal": metal,
        "occasion": occasion,
        "method": "local_fallback",
        "note": "VELARIS advisor unavailable; providing local recommendations.",
    }


# ── Luna — AI fashion stylist chatbot ──────────────────────────────────────────


def _saved_look_summaries_for_luna(db: Any, user_id: str) -> list[Dict[str, Any]]:
    """Gateway saved-look summaries for the live Luna payload; never fatal."""
    try:
        from .luna_context import saved_look_summaries
        return saved_look_summaries(db, user_id, 8)
    except Exception:
        return []


def _luna_world_context(user_id: str) -> Dict[str, Any]:
    """Legacy world context snapshot (WYA-facing shape).

    Kept for backward compatibility with existing tests and the WYA Luna
    router's allowed context keys. Returns room, weather, time/season,
    inventory, equipped items, crafting and recent activity for the user.
    """
    db = database.get_db_session()
    try:
        player = db.query(database.PlayerState).filter_by(user_id=user_id).first()
        world = db.query(database.WorldStates).filter_by(user_id=user_id).first()
        companion = db.query(database.LunaState).filter_by(user_id=user_id).first()
        inventory = db.query(database.InventoryStates).filter_by(user_id=user_id).first()
        equipped = db.query(database.AvatarEquippedItems).filter_by(user_id=user_id).limit(12).all()
        jobs = db.query(database.CraftingJob).filter_by(user_id=user_id).order_by(database.CraftingJob.created_at.desc()).limit(6).all()
        activity = db.query(database.ActivityEvents).filter_by(user_id=user_id).order_by(database.ActivityEvents.created_at.desc()).limit(6).all()
        recent_luna = db.query(database.LunaMessage).filter_by(user_id=user_id).order_by(database.LunaMessage.id.desc()).limit(8).all()

        slots = inventory.slots if inventory is not None and isinstance(inventory.slots, list) else []
        inventory_items = []
        for entry in slots[:20]:
            if isinstance(entry, dict) and entry.get("label"):
                inventory_items.append({
                    "label": str(entry.get("label"))[:120],
                    "category": str(entry.get("category") or "materials")[:40],
                    "quantity": entry.get("quantity", 1),
                })

        return {
            "room": getattr(player, "current_room", None),
            "zone": getattr(companion, "zone", None),
            "weather": getattr(world, "weather", None),
            "time_of_day": getattr(world, "time_of_day", None),
            "season": getattr(world, "season", None),
            "inventory": inventory_items,
            "equipped": [
                {"slot": row.slot, "name": row.name, "category": row.category, "color": row.color}
                for row in equipped
            ],
            "saved_looks": [
                {
                    "name": look["name"],
                    "items": [item.get("name") for item in look["items"] if item.get("name")][:6],
                }
                for look in _saved_look_summaries_for_luna(db, user_id)
            ],
            "crafting": [
                {"recipe": row.recipe_id, "status": row.status, "output": row.output_item_id}
                for row in jobs
            ],
            "recent_activity": [row.kind for row in activity],
            "recent_messages": [{"role": row.role, "text": row.text} for row in reversed(recent_luna)],
        }
    finally:
        db.close()


async def _run_luna_chat_tool(
    auth_user_id: str,
    message: str,
    context: Dict[str, Any],
    wya_token: Optional[str],
) -> Optional[Dict[str, Any]]:
    """Route a clear chat request through the shared Luna tool registry.

    Read-only requests run immediately. Consequential requests are staged and
    return the usual confirmation token; nothing changes until the player
    confirms. Unknown targets redirect to the honest read-only catalogue so
    Luna never invents an item.
    """
    plan = luna_chat_actions.detect_chat_tool(message, context)
    if plan is None:
        return None
    tool = plan.get("tool")
    db = database.get_db_session()
    try:
        resolved = plan
        if tool == "wear_outfit":
            wardrobe = (context.get("wardrobe") or {}).get("value") if isinstance(context.get("wardrobe"), dict) else {}
            garments = wardrobe.get("garments") if isinstance(wardrobe, dict) else None
            if not garments:
                lookup = await luna_tools.execute_tool("get_wardrobe", auth_user_id, db, {}, wya_token=wya_token)
                if lookup.ok and isinstance(lookup.data, dict):
                    context = {
                        **context,
                        "wardrobe": {"status": "available", "value": lookup.data},
                    }
        if tool == "buy_item":
            shop = await luna_tools.execute_tool("get_shop", auth_user_id, db, {}, wya_token=wya_token)
            products = shop.data.get("products") if shop.ok and isinstance(shop.data, dict) else []
            resolved = luna_chat_actions.resolve_chat_tool_plan(plan, context, products if isinstance(products, list) else [])
        else:
            resolved = luna_chat_actions.resolve_chat_tool_plan(plan, context)
        if not isinstance(resolved, dict) or not resolved.get("tool"):
            return None
        args = resolved.get("args") if isinstance(resolved.get("args"), dict) else {}
        result = await luna_tools.execute_tool(
            str(resolved["tool"]), auth_user_id, db, args, wya_token=wya_token
        )
        payload = result.model_dump()
        payload["requested_tool"] = plan.get("tool")
        if resolved.get("note"):
            payload["note"] = str(resolved["note"])[:240]
        if payload.get("confirmation_required"):
            prompts = {
                "wear_outfit": "Put this on your shared avatar?",
                "buy_item": "Buy it with ORVYNE credits? No real money is used.",
                "place_furniture": "Place it in your home?",
                "style_home": "Apply this to your home?",
                "set_memory": "Save this to Luna's memory?",
            }
            payload["confirmation_prompt"] = prompts.get(payload.get("tool"), payload.get("confirmation_prompt"))
        return payload
    except Exception as exc:
        return {
            "ok": False,
            "tool": str(tool or "luna_action"),
            "error": str(exc)[:160],
            "confirmation_required": False,
        }
    finally:
        db.close()


def _luna_zone_label(zone: str) -> str:
    labels = {
        "orvyne-lane": "ORVYNE Lane",
        "home": "BATISSE (home)",
        "galleria-ground": "The Galleria (ground floor)",
        "galleria-level-1": "The Galleria (level 1)",
        "galleria-level-2": "The Galleria (level 2)",
    }
    if zone in labels:
        return labels[zone]
    if zone.startswith("venue:"):
        slug = zone[6:].replace("-", " ").replace("_", " ").strip()
        return slug.title() if slug else "a venue on ORVYNE Lane"
    return zone


async def _build_chat_payload(
    auth_user_id: str,
    message: str,
    requested_intent: Optional[str],
    activity: Optional[str] = None,
    zone: Optional[str] = None,
) -> Dict[str, Any]:
    db = database.get_db_session()
    wya_token = None
    try:
        wya_token = get_wya_token(auth_user_id)
    except Exception:
        wya_token = None

    # ── Context snapshot (only domains relevant to the current turn) ──
    include_domains = ["user", "world", "activity", "home", "core"]
    if requested_intent in (None, "outfit_recommendation", "wardrobe_search", "general_conversation"):
        include_domains.append("wardrobe")
    if requested_intent in (None, "jewellery_design_assistance"):
        include_domains.append("jewellery")
    if requested_intent in (None, "tryon_assistance"):
        include_domains.append("tryon")

    try:
        ctx = await luna_context.build_luna_context(auth_user_id, db, wya_token=wya_token, include=include_domains)
    except Exception:
        ctx = luna_context.LunaContext()
    finally:
        db.close()

    # ── Intent detection (message + context + memories + capabilities) ──
    if activity:
        world_value = ctx.world.value if isinstance(ctx.world.value, dict) else {}
        ctx.world.value = {**world_value, "player_activity": activity}
        activity_value = ctx.activity.value if isinstance(ctx.activity.value, dict) else {}
        ctx.activity.value = {**activity_value, "current_activity": activity}
    if zone:
        world_value = ctx.world.value if isinstance(ctx.world.value, dict) else {}
        ctx.world.value = {**world_value, "zone": zone, "location_label": _luna_zone_label(zone)}
        if ctx.world.status in (luna_context.RetrievalStatus.EMPTY, luna_context.RetrievalStatus.UNAVAILABLE):
            ctx.world.status = luna_context.RetrievalStatus.AVAILABLE
    ctx_dict = ctx.to_dict()
    world_value = (ctx_dict.get("world") or {}).get("value") if (ctx_dict.get("world") or {}).get("status") == "available" else {}
    activity_value = (ctx_dict.get("activity") or {}).get("value") if (ctx_dict.get("activity") or {}).get("status") == "available" else {}
    home_value = (ctx_dict.get("home") or {}).get("value") if (ctx_dict.get("home") or {}).get("status") == "available" else {}
    wardrobe_value = (ctx_dict.get("wardrobe") or {}).get("value") if (ctx_dict.get("wardrobe") or {}).get("status") == "available" else {}
    tryon_value = (ctx_dict.get("tryon") or {}).get("value") if (ctx_dict.get("tryon") or {}).get("status") == "available" else {}
    jewellery_value = (ctx_dict.get("jewellery") or {}).get("value") if (ctx_dict.get("jewellery") or {}).get("status") == "available" else {}
    core_value = (ctx_dict.get("core") or {}).get("value") if (ctx_dict.get("core") or {}).get("status") == "available" else {}
    memory_value = (ctx_dict.get("memory") or {}).get("value") if (ctx_dict.get("memory") or {}).get("status") == "available" else {}

    ictx = luna_intent.IntentContext(
        message=message,
        world=world_value if isinstance(world_value, dict) else {},
        activity=activity_value if isinstance(activity_value, dict) else {},
        home=home_value if isinstance(home_value, dict) else {},
        wardrobe=wardrobe_value if isinstance(wardrobe_value, dict) else {},
        tryon=tryon_value if isinstance(tryon_value, dict) else {},
        jewellery=jewellery_value if isinstance(jewellery_value, dict) else {},
        core=core_value if isinstance(core_value, dict) else {},
        memory=memory_value if isinstance(memory_value, dict) else {},
        available_capabilities=[t.name for t in luna_tools.list_tools()],
    )
    intent_result = luna_intent.detect_intent(ictx)
    # Provider-facing intent keeps the original supported set (outfit-help,
    # gap-analysis, conversation) so WYA and existing fixtures keep working.
    # The detailed detection is exposed as metadata for the frontend.
    provider_intent = luna_service.resolve_intent(message, requested_intent)
    resolved_intent = provider_intent if provider_intent in luna_service.LUNA_INTENTS else "conversation"

    # ── Relevant memories (short_term + long_term + episodic) ──
    memories = []
    memory_status = "unavailable"
    memory_enabled = False
    try:
        mem_db = database.get_db_session()
        try:
            memory_enabled = luna_memory.is_memory_enabled(mem_db, auth_user_id)
            if memory_enabled:
                listed = luna_memory.list_memory(mem_db, auth_user_id, limit=8)
                memories = [m.model_dump() for m in listed.memories]
                memory_status = "available"
        finally:
            mem_db.close()
    except Exception:
        memories = []
        memory_status = "unavailable"

    return {
        "context": ctx_dict,
        "intent": {
            "resolved": resolved_intent,
            "detected": intent_result.intent,
            "confidence": intent_result.confidence,
            "signals": intent_result.signals,
            "should_clarify": intent_result.should_clarify,
            "clarification": intent_result.clarification,
        },
        "memory": {
            "enabled": memory_enabled,
            "status": memory_status,
            "memories": memories,
        },
        "tools": [t.model_dump() for t in luna_tools.list_tools()],
    }


async def _post_wya_luna_chat(token: str, payload: Dict[str, Any], forwarded_for: str | None) -> Dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
    if forwarded_for:
        headers["X-Forwarded-For"] = forwarded_for
    async with AsyncClient(timeout=config.LUNA_CHAT_TIMEOUT_SECONDS) as client:
        response = await client.post(
            f"{config.WYA_BASE_URL}/api/luna/chat",
            json=payload,
            headers=headers,
        )
        response.raise_for_status()
        return response.json()


async def _get_wya_luna_history(token: str, forwarded_for: str | None) -> Dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
    if forwarded_for:
        headers["X-Forwarded-For"] = forwarded_for
    async with AsyncClient(timeout=config.LUNA_CHAT_TIMEOUT_SECONDS) as client:
        response = await client.get(
            f"{config.WYA_BASE_URL}/api/luna/history",
            headers=headers,
        )
        response.raise_for_status()
        return response.json()


@app.get("/api/luna/capabilities", tags=["luna"], summary="Get configured Luna chat capabilities")
async def luna_capabilities(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Describe the configured Luna chat mode without contacting a provider."""
    return luna_service.capabilities(config.LUNA_CHAT_MODE, config.LUNA_LIVE_PROVIDER)


@app.get("/api/luna/history", tags=["luna"], summary="Get the persisted Luna conversation")
async def luna_history(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Return persisted Luna turns from the configured provider or gateway memory."""
    if config.LUNA_CHAT_MODE == "mock":
        db = database.get_db_session()
        try:
            # Newest 24 turns, returned oldest-first for display.
            rows = list(reversed(
                db.query(database.LunaMessage)
                .filter_by(user_id=auth_user_id)
                .order_by(database.LunaMessage.id.desc())
                .limit(24)
                .all()
            ))
            return {
                "messages": [
                    {
                        "role": r.role,
                        "text": r.text,
                        "intent": r.intent,
                        "created_at": r.created_at.isoformat() if r.created_at else None,
                    }
                    for r in rows
                ],
                "mode": "mock",
                "source": "mock-fixture",
                "conversation_history": len(rows) > 0,
            }
        finally:
            db.close()

    async def run(token: str):
        return await _get_wya_luna_history(token, client_ip_var.get())

    data = await _wya_call(auth_user_id, run)
    if not isinstance(data, dict):
        raise HTTPException(status_code=502, detail="WYA Luna history returned an invalid payload")
    messages = data.get("messages")
    if not isinstance(messages, list):
        messages = []
    return {
        "messages": messages[:24],
        "mode": "live",
        "source": data.get("source") or "wya-conversation-memory",
        "conversation_history": True,
    }


def _record_luna_turn(
    user_id: str,
    user_text: str,
    assistant_text: str,
    intent: str,
    source: str,
) -> None:
    db = database.get_db_session()
    try:
        db.add(database.LunaMessage(user_id=user_id, role="user", text=user_text[:2000], intent=intent, source=source))
        db.add(database.LunaMessage(user_id=user_id, role="assistant", text=assistant_text[:2000], intent=intent, source=source))
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.warning("Failed to persist Luna turn: %s", exc)
    finally:
        db.close()


@app.post("/api/luna/chat", tags=["luna"], summary="Chat with Luna AI stylist")
async def luna_chat(body: LunaChatBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Return a Luna turn from the configured provider with an explicit source label.

    The turn is grounded in an authenticated context snapshot, detected intent
    and relevant personal memory. Provider failures are reported honestly; no
    silent fallback to fixtures.
    """
    payload = await _build_chat_payload(
        auth_user_id, body.message, body.intent, body.activity, body.zone
    )
    resolved_intent = payload["intent"]["resolved"]
    try:
        wya_token = get_wya_token(auth_user_id)
    except Exception:
        wya_token = None
    tool_action = await _run_luna_chat_tool(auth_user_id, body.message, payload["context"], wya_token)

    def with_tool(reply: Dict[str, Any]) -> Dict[str, Any]:
        if not tool_action:
            return reply
        text = str(reply.get("reply") or "")
        if tool_action.get("confirmation_required") and tool_action.get("confirmation_prompt"):
            prompt = str(tool_action["confirmation_prompt"])
            if prompt.lower() not in text.lower():
                text = f"{text} {prompt}".strip()
        return {**reply, "reply": text, "tool_action": tool_action}

    if config.LUNA_CHAT_MODE == "mock":
        reply = luna_service.mock_chat(
            body.message,
            resolved_intent,
            config.LUNA_MOCK_FIXTURE_PATH,
            context=payload["context"],
            memory=payload["memory"],
        )
        reply = with_tool(reply)
        _record_luna_turn(auth_user_id, body.message, str(reply.get("reply") or ""), resolved_intent, "mock-fixture")
        _record_activity(auth_user_id, "luna_chat", {"mode": "mock", "intent": resolved_intent},
                         dedupe_key=_activity_dedupe("luna_chat", {
                             "date": datetime.now(timezone.utc).date().isoformat(), "message": body.message,
                         }))
        return {
            **reply,
            "intent": resolved_intent,
            "intent_detail": payload["intent"],
            "context": payload["context"],
            "memory": payload["memory"],
        }

    hist_db = database.get_db_session()
    try:
        hist_rows = (
            hist_db.query(database.LunaMessage)
            .filter_by(user_id=auth_user_id)
            .order_by(database.LunaMessage.id.desc())
            .limit(12)
            .all()
        )
        history = [{"role": row.role, "content": row.text} for row in reversed(hist_rows)]
    finally:
        hist_db.close()
    wya_payload = {
        "message": body.message,
        "intent": resolved_intent,
        "context": _luna_world_context(auth_user_id),
        "history": history,
    }
    if body.zone:
        wya_payload["context"] = {**wya_payload["context"], "zone": body.zone}
    if body.activity:
        wya_payload["context"] = {**wya_payload["context"], "player_activity": body.activity}

    async def run(token: str):
        return await _post_wya_luna_chat(token, wya_payload, client_ip_var.get())

    data = await _wya_call(auth_user_id, run)
    if not isinstance(data, dict):
        raise HTTPException(status_code=502, detail="WYA Luna returned an invalid payload")
    result = with_tool(luna_service.live_chat_response(data, resolved_intent))
    _record_luna_turn(auth_user_id, body.message, str(result.get("reply") or ""), resolved_intent, str(result.get("source") or "wya-luna-router"))
    _record_activity(auth_user_id, "luna_chat", {"mode": "live", "intent": resolved_intent},
                     dedupe_key=_activity_dedupe("luna_chat", {
                         "date": datetime.now(timezone.utc).date().isoformat(), "message": body.message,
                     }))
    return {
        **result,
        "intent": resolved_intent,
        "intent_detail": payload["intent"],
        "context": payload["context"],
        "memory": payload["memory"],
    }


# ── Luna personal memory ───────────────────────────────────────────────

@app.get("/api/luna/memory", tags=["luna"], summary="List the authenticated user's Luna memories")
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


@app.post("/api/luna/memory", tags=["luna"], summary="Create a Luna personal memory")
async def luna_create_memory(
    body: MemoryCreateBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        from .luna_memory import MemoryCreateRequest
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
        raise HTTPException(status_code=422, detail=str(exc))
    finally:
        db.close()


@app.get("/api/luna/memory/opt-out", tags=["luna"], summary="Get Luna memory opt-out state")
async def luna_memory_opt_out_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        state = luna_memory.get_memory_opt_out(db, auth_user_id)
        return {"user_id": state.user_id, "memory_enabled": state.memory_enabled, "updated_at": state.updated_at}
    finally:
        db.close()


@app.put("/api/luna/memory/opt-out", tags=["luna"], summary="Set Luna memory opt-out state")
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


@app.get("/api/luna/memory/{memory_id}", tags=["luna"], summary="Get a single Luna memory")
async def luna_get_memory(memory_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = luna_memory.get_memory(db, auth_user_id, memory_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Memory not found")
        return row.model_dump()
    finally:
        db.close()


@app.put("/api/luna/memory/{memory_id}", tags=["luna"], summary="Update (correct) a Luna memory")
async def luna_update_memory(
    memory_id: str,
    body: MemoryUpdateBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        from .luna_memory import MemoryUpdateRequest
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
        raise HTTPException(status_code=422, detail=str(exc))
    finally:
        db.close()


@app.delete("/api/luna/memory/{memory_id}", tags=["luna"], summary="Delete a Luna memory")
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

@app.get("/api/luna/proactive", tags=["luna"], summary="Get eligible proactive suggestions for the user")
async def luna_proactive(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        wya_token = None
        try:
            wya_token = get_wya_token(auth_user_id)
        except Exception:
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


@app.post("/api/luna/proactive/dismiss/{category}", tags=["luna"], summary="Dismiss a proactive suggestion category")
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


@app.get("/api/luna/proactive/config", tags=["luna"], summary="Get proactive suggestion configuration")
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


@app.put("/api/luna/proactive/config", tags=["luna"], summary="Set proactive suggestion configuration")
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


@app.post("/api/luna/outfit-upload", tags=["luna"], summary="Upload an outfit through Luna")
async def luna_outfit_upload(
    body: ToolExecuteBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    wya_token = None
    try:
        wya_token = get_wya_token(auth_user_id)
    except Exception:
        wya_token = None
    try:
        result = await luna_tools.execute_tool(
            "outfit_upload", auth_user_id, db, body.args, wya_token=wya_token, confirm_token=body.confirm_token
        )
        return result.model_dump()
    finally:
        db.close()


# ── Luna controlled tools ──────────────────────────────────────────────

@app.get("/api/luna/tools", tags=["luna"], summary="List available Luna tool actions")
async def luna_list_tools(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return {"tools": [t.model_dump() for t in luna_tools.list_tools()]}


@app.post("/api/luna/tools/{name}/execute", tags=["luna"], summary="Execute a Luna tool action")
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
            wya_token = None
        result = await luna_tools.execute_tool(name, auth_user_id, db, body.args, wya_token=wya_token, confirm_token=body.confirm_token)
        return result.model_dump()
    finally:
        db.close()


# ── Luna companion identity ──────────────────────────────────────────────

@app.get("/api/luna/companion", tags=["luna"], summary="Get the authenticated user's Luna companion")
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
        raise HTTPException(status_code=500, detail=f"Failed to load Luna companion: {str(e)[:100]}")
    finally:
        db.close()


@app.put("/api/luna/companion", tags=["luna"], summary="Update the authenticated user's Luna companion")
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
        raise HTTPException(status_code=500, detail=f"Failed to update Luna companion: {str(e)[:100]}")
    finally:
        db.close()


# ── Luna reminders ───────────────────────────────────────────────────────

@app.get("/api/luna/reminders", tags=["luna"], summary="List the authenticated user's reminders")
async def luna_list_reminders(
    include_completed: bool = False,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"reminders": luna_reminders.list_reminders(db, auth_user_id, include_completed=include_completed)}
    finally:
        db.close()


@app.post("/api/luna/reminders", status_code=201, tags=["luna"], summary="Create a personal reminder")
async def luna_create_reminder(body: ReminderCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        reminder = luna_reminders.create(db, auth_user_id, body.text, body.due_at)
        _record_activity(auth_user_id, "luna_reminder_created", {"reminder_id": reminder["reminder_id"]})
        return reminder
    except luna_reminders.ReminderError as e:
        db.rollback()
        raise HTTPException(status_code=e.status_code, detail=e.detail)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to create reminder: {str(e)[:100]}")
    finally:
        db.close()


@app.get("/api/luna/briefing", tags=["luna"], summary="Cross-system daily briefing from Luna")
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


@app.post("/api/luna/reminders/{reminder_id}/complete", tags=["luna"], summary="Mark a reminder complete")
async def luna_complete_reminder(reminder_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return luna_reminders.complete(db, auth_user_id, reminder_id)
    except luna_reminders.ReminderError as e:
        db.rollback()
        raise HTTPException(status_code=e.status_code, detail=e.detail)
    finally:
        db.close()


@app.delete("/api/luna/reminders/{reminder_id}", tags=["luna"], summary="Delete a reminder")
async def luna_delete_reminder(reminder_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return luna_reminders.delete(db, auth_user_id, reminder_id)
    except luna_reminders.ReminderError as e:
        db.rollback()
        raise HTTPException(status_code=e.status_code, detail=e.detail)
    finally:
        db.close()


# ── Extracted to app/routes_memories.py (registered below via include_router) ──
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


@app.get("/api/luna/state/get_state", tags=["luna"], summary="Get Luna state")
async def luna_get_state(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Get current Luna companion state for the authenticated user."""
    db = database.get_db_session()
    try:
        state = db.query(database.LunaState).filter_by(user_id=auth_user_id).first()
        return _sanitize_luna_state(state)
    finally:
        db.close()


@app.post("/api/luna/state/toggle_following", tags=["luna"], summary="Toggle Luna following")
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
        raise HTTPException(status_code=500, detail=f"Failed to toggle following: {str(e)[:100]}")
    finally:
        db.close()


@app.post("/api/luna/state/set_expression", tags=["luna"], summary="Set Luna expression")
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
        raise HTTPException(status_code=500, detail=f"Failed to set expression: {str(e)[:100]}")
    finally:
        db.close()


@app.post("/api/luna/state/set_state", tags=["luna"], summary="Update Luna full state")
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
        raise HTTPException(status_code=500, detail=f"Failed to update Luna state: {str(e)[:100]}")
    finally:
        db.close()


# ── Extracted to app/routes_pets.py (registered below via include_router) ──
# ── Furniture persistence ─────────────────────────────────────────────────────

def _validate_furniture_world_state(
    db: Any,
    user_id: str,
    furniture_type: str,
    world_state: Dict[str, Any],
) -> Dict[str, Any]:
    state = dict(world_state or {})
    try:
        reject_glb_data_uri(state, "world_state")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    ftype = furniture_type.strip().lower()
    if ftype == "framed memory" and state.get("capture_id"):
        cid = str(state["capture_id"]).strip()
        cap = db.query(database.Captures).filter_by(user_id=user_id, capture_id=cid).first()
        if cap is None:
            raise HTTPException(status_code=404, detail="Capture not found for framed memory")
        state["capture_id"] = cid
    elif ftype == "outfit mannequin" and state.get("look_id"):
        lid = str(state["look_id"]).strip()
        saves = db.query(database.OutfitSaves).filter_by(user_id=user_id).all()
        if not any(_parse_complete_look_saved(s)["look_id"] == lid for s in saves):
            raise HTTPException(status_code=404, detail="Saved look not found for mannequin")
        state["look_id"] = lid
    elif ftype == "atelier pedestal" and state.get("design_params") is not None:
        if not isinstance(state["design_params"], dict):
            raise HTTPException(status_code=422, detail="design_params must be an object")
        CompleteLookItem.model_validate(state["design_params"])
    elif ftype == "lamp" and state.get("tint"):
        tint = str(state["tint"]).strip().lower()
        tint_cosmetic = {
            "amber": "lamp-warm-amber",
            "rose": "lamp-rose-quartz",
            "cool": "lamp-moonlight",
            "emerald": "lamp-emerald-grove",
        }.get(tint)
        if tint_cosmetic is not None:
            mastery = progression_service.get_or_create_mastery(db, user_id)
            if tint_cosmetic not in (mastery.unlocked_cosmetics or []):
                raise HTTPException(status_code=403, detail=f"Lamp tint '{tint}' is not unlocked yet")
        state["tint"] = tint
    return state


@app.post(
    "/api/furniture/save",
    tags=["furniture"],
    summary="Save a furniture placement for the user",
)
def furniture_save(
    request: Request,
    furniture: FurnitureSaveBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Save a furniture placement (type, room_id, position, rotation)."""
    visit_ctx = get_visit_context(request, auth_user_id)
    if visit_ctx is not None and not visit_ctx.can_edit:
        raise HTTPException(status_code=403, detail="Cannot modify a visited home")
    # Collaborators edit the host's home; owners edit their own.
    owner_id = visit_ctx.host_user_id if visit_ctx is not None else auth_user_id
    db = database.get_db_session()
    try:
        fid = furniture.furniture_id or f"furn-{int(time.time() * 1000)}"
        validated_state = _validate_furniture_world_state(
            db, owner_id, furniture.furniture_type, furniture.world_state
        )
        save = db.query(database.FurnitureSaves).filter_by(user_id=owner_id, furniture_id=fid).first()
        created = save is None
        refs = []
        if furniture.product_id:
            refs.append({"product_id": furniture.product_id, "kind": furniture.furniture_type})
        for key in ("product_id", "mall_product_id"):
            if validated_state.get(key):
                refs.append({"product_id": str(validated_state[key]), "kind": furniture.furniture_type})
        previous_state = (save.world_state or {}) if save is not None else {}
        previous_refs = []
        for key in ("product_id", "mall_product_id"):
            if previous_state.get(key):
                previous_refs.append({
                    "product_id": str(previous_state[key]),
                    "kind": save.furniture_type,
                })
        type_changed = (
            save is not None
            and str(save.furniture_type or "").strip().lower()
            != furniture.furniture_type.strip().lower()
        )
        refs_changed = sorted((r["product_id"], r["kind"]) for r in refs) != sorted(
            (r["product_id"], r["kind"]) for r in previous_refs
        )
        if created or type_changed or refs_changed:
            # Ownership gate for purchasable pieces (bare starter kinds and
            # rearranges of existing placements stay free). Runs after world
            # state validation so its 404/422/403 precedence is preserved.
            inventory_service.assert_furniture_ownership(db, owner_id, refs)
            # Crafted-only pieces need the crafted item owned, unless this
            # placement binds already-validated owned content
            # (capture/look/design). A mall product reference never replaces
            # the crafted item itself.
            _bound = any(validated_state.get(k) for k in ("capture_id", "look_id", "design_params"))
            if not _bound:
                inventory_service.assert_crafted_furniture_ownership(db, owner_id, furniture.furniture_type)
        if created:
            save = database.FurnitureSaves(user_id=owner_id, furniture_id=fid)
            db.add(save)
        save.furniture_type = furniture.furniture_type
        save.room_id = furniture.room_id
        save.position_x = furniture.position_x
        save.position_y = furniture.position_y
        save.position_z = furniture.position_z
        save.rotation_y = furniture.rotation_y
        save.world_state = validated_state
        db.commit()
        if created:
            _record_activity(auth_user_id, "furniture_placed", {"furniture_type": furniture.furniture_type}, db=db,
                             dedupe_key=f"furniture_placed:{fid}")
        if validated_state.get("capture_id"):
            progression_service.emit_world_event(
                db, auth_user_id, "memory_framed",
                detail={"furniture_id": fid, "capture_id": validated_state["capture_id"]},
                dedupe_key=f"memory_framed:{fid}",
            )
        if validated_state.get("look_id"):
            progression_service.emit_world_event(
                db, auth_user_id, "mannequin_bound",
                detail={"furniture_id": fid, "look_id": validated_state["look_id"]},
                dedupe_key=f"mannequin_bound:{fid}",
            )
        if validated_state.get("design_params"):
            progression_service.emit_world_event(
                db, auth_user_id, "jewellery_displayed",
                detail={"furniture_id": fid},
                dedupe_key=f"jewellery_displayed:{fid}",
            )
        harmony = harmony_service.recompute_room(db, owner_id, furniture.room_id)
        db.commit()
        return {"success": True, "furniture_id": save.furniture_id, "harmony": harmony}
    except mall.MallError as error:
        db.rollback()
        _raise_mall_error(error)
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save furniture: {str(e)[:100]}")
    finally:
        db.close()


@app.get(
    "/api/furniture/restore",
    tags=["furniture"],
    summary="Restore saved furniture placements for the owner (or visited host)",
)
def furniture_restore(request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Return furniture placements for the signed-in user, or for a host being visited."""
    owner_id, visit = _resolve_home_owner(request, auth_user_id)
    db = database.get_db_session()
    try:
        saves = db.query(database.FurnitureSaves) \
            .filter_by(user_id=owner_id) \
            .order_by(database.FurnitureSaves.created_at.desc()) \
            .all()
        return {
            "success": True,
            "count": len(saves),
            "visiting_host_id": visit.host_user_id if visit else None,
            "furniture": [
                {
                    "furniture_id": s.furniture_id,
                    "furniture_type": s.furniture_type,
                    "room_id": s.room_id,
                    "position": {"x": s.position_x, "y": s.position_y, "z": s.position_z},
                    "rotation_y": s.rotation_y,
                    "world_state": s.world_state or {},
                }
                for s in saves
            ],
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to restore furniture: {str(e)[:100]}")
    finally:
        db.close()


@app.post(
    "/api/furniture/delete",
    tags=["furniture"],
    summary="Remove a saved furniture placement for the user",
)
def furniture_delete(
    request: Request,
    payload: dict,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Remove one of the signed-in user's saved furniture placements."""
    visit_ctx = get_visit_context(request, auth_user_id)
    if visit_ctx is not None and not visit_ctx.can_edit:
        raise HTTPException(status_code=403, detail="Cannot modify a visited home")
    owner_id = visit_ctx.host_user_id if visit_ctx is not None else auth_user_id
    fid = str(payload.get("furniture_id", ""))
    if not fid:
        raise HTTPException(status_code=422, detail="furniture_id is required")
    db = database.get_db_session()
    try:
        save = db.query(database.FurnitureSaves).filter_by(
            user_id=owner_id, furniture_id=fid
        ).first()
        deleted = save is not None
        room_id = save.room_id if save is not None else None
        if deleted:
            db.delete(save)
            db.commit()
            if room_id:
                harmony_service.recompute_room(db, owner_id, room_id)
                db.commit()
        return {"success": True, "furniture_id": fid, "deleted": deleted}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to delete furniture: {str(e)[:100]}")
    finally:
        db.close()


# ── Sandbox inventory persistence ─────────────────────────────────────────────

def _sanitize_inventory_stack(raw: Any) -> Dict[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise HTTPException(status_code=422, detail="Inventory entries must be objects or null")
    item_id = str(raw.get("id", "")).strip()
    if not item_id or len(item_id) > 120:
        raise HTTPException(status_code=422, detail="Inventory item id is required")
    quantity = raw.get("quantity", 1)
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1 or quantity > 999:
        raise HTTPException(status_code=422, detail="Inventory quantity must be between 1 and 999")
    source = raw.get("source")
    source = source if source in {"batisse", "wya", "tryon", "velaris", "gathered", "crafted"} else None
    metadata_raw = raw.get("metadata")
    metadata: Dict[str, str] = {}
    if isinstance(metadata_raw, dict):
        for key, value in list(metadata_raw.items())[:12]:
            metadata[str(key)[:50]] = str(value)[:500]
    return {
        "id": item_id,
        "label": str(raw.get("label", item_id))[:120],
        "icon": str(raw.get("icon", "▢"))[:12],
        "category": str(raw.get("category", "materials"))[:40],
        "quantity": quantity,
        "placeable": bool(raw.get("placeable", False)),
        "source": source,
        "metadata": metadata,
    }


def _normalize_inventory_slots(raw: Any, size: int) -> list[Any]:
    if not isinstance(raw, list):
        raise HTTPException(status_code=422, detail="Inventory slots must be a list")
    slots = [_sanitize_inventory_stack(entry) for entry in raw[:size]]
    return slots + [None] * (size - len(slots))


def _normalize_visited_rooms(raw: Any) -> list[str]:
    visited: list[str] = []
    if raw is None:
        return visited
    if not isinstance(raw, list):
        raise HTTPException(status_code=422, detail="visited_rooms must be a list")
    for room in raw[:200]:
        if not isinstance(room, str):
            continue
        clean = room.strip()
        if clean and len(clean) <= 120 and clean not in visited:
            visited.append(clean)
    return visited


@app.get(
    "/api/inventory/state",
    tags=["inventory"],
    summary="Restore the signed-in user's sandbox inventory",
)
def inventory_state_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        state = db.query(database.InventoryStates).filter_by(user_id=auth_user_id).first()
        if state is None:
            return {"saved": False, "slots": [], "storage": []}
        return {"saved": True, "slots": state.slots or [], "storage": state.storage or []}
    finally:
        db.close()


@app.put(
    "/api/inventory/state",
    tags=["inventory"],
    summary="Save the signed-in user's sandbox inventory",
)
def inventory_state_put(
    state: InventoryStateBody,
    request: Request,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot modify inventory while visiting a host home")
    slots = _normalize_inventory_slots(state.slots, 9)
    storage = _normalize_inventory_slots(state.storage, 24)
    db = database.get_db_session()
    try:
        row = db.query(database.InventoryStates).filter_by(user_id=auth_user_id).first()
        if row is None:
            row = database.InventoryStates(user_id=auth_user_id)
            db.add(row)
        row.slots = slots
        row.storage = storage
        db.commit()
        return {"success": True, "slots": slots, "storage": storage}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save inventory: {str(e)[:100]}")
    finally:
        db.close()


# ── Server-authoritative mall wallet ──────────────────────────────────────────

def _raise_mall_error(error: mall.MallError) -> None:
    raise HTTPException(
        status_code=error.status_code,
        detail={"message": error.detail, "reason": error.reason},
    )


@app.get(
    "/api/mall/wallet",
    tags=["mall"],
    summary="Get the signed-in user's Orvyne-credit wallet and mall stock",
)
def mall_wallet_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"success": True, "wallet": mall.get_wallet(db, auth_user_id)}
    finally:
        db.close()


@app.get(
    "/api/mall/transactions",
    tags=["mall"],
    summary="List the signed-in user's mall credit ledger",
)
def mall_transactions(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return mall.list_transactions(db, auth_user_id, limit=limit, offset=offset)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to load mall transactions: {str(e)[:100]}")
    finally:
        db.close()


@app.get(
    "/api/mall/purchases",
    tags=["mall"],
    summary="List the signed-in user's completed mall purchases",
)
def mall_purchases(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return mall.list_purchases(db, auth_user_id, limit=limit, offset=offset)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to load mall purchases: {str(e)[:100]}")
    finally:
        db.close()


@app.get(
    "/api/mall/catalog",
    tags=["mall"],
    summary="Browse the authored mall catalogue without buying",
)
def mall_catalog(
    category: str | None = Query(default=None, max_length=40),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Public storefront rows (prices, stock, images) for the in-world shops.

    Auth is required so the catalogue is not an anonymous data scrape, but the
    response is the authored catalogue only; it carries no user state.
    """
    rows = []
    for product in mall.PRODUCTS.values():
        if category and str(product.get("category") or "") != category:
            continue
        rows.append(dict(product))
    rows.sort(key=lambda r: (str(r.get("storeId", "")), str(r.get("name", ""))))
    return {"success": True, "items": rows, "count": len(rows)}


@app.get(
    "/api/mall/owned",
    tags=["mall"],
    summary="List purchased mall products with catalogue details for the signed-in user",
)
def mall_owned(
    destination: str | None = Query(default=None, max_length=40),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        wallet = mall.get_wallet(db, auth_user_id)
        owned = wallet.get("owned", {}) if isinstance(wallet, dict) else {}
        items = []
        for product_id, qty in owned.items():
            product = mall.PRODUCTS.get(product_id)
            if not product or not isinstance(qty, int) or qty < 1:
                continue
            row = dict(product)
            row["owned_qty"] = qty
            if destination and str(row.get("destination") or "") != destination and str(row.get("category") or "") != destination:
                continue
            items.append(row)
        items.sort(key=lambda r: (str(r.get("storeId", "")), str(r.get("name", ""))))
        return {"success": True, "items": items, "count": len(items)}
    finally:
        db.close()


@app.post(
    "/api/mall/purchase",
    tags=["mall"],
    summary="Buy mall goods with Orvyne credits (all-or-nothing, idempotent)",
)
def mall_purchase(
    body: MallPurchaseBody,
    idempotency_header: str | None = Header(default=None, alias="Idempotency-Key"),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return mall.purchase(
            db,
            auth_user_id,
            body.store_id,
            [item.model_dump() for item in body.items],
            idempotency_key=body.idempotency_key or idempotency_header,
        )
    except mall.MallError as error:
        db.rollback()
        _raise_mall_error(error)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to purchase mall goods: {str(e)[:100]}")
    finally:
        db.close()


@app.post(
    "/api/mall/clothing/purchase",
    tags=["mall", "wardrobe"],
    summary="Buy one clothing item, add it to WYA, and charge exactly once",
)
async def mall_clothing_purchase(
    body: MallPurchaseBody,
    idempotency_header: str | None = Header(default=None, alias="Idempotency-Key"),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Mall checkout for one wearable item.

    WYA remains the wardrobe store. The item is added there first, then the
    authoritative wallet checkout runs with the same idempotency key. If the
    checkout fails, the new WYA item is removed again. Replays return the
    original WYA item and never recharge.
    """
    raw_key = body.idempotency_key or idempotency_header
    key = str(raw_key or "").strip()
    if not key:
        raise HTTPException(status_code=422, detail="An Idempotency-Key is required for clothing purchase.")
    if len(key) > mall.MAX_IDEMPOTENCY_KEY:
        raise HTTPException(status_code=422, detail="Idempotency key is too long.")
    if len(body.items) != 1 or body.items[0].qty != 1:
        raise HTTPException(status_code=422, detail="Buy one clothing item at a time.")

    product_id = body.items[0].product_id
    product = mall.PRODUCTS.get(product_id)
    if product is None:
        raise HTTPException(status_code=422, detail="That item is no longer sold here. Nothing was charged.")
    if product["storeId"] != body.store_id:
        raise HTTPException(status_code=422, detail="That item is not sold in this shop. Nothing was charged.")
    if product.get("category") not in ("clothing", "footwear", "accessories") and product.get("destination") not in ("tryon", "avatar"):
        raise HTTPException(status_code=422, detail="This item is not a wearable garment. Nothing was charged.")

    db = database.get_db_session()
    try:
        prior = db.query(database.MallWardrobePurchase).filter_by(
            user_id=auth_user_id, idempotency_key=key
        ).first()
        if prior is not None:
            wallet = mall.get_wallet(db, auth_user_id)
            return {
                "success": True,
                "replayed": True,
                "wardrobe_item_id": prior.wya_item_id,
                "wardrobe_source": "wya",
                "product_id": prior.product_id,
                "order_id": prior.order_id,
                "wallet": wallet,
            }

        wallet = mall.get_wallet(db, auth_user_id)
        wallet_state = mall.sanitise_wallet(wallet["credits"], wallet["stock"], wallet["owned"])
        if wallet_state["stock"].get(product_id, 0) < 1:
            raise HTTPException(status_code=409, detail=f"{product['name']} is out of stock. Nothing was charged.")
        if wallet_state["credits"] < product["price"]:
            raise HTTPException(status_code=409, detail="Not enough Orvyne credits. Nothing was charged.")

        first_color = (product.get("colors") or [""])[0]
        fields = {
            "name": product["name"],
            "category": product.get("subcategory") or product.get("category") or "clothing",
            "color": first_color,
            "fabric": "Mall purchase",
            "image_url": product.get("image") or None,
            "price": product["price"],
            "brand": str(product.get("storeId", "")).replace("mall-", "").replace("-", " ").title(),
            "sustainability_score": 0,
        }
        added = await _wya_call(
            auth_user_id,
            lambda token: get_wya_service().add_wardrobe_item(token, fields),
        )
        wardrobe_item_id = str(added["item_id"])

        try:
            result = mall.purchase(
                db,
                auth_user_id,
                body.store_id,
                [item.model_dump() for item in body.items],
                idempotency_key=key,
            )
        except mall.MallError as error:
            try:
                await _wya_call(
                    auth_user_id,
                    lambda token: get_wya_service().delete_wardrobe_item(token, wardrobe_item_id),
                )
            except Exception as rollback_error:
                logger.error("WYA rollback failed after checkout failure: %s", rollback_error)
                raise HTTPException(
                    status_code=502,
                    detail="Checkout failed after the item was added to WYA, and the item could not be removed. No credits were charged.",
                ) from error
            db.rollback()
            _raise_mall_error(error)
        except Exception:
            try:
                await _wya_call(
                    auth_user_id,
                    lambda token: get_wya_service().delete_wardrobe_item(token, wardrobe_item_id),
                )
            except Exception as rollback_error:
                logger.error("WYA rollback failed after checkout error: %s", rollback_error)
            db.rollback()
            raise

        # Mirror the WYA garment id into the unified inventory in the same
        # commit as the wardrobe link. The wallet purchase already wrote the
        # authoritative mall:{product} row, so a mirror failure here must not
        # fail the paid purchase — it is logged for reconciliation instead.
        try:
            inventory_service.record_wya_garment(
                db, auth_user_id,
                {"item_id": wardrobe_item_id, "name": product["name"], "image_url": product.get("image")},
                category=str(fields["category"]), name=product["name"],
                color=first_color, fabric="Mall purchase",
            )
        except Exception:
            # grant() rolls back only its savepoint, so the session is usable.
            # The purchase/link below still commit: the link row is the replay
            # receipt that prevents a duplicate WYA garment on retry.
            logger.warning(
                "Failed to mirror mall-clothing WYA garment %s into unified inventory",
                wardrobe_item_id, exc_info=True,
            )
        link = database.MallWardrobePurchase(
            user_id=auth_user_id,
            idempotency_key=key,
            product_id=product_id,
            wya_item_id=wardrobe_item_id,
            order_id=str(result.get("order_id") or ""),
        )
        db.add(link)
        try:
            db.commit()
        except Exception:
            db.rollback()
            prior = db.query(database.MallWardrobePurchase).filter_by(
                user_id=auth_user_id, idempotency_key=key
            ).first()
            if prior is None:
                raise
            wardrobe_item_id = prior.wya_item_id
        return {
            **result,
            "wardrobe_item_id": wardrobe_item_id,
            "wardrobe_source": "wya",
        }
    finally:
        db.close()


# ── Resource collection, crafting and progression ──────────────────────────────

def _raise_crafting_error(error: crafting_service.CraftingError) -> None:
    raise HTTPException(status_code=error.status_code, detail=error.detail)


@app.get(
    "/api/crafting/state",
    tags=["crafting"],
    summary="Restore resource nodes, stations, crafting jobs and progression",
)
def crafting_state_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return crafting_service.full_state(db, auth_user_id)
    except crafting_service.CraftingError as error:
        _raise_crafting_error(error)
    finally:
        db.close()


@app.post(
    "/api/crafting/nodes/sync",
    tags=["crafting"],
    summary="Register generated resource nodes for a signed-in user",
)
def crafting_nodes_sync(
    body: ResourceSyncBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = crafting_service.sync_nodes(db, auth_user_id, body.nodes)
        return {"success": True, **result}
    except crafting_service.CraftingError as error:
        _raise_crafting_error(error)
    finally:
        db.close()


@app.post(
    "/api/crafting/stations/sync",
    tags=["crafting"],
    summary="Register generated crafting stations for a signed-in user",
)
def crafting_stations_sync(
    body: CraftingStationSyncBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = crafting_service.sync_stations(db, auth_user_id, body.stations)
        return {"success": True, **result}
    except crafting_service.CraftingError as error:
        _raise_crafting_error(error)
    finally:
        db.close()


@app.post(
    "/api/crafting/collect",
    tags=["crafting"],
    summary="Collect a validated resource node into server-side inventory",
)
def crafting_collect(
    body: ResourceCollectBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return crafting_service.collect_resource(db, auth_user_id, body)
    except crafting_service.CraftingError as error:
        _raise_crafting_error(error)
    finally:
        db.close()


@app.post(
    "/api/crafting/craft",
    tags=["crafting"],
    summary="Start a validated crafting job at a nearby station",
)
def crafting_start(
    body: CraftStartBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return crafting_service.start_craft(db, auth_user_id, body)
    except crafting_service.CraftingError as error:
        _raise_crafting_error(error)
    finally:
        db.close()


@app.post(
    "/api/crafting/craft/cancel",
    tags=["crafting"],
    summary="Cancel a running crafting job and refund its inputs",
)
def crafting_cancel(
    body: CraftActionBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return crafting_service.cancel_craft(db, auth_user_id, body)
    except crafting_service.CraftingError as error:
        _raise_crafting_error(error)
    finally:
        db.close()


@app.post(
    "/api/crafting/craft/complete",
    tags=["crafting"],
    summary="Complete a finished crafting job and add its output",
)
def crafting_complete(
    body: CraftActionBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return crafting_service.complete_craft(db, auth_user_id, body)
    except crafting_service.CraftingError as error:
        _raise_crafting_error(error)
    finally:
        db.close()


# ── Activity history and personal progression ─────────────────────────────────

# ── Exploration/world simulation persistence ──────────────────────────────────

@app.get(
    "/api/world/state",
    tags=["world"],
    summary="Restore world state for the signed-in user or visited host",
)
def world_state_get(request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    owner_id, visit = _resolve_home_owner(request, auth_user_id)
    db = database.get_db_session()
    try:
        state = db.query(database.WorldStates).filter_by(user_id=owner_id).first()
        if state is None:
            return {
                "saved": False, "visited_rooms": [], "weather": "clear",
                "time_of_day": 0.35, "season": "spring", "wind": 0.25,
                "door_states": {}, "window_states": {}, "vehicle_state": None,
                "npc_destinations": {}, "venue_npc_state": {},
                "visiting_host_id": visit.host_user_id if visit else None,
            }
        return {
            "saved": True,
            "visited_rooms": [str(room) for room in (state.visited_rooms or [])],
            "weather": state.weather or "clear",
            "time_of_day": float(state.time_of_day if state.time_of_day is not None else 0.35),
            "season": state.season or "spring",
            "wind": float(state.wind if state.wind is not None else 0.25),
            "door_states": _bool_map(state.door_states),
            "window_states": _bool_map(state.window_states),
            "vehicle_state": _vehicle_state_payload(getattr(state, "vehicle_state", None)),
            "npc_destinations": _npc_destinations(getattr(state, "npc_destinations", None)),
            "venue_npc_state": _venue_npc_state(getattr(state, "venue_npc_state", None)),
            "visiting_host_id": visit.host_user_id if visit else None,
        }
    finally:
        db.close()


@app.put(
    "/api/world/state",
    tags=["world"],
    summary="Save the signed-in user's exploration and weather state",
)
def world_state_put(
    state: WorldStateBody,
    request: Request,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        db = database.get_db_session()
        try:
            row = db.query(database.WorldStates).filter_by(user_id=auth_user_id).first()
            if row is None:
                return {
                    "success": True, "visited_rooms": [], "weather": "clear",
                    "time_of_day": 0.35, "season": "spring", "wind": 0.25,
                    "door_states": {}, "window_states": {}, "vehicle_state": None,
                    "npc_destinations": _npc_destinations(getattr(row, "npc_destinations", None)),
                    "venue_npc_state": _venue_npc_state(getattr(row, "venue_npc_state", None) if row else {}), "ignored": True,
                }
            return {
                "success": True,
                "visited_rooms": [str(room) for room in (row.visited_rooms or [])],
                "weather": row.weather or "clear",
                "time_of_day": float(row.time_of_day if row.time_of_day is not None else 0.35),
                "season": row.season or "spring",
                "wind": float(row.wind if row.wind is not None else 0.25),
                "door_states": _bool_map(row.door_states),
                "window_states": _bool_map(row.window_states),
                "vehicle_state": _vehicle_state_payload(getattr(row, "vehicle_state", None)),
                "npc_destinations": _npc_destinations(getattr(row, "npc_destinations", None)),
                "venue_npc_state": _venue_npc_state(getattr(row, "venue_npc_state", None)),
                "ignored": True,
            }
        finally:
            db.close()
    visited = _normalize_visited_rooms(state.visited_rooms)
    weather = state.weather or "clear"
    db = database.get_db_session()
    try:
        row = _world_row(db, auth_user_id)
        previous_rooms = set(row.visited_rooms or [])
        # Partial PUTs (e.g. venue_npc_state-only saves) must not reset
        # fields the caller did not send.
        if state.visited_rooms is not None:
            row.visited_rooms = visited
        if state.weather is not None:
            row.weather = weather
        if state.time_of_day is not None:
            row.time_of_day = state.time_of_day
        if state.season is not None:
            row.season = state.season
        if state.wind is not None:
            row.wind = state.wind
        if state.door_states is not None:
            row.door_states = _bool_map(state.door_states)
        if state.window_states is not None:
            row.window_states = _bool_map(state.window_states)
        if state.vehicle_state is not None:
            payload = _vehicle_state_payload(state.vehicle_state.model_dump(mode="json")) or {}
            payload["vehicle_id"] = "personal-cruiser"
            if payload.get("parked"):
                payload["speed"] = 0.0
            row.vehicle_state = payload
        if state.npc_destinations is not None:
            row.npc_destinations = _npc_destinations(state.npc_destinations)
        if state.venue_npc_state is not None:
            row.venue_npc_state = _venue_npc_state(state.venue_npc_state)
        db.commit()
        for room in visited:
            if room not in previous_rooms:
                _record_activity(
                    auth_user_id,
                    "room_discovered",
                    {"room_id": room},
                    db=db,
                    dedupe_key=f"room_discovered:{room}",
                )
        return {
            "success": True,
            "visited_rooms": visited if state.visited_rooms is not None else [str(r) for r in (row.visited_rooms or [])],
            "weather": weather if state.weather is not None else (row.weather or "clear"),
            "time_of_day": float(row.time_of_day), "season": row.season, "wind": float(row.wind),
            "door_states": _bool_map(row.door_states), "window_states": _bool_map(row.window_states),
            "vehicle_state": _vehicle_state_payload(getattr(row, "vehicle_state", None)),
            "npc_destinations": _npc_destinations(getattr(row, "npc_destinations", None)),
            "venue_npc_state": _venue_npc_state(getattr(row, "venue_npc_state", None)),
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save world state: {str(e)[:100]}")
    finally:
        db.close()


# ── Personal design collections ───────────────────────────────────────────────

def _assert_collection_furniture_ownership(db: Any, user_id: str, furniture: Any) -> None:
    """Gate crafted-only furniture stored/restored by a personal collection."""
    try:
        for item in furniture or []:
            if isinstance(item, dict):
                ftype = item.get("furniture_type")
            else:
                ftype = getattr(item, "furniture_type", None)
            inventory_service.assert_crafted_furniture_ownership(db, user_id, ftype)
    except mall.MallError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error


def _collection_summary(row: Any) -> Dict[str, Any]:
    payload = row.payload or {}
    return {
        "collection_id": row.collection_id,
        "name": row.name,
        "kind": row.kind,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "item_count": len(payload.get("furniture") or []),
        "room_count": len(payload.get("room_assignments") or {}),
    }


@app.get(
    "/api/collections",
    tags=["collections"],
    summary="List the signed-in user's saved personal spaces",
)
def collections_list(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.DesignCollections) \
            .filter_by(user_id=auth_user_id) \
            .order_by(database.DesignCollections.updated_at.desc()) \
            .all()
        return {"success": True, "collections": [_collection_summary(row) for row in rows]}
    finally:
        db.close()


@app.post(
    "/api/collections",
    tags=["collections"],
    summary="Save a named snapshot of the signed-in user's personal space",
)
def collection_save(
    collection: DesignCollectionSaveBody,
    request: Request,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot save collections while visiting a host home")
    payload = collection.payload.model_dump(mode="json")
    if len(json.dumps(payload)) > 200_000:
        raise HTTPException(status_code=422, detail="Collection snapshot is too large")
    payload["saved_at"] = datetime.now(timezone.utc).isoformat()
    cid = (collection.collection_id or "").strip() or uuid.uuid4().hex
    name = collection.name.strip()
    db = database.get_db_session()
    try:
        _assert_collection_furniture_ownership(db, auth_user_id, payload.get("furniture"))
        row = db.query(database.DesignCollections).filter_by(
            user_id=auth_user_id, collection_id=cid
        ).first()
        if row is None:
            row = database.DesignCollections(
                user_id=auth_user_id, collection_id=cid, name=name, kind=collection.kind
            )
            db.add(row)
        row.name = name
        row.kind = collection.kind
        row.payload = payload
        db.commit()
        _record_activity(auth_user_id, "space_saved", {"name": name, "collection_id": cid}, db=db,
                         dedupe_key=f"space_saved:{cid}")
        return {"success": True, **_collection_summary(row)}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save collection: {str(e)[:100]}")
    finally:
        db.close()


@app.delete(
    "/api/collections/{collection_id}",
    tags=["collections"],
    summary="Delete one of the signed-in user's saved personal spaces",
)
def collection_delete(
    collection_id: str,
    request: Request,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot delete collections while visiting a host home")
    db = database.get_db_session()
    try:
        row = db.query(database.DesignCollections).filter_by(
            user_id=auth_user_id, collection_id=collection_id
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Collection not found")
        db.delete(row)
        db.commit()
        return {"success": True, "collection_id": collection_id}
    finally:
        db.close()


@app.post(
    "/api/collections/{collection_id}/restore",
    tags=["collections"],
    summary="Atomically restore a saved personal space",
)
def collection_restore(
    collection_id: str,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = db.query(database.DesignCollections).filter_by(
            user_id=auth_user_id, collection_id=collection_id
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Collection not found")
        payload = DesignCollectionPayload.model_validate(row.payload or {})
        _assert_collection_furniture_ownership(db, auth_user_id, payload.furniture)
        slots = _normalize_inventory_slots(payload.slots, 9)
        storage = _normalize_inventory_slots(payload.storage, 24)
        visited = _normalize_visited_rooms(payload.visited_rooms)
        assignments: Dict[str, str] = {}
        for room_id, function in payload.room_assignments.items():
            clean = room_id.strip()
            if clean and len(clean) <= 120:
                assignments[clean] = function

        # Keep per-item metadata (framed-memory/mannequin bindings) that the
        # layout snapshot does not carry instead of resetting it on restore.
        prior_world_state = {
            row.furniture_id: row.world_state
            for row in db.query(database.FurnitureSaves).filter_by(user_id=auth_user_id).all()
        }
        db.query(database.FurnitureSaves).filter_by(user_id=auth_user_id).delete(synchronize_session=False)
        seen: set[str] = set()
        for item in payload.furniture:
            fid = item.furniture_id.strip()
            if not fid or fid in seen:
                continue
            seen.add(fid)
            db.add(database.FurnitureSaves(
                user_id=auth_user_id,
                furniture_id=fid,
                furniture_type=item.furniture_type,
                room_id=item.room_id,
                position_x=item.position_x,
                position_y=item.position_y,
                position_z=item.position_z,
                rotation_y=item.rotation_y,
                world_state=prior_world_state.get(fid) or {"placed_by_user": True},
            ))

        inventory = db.query(database.InventoryStates).filter_by(user_id=auth_user_id).first()
        if inventory is None:
            inventory = database.InventoryStates(user_id=auth_user_id)
            db.add(inventory)
        inventory.slots = slots
        inventory.storage = storage

        world = db.query(database.WorldStates).filter_by(user_id=auth_user_id).first()
        if world is None:
            world = database.WorldStates(user_id=auth_user_id)
            db.add(world)
        world.visited_rooms = visited
        world.weather = payload.weather

        integration = db.query(database.IntegrationMetadata).filter_by(user_id=auth_user_id).first()
        if integration is None:
            integration = database.IntegrationMetadata(user_id=auth_user_id, room_assignments={})
            db.add(integration)
        integration.room_assignments = assignments

        if payload.material_overrides:
            integration.material_overrides = json.loads(
                json.dumps(payload.material_overrides)
            ) if isinstance(payload.material_overrides, str) else dict(payload.material_overrides)

        harmony_service.recompute_all_rooms(db, auth_user_id)
        db.commit()
        return {
            "success": True,
            "collection_id": collection_id,
            "payload": {
                **payload.model_dump(mode="json"),
                "slots": slots,
                "storage": storage,
                "room_assignments": assignments,
                "visited_rooms": visited,
            },
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to restore collection: {str(e)[:100]}")
    finally:
        db.close()


# ── Personal world captures ────────────────────────────────────────────────────

def _capture_safe_user(user_id: str) -> str:
    safe = "".join(ch for ch in user_id if ch.isalnum() or ch in "-_")[:64]
    return safe or "unknown"


def _capture_user_dir(user_id: str) -> str:
    os.makedirs(config.CAPTURES_DIR, exist_ok=True)
    return config.CAPTURES_DIR


def _capture_summary(row: Any) -> Dict[str, Any]:
    return {
        "capture_id": row.capture_id,
        "name": row.name,
        "room_id": row.room_id,
        "byte_size": row.byte_size,
        "viewpoint": row.viewpoint or {},
        "image_url": f"/api/captures/{row.capture_id}/image",
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@app.get(
    "/api/captures",
    tags=["captures"],
    summary="List the signed-in user's private world captures",
)
def captures_list(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.Captures) \
            .filter_by(user_id=auth_user_id) \
            .order_by(database.Captures.created_at.desc()) \
            .all()
        return {"success": True, "captures": [_capture_summary(row) for row in rows]}
    finally:
        db.close()


@app.post(
    "/api/captures",
    tags=["captures"],
    summary="Save a PNG capture of the signed-in user's current world view",
)
def capture_save(
    capture: CaptureSaveBody,
    request: Request,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot save captures while visiting a host home")
    prefix = "data:image/png;base64,"
    if not capture.data_url.startswith(prefix):
        raise HTTPException(status_code=422, detail="Capture must be a PNG data URL")
    try:
        png = base64.b64decode(capture.data_url[len(prefix):], validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=422, detail="Capture image data is invalid")
    if len(png) < 100 or len(png) > 2_000_000:
        raise HTTPException(status_code=422, detail="Capture image must be a PNG under 2 MB")
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(status_code=422, detail="Capture image is not a PNG")

    cid = uuid.uuid4().hex
    filename = f"{cid}.png"
    path = os.path.join(_capture_user_dir(auth_user_id), filename)
    db = database.get_db_session()
    try:
        with open(path, "wb") as handle:
            handle.write(png)
        row = database.Captures(
            user_id=auth_user_id,
            capture_id=cid,
            name=capture.name.strip(),
            room_id=(capture.room_id or "").strip() or None,
            filename=filename,
            byte_size=len(png),
            viewpoint=capture.viewpoint,
        )
        db.add(row)
        db.commit()
        _record_activity(auth_user_id, "capture_saved", {"room_id": row.room_id}, db=db,
                         dedupe_key=_activity_dedupe("capture_saved", hashlib.sha256(png).hexdigest()))
        _advance_story_for_activity(
            auth_user_id,
            "photography",
            text=f"{row.name} {row.room_id or ''}".strip(),
            venue_id=row.room_id or "",
        )
        return {"success": True, **_capture_summary(row)}
    except Exception as e:
        try:
            os.remove(path)
        except OSError:
            pass
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save capture: {str(e)[:100]}")
    finally:
        db.close()


@app.get(
    "/api/captures/{capture_id}/image",
    tags=["captures"],
    summary="Stream one private world capture PNG",
)
def capture_image(
    capture_id: str,
    auth_user_id: str = Depends(get_current_user),
):
    db = database.get_db_session()
    try:
        row = db.query(database.Captures).filter_by(
            user_id=auth_user_id, capture_id=capture_id
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Capture not found")
        path = os.path.join(_capture_user_dir(auth_user_id), row.filename)
        if not os.path.isfile(path):
            raise HTTPException(status_code=404, detail="Capture image is missing")
        return FileResponse(
            path,
            media_type="image/png",
            filename=f"{row.name or 'capture'}.png",
            headers={"Cache-Control": "no-store, private", "Vary": "Authorization"},
        )
    finally:
        db.close()


@app.delete(
    "/api/captures/{capture_id}",
    tags=["captures"],
    summary="Delete one of the signed-in user's world captures",
)
def capture_delete(
    capture_id: str,
    request: Request,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot delete captures while visiting a host home")
    db = database.get_db_session()
    try:
        row = db.query(database.Captures).filter_by(
            user_id=auth_user_id, capture_id=capture_id
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Capture not found")
        path = os.path.join(_capture_user_dir(auth_user_id), row.filename)
        db.delete(row)
        db.commit()
        try:
            os.remove(path)
        except OSError:
            logger.warning("Capture metadata deleted but image file was missing: %s", path)
        return {"success": True, "capture_id": capture_id}
    finally:
        db.close()


# ── Extracted to app/routes_communities.py (registered below via include_router) ──
# ── Personal identity and in-world inhabitants ────────────────────────────────

NPC_CATALOG = [
    {
        "npc_id": "lumi", "name": "Lumi", "role": "gardener", "color": "#6fbf73",
        "schedule": [
            {"hour": 6, "room_id": "garden", "activity": "watering the plants", "offset": [1.2, 0, 0.8], "dialogue": "Good morning. The garden is waking up."},
            {"hour": 12, "room_id": "courtyard", "activity": "resting in the shade", "offset": [-0.8, 0, 0.7], "dialogue": "It is a lovely day for a walk outside."},
            {"hour": 18, "room_id": "garden", "activity": "closing the greenhouse", "offset": [0.9, 0, -0.7], "dialogue": "The flowers will sleep well tonight."},
            {"hour": 22, "room_id": "hallway", "activity": "heading home", "offset": [0.4, 0, 0.5], "dialogue": "I am heading in. See you tomorrow."},
        ],
    },
    {
        "npc_id": "orin", "name": "Orin", "role": "reader", "color": "#7aa2f7",
        "schedule": [
            {"hour": 7, "room_id": "kitchen", "activity": "making tea", "offset": [-0.7, 0, 0.4], "dialogue": "There is always time for tea."},
            {"hour": 11, "room_id": "study", "activity": "reading by the window", "offset": [0.6, 0, -0.5], "dialogue": "I found a wonderful book for you."},
            {"hour": 16, "room_id": "living_room", "activity": "listening to music", "offset": [-0.9, 0, 0.6], "dialogue": "This album suits the afternoon."},
            {"hour": 21, "room_id": "study", "activity": "putting books away", "offset": [0.3, 0, 0.8], "dialogue": "I will leave the light on for you."},
        ],
    },
    {
        "npc_id": "mia", "name": "Mia", "role": "maker", "color": "#e0a96d",
        "schedule": [
            {"hour": 8, "room_id": "studio", "activity": "sketching designs", "offset": [0.8, 0, 0.6], "dialogue": "Every design starts with a small sketch."},
            {"hour": 14, "room_id": "wardrobe", "activity": "organising fabric samples", "offset": [-0.6, 0, 0.5], "dialogue": "Your wardrobe has such interesting pieces."},
            {"hour": 19, "room_id": "studio", "activity": "arranging the display case", "offset": [0.4, 0, -0.6], "dialogue": "I saved a place for your newest creation."},
        ],
    },
    {
        "npc_id": "sora", "name": "Sora", "role": "shop_assistant", "color": "#f59e8b",
        "shop_role": "shop_assistant", "shop_hours": {"opens": 9, "closes": 21},
        "schedule": [
            {"hour": 9, "room_id": "living_room", "activity": "preparing the display", "offset": [0.5, 0, 0.3], "dialogue": "Welcome in. I can help you find what you need."},
            {"hour": 13, "room_id": "hallway", "activity": "guiding visitors", "offset": [-0.4, 0, 0.8], "dialogue": "Looking for something specific? I can point you there."},
            {"hour": 17, "room_id": "living_room", "activity": "restocking shelves", "offset": [0.7, 0, -0.4], "dialogue": "Fresh arrivals are in. Take your time browsing."},
        ],
    },
    {
        "npc_id": "theo", "name": "Theo", "role": "visitor", "color": "#8bd3c7",
        "shop_role": "shopper", "shop_hours": {"opens": 9, "closes": 21},
        "schedule": [
            {"hour": 10, "room_id": "courtyard", "activity": "sightseeing", "offset": [0.2, 0, 1.0], "dialogue": "This neighbourhood has a great vibe."},
            {"hour": 15, "room_id": "garden", "activity": "taking photos", "offset": [-1.0, 0, 0.2], "dialogue": "I had to stop and look around. It's peaceful here."},
            {"hour": 20, "room_id": "hallway", "activity": "heading out", "offset": [0.1, 0, -0.9], "dialogue": "Thanks for having me around. See you next time."},
        ],
    },
    {
        "npc_id": "noor", "name": "Noor", "role": "barista", "color": "#c49a6c",
        "shop_role": "barista", "shop_hours": {"opens": 7, "closes": 19},
        "schedule": [
            {"hour": 7, "room_id": "kitchen", "activity": "opening the cafe counter", "offset": [0.9, 0, -0.2], "dialogue": "Fresh coffee is on. Want a recommendation?"},
            {"hour": 12, "room_id": "living_room", "activity": "serving lunch guests", "offset": [0.3, 0, 0.9], "dialogue": "Today's special is calm and cozy."},
            {"hour": 18, "room_id": "kitchen", "activity": "cleaning up", "offset": [-0.2, 0, 0.6], "dialogue": "Last cups for the day, then I tidy up."},
        ],
    },
    {
        "npc_id": "juno", "name": "Juno", "role": "shop_keeper", "color": "#f2c94c",
        "shop_role": "shopkeeper", "shop_hours": {"opens": 9, "closes": 20},
        "schedule": [
            {"hour": 9, "room_id": "studio", "activity": "arranging products", "offset": [-0.8, 0, 0.1], "dialogue": "New items are on display. I can help you compare them."},
            {"hour": 14, "room_id": "wardrobe", "activity": "assisting shoppers", "offset": [0.2, 0, -0.8], "dialogue": "Looking for style or function? I can suggest both."},
            {"hour": 20, "room_id": "studio", "activity": "closing the register", "offset": [0.6, 0, 0.4], "dialogue": "Register closed, but you can still browse tomorrow."},
        ],
    },
]


class NpcEnabledBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    enabled: bool = True


# Personas are static character data; the relationship to the *user* is per-user state.
NPC_PERSONAS = {
    "lumi": {
        "traits": ["gentle", "observant", "patient"],
        "personality": {"warmth": 0.9, "curiosity": 0.5, "formality": 0.3, "energy": 0.6},
        "interests": ["the garden", "the weather", "quiet mornings", "herb cuttings"],
        "relationships": {
            "orin": "Orin|an old friend from the reading circle",
            "mia": "Mia|she supplies the flowers for the studio",
            "noor": "Noor|she brings me tea on long afternoons",
        },
    },
    "orin": {
        "traits": ["thoughtful", "curious", "dry-witted"],
        "personality": {"warmth": 0.7, "curiosity": 0.9, "formality": 0.5, "energy": 0.4},
        "interests": ["books", "tea", "rainy days", "vinyl records"],
        "relationships": {
            "lumi": "Lumi|an old friend from the reading circle",
            "mia": "Mia|she borrows my art books and never returns them on time",
        },
    },
    "mia": {
        "traits": ["energetic", "perfectionist", "warm"],
        "personality": {"warmth": 0.8, "curiosity": 0.7, "formality": 0.2, "energy": 0.9},
        "interests": ["fabric", "colour", "design sketches", "handmade gifts"],
        "relationships": {
            "juno": "Juno|we trade materials more often than we trade stories",
            "sora": "Sora|she models my new pieces when I finish them",
        },
    },
    "sora": {
        "traits": ["chatty", "helpful", "stylish"],
        "personality": {"warmth": 0.9, "curiosity": 0.6, "formality": 0.4, "energy": 0.8},
        "interests": ["new arrivals", "shoes", "accessories", "mall events"],
        "relationships": {
            "juno": "Juno|she runs the shop and keeps us all in order",
            "noor": "Noor|we share lunch breaks when the shops are quiet",
        },
    },
    "theo": {
        "traits": ["curious", "easygoing", "camera-happy"],
        "personality": {"warmth": 0.7, "curiosity": 0.9, "formality": 0.2, "energy": 0.7},
        "interests": ["photography", "street food", "hidden corners", "architecture"],
        "relationships": {
            "noor": "Noor|I am a regular at the café counter",
        },
    },
    "noor": {
        "traits": ["calm", "warm", "witty"],
        "personality": {"warmth": 0.9, "curiosity": 0.4, "formality": 0.3, "energy": 0.6},
        "interests": ["coffee", "rainy afternoons", "pastries", "quiet corners"],
        "relationships": {
            "lumi": "Lumi|she grows the herbs I use behind the counter",
            "theo": "Theo|he orders the same thing and pretends it is a surprise",
        },
    },
    "juno": {
        "traits": ["sharp", "playful", "businesslike"],
        "personality": {"warmth": 0.7, "curiosity": 0.6, "formality": 0.6, "energy": 0.7},
        "interests": ["displays", "pricing", "collectors", "window design"],
        "relationships": {
            "mia": "Mia|my favourite local maker",
            "sora": "Sora|my best shop assistant",
        },
    },
}
for _npc in NPC_CATALOG:
    _npc.update(NPC_PERSONAS.get(_npc["npc_id"], {}))
del _npc


def _npc_state_row(db: Any, user_id: str, npc_id: str) -> Any:
    row = db.query(database.NpcStates).filter_by(user_id=user_id, npc_id=npc_id).first()
    if row is None:
        row = database.NpcStates(user_id=user_id, npc_id=npc_id, enabled=True, interaction_count=0)
        db.add(row)
    elif row.interaction_count is None:
        row.interaction_count = 0
    return row


def _npc_schedule_entry(npc: Dict[str, Any], hour: float) -> Dict[str, Any]:
    schedule = sorted(npc["schedule"], key=lambda entry: entry["hour"])
    current = schedule[0]
    for entry in schedule:
        if entry["hour"] <= hour:
            current = entry
    return current


def _npc_history(row: Any) -> list[Dict[str, Any]]:
    raw = getattr(row, "dialogue_history", None)
    if isinstance(raw, list):
        entries = raw
    else:
        try:
            entries = json.loads(raw or "[]")
        except (TypeError, ValueError):
            entries = []
    return [entry for entry in entries if isinstance(entry, dict)][-20:]


def _npc_topics(row: Any) -> list[str]:
    raw = getattr(row, "topics", None)
    if isinstance(raw, list):
        return [str(item) for item in raw][-6:]
    try:
        parsed = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return [str(item) for item in parsed][-6:] if isinstance(parsed, list) else []


@app.get("/api/identity/avatar", tags=["identity"], summary="Restore the signed-in user's avatar identity")
def avatar_profile_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = db.query(database.AvatarProfiles).filter_by(user_id=auth_user_id).first()
        if row is None:
            return {
                "saved": False, "display_name": "", "avatar_type": "human",
                "primary_color": "#6c5ce7", "secondary_color": "#a29bfe",
                "full_body_image": None, "has_full_body_image": False,
                "model_spec": None, "generation_status": "none",
                "model_format": avatar_generation.MODEL_FORMAT, "generated_at": None,
                "reconstruction": avatar_reconstruction.provider_status(),
                "consent": avatar_store.consent_payload(db, auth_user_id, avatar_reconstruction.CONSENT_VERSION),
                "estimated_regions": [],
            }
        spec = avatar_generation.normalize_spec(row.model_spec)
        return {
            "saved": True, "display_name": row.display_name, "avatar_type": row.avatar_type,
            "primary_color": row.primary_color, "secondary_color": row.secondary_color,
            "full_body_image": row.full_body_image, "has_full_body_image": bool(row.full_body_image),
            "model_spec": spec,
            "generation_status": row.generation_status or ("ready" if spec else "none"),
            "model_format": row.model_format or avatar_generation.MODEL_FORMAT,
            "generated_at": row.generated_at.isoformat() if getattr(row, "generated_at", None) else None,
            "reconstruction": avatar_reconstruction.provider_status(),
            "consent": avatar_store.consent_payload(db, auth_user_id, avatar_reconstruction.CONSENT_VERSION),
            "estimated_regions": (spec or {}).get("estimated_regions") if isinstance(spec, dict) else [],
            "fidelity": (spec or {}).get("fidelity") if isinstance(spec, dict) else None,
            "raw_photo_retained": bool(avatar_store.read_raw_photo(auth_user_id) is not None),
        }
    finally:
        db.close()


def _validate_full_body_image_data_url(value: str | None) -> str | None:
    if value is None:
        return None
    v = value.strip()
    if not v:
        return None
    if not v.startswith("data:image/") or ";base64," not in v[:64].lower():
        raise HTTPException(status_code=422, detail="full_body_image must be a base64 data image URL")
    header, b64 = v.split(",", 1)
    mime = header[5:].split(";", 1)[0].lower().strip()
    if mime not in {"image/png", "image/jpeg", "image/webp"}:
        raise HTTPException(status_code=422, detail="full_body_image must be PNG, JPEG or WEBP")
    try:
        raw = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=422, detail="full_body_image has invalid base64 data")
    if len(raw) < 64 or len(raw) > 5 * 1024 * 1024:
        raise HTTPException(status_code=422, detail="full_body_image must be between 64 bytes and 5 MB")
    png = raw.startswith(b"\x89PNG\r\n\x1a\n")
    jpeg = raw.startswith(b"\xff\xd8\xff")
    webp = raw.startswith(b"RIFF") and raw[8:12] == b"WEBP"
    if not (png or jpeg or webp):
        raise HTTPException(status_code=422, detail="full_body_image must be a valid PNG, JPEG or WEBP")
    return v


@app.put("/api/identity/avatar", tags=["identity"], summary="Save the signed-in user's avatar identity")
def avatar_profile_put(body: AvatarProfileBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot modify avatar while visiting another home")
    db = database.get_db_session()
    try:
        row = db.query(database.AvatarProfiles).filter_by(user_id=auth_user_id).first()
        if row is None:
            row = database.AvatarProfiles(user_id=auth_user_id)
            db.add(row)
        row.display_name = body.display_name.strip()
        row.avatar_type = body.avatar_type
        row.primary_color = body.primary_color.lower()
        row.secondary_color = body.secondary_color.lower()
        if body.full_body_image is not None:
            row.full_body_image = _validate_full_body_image_data_url(body.full_body_image)
        db.commit()
        if body.full_body_image:
            try:
                _generate_and_store_avatar(db, auth_user_id, row.full_body_image)
            except Exception:
                # Identity still saves; generation status is reported honestly.
                row.generation_status = "failed"
                db.commit()
        _record_activity(auth_user_id, "avatar_customised", {"avatar_type": row.avatar_type}, db=db)
        spec = avatar_generation.normalize_spec(row.model_spec)
        return {
            "success": True, "display_name": row.display_name, "avatar_type": row.avatar_type,
            "primary_color": row.primary_color, "secondary_color": row.secondary_color,
            "full_body_image": row.full_body_image, "has_full_body_image": bool(row.full_body_image),
            "model_spec": spec, "generation_status": row.generation_status or "none",
            "model_format": row.model_format or avatar_generation.MODEL_FORMAT,
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save avatar: {str(e)[:100]}")
    finally:
        db.close()


def _generate_and_store_avatar(db, user_id: str, image_data_url: str) -> Dict[str, Any]:
    """Generate a photo-derived parametric spec and persist it for one user."""
    spec = avatar_generation.generate_avatar_spec(image_data_url, seed=user_id)
    row = db.query(database.AvatarProfiles).filter_by(user_id=user_id).first()
    if row is None:
        row = database.AvatarProfiles(user_id=user_id)
        db.add(row)
    previous = avatar_generation.normalize_spec(row.model_spec)
    if previous and previous.get("glb_url"):
        spec = avatar_generation.with_glb_url(spec, previous["glb_url"], user_id)  # a regenerated photo spec keeps an uploaded GLB
    row.model_spec = json.dumps(spec, sort_keys=True)
    row.generation_status = avatar_generation.GENERATION_STATUS
    row.model_format = avatar_generation.MODEL_FORMAT
    row.generated_at = datetime.now(timezone.utc)
    palette = spec.get("palette") if isinstance(spec.get("palette"), dict) else {}
    if isinstance(palette.get("top"), str) and palette["top"].startswith("#"):
        row.primary_color = palette["top"]
    if isinstance(palette.get("accent"), str) and palette["accent"].startswith("#"):
        row.secondary_color = palette["accent"]
    db.commit()
    _record_activity(user_id, "avatar_generated", {
        "method": spec.get("method"), "model_format": spec.get("model_format"),
    }, db=db)
    return spec


@app.post("/api/avatar/generate", tags=["identity"], summary="Generate a 3D humanoid avatar from the user's photograph")
def avatar_generate(body: AvatarGenerateBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot generate avatar while visiting another home")
    """Analyse a photograph into a versioned 3D model spec.

    Honest scope: this derives colours and proportions and builds a genuine
    stylised humanoid mesh. It is not photogrammetry or a biometric
    reconstruction; the response carries explicit limitations.
    """
    db = database.get_db_session()
    try:
        row = db.query(database.AvatarProfiles).filter_by(user_id=auth_user_id).first()
        image = body.full_body_image or (row.full_body_image if row is not None else None)
        if not image:
            raise HTTPException(status_code=422, detail="Upload a full-body photograph before generating an avatar")
        validated = _validate_full_body_image_data_url(image)
        if validated is None:
            raise HTTPException(status_code=422, detail="Upload a valid photograph before generating an avatar")
        if row is None:
            row = database.AvatarProfiles(user_id=auth_user_id)
            db.add(row)
        if body.full_body_image:
            row.full_body_image = validated
            db.commit()
        spec = _generate_and_store_avatar(db, auth_user_id, validated)
        return {
            "success": True,
            "generation_status": avatar_generation.GENERATION_STATUS,
            "model_format": avatar_generation.MODEL_FORMAT,
            "model_spec": spec,
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Avatar generation failed: {str(exc)[:120]}")
    finally:
        db.close()


@app.get("/api/avatar/model", tags=["identity"], summary="The signed-in user's generated 3D avatar model spec")
def avatar_model_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = db.query(database.AvatarProfiles).filter_by(user_id=auth_user_id).first()
        if row is None:
            return {"saved": False, "generation_status": "none", "model_spec": None,
                    "model_format": avatar_generation.MODEL_FORMAT}
        spec = avatar_generation.normalize_spec(row.model_spec)
        return {
            "saved": True,
            "generation_status": row.generation_status or ("ready" if spec else "none"),
            "model_spec": spec,
            "model_format": row.model_format or avatar_generation.MODEL_FORMAT,
            "generated_at": row.generated_at.isoformat() if getattr(row, "generated_at", None) else None,
            "has_full_body_image": bool(row.full_body_image),
        }
    finally:
        db.close()


@app.put("/api/avatar/model", tags=["identity"], summary="Save hand-edited avatar proportions, skin and hair")
def avatar_model_put(body: AvatarModelBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Persist manual Avatar Studio edits to the same spec the world renders.

    The gateway canonicalises the spec (ranges, colours, provenance and a
    server-side fingerprint) and preserves any uploaded GLB, so a reload or a
    second device draws the body the player actually edited. Photo-derived
    provenance is kept when a generated spec already exists.
    """
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot modify avatar while visiting another home")
    db = database.get_db_session()
    try:
        row = db.query(database.AvatarProfiles).filter_by(user_id=auth_user_id).first()
        if row is None:
            row = database.AvatarProfiles(user_id=auth_user_id)
            db.add(row)
        existing = avatar_generation.normalize_spec(row.model_spec)
        spec = avatar_generation.canonical_manual_spec(body.model_spec, existing, auth_user_id)
        if spec is None:
            raise HTTPException(status_code=422, detail="model_spec must be an orvyne.avatar/1 spec with palette, body, hair and outfit sections")
        row.model_spec = json.dumps(spec, sort_keys=True)
        if not row.generation_status or row.generation_status == "none":
            row.generation_status = avatar_generation.GENERATION_STATUS
        if not row.model_format:
            row.model_format = spec["model_format"]
        palette = spec.get("palette") if isinstance(spec.get("palette"), dict) else {}
        if isinstance(palette.get("top"), str) and palette["top"].startswith("#"):
            row.primary_color = palette["top"]
        if isinstance(palette.get("accent"), str) and palette["accent"].startswith("#"):
            row.secondary_color = palette["accent"]
        db.commit()
        _record_activity(auth_user_id, "avatar_customised", {"manual": True}, db=db)
        return {"success": True, "model_spec": spec}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save avatar model: {str(e)[:100]}")
    finally:
        db.close()


class AvatarGlbBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    glb_url: str | None = None


@app.put("/api/avatar/glb", tags=["identity"], summary="Use (or remove) an uploaded GLB as the avatar body")
def avatar_glb_put(body: AvatarGlbBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Store a GLB reference on the avatar spec. The browser verifies the skeleton before drawing it and falls back to
    the built-in body if it is unusable; the gateway only validates the URL shape."""
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot modify avatar while visiting another home")
    try:
        url = avatar_generation.validate_glb_url(body.glb_url) if body.glb_url else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    db = database.get_db_session()
    try:
        row = db.query(database.AvatarProfiles).filter_by(user_id=auth_user_id).first()
        if row is None:
            row = database.AvatarProfiles(user_id=auth_user_id)
            db.add(row)
        spec = avatar_generation.with_glb_url(avatar_generation.normalize_spec(row.model_spec), url, auth_user_id)
        row.model_spec = json.dumps(spec, sort_keys=True)
        if not row.generation_status or row.generation_status == "none":
            row.generation_status = avatar_generation.GENERATION_STATUS
        if not row.model_format:
            row.model_format = avatar_generation.MODEL_FORMAT
        db.commit()
        _record_activity(auth_user_id, "avatar_customised", {"glb": bool(url)}, db=db)
        return {"success": True, "model_spec": spec, "has_glb": bool(url)}
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save GLB avatar: {str(e)[:100]}")
    finally:
        db.close()


def _avatar_recon_error(exc: Exception) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    status_code = getattr(exc, "status_code", None)
    detail = getattr(exc, "detail", None)
    if status_code is not None and detail is not None:
        return HTTPException(status_code=int(status_code), detail=str(detail))
    if isinstance(exc, HTTPException):
        return exc
    logger.exception("avatar reconstruction failed")
    return HTTPException(status_code=500, detail="Avatar reconstruction failed; your previous avatar was kept")


@app.post("/api/avatar/reconstruct", tags=["identity"], summary="Reconstruct a rigged photo-replica avatar on CPU")
@limiter.limit("5/minute")
def avatar_reconstruct(
    request: Request, response: Response, body: AvatarReconstructBody, auth_user_id: str = Depends(get_current_user)
) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot reconstruct avatar while visiting another home")
    if body.consent is not True:
        raise HTTPException(status_code=422, detail="Explicit consent is required before processing a photo of yourself")
    image = body.full_body_image
    if not image:
        raise HTTPException(status_code=422, detail="Upload or capture a full-body photograph before reconstruction")
    validated = _validate_full_body_image_data_url(image)
    if validated is None:
        raise HTTPException(status_code=422, detail="Upload a valid photograph before reconstruction")
    try:
        result = avatar_reconstruction.reconstruct(
            auth_user_id,
            validated,
            True,
            body.subject_hint,
            provider_key="cpu",
            keep_raw_photo=bool(body.keep_raw_photo),
        )
    except Exception as exc:
        raise _avatar_recon_error(exc) from exc
    if result.get("avatar_saved"):
        _record_activity(auth_user_id, "avatar_reconstructed", {
            "provider": result.get("provider"), "version": result.get("version"),
            "raw_photo_retained": bool(body.keep_raw_photo),
        })
    return result


@app.get("/api/avatar/consent", tags=["identity"], summary="Current photo-processing consent status")
def avatar_consent_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        payload = avatar_store.consent_payload(db, auth_user_id, avatar_reconstruction.CONSENT_VERSION)
        payload["consent_version_available"] = avatar_reconstruction.CONSENT_VERSION
        payload["raw_photo_retained"] = bool(avatar_store.read_raw_photo(auth_user_id) is not None)
        return payload
    finally:
        db.close()


@app.put("/api/avatar/consent", tags=["identity"], summary="Record explicit consent for photo reconstruction")
def avatar_consent_put(body: AvatarConsentBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot change avatar consent while visiting another home")
    if body.accepted is not True:
        raise HTTPException(status_code=422, detail="Consent must be accepted explicitly")
    db = database.get_db_session()
    try:
        avatar_store.record_consent(db, auth_user_id, avatar_reconstruction.CONSENT_VERSION, bool(body.keep_raw_photo))
        return avatar_store.consent_payload(db, auth_user_id, avatar_reconstruction.CONSENT_VERSION)
    finally:
        db.close()


@app.put("/api/avatar/adjust", tags=["identity"], summary="Fine-tune the reconstructed avatar while keeping the photo replica base")
def avatar_adjust(body: AvatarAdjustBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot adjust avatar while visiting another home")
    db = database.get_db_session()
    try:
        row = db.query(database.AvatarProfiles).filter_by(user_id=auth_user_id).first()
        if row is None:
            raise HTTPException(status_code=404, detail="No avatar to adjust")
        existing = avatar_generation.normalize_spec(row.model_spec)
        if not existing:
            raise HTTPException(status_code=404, detail="No avatar to adjust")
        spec = avatar_generation.canonical_manual_spec(body.model_spec, existing, auth_user_id)
        if spec is None:
            raise HTTPException(status_code=422, detail="model_spec must be an orvyne.avatar/1 spec with palette, body, hair and outfit sections")
        row.model_spec = json.dumps(spec, sort_keys=True)
        db.commit()
        versions = db.query(database.AvatarVersions).filter_by(user_id=auth_user_id, active=True).first()
        if versions is not None:
            versions.spec = json.dumps(spec, sort_keys=True)
            db.commit()
        _record_activity(auth_user_id, "avatar_adjusted", {"has_glb": bool(spec.get("glb_url"))}, db=db)
        return {"success": True, "model_spec": spec, "generation_status": row.generation_status or "ready"}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@app.post("/api/avatar/reset", tags=["identity"], summary="Reset fine-tuning back to the original reconstructed photo replica")
def avatar_reset(request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot reset avatar while visiting another home")
    db = database.get_db_session()
    try:
        vrow = db.query(database.AvatarVersions).filter_by(user_id=auth_user_id).order_by(database.AvatarVersions.version.asc()).first()
        if vrow is None:
            raise HTTPException(status_code=404, detail="No reconstructed avatar to reset")
        spec = json.loads(vrow.base_spec or vrow.spec)
        row = db.query(database.AvatarProfiles).filter_by(user_id=auth_user_id).first()
        if row is None:
            row = database.AvatarProfiles(user_id=auth_user_id)
            db.add(row)
        row.model_spec = json.dumps(spec, sort_keys=True)
        row.model_format = "reconstruction-glb-v1"
        row.generation_status = "ready"
        active = db.query(database.AvatarVersions).filter_by(user_id=auth_user_id, active=True).first()
        if active is not None:
            active.spec = json.dumps(spec, sort_keys=True)
        db.commit()
        return {"success": True, "model_spec": spec, "generation_status": "ready"}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@app.get("/api/avatar/versions", tags=["identity"], summary="List stored avatar reconstruction versions")
def avatar_versions_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"versions": avatar_store.list_versions(db, auth_user_id), "max_kept": avatar_store.MAX_VERSIONS_KEPT}
    finally:
        db.close()


@app.post("/api/avatar/versions/{version}/rollback", tags=["identity"], summary="Roll back to a stored avatar version")
def avatar_version_rollback(version: int, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot roll back avatar while visiting another home")
    db = database.get_db_session()
    try:
        result = avatar_store.rollback(db, auth_user_id, version)
        if result is None:
            raise HTTPException(status_code=404, detail="Avatar version not found")
        return {"success": True, **result}
    finally:
        db.close()


@app.get("/api/avatar/photo", tags=["identity"], summary="Download your own retained source photograph")
def avatar_photo_get(auth_user_id: str = Depends(get_current_user)) -> Response:
    raw = avatar_store.read_raw_photo(auth_user_id)
    if raw is None:
        raise HTTPException(status_code=404, detail="No retained source photograph")
    return Response(content=raw, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.delete("/api/avatar/photo", tags=["identity"], summary="Delete your retained source photograph")
def avatar_photo_delete(request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot delete avatar photo while visiting another home")
    removed = avatar_store.delete_raw_photo(auth_user_id)
    db = database.get_db_session()
    try:
        row = db.query(database.AvatarConsents).filter_by(user_id=auth_user_id).first()
        if row is not None:
            row.keep_raw_photo = False
            db.commit()
    finally:
        db.close()
    return {"deleted": removed, "raw_photo_retained": False}


@app.delete("/api/avatar", tags=["identity"], summary="Permanently delete your avatar, source photo and derived assets")
def avatar_delete(request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot delete avatar while visiting another home")
    db = database.get_db_session()
    try:
        result = avatar_store.delete_all_for_user(db, auth_user_id)
        _record_activity(auth_user_id, "avatar_deleted", {}, db=db)
        return result
    finally:
        db.close()


@app.get("/api/avatar/assets/{asset_id}.glb", tags=["avatar-public"], summary="Public render-only GLB for a reconstructed avatar")
def avatar_public_asset(asset_id: str) -> Response:
    """Opaque-id render asset: no owner data, no listing, no raw photo access."""
    path = avatar_store.public_glb_path(asset_id)
    if path is None:
        raise HTTPException(status_code=404, detail="Avatar asset not found")
    return Response(
        content=path.read_bytes(),
        media_type="model/gltf-binary",
        headers={"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )


@app.get("/api/avatar/readiness", tags=["identity"], summary="Avatar reconstruction capability and limitations")
def avatar_readiness_get() -> Dict[str, Any]:
    return avatar_reconstruction.provider_status()


def _house_assignment_payload(row) -> Dict[str, Any]:
    lot = home_generation.assign_lot(row.user_id)
    return {
        "user_id": row.user_id,
        "lot_index": row.lot_index,
        "street": row.street,
        "address": row.address,
        "house_seed": row.house_seed,
        "source": row.source,
        "lot_count": lot["lot_count"],
        "neighbours": lot["neighbours"],
        "detail": row.detail or {},
    }


def _ensure_house_assignment(db, user_id: str) -> Dict[str, Any]:
    row = db.query(database.HouseAssignments).filter_by(user_id=user_id).first()
    if row is None:
        lot = home_generation.assign_lot(user_id)
        row = database.HouseAssignments(
            user_id=user_id,
            lot_index=lot["lot_index"],
            street=lot["street"],
            address=lot["address"],
            house_seed=lot["house_seed"],
            source="starter",
            detail={"lot_count": lot["lot_count"]},
        )
        db.add(row)
        db.commit()
    return _house_assignment_payload(row)


@app.get("/api/home/assignment", tags=["home"], summary="The signed-in user's persistent residential lot")
def home_assignment_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return _ensure_house_assignment(db, auth_user_id)
    finally:
        db.close()


@app.get("/api/home/starter", tags=["home"], summary="Deterministic starter home when no BATISSE floor plan exists")
def home_starter_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Return a persistent, walkable starter home and the user's lot.

    This is explicitly a fallback: upload a floor plan through BATISSE to
    replace it with a floor-plan-derived home.
    """
    db = database.get_db_session()
    try:
        assignment = _ensure_house_assignment(db, auth_user_id)
        geometry = home_generation.starter_geometry(auth_user_id)
        return {
            "ready_for_3d": True,
            "source": "starter-fallback",
            "caveat": geometry["caveat"],
            "geometry": geometry,
            "assignment": assignment,
        }
    finally:
        db.close()


@app.get("/api/home/starter/for/{host_user_id}", tags=["home"], summary="View a host's starter home if allowed")
def home_starter_for_host(host_user_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Return a host's starter home only when social home access allows it."""
    if host_user_id == auth_user_id:
        return home_starter_get(auth_user_id)
    db = database.get_db_session()
    try:
        if _is_blocked(db, auth_user_id, host_user_id):
            raise HTTPException(status_code=403, detail="Access denied")
        has_active = db.query(database.HomeVisitSession).filter(
            database.HomeVisitSession.host_user_id == host_user_id,
            database.HomeVisitSession.visitor_user_id == auth_user_id,
            database.HomeVisitSession.status == "active",
        ).first() is not None
        if not _home_visit_allowed(db, host_user_id, auth_user_id, has_accepted_invite=has_active):
            raise HTTPException(status_code=403, detail="You do not have permission to visit this home")
        assignment = _ensure_house_assignment(db, host_user_id)
        geometry = home_generation.starter_geometry(host_user_id)
        return {
            "ready_for_3d": True,
            "source": "starter-fallback",
            "caveat": geometry["caveat"],
            "geometry": geometry,
            "assignment": assignment,
            "visiting_host_id": host_user_id,
        }
    finally:
        db.close()


_AVATAR_OUTFIT_SLOTS = {
    "top", "outer", "dress", "bottom", "shoes", "bag",
    "necklace", "ring", "earrings", "bracelet",
}


def _equipped_item_payload(row: Any) -> Dict[str, Any]:
    return {
        "slot": row.slot,
        "source": row.source,
        "item_id": row.item_id,
        "name": row.name,
        "category": row.category,
        "color": row.color,
        "preview_url": row.preview_url,
        "asset_url": row.asset_url,
        "metadata": row.detail or {},
    }


@app.get("/api/identity/appearance", tags=["identity"], summary="Canonical avatar appearance (avatar + equipped items, one render model)")
def avatar_appearance_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """The single appearance spec used by the local avatar, remote players and presence.

    Reads the durable avatar profile and equipped records; it never rebuilds
    ownership from separate wardrobe/catalogue copies.
    """
    db = database.get_db_session()
    try:
        return appearance_service.resolve_appearance(db, auth_user_id)
    finally:
        db.close()


@app.get("/api/identity/outfit", response_model=AvatarOutfitResponse, tags=["identity"], summary="Restore the signed-in user's worn clothing and jewellery")
def avatar_outfit_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.AvatarEquippedItems).filter_by(user_id=auth_user_id).all()
        rows.sort(key=lambda row: (row.slot, row.id or 0))
        return {"saved": bool(rows), "items": [_equipped_item_payload(row) for row in rows]}
    finally:
        db.close()


@app.put("/api/identity/outfit", response_model=AvatarOutfitResponse, tags=["identity"], summary="Save the signed-in user's worn clothing and jewellery")
def avatar_outfit_put(body: AvatarOutfitBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot modify outfit while visiting another home")
    db = database.get_db_session()
    try:
        # Priority 3 ownership truth: a VELARIS catalogue piece may only be
        # worn by its owner. Custom/starter/WYA ids are not catalogue-gated.
        velaris_catalogue.assert_catalogue_ownership(
            db, auth_user_id, [item.model_dump() for item in body.items]
        )
        inventory_service.assert_gateway_ownership(
            db, auth_user_id, [item.model_dump() for item in body.items]
        )
    except mall.MallError as error:
        db.rollback()
        _raise_mall_error(error)
    finally:
        db.close()
    db = database.get_db_session()
    try:
        db.query(database.AvatarEquippedItems).filter_by(user_id=auth_user_id).delete(synchronize_session=False)
        for item in body.items:
            values = item.model_dump()
            detail = values.pop("metadata")
            db.add(database.AvatarEquippedItems(user_id=auth_user_id, detail=detail, **values))
        db.commit()
        _record_activity(auth_user_id, "avatar_outfit_updated", {"items": len(body.items)}, db=db,
                         dedupe_key=_activity_dedupe("avatar_outfit_updated", sorted(
                             (item.slot, item.item_id) for item in body.items
                         )))
        return {"saved": bool(body.items), "items": [item.model_dump() for item in body.items]}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save outfit: {str(e)[:100]}")
    finally:
        db.close()


@app.delete("/api/identity/outfit/{slot}", tags=["identity"], summary="Remove one worn clothing or jewellery slot")
def avatar_outfit_delete(slot: str, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot modify outfit while visiting another home")
    if slot not in _AVATAR_OUTFIT_SLOTS:
        raise HTTPException(status_code=422, detail="Unknown avatar outfit slot")
    db = database.get_db_session()
    try:
        deleted = db.query(database.AvatarEquippedItems).filter_by(user_id=auth_user_id, slot=slot).delete(synchronize_session=False)
        db.commit()
        if deleted:
            _record_activity(auth_user_id, "avatar_outfit_cleared", {"slot": slot}, db=db)
        return {"success": True, "slot": slot, "removed": bool(deleted)}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to clear outfit slot: {str(e)[:100]}")
    finally:
        db.close()


class GarmentWearBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    item_id: str = Field(min_length=1, max_length=255)
    count_delta: int = Field(default=1, ge=1, le=10000)
    last_worn_at: Optional[str] = Field(default=None, max_length=64)


def _wear_log_payload(db: Any, user_id: str) -> Dict[str, Any]:
    rows = db.query(database.GarmentWears).filter_by(user_id=user_id).all()
    return {
        row.item_id: {"count": int(row.count or 0), "lastWornAt": row.last_worn_at or ""}
        for row in rows
    }


@app.get("/api/identity/wear", tags=["identity"], summary="Restore the signed-in user's garment wear history")
def garment_wear_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"items": _wear_log_payload(db, auth_user_id)}
    finally:
        db.close()


@app.post("/api/identity/wear", tags=["identity"], summary="Record wears of a garment equipped on the avatar")
def garment_wear_post(body: GarmentWearBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot record wears while visiting another home")
    db = database.get_db_session()
    try:
        row = db.query(database.GarmentWears).filter_by(user_id=auth_user_id, item_id=body.item_id).first()
        if row is None:
            row = database.GarmentWears(user_id=auth_user_id, item_id=body.item_id, count=0)
            db.add(row)
        row.count = int(row.count or 0) + body.count_delta
        if body.last_worn_at:
            row.last_worn_at = body.last_worn_at
        db.commit()
        return {
            "item_id": body.item_id,
            "count": row.count,
            "lastWornAt": row.last_worn_at or "",
            "items": _wear_log_payload(db, auth_user_id),
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to record garment wear: {str(e)[:100]}")
    finally:
        db.close()


@app.get("/api/identity/progress", tags=["identity"], summary="Private activity history and creativity progression")
def identity_progress(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        world = db.query(database.WorldStates).filter_by(user_id=auth_user_id).first()
        counts = {
            "rooms_discovered": len({str(room) for room in (world.visited_rooms or [])}) if world else 0,
            "furniture_placed": db.query(database.FurnitureSaves).filter_by(user_id=auth_user_id).count(),
            "saved_spaces": db.query(database.DesignCollections).filter_by(user_id=auth_user_id).count(),
            "captures": db.query(database.Captures).filter_by(user_id=auth_user_id).count(),
            "saved_looks": db.query(database.OutfitSaves).filter_by(user_id=auth_user_id).count(),
            "garments_in_world": db.query(database.GarmentRepresentations).filter_by(user_id=auth_user_id, stale=False).count(),
            "npc_conversations": int(
                db.query(func.coalesce(func.sum(database.NpcStates.interaction_count), 0))
                .filter_by(user_id=auth_user_id).scalar() or 0
            ),
        }
        achievements = [
            {"id": "first-steps", "label": "First steps", "unlocked": counts["rooms_discovered"] > 0},
            {"id": "interior-designer", "label": "Interior designer", "unlocked": counts["furniture_placed"] >= 5},
            {"id": "curator", "label": "Curator", "unlocked": counts["saved_spaces"] >= 1},
            {"id": "photographer", "label": "Photographer", "unlocked": counts["captures"] >= 1},
            {"id": "stylist", "label": "Stylist", "unlocked": counts["saved_looks"] >= 1},
            {"id": "world-traveller", "label": "World traveller", "unlocked": counts["rooms_discovered"] >= 5},
        ]
        events = db.query(database.ActivityEvents).filter_by(user_id=auth_user_id) \
            .order_by(database.ActivityEvents.created_at.desc()).limit(40).all()
        mastery = progression_service.mastery_payload(db, auth_user_id)
        db.commit()
        return {
            "success": True,
            "counts": counts,
            "achievements": achievements,
            "mastery": mastery,
            "activity": [
                {"kind": event.kind, "detail": event.detail or {}, "created_at": event.created_at.isoformat() if event.created_at else None}
                for event in events
            ],
        }
    finally:
        db.close()


@app.put("/api/identity/title", tags=["identity"], summary="Equip an unlocked Lifestyle Mastery title")
def identity_set_title(body: TitleUpdateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return progression_service.set_active_title(db, auth_user_id, body.title.strip())
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    finally:
        db.close()


@app.get("/api/world/harmony", tags=["world"], summary="Room Harmony scores and tiers for the signed-in user")
def world_harmony_get(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return harmony_service.harmony_summary(db, auth_user_id)
    finally:
        db.close()


@app.post("/api/world/harmony/recompute", tags=["world"], summary="Recompute Room Harmony scores from current furnishings")
def world_harmony_recompute(
    body: HarmonyRecomputeBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rooms = [item.model_dump() for item in body.rooms]
        return harmony_service.recompute_all_rooms(db, auth_user_id, rooms)
    finally:
        db.close()


@app.get("/api/commissions", tags=["commissions"], summary="Contextual Luna and NPC commissions")
async def commissions_list(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    ready = {"wya": False, "tryon": False, "velaris": False}
    for key, fn in (
        ("wya", lambda: get_wya_service().ping()),
        ("tryon", lambda: get_tryon_service().ping()),
        ("velaris", lambda: get_velaris_service().ping()),
    ):
        try:
            ready[key] = bool(await fn())
        except Exception:
            ready[key] = False
    db = database.get_db_session()
    try:
        return commission_service.list_commissions(db, auth_user_id, ready)
    finally:
        db.close()


@app.post("/api/commissions/{commission_id}/accept", tags=["commissions"], summary="Accept an offered commission")
def commissions_accept(commission_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return commission_service.accept_commission(db, auth_user_id, commission_id)
    except commission_service.CommissionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)
    finally:
        db.close()


@app.post("/api/commissions/{commission_id}/dismiss", tags=["commissions"], summary="Dismiss a commission without penalty")
def commissions_dismiss(commission_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return commission_service.dismiss_commission(db, auth_user_id, commission_id)
    except commission_service.CommissionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)
    finally:
        db.close()


@app.post("/api/commissions/{commission_id}/claim", tags=["commissions"], summary="Claim a completed commission reward")
def commissions_claim(
    commission_id: str,
    body: CommissionClaimBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return commission_service.claim_commission(db, auth_user_id, commission_id, body.request_id)
    except commission_service.CommissionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)
    finally:
        db.close()


def _vehicle_session_payload(row: Any | None, *, vehicle_id: str = "personal-cruiser", user_id: str | None = None) -> Dict[str, Any]:
    if row is None:
        return {"vehicle_id": vehicle_id, "owner_user_id": user_id, "driver_user_id": None, "parked": True}
    return {
        "vehicle_id": row.vehicle_id,
        "owner_user_id": row.user_id,
        "driver_user_id": None if row.parked else row.user_id,
        "parked": bool(row.parked),
        "position": row.position or None,
        "yaw": float(row.yaw or 0.0),
        "updated_at": row.updated_at.isoformat() if getattr(row, "updated_at", None) else None,
    }


def _vehicle_session_for(db: Any, user_id: str, vehicle_id: str) -> Any:
    row = db.query(database.UserVehicleSessions).filter_by(user_id=user_id, vehicle_id=vehicle_id).first()
    if row is None:
        row = database.UserVehicleSessions(user_id=user_id, vehicle_id=vehicle_id, parked=True, position={}, yaw=0.0)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


@app.get("/api/vehicles/{vehicle_id}/session", tags=["world"], summary="Get vehicle ownership/driver session")
def vehicle_session_get(vehicle_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        vid = vehicle_sessions.normalize_vehicle_id(vehicle_id)
        if vid == "personal-cruiser":
            row = _vehicle_session_for(db, auth_user_id, vid)
            return {"success": True, "session": _vehicle_session_payload(row, vehicle_id=vid, user_id=auth_user_id)}
        return vehicle_sessions.get_session(db, vid, auth_user_id)
    except vehicle_sessions.VehicleError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail)
    finally:
        db.close()


@app.post("/api/vehicles/{vehicle_id}/session", tags=["world"], summary="Claim/release a vehicle driver session")
def vehicle_session_post(vehicle_id: str, body: VehicleSessionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        vid = vehicle_sessions.normalize_vehicle_id(vehicle_id)
        if vid != "personal-cruiser":
            if body.action == "enter":
                return vehicle_sessions.enter(db, vid, auth_user_id, position=body.position, yaw=body.yaw)
            if body.action in ("exit", "release"):
                return vehicle_sessions.exit_vehicle(db, vid, auth_user_id, position=body.position, yaw=body.yaw)
            return vehicle_sessions.heartbeat(db, vid, auth_user_id, position=body.position, yaw=body.yaw)
        row = _vehicle_session_for(db, auth_user_id, vid)
        action = body.action
        if action == "enter":
            row.parked = False
        elif action in ("exit", "release"):
            row.parked = True
        elif action == "heartbeat":
            if row.parked:
                raise HTTPException(status_code=403, detail="Not the active driver")
        if body.position and len(body.position) == 3:
            row.position = [float(body.position[0]), float(body.position[1]), float(body.position[2])]
        if body.yaw is not None:
            row.yaw = float(body.yaw)
        db.commit(); db.refresh(row)
        return {"success": True, "session": _vehicle_session_payload(row, vehicle_id=vid, user_id=auth_user_id)}
    except vehicle_sessions.VehicleError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail)
    finally:
        db.close()


@app.get("/api/vehicles", tags=["world"], summary="List shared world vehicles and their occupants")
def shared_vehicles_list(active_only: bool = False, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return vehicle_sessions.list_shared(db, auth_user_id, active_only=active_only)
    finally:
        db.close()


@app.post("/api/commissions/venue-visit", tags=["commissions"], summary="Record visiting a 3D district venue")
def commissions_venue_visit(
    body: VenueVisitBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        result = progression_service.emit_world_event(
            db,
            auth_user_id,
            "venue_visited",
            detail={"venue_id": body.venue_id},
            dedupe_key=f"venue_visited:{body.venue_id}",
        )
        db.commit()
        return {"success": True, "venue_id": body.venue_id, **result}
    finally:
        db.close()


@app.get("/api/npcs", tags=["npcs"], summary="Scheduled inhabitants currently present in the user's world")
def npcs_list(hour: float | None = None, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        world = db.query(database.WorldStates).filter_by(user_id=auth_user_id).first()
        current_hour = hour if hour is not None else float(world.time_of_day if world else 0.35) * 24
        current_hour = min(24.0, max(0.0, current_hour))
        states = {
            row.npc_id: row for row in db.query(database.NpcStates).filter_by(user_id=auth_user_id).all()
        }
        result = []
        for npc in NPC_CATALOG:
            state = states.get(npc["npc_id"])
            entry = _npc_schedule_entry(npc, current_hour)
            familiarity = int(state.familiarity or 0) if state else 0
            result.append({
                "npc_id": npc["npc_id"], "name": npc["name"], "role": npc["role"], "color": npc["color"],
                "enabled": state.enabled if state else True,
                "room_id": entry["room_id"], "activity": entry["activity"],
                "dialogue": entry["dialogue"], "offset": entry["offset"],
                "interaction_count": state.interaction_count if state else 0,
                "history": _npc_history(state) if state else [],
                "hour": current_hour,
                "familiarity": familiarity,
                "affinity": int(state.affinity or 0) if state else 0,
                "tier": npc_dialogue.familiarity_tier(familiarity),
                "topics": _npc_topics(state) if state else [],
                "persona": npc_dialogue.persona_summary(npc),
                "shop_role": npc.get("shop_role"),
                "shop_hours": npc.get("shop_hours"),
            })
        return {"success": True, "hour": current_hour, "npcs": result}
    finally:
        db.close()


@app.put("/api/npcs/{npc_id}", tags=["npcs"], summary="Enable or disable one world inhabitant")
def npc_set_enabled(npc_id: str, body: NpcEnabledBody, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot modify world state while visiting a host home")
    if not any(npc["npc_id"] == npc_id for npc in NPC_CATALOG):
        raise HTTPException(status_code=404, detail="NPC not found")
    db = database.get_db_session()
    try:
        row = _npc_state_row(db, auth_user_id, npc_id)
        row.enabled = body.enabled
        db.commit()
        return {"success": True, "npc_id": npc_id, "enabled": row.enabled}
    finally:
        db.close()


@app.post("/api/npcs/{npc_id}/interact", tags=["npcs"], summary="Talk to one world inhabitant")
def npc_interact(npc_id: str, hour: float | None = None, luna_present: bool = False, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    npc = next((item for item in NPC_CATALOG if item["npc_id"] == npc_id), None)
    if npc is None:
        raise HTTPException(status_code=404, detail="NPC not found")
    if hour is not None and (not math.isfinite(hour) or hour < 0 or hour > 24):
        raise HTTPException(status_code=422, detail="hour must be between 0 and 24")
    db = database.get_db_session()
    try:
        row = _npc_state_row(db, auth_user_id, npc_id)
        if not row.enabled:
            raise HTTPException(status_code=409, detail="NPC is disabled")
        world = db.query(database.WorldStates).filter_by(user_id=auth_user_id).first()
        current_hour = float(world.time_of_day if world else 0.35) * 24 if hour is None else hour
        current_hour = min(24.0, max(0.0, current_hour))
        entry = _npc_schedule_entry(npc, current_hour)
        weather = world.weather if world else "clear"
        avatar_row = db.query(database.AvatarProfiles).filter_by(user_id=auth_user_id).first()
        avatar = {
            "type": getattr(avatar_row, "avatar_type", None),
            "primary": getattr(avatar_row, "primary_color", None),
            "secondary": getattr(avatar_row, "secondary_color", None),
        } if avatar_row else None
        history = _npc_history(row)
        interaction_count = max(0, int(row.interaction_count or 0))
        result = npc_dialogue.build_npc_reply(
            npc,
            hour=current_hour,
            weather=str(weather or "clear"),
            activity=str(entry["activity"]),
            interaction_count=interaction_count,
            familiarity=int(row.familiarity or 0),
            affinity=int(row.affinity or 0),
            topics=_npc_topics(row),
            avatar=avatar,
            luna_present=bool(luna_present),
            history=history,
            dialogue=str(entry.get("dialogue") or ""),
        )
        reply = result["reply"]
        history.append({
            "reply": reply,
            "topic": result["topic"],
            "tier": result["tier"],
            "activity": entry["activity"],
            "hour": current_hour,
            "at": datetime.now(timezone.utc).isoformat(),
        })
        row.interaction_count = interaction_count + 1
        row.familiarity = result["familiarity"]
        row.affinity = result["affinity"]
        row.topics = result["topics"]
        row.last_dialogue = reply[:500]
        row.dialogue_history = history[-20:]
        row.last_interaction = datetime.now(timezone.utc)
        db.commit()
        # First conversation with this inhabitant per day earns companion XP;
        # friendship/familiarity still progress on every talk.
        _record_activity(
            auth_user_id, "npc_conversation", {"npc_id": npc_id}, db=db,
            dedupe_key=f"npc_conversation:{npc_id}:{datetime.now(timezone.utc).date().isoformat()}",
        )
        _advance_story_for_activity(auth_user_id, "talk", npc_id=npc_id, label=str(npc["name"]))
        return {
            "success": True, "npc_id": npc_id, "name": npc["name"], "role": npc["role"], "reply": reply,
            "activity": entry["activity"], "hour": current_hour,
            "interaction_count": row.interaction_count, "history": row.dialogue_history,
            "tier": result["tier"], "familiarity": row.familiarity, "affinity": row.affinity,
            "topic": result["topic"],
        }
    finally:
        db.close()


@app.delete("/api/npcs/{npc_id}/relationship", tags=["npcs"], summary="Forget your history with one inhabitant")
def npc_forget_relationship(npc_id: str, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Owner-controlled privacy reset: clears familiarity, topics and dialogue history."""
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot modify world state while visiting a host home")
    if not any(npc["npc_id"] == npc_id for npc in NPC_CATALOG):
        raise HTTPException(status_code=404, detail="NPC not found")
    db = database.get_db_session()
    try:
        row = db.query(database.NpcStates).filter_by(user_id=auth_user_id, npc_id=npc_id).first()
        if row is None:
            return {"success": True, "npc_id": npc_id, "forgotten": False}
        row.interaction_count = 0
        row.familiarity = 0
        row.affinity = 0
        row.topics = []
        row.dialogue_history = []
        row.last_dialogue = None
        row.last_interaction = None
        db.commit()
        return {"success": True, "npc_id": npc_id, "forgotten": True}
    finally:
        db.close()


# ── Cross-project integration endpoints ────────────────────────────────────────

@app.post(
    "/api/integrate/assign-room-function",
    tags=["integration"],
    summary="User assigns a function to a house room",
)
def assign_room_function(
    assignment: RoomFunctionAssignmentBody,
    request: Request,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Allow user to assign a validated virtual function to a house room."""
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot modify a visited home")
    room_id = assignment.room_id.strip()
    function = assignment.function
    if not room_id:
        raise HTTPException(status_code=422, detail="room_id must not be blank")
    db = database.get_db_session()
    try:
        meta = db.query(database.IntegrationMetadata).filter_by(user_id=auth_user_id).first()
        if not meta:
            meta = database.IntegrationMetadata(
                user_id=auth_user_id,
                room_assignments={}
            )
            db.add(meta)

        assignments = dict(meta.room_assignments or {})
        assignments[room_id] = function
        meta.room_assignments = assignments
        progression_service.emit_world_event(
            db, auth_user_id, "room_function_assigned",
            detail={"room_id": room_id, "function": function},
            dedupe_key=f"room_function_assigned:{room_id}",
        )
        harmony = harmony_service.recompute_room(db, auth_user_id, room_id, function)
        db.commit()

        return {
            "success": True,
            "room_id": room_id,
            "assigned_function": function,
            "harmony": harmony,
            "note": "Room function assignment recorded. Original geometry unchanged.",
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to assign room function: {str(e)[:100]}")
    finally:
        db.close()


@app.get(
    "/api/integrate/room-assignments",
    tags=["integration"],
    summary="The signed-in user's saved room functions",
)
def get_room_assignments(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        meta = db.query(database.IntegrationMetadata).filter_by(user_id=auth_user_id).first()
        assignments = dict(meta.room_assignments or {}) if meta else {}
        return {"success": True, "assignments": assignments}
    finally:
        db.close()


@app.delete(
    "/api/integrate/room-assignments/{room_id}",
    tags=["integration"],
    summary="Remove a saved room function",
)
def delete_room_assignment(room_id: str, request: Request, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    visit_host = _require_visit_context(request, auth_user_id)
    if visit_host:
        raise HTTPException(status_code=403, detail="Cannot modify a visited home")
    db = database.get_db_session()
    try:
        meta = db.query(database.IntegrationMetadata).filter_by(user_id=auth_user_id).first()
        assignments = dict(meta.room_assignments or {}) if meta else {}
        if room_id not in assignments:
            raise HTTPException(status_code=404, detail="No assignment for that room")
        del assignments[room_id]
        meta.room_assignments = assignments
        db.commit()
        return {"success": True, "assignments": assignments}
    finally:
        db.close()


def _validate_complete_look_item(item: Any, path: str) -> Any:
    if isinstance(item, dict):
        return CompleteLookItem.model_validate(item).model_dump(exclude_none=True, mode="json")
    reject_glb_data_uri(item, path)
    return item


def _normalize_legacy_complete_look_item(item: Any, kind: str, path: str) -> Any:
    if isinstance(item, dict):
        payload = dict(item)
        payload.setdefault("kind", kind)
        return _validate_complete_look_item(payload, path)
    reject_glb_data_uri(item, path)
    return {"kind": kind, "value": item}


def _normalize_complete_look_items(body: CompleteLookSaveBody) -> list[Any]:
    items = [
        _validate_complete_look_item(item, f"items[{index}]")
        for index, item in enumerate(body.items)
    ]
    if body.clothing_items:
        items.extend(
            _normalize_legacy_complete_look_item(item, "wya_garment", f"clothing_items[{index}]")
            for index, item in enumerate(body.clothing_items)
        )
    if body.jewellery_item is not None:
        items.append(
            _normalize_legacy_complete_look_item(body.jewellery_item, "velaris_design", "jewellery_item")
        )
    if body.outfit:
        for index, item in enumerate(body.outfit):
            payload = item.model_dump(mode="json")
            payload["kind"] = "avatar_outfit"
            items.append(_validate_complete_look_item(payload, f"outfit[{index}]"))
    return items


def _sanitize_saved_complete_look_items(items: list[Any]) -> list[Any]:
    sanitized: list[Any] = []
    for index, item in enumerate(items):
        try:
            sanitized.append(_validate_complete_look_item(item, f"items[{index}]"))
        except Exception:
            sanitized.append({"kind": "invalid", "reason": "omitted"})
    return sanitized


def _parse_complete_look_saved(save: Any) -> Dict[str, Any]:
    stored = getattr(save, "items_json", None)
    parsed: Any = []
    if stored:
        try:
            parsed = json.loads(stored)
        except (TypeError, json.JSONDecodeError):
            parsed = []

    version = COMPLETE_LOOK_VERSION
    look_id: str | None = None
    items: list[Any] = []
    if isinstance(parsed, dict):
        stored_version = parsed.get("version")
        if isinstance(stored_version, int) and stored_version >= 1:
            version = stored_version
        stored_look_id = parsed.get("look_id")
        if isinstance(stored_look_id, str) and stored_look_id:
            look_id = stored_look_id
        stored_items = parsed.get("items")
        if isinstance(stored_items, list):
            items = stored_items
    elif isinstance(parsed, list):
        items = parsed

    items = _sanitize_saved_complete_look_items(items)

    if not look_id:
        name = getattr(save, "outfit_name", "") or ""
        prefix = "Saved Look - "
        if name.startswith(prefix) and name[len(prefix):]:
            look_id = name[len(prefix):]
        else:
            look_id = f"legacy-{getattr(save, 'id', 0)}"

    created_at = getattr(save, "created_at", None)
    if hasattr(created_at, "isoformat"):
        created_at_value = created_at.isoformat()
    elif created_at:
        created_at_value = str(created_at)
    else:
        created_at_value = ""

    return {
        "look_id": look_id,
        "name": getattr(save, "outfit_name", "") or "",
        "garment_type": getattr(save, "garment_type", "outfit") or "outfit",
        "items": items,
        "rating": getattr(save, "rating", None),
        "created_at": created_at_value,
        "version": version,
    }


@app.post(
    "/api/integrate/save-look",
    tags=["integration"],
    summary="Save a complete user look (clothing + jewellery)",
)
def save_complete_look(
    look_data: CompleteLookSaveBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    look_id = look_data.look_id or f"look-{int(time.time())}"
    items = _normalize_complete_look_items(look_data)
    envelope = CompleteLookEnvelope(
        version=COMPLETE_LOOK_VERSION,
        look_id=look_id,
        items=items,
    ).model_dump(mode="json")

    db = database.get_db_session()
    try:
        # A saved look may only reference gateway items the user owns (same
        # gate as wearing them). Bare WYA/custom ids and generated VELARIS
        # designs are not gateway references and stay permissive.
        _look_refs = [
            {
                "item_id": entry.get("item_id") or entry.get("product_id"),
                "name": entry.get("name"),
                "metadata": entry.get("metadata"),
            }
            for entry in items
            if isinstance(entry, dict)
        ]
        velaris_catalogue.assert_catalogue_ownership(db, auth_user_id, _look_refs)
        inventory_service.assert_gateway_ownership(db, auth_user_id, _look_refs)
        save = database.OutfitSaves(
            user_id=auth_user_id,
            outfit_name=look_data.name or f"Saved Look - {look_id}",
            garment_type=look_data.garment_type,
            items_json=json.dumps(envelope),
            rating=look_data.rating,
        )
        db.add(save)
        db.commit()
        has_jewellery = any(isinstance(entry, dict) and entry.get("kind") == "velaris_design" for entry in items)
        _record_activity(
            auth_user_id,
            "look_saved",
            {"look_id": look_id, "has_jewellery": has_jewellery},
            db=db,
            dedupe_key=f"look_saved:{look_id}",
        )
        return {
            "success": True,
            "look_id": look_id,
            "user_id": auth_user_id,
            "note": "Complete look saved to database.",
        }
    except mall.MallError as error:
        db.rollback()
        _raise_mall_error(error)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save look: {str(e)[:100]}")
    finally:
        db.close()


@app.get(
    "/api/integrate/looks",
    response_model=CompleteLookListResponse,
    tags=["integration"],
    summary="The signed-in user's saved complete looks",
)
def list_complete_looks(auth_user_id: str = Depends(get_current_user)) -> CompleteLookListResponse:
    db = database.get_db_session()
    try:
        saves = db.query(database.OutfitSaves) \
            .filter_by(user_id=auth_user_id) \
            .order_by(database.OutfitSaves.created_at.desc(), database.OutfitSaves.id.desc()) \
            .all()
        return {
            "success": True,
            "looks": [_parse_complete_look_saved(save) for save in saves],
        }
    finally:
        db.close()


@app.delete(
    "/api/integrate/looks/{look_id}",
    tags=["integration"],
    summary="Delete one of the signed-in user's saved complete looks",
)
def delete_complete_look(
    look_id: str,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        saves = db.query(database.OutfitSaves).filter_by(user_id=auth_user_id).all()
        matches = [
            save for save in saves if _parse_complete_look_saved(save)["look_id"] == look_id
        ]
        if not matches:
            raise HTTPException(status_code=404, detail="Saved look not found")
        for match in matches:
            db.delete(match)
        db.commit()
        return {"success": True, "look_id": look_id}
    finally:
        db.close()


# ── Extracted to app/routes_world_objects.py (registered below via include_router) ──
# ── Extracted to app/routes_creations.py (registered below via include_router) ──
# ── Extracted to app/routes_marketplace.py (registered below via include_router) ──
# ── Extracted to app/routes_stories.py (registered below via include_router) ──
# ── Extracted to app/routes_photo_albums.py (registered below via include_router) ──
# ── Phase 6: AI-assisted experiences (honest provider boundary) ─────────────

@app.get("/api/experiences/ai/capabilities", tags=["experiences"], summary="AI experience generation availability")
async def experience_ai_capabilities(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return experience_ai.capabilities(config.LUNA_CHAT_MODE, config.LUNA_LIVE_PROVIDER)


@app.post("/api/experiences/ai/generate", tags=["experiences"], summary="Generate an AI-assisted design, story or recommendation")
async def experience_ai_generate(body: ExperienceAIBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if config.LUNA_CHAT_MODE != "live":
        raise HTTPException(
            status_code=503,
            detail=experience_ai.capabilities(config.LUNA_CHAT_MODE, config.LUNA_LIVE_PROVIDER)["blocker"],
        )
    try:
        prompt = experience_ai.build_prompt(body.kind, body.prompt, body.context)
    except experience_ai.ExperienceAIError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail)

    async def run(token: str):
        return await _post_wya_luna_chat(
            token,
            {"message": prompt, "intent": "conversation", "context": {"zone": "experience-ai"}, "history": []},
            client_ip_var.get(),
        )

    data = await _wya_call(auth_user_id, run)
    if not isinstance(data, dict):
        raise HTTPException(status_code=502, detail="WYA Luna returned an invalid payload")
    try:
        content = experience_ai.validate_output(data.get("text"))
    except experience_ai.ExperienceAIError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail)
    _record_activity(auth_user_id, "ai_experience_generated", {"kind": body.kind})
    return {"kind": body.kind, "content": content, "mode": "live", "provider": "wya-luna-router"}
