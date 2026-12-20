"""Private photo albums built from a user's existing world captures.

Captures were already private to their owner. Albums add curation, captions,
location tags and an explicit sharing policy:

- ``private``: only the owner;
- ``friends``: the owner's friends may view;
- ``public``: any signed-in user may view.

Sharing is read-only. Only the owner can add, caption or remove captures, and
only captures the owner actually made can be added. The image bytes remain
served by the owner-scoped capture endpoint; an album never copies or leaks a
capture to someone who is not allowed to see the album.
"""

from __future__ import annotations

import uuid
from typing import Any, Dict, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from ...app import database

VISIBILITIES = ("private", "friends", "public")
MAX_ALBUMS = 30
MAX_ITEMS = 200
MAX_TITLE = 120
MAX_CAPTION = 240
MAX_LOCATION = 120


class AlbumError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _clean(value: str, limit: int) -> str:
    return " ".join((value or "").split())[:limit]


def _visibility(value: str) -> str:
    candidate = (value or "private").strip().lower()
    if candidate not in VISIBILITIES:
        raise AlbumError(422, f"visibility must be one of {', '.join(VISIBILITIES)}")
    return candidate


def _are_friends(db: Session, a: str, b: str) -> bool:
    ua, ub = (a, b) if a < b else (b, a)
    return db.query(database.Friendship).filter_by(user_a_id=ua, user_b_id=ub).first() is not None


def _album_row(db: Session, album_id: str) -> database.PhotoAlbums:
    row = db.query(database.PhotoAlbums).filter_by(album_id=album_id, deleted_at=None).first()
    if row is None:
        raise AlbumError(404, "Album not found")
    return row


def _can_view(db: Session, row: database.PhotoAlbums, viewer_id: str) -> bool:
    if row.user_id == viewer_id:
        return True
    if row.visibility == "public":
        return True
    if row.visibility == "friends":
        return _are_friends(db, row.user_id, viewer_id)
    return False


def _capture_row(db: Session, user_id: str, capture_id: str) -> database.Captures:
    row = db.query(database.Captures).filter_by(user_id=user_id, capture_id=capture_id).first()
    if row is None:
        raise AlbumError(404, "Capture not found")
    return row


def _item_payload(db: Session, item: database.PhotoAlbumItems) -> Dict[str, Any]:
    capture = db.query(database.Captures).filter_by(capture_id=item.capture_id).first()
    return {
        "capture_id": item.capture_id,
        "caption": item.caption,
        "location_tag": item.location_tag,
        "added_at": item.added_at.isoformat() if item.added_at else None,
        "name": capture.name if capture else "",
        "room_id": capture.room_id if capture else None,
        "image_url": f"/api/captures/{item.capture_id}/image",
    }


