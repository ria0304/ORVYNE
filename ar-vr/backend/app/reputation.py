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

TIER_ORDER = {tier["key"]: index for index, tier in enumerate(TIERS)}
WHOLESALE_DISCOUNTS: Dict[str, int] = {
    "newcomer": 0,
    "neighbour": 0,
    "connector": 5,
    "patron": 10,
    "luminary": 15,
    "icon": 20,
}


def tier_rank(tier_key: str) -> int:
    return int(TIER_ORDER.get(str(tier_key or "newcomer"), 0))


def perks_for_tier(tier_key: str) -> Dict[str, Any]:
    """Concrete gameplay perks unlocked by a reputation tier."""
    discount = int(WHOLESALE_DISCOUNTS.get(str(tier_key or "newcomer"), 0))
    return {
        "wholesale_discount_percent": discount,
        "premium_supply_access": tier_rank(tier_key) >= tier_rank("connector"),
        "export_market_access": tier_rank(tier_key) >= tier_rank("patron"),
    }


def _display_name_from(account: Any, profile: Any, user_id: str) -> str:
    if profile is not None and profile.display_name:
        return profile.display_name
    if account is not None and account.full_name:
        return account.full_name
    username = (account.username if account else "") or ""
    if username and "@" not in username:
        return username
    return f"Resident {user_id[:6]}"


def _display_name(db: Session, user_id: str) -> str:
    profile = db.query(database.UserProfile).filter_by(user_id=user_id).first()
    account = db.query(database.Account).filter_by(id=user_id).first()
    return _display_name_from(account, profile, user_id)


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

    return _breakdown_from_counts({
        "friends": friends,
        "communities_owned": communities_owned,
        "community_memberships": memberships,
        "community_posts": posts,
        "public_creations": public_creations,
        "creation_likes": likes_received,
        "marketplace_sales": marketplace_sales,
        "open_boutiques": open_boutiques,
        "boutique_sales": boutique_sales,
        "boutique_reputation": boutique_reputation,
        "world_activities": activities,
        "shared_activities": shared_activities,
        "hosted_visits": hosted_visits,
    })


def _breakdown_from_counts(counts: Dict[str, int]) -> List[Dict[str, Any]]:
    def value(key: str) -> int:
        return int(counts.get(key, 0) or 0)

    return [
        {"key": "friends", "label": "Friendships", "count": value("friends"), "points": _points(value("friends"), 2, 40)},
        {"key": "communities_owned", "label": "Communities founded", "count": value("communities_owned"), "points": _points(value("communities_owned"), 12, 36)},
        {"key": "community_memberships", "label": "Community memberships", "count": value("community_memberships"), "points": _points(value("community_memberships"), 3, 30)},
        {"key": "community_posts", "label": "Community wall posts", "count": value("community_posts"), "points": _points(value("community_posts"), 2, 40)},
        {"key": "public_creations", "label": "Approved public creations", "count": value("public_creations"), "points": _points(value("public_creations"), 5, 50)},
        {"key": "creation_likes", "label": "Likes received on creations", "count": value("creation_likes"), "points": _points(value("creation_likes"), 1, 60)},
        {"key": "marketplace_sales", "label": "Marketplace sales", "count": value("marketplace_sales"), "points": _points(value("marketplace_sales"), 4, 40)},
        {"key": "boutiques", "label": "Boutiques operated", "count": value("open_boutiques"), "points": _points(value("open_boutiques"), 10, 30)},
        {"key": "boutique_sales", "label": "Boutique sales", "count": value("boutique_sales"), "points": _points(value("boutique_sales"), 2, 40)},
        {"key": "boutique_reputation", "label": "Boutique reputation", "count": value("boutique_reputation"), "points": min(value("boutique_reputation") * 2, 60)},
        {"key": "world_activities", "label": "Destination activities completed", "count": value("world_activities"), "points": _points(value("world_activities"), 1, 30)},
        {"key": "shared_activities", "label": "Shared activities completed", "count": value("shared_activities"), "points": _points(value("shared_activities"), 2, 30)},
        {"key": "hosted_visits", "label": "Home visits hosted", "count": value("hosted_visits"), "points": _points(value("hosted_visits"), 2, 20)},
    ]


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
        "perks": perks_for_tier(tier["key"]),
    }


def reputation_summary(db: Session, user_id: str) -> Dict[str, Any]:
    payload = reputation_for(db, user_id)
    return {
        "score": payload["score"],
        "tier": payload["tier"]["key"],
        "tier_name": payload["tier"]["name"],
    }


def _bump(counts: Dict[str, Dict[str, int]], user_id: Any, key: str, amount: int = 1) -> None:
    if not user_id:
        return
    bucket = counts.setdefault(str(user_id), {})
    bucket[key] = int(bucket.get(key, 0)) + int(amount or 0)


