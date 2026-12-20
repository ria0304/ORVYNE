"""Photo albums endpoints (extracted from main.py)."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends

from ..services import album_service
from ...app import database
from ..auth import get_current_user
from ..schemas import AlbumCreateBody, AlbumItemBody, AlbumUpdateBody

router = APIRouter()


# ── Phase 6: photo albums and shared memories ────────────────────────────────

@router.get("/api/albums", tags=["albums"], summary="My albums and shared albums I can see")
async def albums_list(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return album_service.list_albums(db, auth_user_id)
    finally:
        db.close()


@router.post("/api/albums", status_code=201, tags=["albums"], summary="Create a photo album")
async def album_create(body: AlbumCreateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return album_service.create_album(db, auth_user_id, body.title, body.description, body.visibility)
    finally:
        db.close()


@router.get("/api/albums/{album_id}", tags=["albums"], summary="Album contents if I am allowed to view it")
async def album_get(album_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return album_service.get_album(db, auth_user_id, album_id)
    finally:
        db.close()


@router.put("/api/albums/{album_id}", tags=["albums"], summary="Edit an album I own")
async def album_update(album_id: str, body: AlbumUpdateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return album_service.update_album(
            db, auth_user_id, album_id, title=body.title, description=body.description,
            visibility=body.visibility, cover_capture_id=body.cover_capture_id,
        )
    finally:
        db.close()


@router.delete("/api/albums/{album_id}", tags=["albums"], summary="Delete an album I own")
async def album_delete(album_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return album_service.delete_album(db, auth_user_id, album_id)
    finally:
        db.close()


@router.post("/api/albums/{album_id}/items", tags=["albums"], summary="Add one of my captures to an album")
async def album_add_item(album_id: str, body: AlbumItemBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return album_service.add_capture(db, auth_user_id, album_id, body.capture_id, body.caption, body.location_tag)
    finally:
        db.close()


@router.delete("/api/albums/{album_id}/items/{capture_id}", tags=["albums"], summary="Remove a capture from an album I own")
async def album_remove_item(album_id: str, capture_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return album_service.remove_capture(db, auth_user_id, album_id, capture_id)
    finally:
        db.close()


@router.get("/api/albums/{album_id}/export", tags=["albums"], summary="Export an album manifest I can view")
async def album_export(album_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return album_service.export_album(db, auth_user_id, album_id)
    finally:
        db.close()


