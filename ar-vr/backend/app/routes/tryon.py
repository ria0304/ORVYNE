"""TryOn fitting endpoints extracted from main.py."""
from __future__ import annotations

import hashlib
import re
from typing import Any, Dict
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .. import database
from ..auth import get_current_user, get_tryon_user_id
from ..gateway_helpers import _activity_dedupe, _record_activity, downstream_error
from ..services import fitting_service
from ..services.inventory_service import _clean
from ..services.tryon_service import get_tryon_service

router = APIRouter()

# ── TryOn — Virtual fitting room ──────────────────────────────────────────────

_TRYON_STATIC_PREFIXES = ("/static/cutouts/", "/static/uploads/", "/static/warped/", "/static/")
_TRYON_ASSET_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,180}$")
_TRYON_DATA_IMAGE = re.compile(r"^data:image/(?:png|jpeg|webp);base64,[A-Za-z0-9+/=]+$", re.IGNORECASE)
_MAX_TRYON_DATA_URL = 16 * 1024 * 1024


def validate_tryon_garment_url(value: str) -> str:
    """Reject static URLs that could resolve outside TryOn's asset directories."""
    url = value.strip()
    if not url:
        raise ValueError("garment_image_url must not be empty")
    if url.lower().startswith("data:"):
        if len(url) > _MAX_TRYON_DATA_URL or not _TRYON_DATA_IMAGE.fullmatch(url):
            raise ValueError("garment_image_url must be a supported base64 image data URL")
        return url
    parsed = urlparse(url)
    if parsed.scheme and parsed.scheme not in ("http", "https"):
        raise ValueError("garment_image_url must be an http(s) URL or a local static path")
    if parsed.query or parsed.fragment:
        raise ValueError("garment_image_url must not contain a query or fragment")
    if not parsed.scheme:
        prefix = next((item for item in _TRYON_STATIC_PREFIXES if parsed.path.startswith(item)), None)
        if prefix is None:
            raise ValueError("garment_image_url must be a TryOn local static path")
        name = parsed.path[len(prefix):]
        if not _TRYON_ASSET_NAME.fullmatch(name):
            raise ValueError("garment_image_url must name a single file inside TryOn's static directory")
    return url


class TryOnBody(BaseModel):
    garment_image_url: str = Field(min_length=1, max_length=16 * 1024 * 1024)
    avatar: str = "feminine"        # feminine | masculine | neutral
    category: str = "top"           # top | dress | jacket | bottom

    @field_validator("garment_image_url")
    @classmethod
    def _validate_garment_url(cls, value: str) -> str:
        return validate_tryon_garment_url(value)


def _tryon_item_id(reference: str, category: str) -> str:
    """Canonical, bounded TryOn item identity.

    Short asset references keep their readable id. Long references (notably
    base64 data URLs) are hashed so two distinct garments never collapse into
    the same 255-character-truncated item/transaction key.
    """
    ref = str(reference or "")
    if ref.startswith("data:") or len(ref) > 180:
        digest = hashlib.sha256(f"{category}|{ref}".encode("utf-8")).hexdigest()[:24]
        return f"tryon:{digest}"
    return _clean(f"tryon:{ref}")


def _tryon_garment_payload(body: TryOnBody) -> dict[str, Any]:
    """Build a minimal garment payload from a try-on request for inventory recording."""
    reference = body.garment_image_url or ""
    item_id = _tryon_item_id(reference, body.category or "top")
    is_data_ref = reference.startswith("data:")
    name = f"TryOn {body.category or 'top'} garment" if is_data_ref else _clean(reference) or "TryOn garment"
    return {
        "item_id": item_id,
        "category": body.category or "top",
        "name": name,
        "imageUrl": reference,
        "colors": [],
        "sizes": [],
        "previewType": body.category or "top",
        "fabric": "",
        "style": "",
    }


