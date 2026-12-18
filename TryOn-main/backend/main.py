"""TryOn FastAPI app: wires up CORS, static file serving, DB init, and every
router (users, garments, outfits, uploads, meta, strap analysis).

NOTE: this file was overwritten during the mannequin-swap merge with the
`3d-mannequin-garment-viewer` project's standalone strap-analysis backend,
which dropped every route below except /api/health. The routers themselves
(routers/*.py) were untouched and still work — they just weren't being
included anywhere. Restored here; the strap-analysis endpoints from that
merge are preserved as routers/strap_analysis.py and included alongside
the original routers rather than being dropped.
"""
import logging
import time
import uuid

from config import (
    CORS_ORIGINS,
    CUTOUTS_DIR,
    UPLOADS_DIR,
    WARPED_DIR,
)
from database.database import init_db
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from routers import garments, meta, outfits, strap_analysis, tryon, uploads, users

app = FastAPI(
    title="TryOn Backend",
    description=(
        "FastAPI backend for TryOn: garment upload/cutout/classification "
        "and outfit building."
    ),
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "X-User-Id"],
)


logger = logging.getLogger("tryon")


@app.middleware("http")
async def security_headers(request: Request, call_next):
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
    return response


@app.on_event("startup")
def on_startup():
    init_db()


app.mount("/static/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")
app.mount("/static/cutouts", StaticFiles(directory=str(CUTOUTS_DIR)), name="cutouts")
app.mount("/static/warped", StaticFiles(directory=str(WARPED_DIR)), name="warped")

app.include_router(users.router)
app.include_router(garments.router)
app.include_router(outfits.router)
app.include_router(uploads.router)
app.include_router(meta.router)
app.include_router(strap_analysis.router)
app.include_router(tryon.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}


if __name__ == "__main__":
    import os

    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
