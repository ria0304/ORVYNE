"""Achievements / Codex for ORVYNE (Pack 3, F3.5).

44 authored achievements in four families (missions, wardrobe, people,
moments). Unlocks are evaluated server-side from durable records on every
game-state load and inserted idempotently (unique user+achievement), so
replays and reloads never double-unlock and there are no timers or guilt
mechanics — the Codex simply fills as the player lives on the Lane.
Metrics come only from records that exist today (completed mission looks
with their submitted context, captures, saved outfits, wallet, friendships);
achievements whose moment has not happened yet stay locked, honestly.
"""

from __future__ import annotations

from typing import Any, Dict, List

from .. import database
from ..npc.friendship import level_for_points
from ..services import inventory_service
from .missions import MISSIONS

ACHIEVEMENTS: List[Dict[str, str]] = [
    # Missions & stars
    {"id": "first-impression", "category": "Missions", "label": "First Impression", "description": "Complete your first mission on the Lane."},
    {"id": "lane-regular", "category": "Missions", "label": "Lane Regular", "description": "Complete 3 missions."},
    {"id": "tastemaker-path", "category": "Missions", "label": "Tastemaker Path", "description": "Complete 6 missions."},
    {"id": "all-seasons", "category": "Missions", "label": "All Seasons", "description": "Complete a mission in every season."},
    {"id": "star-collector", "category": "Missions", "label": "Star Collector", "description": "Earn 10 mission stars in total."},
    {"id": "star-perfect", "category": "Missions", "label": "Perfect Season", "description": "Earn 25 mission stars in total."},
    {"id": "perfect-first", "category": "Missions", "label": "Perfect First", "description": "Earn 3 stars on your very first completed mission."},
    {"id": "signature-style", "category": "Missions", "label": "Signature Style", "description": "Complete “Lane Icon”, the season finale."},
    # Wardrobe & colour
    {"id": "colour-five", "category": "Wardrobe", "label": "Finding Colour", "description": "Wear 5 different colours across completed looks."},
    {"id": "colour-ten", "category": "Wardrobe", "label": "Colourful", "description": "Wear 10 different colours across completed looks."},
    {"id": "colour-fifteen", "category": "Wardrobe", "label": "Living Palette", "description": "Wear 15 different colours across completed looks."},
    {"id": "wardrobe-wide", "category": "Wardrobe", "label": "Wide Wardrobe", "description": "Try 4 different garment categories in completed looks."},
    {"id": "full-wardrobe", "category": "Wardrobe", "label": "Full Wardrobe", "description": "Try 6 different garment categories in completed looks."},
    {"id": "everything-tried", "category": "Wardrobe", "label": "Everything Tried", "description": "Try 8 different garment categories in completed looks."},
    {"id": "lookbook-three", "category": "Wardrobe", "label": "Lookbook Begun", "description": "Save 3 outfits to your wardrobe lookbook."},
    {"id": "lookbook-ten", "category": "Wardrobe", "label": "Lookbook Keeper", "description": "Save 10 outfits to your wardrobe lookbook."},
    # Places
    {"id": "studio-visit", "category": "Places", "label": "Studio Guest", "description": "Complete a mission at Studio 12."},
    {"id": "cafe-visit", "category": "Places", "label": "Café Regular", "description": "Complete a mission at the Lane café."},
    {"id": "boutique-visit", "category": "Places", "label": "Boutique Star", "description": "Complete a mission at the Lane Boutique."},
    {"id": "mirror-visit", "category": "Places", "label": "Mirror Memory", "description": "Complete a mission at your dressing mirror."},
    # People & friendship
    {"id": "met-ines", "category": "People", "label": "Meet Ines", "description": "Have a real conversation with Ines."},
    {"id": "met-mara", "category": "People", "label": "Meet Mara", "description": "Have a real conversation with Mara."},
    {"id": "met-theo", "category": "People", "label": "Meet Theo", "description": "Have a real conversation with Theo."},
    {"id": "met-jun", "category": "People", "label": "Meet Jun", "description": "Have a real conversation with Jun."},
    {"id": "met-suki", "category": "People", "label": "Meet Suki", "description": "Have a real conversation with Suki."},
    {"id": "trusted-three", "category": "People", "label": "Trusted Three", "description": "Reach friendship level 3 with three neighbours."},
    {"id": "beloved", "category": "People", "label": "Beloved", "description": "Reach friendship level 5 with a neighbour."},
    {"id": "first-chat", "category": "People", "label": "First Chat", "description": "Talk with a Lane neighbour (they remember what you wore)."},
    {"id": "chatty-ten", "category": "People", "label": "Good Conversationalist", "description": "Have 10 conversations across the Lane."},
    {"id": "chatty-twentyfive", "category": "People", "label": "Old Friend of the Lane", "description": "Have 25 conversations across the Lane."},
    # Moments (photos, weather, time, style)
    {"id": "snap-one", "category": "Moments", "label": "First Photograph", "description": "Capture your first photo moment."},
    {"id": "snap-five", "category": "Moments", "label": "Album Keeper", "description": "Capture 5 photo moments."},
    {"id": "snap-fifteen", "category": "Moments", "label": "Lane Archivist", "description": "Capture 15 photo moments."},
    {"id": "rain-ready", "category": "Moments", "label": "Rain Ready", "description": "Complete a mission look on a rainy day — dressed for the weather."},
    {"id": "night-owl", "category": "Moments", "label": "Night Owl", "description": "Complete a mission after dark, under the lamps."},
    {"id": "early-bird", "category": "Moments", "label": "Early Bird", "description": "Complete a mission before 9 in the morning."},
    {"id": "golden-hour", "category": "Moments", "label": "Golden Hour", "description": "Present a look in the golden hour (5–8pm)."},
    {"id": "harmony-star", "category": "Moments", "label": "In Harmony", "description": "Score 90+ for colour harmony on a mission."},
    {"id": "originality-star", "category": "Moments", "label": "Original", "description": "Score 90+ for originality — a combination nobody has seen from you."},
    {"id": "muse-rank", "category": "Moments", "label": "Muse", "description": "Reach the Muse reputation rank."},
    {"id": "icon-rank", "category": "Moments", "label": "Icon", "description": "Reach the Icon reputation rank."},
    {"id": "saver", "category": "Moments", "label": "Careful Saver", "description": "Hold 11,000 ORV in your wallet."},
    {"id": "first-purchase", "category": "Moments", "label": "First Boutique Bag", "description": "Buy your first piece at the Lane Boutique."},
    {"id": "collector", "category": "Moments", "label": "Collector", "description": "Own 5 boutique pieces."},
    # Style Daybook (passport, colour season, thrift, dance, magazine, costume)
    {"id": "colour-seasoned", "category": "Style", "label": "Colour Seasoned", "description": "Finish the Colour Season Quiz and save your palette."},
    {"id": "thrift-debut", "category": "Style", "label": "Second-Life Shopper", "description": "Buy your first piece at the Thrift Market."},
    {"id": "thrift-five", "category": "Style", "label": "Thrift Devotee", "description": "Buy 5 thrifted pieces."},
    {"id": "upcycler", "category": "Style", "label": "Upcycler", "description": "Upcycle a thrifted piece for extra Green Score."},
    {"id": "green-heart", "category": "Style", "label": "Green Heart", "description": "Reach a Green Score of 50."},
    {"id": "dance-debut", "category": "Style", "label": "First Dance", "description": "Complete a set on the Dance Floor."},
    {"id": "dance-star", "category": "Style", "label": "Floor Star", "description": "Score 90% or more on the Dance Floor."},
    {"id": "cover-star", "category": "Style", "label": "Cover Star", "description": "Print your Fashion Magazine cover."},
    {"id": "costume-debut", "category": "Style", "label": "Costume Designer", "description": "Present a design for an NPC costume brief."},
    {"id": "costume-star", "category": "Style", "label": "Commissioned Eye", "description": "Score 90+ on an NPC costume brief."},
]


