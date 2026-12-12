"""Central configuration: filesystem paths, CORS origins, upload limits.

Everything here is read from the environment (see .env.example) so the
same code runs unmodified in dev, CI, or a container.
"""
import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent

# --- Storage ---
STORAGE_DIR = BACKEND_DIR / "storage"
UPLOADS_DIR = STORAGE_DIR / "uploads"
CUTOUTS_DIR = STORAGE_DIR / "cutouts"
WARPED_DIR = STORAGE_DIR / "warped"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
CUTOUTS_DIR.mkdir(parents=True, exist_ok=True)
WARPED_DIR.mkdir(parents=True, exist_ok=True)

# --- Database ---
DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{BACKEND_DIR / 'tryon.db'}")

# --- CORS ---
_default_origins = "http://localhost:3002,http://127.0.0.1:3002"
CORS_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("CORS_ORIGINS", _default_origins).split(",")
    if origin.strip()
]

# --- Uploads ---
MAX_UPLOAD_BYTES = int(os.environ.get("MAX_UPLOAD_BYTES", 15 * 1024 * 1024))  # 15MB
MAX_IMAGE_DIMENSION = int(os.environ.get("MAX_IMAGE_DIMENSION", 8000))
MAX_IMAGE_PIXELS = int(os.environ.get("MAX_IMAGE_PIXELS", 40_000_000))
MIN_IMAGE_DIMENSION = int(os.environ.get("MIN_IMAGE_DIMENSION", 16))
ALLOWED_UPLOAD_CONTENT_TYPES = {"image/png", "image/jpeg", "image/jpg", "image/webp"}

# --- Server ---
PORT = int(os.environ.get("PORT", 8000))
