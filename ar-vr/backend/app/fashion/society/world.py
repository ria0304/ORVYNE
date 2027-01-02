"""Living calendar and emergent culture summaries."""
from __future__ import annotations

from typing import Any, Dict, List

from sqlalchemy.orm import Session

from ... import database
from .events import event_calendar
from .support import _day
from .trends import REGION_STYLES, list_trends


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
