"""Fashion photography API: studio shoots, consent, editing and editorials.

Business rules live in ``fashion_photography``; these routes authenticate the
player and pass bounded inputs through.
"""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict

from .. import database
from ..auth import get_current_user
from ..fashion import photography as fashion_photography

router = APIRouter(prefix="/api/fashion/photos", tags=["fashion-photography"])


class PhotoBody(BaseModel):
    """Flexible request body; the service layer owns field validation."""

    model_config = ConfigDict(extra="allow")


def _data(body: PhotoBody) -> Dict[str, Any]:
    return body.model_dump()


def _db():
    session = database.get_db_session()
    try:
        yield session
    finally:
        session.close()


@router.post("", summary="Open a fashion photography session")
def open_session(body: PhotoBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "session": fashion_photography.open_photo_session(
        db, auth_user_id, model_id=data.get("model_id", ""), studio_id=data.get("studio_id", ""),
        setup=data.get("setup"), contract_id=data.get("contract_id", ""),
    )}


@router.get("", summary="List your shoots as photographer or model")
def list_sessions(
    limit: int = Query(default=20, ge=1, le=100),
    auth_user_id: str = Depends(get_current_user),
    db=Depends(_db),
) -> Dict[str, Any]:
    return {"sessions": fashion_photography.list_photo_sessions(db, auth_user_id, limit=limit)}


@router.get("/{session_id}", summary="One photo session")
def get_session(session_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"session": fashion_photography.get_photo_session(db, auth_user_id, session_id)}


@router.get("/{session_id}/summary", summary="Portfolio summary of one shoot")
def get_summary(session_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"summary": fashion_photography.shoot_summary(db, auth_user_id, session_id)}


@router.post("/{session_id}/consent", summary="Model consent for the shoot")
def give_consent(session_id: str, body: PhotoBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, "session": fashion_photography.set_photo_consent(
        db, auth_user_id, session_id, consent=data.get("consent", True),
    )}


@router.post("/{session_id}/capture", summary="Take a batch of shots")
def capture(session_id: str, body: PhotoBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_photography.capture_photos(
        db, auth_user_id, session_id, poses=data.get("poses"),
        expression=data.get("expression", "neutral"), look=data.get("look"),
    )}


@router.patch("/{session_id}/shots/{shot_id}", summary="Crop, grade or caption a shot")
def edit_shot(session_id: str, shot_id: str, body: PhotoBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, **fashion_photography.edit_photo(
        db, auth_user_id, session_id, shot_id, _data(body),
    )}


@router.post("/{session_id}/publish", summary="Publish the shoot as a fashion editorial")
def publish(session_id: str, body: PhotoBody, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    data = _data(body)
    return {"success": True, **fashion_photography.publish_photo_editorial(
        db, auth_user_id, session_id, title=data.get("title"), caption=data.get("caption", ""),
        hashtags=data.get("hashtags"),
    )}


@router.delete("/{session_id}", summary="Cancel a shoot")
def cancel(session_id: str, auth_user_id: str = Depends(get_current_user), db=Depends(_db)) -> Dict[str, Any]:
    return {"success": True, "session": fashion_photography.cancel_photo_session(db, auth_user_id, session_id)}