def _album_payload(db: Session, row: database.PhotoAlbums, viewer_id: Optional[str] = None, include_items: bool = True) -> Dict[str, Any]:
    items = db.query(database.PhotoAlbumItems).filter_by(album_id=row.album_id).order_by(database.PhotoAlbumItems.added_at.asc()).all()
    payload = {
        "album_id": row.album_id,
        "owner_id": row.user_id,
        "title": row.title,
        "description": row.description,
        "visibility": row.visibility,
        "cover_capture_id": row.cover_capture_id,
        "item_count": len(items),
        "is_owner": viewer_id == row.user_id,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
    if include_items:
        payload["items"] = [_item_payload(db, item) for item in items]
    return payload


def create_album(db: Session, user_id: str, title: str, description: str = "", visibility: str = "private") -> Dict[str, Any]:
    cleaned = _clean(title, MAX_TITLE)
    if not cleaned:
        raise AlbumError(422, "Album title must contain at least one visible character")
    count = db.query(database.PhotoAlbums).filter_by(user_id=user_id, deleted_at=None).count()
    if count >= MAX_ALBUMS:
        raise AlbumError(409, f"You can keep at most {MAX_ALBUMS} albums")
    row = database.PhotoAlbums(
        album_id=f"alb_{uuid.uuid4().hex[:16]}",
        user_id=user_id,
        title=cleaned,
        description=_clean(description, 500),
        visibility=_visibility(visibility),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _album_payload(db, row, user_id)


def list_albums(db: Session, user_id: str) -> Dict[str, Any]:
    own = db.query(database.PhotoAlbums).filter_by(user_id=user_id, deleted_at=None).order_by(database.PhotoAlbums.updated_at.desc()).all()
    shared = db.query(database.PhotoAlbums).filter(
        database.PhotoAlbums.user_id != user_id,
        database.PhotoAlbums.deleted_at.is_(None),
        database.PhotoAlbums.visibility.in_(("public", "friends")),
    ).order_by(database.PhotoAlbums.updated_at.desc()).limit(50).all()
    visible = [row for row in shared if _can_view(db, row, user_id)]
    return {
        "albums": [_album_payload(db, row, user_id, include_items=False) for row in own],
        "shared": [_album_payload(db, row, user_id, include_items=False) for row in visible],
        "max_albums": MAX_ALBUMS,
    }


def get_album(db: Session, viewer_id: str, album_id: str) -> Dict[str, Any]:
    row = _album_row(db, album_id)
    if not _can_view(db, row, viewer_id):
        raise AlbumError(404, "Album not found")
    return _album_payload(db, row, viewer_id)


def update_album(
    db: Session,
    user_id: str,
    album_id: str,
    *,
    title: Optional[str] = None,
    description: Optional[str] = None,
    visibility: Optional[str] = None,
    cover_capture_id: Optional[str] = None,
) -> Dict[str, Any]:
    row = _album_row(db, album_id)
    if row.user_id != user_id:
        raise AlbumError(403, "Only the album owner can edit it")
    if title is not None:
        cleaned = _clean(title, MAX_TITLE)
        if not cleaned:
            raise AlbumError(422, "Album title must contain at least one visible character")
        row.title = cleaned
    if description is not None:
        row.description = _clean(description, 500)
    if visibility is not None:
        row.visibility = _visibility(visibility)
    if cover_capture_id is not None:
        if cover_capture_id:
            _capture_row(db, user_id, cover_capture_id)
            row.cover_capture_id = cover_capture_id
        else:
            row.cover_capture_id = None
    db.commit()
    db.refresh(row)
    return _album_payload(db, row, user_id)


def delete_album(db: Session, user_id: str, album_id: str) -> Dict[str, Any]:
    row = _album_row(db, album_id)
    if row.user_id != user_id:
        raise AlbumError(403, "Only the album owner can delete it")
    row.deleted_at = func.now()
    db.commit()
    return {"deleted": True, "album_id": album_id}


def add_capture(db: Session, user_id: str, album_id: str, capture_id: str, caption: str = "", location_tag: str = "") -> Dict[str, Any]:
    row = _album_row(db, album_id)
    if row.user_id != user_id:
        raise AlbumError(403, "Only the album owner can add captures")
    _capture_row(db, user_id, capture_id)
    count = db.query(database.PhotoAlbumItems).filter_by(album_id=album_id).count()
    if count >= MAX_ITEMS:
        raise AlbumError(409, f"An album can hold at most {MAX_ITEMS} captures")
    existing = db.query(database.PhotoAlbumItems).filter_by(album_id=album_id, capture_id=capture_id).first()
    if existing is not None:
        raise AlbumError(409, "That capture is already in the album")
    item = database.PhotoAlbumItems(
        album_id=album_id,
        capture_id=capture_id,
        caption=_clean(caption, MAX_CAPTION),
        location_tag=_clean(location_tag, MAX_LOCATION),
    )
    db.add(item)
    if not row.cover_capture_id:
        row.cover_capture_id = capture_id
    db.commit()
    return _album_payload(db, row, user_id)


def remove_capture(db: Session, user_id: str, album_id: str, capture_id: str) -> Dict[str, Any]:
    row = _album_row(db, album_id)
    if row.user_id != user_id:
        raise AlbumError(403, "Only the album owner can remove captures")
    item = db.query(database.PhotoAlbumItems).filter_by(album_id=album_id, capture_id=capture_id).first()
    if item is None:
        raise AlbumError(404, "Capture is not in this album")
    db.delete(item)
    if row.cover_capture_id == capture_id:
        row.cover_capture_id = None
    db.commit()
    return _album_payload(db, row, user_id)


def export_album(db: Session, viewer_id: str, album_id: str) -> Dict[str, Any]:
    """A portable manifest; image download stays one capture at a time."""
    payload = get_album(db, viewer_id, album_id)
    return {
        "album_id": payload["album_id"],
        "title": payload["title"],
        "description": payload["description"],
        "owner_id": payload["owner_id"],
        "exported_items": [
            {
                "capture_id": item["capture_id"],
                "name": item["name"],
                "caption": item["caption"],
                "location_tag": item["location_tag"],
                "image_url": item["image_url"],
            }
            for item in payload.get("items", [])
        ],
    }
