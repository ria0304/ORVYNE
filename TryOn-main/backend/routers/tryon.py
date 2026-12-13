"""Gateway-facing try-on contract.

The ORVYNE gateway calls ``POST /api/tryon`` with a garment image and
``GET /api/tryon/status`` for pipeline readiness. This router adapts those
calls onto the existing ``FittingService`` (the same engine the uploads
pipeline uses), saves the warped preview under the served static directory and
returns its URL.

Honest scope: the result is a parametric 2D fitting warp on the service's
stand-in mannequin, not photoreal generation (CatVTON stays externally
blocked). ``status`` reports exactly that.
"""

from __future__ import annotations

import base64
import secrets
from pathlib import Path
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Header, HTTPException
from PIL import Image
from pydantic import BaseModel, Field

from config import CUTOUTS_DIR, MAX_UPLOAD_BYTES, UPLOADS_DIR, WARPED_DIR
from services.fitting_service import FittingService

router = APIRouter(prefix="/api/tryon", tags=["tryon"])
_fitting = FittingService()


class TryOnRequest(BaseModel):
    avatar: str = Field(default="stand-in", max_length=64)
    garmentImageUrl: str = Field(min_length=1)
    category: str = Field(default="top", max_length=32)


def _read_image(url: str) -> bytes:
    """Load a garment image from a data URL, a remote URL or a served asset."""
    if url.startswith("data:"):
        header, _, payload = url.partition(",")
        if ";base64" not in header:
            raise HTTPException(400, "only base64 data URLs are supported")
        try:
            raw = base64.b64decode(payload, validate=False)
        except ValueError as exc:
            raise HTTPException(400, "the data URL is not valid base64") from exc
    elif url.startswith(("http://", "https://")):
        try:
            response = httpx.get(url, timeout=10.0, follow_redirects=True)
        except httpx.HTTPError as exc:
            raise HTTPException(400, f"garment image could not be fetched: {exc}") from exc
        if response.status_code >= 400:
            raise HTTPException(400, f"garment image fetch failed: HTTP {response.status_code}")
        raw = response.content
    else:
        name = Path(urlparse(url).path).name
        for directory in (UPLOADS_DIR, CUTOUTS_DIR, WARPED_DIR):
            candidate = Path(directory) / name
            if candidate.is_file():
                raw = candidate.read_bytes()
                break
        else:
            raise HTTPException(400, "garment image was not found in this service")
    if not raw:
        raise HTTPException(400, "garment image is empty")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "garment image is too large")
    return raw


@router.get("/status")
def status() -> dict:
    """Pipeline readiness. Photoreal generation is reported as unavailable."""
    return {
        "status": "ok",
        "ready": True,
        "pipeline": "fitting-warp",
        "engine": "FittingService",
        "photoreal": False,
        "note": "Parametric 2D fitting on the stand-in mannequin; photoreal try-on is not available.",
    }


@router.post("")
def generate(payload: TryOnRequest, x_user_id: str | None = Header(default=None)) -> dict:
    """Fit a garment onto the stand-in mannequin and return the preview URL."""
    raw = _read_image(payload.garmentImageUrl)
    try:
        fitted = _fitting.fit_garment(raw, payload.category)
    except Exception as exc:  # noqa: BLE001 - report the engine's own reason
        raise HTTPException(422, f"fitting failed: {exc}") from exc
    image = Image.fromarray(fitted)
    if image.mode != "RGBA":
        image = image.convert("RGBA")
    name = f"tryon-{secrets.token_hex(8)}.png"
    image.save(Path(WARPED_DIR) / name)
    return {
        "url": f"/static/warped/{name}",
        "avatar": payload.avatar,
        "category": payload.category,
        "user": x_user_id or "guest",
        "photoreal": False,
    }