@router.post("/api/tryon/generate", tags=["tryon"], summary="Generate an image-based try-on preview (deprecated: stand-in body)", deprecated=True)
async def tryon_generate(body: TryOnBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Image-based try-on on TryOn's stand-in body (not a 3D cloth simulation)."""
    if not body.garment_image_url.strip():
        raise HTTPException(status_code=422, detail="garment_image_url must not be empty")
    svc = get_tryon_service()
    try:
        tryon_id = await get_tryon_user_id(auth_user_id)
        try:
            result = await svc.generate_tryon(body.garment_image_url, body.avatar, body.category, tryon_id)
        except httpx.HTTPStatusError as e:
            if e.response.status_code != 401:
                raise
            # TryOn forgot this guest (e.g. its DB was reset): re-create once and retry.
            tryon_id = await get_tryon_user_id(auth_user_id, force_new=True)
            result = await svc.generate_tryon(body.garment_image_url, body.avatar, body.category, tryon_id)
    except Exception as e:
        raise downstream_error("TryOn", e) from e
    _record_activity(auth_user_id, "tryon_generated", {"category": body.category},
                     dedupe_key=_activity_dedupe("tryon_generated", {
                          "garment": body.garment_image_url, "avatar": body.avatar, "category": body.category,
                      }))
    from ..services import inventory_service
    garment = _tryon_garment_payload(body)
    db = database.get_db_session()
    try:
        inventory_service.record_tryon_garment(
            db=db,
            user_id=auth_user_id,
            garment=garment,
            category=body.category,
            commit=True,
        )
    finally:
        db.close()
    return {"source": "tryon", "pipeline": "image-based", **result}


@router.get("/api/tryon/status", tags=["tryon"], summary="TryOn pipeline readiness")
async def tryon_status(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    try:
        return {"source": "tryon", "pipeline": "image-based", **await get_tryon_service().get_tryon_status()}
    except Exception as e:
        raise downstream_error("TryOn", e) from e


class TryOnFitBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    garment: dict[str, Any] = Field(default_factory=dict, max_length=40)
    avatar: dict[str, Any] = Field(default_factory=dict, max_length=40)
    size: str | None = Field(default=None, max_length=8)
    ease_preference: str | None = Field(default=None, max_length=24)


def _saved_body_measurements(auth_user_id: str) -> dict[str, float]:
    """The player's durable bust/waist/hip measurements, if one is saved."""
    db = database.get_db_session()
    try:
        row = db.query(database.FashionBodyProfile).filter_by(user_id=auth_user_id).first()
        raw = dict(row.measurements_cm or {}) if row is not None else {}
    finally:
        db.close()
    measurements: dict[str, float] = {}
    for zone in ("bust", "waist", "hip"):
        try:
            value = float(raw.get(zone) or 0)
        except (TypeError, ValueError):
            continue
        if value > 0:
            measurements[zone] = value
    return measurements if len(measurements) == 3 else {}


@router.post("/api/tryon/fit", tags=["tryon"], summary="Parametric fit report for a garment on the shared avatar")
def tryon_fit(body: TryOnFitBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Size/ease/fabric-behaviour report (Priority 3).

    Deterministic and body-neutral: estimates from the avatar spec's build
    signals and the garment size chart. The live drape itself is simulated
    on the shared avatar in 3D; this endpoint never claims photoreal cloth.
    Saved body measurements fill in when the request carries none, so the
    fitting room and the body-measurements panel judge the same body.
    """
    avatar = dict(body.avatar or {})
    body_value = avatar.get("body")
    body_spec: dict[str, Any] = body_value if isinstance(body_value, dict) else {}
    has_explicit = any(
        key in source
        for source in (avatar, body_spec)
        for key in ("measurements_cm", "measurements")
    )
    if not has_explicit:
        saved = _saved_body_measurements(auth_user_id)
        if saved:
            avatar["measurements_cm"] = saved
    report = fitting_service.fit_report(body.garment, avatar, body.size, body.ease_preference)
    _record_activity(auth_user_id, "tryon_fit_reported", {"category": report["category"], "size": report["size"]})
    return report


