"""Health endpoint extracted from main.py."""
from __future__ import annotations

import hmac
import logging
import os
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import text

from .. import capabilities as capabilities_mod
from .. import config, database, job_worker
from .. import metrics as metrics_mod
from ..auth import get_current_user
from ..gateway_helpers import _require_admin
from ..schemas import IntegrationHealth
from ..services.batisse_service import get_batisse_service
from ..services.health import compatibility_issues, parse_service_contract
from ..services.tryon_service import get_tryon_service
from ..services.velaris_service import get_velaris_service
from ..services.wya_service import get_wya_service

logger = logging.getLogger(__name__)

router = APIRouter()

# ── Health Check ───────────────────────────────────────────────────────────────

@router.get("/api/health", response_model=IntegrationHealth, tags=["meta"])
async def health(strict: bool = False) -> IntegrationHealth:
    """Integration service health with an explicit database probe and downstream readiness."""
    db = database.get_db_session()
    try:
        try:
            db.execute(text("SELECT 1"))
            database_status = "ok"
        except Exception:
            logger.warning("unexpected error in %s", "health", exc_info=True)
            database_status = "unavailable"

        services: Dict[str, str] = {}

        # Check BATISSE
        try:
            svc = get_batisse_service()
            services["batisse"] = "ok" if await svc.ping() else "unreachable"
        except Exception:
            logger.warning("unexpected error in %s", "health", exc_info=True)
            services["batisse"] = "unreachable"

        # Check WYA
        try:
            svc = get_wya_service()
            services["wya"] = "ok" if await svc.ping() else "unreachable"
        except Exception:
            logger.warning("unexpected error in %s", "health", exc_info=True)
            services["wya"] = "unreachable"

        # Check TryOn
        try:
            svc = get_tryon_service()
            services["tryon"] = "ok" if await svc.ping() else "unreachable"
        except Exception:
            logger.warning("unexpected error in %s", "health", exc_info=True)
            services["tryon"] = "unreachable"

        # Check VELARIS
        try:
            svc = get_velaris_service()
            services["velaris"] = "ok" if await svc.ping() else "unreachable"
        except Exception:
            logger.warning("unexpected error in %s", "health", exc_info=True)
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


@router.get("/livez", tags=["meta"], summary="Process liveness probe")
def liveness() -> Dict[str, str]:
    """The gateway process is up and answering requests."""
    return {"status": "ok"}


_cached_redis_store: Any = None


@router.get("/readyz", tags=["meta"], summary="Readiness probe (database and required dependencies)")
def readiness(request: Request) -> Response:
    """Can this gateway serve traffic right now?

    The coordination database is always required for readiness. Redis is
    checked when REDIS_URL is configured; if ORVYNE_REQUIRE_REDIS=true, a
    Redis outage also fails readiness (503) instead of degrading to DB fallback.
    """
    global _cached_redis_store
    db = database.get_db_session()
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        logger.warning("unexpected error in %s", "readiness", exc_info=True)
        return JSONResponse(status_code=503, content={"status": "unavailable", "database": "unavailable"})
    finally:
        db.close()

    redis_url = os.getenv("REDIS_URL", "").strip()
    redis_state = "not_configured"
    redis_fallback = False
    if redis_url:
        from ..presence import store as presence_store

        try:
            if _cached_redis_store is None or _cached_redis_store.url != redis_url:
                _cached_redis_store = presence_store.RedisPresenceStore(redis_url)
            redis_state = "ok" if _cached_redis_store.verified() else "unavailable"
        except Exception:
            # Graceful degradation: Redis unavailable, fall back to database-only
            redis_state = "degraded"
            redis_fallback = True
            logger.warning("Redis unavailable, falling back to database-only presence store")
        require_redis = os.getenv("ORVYNE_REQUIRE_REDIS", "").strip().lower() in ("1", "true", "yes", "on")
        if require_redis and redis_state != "ok" and not redis_fallback:
            return JSONResponse(
                status_code=503,
                content={"status": "unavailable", "database": "ok", "redis": redis_state},
            )

    payload: Dict[str, Any] = {"status": "ok", "database": "ok", "redis": redis_state}
    if redis_fallback:
        payload["redis_fallback"] = True
    return JSONResponse(status_code=200, content=payload)


