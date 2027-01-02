"""Player-to-player relationship progression read model.

Relationships grow from durable shared history: friendship, completed shared
activities, accepted home visits, gifts, closet swaps and completed trades.
Nothing here mutates state or grants rewards; tiers are deterministic for the
same database contents so profiles, friend lists and relationship pages agree.
"""

from __future__ import annotations

from typing import Any, Dict, List, Set

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from . import database

TIERS: List[Dict[str, Any]] = [
    {"key": "new_face", "name": "New face", "min_score": 0},
    {"key": "acquaintance", "name": "Acquaintance", "min_score": 5},
    {"key": "neighbour", "name": "Neighbour", "min_score": 15},
    {"key": "confidant", "name": "Confidant", "min_score": 30},
    {"key": "kindred", "name": "Kindred", "min_score": 55},
]


def _display_name(db: Session, user_id: str) -> str:
    profile = db.query(database.UserProfile).filter_by(user_id=user_id).first()
    account = db.query(database.Account).filter_by(id=user_id).first()
    if profile is not None and profile.display_name:
        return profile.display_name
    if account is not None and account.full_name:
        return account.full_name
    username = (account.username if account else "") or ""
    if username and "@" not in username:
        return username
    return f"Resident {user_id[:6]}"


def tier_for(score: int) -> Dict[str, Any]:
    current = TIERS[0]
    for tier in TIERS:
        if score >= int(tier["min_score"]):
            current = tier
        else:
            break
    index = TIERS.index(current)
    nxt = TIERS[index + 1] if index + 1 < len(TIERS) else None
    return {
        "key": current["key"],
        "name": current["name"],
        "min_score": int(current["min_score"]),
        "next": dict(nxt) if nxt else None,
        "to_next": max(0, int(nxt["min_score"]) - score) if nxt else 0,
    }


def _points(count: int, weight: int, cap: int) -> int:
    return min(max(0, int(count)) * weight, cap)


def _are_friends(db: Session, a: str, b: str) -> bool:
    ua, ub = (a, b) if a < b else (b, a)
    return db.query(database.Friendship).filter_by(user_a_id=ua, user_b_id=ub).first() is not None


def _shared_activity_ids(db: Session, a: str, b: str) -> Set[str]:
    rows = db.query(database.ActivityEvents).filter(
        or_(database.ActivityEvents.user_id == a, database.ActivityEvents.user_id == b),
        database.ActivityEvents.kind == "shared_activity_completed",
    ).all()
    ids: Set[str] = set()
    for row in rows:
        detail = row.detail if isinstance(row.detail, dict) else {}
        raw_participants = detail.get("participants")
        participants = raw_participants if isinstance(raw_participants, list) else []
        other = b if row.user_id == a else a
        if other in participants:
            ids.add(str(detail.get("activity_id") or row.event_id))
    return ids


def _pair_counts(db: Session, a: str, b: str) -> Dict[str, int]:
    visits = db.query(func.count(database.HomeVisitSession.id)).filter(
        or_(
            (database.HomeVisitSession.host_user_id == a) & (database.HomeVisitSession.visitor_user_id == b),
            (database.HomeVisitSession.host_user_id == b) & (database.HomeVisitSession.visitor_user_id == a),
        ),
        database.HomeVisitSession.status.in_(("active", "ended")),
    ).scalar() or 0
    gifts = db.query(func.count(database.GiftTransfer.id)).filter(
        or_(
            (database.GiftTransfer.sender_id == a) & (database.GiftTransfer.receiver_id == b),
            (database.GiftTransfer.sender_id == b) & (database.GiftTransfer.receiver_id == a),
        ),
        database.GiftTransfer.status == "completed",
    ).scalar() or 0
    swaps = db.query(func.count(database.ClosetSwap.id)).filter(
        or_(
            (database.ClosetSwap.owner_id == a) & (database.ClosetSwap.borrower_id == b),
            (database.ClosetSwap.owner_id == b) & (database.ClosetSwap.borrower_id == a),
        ),
    ).scalar() or 0
    trades = db.query(func.count(database.TradeOffer.id)).filter(
        or_(
            (database.TradeOffer.sender_id == a) & (database.TradeOffer.receiver_id == b),
            (database.TradeOffer.sender_id == b) & (database.TradeOffer.receiver_id == a),
        ),
        database.TradeOffer.status == "accepted",
    ).scalar() or 0
    return {
        "shared_activities": len(_shared_activity_ids(db, a, b)),
        "home_visits": int(visits),
        "gifts": int(gifts),
        "closet_swaps": int(swaps),
        "trades": int(trades),
    }


