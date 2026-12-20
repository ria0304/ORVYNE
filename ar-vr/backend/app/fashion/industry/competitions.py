"""Design competitions, entries, voting and judging."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ... import database, mall
from ..common import (
    COMPETITION_KINDS,
    FashionSystemError,
    bounded_float,
    bounded_int,
    clean_text,
    enum_value,
    normalise_items,
    utcnow,
)
from ..wardrobe import rate_outfit
from .support import _day, _iso, _new_id

DEFAULT_CRITERIA = {
    "originality": 0.2, "theme_adherence": 0.2, "colour_harmony": 0.15,
    "coordination": 0.15, "presentation": 0.15, "craft": 0.15,
}


def _competition_payload(row: database.FashionCompetition) -> Dict[str, Any]:
    return {
        "competition_id": row.competition_id, "kind": row.kind, "title": row.title,
        "theme": row.theme, "criteria": dict(row.criteria or {}),
        "starts_day": int(row.starts_day or 0), "ends_day": int(row.ends_day or 0),
        "status": row.status, "entry_fee": int(row.entry_fee or 0),
        "rewards": dict(row.rewards or {}), "judges": list(row.judges or []),
        "results": dict(row.results or {}), "created_at": _iso(row.created_at),
    }


def _entry_payload(row: database.FashionCompetitionEntry) -> Dict[str, Any]:
    return {
        "competition_id": row.competition_id, "user_id": row.user_id,
        "look": dict(row.look or {}), "scores": dict(row.scores or {}),
        "total": round(float(row.total or 0), 3), "votes": int(row.votes or 0),
        "submitted_at": _iso(row.created_at),
    }


def _competition_row(db: Session, competition_id: str) -> database.FashionCompetition:
    row = db.query(database.FashionCompetition).filter_by(competition_id=clean_text(competition_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Competition not found")
    return row


def create_competition(
    db: Session,
    user_id: str,
    *,
    title: Any,
    kind: Any = "styling",
    theme: Any = "",
    criteria: Any = None,
    starts_day: Any = 0,
    ends_day: Any = 7,
    entry_fee: Any = 0,
    rewards: Any = None,
    judges: Any = None,
) -> Dict[str, Any]:
    criteria_doc = dict(DEFAULT_CRITERIA)
    if isinstance(criteria, dict) and criteria:
        criteria_doc = {
            clean_text(key, 32): bounded_float(value, 0.1, 0.0, 1.0)
            for key, value in criteria.items()
            if clean_text(key, 32)
        }
        total = sum(criteria_doc.values())
        if total <= 0:
            raise FashionSystemError(422, "Criteria weights must add up to more than zero.")
        criteria_doc = {key: round(value / total, 3) for key, value in criteria_doc.items()}
    judge_list = [
        clean_text(entry if isinstance(entry, str) else entry.get("user_id"), 64)
        for entry in (judges or [])
    ]
    judge_list = [entry for entry in judge_list if entry and entry != user_id][:5]
    row = database.FashionCompetition(
        competition_id=_new_id("comp"),
        kind=enum_value(kind, COMPETITION_KINDS, "kind", "styling"),
        title=clean_text(title, 120) or "Fashion challenge",
        theme=clean_text(theme, 120),
        criteria=criteria_doc,
        starts_day=_day(starts_day),
        ends_day=max(_day(starts_day) + 1, _day(ends_day)),
        entry_fee=bounded_int(entry_fee, 0, 0, 100_000),
        rewards=rewards if isinstance(rewards, dict) else {},
        judges=judge_list,
        host_id=user_id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _competition_payload(row)


def list_competitions(db: Session, *, status: Optional[str] = None, kind: Optional[str] = None, limit: int = 20) -> List[Dict[str, Any]]:
    q = db.query(database.FashionCompetition)
    if status:
        q = q.filter_by(status=clean_text(status, 16))
    if kind:
        q = q.filter_by(kind=clean_text(kind, 24))
    rows = q.order_by(database.FashionCompetition.created_at.desc()).limit(max(1, min(limit, 100))).all()
    return [_competition_payload(row) for row in rows]


def enter_competition(
    db: Session,
    user_id: str,
    competition_id: str,
    *,
    look: Any,
    day: Any = 0,
) -> Dict[str, Any]:
    row = _competition_row(db, competition_id)
    if row.status != "open":
        raise FashionSystemError(409, "That competition is not open for entries.")
    today = _day(day)
    if today < int(row.starts_day or 0) or today > int(row.ends_day or 0):
        raise FashionSystemError(409, "That competition is outside its entry window.")
    existing = db.query(database.FashionCompetitionEntry).filter_by(
        competition_id=row.competition_id, user_id=user_id,
    ).first()
    if existing is not None:
        raise FashionSystemError(409, "You already entered this competition.")
    items = normalise_items(look.get("items") if isinstance(look, dict) else look)
    if not items:
        raise FashionSystemError(422, "Submit at least one item.")
    if int(row.entry_fee or 0) > 0:
        try:
            mall.apply_credit_delta(
                db, user_id, amount=-int(row.entry_fee), kind="fashion_competition_fee",
                description=f"Entry fee: {row.title}",
                idempotency_key=f"fashion-competition-fee:{row.competition_id}:{user_id}",
                commit=False,
            )
        except mall.MallError as exc:
            db.rollback()
            raise FashionSystemError(exc.status_code, exc.detail) from exc
    entry = database.FashionCompetitionEntry(
        competition_id=row.competition_id,
        user_id=user_id,
        look={"items": items, "caption": clean_text(look.get("caption") if isinstance(look, dict) else "", 200)},
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return _entry_payload(entry)


def vote_competition(db: Session, user_id: str, competition_id: str, entry_user_id: str) -> Dict[str, Any]:
    row = _competition_row(db, competition_id)
    if row.status != "open":
        raise FashionSystemError(409, "Voting is closed.")
    entry = db.query(database.FashionCompetitionEntry).filter_by(
        competition_id=row.competition_id, user_id=clean_text(entry_user_id, 64),
    ).first()
    if entry is None:
        raise FashionSystemError(404, "That entry does not exist.")
    if entry.user_id == user_id:
        raise FashionSystemError(422, "You cannot vote for your own entry.")
    existing = db.query(database.FashionCompetitionVote).filter_by(
        competition_id=row.competition_id, voter_id=user_id,
    ).first()
    if existing is not None:
        raise FashionSystemError(409, "You already voted in this competition.")
    db.add(database.FashionCompetitionVote(
        competition_id=row.competition_id, voter_id=user_id, entry_user_id=entry.user_id,
    ))
    entry.votes = int(entry.votes or 0) + 1
    db.commit()
    return _entry_payload(entry)


def _score_competition_entries(db: Session, row: database.FashionCompetition) -> None:
    entries = db.query(database.FashionCompetitionEntry).filter_by(competition_id=row.competition_id).all()
    if not entries:
        raise FashionSystemError(409, "There are no entries to judge.")
    total_votes = max(1, sum(int(entry.votes or 0) for entry in entries))
    criteria = dict(row.criteria or DEFAULT_CRITERIA)
    for entry in entries:
        rating = rate_outfit(
            (entry.look or {}).get("items"),
            {"occasion": "evening", "theme": row.theme},
        )
        dimensions = {dimension["key"]: dimension["score"] for dimension in rating["dimensions"]}
        scores = {
            "originality": dimensions.get("originality", 0.5),
            "theme_adherence": dimensions.get("theme_match", 0.5),
            "colour_harmony": dimensions.get("colour_harmony", 0.5),
            "coordination": dimensions.get("accessory_coordination", 0.5),
            "presentation": dimensions.get("silhouette", 0.5),
            "craft": dimensions.get("material_coordination", 0.5),
        }
        judge_score = sum(scores.get(key, 0.5) * weight for key, weight in criteria.items())
        vote_share = int(entry.votes or 0) / total_votes
        entry.scores = {
            "criteria": {key: round(value, 3) for key, value in scores.items()},
            "judge": round(judge_score, 3),
            "vote_share": round(vote_share, 3),
        }
        entry.total = round(judge_score * 0.7 + vote_share * 0.3, 3)
    row.status = "judged"
    db.flush()


def judge_competition(db: Session, user_id: str, competition_id: str) -> Dict[str, Any]:
    row = _competition_row(db, competition_id)
    judge_ids = {entry if isinstance(entry, str) else entry.get("user_id") for entry in (row.judges or [])}
    if user_id != row.host_id and user_id not in judge_ids:
        raise FashionSystemError(403, "Only the host or an invited judge can judge this competition.")
    _score_competition_entries(db, row)
    db.commit()
    return competition_leaderboard(db, row.competition_id)


def competition_leaderboard(db: Session, competition_id: str) -> Dict[str, Any]:
    row = _competition_row(db, competition_id)
    entries = (
        db.query(database.FashionCompetitionEntry)
        .filter_by(competition_id=row.competition_id)
        .order_by(database.FashionCompetitionEntry.total.desc(), database.FashionCompetitionEntry.votes.desc())
        .all()
    )
    return {
        "competition": _competition_payload(row),
        "entries": [_entry_payload(entry) for entry in entries],
        "ranked": len(entries) > 0 and any(entry.total for entry in entries),
    }


def close_competition(db: Session, user_id: str, competition_id: str) -> Dict[str, Any]:
    row = _competition_row(db, competition_id)
    if user_id != row.host_id:
        raise FashionSystemError(403, "Only the host can close this competition.")
    entries = (
        db.query(database.FashionCompetitionEntry)
        .filter_by(competition_id=row.competition_id)
        .order_by(database.FashionCompetitionEntry.total.desc())
        .all()
    )
    if not entries:
        raise FashionSystemError(409, "There is nothing to close.")
    if not any(entry.total for entry in entries):
        _score_competition_entries(db, row)
        entries = (
            db.query(database.FashionCompetitionEntry)
            .filter_by(competition_id=row.competition_id)
            .order_by(database.FashionCompetitionEntry.total.desc())
            .all()
        )
    ranking = [
        {"place": index + 1, "user_id": entry.user_id, "total": round(float(entry.total or 0), 3), "votes": int(entry.votes or 0)}
        for index, entry in enumerate(entries)
    ]
    row.status = "closed"
    row.results = {
        "winner": ranking[0]["user_id"],
        "ranking": ranking,
        "closed_at": _iso(utcnow()),
        "criteria": dict(row.criteria or {}),
    }
    winner = db.query(database.FashionCareer).filter_by(user_id=ranking[0]["user_id"], role="stylist").first()
    if winner is not None:
        winner.reputation = int(winner.reputation or 0) + 10
    db.commit()
    return {"competition": _competition_payload(row), "ranking": ranking}
