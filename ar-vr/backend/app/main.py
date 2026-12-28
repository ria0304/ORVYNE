"""ar-vr Integration Layer — FastAPI entrypoint.

Run: uvicorn app.main:app --reload from the ./backend directory.

This is the integration hub that connects BATISSE, WYA, TryOn, and VELARIS
into a unified virtual experience. Each project remains independent; this
layer coordinates API communication without merging databases or business logic.
"""

from __future__ import annotations

import asyncio
import logging
import math
import threading
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any, Dict

from fastapi import (
    FastAPI,
    Request,
)
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from slowapi.middleware import SlowAPIMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import capsule as capsule_router
from . import careers, communities, config, creation_studio, database, feature_flags, runway_shows
from . import metrics as metrics_mod
from .auth import router as auth_router
from .fashion import common as fashion_common
from .fashion import house as fashion_house
from .game import engine as game_router
from .presence import core as presence
from .presence import store as presence_store
from .rate_limiter import client_key, init_rate_limiter
from .request_context import (
    REQUEST_ID_HEADER,
    client_ip_var,
    configure_logging,
    new_request_id,
    reset_request_id,
    sanitize_request_id,
    set_request_id,
)
from .services import (  # noqa: F401
    album_service,
    batisse_service,
    garment_geometry,
    story_service,
    tryon_service,
    velaris_service,
    wya_service,
)
from .style import features as style_router
from .world import history as world_history
from .world import objects as world_objects
from .world import sessions as world_sessions
from .world.framework import relay as world_relay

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

    # Initialize OpenTelemetry tracing if enabled
    if config.OTel_TRACING_ENABLED:
        try:
            from opentelemetry import trace as _trace
            from opentelemetry.sdk.trace import TracerProvider
            from opentelemetry.sdk.trace.export import BatchSpanProcessor

            provider = TracerProvider()
            _trace.set_tracer_provider(provider)

            if config.OTel_TRACER_EXPORTER == "jaeger":
                from opentelemetry.exporter.jaeger.thrift import JaegerExporter as _JaegerExporter
                provider.add_span_processor(BatchSpanProcessor(_JaegerExporter(endpoint=config.OTel_TRACER_ENDPOINT)))
            elif config.OTel_TRACER_EXPORTER == "otlp":
                from opentelemetry.exporter.otlp.proto.thrift import Exporter as _OTLPExporter
                provider.add_span_processor(BatchSpanProcessor(_OTLPExporter(endpoint=config.OTel_TRACER_ENDPOINT)))
            else:
                logger.info("OpenTelemetry tracing enabled (no-op exporter)")
            logger.info("OpenTelemetry tracing enabled (exporter: %s)", config.OTel_TRACER_EXPORTER)
        except Exception as e:
            logger.warning("OpenTelemetry initialization failed: %s", e)

    # Recovery: prune expired world history and close version rows left behind
    # by a crashed gateway before any worker starts processing new outbox jobs.
    try:
        recovery_db = database.get_db_session()
        try:
            world_history.reconcile_on_startup(recovery_db)
            from . import job_worker as _jw

            # Inhabit the world: materialise the Lane roster as persistent NPCs
            # (idempotent; the key changes only when the roster does).
            from .npc import runtime as npc_runtime

            _jw.submit_job(
                recovery_db,
                job_type=npc_runtime.POPULATION_SEED_JOB,
                payload={},
                idempotency_key=npc_runtime.population_seed_key(),
            )
            # Offline catch-up: submit the NPC sweep and world day sweep for the
            # current game time. The tick loop below keeps submitting them as
            # the clock advances.
            from .world import tick_loop as world_tick_loop

            app.state.tick_loop = world_tick_loop.WorldTickLoop()
            app.state.tick_loop.submit_due(recovery_db)
        finally:
            recovery_db.close()
    except Exception:
        logger.warning("World history reconciliation skipped", exc_info=True)

    # Initialize service singletons
    from app.services.batisse_service import get_batisse_service
    from app.services.tryon_service import get_tryon_service
    from app.services.velaris_service import get_velaris_service
    from app.services.wya_service import get_wya_service

    # Initialize tryon singleton
    get_tryon_service()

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
            logger.warning(f"BATISSE service not reachable: {e}", exc_info=True)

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
            logger.warning(f"WYA service not reachable: {e}", exc_info=True)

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
            logger.warning(f"TryOn service not reachable: {e}", exc_info=True)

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
            logger.warning(f"VELARIS service not reachable: {e}", exc_info=True)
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
    detach_world_relay = world_relay.attach_world_relay(hub, asyncio.get_running_loop())

    # Durable job worker: register real handlers and start processing.
    from app import job_worker as jw
    from app import reconciliation as recon

    @jw.register_handler("cross_service_reconciliation")
    def _handle_reconciliation(job_db, payload):
        user_id = (payload or {}).get("user_id")
        if not user_id:
            raise jw.PermanentJobError("user_id is required for reconciliation")
        result = recon.full_reconciliation(job_db, user_id)
        return {
            "user_id": user_id,
            "repairs": result.repairs,
            "ok": result.ok,
            "errors": result.errors,
        }

    if getattr(config, "ENABLE_JOB_WORKER", True):
        # Schedule targeted startup reconciliation for users with pending sync
        # work, then start the durable worker to process it.
        startup_db = database.get_db_session()
        try:
            scheduled = jw.schedule_startup_reconciliation(startup_db)
            if scheduled:
                logger.info("Scheduled %d startup reconciliation jobs", scheduled)
        finally:
            startup_db.close()
        worker = jw.JobWorker(worker_id=f"gateway-{uuid.uuid4().hex[:8]}")
        worker_thread = threading.Thread(target=worker.start, daemon=True)
        worker_thread.start()
        app.state.job_worker = worker
        app.state.job_worker_thread = worker_thread
        logger.info("Durable job worker %s started", worker.worker_id)
        tick_loop = getattr(app.state, "tick_loop", None)
        if tick_loop is not None:
            tick_loop.start()
            logger.info("World tick loop started (every %.0fs)", tick_loop.interval)

    yield
    # Shutdown
    detach_world_relay()
    tick_loop = getattr(app.state, "tick_loop", None)
    if tick_loop is not None:
        tick_loop.stop()
        logger.info("World tick loop stopped")
    worker = getattr(app.state, "job_worker", None)
    worker_thread = getattr(app.state, "job_worker_thread", None)
    if worker is not None:
        worker.stop()
        if worker_thread is not None and worker_thread.is_alive():
            worker_thread.join(timeout=10.0)
        logger.info("Durable job worker %s stopped", worker.worker_id)
    if bridge is not None:
        await bridge.stop()
    try:
        database.engine.dispose()
    except Exception:
        logger.warning("Database engine dispose failed on shutdown", exc_info=True)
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
from . import destination_commissions as destination_commissions_router
from .routes import city as city_router
from .routes import civilization as civilization_router
from .routes import communities as communities_router
from .routes import creations as creations_router
from .routes import echoes as echoes_router
from .routes import living_world as living_world_router
from .routes import marketplace as marketplace_router
from .routes import memories as memories_router
from .routes import multiplayer as multiplayer_router
from .routes import npc_families as npc_families_router
from .routes import npc_society as npc_society_router
from .routes import pets as pets_router
from .routes import photo_albums as albums_router
from .routes import society as society_router
from .routes import stories as stories_router
from .routes import world_objects as world_objects_router
from .routes import world_parties as parties_router