def _metrics(db: Any, user_id: str, wallet: Dict[str, Any], rank_index: int) -> Dict[str, Any]:
    completed = (
        db.query(database.GameMissionProgress)
        .filter_by(user_id=user_id, status="completed")
        .order_by(database.GameMissionProgress.id.asc())
        .all()
    )
    looks: List[Dict[str, Any]] = []
    colours = set()
    categories = set()
    contexts: List[Dict[str, Any]] = []
    seasons = set()
    locations = set()
    stars_total = 0
    best_harmony = 0
    best_originality = 0
    for row in completed:
        score = row.score or {}
        stars_total += int(row.stars or 0)
        mission = MISSIONS.get(row.mission_id) or {}
        if mission.get("season"):
            seasons.add(mission["season"])
        if mission.get("location_id"):
            locations.add(mission["location_id"])
        breakdown = score.get("breakdown") or {}
        best_harmony = max(best_harmony, int(breakdown.get("harmony") or 0))
        best_originality = max(best_originality, int(breakdown.get("originality") or 0))
        context = score.get("context") or {}
        if isinstance(context, dict) and context:
            contexts.append(context)
            if context.get("location_id"):
                locations.add(str(context["location_id"]))
        items = score.get("items") or []
        if isinstance(items, list):
            looks.append({"mission_id": row.mission_id, "stars": row.stars, "items": items})
            for item in items:
                if isinstance(item, dict):
                    colour = str(item.get("color") or "").strip().lower().lstrip("#")
                    if colour:
                        colours.add(colour)
                    cat = str(item.get("category") or item.get("slot") or "").strip().lower()
                    if cat:
                        categories.add(cat)

    friendships = db.query(database.NpcFriendship).filter_by(user_id=user_id).all()
    talks_by_npc = {row.npc_id: int(row.talks or 0) for row in friendships}
    levels = [level_for_points(int(row.points or 0)) for row in friendships]

    style_profile = db.query(database.StyleProfiles).filter_by(user_id=user_id).first()
    thrift_buys = db.query(database.ThriftPurchases).filter_by(user_id=user_id).count()
    dance_rows = db.query(database.DanceSessions).filter_by(user_id=user_id).all()
    dance_best = max(
        (int((row.score or {}).get("percent") or 0) for row in dance_rows if row.score),
        default=0,
    )
    costume_rows = db.query(database.CostumeChallengeProgress).filter_by(user_id=user_id).all()
    costume_best = max((int(row.best_total or 0) for row in costume_rows), default=0)
    magazine_covers = db.query(database.MagazineCovers).filter_by(user_id=user_id).count()

    def _hour(ctx: Dict[str, Any]):
        hour = ctx.get("hour")
        return float(hour) if isinstance(hour, (int, float)) else None

    return {
        "missions_completed": len(completed),
        "stars_total": stars_total,
        "seasons": len(seasons),
        "first_stars": int(completed[0].stars or 0) if completed else 0,
        "signature_done": any(row.mission_id == "lane-icon" for row in completed),
        "distinct_colours": len(colours),
        "distinct_categories": len(categories),
        "outfits_saved": db.query(database.OutfitSaves).filter_by(user_id=user_id).count(),
        "locations": locations,
        "talks_by_npc": talks_by_npc,
        "total_talks": sum(talks_by_npc.values()),
        "trusted_count": sum(1 for lvl in levels if lvl >= 3),
        "max_level": max(levels) if levels else 0,
        "captures": db.query(database.Captures).filter_by(user_id=user_id).count(),
        "rain_ready": any(str(c.get("weather") or "") == "rain" for c in contexts),
        "night_owl": any((_hour(c) is not None and (_hour(c) >= 19 or _hour(c) < 5)) for c in contexts),
        "early_bird": any((_hour(c) is not None and _hour(c) < 9) for c in contexts),
        "golden_hour": any((_hour(c) is not None and 17 <= _hour(c) < 20) for c in contexts),
        "best_harmony": best_harmony,
        "best_originality": best_originality,
        "rank_index": int(rank_index or 0),
        "credits": int(wallet.get("credits") or 0),
        "owned_count": max(
            sum(int(v) for v in (wallet.get("owned") or {}).values() if isinstance(v, int)),
            inventory_service.total_quantity(db, user_id),
        ),
        "colour_season": bool(style_profile and style_profile.colour_season),
        "green_score": int(style_profile.green_score or 0) if style_profile else 0,
        "upcycled_count": len(style_profile.upcycled or []) if style_profile else 0,
        "thrift_buys": thrift_buys,
        "dance_sessions": sum(1 for row in dance_rows if row.score),
        "dance_best": dance_best,
        "magazine_covers": magazine_covers,
        "costume_attempts": sum(int(row.attempts or 0) for row in costume_rows),
        "costume_best": costume_best,
    }