def _leaderboard_counts(db: Session) -> Dict[str, Dict[str, int]]:
    """Aggregate every reputation counter in constant query count.

    The previous leaderboard ran the full per-user breakdown (14+ queries) for
    every active account. These grouped queries scale with database size, not
    with the number of accounts on the leaderboard.
    """
    counts: Dict[str, Dict[str, int]] = {}
    for user_id, total in (
        db.query(database.Friendship.user_a_id, func.count(database.Friendship.id))
        .group_by(database.Friendship.user_a_id)
        .all()
    ):
        _bump(counts, user_id, "friends", int(total or 0))
    for user_id, total in (
        db.query(database.Friendship.user_b_id, func.count(database.Friendship.id))
        .group_by(database.Friendship.user_b_id)
        .all()
    ):
        _bump(counts, user_id, "friends", int(total or 0))
    for user_id, total in (
        db.query(database.Communities.owner_id, func.count(database.Communities.id))
        .group_by(database.Communities.owner_id)
        .all()
    ):
        _bump(counts, user_id, "communities_owned", int(total or 0))
    for user_id, total in (
        db.query(database.CommunityMembers.user_id, func.count(database.CommunityMembers.id))
        .filter(
            database.CommunityMembers.status == "active",
            database.CommunityMembers.role != "owner",
        )
        .group_by(database.CommunityMembers.user_id)
        .all()
    ):
        _bump(counts, user_id, "community_memberships", int(total or 0))
    for user_id, total in (
        db.query(database.CommunityPosts.user_id, func.count(database.CommunityPosts.id))
        .filter(database.CommunityPosts.deleted_at.is_(None))
        .group_by(database.CommunityPosts.user_id)
        .all()
    ):
        _bump(counts, user_id, "community_posts", int(total or 0))
    for user_id, total in (
        db.query(database.Creations.creator_id, func.count(database.Creations.id))
        .filter(
            database.Creations.visibility == "public",
            database.Creations.moderation_status == "approved",
            database.Creations.deleted_at.is_(None),
        )
        .group_by(database.Creations.creator_id)
        .all()
    ):
        _bump(counts, user_id, "public_creations", int(total or 0))
    for user_id, total in (
        db.query(database.Creations.creator_id, func.count(database.CreationLikes.id))
        .join(database.Creations, database.CreationLikes.creation_id == database.Creations.creation_id)
        .filter(database.Creations.deleted_at.is_(None))
        .group_by(database.Creations.creator_id)
        .all()
    ):
        _bump(counts, user_id, "creation_likes", int(total or 0))
    for user_id, total in (
        db.query(database.MarketplacePurchases.seller_id, func.count(database.MarketplacePurchases.id))
        .group_by(database.MarketplacePurchases.seller_id)
        .all()
    ):
        _bump(counts, user_id, "marketplace_sales", int(total or 0))
    boutiques = db.query(database.FashionBoutique.owner_id, database.FashionBoutique.status, database.FashionBoutique.reputation).all()
    for owner_id, status, rep in boutiques:
        if status == "open":
            _bump(counts, owner_id, "open_boutiques", 1)
        _bump(counts, owner_id, "boutique_reputation", max(0, int(rep or 0)))
    for user_id, total in (
        db.query(database.FashionBoutique.owner_id, func.count(database.FashionBoutiqueSale.id))
        .join(database.FashionBoutiqueSale, database.FashionBoutiqueSale.boutique_id == database.FashionBoutique.boutique_id)
        .group_by(database.FashionBoutique.owner_id)
        .all()
    ):
        _bump(counts, user_id, "boutique_sales", int(total or 0))
    for user_id, total in (
        db.query(database.WorldActivityCompletions.user_id, func.count(database.WorldActivityCompletions.id))
        .group_by(database.WorldActivityCompletions.user_id)
        .all()
    ):
        _bump(counts, user_id, "world_activities", int(total or 0))
    for user_id, total in (
        db.query(database.WorldActivityCompletions.user_id, func.count(database.WorldActivityCompletions.id))
        .filter(database.WorldActivityCompletions.shared_with > 0)
        .group_by(database.WorldActivityCompletions.user_id)
        .all()
    ):
        _bump(counts, user_id, "shared_activities", int(total or 0))
    for user_id, total in (
        db.query(database.HomeVisitSession.host_user_id, func.count(database.HomeVisitSession.id))
        .filter(database.HomeVisitSession.status.in_(("active", "ended")))
        .group_by(database.HomeVisitSession.host_user_id)
        .all()
    ):
        _bump(counts, user_id, "hosted_visits", int(total or 0))
    return counts


def leaderboard(db: Session, *, limit: int = 20) -> List[Dict[str, Any]]:
    accounts = (
        db.query(database.Account)
        .filter(database.Account.is_active.is_(True))
        .all()
    )
    if not accounts:
        return []
    profile_rows = db.query(database.UserProfile).all()
    profiles = {str(row.user_id): row for row in profile_rows}
    counts = _leaderboard_counts(db)
    rows = []
    for account in accounts:
        profile = profiles.get(str(account.id))
        if profile is not None and profile.show_in_discovery is False:
            continue
        breakdown = _breakdown_from_counts(counts.get(str(account.id), {}))
        score = sum(int(row["points"]) for row in breakdown)
        if score <= 0:
            continue
        tier = tier_for(score)
        rows.append({
            "user_id": account.id,
            "display_name": _display_name_from(account, profile, account.id),
            "score": score,
            "tier": tier["key"],
            "tier_name": tier["name"],
        })
    rows.sort(key=lambda item: (-item["score"], item["display_name"].lower(), item["user_id"]))
    return rows[: max(1, min(int(limit or 20), 100))]


def rank_for(db: Session, user_id: str) -> int | None:
    rows = leaderboard(db, limit=100)
    for index, row in enumerate(rows, start=1):
        if row["user_id"] == user_id:
            return index
    return None
