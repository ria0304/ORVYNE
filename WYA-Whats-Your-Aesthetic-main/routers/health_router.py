import logging
import time
from datetime import datetime

from database import get_db
from fastapi import APIRouter
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/health", tags=["health"])

startup_time = time.time()

@router.get("")
async def health_check():
    """Liveness probe - returns if the app is running"""
    return {
        "status": "ok",
        "timestamp": datetime.utcnow().isoformat()
    }

@router.get("/ready")
async def readiness_check():
    """Readiness probe - checks if the app is ready to serve traffic"""
    database_status = "unavailable"
    conn = None
    try:
        conn = get_db()
        conn.execute("SELECT 1").fetchone()
        database_status = "ok"
    except Exception:
        logger.warning("unexpected error in %s", "readiness_check", exc_info=True)
        database_status = "unavailable"
    finally:
        if conn is not None:
            conn.close()
    body = {
        "status": "ready" if database_status == "ok" else "degraded",
        "checks": {"database": database_status},
        "database": database_status,
        "uptime_seconds": int(time.time() - startup_time),
    }
    if database_status != "ok":
        return JSONResponse(status_code=503, content=body)
    return body

@router.get("/info")
async def health_info():
    """Returns build and deployment information"""
    uptime_seconds = int(time.time() - startup_time)
    return {
        "app": "WYA — What's Your Aesthetic",
        "version": "1.0.0",
        "uptime_seconds": uptime_seconds,
        "environment": "production"
    }
