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
import json
import logging
import math
import os
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import httpx
from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from slowapi.middleware import SlowAPIMiddleware
from sqlalchemy import func, text

from . import (
    album_service,
    appearance_service,
    avatar_generation,
    avatar_reconstruction,
    avatar_store,
    careers,
    commission_service,
    communities,
    config,
    crafting_service,
    creation_studio,
    database,
    experience_ai,
    feature_flags,
    harmony_service,
    home_generation,
    home_glb_export,
    inventory_service,
    luna_briefing,
    luna_companion,
    luna_context,
    luna_memory,
    luna_reminders,
    luna_tools,
    mall,
    npc_dialogue,
    presence,
    presence_store,
    progression_service,
    story_service,
    vehicle_sessions,
    velaris_catalogue,
    world_objects,
    world_sessions,
)
from . import capabilities as capabilities_mod
from . import capsule as capsule_router
from . import game as game_router
from . import luna_proactive as luna_proactive_mod
from . import metrics as metrics_mod
from . import style_features as style_router
from .auth import get_current_user, get_wya_token, user_id_from_token
from .auth import router as auth_router
from .gateway_helpers import (
    _activity_dedupe,
    _advance_story_for_activity,
    _raise_mall_error,
    _record_activity,
    _require_admin,
    downstream_error,
)
from .rate_limiter import client_key, init_rate_limiter, limiter
from .request_context import (
    REQUEST_ID_HEADER,
    client_ip_var,
    configure_logging,
    new_request_id,
    reset_request_id,
    sanitize_request_id,
    set_request_id,
)
from .schemas import (
    COMPLETE_LOOK_VERSION,
    AvatarAdjustBody,
    AvatarConsentBody,
    AvatarGenerateBody,
    AvatarModelBody,
    AvatarOutfitBody,
    AvatarOutfitResponse,
    AvatarProfileBody,
    AvatarReconstructBody,
    CaptureSaveBody,
    CommissionClaimBody,
    CompleteLookEnvelope,
    CompleteLookItem,
    CompleteLookListResponse,
    CompleteLookSaveBody,
    CraftActionBody,
    CraftingStationSyncBody,
    CraftStartBody,
    DesignCollectionPayload,
    DesignCollectionSaveBody,
    ExperienceAIBody,
    HarmonyRecomputeBody,
    IntegrationHealth,
    InventoryStateBody,
    LunaCompanionUpdate,
    MallPurchaseBody,
    MemoryCreateBody,
    MemoryOptOutBody,
    MemoryUpdateBody,
    ProactiveConfigBody,
    ReminderCreateBody,
    ResourceCollectBody,
    ResourceSyncBody,
    RoomFunctionAssignmentBody,
    TitleUpdateBody,
    ToolExecuteBody,
    VehicleSessionBody,
    VenueVisitBody,
    WorldStateBody,
    reject_glb_data_uri,
)
from .services import batisse_service, garment_geometry, tryon_service, velaris_service, wya_service  # noqa: F401
from .services.batisse_service import get_batisse_service
from .services.tryon_service import get_tryon_service
from .services.velaris_service import get_velaris_service
from .services.wya_service import get_wya_service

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
    configure_logging()
    config.ensure_dirs()
    database.init_db()
    logger.info("ar-vr integration service starting up (v%s)", config.APP_VERSION)

    # Initialize service singletons
    from app.services.batisse_service import get_batisse_service
    from app.services.tryon_service import get_tryon_service
    from app.services.velaris_service import get_velaris_service
    from app.services.wya_service import get_wya_service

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
from . import routes_echoes as echoes_router
from . import routes_marketplace as marketplace_router
from . import routes_memories as memories_router
from . import routes_pets as pets_router
from . import routes_photo_albums as albums_router
from . import routes_stories as stories_router
from . import routes_world_objects as world_objects_router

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
from . import routes_social

app.include_router(routes_social.router)

from . import routes_room

app.include_router(routes_room.router)

from . import routes_economy

app.include_router(routes_economy.router)

from . import routes_wardrobe

app.include_router(routes_wardrobe.router)

from . import routes_tryon, routes_velaris

