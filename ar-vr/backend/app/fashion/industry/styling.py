"""Client styling requests: personal, event, celebrity, editorial, runway, wardrobe.

Unlike generic contracts, a styling request carries the client's own
preferences and budget, the stylist's deliverable, review feedback and a
rating. Each request moves through open → active → submitted → approved or
revision, and a client can never approve their own work.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ... import database
from ..common import (
    FashionSystemError,
    bounded_int,
    clean_text,
    enum_value,
    text_list,
    utcnow,
)
from .support import _iso, _new_id

STYLING_KINDS = ("personal", "event", "celebrity", "editorial", "runway", "wardrobe")
STYLING_STATUSES = ("open", "active", "submitted", "revision", "approved", "cancelled")


def _request_payload(row: database.FashionStylingRequest) -> Dict[str, Any]:
    return {
        "request_id": row.request_id, "client_id": row.client_id,
        "stylist_id": row.stylist_id, "kind": row.kind, "title": row.title,
        "brief": dict(row.brief or {}), "budget": int(row.budget or 0),
        "status": row.status, "feedback": list(row.feedback or []),
        "deliverable": dict(row.deliverable or {}), "rating": int(row.rating or 0),
        "created_at": _iso(row.created_at), "updated_at": _iso(row.updated_at),
    }


def _request_row(db: Session, request_id: str) -> database.FashionStylingRequest:
    row = db.query(database.FashionStylingRequest).filter_by(request_id=clean_text(request_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Styling request not found")
    return row


def create_styling_request(
    db: Session,
    client_id: str,
    *,
    kind: Any = "personal",
    title: Any = "",
    brief: Any = None,
    budget: Any = 0,
    stylist_id: Optional[str] = None,
) -> Dict[str, Any]:
    document = brief if isinstance(brief, dict) else {}
    target = clean_text(stylist_id, 64)
    if target and db.query(database.Account).filter_by(id=target).first() is None:
        raise FashionSystemError(404, "That stylist does not exist.")
    row = database.FashionStylingRequest(
        request_id=_new_id("sty"),
        client_id=client_id,
        stylist_id=target or None,
        kind=enum_value(kind, STYLING_KINDS, "kind", "personal"),
        title=clean_text(title, 120) or "Styling request",
        brief={
            "occasion": clean_text(document.get("occasion"), 60),
            "preferences": text_list(document.get("preferences"), 12, 40),
            "avoid": text_list(document.get("avoid"), 12, 40),
            "sizes": document.get("sizes") if isinstance(document.get("sizes"), dict) else {},
            "deadline_day": bounded_int(document.get("deadline_day"), 0, 0, 1_000_000),
            "note": clean_text(document.get("note"), 300),
        },
        budget=bounded_int(budget, 0, 0, 1_000_000),
        status="active" if target else "open",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _request_payload(row)


def list_styling_requests(
    db: Session,
    user_id: str,
    *,
    role: str = "client",
    status: Optional[str] = None,
    limit: int = 30,
) -> List[Dict[str, Any]]:
    q = db.query(database.FashionStylingRequest)
    q = q.filter_by(client_id=user_id) if role == "client" else q.filter_by(stylist_id=user_id)
    if status:
        q = q.filter_by(status=enum_value(status, STYLING_STATUSES, "status", "open"))
    rows = q.order_by(database.FashionStylingRequest.created_at.desc()).limit(max(1, min(limit, 100))).all()
    return [_request_payload(row) for row in rows]


def get_styling_request(db: Session, user_id: str, request_id: str) -> Dict[str, Any]:
    row = _request_row(db, request_id)
    if user_id not in (row.client_id, row.stylist_id):
        raise FashionSystemError(403, "That styling request is not yours.")
    return _request_payload(row)


def accept_styling_request(db: Session, stylist_id: str, request_id: str) -> Dict[str, Any]:
    row = _request_row(db, request_id)
    if row.status != "open":
        raise FashionSystemError(409, "That request is not open.")
    if row.client_id == stylist_id:
        raise FashionSystemError(422, "You cannot style your own request.")
    row.stylist_id = stylist_id
    row.status = "active"
    db.commit()
    db.refresh(row)
    return _request_payload(row)


def submit_styling(
    db: Session,
    stylist_id: str,
    request_id: str,
    *,
    deliverable: Any = None,
) -> Dict[str, Any]:
    row = _request_row(db, request_id)
    if row.stylist_id != stylist_id:
        raise FashionSystemError(403, "Only the assigned stylist can submit this request.")
    if row.status not in ("active", "revision"):
        raise FashionSystemError(409, "That request is not ready for a submission.")
    document = deliverable if isinstance(deliverable, dict) else {}
    row.deliverable = {
        "items": document.get("items") if isinstance(document.get("items"), list) else [],
        "notes": clean_text(document.get("notes"), 1000),
        "moodboard": text_list(document.get("moodboard"), 12, 80),
        "submitted_at": _iso(utcnow()),
    }
    row.status = "submitted"
    db.commit()
    db.refresh(row)
    return _request_payload(row)


def review_styling(
    db: Session,
    client_id: str,
    request_id: str,
    *,
    approve: bool = True,
    feedback: Any = "",
    rating: Any = 0,
) -> Dict[str, Any]:
    row = _request_row(db, request_id)
    if row.client_id != client_id:
        raise FashionSystemError(403, "Only the client can review this request.")
    if row.status != "submitted":
        raise FashionSystemError(409, "Nothing has been submitted yet.")
    entries = list(row.feedback or [])
    entries.append({
        "at": _iso(utcnow()), "text": clean_text(feedback, 300), "approved": bool(approve),
    })
    row.feedback = entries[-20:]
    if approve:
        row.status = "approved"
        row.rating = bounded_int(rating, 3, 0, 5)
        if row.stylist_id:
            career = db.query(database.FashionCareer).filter_by(user_id=row.stylist_id, role="stylist").first()
            if career is not None:
                career.reputation = int(career.reputation or 0) + max(1, row.rating)
    else:
        row.status = "revision"
    db.commit()
    db.refresh(row)
    return _request_payload(row)


def cancel_styling_request(db: Session, client_id: str, request_id: str) -> Dict[str, Any]:
    row = _request_row(db, request_id)
    if row.client_id != client_id:
        raise FashionSystemError(403, "Only the client can cancel this request.")
    if row.status in ("approved", "cancelled"):
        raise FashionSystemError(409, "That request is already finished.")
    row.status = "cancelled"
    db.commit()
    db.refresh(row)
    return _request_payload(row)
