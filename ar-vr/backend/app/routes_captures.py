"""Personal world capture endpoints extracted from main.py."""
from __future__ import annotations

import base64
import binascii
import hashlib
import logging
import base64
import binascii
import hashlib
import logging
import os
import uuid
import uuid
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from . import config, database
from .auth import get_current_user
from .gateway_helpers import _activity_dedupe, _advance_story_for_activity, _record_activity
from .routes_social import _require_visit_context
from .schemas import CaptureSaveBody

logger = logging.getLogger(__name__)

router = APIRouter()

logger = logging.getLogger(__name__)

# ── Personal world captures ────────────────────────────────────────────────────

def _capture_safe_user(user_id: str) -> str:
    safe = "".join(ch for ch in user_id if ch.isalnum() or ch in "-_")[:64]
    return safe or "unknown"


def _capture_user_dir(user_id: str) -> str:
    os.makedirs(config.CAPTURES_DIR, exist_ok=True)
    return config.CAPTURES_DIR


def _capture_summary(row: Any) -> Dict[str, Any]:
    return {
        "capture_id": row.capture_id,
        "name": row.name,
        "room_id": row.room_id,
        "byte_size": row.byte_size,
        "viewpoint": row.viewpoint or {},
        "image_url": f"/api/captures/{row.capture_id}/image",
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get(
    "/api/captures",
    tags=["captures"],
    summary="List the signed-in user's private world captures",
)
def captures_list(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.Captures) \
            .filter_by(user_id=auth_user_id) \
            .order_by(database.Captures.created_at.desc()) \
            .all()
        return {"success": True, "captures": [_capture_summary(row) for row in rows]}
    finally:
        db.close()


@router.post(
    "/api/captures",
    tags=["captures"],
    summary="Save a PNG capture of the signed-in user's current world view",
)
def capture_save(
    capture: CaptureSaveBody,
    request: Request,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot save captures while visiting a host home")
    prefix = "data:image/png;base64,"
    if not capture.data_url.startswith(prefix):
        raise HTTPException(status_code=422, detail="Capture must be a PNG data URL")
    try:
        png = base64.b64decode(capture.data_url[len(prefix):], validate=True)
    except (binascii.Error, ValueError) as __exc_1:
        raise HTTPException(status_code=422, detail="Capture image data is invalid") from __exc_1
    if len(png) < 100 or len(png) > 2_000_000:
        raise HTTPException(status_code=422, detail="Capture image must be a PNG under 2 MB")
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(status_code=422, detail="Capture image is not a PNG")

    cid = uuid.uuid4().hex
    filename = f"{cid}.png"
    path = os.path.join(_capture_user_dir(auth_user_id), filename)
    db = database.get_db_session()
    try:
        with open(path, "wb") as handle:
            handle.write(png)
        row = database.Captures(
            user_id=auth_user_id,
            capture_id=cid,
            name=capture.name.strip(),
            room_id=(capture.room_id or "").strip() or None,
            filename=filename,
            byte_size=len(png),
            viewpoint=capture.viewpoint,
        )
        db.add(row)
        db.commit()
        _record_activity(auth_user_id, "capture_saved", {"room_id": row.room_id}, db=db,
                         dedupe_key=_activity_dedupe("capture_saved", hashlib.sha256(png).hexdigest()))
        _advance_story_for_activity(
            auth_user_id,
            "photography",
            text=f"{row.name} {row.room_id or ''}".strip(),
            venue_id=row.room_id or "",
        )
        return {"success": True, **_capture_summary(row)}
    except Exception as e:
        try:
            os.remove(path)
        except OSError:
            pass
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to save capture: {str(e)[:100]}") from e
    finally:
        db.close()


@router.get(
    "/api/captures/{capture_id}/image",
    tags=["captures"],
    summary="Stream one private world capture PNG",
)
def capture_image(
    capture_id: str,
    auth_user_id: str = Depends(get_current_user),
):
    db = database.get_db_session()
    try:
        row = db.query(database.Captures).filter_by(
            user_id=auth_user_id, capture_id=capture_id
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Capture not found")
        path = os.path.join(_capture_user_dir(auth_user_id), row.filename)
        if not os.path.isfile(path):
            raise HTTPException(status_code=404, detail="Capture image is missing")
        return FileResponse(
            path,
            media_type="image/png",
            filename=f"{row.name or 'capture'}.png",
            headers={"Cache-Control": "no-store, private", "Vary": "Authorization"},
        )
    finally:
        db.close()


@router.delete(
    "/api/captures/{capture_id}",
    tags=["captures"],
    summary="Delete one of the signed-in user's world captures",
)
def capture_delete(
    capture_id: str,
    request: Request,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    if _require_visit_context(request, auth_user_id):
        raise HTTPException(status_code=403, detail="Cannot delete captures while visiting a host home")
    db = database.get_db_session()
    try:
        row = db.query(database.Captures).filter_by(
            user_id=auth_user_id, capture_id=capture_id
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Capture not found")
        path = os.path.join(_capture_user_dir(auth_user_id), row.filename)
        db.delete(row)
        db.commit()
        try:
            os.remove(path)
        except OSError:
            logger.warning("Capture metadata deleted but image file was missing: %s", path)
        return {"success": True, "capture_id": capture_id}
    finally:
        db.close()


