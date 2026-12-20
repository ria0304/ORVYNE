"""Hosted runway shows: entries, audience votes and transparent final scores.

A show is a small multiplayer event: the host opens it, players submit one
look each, the audience casts one vote per show, and the host closes it. Final
rankings combine the deterministic local look judge (70%) with audience share
(30%) so popularity alone can never decide the result, and the breakdown is
stored and returned for every entry.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ..app import database
from .fashion import house as fashion_house
from .game.scoring import score_outfit

MAX_SHOWS_PER_HOST = 3
MAX_ENTRIES = 24
SHOW_STATUSES = ("open", "judging", "closed")


class RunwayError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _clean_text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _show_row(db: Session, show_id: str) -> database.FashionRunwayShow:
    row = db.query(database.FashionRunwayShow).filter_by(show_id=str(show_id or "").strip()).first()
    if row is None:
        raise RunwayError(404, "Runway show not found")
    return row


def _entries(db: Session, show_id: str) -> List[database.FashionRunwayEntry]:
    return (
        db.query(database.FashionRunwayEntry)
        .filter_by(show_id=show_id)
        .order_by(database.FashionRunwayEntry.created_at.asc())
        .all()
    )


def _votes(db: Session, show_id: str) -> List[database.FashionRunwayVote]:
    return db.query(database.FashionRunwayVote).filter_by(show_id=show_id).all()


def _can_manage(db: Session, show: database.FashionRunwayShow, user_id: str) -> bool:
    if show.host_user_id == user_id:
        return True
    if not show.brand_id:
        return False
    try:
        fashion_house.require_brand_role(db, show.brand_id, user_id, ("owner", "manager"))
        return True
    except fashion_house.FashionError:
        return False


def _show_payload(db: Session, show: database.FashionRunwayShow, viewer_id: str) -> Dict[str, Any]:
    entries = _entries(db, show.show_id)
    votes = _votes(db, show.show_id)
    vote_counts: Dict[str, int] = {}
    for vote in votes:
        vote_counts[vote.entry_user_id] = vote_counts.get(vote.entry_user_id, 0) + 1
    my_vote = next((vote.entry_user_id for vote in votes if vote.voter_id == viewer_id), None)
    return {
        "show_id": show.show_id,
        "host_user_id": show.host_user_id,
        "brand_id": show.brand_id,
        "title": show.title,
        "theme": show.theme,
        "venue_id": show.venue_id,
        "status": show.status,
        "max_entries": int(show.max_entries or MAX_ENTRIES),
        "can_manage": _can_manage(db, show, viewer_id),
        "my_entry": next((entry.user_id for entry in entries if entry.user_id == viewer_id), None),
        "my_vote": my_vote,
        "votes": len(votes),
        "judging": dict(show.judging or {}),
        "closed_at": show.closed_at.isoformat() if show.closed_at else None,
        "created_at": show.created_at.isoformat() if show.created_at else None,
        "entries": [
            {
                "user_id": entry.user_id,
                "look": dict(entry.look or {}),
                "score": dict(entry.score or {}),
                "votes": vote_counts.get(entry.user_id, 0),
            }
            for entry in entries
        ],
    }


def create_show(
    db: Session,
    user_id: str,
    *,
    title: str,
    theme: str = "",
    venue_id: str = "",
    brand_id: Optional[str] = None,
    max_entries: int = 12,
) -> Dict[str, Any]:
    cleaned_title = _clean_text(title, 120)
    if not cleaned_title:
        raise RunwayError(422, "A runway show needs a title")
    open_shows = (
        db.query(database.FashionRunwayShow)
        .filter_by(host_user_id=user_id, status="open")
        .count()
    )
    if open_shows >= MAX_SHOWS_PER_HOST:
        raise RunwayError(409, f"You already have {MAX_SHOWS_PER_HOST} open runway shows; close one first")
    brand = _clean_text(brand_id, 64) or None
    if brand:
        fashion_house.require_brand_role(db, brand, user_id, ("owner", "manager", "designer"))
    bounded = max(2, min(int(max_entries or 12), MAX_ENTRIES))
    row = database.FashionRunwayShow(
        show_id=f"show_{uuid.uuid4().hex[:12]}",
        host_user_id=user_id,
        brand_id=brand,
        title=cleaned_title,
        theme=_clean_text(theme, 120),
        venue_id=_clean_text(venue_id, 80),
        status="open",
        max_entries=bounded,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _show_payload(db, row, user_id)


def list_shows(
    db: Session,
    user_id: str,
    *,
    mine: bool = False,
    status: Optional[str] = None,
    limit: int = 20,
) -> List[Dict[str, Any]]:
    query = db.query(database.FashionRunwayShow)
    if mine:
        query = query.filter_by(host_user_id=user_id)
    if status:
        wanted = str(status).strip().lower()
        if wanted not in SHOW_STATUSES:
            raise RunwayError(422, f"status must be one of: {', '.join(SHOW_STATUSES)}")
        query = query.filter_by(status=wanted)
    rows = query.order_by(
        database.FashionRunwayShow.created_at.desc(),
        database.FashionRunwayShow.id.desc(),
    ).limit(max(1, min(int(limit or 20), 50))).all()
    return [_show_payload(db, row, user_id) for row in rows]


def get_show(db: Session, user_id: str, show_id: str) -> Dict[str, Any]:
    return _show_payload(db, _show_row(db, show_id), user_id)


def submit_entry(
    db: Session,
    user_id: str,
    show_id: str,
    *,
    items: Any,
    note: str = "",
) -> Dict[str, Any]:
    show = _show_row(db, show_id)
    if show.status != "open":
        raise RunwayError(409, "This show is no longer accepting looks")
    look = fashion_house.clean_look({"name": _clean_text(note, 80) or "Runway look", "items": items})
    entries = _entries(db, show.show_id)
    existing = next((entry for entry in entries if entry.user_id == user_id), None)
    if existing is None and len(entries) >= int(show.max_entries or MAX_ENTRIES):
        raise RunwayError(409, "This runway line-up is full")
    if existing is not None:
        existing.look = look
        existing.score = {}
    else:
        db.add(database.FashionRunwayEntry(show_id=show.show_id, user_id=user_id, look=look))
    db.commit()
    return _show_payload(db, show, user_id)


def cast_vote(db: Session, user_id: str, show_id: str, entry_user_id: str) -> Dict[str, Any]:
    show = _show_row(db, show_id)
    if show.status not in ("open", "judging"):
        raise RunwayError(409, "Voting is closed for this show")
    target = str(entry_user_id or "").strip()
    if target == user_id:
        raise RunwayError(422, "You cannot vote for your own look")
    if not any(entry.user_id == target for entry in _entries(db, show.show_id)):
        raise RunwayError(404, "That player has no look in this show")
    vote = (
        db.query(database.FashionRunwayVote)
        .filter_by(show_id=show.show_id, voter_id=user_id)
        .first()
    )
    if vote is None:
        db.add(database.FashionRunwayVote(show_id=show.show_id, voter_id=user_id, entry_user_id=target))
    else:
        vote.entry_user_id = target
    db.commit()
    return _show_payload(db, show, user_id)


def close_show(db: Session, user_id: str, show_id: str) -> Dict[str, Any]:
    show = _show_row(db, show_id)
    if not _can_manage(db, show, user_id):
        raise RunwayError(403, "Only the host or the label's managers can close this show")
    if show.status == "closed":
        return _show_payload(db, show, user_id)
    entries = _entries(db, show.show_id)
    if not entries:
        raise RunwayError(422, "A show needs at least one look before it can be judged")
    votes = _votes(db, show.show_id)
    counts: Dict[str, int] = {}
    for vote in votes:
        counts[vote.entry_user_id] = counts.get(vote.entry_user_id, 0) + 1
    top_votes = max(counts.values(), default=0)
    judged: List[tuple[int, database.FashionRunwayEntry]] = []
    for entry in entries:
        rating = score_outfit((entry.look or {}).get("items") or [], show.theme or "runway signature")
        audience = round(100 * counts.get(entry.user_id, 0) / top_votes) if top_votes else 0
        final = round(int(rating["total"]) * 0.7 + audience * 0.3)
        entry.score = {
            **rating,
            "total": final,
            "judge_total": int(rating["total"]),
            "audience": audience,
            "votes": counts.get(entry.user_id, 0),
        }
        judged.append((final, entry))
    judged.sort(key=lambda pair: (-pair[0], pair[1].created_at))
    for rank, (_, entry) in enumerate(judged, start=1):
        entry.score = {**(entry.score or {}), "rank": rank}
    show.status = "closed"
    show.closed_at = datetime.now(timezone.utc)
    show.judging = {
        "closed_by": user_id,
        "entries": len(entries),
        "votes": len(votes),
        "winner_user_id": judged[0][1].user_id,
    }
    db.commit()
    db.refresh(show)
    return _show_payload(db, show, user_id)