app.include_router(communities_router.router)
app.include_router(creations_router.router)
app.include_router(marketplace_router.router)
app.include_router(memories_router.router)
app.include_router(pets_router.router)
app.include_router(albums_router.router)
app.include_router(stories_router.router)
app.include_router(world_objects_router.router)
app.include_router(multiplayer_router.router)
app.include_router(living_world_router.router)
app.include_router(city_router.router)
app.include_router(civilization_router.router)
app.include_router(society_router.router)
app.include_router(npc_families_router.router)
app.include_router(npc_society_router.router)
app.include_router(destination_commissions_router.router)
app.include_router(parties_router.router)
app.include_router(echoes_router.router)
from .routes import npc_luna as npc_luna_router  # NPC depth + Luna autonomy

app.include_router(npc_luna_router.router)
from .routes import social as routes_social

app.include_router(routes_social.router)

from .routes import room as routes_room

app.include_router(routes_room.router)

from .routes import economy as routes_economy

app.include_router(routes_economy.router)

from .routes import fashion as routes_fashion
from .routes import fashion_photography as routes_fashion_photography
from .routes import fashion_professional as routes_fashion_professional
from .routes import fashion_system as routes_fashion_system
from .routes import fashion_integration as routes_fashion_integration
from .routes import runway as routes_runway
from .routes import wardrobe as routes_wardrobe