def _rules(m: Dict[str, Any]) -> Dict[str, bool]:
    talks = m["talks_by_npc"]
    return {
        "first-impression": m["missions_completed"] >= 1,
        "lane-regular": m["missions_completed"] >= 3,
        "tastemaker-path": m["missions_completed"] >= 6,
        "all-seasons": m["seasons"] >= 4,
        "star-collector": m["stars_total"] >= 10,
        "star-perfect": m["stars_total"] >= 25,
        "perfect-first": m["missions_completed"] >= 1 and m["first_stars"] >= 3,
        "signature-style": m["signature_done"],
        "colour-five": m["distinct_colours"] >= 5,
        "colour-ten": m["distinct_colours"] >= 10,
        "colour-fifteen": m["distinct_colours"] >= 15,
        "wardrobe-wide": m["distinct_categories"] >= 4,
        "full-wardrobe": m["distinct_categories"] >= 6,
        "everything-tried": m["distinct_categories"] >= 8,
        "lookbook-three": m["outfits_saved"] >= 3,
        "lookbook-ten": m["outfits_saved"] >= 10,
        "studio-visit": "neighbour-studio" in m["locations"],
        "cafe-visit": "lane-cafe" in m["locations"],
        "boutique-visit": "lane-boutique" in m["locations"],
        "mirror-visit": "home-mirror" in m["locations"],
        "met-ines": talks.get("ines", 0) >= 1,
        "met-mara": talks.get("mara", 0) >= 1,
        "met-theo": talks.get("theo", 0) >= 1,
        "met-jun": talks.get("jun", 0) >= 1,
        "met-suki": talks.get("suki", 0) >= 1,
        "trusted-three": m["trusted_count"] >= 3,
        "beloved": m["max_level"] >= 5,
        "first-chat": m["total_talks"] >= 1,
        "chatty-ten": m["total_talks"] >= 10,
        "chatty-twentyfive": m["total_talks"] >= 25,
        "snap-one": m["captures"] >= 1,
        "snap-five": m["captures"] >= 5,
        "snap-fifteen": m["captures"] >= 15,
        "rain-ready": m["rain_ready"],
        "night-owl": m["night_owl"],
        "early-bird": m["early_bird"],
        "golden-hour": m["golden_hour"],
        "harmony-star": m["best_harmony"] >= 90,
        "originality-star": m["best_originality"] >= 90,
        "muse-rank": m["rank_index"] >= 3,
        "icon-rank": m["rank_index"] >= 4,
        "saver": m["credits"] >= 11000,
        "first-purchase": m["owned_count"] >= 1,
        "collector": m["owned_count"] >= 5,
        "colour-seasoned": m["colour_season"],
        "thrift-debut": m["thrift_buys"] >= 1,
        "thrift-five": m["thrift_buys"] >= 5,
        "upcycler": m["upcycled_count"] >= 1,
        "green-heart": m["green_score"] >= 50,
        "dance-debut": m["dance_sessions"] >= 1,
        "dance-star": m["dance_best"] >= 90,
        "cover-star": m["magazine_covers"] >= 1,
        "costume-debut": m["costume_attempts"] >= 1,
        "costume-star": m["costume_best"] >= 90,
    }


def evaluate_achievements(db: Any, user_id: str, wallet: Dict[str, Any], rank_index: int) -> List[Dict[str, Any]]:
    """Unlock newly-earned achievements (idempotent) and return the Codex."""
    rules = _rules(_metrics(db, user_id, wallet, rank_index))
    existing = {
        row.achievement_id: row
        for row in db.query(database.GameAchievementUnlock).filter_by(user_id=user_id).all()
    }
    for ach_id, earned in rules.items():
        if earned and ach_id not in existing:
            row = database.GameAchievementUnlock(user_id=user_id, achievement_id=ach_id)
            db.add(row)
            existing[ach_id] = row
    db.flush()
    payload: List[Dict[str, Any]] = []
    for definition in ACHIEVEMENTS:
        unlock = existing.get(definition["id"])
        payload.append({
            **definition,
            "unlocked": unlock is not None,
            "unlocked_at": unlock.created_at.isoformat() if unlock is not None and unlock.created_at else None,
        })
    return payload
