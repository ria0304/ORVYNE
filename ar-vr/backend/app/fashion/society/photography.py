"""Photography sessions, captures and photo editorials."""
from __future__ import annotations

from typing import Any, Dict, List

from sqlalchemy.orm import Session

from ... import database
from ..common import FashionSystemError, clean_text, utcnow
from .support import _iso, _new_id

PHOTO_SETUP_FIELDS: Dict[str, int] = {
    "pose": 40, "expression": 40, "lighting": 40, "angle": 40,
    "background": 60, "lens": 40, "composition": 60, "mood": 40,
}


PHOTO_DEFAULTS = {"lighting": "softbox", "background": "seamless-white", "angle": "eye-level"}


def _clean_photo_setup(raw: Any) -> Dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    cleaned: Dict[str, str] = {}
    for key, limit in PHOTO_SETUP_FIELDS.items():
        if key in raw:
            text = clean_text(raw[key], limit)
            if text:
                cleaned[key] = text
    return cleaned


def _photo_session_payload(row: database.FashionPhotoSession) -> Dict[str, Any]:
    return {
        "session_id": row.session_id, "photographer_id": row.photographer_id,
        "model_id": row.model_id, "studio_id": row.studio_id,
        "setup": dict(row.setup or {}), "consent": bool(row.consent),
        "status": row.status, "editorial": dict(row.editorial or {}),
        "images": list(row.images or []), "contract_id": row.contract_id,
        "created_at": _iso(row.created_at),
    }


def _photo_session_row(db: Session, session_id: str) -> database.FashionPhotoSession:
    row = db.query(database.FashionPhotoSession).filter_by(session_id=clean_text(session_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Photo session not found")
    return row


def open_photo_session(
    db: Session,
    photographer_id: str,
    *,
    model_id: Any = "",
    studio_id: Any = "",
    setup: Any = None,
    consent: bool = False,
    contract_id: Any = "",
) -> Dict[str, Any]:
    model = clean_text(model_id, 64)
    if model and model != photographer_id and not consent:
        raise FashionSystemError(422, "The model must consent before a shoot can start.")
    row = database.FashionPhotoSession(
        session_id=_new_id("shoot"),
        photographer_id=photographer_id,
        model_id=model,
        studio_id=clean_text(studio_id, 80),
        setup={**PHOTO_DEFAULTS, **_clean_photo_setup(setup), "composition": "rule-of-thirds"},
        consent=bool(consent),
        contract_id=clean_text(contract_id, 64) or None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _photo_session_payload(row)


def capture_photo(
    db: Session,
    photographer_id: str,
    session_id: str,
    *,
    settings: Any = None,
) -> Dict[str, Any]:
    row = _photo_session_row(db, session_id)
    if row.photographer_id != photographer_id:
        raise FashionSystemError(403, "Only the photographer can shoot this session.")
    if row.status == "published":
        raise FashionSystemError(409, "That editorial is already published.")
    images = list(row.images or [])
    if len(images) >= 50:
        raise FashionSystemError(409, "The session already holds 50 frames.")
    frame = {
        "frame": len(images) + 1,
        **_clean_photo_setup(row.setup),
        **_clean_photo_setup(settings),
        "captured_at": _iso(utcnow()),
    }
    images.append(frame)
    row.images = images
    row.status = "shooting"
    db.commit()
    db.refresh(row)
    return _photo_session_payload(row)


def publish_photo_editorial(
    db: Session,
    photographer_id: str,
    session_id: str,
    *,
    title: Any,
    note: Any = "",
) -> Dict[str, Any]:
    row = _photo_session_row(db, session_id)
    if row.photographer_id != photographer_id:
        raise FashionSystemError(403, "Only the photographer can publish this session.")
    images = list(row.images or [])
    if not images:
        raise FashionSystemError(409, "Shoot at least one frame before publishing.")
    row.editorial = {
        "title": clean_text(title, 120) or "Untitled editorial",
        "note": clean_text(note, 500),
        "images": images[-10:],
        "published_at": _iso(utcnow()),
    }
    row.status = "published"
    db.commit()
    db.refresh(row)
    return _photo_session_payload(row)


def list_photo_sessions(db: Session, user_id: str) -> List[Dict[str, Any]]:
    rows = (
        db.query(database.FashionPhotoSession)
        .filter((database.FashionPhotoSession.photographer_id == user_id) | (database.FashionPhotoSession.model_id == user_id))
        .order_by(database.FashionPhotoSession.created_at.desc())
        .limit(100)
        .all()
    )
    return [_photo_session_payload(row) for row in rows]
