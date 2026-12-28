"""ar-vr Integration Layer — Environment-based configuration.

All secrets and settings are loaded from .env files or OS environment variables.
Never commit .env files to version control.
"""

from __future__ import annotations

import os
import secrets
from typing import List, Optional
from urllib.parse import urlparse

from dotenv import load_dotenv

load_dotenv()


# ─── Integration Service Identity ─────────────────────────────────────────────

APP_NAME = os.getenv("APP_NAME", "ar-vr-integration")
APP_VERSION = os.getenv("APP_VERSION", "0.1.0")
DEBUG = os.getenv("DEBUG", "false").lower() == "true"
# Durable background worker (presence outbox bridge, world sweep, NPC tick,
# history jobs). Disable only when a dedicated worker process owns the queue.
ENABLE_JOB_WORKER = os.getenv("ENABLE_JOB_WORKER", "true").strip().lower() in ("1", "true", "yes", "on")
SECURITY_HSTS_ENABLED = os.getenv("SECURITY_HSTS_ENABLED", "false").lower() == "true"
MAX_REQUEST_BYTES = int(os.getenv("MAX_REQUEST_BYTES", str(64 * 1024 * 1024)))

# ─── Service URLs (existing projects) ────────────────────────────────────────

# BATISSE — Floor plan to 3D dollhouse (port 9001)
# Shared secret sent to downstream services as X-Service-Token. Downstream
# services enforce it when their own SERVICE_AUTH_TOKEN is configured.
SERVICE_AUTH_TOKEN = os.getenv("SERVICE_AUTH_TOKEN", "").strip()

BATISSE_BASE_URL = os.getenv(
    "BATISSE_BASE_URL",
    "http://127.0.0.1:9001",
)

# WYA — AI-powered wardrobe intelligence (port 9002)
WYA_BASE_URL = os.getenv(
    "WYA_BASE_URL",
    "http://127.0.0.1:9002",
)

# TryOn — Virtual clothing try-on (port 9003)
TRYON_BASE_URL = os.getenv(
    "TRYON_BASE_URL",
    "http://127.0.0.1:9003",
)

# VELARIS — AI-powered jewellery design (port 9004)
VELARIS_BASE_URL = os.getenv(
    "VELARIS_BASE_URL",
    "http://127.0.0.1:9004",
)

# ─── Authentication ──────────────────────────────────────────────────────────

# Central JWT secret for service-to-service tokens (issued by central auth,
# or generated here for development). User tokens from each project are NEVER
# shared across services; instead, the integration layer validates that a user
# has authorized access to the requested resource via per-project JWTs.
ORVYNE_ENV = os.getenv("ORVYNE_ENV", "development").strip().lower()
_MIN_JWT_SECRET_LENGTH = 32
_INSECURE_JWT_SECRETS = {
    "ar-vr-dev-secret-change-in-production",
    "replace-with-a-long-random-local-development-secret",
}


def _resolve_integration_jwt_secret(value: str, environment: str):
    configured = value.strip()
    insecure = (
        not configured
        or len(configured) < _MIN_JWT_SECRET_LENGTH
        or configured.lower() in _INSECURE_JWT_SECRETS
    )
    if insecure:
        if environment != "development":
            raise RuntimeError("INTEGRATION_JWT_SECRET must be a high-entropy secret outside development")
        return secrets.token_urlsafe(48), True
    return configured, False


INTEGRATION_JWT_SECRET, USING_DEV_JWT_SECRET = _resolve_integration_jwt_secret(
    os.getenv("INTEGRATION_JWT_SECRET", ""),
    ORVYNE_ENV,
)

# ─── Database ─────────────────────────────────────────────────────────────────

# Shared integration database — SQLite for development, PostgreSQL for production.
# Each project retains its own independent database; this is a coordination DB
# for integration metadata only.
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "sqlite:///./arvr_integration.db",
)

# ─── CORS ─────────────────────────────────────────────────────────────────────