app.include_router(routes_wardrobe.router)
app.include_router(routes_fashion.router)
app.include_router(routes_runway.router)
app.include_router(routes_fashion_photography.router)
app.include_router(routes_fashion_system.router)
app.include_router(routes_fashion_professional.router)
app.include_router(routes_fashion_integration.router)

from .routes import tryon as routes_tryon
from .routes import velaris as routes_velaris

app.include_router(routes_tryon.router)
app.include_router(routes_velaris.router)

from .routes import luna as routes_luna

app.include_router(routes_luna.router)

from .routes import furniture as routes_furniture
from .routes import integration as routes_integration
from .routes import luna_state as routes_luna_state

app.include_router(routes_luna_state.router)
app.include_router(routes_furniture.router)
app.include_router(routes_integration.router)

from .routes import crafting as routes_crafting
from .routes import inventory_state as routes_inventory_state
from .routes import mall as routes_mall
from .routes import reconciliation as routes_reconciliation
from .routes import relationships as routes_relationships
from .routes import reputation as routes_reputation

app.include_router(routes_inventory_state.router)
app.include_router(routes_mall.router)
app.include_router(routes_crafting.router)
app.include_router(routes_reconciliation.router)
app.include_router(routes_reputation.router)
app.include_router(routes_relationships.router)

from .routes import avatar as routes_avatar
from .routes import batisse as routes_batisse
from .routes import captures as routes_captures
from .routes import collections as routes_collections
from .routes import commissions as routes_commissions
from .routes import experiences as routes_experiences
from .routes import home as routes_home
from .routes import identity as routes_identity
from .routes import luna_memory as routes_luna_memory
from .routes import meta as routes_meta
from .routes import navigation as routes_navigation
from .routes import npcs as routes_npcs
from .routes import presence as routes_presence
from .routes import vehicles as routes_vehicles
from .routes import world as routes_world

app.include_router(routes_luna_memory.router)
app.include_router(routes_world.router)
app.include_router(routes_collections.router)
app.include_router(routes_captures.router)
app.include_router(routes_batisse.router)
app.include_router(routes_navigation.router)
app.include_router(routes_avatar.router)
app.include_router(routes_home.router)
app.include_router(routes_identity.router)
app.include_router(routes_commissions.router)
app.include_router(routes_vehicles.router)
app.include_router(routes_npcs.router)
from .routes import gameplay as routes_gameplay
from .routes import npc_life as routes_npc_life

app.include_router(routes_npc_life.router)
app.include_router(routes_gameplay.router)
app.include_router(routes_experiences.router)
app.include_router(routes_meta.router)
app.include_router(routes_presence.router)
from .routes.social import _is_blocked, _is_muted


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


@app.exception_handler(fashion_house.FashionError)
async def fashion_error_handler(_: Request, exc: fashion_house.FashionError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(fashion_common.FashionSystemError)
async def fashion_system_error_handler(_: Request, exc: fashion_common.FashionSystemError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(runway_shows.RunwayError)
async def runway_error_handler(_: Request, exc: runway_shows.RunwayError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(story_service.StoryError)
async def story_error_handler(_: Request, exc: story_service.StoryError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(album_service.AlbumError)
async def album_error_handler(_: Request, exc: album_service.AlbumError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Sanitise 500 HTTPException details in non-debug builds so internal errors never leak."""
    request_id = getattr(request.state, "request_id", None)
    if exc.status_code == 500 and not config.DEBUG:
        logger.error("[%s] HTTP %s on %s %s: %s", request_id, exc.status_code, request.method, request.url.path, exc.detail)
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": "Internal server error", "request_id": request_id},
            headers=getattr(exc, "headers", None),
        )
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
        headers=getattr(exc, "headers", None),
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch-all handler ensuring internal errors never leak stack traces or DB details."""
    request_id = getattr(request.state, "request_id", None)
    logger.exception("[%s] Unhandled exception on %s %s", request_id, request.method, request.url.path, exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "request_id": request_id},
    )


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


# ── Extracted to app/routes_memories.py (registered below via include_router) ──
# ── Extracted to app/routes_pets.py (registered below via include_router) ──
# ── Activity history and personal progression ─────────────────────────────────

# ── Extracted to app/routes_communities.py (registered below via include_router) ──
