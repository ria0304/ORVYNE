"""Bâtisse API entrypoint. Run: ``uvicorn app.main:app --reload``."""
from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from . import config
from .database import init_db
from .errors import install_error_handlers
from .routers import furniture, geometry, processing, projects, uploads
from .service_auth import require_service_token


@asynccontextmanager
async def lifespan(_: FastAPI):
    config.ensure_dirs()
    init_db()
    yield


logger = logging.getLogger("batisse")


def create_app() -> FastAPI:
    app = FastAPI(title="Bâtisse API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"],
    )
    install_error_handlers(app)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        start = time.perf_counter()
        request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers.setdefault("X-Request-Id", request_id)
        logger.info(
            "[%s] %s %s → %s (%.1fms)",
            request_id,
            request.method,
            request.url.path,
            response.status_code,
            (time.perf_counter() - start) * 1000,
        )
        return response

    @app.get("/api/health", tags=["meta"])
    def health():
        import importlib.util
        import shutil

        from .processing.detect import DetectorParams  # noqa: F401

        binary_available = shutil.which("tesseract") is not None
        package_available = importlib.util.find_spec("pytesseract") is not None
        if binary_available and package_available:
            ocr_mode = "tesseract"
            ocr_warning = None
        elif not package_available:
            ocr_mode = "unavailable"
            ocr_warning = "pytesseract is not installed; text and dimensions are inferred without OCR."
        else:
            ocr_mode = "unavailable"
            ocr_warning = "The Tesseract binary is not installed; text and dimensions are inferred without OCR."
        return {
            "status": "ok",
            "version": "0.1.0",
            "tesseract_available": binary_available,
            "ocr_python_package_available": package_available,
            "ocr_binary_available": binary_available,
            "ocr_mode": ocr_mode,
            "ocr_warning": ocr_warning,
        }

    for r in (projects.router, uploads.router, processing.router, geometry.router, furniture.router):
        app.include_router(r, prefix="/api", dependencies=[Depends(require_service_token)])
    return app


app = create_app()
