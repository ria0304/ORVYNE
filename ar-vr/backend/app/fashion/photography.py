"""Fashion photography sessions: studio shoots, consent, editing, editorials.

A photo session is a bounded document (setup + shots + editorial). The
photographer opens it, a credited model must consent before any shot of them is
taken, and the finished shots can be edited and published as a fashion
editorial. Ownership of every image stays with the photographer; the model is
credited on each shot.

The service never renders pixels: it validates and persists the decisions the
3D client and the photo editor consume.
"""
from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from .. import database
from . import society
from .common import (
    FashionSystemError,
    clean_text,
    enum_value,
    normalise_items,
    utcnow,
)

MAX_SHOTS_PER_SESSION = 24

SETUP_FIELDS: Dict[str, tuple[str, ...]] = {
    "lighting": ("soft_key", "hard_flash", "golden_hour", "studio_strobe", "neon", "candle"),
    "background": ("seamless_white", "seamless_black", "editorial_set", "street", "garden", "runway"),
    "camera_angle": ("eye_level", "low_angle", "high_angle", "three_quarter", "profile"),
    "composition": ("rule_of_thirds", "centered", "negative_space", "full_body", "close_up"),
    "lens": ("35mm", "50mm", "85mm", "135mm"),
}
DEFAULT_SETUP = {
    "lighting": "soft_key", "background": "seamless_white", "camera_angle": "eye_level",
    "composition": "rule_of_thirds", "lens": "85mm",
}
POSES: tuple[str, ...] = (
    "editorial", "walk", "over_shoulder", "seated", "profile", "full_turn",
    "close_up", "candid",
)
EXPRESSIONS: tuple[str, ...] = ("neutral", "smile", "smoulder", "laugh", "serene", "fierce")
FILTERS: tuple[str, ...] = ("none", "film", "mono", "warm", "cool", "high_contrast")
CROPS: tuple[str, ...] = ("full", "three_quarter", "portrait", "detail")


def _iso(value: Any) -> Optional[str]:
    return value.isoformat() if value is not None else None


