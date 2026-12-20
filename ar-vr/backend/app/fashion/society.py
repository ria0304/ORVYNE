"""Fashion society 2.0: social network, trends, NPC culture, events, AI, multiplayer.

This is the shared-world half of the fashion system:

- **Fashion social graph**: profiles, handles, follows, outfit posts, likes,
  bookmarks, comments, hashtags, discovery, feeds, privacy and moderation.
- **Living trends**: seeded trends with an explicit lifecycle, regional
  spread, forecasting, weekly advancement and player influence.
- **NPC fashion culture**: every NPC gets a deterministic style identity,
  wardrobe, budget and trend stance; they shop, dress for occasions, follow
  trends, form relationships and react to player outfits.
- **Fashion calendar**: player/NPC events with invitations, registration,
  attendance and history.
- **Destinations**: the fashion places of ORVYNE and what can be done there.
- **AI assistance**: deterministic local implementations for outfit
  suggestions, style analysis, design feedback, descriptions, lookbooks,
  campaign copy, accessibility text, content safety and judging assistance.
  A configured model provider can replace the prose, but every feature has an
  offline-safe answer and never claims a model was used when it was not.
- **Multiplayer sessions**: collaborative styling/design/show sessions with
  optimistic concurrency and reconnect recovery.

NPC identities and trend lifecycles are deterministic: the same NPC id or
the same week always produces the same outcome, so two gateways agree.
"""
from __future__ import annotations

import hashlib
import uuid
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy.orm import Session

from ...app import database
from .common import MAX_POSTS_PER_DAY, MAX_SESSIONS_PARTICIPANTS, OCCASIONS, SEASONS, STYLE_AESTHETICS, TREND_STATES, VISIBILITIES, FashionSystemError, bounded_float, bounded_int, clamp, clean_text, colour_list, enum_value, hex_colour, normalise_items, slugify, stable_id, text_list, utcnow
from .industry import CATALOGUE_SEED, brand_profile
from .wardrobe import colour_harmony, organise_wardrobe, rate_outfit, recommend_outfits

# ── Shared helpers ──────────────────────────────────────────────────────


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:16]}"


def _iso(value: Any) -> Optional[str]:
    return value.isoformat() if value is not None else None


def _day(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def _digest(text: str) -> int:
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest(), 16)


# ── Social fashion network ─────────────────────────────────────────────


def _profile_payload(row: database.FashionProfile) -> Dict[str, Any]:
    return {
        "user_id": row.user_id, "handle": row.handle, "bio": row.bio,
        "style_identity": dict(row.style_identity or {}),
        "followers": int(row.followers or 0), "following": int(row.following or 0),
        "privacy": row.privacy, "portfolio_public": bool(row.portfolio_public),
        "created_at": _iso(row.created_at),
    }


def ensure_profile(db: Session, user_id: str, handle: Any = None) -> database.FashionProfile:
    row = db.query(database.FashionProfile).filter_by(user_id=user_id).first()
    if row is not None:
        return row
    base = slugify(handle or f"style-{user_id[-6:]}", 30)
    candidate = base
    for index in range(2, 100):
        if db.query(database.FashionProfile).filter_by(handle=candidate).first() is None:
            break
        candidate = f"{base}-{index}"[:40]
    row = database.FashionProfile(user_id=user_id, handle=candidate)
    db.add(row)
    db.flush()
    return row


def get_profile(db: Session, user_id: str) -> Dict[str, Any]:
    row = ensure_profile(db, user_id)
    db.commit()
    payload = _profile_payload(row)
    payload["posts"] = (
        db.query(database.FashionPost)
        .filter_by(user_id=user_id, status="visible")
        .count()
    )
    return payload