app.include_router(routes_tryon.router)
app.include_router(routes_velaris.router)

from . import routes_luna

app.include_router(routes_luna.router)

from . import routes_furniture, routes_integration, routes_luna_state

app.include_router(routes_luna_state.router)
app.include_router(routes_furniture.router)
app.include_router(routes_integration.router)

from . import routes_crafting, routes_inventory_state, routes_mall

app.include_router(routes_inventory_state.router)
app.include_router(routes_mall.router)
app.include_router(routes_crafting.router)
from .routes_inventory_state import _normalize_inventory_slots, _normalize_visited_rooms  # used by collections
from .routes_luna import _post_wya_luna_chat  # used by Luna history mirroring
from .routes_room import (  # world-state map helpers owned by the room router
    _bool_map,
    _npc_destinations,
    _vehicle_state_payload,
    _venue_npc_state,
    _world_row,
)
from .routes_social import (  # helpers owned by the social router, used by presence/collections
    _active_home_visit_session,
    _are_friends,
    _home_visit_allowed,
    _is_blocked,
    _is_muted,
    _require_visit_context,
    _resolve_home_owner,
)
from .routes_wardrobe import _wya_call  # used by Luna outfit upload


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
    request_id = sanitize_request_id(request.headers.get(REQUEST_ID_HEADER)) or new_request_id()
    request.state.request_id = request_id
    token = set_request_id(request_id)
    start = time.perf_counter()
    response: Response | None = None
    try:
        origin = (request.headers.get("origin") or "").strip().rstrip("/")
        if (
            request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}
            and origin
            and origin not in config.CORS_ORIGINS
        ):
            response = JSONResponse(status_code=403, content={"detail": "Origin not allowed"})
            return response
        content_length = request.headers.get("content-length", "")
        if (
            content_length.isdigit()
            and len(content_length) <= 20
            and int(content_length) > config.MAX_REQUEST_BYTES
        ):
            response = JSONResponse(status_code=413, content={"detail": "Request body too large"})
            return response
        if feature_flags.enforcement_enabled():
            allowed, frozen_feature = feature_flags.path_allowed(request.url.path)
            if not allowed:
                metrics_mod.record_frozen_feature(frozen_feature or "unknown")
                response = JSONResponse(
                    status_code=404,
                    content={
                        "detail": f"Feature '{frozen_feature}' is frozen by the current product scope",
                        "feature": frozen_feature,
                        "request_id": request_id,
                    },
                )
                return response
        response = await call_next(request)
        return response
    finally:
        duration_seconds = time.perf_counter() - start
        status_code = response.status_code if response is not None else 500
        route = request.scope.get("route")
        path_label = getattr(route, "path", None) or "unmatched"
        metrics_mod.record_http_request(request.method, path_label, status_code, duration_seconds)
        if response is not None:
            response.headers.setdefault(REQUEST_ID_HEADER, request_id)
            _apply_security_headers(request, response)
        logger.info(
            "[%s] %s %s → %s (%.1fms)",
            request_id,
            request.method,
            request.url.path,
            status_code,
            duration_seconds * 1000,
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status": status_code,
                "duration_ms": round(duration_seconds * 1000, 1),
            },
        )
        reset_request_id(token)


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


@app.get("/api/capabilities", tags=["meta"], summary="Capability matrix generated from code")
def capability_matrix() -> Dict[str, Any]:
    """What this build is made of: real, mock or unavailable per capability.

    Generated from adapter modules, configured Luna mode, model-readiness probes,
    presence transport status and the feature scope - never hand-maintained.
    Live downstream reachability is a separate question answered by /api/health.
    """
    return capabilities_mod.build_matrix()


@app.get("/metrics", include_in_schema=False)
def metrics_endpoint() -> Response:
    """Prometheus text exposition of in-process gateway metrics."""
    return Response(
        content=metrics_mod.METRICS.render(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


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


# ── Extracted to app/routes_memories.py (registered below via include_router) ──
# ── Extracted to app/routes_pets.py (registered below via include_router) ──
# ── Activity history and personal progression ─────────────────────────────────

# ── Extracted to app/routes_communities.py (registered below via include_router) ──
