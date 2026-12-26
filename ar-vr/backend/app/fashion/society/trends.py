"""Living trend engine and forecasting."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from ... import database
from ..common import (
    TREND_STATES,
    FashionSystemError,
    bounded_float,
    clamp,
    clean_text,
    enum_value,
    slugify,
    text_list,
)
from .support import _day, _digest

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
        "regions": regions, "top_region": max(regions, key=lambda name: regions[name]) if regions else None,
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
