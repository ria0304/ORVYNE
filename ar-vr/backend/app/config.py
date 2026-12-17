"""ar-vr Integration Layer — Environment-based configuration.

All secrets and settings are loaded from .env files or OS environment variables.
Never commit .env files to version control.
"""

from __future__ import annotations

import os
import secrets
from typing import List, Optional

from dotenv import load_dotenv

load_dotenv()


# ─── Integration Service Identity ─────────────────────────────────────────────

APP_NAME = os.getenv("APP_NAME", "ar-vr-integration")
APP_VERSION = os.getenv("APP_VERSION", "0.1.0")
DEBUG = os.getenv("DEBUG", "false").lower() == "true"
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

# Frontend origins that can call the integration API
CORS_ORIGINS = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:2000,http://127.0.0.1:2000,http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173",
).split(",")
# Port isolation: allow the env-configured dev/preview frontend origins
# (defaults unchanged when the env vars are unset).
for _port_var in ("ORVYNE_E2E_FRONTEND_PORT", "ORVYNE_E2E_PREVIEW_PORT"):
    _p = os.getenv(_port_var)
    if _p:
        for _host in ("127.0.0.1", "localhost"):
            _origin = f"http://{_host}:{_p}"
            if _origin not in CORS_ORIGINS:
                CORS_ORIGINS.append(_origin)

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


def ensure_dirs():
    """Ensure all required directories exist."""
    os.makedirs(ASSETS_DIR, exist_ok=True)
    os.makedirs(MODELS_DIR, exist_ok=True)
    os.makedirs(TEXTURES_DIR, exist_ok=True)
    os.makedirs(CAPTURES_DIR, exist_ok=True)
    os.makedirs(GARMENTS_DIR, exist_ok=True)