def _payload(row: database.FashionPhotoSession) -> Dict[str, Any]:
    images = list(row.images or [])
    return {
        "session_id": row.session_id,
        "photographer_id": row.photographer_id,
        "model_id": row.model_id,
        "studio_id": row.studio_id,
        "setup": dict(row.setup or {}),
        "consent": bool(row.consent),
        "status": row.status,
        "images": images,
        "shot_count": len(images),
        "editorial": dict(row.editorial or {}),
        "contract_id": row.contract_id,
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def _row(db: Session, session_id: str) -> database.FashionPhotoSession:
    row = db.query(database.FashionPhotoSession).filter_by(session_id=clean_text(session_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Photo session not found")
    return row


def _clean_setup(raw: Any) -> Dict[str, str]:
    setup = dict(DEFAULT_SETUP)
    if raw is None:
        return setup
    if not isinstance(raw, dict):
        raise FashionSystemError(422, "setup must be an object")
    for field, allowed in SETUP_FIELDS.items():
        if field in raw and raw[field] not in (None, ""):
            setup[field] = enum_value(raw[field], allowed, field, setup[field])
    return setup


def open_photo_session(
    db: Session,
    user_id: str,
    *,
    model_id: Any = "",
    studio_id: Any = "",
    setup: Any = None,
    contract_id: Any = "",
) -> Dict[str, Any]:
    """Open a shoot. A credited model other than the photographer must consent."""
    model = clean_text(model_id, 64)
    if model and model != user_id and db.query(database.Account).filter_by(id=model).first() is None:
        raise FashionSystemError(404, "That model does not exist.")
    contract = clean_text(contract_id, 64)
    if contract and db.query(database.FashionContract).filter_by(contract_id=contract, user_id=user_id).first() is None:
        raise FashionSystemError(404, "Contract not found")
    row = database.FashionPhotoSession(
        session_id=f"pho-{uuid.uuid4().hex[:16]}",
        photographer_id=user_id,
        model_id=model,
        studio_id=clean_text(studio_id, 80),
        setup=_clean_setup(setup),
        consent=not model or model == user_id,
        status="ready" if (not model or model == user_id) else "awaiting_consent",
        contract_id=contract or None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _payload(row)


def list_photo_sessions(db: Session, user_id: str, limit: int = 20) -> List[Dict[str, Any]]:
    rows = (
        db.query(database.FashionPhotoSession)
        .filter((database.FashionPhotoSession.photographer_id == user_id) | (database.FashionPhotoSession.model_id == user_id))
        .order_by(database.FashionPhotoSession.created_at.desc())
        .limit(max(1, min(limit, 100)))
        .all()
    )
    return [_payload(row) for row in rows]


def get_photo_session(db: Session, user_id: str, session_id: str) -> Dict[str, Any]:
    row = _row(db, session_id)
    if user_id not in (row.photographer_id, row.model_id):
        raise FashionSystemError(403, "That shoot is private to its photographer and model.")
    return _payload(row)


def set_photo_consent(db: Session, user_id: str, session_id: str, consent: Any = True) -> Dict[str, Any]:
    """Only the credited model can consent to (or withdraw) being photographed."""
    row = _row(db, session_id)
    if not row.model_id:
        raise FashionSystemError(422, "No model is credited on this shoot.")
    if row.model_id != user_id:
        raise FashionSystemError(403, "Only the credited model can consent.")
    row.consent = bool(consent)
    row.status = "ready" if row.consent else "awaiting_consent"
    db.commit()
    db.refresh(row)
    return _payload(row)


def capture_photos(
    db: Session,
    user_id: str,
    session_id: str,
    *,
    poses: Any = None,
    expression: Any = "neutral",
    look: Any = None,
) -> Dict[str, Any]:
    """Take up to eight shots in one pass, recording consent and ownership."""
    row = _row(db, session_id)
    if row.photographer_id != user_id:
        raise FashionSystemError(403, "Only the photographer can take the shots.")
    if row.model_id and row.model_id != user_id and not row.consent:
        raise FashionSystemError(409, "The model has not consented to this shoot.")
    if row.status in ("published", "cancelled"):
        raise FashionSystemError(409, "That shoot is closed.")
    wanted = poses if isinstance(poses, list) else [poses] if poses else ["editorial"]
    if len(wanted) > 8:
        raise FashionSystemError(422, "Take at most eight shots at a time.")
    items = normalise_items(look) if look else []
    images = list(row.images or [])
    if len(images) + len(wanted) > MAX_SHOTS_PER_SESSION:
        raise FashionSystemError(409, f"A shoot holds at most {MAX_SHOTS_PER_SESSION} shots.")
    taken = []
    for raw in wanted:
        pose = enum_value(raw, POSES, "pose", "editorial")
        shot = {
            "shot_id": f"shot-{uuid.uuid4().hex[:12]}",
            "pose": pose,
            "expression": enum_value(expression, EXPRESSIONS, "expression", "neutral"),
            "look": items,
            "owner_id": row.photographer_id,
            "model_id": row.model_id,
            "consent": bool(row.consent),
            "composition": society.ai_photo_composition(items),
            "edits": {},
            "at": _iso(utcnow()),
        }
        images.append(shot)
        taken.append(shot)
    row.images = images
    row.status = "shot"
    db.commit()
    db.refresh(row)
    return {"session": _payload(row), "taken": taken}


def edit_photo(
    db: Session,
    user_id: str,
    session_id: str,
    shot_id: str,
    edits: Any,
) -> Dict[str, Any]:
    """Crop, grade and caption one shot. Only the owner can edit it."""
    row = _row(db, session_id)
    if row.photographer_id != user_id:
        raise FashionSystemError(403, "Only the photographer can edit these shots.")
    images = list(row.images or [])
    target = next((image for image in images if image.get("shot_id") == clean_text(shot_id, 40)), None)
    if target is None:
        raise FashionSystemError(404, "Shot not found")
    if not isinstance(edits, dict):
        raise FashionSystemError(422, "edits must be an object")
    current = dict(target.get("edits") or {})
    if "filter" in edits:
        current["filter"] = enum_value(edits["filter"], FILTERS, "filter", "none")
    if "crop" in edits:
        current["crop"] = enum_value(edits["crop"], CROPS, "crop", "full")
    if "caption" in edits:
        current["caption"] = clean_text(edits["caption"], 200)
    if "retouch" in edits:
        current["retouch"] = clean_text(edits["retouch"], 120)
    target["edits"] = current
    row.images = images
    db.commit()
    db.refresh(row)
    return {"session": _payload(row), "shot": target}


def publish_photo_editorial(
    db: Session,
    user_id: str,
    session_id: str,
    *,
    title: Any,
    caption: Any = "",
    hashtags: Any = None,
) -> Dict[str, Any]:
    """Turn the shoot into a fashion editorial post (the fashion media loop)."""
    row = _row(db, session_id)
    if row.photographer_id != user_id:
        raise FashionSystemError(403, "Only the photographer can publish this shoot.")
    images = list(row.images or [])
    if not images:
        raise FashionSystemError(409, "Take at least one shot before publishing.")
    if row.model_id and row.model_id != user_id and not row.consent:
        raise FashionSystemError(409, "The model has not consented to publication.")
    label = clean_text(title, 80)
    if not label:
        raise FashionSystemError(422, "Give the editorial a title.")
    sections = []
    for index, image in enumerate(images[:12], start=1):
        edits = image.get("edits") or {}
        sections.append({
            "title": f"Look {index}: {image.get('pose', 'editorial')}",
            "body": clean_text(
                edits.get("caption")
                or f"{image.get('pose', 'editorial')} pose, {image.get('expression', 'neutral')} expression, "
                   f"shot on {row.setup.get('lens', '85mm')} with {row.setup.get('lighting', 'soft_key')} lighting.",
                1200,
            ),
            "image": image["shot_id"],
        })
    post = society.publish_editorial(
        db,
        user_id,
        title=label,
        sections=sections,
        cover={"shot_id": images[0]["shot_id"], "background": row.setup.get("background", "")},
        hashtags=hashtags or ["editorial", "photography"],
    )
    row.editorial = {
        "post_id": post["post_id"],
        "title": label,
        "caption": clean_text(caption, 500),
        "shot_count": len(sections),
        "published_at": _iso(utcnow()),
    }
    row.status = "published"
    db.commit()
    db.refresh(row)
    return {"session": _payload(row), "post": post}


def cancel_photo_session(db: Session, user_id: str, session_id: str) -> Dict[str, Any]:
    row = _row(db, session_id)
    if row.photographer_id != user_id:
        raise FashionSystemError(403, "Only the photographer can cancel this shoot.")
    if row.status == "published":
        raise FashionSystemError(409, "That shoot is already published.")
    row.status = "cancelled"
    db.commit()
    db.refresh(row)
    return _payload(row)


def shoot_summary(db: Session, user_id: str, session_id: str) -> Dict[str, Any]:
    """A portfolio-ready summary of one shoot."""
    row = _row(db, session_id)
    if user_id not in (row.photographer_id, row.model_id):
        raise FashionSystemError(403, "That shoot is private to its photographer and model.")
    images = list(row.images or [])
    poses: Dict[str, int] = {}
    for image in images:
        poses[image.get("pose", "editorial")] = poses.get(image.get("pose", "editorial"), 0) + 1
    return {
        "session_id": row.session_id,
        "title": (row.editorial or {}).get("title") or "Untitled shoot",
        "shots": len(images),
        "poses": poses,
        "consent": bool(row.consent),
        "published": row.status == "published",
        "post_id": (row.editorial or {}).get("post_id"),
        "credits": {
            "photographer": row.photographer_id,
            "model": row.model_id or None,
        },
        "owned_by_photographer": all(image.get("owner_id") == row.photographer_id for image in images),
    }


__all__ = [
    "CROPS",
    "EXPRESSIONS",
    "FILTERS",
    "MAX_SHOTS_PER_SESSION",
    "POSES",
    "SETUP_FIELDS",
    "cancel_photo_session",
    "capture_photos",
    "edit_photo",
    "get_photo_session",
    "list_photo_sessions",
    "open_photo_session",
    "publish_photo_editorial",
    "set_photo_consent",
    "shoot_summary",
]
