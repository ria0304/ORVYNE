"""Influencer analytics and fashion livestreams.

Audience numbers are honest estimates derived deterministically from the
player's own profile and post counters - never surveillance data. Livestreams
carry their product showcase and, when a brand is involved, require an explicit
sponsorship disclosure before the stream can start.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ... import database
from ..common import (
    FashionSystemError,
    bounded_int,
    clean_text,
    rank_for_xp,
    utcnow,
)
from .social import ensure_profile
from .support import _day, _digest, _iso, _new_id

REGION_MARKETS = (
    "paris", "london", "tokyo", "seoul", "new-york", "berlin",
    "copenhagen", "los-angeles",
)
AGE_BANDS = ("16-24", "25-34", "35-44", "45+")


def influencer_analytics(db: Session, user_id: str) -> Dict[str, Any]:
    profile = ensure_profile(db, user_id)
    db.commit()
    posts = db.query(database.FashionPost).filter_by(user_id=user_id, status="visible").all()
    followers = int(profile.followers or 0)
    digest = _digest(user_id)
    region_weights = [((digest >> (index * 5)) % 40) + 10 for index in range(len(REGION_MARKETS))]
    region_total = sum(region_weights)
    regions = {
        region: round(followers * weight / region_total, 1)
        for region, weight in zip(REGION_MARKETS, region_weights)
    }
    age_weights = [((digest >> (index * 7 + 3)) % 30) + 8 for index in range(len(AGE_BANDS))]
    age_total = sum(age_weights)
    ages = {
        band: round(followers * weight / age_total, 1)
        for band, weight in zip(AGE_BANDS, age_weights)
    }
    likes = sum(int(post.likes or 0) for post in posts)
    comments = sum(int(post.comment_count or 0) for post in posts)
    reach = max(1, followers * max(1, len(posts)))
    career = db.query(database.FashionCareer).filter_by(user_id=user_id, role="influencer").first()
    streams = db.query(database.FashionLivestream).filter_by(host_id=user_id).all()
    sponsored = sum(1 for stream in streams if (stream.sponsorship or {}).get("brand_id"))
    top_region = max(regions, key=lambda name: regions[name]) if regions else None
    return {
        "user_id": user_id,
        "handle": profile.handle,
        "followers": followers,
        "following": int(profile.following or 0),
        "regions": regions,
        "age_bands": ages,
        "top_region": top_region,
        "engagement_rate": round(min(1.0, (likes + comments) / reach), 3),
        "posts": len(posts),
        "likes": likes,
        "comments": comments,
        "rank": rank_for_xp(int(career.xp or 0)) if career is not None else "aspirant",
        "livestreams": len(streams),
        "sponsored_streams": sponsored,
        "privacy": profile.privacy,
        "disclosure_required": True,
        "note": "Audience splits are deterministic estimates from your own profile and posts, not tracked personal data.",
    }


def _stream_payload(row: database.FashionLivestream) -> Dict[str, Any]:
    sponsorship = dict(row.sponsorship or {})
    return {
        "stream_id": row.stream_id, "host_id": row.host_id, "title": row.title,
        "products": list(row.products or []), "viewers": int(row.viewers or 0),
        "audience": list(row.audience or []), "sponsorship": sponsorship,
        "disclosed": bool(sponsorship.get("disclosed")) if sponsorship else False,
        "status": row.status, "started_day": int(row.started_day or 0),
        "created_at": _iso(row.created_at),
    }


def _stream_row(db: Session, stream_id: str) -> database.FashionLivestream:
    row = db.query(database.FashionLivestream).filter_by(stream_id=clean_text(stream_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Livestream not found")
    return row


def start_livestream(
    db: Session,
    user_id: str,
    *,
    title: Any,
    products: Any = None,
    sponsorship: Any = None,
    day: Any = 0,
) -> Dict[str, Any]:
    sponsorship_doc: Dict[str, Any] = {}
    if isinstance(sponsorship, dict) and sponsorship.get("brand_id"):
        sponsorship_doc = {
            "brand_id": clean_text(sponsorship.get("brand_id"), 64),
            "disclosed": bool(sponsorship.get("disclosed")),
            "label": clean_text(sponsorship.get("label"), 120) or "Sponsored",
        }
        if not sponsorship_doc["disclosed"]:
            raise FashionSystemError(422, "Sponsored streams must disclose the brand before going live.")
    product_list: List[Dict[str, Any]] = []
    for raw in (products or [])[:20]:
        if not isinstance(raw, dict):
            continue
        item_id = clean_text(raw.get("item_id"), 80)
        if not item_id:
            continue
        product_list.append({
            "item_id": item_id,
            "name": clean_text(raw.get("name"), 120) or item_id,
            "price": bounded_int(raw.get("price"), 0, 0, 10_000_000),
        })
    row = database.FashionLivestream(
        stream_id=_new_id("live"),
        host_id=user_id,
        title=clean_text(title, 120) or "Fashion livestream",
        products=product_list,
        sponsorship=sponsorship_doc,
        audience=[{"user_id": user_id, "role": "host", "joined_at": _iso(utcnow())}],
        viewers=1,
        started_day=_day(day),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _stream_payload(row)


def join_livestream(db: Session, user_id: str, stream_id: str) -> Dict[str, Any]:
    row = _stream_row(db, stream_id)
    if row.status != "live":
        raise FashionSystemError(409, "That stream has ended.")
    audience = list(row.audience or [])
    if any(entry.get("user_id") == user_id for entry in audience):
        return _stream_payload(row)
    if len(audience) >= 500:
        raise FashionSystemError(409, "That stream is full.")
    audience.append({"user_id": user_id, "role": "viewer", "joined_at": _iso(utcnow())})
    row.audience = audience
    row.viewers = len(audience)
    db.commit()
    db.refresh(row)
    return _stream_payload(row)


def end_livestream(db: Session, user_id: str, stream_id: str) -> Dict[str, Any]:
    row = _stream_row(db, stream_id)
    if row.host_id != user_id:
        raise FashionSystemError(403, "Only the host can end this stream.")
    if row.status != "live":
        raise FashionSystemError(409, "That stream already ended.")
    row.status = "ended"
    row.viewers = len(row.audience or [])
    db.commit()
    db.refresh(row)
    return _stream_payload(row)


def list_livestreams(db: Session, status: Optional[str] = None, limit: int = 20) -> List[Dict[str, Any]]:
    q = db.query(database.FashionLivestream)
    if status:
        q = q.filter_by(status=clean_text(status, 16))
    rows = q.order_by(database.FashionLivestream.created_at.desc()).limit(max(1, min(limit, 100))).all()
    return [_stream_payload(row) for row in rows]
