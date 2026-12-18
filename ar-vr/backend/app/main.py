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
        raise downstream_error("BATISSE", e) from e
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
        raise downstream_error("BATISSE", e) from e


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
        raise downstream_error("BATISSE", e) from e


@app.get("/api/batisse/projects/{project_id}/geometry", tags=["batisse"],
         summary="Geometry for a project (only the user's own)")
async def batisse_get_geometry(project_id: int, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if project_id != _linked_project_id(auth_user_id):
        raise HTTPException(status_code=403, detail="That BATISSE project does not belong to you")
    try:
        return await get_batisse_service().get_geometry(project_id)
    except Exception as e:
        raise downstream_error("BATISSE", e) from e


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
        raise downstream_error("BATISSE", e) from e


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
        raise downstream_error("BATISSE", e) from e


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
        raise HTTPException(status_code=500, detail=f"Home navigation failed: {str(e)[:200]}") from e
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
        raise downstream_error("BATISSE", e) from e
    try:
        glb, report = home_glb_export.geometry_to_glb(geometry)
    except home_glb_export.ExportError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return _glb_response(glb, report)


@app.post("/api/batisse/projects/{project_id}/geometry/export-glb", tags=["batisse"], summary="Export a project's geometry as GLB")
async def batisse_export_glb(project_id: int, auth_user_id: str = Depends(get_current_user)) -> Response:
    if project_id != _linked_project_id(auth_user_id):
        raise HTTPException(status_code=403, detail="That BATISSE project does not belong to you")
    try:
        geometry = await get_batisse_service().get_geometry(project_id)
    except Exception as e:
        raise downstream_error("BATISSE", e) from e
    try:
        glb, report = home_glb_export.geometry_to_glb(geometry)
    except home_glb_export.ExportError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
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
        raise HTTPException(status_code=500, detail=f"Home navigation failed: {str(e)[:200]}") from e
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
        raise HTTPException(status_code=422, detail=str(exc)) from exc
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
        raise HTTPException(status_code=422, detail=str(exc)) from exc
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
        raise HTTPException(status_code=500, detail=f"Failed to load Luna companion: {str(e)[:100]}") from e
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
        raise HTTPException(status_code=500, detail=f"Failed to update Luna companion: {str(e)[:100]}") from e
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
        raise HTTPException(status_code=e.status_code, detail=e.detail) from e
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to create reminder: {str(e)[:100]}") from e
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
        raise HTTPException(status_code=e.status_code, detail=e.detail) from e
    finally:
        db.close()


@app.delete("/api/luna/reminders/{reminder_id}", tags=["luna"], summary="Delete a reminder")
async def luna_delete_reminder(reminder_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return luna_reminders.delete(db, auth_user_id, reminder_id)
    except luna_reminders.ReminderError as e:
        db.rollback()
        raise HTTPException(status_code=e.status_code, detail=e.detail) from e
    finally:
        db.close()


# ── Extracted to app/routes_memories.py (registered below via include_router) ──
# ── Extracted to app/routes_pets.py (registered below via include_router) ──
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
        raise HTTPException(status_code=500, detail=f"Failed to save world state: {str(e)[:100]}") from e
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
        raise HTTPException(status_code=500, detail=f"Failed to save collection: {str(e)[:100]}") from e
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
        raise HTTPException(status_code=500, detail=f"Failed to restore collection: {str(e)[:100]}") from e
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
    except (binascii.Error, ValueError) as __exc_1:
        raise HTTPException(status_code=422, detail="Capture image data is invalid") from __exc_1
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
        raise HTTPException(status_code=500, detail=f"Failed to save capture: {str(e)[:100]}") from e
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
    except (binascii.Error, ValueError) as __exc_2:
        raise HTTPException(status_code=422, detail="full_body_image has invalid base64 data") from __exc_2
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
        raise HTTPException(status_code=500, detail=f"Failed to save avatar: {str(e)[:100]}") from e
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
        raise HTTPException(status_code=500, detail=f"Avatar generation failed: {str(exc)[:120]}") from exc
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
        raise HTTPException(status_code=500, detail=f"Failed to save avatar model: {str(e)[:100]}") from e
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
        raise HTTPException(status_code=422, detail=str(exc)) from exc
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
        raise HTTPException(status_code=500, detail=f"Failed to save GLB avatar: {str(e)[:100]}") from e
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
        raise HTTPException(status_code=500, detail=f"Failed to save outfit: {str(e)[:100]}") from e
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
        raise HTTPException(status_code=500, detail=f"Failed to clear outfit slot: {str(e)[:100]}") from e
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
        raise HTTPException(status_code=500, detail=f"Failed to record garment wear: {str(e)[:100]}") from e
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
        raise HTTPException(status_code=409, detail=str(e)) from e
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
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    finally:
        db.close()


@app.post("/api/commissions/{commission_id}/dismiss", tags=["commissions"], summary="Dismiss a commission without penalty")
def commissions_dismiss(commission_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return commission_service.dismiss_commission(db, auth_user_id, commission_id)
    except commission_service.CommissionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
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
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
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
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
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
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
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
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error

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
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    _record_activity(auth_user_id, "ai_experience_generated", {"kind": body.kind})
    return {"kind": body.kind, "content": content, "mode": "live", "provider": "wya-luna-router"}