_DEFAULT_DEV_CORS_ORIGINS = (
    "http://localhost:2000,http://127.0.0.1:2000,"
    "http://localhost:3000,http://127.0.0.1:3000,"
    "http://localhost:5173,http://127.0.0.1:5173,"
    "http://localhost:4173,http://127.0.0.1:4173"
)


def _normalize_cors_origin(origin: str) -> str:
    value = origin.strip().rstrip("/")
    if not value:
        return ""
    if value == "*" or value.lower() == "null":
        raise RuntimeError("CORS_ORIGINS must not contain wildcard or null origins")
    parsed = urlparse(value)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.netloc
        or parsed.path not in ("", "/")
        or parsed.params
        or parsed.query
        or parsed.fragment
    ):
        raise RuntimeError(f"Invalid CORS origin: {origin!r}")
    return f"{parsed.scheme}://{parsed.netloc}"


def _resolve_cors_origins(raw: Optional[str], environment: str) -> List[str]:
    """Normalize configured origins and refuse permissive/invalid values."""
    configured = raw if raw is not None else (
        _DEFAULT_DEV_CORS_ORIGINS if environment in ("development", "test", "testing") else None
    )
    if configured is None or not configured.strip():
        if environment in ("development", "test", "testing"):
            configured = _DEFAULT_DEV_CORS_ORIGINS
        else:
            raise RuntimeError("CORS_ORIGINS must list allowed frontend origins outside development")
    origins = []
    for item in configured.split(","):
        origin = _normalize_cors_origin(item)
        if origin and origin not in origins:
            origins.append(origin)
    if not origins:
        raise RuntimeError("CORS_ORIGINS must contain at least one valid origin")
    return origins


# Frontend origins that can call the integration API
CORS_ORIGINS = _resolve_cors_origins(os.getenv("CORS_ORIGINS"), ORVYNE_ENV)
# Port isolation: allow the env-configured dev/preview frontend origins
# (defaults unchanged when the env vars are unset).
for _port_var in ("ORVYNE_E2E_FRONTEND_PORT", "ORVYNE_E2E_PREVIEW_PORT"):
    _p = os.getenv(_port_var)
    if _p:
        for _host in ("127.0.0.1", "localhost"):
            _origin = f"http://{_host}:{_p}"
            if _origin not in CORS_ORIGINS:
                CORS_ORIGINS.append(_origin)

# ─── Session Cookie ──────────────────────────────────────────────────────────

AUTH_COOKIE_NAME = os.getenv("ORVYNE_AUTH_COOKIE_NAME", "orvyne_session").strip() or "orvyne_session"
AUTH_COOKIE_SAMESITE = os.getenv("ORVYNE_AUTH_COOKIE_SAMESITE", "lax").strip().lower()
if AUTH_COOKIE_SAMESITE not in {"lax", "strict", "none"}:
    raise RuntimeError("ORVYNE_AUTH_COOKIE_SAMESITE must be lax, strict or none")
AUTH_COOKIE_SECURE = os.getenv(
    "ORVYNE_AUTH_COOKIE_SECURE",
    "true" if ORVYNE_ENV in ("production", "staging") else "false",
).strip().lower() == "true"
if AUTH_COOKIE_SAMESITE == "none" and not AUTH_COOKIE_SECURE:
    raise RuntimeError("SameSite=None session cookies require Secure")
AUTH_COOKIE_DOMAIN = os.getenv("ORVYNE_AUTH_COOKIE_DOMAIN", "").strip() or None

# ─── Model Fallback Chain (for Velaris LLM calls) ───────────────────────────

DEFAULT_MODEL_CHAIN = [
    "google/gemini-2.0-flash-lite",
    "meta-llama/llama-3.2-3b-instruct",
    "mistralai/mistral-7b-instruct",
    "google/gemini-2.5-flash",
]

