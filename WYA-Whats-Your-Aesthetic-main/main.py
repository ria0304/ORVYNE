import os
import time
import uuid
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.middleware import SlowAPIMiddleware

load_dotenv()

from database import init_db
from logger import get_logger, setup_logging
from rate_limiter import init_rate_limiter
from routers.ai_router import router as ai_router
from routers.auth_router import router as auth_router
from routers.health_router import router as health_router
from routers.luna_router import router as luna_router
from routers.outfit_router import router as outfit_router
from routers.Recommend_router import router as recommend_router
from routers.style_router import router as style_router
from routers.user_router import router as user_router
from routers.wardrobe_router import router as wardrobe_router

setup_logging()
logger = get_logger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────
DEBUG = os.getenv("DEBUG", "false").lower() == "true"

# ── CORS Origins ──────────────────────────────────────────────────────────────
# Production origins from .env (comma-separated)
extra = os.getenv("EXTRA_ORIGINS", "")
if extra:
    allowed_origins = [o.strip() for o in extra.split(",") if o.strip()]
else:
    allowed_origins = []

# Development origins (only if DEBUG=true)
if DEBUG:
    allowed_origins += [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

logger.info("CORS origins configured: %d domains", len(allowed_origins))
logger.info("Allowed origins: %s", allowed_origins)

# ── Lifespan (replaces deprecated @app.on_event) ──────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """FastAPI lifespan context manager (replaces deprecated @app.on_event)"""
    # Startup
    init_db()
    logger.info("WYA backend started — DEBUG=%s, origins=%d", DEBUG, len(allowed_origins))
    yield
    # Shutdown
    logger.info("WYA backend shutting down")

# ── App ───────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="WYA — What's Your Aesthetic",
    description="AI-powered fashion & wardrobe intelligence API",
    version="1.0.0",
    docs_url="/docs" if DEBUG else None,      # Hide Swagger in production
    redoc_url="/redoc" if DEBUG else None,    # Hide ReDoc in production
    lifespan=lifespan,                        # Modern FastAPI lifecycle
)

def _json_safe(value):
    if isinstance(value, float):
        return value if value == value and abs(value) != float("inf") else "non-finite number"
    if isinstance(value, BaseException):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _json_safe(nested) for key, nested in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(nested) for nested in value]
    return value


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [
        {key: value for key, value in error.items() if key not in {"input", "ctx"}}
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": _json_safe(errors)})


init_rate_limiter(app)
app.add_middleware(SlowAPIMiddleware)

# ── Request Logging Middleware ────────────────────────────────────────────────
@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.perf_counter()
    request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex
    request.state.request_id = request_id
    response = await call_next(request)
    duration_ms = (time.perf_counter() - start) * 1000
    response.headers.setdefault("X-Request-Id", request_id)
    for name, value in {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        "Cross-Origin-Opener-Policy": "same-origin",
        "Cross-Origin-Resource-Policy": "same-origin",
    }.items():
        response.headers.setdefault(name, value)
    if request.url.path.startswith("/api"):
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
        )
    logger.info(
        "[%s] %s %s → %s (%.1fms)",
        request_id,
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
    )
    return response

# ── CORS Middleware ───────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "X-Requested-With"],
    expose_headers=["Content-Length", "X-Request-ID"],
    max_age=3600,
)

# ── Root Endpoint ─────────────────────────────────────────────────────────────
@app.get("/")
async def root():
    """Root endpoint — no infra details exposed in production"""
    return {
        "app": "WYA — What's Your Aesthetic",
        "version": "1.0.0",
        "health": "/health",
        "health_ready": "/health/ready",
    }

# ── Routers ───────────────────────────────────────────────────────────────────
app.include_router(auth_router)
app.include_router(wardrobe_router)
app.include_router(outfit_router)
app.include_router(ai_router)
app.include_router(style_router)
app.include_router(user_router)
app.include_router(recommend_router)
app.include_router(health_router)
app.include_router(luna_router)