def relationship_breakdown(db: Session, a: str, b: str) -> List[Dict[str, Any]]:
    counts = _pair_counts(db, a, b)
    friends = 1 if _are_friends(db, a, b) else 0
    rows = [
        {"key": "friendship", "label": "Friendship", "count": friends, "points": _points(friends, 10, 10)},
        {"key": "shared_activities", "label": "Shared activities completed", "count": counts["shared_activities"], "points": _points(counts["shared_activities"], 4, 20)},
        {"key": "home_visits", "label": "Home visits together", "count": counts["home_visits"], "points": _points(counts["home_visits"], 6, 24)},
        {"key": "gifts", "label": "Gifts exchanged", "count": counts["gifts"], "points": _points(counts["gifts"], 2, 10)},
        {"key": "closet_swaps", "label": "Closet swaps", "count": counts["closet_swaps"], "points": _points(counts["closet_swaps"], 2, 8)},
        {"key": "trades", "label": "Completed trades", "count": counts["trades"], "points": _points(counts["trades"], 3, 12)},
    ]
    return rows


def relationship_for(db: Session, viewer_id: str, other_id: str) -> Dict[str, Any]:
    breakdown = relationship_breakdown(db, viewer_id, other_id)
    score = sum(int(row["points"]) for row in breakdown)
    tier = tier_for(score)
    return {
        "user_id": other_id,
        "display_name": _display_name(db, other_id),
        "is_friend": _are_friends(db, viewer_id, other_id),
        "score": score,
        "tier": tier,
        "breakdown": breakdown,
        "interactions": sum(int(row["count"]) for row in breakdown if row["key"] != "friendship"),
    }


def relationship_summary(db: Session, viewer_id: str, other_id: str) -> Dict[str, Any]:
    payload = relationship_for(db, viewer_id, other_id)
    return {
        "score": payload["score"],
        "tier": payload["tier"]["key"],
        "tier_name": payload["tier"]["name"],
        "to_next": payload["tier"]["to_next"],
    }


def _candidate_ids(db: Session, user_id: str) -> Set[str]:
    ids: Set[str] = set()
    friends = db.query(database.Friendship).filter(
        or_(database.Friendship.user_a_id == user_id, database.Friendship.user_b_id == user_id)
    ).all()
    for row in friends:
        other = row.user_b_id if row.user_a_id == user_id else row.user_a_id
        if other and other != user_id:
            ids.add(other)
    activities = db.query(database.ActivityEvents).filter(
        database.ActivityEvents.user_id == user_id,
        database.ActivityEvents.kind == "shared_activity_completed",
    ).all()
    for row in activities:
        detail = row.detail if isinstance(row.detail, dict) else {}
        raw_participants = detail.get("participants")
        participants = raw_participants if isinstance(raw_participants, list) else []
        for other in participants:
            if isinstance(other, str) and other and other != user_id:
                ids.add(other)
    visits = db.query(database.HomeVisitSession).filter(
        or_(database.HomeVisitSession.host_user_id == user_id, database.HomeVisitSession.visitor_user_id == user_id),
        database.HomeVisitSession.status.in_(("active", "ended")),
    ).all()
    for row in visits:
        other = row.visitor_user_id if row.host_user_id == user_id else row.host_user_id
        if other and other != user_id:
            ids.add(other)
    gifts = db.query(database.GiftTransfer).filter(
        or_(database.GiftTransfer.sender_id == user_id, database.GiftTransfer.receiver_id == user_id),
        database.GiftTransfer.status == "completed",
    ).all()
    for row in gifts:
        other = row.receiver_id if row.sender_id == user_id else row.sender_id
        if other and other != user_id:
            ids.add(other)
    swaps = db.query(database.ClosetSwap).filter(
        or_(database.ClosetSwap.owner_id == user_id, database.ClosetSwap.borrower_id == user_id)
    ).all()
    for row in swaps:
        other = row.borrower_id if row.owner_id == user_id else row.owner_id
        if other and other != user_id:
            ids.add(other)
    trades = db.query(database.TradeOffer).filter(
        or_(database.TradeOffer.sender_id == user_id, database.TradeOffer.receiver_id == user_id),
        database.TradeOffer.status == "accepted",
    ).all()
    for row in trades:
        other = row.receiver_id if row.sender_id == user_id else row.sender_id
        if other and other != user_id:
            ids.add(other)
    return ids


def relationships_for_user(db: Session, user_id: str, *, limit: int = 100) -> List[Dict[str, Any]]:
    rows = [relationship_for(db, user_id, other_id) for other_id in _candidate_ids(db, user_id)]
    rows = [row for row in rows if row["score"] > 0 or row["is_friend"]]
    rows.sort(key=lambda item: (-item["score"], item["display_name"].lower(), item["user_id"]))
    return rows[: max(1, min(int(limit or 100), 100))]