@router.get("/api/capabilities", tags=["meta"], summary="Capability matrix generated from code")
def capability_matrix() -> Dict[str, Any]:
    """What this build is made of: real, mock or unavailable per capability.

    Generated from adapter modules, configured Luna mode, model-readiness probes,
    presence transport status and the feature scope - never hand-maintained.
    Live downstream reachability is a separate question answered by /api/health.
    """
    return capabilities_mod.build_matrix()


@router.get("/api/health/contracts", tags=["meta"], summary="Downstream API contract/version compatibility")
async def health_contracts() -> Dict[str, Any]:
    """Best-effort contract compatibility report.

    Never claims reachability beyond actual responses. Missing version fields are
    reported as unknown (not a hard failure) unless status/service mismatch.
    """
    services = {
        "batisse": (get_batisse_service(), f"{config.BATISSE_BASE_URL}/api/health", {"ok"}),
        "wya": (get_wya_service(), f"{config.WYA_BASE_URL}/health/ready", {"ready", "ok"}),
        "tryon": (get_tryon_service(), f"{config.TRYON_BASE_URL}/api/health", {"ok", "healthy"}),
        "velaris": (get_velaris_service(), f"{config.VELARIS_BASE_URL}/api/health", {"ok", "healthy"}),
    }
    report: Dict[str, Any] = {}
    for name, (svc, url, allowed) in services.items():
        expected = {"service": name, "status": next(iter(allowed))}
        try:
            response = await svc.client.get(url)
            try:
                body = response.json()
            except Exception:  # noqa: BLE001 - health contract probe is best-effort
                body = None
            actual = parse_service_contract(body)
            issues = compatibility_issues(expected, actual)
            # version unknown is informational; don't fail hard on missing version
            hard = [i for i in issues if not i.startswith("version mismatch")]
            report[name] = {
                "reachable": response.status_code < 500,
                "http_status": response.status_code,
                "contract": actual,
                "issues": issues,
                "compatible": response.status_code < 300 and not hard,
            }
        except Exception as e:  # noqa: BLE001 - contract probe must report any downstream failure
            report[name] = {
                "reachable": False,
                "http_status": None,
                "contract": None,
                "issues": [f"unreachable: {type(e).__name__}"],
                "compatible": False,
            }
    overall = "ok" if all(v["compatible"] for v in report.values()) else "degraded"
    return {"status": overall, "services": report}


@router.get("/metrics", include_in_schema=False)
def metrics_endpoint(request: Request) -> Response:
    """Prometheus text exposition of in-process gateway metrics."""
    metrics_token = os.getenv("METRICS_AUTH_TOKEN", "").strip()
    metrics_public = os.getenv("METRICS_PUBLIC", "").strip().lower() in ("1", "true", "yes", "on")
    if metrics_token:
        auth_header = request.headers.get("authorization", "")
        bearer = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
        provided = request.headers.get("x-metrics-token", "").strip() or bearer
        if not provided or not hmac.compare_digest(provided, metrics_token):
            raise HTTPException(status_code=401, detail="Unauthorized")
    elif config.ORVYNE_ENV == "production" and not metrics_public:
        raise HTTPException(status_code=403, detail="Metrics endpoint requires METRICS_AUTH_TOKEN or METRICS_PUBLIC=true in production")
    return Response(
        content=metrics_mod.METRICS.render(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )




# ── Dead-letter operations ────────────────────────────────────────────────────

@router.get(
    "/api/admin/jobs/dead-letters",
    tags=["meta"],
    summary="List dead-lettered background jobs (admin)",
)
def admin_dead_letters(
    limit: int = Query(default=50, ge=1, le=200),
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    _require_admin(auth_user_id)
    db = database.get_db_session()
    try:
        return {"dead_letters": job_worker.list_dead_letters(db, limit=limit)}
    finally:
        db.close()


@router.post(
    "/api/admin/jobs/dead-letters/{job_id}/retry",
    tags=["meta"],
    summary="Requeue a dead-lettered background job (admin)",
)
def admin_retry_dead_letter(
    job_id: str,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    _require_admin(auth_user_id)
    db = database.get_db_session()
    try:
        if not job_worker.retry_dead_letter(db, job_id, auth_user_id):
            raise HTTPException(status_code=404, detail="Dead-lettered job not found")
        return {"success": True, "job_id": job_id, "status": "pending"}
    finally:
        db.close()
