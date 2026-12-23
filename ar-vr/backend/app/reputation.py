"""Cross-system player reputation.

Reputation is a read model over durable activity in the systems a player
already uses (friendships, communities, shared world activities, creations,
marketplace sales and boutiques). Nothing here grants spendable value or
mutates state; scores are deterministic for the same database contents so
profile pages, leaderboards and future unlocks agree.
"""

from __future__ import annotations

from typing import Any, Dict, List

from sqlalchemy import func
from sqlalchemy.orm import Session

from . import database

TIERS: List[Dict[str, Any]] = [
    {"key": "newcomer", "name": "Newcomer", "min_score": 0},
    {"key": "neighbour", "name": "Neighbour", "min_score": 25},
    {"key": "connector", "name": "Connector", "min_score": 75},
    {"key": "patron", "name": "Patron", "min_score": 150},
    {"key": "luminary", "name": "Luminary", "min_score": 300},
    {"key": "icon", "name": "Icon", "min_score": 600},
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


def reputation_breakdown(db: Session, user_id: str) -> List[Dict[str, Any]]:
    friends = db.query(func.count(database.Friendship.id)).filter(
        (database.Friendship.user_a_id == user_id) | (database.Friendship.user_b_id == user_id)
    ).scalar() or 0
    communities_owned = db.query(func.count(database.Communities.id)).filter_by(owner_id=user_id).scalar() or 0
    memberships = db.query(func.count(database.CommunityMembers.id)).filter(
        database.CommunityMembers.user_id == user_id,
        database.CommunityMembers.status == "active",
        database.CommunityMembers.role != "owner",
    ).scalar() or 0
    posts = db.query(func.count(database.CommunityPosts.id)).filter(
        database.CommunityPosts.user_id == user_id,
        database.CommunityPosts.deleted_at.is_(None),
    ).scalar() or 0
    public_creations = db.query(func.count(database.Creations.id)).filter(
        database.Creations.creator_id == user_id,
        database.Creations.visibility == "public",
        database.Creations.moderation_status == "approved",
        database.Creations.deleted_at.is_(None),
    ).scalar() or 0
    likes_received = db.query(func.count(database.CreationLikes.id)).join(
        database.Creations,
        database.CreationLikes.creation_id == database.Creations.creation_id,
    ).filter(
        database.Creations.creator_id == user_id,
        database.Creations.deleted_at.is_(None),
    ).scalar() or 0
    marketplace_sales = db.query(func.count(database.MarketplacePurchases.id)).filter_by(
        seller_id=user_id,
    ).scalar() or 0
    boutiques = db.query(database.FashionBoutique).filter_by(owner_id=user_id).all()
    boutique_ids = [row.boutique_id for row in boutiques]
    open_boutiques = sum(1 for row in boutiques if row.status == "open")
    boutique_reputation = sum(max(0, int(row.reputation or 0)) for row in boutiques)
    boutique_sales = 0
    if boutique_ids:
        boutique_sales = db.query(func.count(database.FashionBoutiqueSale.id)).filter(
            database.FashionBoutiqueSale.boutique_id.in_(boutique_ids),
        ).scalar() or 0
    activities = db.query(func.count(database.WorldActivityCompletions.id)).filter_by(
        user_id=user_id,
    ).scalar() or 0
    shared_activities = db.query(func.count(database.WorldActivityCompletions.id)).filter(
        database.WorldActivityCompletions.user_id == user_id,
        database.WorldActivityCompletions.shared_with > 0,
    ).scalar() or 0
    hosted_visits = db.query(func.count(database.HomeVisitSession.id)).filter(
        database.HomeVisitSession.host_user_id == user_id,
        database.HomeVisitSession.status.in_(("active", "ended")),
    ).scalar() or 0

    rows = [
        {"key": "friends", "label": "Friendships", "count": int(friends), "points": _points(friends, 2, 40)},
        {"key": "communities_owned", "label": "Communities founded", "count": int(communities_owned), "points": _points(communities_owned, 12, 36)},
        {"key": "community_memberships", "label": "Community memberships", "count": int(memberships), "points": _points(memberships, 3, 30)},
        {"key": "community_posts", "label": "Community wall posts", "count": int(posts), "points": _points(posts, 2, 40)},
        {"key": "public_creations", "label": "Approved public creations", "count": int(public_creations), "points": _points(public_creations, 5, 50)},
        {"key": "creation_likes", "label": "Likes received on creations", "count": int(likes_received), "points": _points(likes_received, 1, 60)},
        {"key": "marketplace_sales", "label": "Marketplace sales", "count": int(marketplace_sales), "points": _points(marketplace_sales, 4, 40)},
        {"key": "boutiques", "label": "Boutiques operated", "count": int(open_boutiques), "points": _points(open_boutiques, 10, 30)},
        {"key": "boutique_sales", "label": "Boutique sales", "count": int(boutique_sales), "points": _points(boutique_sales, 2, 40)},
        {"key": "boutique_reputation", "label": "Boutique reputation", "count": int(boutique_reputation), "points": min(boutique_reputation * 2, 60)},
        {"key": "world_activities", "label": "Destination activities completed", "count": int(activities), "points": _points(activities, 1, 30)},
        {"key": "shared_activities", "label": "Shared activities completed", "count": int(shared_activities), "points": _points(shared_activities, 2, 30)},
        {"key": "hosted_visits", "label": "Home visits hosted", "count": int(hosted_visits), "points": _points(hosted_visits, 2, 20)},
    ]
    return rows


def reputation_for(db: Session, user_id: str) -> Dict[str, Any]:
    breakdown = reputation_breakdown(db, user_id)
    score = sum(int(row["points"]) for row in breakdown)
    tier = tier_for(score)
    return {
        "user_id": user_id,
        "display_name": _display_name(db, user_id),
        "score": score,
        "tier": tier,
        "breakdown": breakdown,
    }


def reputation_summary(db: Session, user_id: str) -> Dict[str, Any]:
    payload = reputation_for(db, user_id)
    return {
        "score": payload["score"],
        "tier": payload["tier"]["key"],
        "tier_name": payload["tier"]["name"],
    }


def leaderboard(db: Session, *, limit: int = 20) -> List[Dict[str, Any]]:
    accounts = (
        db.query(database.Account)
        .filter(database.Account.is_active.is_(True))
        .all()
    )
    rows = []
    for account in accounts:
        profile = db.query(database.UserProfile).filter_by(user_id=account.id).first()
        if profile is not None and profile.show_in_discovery is False:
            continue
        payload = reputation_for(db, account.id)
        if payload["score"] <= 0:
            continue
        rows.append({
            "user_id": account.id,
            "display_name": payload["display_name"],
            "score": payload["score"],
            "tier": payload["tier"]["key"],
            "tier_name": payload["tier"]["name"],
        })
    rows.sort(key=lambda item: (-item["score"], item["display_name"].lower(), item["user_id"]))
    return rows[: max(1, min(int(limit or 20), 100))]


def rank_for(db: Session, user_id: str) -> int | None:
    rows = leaderboard(db, limit=100)
    for index, row in enumerate(rows, start=1):
        if row["user_id"] == user_id:
            return index
    return None
