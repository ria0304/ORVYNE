"""Social fashion network: profiles, posts, feed and discovery."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ... import database
from ..common import (
    MAX_POSTS_PER_DAY,
    VISIBILITIES,
    FashionSystemError,
    clean_text,
    colour_list,
    enum_value,
    normalise_items,
    slugify,
    text_list,
    utcnow,
)
from .support import _iso, _new_id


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
    payload: Dict[str, Any] = {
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
