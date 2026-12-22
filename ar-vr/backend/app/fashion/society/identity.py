"""Personal style identity and editorial publishing."""
from __future__ import annotations

from typing import Any, Dict

from sqlalchemy.orm import Session

from ... import database
from ..common import STYLE_AESTHETICS, FashionSystemError
from .social import create_post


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
    dominant = max(scores, key=lambda name: scores[name]) if any(scores.values()) else "classic"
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