LUNA_CHAT_MODE = os.getenv("LUNA_CHAT_MODE", "live").strip().lower()
LUNA_LIVE_PROVIDER = os.getenv("LUNA_LIVE_PROVIDER", "wya").strip().lower()
LUNA_MOCK_FIXTURE_PATH = os.getenv("LUNA_MOCK_FIXTURE_PATH", "").strip()
try:
    LUNA_CHAT_TIMEOUT_SECONDS = float(os.getenv("LUNA_CHAT_TIMEOUT_SECONDS", "15"))
except ValueError as exc:
    raise RuntimeError("LUNA_CHAT_TIMEOUT_SECONDS must be a number") from exc

if LUNA_CHAT_MODE not in {"mock", "live"}:
    raise RuntimeError("LUNA_CHAT_MODE must be 'mock' or 'live'")
if LUNA_LIVE_PROVIDER != "wya":
    raise RuntimeError("LUNA_LIVE_PROVIDER must be 'wya'")


# ─── Distributed Tracing (OpenTelemetry) ──────────────────────────────────────

OTel_TRACING_ENABLED = os.getenv("OTel_TRACING_ENABLED", "false").strip().lower() == "true"
OTel_TRACER_EXPORTER = os.getenv("OTel_TRACER_EXPORTER", "none").strip().lower()
OTel_TRACER_ENDPOINT = os.getenv("OTel_TRACER_ENDPOINT", "http://localhost:4317/v1/traces").strip()

# Note: OTel initialization is deferred to the FastAPI lifespan in main.py
# to avoid import-time failures when the opentelemetry SDK is not installed.
if LUNA_CHAT_TIMEOUT_SECONDS <= 0:
    raise RuntimeError("LUNA_CHAT_TIMEOUT_SECONDS must be greater than zero")

# ─── Asset Directories ───────────────────────────────────────────────────────

ASSETS_DIR = os.getenv("ASSETS_DIR", str(__file__.replace("/config.py", "/assets")))
MODELS_DIR = os.getenv("MODELS_DIR", str(__file__.replace("/config.py", "/assets/models")))
TEXTURES_DIR = os.getenv("TEXTURES_DIR", str(__file__.replace("/config.py", "/assets/textures")))
CAPTURES_DIR = os.getenv("CAPTURES_DIR", os.path.join(ASSETS_DIR, "captures"))
GARMENTS_DIR = os.getenv("GARMENTS_DIR", os.path.join(ASSETS_DIR, "garments"))
AVATAR_ASSETS_DIR = os.getenv("AVATAR_ASSETS_DIR", os.path.join(ASSETS_DIR, "avatars"))

# Ensure directories exist
os.makedirs(ASSETS_DIR, exist_ok=True)
os.makedirs(MODELS_DIR, exist_ok=True)
os.makedirs(TEXTURES_DIR, exist_ok=True)
os.makedirs(CAPTURES_DIR, exist_ok=True)
os.makedirs(GARMENTS_DIR, exist_ok=True)


# ─── Account recovery (password reset by email) ───────────────────────────────
# A recovery link is only sent through a configured SMTP server. Without one,
# the gateway reports recovery as unavailable instead of pretending to send.
ORVYNE_PUBLIC_URL = os.getenv("ORVYNE_PUBLIC_URL", "http://127.0.0.1:5173").rstrip("/")
ACCOUNT_RECOVERY_TTL_MINUTES = int(os.getenv("ACCOUNT_RECOVERY_TTL_MINUTES", "30"))
SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USERNAME = os.getenv("SMTP_USERNAME", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "").strip() or SMTP_USERNAME
SMTP_TLS_MODE = os.getenv("SMTP_TLS_MODE", "starttls").strip().lower()  # starttls | ssl | none


def ensure_dirs():
    """Ensure all required directories exist."""
    os.makedirs(ASSETS_DIR, exist_ok=True)
    os.makedirs(MODELS_DIR, exist_ok=True)
    os.makedirs(TEXTURES_DIR, exist_ok=True)
    os.makedirs(CAPTURES_DIR, exist_ok=True)
    os.makedirs(GARMENTS_DIR, exist_ok=True)