def update_profile(db: Session, user_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
    row = ensure_profile(db, user_id)
    if "handle" in patch and patch["handle"] is not None:
        handle = slugify(patch["handle"], 30)
        taken = db.query(database.FashionProfile).filter(
            database.FashionProfile.handle == handle,
            database.FashionProfile.user_id != user_id,
        ).first()
        if taken is not None:
            raise FashionSystemError(409, "That handle is already taken.")
        row.handle = handle
    if "bio" in patch and patch["bio"] is not None:
        row.bio = clean_text(patch["bio"], 280)
    if "privacy" in patch and patch["privacy"] is not None:
        row.privacy = enum_value(patch["privacy"], ("public", "followers", "private"), "privacy", "public")
    if "portfolio_public" in patch and patch["portfolio_public"] is not None:
        row.portfolio_public = bool(patch["portfolio_public"])
    if "style_identity" in patch and isinstance(patch["style_identity"], dict):
        identity = dict(row.style_identity or {})
        for key in ("aesthetic", "palette", "inspiration", "signature"):
            if key in patch["style_identity"]:
                if key == "palette":
                    identity[key] = colour_list(patch["style_identity"][key])
                else:
                    identity[key] = clean_text(patch["style_identity"][key], 80)
        row.style_identity = identity
    db.commit()
    db.refresh(row)
    return _profile_payload(row)


def follow(db: Session, follower_id: str, followee_id: str) -> Dict[str, Any]:
    target = clean_text(followee_id, 64)
    if not target or target == follower_id:
        raise FashionSystemError(422, "Choose another player to follow.")
    if db.query(database.Account).filter_by(id=target).first() is None:
        raise FashionSystemError(404, "That player does not exist.")
    follower = ensure_profile(db, follower_id)
    followee = ensure_profile(db, target)
    existing = db.query(database.FashionFollow).filter_by(
        follower_id=follower_id, followee_id=target,
    ).first()
    if existing is None:
        db.add(database.FashionFollow(follower_id=follower_id, followee_id=target))
        follower.following = int(follower.following or 0) + 1
        followee.followers = int(followee.followers or 0) + 1
        db.commit()
    return {"following": True, "handle": followee.handle, "followers": int(followee.followers or 0)}


def unfollow(db: Session, follower_id: str, followee_id: str) -> Dict[str, Any]:
    row = db.query(database.FashionFollow).filter_by(
        follower_id=follower_id, followee_id=clean_text(followee_id, 64),
    ).first()
    if row is None:
        raise FashionSystemError(404, "You are not following that player.")
    follower = ensure_profile(db, follower_id)
    followee = ensure_profile(db, followee_id)
    db.delete(row)
    follower.following = max(0, int(follower.following or 0) - 1)
    followee.followers = max(0, int(followee.followers or 0) - 1)
    db.commit()
    return {"following": False, "followers": int(followee.followers or 0)}


def _post_payload(row: database.FashionPost, viewer_id: str = "", liked: bool = False, bookmarked: bool = False) -> Dict[str, Any]:
    return {
        "post_id": row.post_id, "user_id": row.user_id, "kind": row.kind,
        "caption": row.caption, "look": dict(row.look or {}),
        "hashtags": list(row.hashtags or []), "visibility": row.visibility,
        "likes": int(row.likes or 0), "comments": int(row.comment_count or 0),
        "status": row.status, "liked": liked, "bookmarked": bookmarked,
        "is_mine": bool(viewer_id) and row.user_id == viewer_id,
        "created_at": _iso(row.created_at),
    }


def _post_row(db: Session, post_id: str) -> database.FashionPost:
    row = db.query(database.FashionPost).filter_by(post_id=clean_text(post_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Post not found")
    return row


def create_post(
    db: Session,
    user_id: str,
    *,
    kind: Any = "outfit",
    caption: Any = "",
    look: Any = None,
    hashtags: Any = None,
    visibility: Any = "public",
) -> Dict[str, Any]:
    today = utcnow().date()
    todays_posts = [
        row for row in db.query(database.FashionPost).filter_by(user_id=user_id).all()
        if row.created_at is not None and row.created_at.date() == today
    ]
    if len(todays_posts) >= MAX_POSTS_PER_DAY:
        raise FashionSystemError(429, "Daily post limit reached; share more tomorrow.")
    document = look if isinstance(look, dict) else {}
    items = normalise_items(document.get("items"))
    payload = {
        "items": items,
        "caption": clean_text(document.get("caption"), 200),
        "sections": document.get("sections") if isinstance(document.get("sections"), list) else [],
        "cover": document.get("cover") if isinstance(document.get("cover"), dict) else {},
    }
    if kind == "editorial":
        payload["sections"] = [
            {
                "title": clean_text(section.get("title"), 120),
                "body": clean_text(section.get("body"), 1200),
                "image": clean_text(section.get("image"), 300),
            }
            for section in payload["sections"][:12]
            if isinstance(section, dict)
        ]
        if not payload["sections"]:
            raise FashionSystemError(422, "An editorial needs at least one section.")
    elif not items:
        raise FashionSystemError(422, "A fashion post needs at least one item.")
    row = database.FashionPost(
        post_id=_new_id("post"),
        user_id=user_id,
        kind=enum_value(kind, ("outfit", "design", "editorial", "collection", "show"), "kind", "outfit"),
        caption=clean_text(caption, 500),
        look=payload,
        hashtags=[tag.lower() for tag in text_list(hashtags, 10, 30)],
        visibility=enum_value(visibility, VISIBILITIES, "visibility", "public"),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _post_payload(row, user_id)


def get_post(db: Session, user_id: str, post_id: str) -> Dict[str, Any]:
    row = _post_row(db, post_id)
    likes = db.query(database.FashionPostReaction).filter_by(
        post_id=row.post_id, user_id=user_id, kind="like",
    ).count()
    bookmarks = db.query(database.FashionPostReaction).filter_by(
        post_id=row.post_id, user_id=user_id, kind="bookmark",
    ).count()
    comments = (
        db.query(database.FashionPostComment)
        .filter_by(post_id=row.post_id)
        .order_by(database.FashionPostComment.created_at.asc())
        .limit(100)
        .all()
    )
    return {
        **_post_payload(row, user_id, liked=bool(likes), bookmarked=bool(bookmarks)),
        "comment_list": [
            {"user_id": comment.user_id, "text": comment.text, "at": _iso(comment.created_at)}
            for comment in comments
        ],
    }


def _visible(row: database.FashionPost, viewer_id: str, following_ids: set[str]) -> bool:
    if row.status != "visible":
        return False
    if row.visibility == "public":
        return True
    if row.user_id == viewer_id:
        return True
    if row.visibility == "followers":
        return row.user_id in following_ids
    return False


def feed(
    db: Session,
    user_id: str,
    *,
    scope: str = "following",
    hashtag: Optional[str] = None,
    limit: int = 30,
    offset: int = 0,
) -> Dict[str, Any]:
    following_ids = {
        row.followee_id
        for row in db.query(database.FashionFollow).filter_by(follower_id=user_id).all()
    }
    following_ids.add(user_id)
    q = db.query(database.FashionPost)
    if scope == "following":
        q = q.filter(database.FashionPost.user_id.in_(following_ids))
    elif scope == "mine":
        q = q.filter_by(user_id=user_id)
    if hashtag:
        needle = clean_text(hashtag, 30).lower().lstrip("#")
        rows = [row for row in q.order_by(database.FashionPost.created_at.desc()).all()
                if needle in {str(tag).lower() for tag in (row.hashtags or [])}]
    else:
        rows = q.order_by(database.FashionPost.created_at.desc()).all()
    rows = [row for row in rows if _visible(row, user_id, following_ids)]
    reactions = {
        (reaction.post_id, reaction.kind)
        for reaction in db.query(database.FashionPostReaction).filter_by(user_id=user_id).all()
    }
    total = len(rows)
    page = rows[offset:offset + max(1, min(limit, 100))]
    return {
        "posts": [
            _post_payload(row, user_id, (row.post_id, "like") in reactions, (row.post_id, "bookmark") in reactions)
            for row in page
        ],
        "total": total,
        "scope": scope,
    }


def like_post(db: Session, user_id: str, post_id: str) -> Dict[str, Any]:
    row = _post_row(db, post_id)
    existing = db.query(database.FashionPostReaction).filter_by(
        post_id=row.post_id, user_id=user_id, kind="like",
    ).first()
    if existing is None:
        db.add(database.FashionPostReaction(post_id=row.post_id, user_id=user_id, kind="like"))
        row.likes = int(row.likes or 0) + 1
        db.commit()
    return {"post_id": row.post_id, "liked": True, "likes": int(row.likes or 0)}


def unlike_post(db: Session, user_id: str, post_id: str) -> Dict[str, Any]:
    row = _post_row(db, post_id)
    existing = db.query(database.FashionPostReaction).filter_by(
        post_id=row.post_id, user_id=user_id, kind="like",
    ).first()
    if existing is not None:
        db.delete(existing)
        row.likes = max(0, int(row.likes or 0) - 1)
        db.commit()
    return {"post_id": row.post_id, "liked": False, "likes": int(row.likes or 0)}


def bookmark_post(db: Session, user_id: str, post_id: str) -> Dict[str, Any]:
    row = _post_row(db, post_id)
    existing = db.query(database.FashionPostReaction).filter_by(
        post_id=row.post_id, user_id=user_id, kind="bookmark",
    ).first()
    if existing is None:
        db.add(database.FashionPostReaction(post_id=row.post_id, user_id=user_id, kind="bookmark"))
        db.commit()
    return {"post_id": row.post_id, "bookmarked": True}


def comment_post(db: Session, user_id: str, post_id: str, text: Any) -> Dict[str, Any]:
    row = _post_row(db, post_id)
    body = clean_text(text, 500)
    if not body:
        raise FashionSystemError(422, "Write a comment first.")
    comment = database.FashionPostComment(post_id=row.post_id, user_id=user_id, text=body)
    db.add(comment)
    row.comment_count = int(row.comment_count or 0) + 1
    db.commit()
    db.refresh(comment)
    return {
        "post_id": row.post_id, "user_id": user_id, "text": body,
        "comments": int(row.comment_count or 0), "at": _iso(comment.created_at),
    }


def trending_fashion(db: Session, limit: int = 10) -> Dict[str, Any]:
    posts = (
        db.query(database.FashionPost)
        .filter_by(status="visible", visibility="public")
        .order_by(database.FashionPost.created_at.desc())
        .limit(200)
        .all()
    )
    hashtags: Dict[str, int] = {}
    for post in posts:
        for tag in post.hashtags or []:
            hashtags[str(tag).lower()] = hashtags.get(str(tag).lower(), 0) + 1
    ranked_posts = sorted(
        posts,
        key=lambda row: (int(row.likes or 0) * 2 + int(row.comment_count or 0), row.created_at),
        reverse=True,
    )[:max(1, min(limit, 30))]
    brands = (
        db.query(database.FashionBrand)
        .filter_by(visibility="public", status="active")
        .order_by(database.FashionBrand.reputation.desc())
        .limit(max(1, min(limit, 20)))
        .all()
    )
    return {
        "hashtags": sorted(hashtags.items(), key=lambda pair: (-pair[1], pair[0]))[:20],
        "outfits": [_post_payload(row) for row in ranked_posts],
        "brands": [
            {"brand_id": brand.brand_id, "name": brand.name, "reputation": int(brand.reputation or 0), "followers": int(brand.followers or 0)}
            for brand in brands
        ],
    }


def discover(db: Session, user_id: str, kind: str = "designer", limit: int = 10) -> List[Dict[str, Any]]:
    profiles = db.query(database.FashionProfile).filter(database.FashionProfile.user_id != user_id).all()
    results = []
    for profile in profiles:
        identity = profile.style_identity or {}
        role_rows = db.query(database.FashionCareer).filter_by(user_id=profile.user_id).all()
        roles = [row.role for row in role_rows]
        if kind not in ("all", "player") and kind not in roles:
            continue
        results.append({
            "user_id": profile.user_id, "handle": profile.handle, "bio": profile.bio,
            "aesthetic": identity.get("aesthetic", ""), "roles": roles,
            "followers": int(profile.followers or 0),
        })
    results.sort(key=lambda entry: (-entry["followers"], entry["handle"]))
    return results[:max(1, min(limit, 50))]


def moderate_post(db: Session, user_id: str, post_id: str, action: str, reason: Any = "") -> Dict[str, Any]:
    row = _post_row(db, post_id)
    action_value = enum_value(action, ("report", "hide", "restore"), "action", "report")
    if action_value == "report":
        duplicate = db.query(database.FashionReport).filter_by(
            reporter_id=user_id, target_id=row.post_id, status="open",
        ).first()
        if duplicate is not None:
            raise FashionSystemError(409, "You already reported that post.")
        db.add(database.FashionReport(
            report_id=_new_id("rep"), reporter_id=user_id, target_kind="post",
            target_id=row.post_id, reason="inappropriate", details={"note": clean_text(reason, 300)},
        ))
        db.commit()
        return {"post_id": row.post_id, "reported": True, "status": "open"}
    if row.user_id != user_id:
        raise FashionSystemError(403, "Only the author can change a post's visibility.")
    row.status = "hidden" if action_value == "hide" else "visible"
    db.commit()
    return {"post_id": row.post_id, "status": row.status}


# ── Living trends ─────────────────────────────────────────────────────

TREND_SEED: Tuple[Dict[str, Any], ...] = (
    {"name": "Quiet Luxury", "tags": ["minimal", "tailoring", "neutral"], "regions": {"paris": 0.9, "tokyo": 0.7, "new-york": 0.8}},
    {"name": "Y2K Revival", "tags": ["nostalgia", "denim", "playful"], "regions": {"london": 0.8, "seoul": 0.9, "los-angeles": 0.7}},
    {"name": "Techwear Utility", "tags": ["utility", "street", "technical"], "regions": {"tokyo": 0.9, "berlin": 0.8, "seoul": 0.7}},
    {"name": "Romantic Prairie", "tags": ["romantic", "floral", "soft"], "regions": {"paris": 0.8, "copenhagen": 0.7, "new-york": 0.6}},
    {"name": "Sustainable Craft", "tags": ["sustainable", "handmade", "vintage"], "regions": {"copenhagen": 0.9, "berlin": 0.8, "london": 0.7}},
    {"name": "Avant Sculpture", "tags": ["avant-garde", "art", "sculptural"], "regions": {"paris": 0.7, "tokyo": 0.8, "antwerp": 0.9}},
)

REGION_STYLES: Dict[str, Tuple[str, ...]] = {
    "paris": ("couture", "quiet_luxury", "classic"),
    "london": ("streetwear", "avant_garde", "vintage"),
    "tokyo": ("streetwear", "techno", "minimal"),
    "seoul": ("streetwear", "romantic", "glamour"),
    "new-york": ("minimal", "glamour", "athleisure"),
    "berlin": ("avant_garde", "sustainable", "minimal"),
    "copenhagen": ("minimal", "sustainable", "bohemian"),
    "los-angeles": ("athleisure", "bohemian", "glamour"),
    "antwerp": ("avant_garde", "couture", "classic"),
    "milan": ("glamour", "couture", "classic"),
}


def _trend_payload(row: database.FashionTrend) -> Dict[str, Any]:
    regions = dict(row.regions or {})
    history = list(row.history or [])
    return {
        "trend_id": row.trend_id, "name": row.name, "season": row.season,
        "status": row.status, "influence": round(float(row.influence or 0), 3),
        "regions": regions, "top_region": max(regions, key=regions.get) if regions else None,
        "tags": list(row.tags or []), "created_by": row.created_by,
        "week_index": int(row.week_index or 0),
        "history": history[-12:],
        "history_weeks": len(history),
    }


def ensure_trends(db: Session) -> int:
    added = 0
    for entry in TREND_SEED:
        trend_id = f"trend-{slugify(entry['name'], 40)}"
        if db.query(database.FashionTrend).filter_by(trend_id=trend_id).first() is not None:
            continue
        db.add(database.FashionTrend(
            trend_id=trend_id, name=entry["name"], season="spring",
            status="emerging", influence=0.25, regions=dict(entry["regions"]),
            tags=list(entry["tags"]), history=[{"week": 0, "status": "emerging", "influence": 0.25}],
        ))
        added += 1
    if added:
        db.commit()
    return added


def list_trends(db: Session, status: Optional[str] = None) -> List[Dict[str, Any]]:
    ensure_trends(db)
    q = db.query(database.FashionTrend)
    if status:
        q = q.filter_by(status=enum_value(status, TREND_STATES, "status", "emerging"))
    rows = q.order_by(database.FashionTrend.influence.desc()).all()
    return [_trend_payload(row) for row in rows]


def advance_trends(db: Session, week_index: Optional[int] = None) -> Dict[str, Any]:
    """Advance every trend one week, deterministically and idempotently."""
    ensure_trends(db)
    rows = db.query(database.FashionTrend).all()
    highest = max((entry.get("week", 0) for row in rows for entry in (row.history or [])), default=0)
    week = _day(week_index) if week_index is not None else highest + 1
    advanced = []
    for row in rows:
        history = list(row.history or [])
        if any(entry.get("week") == week for entry in history):
            continue
        status = row.status if row.status in TREND_STATES else "emerging"
        influence = float(row.influence or 0)
        if status == "emerging":
            influence += 0.08
            if influence >= 0.35:
                status = "rising"
        elif status == "rising":
            influence += 0.05
            if influence >= 0.55:
                status = "peak"
        elif status == "peak":
            influence -= 0.03
            peak_weeks = sum(1 for entry in history if entry.get("status") == "peak")
            if peak_weeks >= 2:
                status = "declining"
        elif status == "declining":
            influence -= 0.07
            if influence <= 0.12:
                status = "retired"
                influence = 0.0
        else:
            influence = 0.0
        influence = clamp(influence)
        # Regional spread drifts deterministically per trend and week.
        regions = dict(row.regions or {})
        for region in regions:
            drift = ((_digest(f"{row.trend_id}:{week}:{region}") % 21) - 10) / 100.0
            regions[region] = round(clamp(float(regions[region]) + drift), 3)
        row.regions = regions
        row.influence = round(influence, 3)
        row.status = status
        row.week_index = week
        history.append({"week": week, "status": status, "influence": round(influence, 3)})
        row.history = history[-100:]
        advanced.append(row.trend_id)
    db.commit()
    return {
        "week": week,
        "advanced": advanced,
        "trends": [_trend_payload(row) for row in rows],
    }


def create_trend(
    db: Session,
    user_id: str,
    *,
    name: Any,
    tags: Any = None,
    regions: Any = None,
) -> Dict[str, Any]:
    label = clean_text(name, 80)
    if not label:
        raise FashionSystemError(422, "A trend needs a name.")
    trend_id = f"trend-{slugify(label, 40)}"
    if db.query(database.FashionTrend).filter_by(trend_id=trend_id).first() is not None:
        raise FashionSystemError(409, "That trend already exists.")
    region_doc = {"global": 0.3}
    if isinstance(regions, dict):
        region_doc = {
            slugify(key, 30): bounded_float(value, 0.3, 0.0, 1.0)
            for key, value in list(regions.items())[:12]
        }
    row = database.FashionTrend(
        trend_id=trend_id, name=label, status="emerging", influence=0.25,
        regions=region_doc, tags=text_list(tags, 10, 30), created_by=user_id,
        history=[{"week": 0, "status": "emerging", "influence": 0.25, "created_by": user_id}],
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _trend_payload(row)


def boost_trend(db: Session, user_id: str, trend_id: str) -> Dict[str, Any]:
    row = db.query(database.FashionTrend).filter_by(trend_id=clean_text(trend_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Trend not found")
    posts = db.query(database.FashionPost).filter_by(user_id=user_id, status="visible").limit(100).all()
    tags = {str(tag).lower() for tag in (row.tags or [])}
    mentions = sum(
        1 for post in posts
        if tags & {str(tag).lower() for tag in (post.hashtags or [])}
    )
    if mentions == 0:
        raise FashionSystemError(422, "Post an outfit with the trend's hashtags before boosting it.")
    history = list(row.history or [])
    week = int(row.week_index or 0)
    if any(entry.get("by") == user_id and entry.get("week") == week for entry in history):
        raise FashionSystemError(429, "You already boosted this trend this week.")
    bonus = round(min(0.1, 0.02 * mentions), 3)
    row.influence = round(clamp(float(row.influence or 0) + bonus), 3)
    history.append({"week": week, "by": user_id, "boost": bonus, "mentions": mentions, "influence": float(row.influence)})
    row.history = history[-100:]
    db.commit()
    return {"trend": _trend_payload(row), "boost": bonus, "mentions": mentions}


def trend_forecast(db: Session, weeks: int = 4) -> List[Dict[str, Any]]:
    ensure_trends(db)
    horizon = max(1, min(weeks, 12))
    rows = db.query(database.FashionTrend).all()
    forecast = []
    for row in rows:
        influence = float(row.influence or 0)
        status = row.status
        path = []
        for _ in range(horizon):
            if status == "emerging":
                influence += 0.08
                status = "rising" if influence >= 0.35 else "emerging"
            elif status == "rising":
                influence += 0.05
                status = "peak" if influence >= 0.55 else "rising"
            elif status == "peak":
                influence -= 0.03
                status = "declining" if influence <= 0.45 else "peak"
            elif status == "declining":
                influence -= 0.07
                status = "retired" if influence <= 0.12 else "declining"
            path.append({"status": status, "influence": round(clamp(influence), 3)})
        forecast.append({"trend_id": row.trend_id, "name": row.name, "path": path})
    return forecast


def trend_report(db: Session) -> Dict[str, Any]:
    trends = list_trends(db)
    by_status: Dict[str, List[str]] = {}
    for trend in trends:
        by_status.setdefault(trend["status"], []).append(trend["name"])
    hottest = trends[0] if trends else None
    return {
        "week": max((trend["week_index"] for trend in trends), default=0),
        "trends": trends,
        "by_status": by_status,
        "headline": (
            f"{hottest['name']} leads at {hottest['influence']:.2f} influence."
            if hottest else "No trends yet."
        ),
        "region_styles": REGION_STYLES,
    }


def region_preferences(region: str) -> Dict[str, Any]:
    key = slugify(region, 40)
    styles = REGION_STYLES.get(key, ("minimal", "classic"))
    return {"region": key, "aesthetics": list(styles), "known": key in REGION_STYLES}


# ── NPC fashion ecosystem ────────────────────────────────────────────

NPC_FASHION_ROLES: Tuple[str, ...] = (
    "designer", "model", "stylist", "photographer", "boutique_owner",
    "journalist", "critic", "influencer", "student", "buyer", "customer",
)

NPC_PALETTES: Tuple[Tuple[str, ...], ...] = (
    ("#2b2b2b", "#f2ead8", "#7a1f2b"),
    ("#101010", "#c8b28a", "#ffffff"),
    ("#3a3f4a", "#d9c7b8", "#8b6f5a"),
    ("#7d8c6b", "#f5e6d3", "#4b2e2e"),
    ("#5b7fa3", "#ffffff", "#1f1a17"),
    ("#b08d57", "#111111", "#f7f1e3"),
)


def _npc_payload(row: database.NpcFashionProfile) -> Dict[str, Any]:
    return {
        "npc_id": row.npc_id, "style_identity": row.style_identity,
        "preferences": dict(row.preferences or {}),
        "wardrobe": list(row.wardrobe or []),
        "budget": int(row.budget or 0), "role": row.role,
        "brand_affinity": dict(row.brand_affinity or {}),
        "trend_stance": dict(row.trend_stance or {}),
        "relationships": dict(row.relationships or {}),
        "last_outfit": dict(row.last_outfit or {}),
        "history": list(row.history or [])[-10:],
    }


def ensure_npc_profile(db: Session, npc_id: str, seed: int = 0) -> database.NpcFashionProfile:
    key = clean_text(npc_id, 80)
    if not key:
        raise FashionSystemError(422, "An NPC id is required.")
    row = db.query(database.NpcFashionProfile).filter_by(npc_id=key).first()
    if row is not None:
        return row
    digest = _digest(f"{key}:{seed}")
    aesthetic = STYLE_AESTHETICS[digest % len(STYLE_AESTHETICS)]
    palette = list(NPC_PALETTES[(digest >> 8) % len(NPC_PALETTES)])
    role = NPC_FASHION_ROLES[(digest >> 16) % len(NPC_FASHION_ROLES)]
    by_category: Dict[str, Dict[str, Any]] = {}
    for offset, entry in enumerate(CATALOGUE_SEED):
        category = entry["category"]
        if category in by_category:
            continue
        if (digest >> (offset % 24)) % 3 != 0:
            continue
        by_category[category] = {
            "item_id": entry["item_id"], "name": entry["name"],
            "category": category, "color": (entry.get("colors") or [""])[0],
            "occasion": entry.get("occasion", "everyday"),
        }
    wardrobe = list(by_category.values())
    if not wardrobe:
        first = CATALOGUE_SEED[digest % len(CATALOGUE_SEED)]
        wardrobe = [{"item_id": first["item_id"], "name": first["name"], "category": first["category"], "color": "", "occasion": "everyday"}]
    row = database.NpcFashionProfile(
        npc_id=key,
        style_identity=aesthetic,
        preferences={
            "colours": palette,
            "categories": sorted({entry["category"] for entry in wardrobe}),
            "occasions": ["everyday", "work"],
            "aesthetic": aesthetic,
        },
        wardrobe=wardrobe,
        budget=300 + ((digest >> 24) % 700),
        role=role,
        trend_stance={"adoption": round(0.35 + ((digest >> 32) % 50) / 100.0, 2), "scepticism": round(((digest >> 36) % 60) / 100.0, 2)},
        relationships={},
        history=[{"at": _iso(utcnow()), "event": "created", "style_identity": aesthetic, "role": role}],
    )
    db.add(row)
    db.flush()
    return row


def get_npc_fashion(db: Session, npc_id: str) -> Dict[str, Any]:
    row = ensure_npc_profile(db, npc_id)
    db.commit()
    return _npc_payload(row)


def npc_fashion_day(db: Session, npc_id: str, *, day: Any = 0, weather: Any = "clear") -> Dict[str, Any]:
    """One deterministic day of an NPC's fashion life: dress, shop, trend-follow."""
    row = ensure_npc_profile(db, npc_id)
    today = _day(day)
    digest = _digest(f"{row.npc_id}:{today}")
    weekday = today % 7
    occasion = "work" if weekday < 5 and row.role not in ("customer", "student") else (
        "evening" if weekday in (4, 5) else "everyday"
    )
    wardrobe = list(row.wardrobe or [])
    picked: List[Dict[str, Any]] = []
    wanted = ("dress",) if occasion == "evening" else ("top", "bottom")
    for category in wanted:
        candidates = [entry for entry in wardrobe if entry.get("category") == category]
        if candidates:
            picked.append(candidates[digest % len(candidates)])
    for category in ("footwear", "outerwear", "jewellery", "bag"):
        candidates = [entry for entry in wardrobe if entry.get("category") == category]
        if candidates and (digest >> len(picked)) % 2 == 0:
            picked.append(candidates[(digest >> 3) % len(candidates)])
    if not picked:
        picked = wardrobe[:2]

    bought = None
    if int(row.budget or 0) >= 100 and today % 3 == 0:
        affordable = [
            entry for entry in CATALOGUE_SEED
            if int(entry.get("price", 0)) <= int(row.budget or 0)
            and (entry.get("occasion") in (occasion, "everyday"))
        ]
        if affordable:
            choice = affordable[digest % len(affordable)]
            bought = {
                "item_id": choice["item_id"], "name": choice["name"],
                "category": choice["category"], "price": int(choice.get("price", 0)),
            }
            row.budget = int(row.budget or 0) - bought["price"]
            wardrobe.append({
                "item_id": choice["item_id"], "name": choice["name"],
                "category": choice["category"], "color": (choice.get("colors") or [""])[0],
                "occasion": choice.get("occasion", "everyday"),
            })
            row.wardrobe = wardrobe

    trend_name = ""
    trends = db.query(database.FashionTrend).order_by(database.FashionTrend.influence.desc()).limit(5).all()
    if trends:
        trend = trends[digest % len(trends)]
        stance = dict(row.trend_stance or {})
        adoption = float(stance.get("adoption", 0.5))
        if float(trend.influence or 0) * adoption >= 0.15:
            trend_name = trend.name
            stance["adoption"] = round(clamp(adoption + 0.01), 3)
            stance["last_trend"] = trend.name
            row.trend_stance = stance

    outfit = {
        "day": today, "occasion": occasion, "weather": clean_text(weather, 24) or "clear",
        "items": picked, "trend": trend_name,
    }
    row.last_outfit = outfit
    history = list(row.history or [])
    history.append({"at": _iso(utcnow()), "day": today, "event": "dressed", "occasion": occasion, "bought": bought["item_id"] if bought else None, "trend": trend_name})
    row.history = history[-60:]
    db.commit()
    return {"npc": _npc_payload(row), "outfit": outfit, "bought": bought}


def npc_react_to_outfit(db: Session, npc_id: str, items: Any) -> Dict[str, Any]:
    row = ensure_npc_profile(db, npc_id)
    rating = rate_outfit(items)
    preferences = dict(row.preferences or {})
    palette = [colour for colour in preferences.get("colours", []) if isinstance(colour, str)]
    outfit_colours = [item.get("color") for item in normalise_items(items) if item.get("color")]
    if palette and outfit_colours:
        harmony, _ = colour_harmony(outfit_colours + palette)
    else:
        harmony = 0.5
    affinity = clamp(rating["total"] * 0.65 + harmony * 0.35)
    if affinity >= 0.8:
        reaction = "loves it"
    elif affinity >= 0.6:
        reaction = "likes it"
    elif affinity >= 0.4:
        reaction = "is unsure"
    else:
        reaction = "would restyle it"
    return {
        "npc_id": row.npc_id, "style_identity": row.style_identity,
        "affinity": round(affinity, 3), "reaction": reaction,
        "quote": f"As a {row.style_identity} {row.role}, I {reaction}.",
        "rating": rating,
        "criteria": rating["dimensions"],
    }


def npc_recommend_designer(db: Session, npc_id: str, designers: Sequence[str]) -> Dict[str, Any]:
    row = ensure_npc_profile(db, npc_id)
    options = [clean_text(entry, 64) for entry in designers if clean_text(entry, 64)]
    if not options:
        raise FashionSystemError(422, "No designers to choose from.")
    digest = _digest(f"{row.npc_id}:{row.style_identity}")
    choice = options[digest % len(options)]
    affinity = dict(row.brand_affinity or {})
    affinity[choice] = round(clamp(float(affinity.get(choice, 0)) + 0.1), 3)
    row.brand_affinity = affinity
    db.commit()
    return {"npc_id": row.npc_id, "designer_id": choice, "reason": f"Matches the {row.style_identity} taste."}


def npc_community_snapshot(db: Session) -> Dict[str, Any]:
    rows = db.query(database.NpcFashionProfile).all()
    roles: Dict[str, int] = {}
    aesthetics: Dict[str, int] = {}
    for row in rows:
        roles[row.role] = roles.get(row.role, 0) + 1
        aesthetics[row.style_identity] = aesthetics.get(row.style_identity, 0) + 1
    return {
        "npcs": len(rows),
        "roles": roles,
        "aesthetics": aesthetics,
        "average_budget": round(sum(int(row.budget or 0) for row in rows) / len(rows), 1) if rows else 0,
        "relationships": sum(len(row.relationships or {}) for row in rows),
    }


def npc_relationship(db: Session, npc_id: str, other_npc_id: str, kind: str = "friend") -> Dict[str, Any]:
    row = ensure_npc_profile(db, npc_id)
    other = ensure_npc_profile(db, other_npc_id)
    relations = dict(row.relationships or {})
    relations[other.npc_id] = {
        "kind": enum_value(kind, ("friend", "rival", "mentor", "collaborator", "romantic"), "kind", "friend"),
        "since": relations.get(other.npc_id, {}).get("since", _iso(utcnow())),
    }
    row.relationships = relations
    reverse = dict(other.relationships or {})
    reverse[row.npc_id] = {"kind": relations[other.npc_id]["kind"], "since": relations[other.npc_id]["since"]}
    other.relationships = reverse
    db.commit()
    return {"npc_id": row.npc_id, "relationships": relations}


# ── Fashion events and calendar ───────────────────────────────────────

EVENT_KINDS: Tuple[str, ...] = (
    "fashion_week", "designer_launch", "collection_launch", "exhibition",
    "award_ceremony", "showcase", "competition", "auction", "sale",
    "charity", "party", "networking", "workshop", "education",
)


def _event_payload(row: database.FashionEvent) -> Dict[str, Any]:
    return {
        "event_id": row.event_id, "kind": row.kind, "title": row.title,
        "description": row.description, "host_id": row.host_id,
        "host_kind": row.host_kind, "venue_id": row.venue_id,
        "starts_day": int(row.starts_day or 0), "ends_day": int(row.ends_day or 0),
        "capacity": int(row.capacity or 0), "invitations": list(row.invitations or []),
        "status": row.status, "rewards": dict(row.rewards or {}),
        "results": dict(row.results or {}), "created_at": _iso(row.created_at),
    }


def _event_row(db: Session, event_id: str) -> database.FashionEvent:
    row = db.query(database.FashionEvent).filter_by(event_id=clean_text(event_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Fashion event not found")
    return row


def create_event(
    db: Session,
    user_id: str,
    *,
    kind: Any = "showcase",
    title: Any = "",
    description: Any = "",
    venue_id: Any = "",
    starts_day: Any = 0,
    ends_day: Any = 0,
    capacity: Any = 50,
    rewards: Any = None,
    host_kind: Any = "player",
) -> Dict[str, Any]:
    start = _day(starts_day)
    end = max(start, _day(ends_day))
    row = database.FashionEvent(
        event_id=_new_id("evt"),
        kind=enum_value(kind, EVENT_KINDS, "kind", "showcase"),
        title=clean_text(title, 120) or "Fashion event",
        description=clean_text(description, 500),
        host_id=user_id,
        host_kind=enum_value(host_kind, ("player", "npc"), "host_kind", "player"),
        venue_id=clean_text(venue_id, 80),
        starts_day=start,
        ends_day=end,
        capacity=bounded_int(capacity, 50, 1, 500),
        rewards=rewards if isinstance(rewards, dict) else {},
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _event_payload(row)


def invite_to_event(db: Session, user_id: str, event_id: str, invitee_ids: Any) -> Dict[str, Any]:
    row = _event_row(db, event_id)
    if row.host_id != user_id:
        raise FashionSystemError(403, "Only the host can invite players.")
    if not isinstance(invitee_ids, list):
        raise FashionSystemError(422, "invitee_ids must be a list")
    invitations = list(row.invitations or [])
    for raw in invitee_ids[: int(row.capacity or 0) * 2]:
        invitee = clean_text(raw, 64)
        if invitee and invitee not in invitations and invitee != row.host_id:
            if db.query(database.Account).filter_by(id=invitee).first() is None:
                continue
            invitations.append(invitee)
    row.invitations = invitations
    db.commit()
    db.refresh(row)
    return _event_payload(row)


def register_for_event(db: Session, user_id: str, event_id: str) -> Dict[str, Any]:
    row = _event_row(db, event_id)
    if row.status not in ("scheduled", "live"):
        raise FashionSystemError(409, "That event is closed.")
    if row.invitations and user_id not in row.invitations:
        raise FashionSystemError(403, "That event is invitation only.")
    existing = db.query(database.FashionEventAttendance).filter_by(event_id=row.event_id, user_id=user_id).first()
    if existing is not None:
        return {"event_id": row.event_id, "status": existing.status, "seat": existing.seat}
    taken = db.query(database.FashionEventAttendance).filter_by(event_id=row.event_id).count()
    if taken >= int(row.capacity or 0):
        raise FashionSystemError(409, "That event is full.")
    attendance = database.FashionEventAttendance(
        event_id=row.event_id, user_id=user_id, status="registered",
        seat=f"general-{taken + 1}",
    )
    db.add(attendance)
    db.commit()
    return {"event_id": row.event_id, "status": "registered", "seat": attendance.seat}


def attend_event(db: Session, user_id: str, event_id: str, day: Any = 0) -> Dict[str, Any]:
    row = _event_row(db, event_id)
    today = _day(day)
    if not (int(row.starts_day or 0) <= today <= int(row.ends_day or 0)):
        raise FashionSystemError(409, "That event is not on today.")
    attendance = db.query(database.FashionEventAttendance).filter_by(event_id=row.event_id, user_id=user_id).first()
    if attendance is None:
        raise FashionSystemError(403, "Register for the event first.")
    attendance.status = "attended"
    attendance.score = {"day": today, "checked_in_at": _iso(utcnow())}
    row.status = "live" if row.status == "scheduled" else row.status
    db.commit()
    return {"event_id": row.event_id, "status": "attended", "seat": attendance.seat}


def close_event(db: Session, user_id: str, event_id: str) -> Dict[str, Any]:
    row = _event_row(db, event_id)
    if row.host_id != user_id:
        raise FashionSystemError(403, "Only the host can close the event.")
    attendees = db.query(database.FashionEventAttendance).filter_by(event_id=row.event_id, status="attended").all()
    row.status = "completed"
    row.results = {
        "attended": len(attendees),
        "attendee_ids": [entry.user_id for entry in attendees],
        "closed_at": _iso(utcnow()),
    }
    progress_rows = {
        entry.user_id: db.query(database.FashionProgress).filter_by(user_id=entry.user_id).first()
        for entry in attendees
    }
    for attendee_id, progress in progress_rows.items():
        if progress is None:
            progress = database.FashionProgress(user_id=attendee_id)
            db.add(progress)
        milestones = list(progress.milestones or [])
        milestones.append({"kind": "event", "event_id": row.event_id, "at": _iso(utcnow())})
        progress.milestones = milestones[-100:]
    db.commit()
    return _event_payload(row)


def event_calendar(db: Session, from_day: Any = 0, to_day: Any = 7) -> Dict[str, Any]:
    start, end = _day(from_day), _day(to_day)
    rows = (
        db.query(database.FashionEvent)
        .filter(database.FashionEvent.ends_day >= start, database.FashionEvent.starts_day <= max(start, end))
        .order_by(database.FashionEvent.starts_day.asc())
        .all()
    )
    by_kind: Dict[str, int] = {}
    for row in rows:
        by_kind[row.kind] = by_kind.get(row.kind, 0) + 1
    return {
        "events": [_event_payload(row) for row in rows],
        "by_kind": by_kind,
        "window": {"from": start, "to": max(start, end)},
    }


def event_history(db: Session, user_id: str) -> List[Dict[str, Any]]:
    rows = (
        db.query(database.FashionEventAttendance)
        .filter_by(user_id=user_id)
        .order_by(database.FashionEventAttendance.created_at.desc())
        .limit(100)
        .all()
    )
    return [
        {"event_id": row.event_id, "status": row.status, "seat": row.seat, "score": dict(row.score or {}), "at": _iso(row.created_at)}
        for row in rows
    ]


# ── Fashion destinations ────────────────────────────────────────────

FASHION_LOCATIONS: Tuple[Dict[str, Any], ...] = (
    {"location_id": "luxury-shopping-avenue", "name": "Luxury Shopping Avenue", "kind": "shopping_district", "destination_id": "luxury-shopping-avenue", "activities": ["browse-boutiques", "inspect-a-window-display", "attend-a-design-talk"]},
    {"location_id": "orvyne-galleria", "name": "Orvyne Galleria", "kind": "department_store", "destination_id": "orvyne-galleria", "activities": ["shop-departments", "personal-shopping", "pop-up-events"]},
    {"location_id": "jewellery-district", "name": "Jewellery District", "kind": "boutique", "destination_id": "jewellery-district", "activities": ["visit-the-velaris-atelier", "inspect-a-gem-display", "custom-order"]},
    {"location_id": "fashion-studio", "name": "The Atelier", "kind": "studio", "destination_id": "", "activities": ["design", "produce", "fit"]},
    {"location_id": "design-academy", "name": "Design Academy", "kind": "school", "destination_id": "", "activities": ["study", "portfolio-review", "graduate-show"]},
    {"location_id": "runway-hall", "name": "Runway Hall", "kind": "runway", "destination_id": "", "activities": ["host-show", "cast-models", "attend-runway"]},
    {"location_id": "exhibition-hall", "name": "Exhibition Hall", "kind": "exhibition", "destination_id": "", "activities": ["visit-exhibition", "submit-piece"]},
    {"location_id": "photo-studio", "name": "Photo Studio", "kind": "photography", "destination_id": "", "activities": ["photoshoot", "edit-editorial"]},
    {"location_id": "modelling-agency", "name": "Modelling Agency", "kind": "agency", "destination_id": "", "activities": ["audition", "sign-contract", "casting"]},
    {"location_id": "fashion-hq", "name": "Fashion Headquarters", "kind": "headquarters", "destination_id": "", "activities": ["run-brand", "hire-team"]},
    {"location_id": "tailor-shop", "name": "Tailor Shop", "kind": "tailoring", "destination_id": "", "activities": ["alterations", "repairs", "bespoke-order"]},
    {"location_id": "garment-works", "name": "Garment Works", "kind": "manufacturing", "destination_id": "", "activities": ["manufacture", "quality-control"]},
    {"location_id": "vintage-store", "name": "Vintage Store", "kind": "vintage", "destination_id": "", "activities": ["thrift", "consign", "restore"]},
    {"location_id": "fashion-museum", "name": "Fashion Museum", "kind": "museum", "destination_id": "", "activities": ["view-archive", "loan-piece"]},
    {"location_id": "event-space", "name": "Event Space", "kind": "events", "destination_id": "", "activities": ["host-event", "attend-event"]},
    {"location_id": "vip-fashion-club", "name": "VIP Fashion Club", "kind": "club", "destination_id": "", "activities": ["network", "after-party"]},
    {"location_id": "fashion-cafe", "name": "Fashion Café", "kind": "meeting_space", "destination_id": "", "activities": ["meet", "discuss", "collaborate"]},
)


def list_fashion_locations(kind: Optional[str] = None) -> List[Dict[str, Any]]:
    if kind:
        key = clean_text(kind, 40)
        return [dict(entry) for entry in FASHION_LOCATIONS if entry["kind"] == key]
    return [dict(entry) for entry in FASHION_LOCATIONS]


def get_fashion_location(location_id: str) -> Dict[str, Any]:
    key = clean_text(location_id, 80)
    for entry in FASHION_LOCATIONS:
        if entry["location_id"] == key:
            return dict(entry)
    raise FashionSystemError(404, "Fashion location not found")


# ── AI fashion assistance (deterministic, offline-safe) ─────────────

AI_FEATURES: Tuple[str, ...] = (
    "outfit_suggestions", "wardrobe_organisation", "colour_coordination",
    "style_analysis", "design_inspiration", "fashion_assistant",
    "personal_stylist", "trend_analysis", "collection_planning",
    "design_feedback", "customer_support", "npc_recommendations",
    "competition_judging", "outfit_descriptions", "lookbook",
    "photo_composition", "brand_campaign", "accessibility_description",
)

_BLOCKED_WORDS = ("counterfeit replica", "stolen design", "hate", "harass")
_FAQ: Dict[str, str] = {
    "fit": "Open the fitting room: body measurements and the garment size chart give your ease and a suggested size.",
    "own": "Purchases are recorded in your unified inventory; a piece you own can be worn, customised and resold.",
    "sell": "List an owned piece on the marketplace, or stock it in your boutique.",
    "runway": "Host a show from Runway Hall: cast models, prepare walks, open the audience, then run it.",
    "trend": "Trends move weekly. Post outfits with trend hashtags to boost one.",
    "npc": "NPCs have their own style identities, wardrobes and budgets and will shop and dress on their own.",
}


def ai_mode() -> Dict[str, Any]:
    """Report honestly whether a model provider is configured."""
    return {
        "provider": "local-deterministic",
        "live_model": False,
        "note": "Every AI feature has a deterministic local implementation; a configured provider may replace the prose.",
    }


def ai_suggest_outfit(db: Session, user_id: str, occasion: Any = "everyday", season: Any = "all") -> Dict[str, Any]:
    suggestions = recommend_outfits(
        db, user_id,
        occasion=enum_value(occasion, OCCASIONS, "occasion", "everyday"),
        season=enum_value(season, SEASONS, "season", "all"),
        limit=3,
    )
    return {"mode": ai_mode(), "suggestions": suggestions}


def ai_colour_coordination(colours: Any) -> Dict[str, Any]:
    cleaned = colour_list(colours)
    score, notes = colour_harmony(cleaned)
    return {"colours": cleaned, "harmony": score, "notes": notes, "mode": ai_mode()}


def ai_style_analysis(items: Any, context: Any = None) -> Dict[str, Any]:
    rating = rate_outfit(items, context if isinstance(context, dict) else {})
    strongest = max(rating["dimensions"], key=lambda dimension: dimension["score"])
    weakest = min(rating["dimensions"], key=lambda dimension: dimension["score"])
    return {
        "rating": rating,
        "summary": f"Strongest: {strongest['label']} ({strongest['score']:.2f}). Weakest: {weakest['label']} ({weakest['score']:.2f}).",
        "mode": ai_mode(),
    }


def ai_design_inspiration(prompt: Any, palette: Any = None) -> Dict[str, Any]:
    seed = _digest(clean_text(prompt, 200))
    words = ("deconstructed", "soft", "architectural", "fluid", "layered", "cropped", "tailored", "organic", "geometric", "romantic")
    materials = ("silk", "denim", "wool", "linen", "leather", "knit", "chiffon", "satin")
    chosen_words = [words[(seed >> index) % len(words)] for index in range(3)]
    chosen_materials = [materials[(seed >> (index + 8)) % len(materials)] for index in range(2)]
    return {
        "prompt": clean_text(prompt, 200),
        "keywords": chosen_words,
        "materials": chosen_materials,
        "palette": colour_list(palette) or ["#2b2b2b", "#f2ead8"],
        "silhouette": chosen_words[0],
        "mode": ai_mode(),
    }


def ai_design_feedback(fields: Any) -> Dict[str, Any]:
    document = fields if isinstance(fields, dict) else {}
    present = set(document)
    expected = {"color", "material", "pattern", "fit", "length"}
    missing = sorted(expected - present)
    advice = [f"Add a {key} choice to make the design read clearly." for key in missing]
    if "print" in present and "embroidery" in present:
        advice.append("Print and embroidery compete; keep one as the focal point.")
    if "logo" in present:
        advice.append("Check that the logo is licensed for this garment.")
    return {
        "fields": sorted(present), "missing": missing, "advice": advice,
        "completeness": round(len(present) / len(expected | present), 3) if present else 0.0,
        "mode": ai_mode(),
    }


def ai_outfit_description(items: Any) -> Dict[str, Any]:
    normalised = normalise_items(items)
    parts = []
    for item in normalised:
        bit = item["name"] or item["category"]
        if item.get("color"):
            bit = f"{item['color']} {bit}"
        if item.get("fabric"):
            bit += f" in {item['fabric']}"
        parts.append(bit)
    sentence = "A look with " + ", ".join(parts) + "." if parts else "An empty look."
    return {"description": sentence, "plain": sentence.replace("#", ""), "mode": ai_mode()}


def ai_lookbook(db: Session, user_id: str, limit: int = 5) -> Dict[str, Any]:
    outfits = (
        db.query(database.FashionOutfitPreset)
        .filter_by(user_id=user_id, archived=False)
        .order_by(database.FashionOutfitPreset.updated_at.desc())
        .limit(max(1, min(limit, 20)))
        .all()
    )
    pages = []
    for row in outfits:
        rating = rate_outfit(row.items)
        pages.append({
            "outfit_id": row.outfit_id, "title": row.name, "occasion": row.occasion,
            "items": list(row.items or []), "rating": rating["total"], "stars": rating["stars"],
            "caption": f"{row.name} for {row.occasion}: {rating['stars']} stars.",
        })
    return {"title": "Your lookbook", "pages": pages, "mode": ai_mode()}


def ai_photo_composition(items: Any) -> Dict[str, Any]:
    normalised = normalise_items(items)
    has_full = any(item["category"] in ("dress", "bottom") for item in normalised)
    return {
        "framing": "full-body" if has_full else "three-quarter",
        "rule_of_thirds": True,
        "suggested_backdrop": "neutral studio" if len(normalised) <= 4 else "editorial set",
        "lighting": "soft key with rim light",
        "tip": "Leave headroom for tall hats and heel room for long hems.",
        "mode": ai_mode(),
    }


def ai_campaign_copy(db: Session, user_id: str, brand_id: str) -> Dict[str, Any]:
    profile = brand_profile(db, brand_id)
    brand = profile["brand"]
    aesthetic = brand.get("aesthetic") or "modern"
    return {
        "headline": f"{brand['name']}: {aesthetic} for every entrance.",
        "tagline": brand.get("tagline") or "Made to be noticed.",
        "body": (
            f"{brand['name']} presents its latest chapter. {brand.get('description') or ''} "
            "Shot on the runway, styled for the street."
        ).strip(),
        "hashtags": [f"#{slugify(brand['name'], 24)}", "#ORVYNEfashion", f"#{slugify(aesthetic, 20)}"],
        "mode": ai_mode(),
    }


def ai_accessibility_description(items: Any) -> Dict[str, Any]:
    normalised = normalise_items(items)
    described = [
        f"{item['category']} in {item['color'] or 'an unspecified colour'}" for item in normalised
    ]
    text = "Outfit: " + "; ".join(described) + "." if described else "Outfit: no items."
    return {"alt_text": text[:1000], "item_count": len(normalised), "mode": ai_mode()}


def ai_content_safety(text: Any) -> Dict[str, Any]:
    body = clean_text(text, 2000).lower()
    hits = [word for word in _BLOCKED_WORDS if word in body]
    return {"allowed": not hits, "flags": hits, "mode": ai_mode()}


def ai_customer_support(question: Any) -> Dict[str, Any]:
    body = clean_text(question, 300).lower()
    for key, answer in _FAQ.items():
        if key in body:
            return {"answer": answer, "matched": key, "mode": ai_mode()}
    return {
        "answer": "I can help with fitting, ownership, selling, runway shows, trends and NPCs. Try one of those words.",
        "matched": None, "topics": list(_FAQ), "mode": ai_mode(),
    }


def ai_competition_judging(entries: Any) -> Dict[str, Any]:
    if not isinstance(entries, list):
        raise FashionSystemError(422, "entries must be a list")
    ranked = []
    for entry in entries[:50]:
        if not isinstance(entry, dict):
            continue
        rating = rate_outfit(entry.get("items") or [])
        ranked.append({"user_id": clean_text(entry.get("user_id"), 64), "score": rating["total"], "stars": rating["stars"]})
    ranked.sort(key=lambda item: -item["score"])
    return {
        "advisory": True,
        "ranking": ranked,
        "note": "Advisory only: a human judge or panel decides the final result.",
        "mode": ai_mode(),
    }


# ── Multiplayer fashion sessions ─────────────────────────────────────

SESSION_KINDS: Tuple[str, ...] = ("styling", "photoshoot", "show_floor", "shopping", "design", "runway")


def _session_payload(row: database.FashionSession) -> Dict[str, Any]:
    return {
        "session_id": row.session_id, "kind": row.kind, "host_id": row.host_id,
        "participants": list(row.participants or []), "state": dict(row.state or {}),
        "status": row.status, "revision": int(row.revision or 1),
        "expires_day": int(row.expires_day or 0), "updated_at": _iso(row.updated_at),
    }


def _session_row(db: Session, session_id: str) -> database.FashionSession:
    row = db.query(database.FashionSession).filter_by(session_id=clean_text(session_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Fashion session not found")
    return row


def create_session(
    db: Session,
    user_id: str,
    *,
    kind: Any = "styling",
    state: Any = None,
    day: Any = 0,
    expires_day: Any = 0,
) -> Dict[str, Any]:
    row = database.FashionSession(
        session_id=_new_id("ses"),
        kind=enum_value(kind, SESSION_KINDS, "kind", "styling"),
        host_id=user_id,
        participants=[{"user_id": user_id, "role": "host", "joined_at": _iso(utcnow())}],
        state=state if isinstance(state, dict) else {},
        expires_day=max(_day(day), _day(expires_day)),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _session_payload(row)


def join_session(db: Session, user_id: str, session_id: str) -> Dict[str, Any]:
    row = _session_row(db, session_id)
    if row.status != "open":
        raise FashionSystemError(409, "That session is closed.")
    participants = list(row.participants or [])
    if any(entry.get("user_id") == user_id for entry in participants):
        return _session_payload(row)
    if len(participants) >= MAX_SESSIONS_PARTICIPANTS:
        raise FashionSystemError(409, "That session is full.")
    participants.append({"user_id": user_id, "role": "collaborator", "joined_at": _iso(utcnow())})
    row.participants = participants
    row.revision = int(row.revision or 1) + 1
    db.commit()
    db.refresh(row)
    return _session_payload(row)


def update_session(
    db: Session,
    user_id: str,
    session_id: str,
    *,
    state: Any,
    revision: Any,
) -> Dict[str, Any]:
    row = _session_row(db, session_id)
    if row.status != "open":
        raise FashionSystemError(409, "That session is closed.")
    if user_id not in {entry.get("user_id") for entry in (row.participants or [])}:
        raise FashionSystemError(403, "Join the session before editing it.")
    expected = bounded_int(revision, 0, 0, 1_000_000)
    if expected != int(row.revision or 1):
        raise FashionSystemError(409, f"The session moved on (revision {row.revision}); refresh before saving.")
    if not isinstance(state, dict):
        raise FashionSystemError(422, "state must be an object")
    row.state = state
    row.revision = int(row.revision or 1) + 1
    db.commit()
    db.refresh(row)
    return _session_payload(row)


def leave_session(db: Session, user_id: str, session_id: str) -> Dict[str, Any]:
    row = _session_row(db, session_id)
    participants = [entry for entry in (row.participants or []) if entry.get("user_id") != user_id]
    if len(participants) == len(row.participants or []):
        raise FashionSystemError(404, "You are not in that session.")
    if not participants:
        row.status = "closed"
    row.participants = participants
    row.revision = int(row.revision or 1) + 1
    db.commit()
    db.refresh(row)
    return _session_payload(row)


def session_state(db: Session, session_id: str) -> Dict[str, Any]:
    """Reconnect recovery: the latest committed state and revision."""
    return _session_payload(_session_row(db, session_id))


def close_session(db: Session, user_id: str, session_id: str) -> Dict[str, Any]:
    row = _session_row(db, session_id)
    if row.host_id != user_id:
        raise FashionSystemError(403, "Only the host can close the session.")
    row.status = "closed"
    row.revision = int(row.revision or 1) + 1
    db.commit()
    db.refresh(row)
    return _session_payload(row)


# ── Advanced differentiators ────────────────────────────────────────


def personal_style_identity(db: Session, user_id: str) -> Dict[str, Any]:
    """An evolving style identity from preferences, outfits, posts and designs."""
    profile = db.query(database.FashionProfile).filter_by(user_id=user_id).first()
    outfits = db.query(database.FashionOutfitPreset).filter_by(user_id=user_id, archived=False).all()
    posts = db.query(database.FashionPost).filter_by(user_id=user_id, status="visible").all()
    designs = db.query(database.FashionDesign).filter_by(user_id=user_id).all()
    scores: Dict[str, float] = {aesthetic: 0.0 for aesthetic in STYLE_AESTHETICS}
    if profile is not None and (profile.style_identity or {}).get("aesthetic") in scores:
        scores[profile.style_identity["aesthetic"]] += 3.0
    occasion_counts: Dict[str, int] = {}
    for outfit in outfits:
        occasion_counts[outfit.occasion] = occasion_counts.get(outfit.occasion, 0) + 1
    occasion_map = {
        "street": "streetwear", "formal": "classic", "evening": "glamour",
        "wedding": "romantic", "sport": "athleisure", "work": "minimal",
        "party": "glamour", "beach": "bohemian", "lounge": "minimal",
    }
    for occasion, count in occasion_counts.items():
        scores[occasion_map.get(occasion, "classic")] += count * 0.5
    tag_counts: Dict[str, int] = {}
    for post in posts:
        for tag in post.hashtags or []:
            tag_counts[str(tag).lower()] = tag_counts.get(str(tag).lower(), 0) + 1
    for tag, count in tag_counts.items():
        for aesthetic in scores:
            if aesthetic.replace("_", " ") in tag or tag in aesthetic:
                scores[aesthetic] += count * 0.7
    for design in designs:
        scores["avant_garde" if design.parent_design_id else "quiet_luxury"] += 0.3
    dominant = max(scores, key=scores.get) if any(scores.values()) else "classic"
    ranked = sorted(scores.items(), key=lambda pair: -pair[1])
    return {
        "dominant": dominant,
        "scores": {key: round(value, 2) for key, value in ranked if value > 0},
        "evidence": {
            "outfits": len(outfits), "posts": len(posts), "designs": len(designs),
            "occasions": occasion_counts,
        },
        "summary": f"Your style reads as {dominant.replace('_', ' ')}, shaped by {len(outfits)} outfits and {len(posts)} posts.",
    }


def publish_editorial(
    db: Session,
    user_id: str,
    *,
    title: Any,
    sections: Any,
    cover: Any = None,
    hashtags: Any = None,
) -> Dict[str, Any]:
    if not isinstance(sections, list) or not sections:
        raise FashionSystemError(422, "An editorial needs sections.")
    return create_post(
        db, user_id, kind="editorial", caption=title,
        look={"sections": sections, "cover": cover if isinstance(cover, dict) else {}},
        hashtags=hashtags or ["editorial"],
    )


def living_calendar(db: Session, day: Any = 0) -> Dict[str, Any]:
    today = _day(day)
    events = event_calendar(db, today, today + 7)["events"]
    competitions = [
        entry for entry in list_competitions_for_calendar(db)
        if int(entry["starts_day"]) <= today + 7 and int(entry["ends_day"]) >= today
    ]
    trends = list_trends(db)[:5]
    return {
        "day": today,
        "events": events,
        "competitions": competitions,
        "trends": [{"name": trend["name"], "status": trend["status"]} for trend in trends],
    }


def list_competitions_for_calendar(db: Session) -> List[Dict[str, Any]]:
    rows = db.query(database.FashionCompetition).order_by(database.FashionCompetition.starts_day.asc()).limit(100).all()
    return [
        {
            "competition_id": row.competition_id, "title": row.title, "kind": row.kind,
            "starts_day": int(row.starts_day or 0), "ends_day": int(row.ends_day or 0),
            "status": row.status,
        }
        for row in rows
    ]


def emergent_culture(db: Session) -> Dict[str, Any]:
    npcs = db.query(database.NpcFashionProfile).all()
    style_counts: Dict[str, int] = {}
    for row in npcs:
        style_counts[row.style_identity] = style_counts.get(row.style_identity, 0) + 1
    posts = db.query(database.FashionPost).filter_by(status="visible").limit(200).all()
    hashtags: Dict[str, int] = {}
    for post in posts:
        for tag in post.hashtags or []:
            hashtags[str(tag).lower()] = hashtags.get(str(tag).lower(), 0) + 1
    return {
        "npc_aesthetics": style_counts,
        "player_hashtags": sorted(hashtags.items(), key=lambda pair: -pair[1])[:10],
        "trends": [trend["name"] for trend in list_trends(db)[:5]],
        "regions": {region: list(styles) for region, styles in REGION_STYLES.items()},
        "summary": "NPC communities and player posts push trends in different directions; regions keep their own aesthetics.",
    }


def collect_an_industry_summary(db: Session, user_id: str) -> Dict[str, Any]:
    brands = db.query(database.FashionBrand).filter_by(owner_id=user_id).all()
    boutiques = db.query(database.FashionBoutique).filter_by(owner_id=user_id).all()
    listings = db.query(database.FashionMarketListing).filter_by(seller_id=user_id).all()
    careers = db.query(database.FashionCareer).filter_by(user_id=user_id).all()
    return {
        "brands": [brand.brand_id for brand in brands],
        "boutiques": [boutique.boutique_id for boutique in boutiques],
        "listings": len(listings),
        "careers": {row.role: row.xp for row in careers},
        "summary": f"{len(brands)} label(s), {len(boutiques)} boutique(s), {len(listings)} listing(s).",
    }


__all__ = [
    "ensure_profile", "get_profile", "update_profile", "follow", "unfollow",
    "create_post", "get_post", "feed", "like_post", "unlike_post",
    "bookmark_post", "comment_post", "trending_fashion", "discover",
    "moderate_post", "TREND_SEED", "REGION_STYLES", "ensure_trends",
    "list_trends", "advance_trends", "create_trend", "boost_trend",
    "trend_forecast", "trend_report", "region_preferences",
    "NPC_FASHION_ROLES", "ensure_npc_profile", "get_npc_fashion",
    "npc_fashion_day", "npc_react_to_outfit", "npc_recommend_designer",
    "npc_community_snapshot", "npc_relationship", "EVENT_KINDS",
    "create_event", "invite_to_event", "register_for_event",
    "attend_event", "close_event", "event_calendar", "event_history",
    "FASHION_LOCATIONS", "list_fashion_locations", "get_fashion_location",
    "AI_FEATURES", "ai_mode", "ai_suggest_outfit", "ai_colour_coordination",
    "ai_style_analysis", "ai_design_inspiration", "ai_design_feedback",
    "ai_outfit_description", "ai_lookbook", "ai_photo_composition",
    "ai_campaign_copy", "ai_accessibility_description", "ai_content_safety",
    "ai_customer_support", "ai_competition_judging", "SESSION_KINDS",
    "create_session", "join_session", "update_session", "leave_session",
    "session_state", "close_session", "personal_style_identity",
    "publish_editorial", "living_calendar", "emergent_culture",
    "collect_an_industry_summary",
]
