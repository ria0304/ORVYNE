"""Seasonal events backend (Pack 7): trends, invitations, runway, battles.

Mounted under /api/game by game.py. All rewards are server-granted with
stable keys (`game:<event>:<kind>`, never stars) and deduped per event/day
so replays never double-pay. Trends are deterministic per week index
(the frontend mirrors the same table in `world/trend.ts`).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .. import database, mall
from ..auth import get_current_user
from ..npc.friendship import PERSONAS
from ..services import inventory_service, progression_service
from . import clock as game_clock
from .scoring import classify_colour, score_outfit

router = APIRouter(prefix="/events", tags=["game-events"])

SEASONS = ("spring", "summer", "autumn", "winter")
SEASON_DAYS = 28
RANK_THRESHOLDS = (0, 300, 900, 1800, 3000)


def season_for_day(day_index: int) -> str:
    return SEASONS[(max(0, int(day_index)) // SEASON_DAYS) % 4]


TRENDS: List[Dict[str, Any]] = [
    {"family": "jewel", "tags": ["bright", "cool"], "silhouette": "sharp tailoring", "mood": "confident",
     "accent": "#7a1f2b", "label": "Jewel tones, sharp shoulders"},
    {"family": "warm", "tags": ["warm"], "silhouette": "soft knits", "mood": "cosy",
     "accent": "#c68b59", "label": "Warm camel layers"},
    {"family": "pale", "tags": ["pale", "neutral"], "silhouette": "floaty dresses", "mood": "dreamy",
     "accent": "#e9dcc6", "label": "Pale, floaty layers"},
    {"family": "bright", "tags": ["bright"], "silhouette": "bold colour-blocking", "mood": "playful",
     "accent": "#e0a86a", "label": "Bold colour-blocking"},
    {"family": "dark", "tags": ["dark", "neutral"], "silhouette": "sleek monochrome", "mood": "after-dark",
     "accent": "#23202a", "label": "Sleek monochrome"},
    {"family": "cool", "tags": ["cool"], "silhouette": "clean lines", "mood": "calm",
     "accent": "#33524f", "label": "Cool greens and blues"},
]


def trend_for_week(week_index: int) -> Dict[str, Any]:
    trend = TRENDS[max(0, int(week_index)) % len(TRENDS)]
    return {**trend, "week_index": max(0, int(week_index))}


def trend_for_day(day_index: int) -> Dict[str, Any]:
    return trend_for_week(max(0, int(day_index)) // 7)


def trend_match_percent(items: List[Dict[str, Any]], trend: Dict[str, Any]) -> int:
    colours = [i.get("color") for i in items if isinstance(i, dict) and i.get("color")]
    if not colours:
        return 0
    tags = set(trend.get("tags") or [])
    matched = sum(1 for c in colours if classify_colour(c) & tags)
    return round(100 * matched / len(colours))


INVITATIONS: List[Dict[str, Any]] = [
    {
        "id": "blossom-brunch", "title": "Blossom Brunch", "season": "spring",
        "venue_id": "lane-cafe", "venue_label": "The Lane café",
        "dress_code": "Pastel spring layers", "theme_tags": ["pale", "bright"],
        "host": "Mara",
    },
    {
        "id": "garden-party", "title": "Garden Party", "season": "summer",
        "venue_id": "lane-boutique", "venue_label": "Lane Boutique frontage",
        "dress_code": "Bright garden-party colour", "theme_tags": ["bright", "warm"],
        "host": "Theo",
    },
    {
        "id": "harvest-gallery", "title": "Harvest Gallery Evening", "season": "autumn",
        "venue_id": "neighbour-studio", "venue_label": "Studio 12 · ORVYNE Lane",
        "dress_code": "Dark and considered", "theme_tags": ["dark", "neutral"],
        "host": "Ines",
    },
    {
        "id": "winter-gala", "title": "Winter Gala", "season": "winter", "finale": True,
        "venue_id": "neighbour-studio", "venue_label": "Studio 12 · ORVYNE Lane",
        "dress_code": "Gala dark or jewel — your signature, refined", "theme_tags": ["dark", "bright"],
        "host": "Suki",
    },
]

RIVAL_LOOKS: List[List[Dict[str, Any]]] = [
    [
        {"slot": "dress", "category": "dress", "name": "Rival scarlet dress", "color": "#9e1b32"},
        {"slot": "shoes", "category": "shoes", "name": "Rival heels", "color": "#23202a"},
        {"slot": "earrings", "category": "earrings", "name": "Rival gold drops", "color": "#c9a24a"},
    ],
    [
        {"slot": "top", "category": "top", "name": "Rival ivory blouse", "color": "#f1e6d4"},
        {"slot": "bottom", "category": "bottom", "name": "Rival cream trousers", "color": "#efe6d8"},
        {"slot": "shoes", "category": "shoes", "name": "Rival flats", "color": "#e8dcc8"},
    ],
    [
        {"slot": "top", "category": "top", "name": "Rival camel coat", "color": "#d9b99b"},
        {"slot": "bottom", "category": "bottom", "name": "Rival espresso trousers", "color": "#5a3e2b"},
        {"slot": "shoes", "category": "shoes", "name": "Rival loafers", "color": "#8b5e3c"},
        {"slot": "bag", "category": "bag", "name": "Rival tote", "color": "#7a1f2b"},
    ],
    [
        {"slot": "top", "category": "top", "name": "Rival jade knit", "color": "#33524f"},
        {"slot": "bottom", "category": "bottom", "name": "Rival ink trousers", "color": "#23202a"},
        {"slot": "shoes", "category": "shoes", "name": "Rival boots", "color": "#2a2320"},
    ],
    [
        {"slot": "dress", "category": "dress", "name": "Rival sapphire gown", "color": "#1f3f9e"},
        {"slot": "necklace", "category": "necklace", "name": "Rival pearl strand", "color": "#f1e6d4"},
        {"slot": "shoes", "category": "shoes", "name": "Rival silver heels", "color": "#b9bec7"},
    ],
]


def _rival_for_week(week: int):
    npc_ids = list(PERSONAS.keys())
    npc_id = npc_ids[max(0, week) % len(npc_ids)]
    look = RIVAL_LOOKS[max(0, week) % len(RIVAL_LOOKS)]
    rating = score_outfit(look, "signature")
    return {"npc_id": npc_id, "name": PERSONAS[npc_id]["name"], "look": look, "score": rating}


def _grant_coins(db, user_id, amount, key, description):
    existing = db.query(database.MallTransactions).filter_by(user_id=user_id, idempotency_key=key).first()
    if existing is not None:
        return int(existing.amount or 0)
    row = db.query(database.MallWallets).filter_by(user_id=user_id).first()
    if row is None:
        mall.get_wallet(db, user_id)
        row = db.query(database.MallWallets).filter_by(user_id=user_id).one()
    balance = int(row.credits or 0) + max(0, int(amount))
    row.credits = balance
    row.version = int(row.version or 0) + 1
    db.add(database.MallTransactions(
        user_id=user_id, wallet_id=row.id, type="game_reward", amount=max(0, int(amount)),
        balance_after=balance, currency=row.currency or "ORV", idempotency_key=key,
        description=description, details={"source": "game-events"},
        created_at=datetime.now(timezone.utc),
    ))
    db.flush()
    return max(0, int(amount))


def _grant_xp(db, user_id, xp, key, detail):
    result = progression_service.award_xp(
        db, user_id, pillar="stylist", xp=xp, source_kind="game_event",
        detail=detail, dedupe_key=key,
    )
    return int(result.get("awarded") or 0)


def _reward_multiplier(db, user_id: str) -> float:
    mastery = progression_service.mastery_payload(db, user_id)
    xp = max(0, int(mastery.get("global_xp") or 0))
    rank_index = max(index for index, threshold in enumerate(RANK_THRESHOLDS) if xp >= threshold)
    return 1 + rank_index * 0.2


def _invitation_row(db, user_id, invitation_id):
    return db.query(database.GameInvitation).filter_by(user_id=user_id, invitation_id=invitation_id).first()


class LookBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    items: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    day_index: int = 0
    rhythm_score: int = 50
    week_index: int | None = None
    choice: str = ""


@router.get("/trend", summary="This week's trend")
def get_trend(day_index: int = 0):
    return {"success": True, "trend": trend_for_day(day_index), "season": season_for_day(day_index)}


@router.get("/invitations", summary="Seasonal invitations with RSVP state")
def list_invitations(day_index: int = 0, auth_user_id: str = Depends(get_current_user)):
    db = database.get_db_session()
    try:
        season = season_for_day(day_index)
        out = []
        for definition in INVITATIONS:
            row = _invitation_row(db, auth_user_id, definition["id"])
            out.append({
                **definition,
                "status": row.status if row else "invited",
                "score": (row.score or None) if row else None,
                "window_open": definition["season"] == season,
            })
        return {"success": True, "season": season, "invitations": out}
    finally:
        db.close()


@router.post("/invitations/{invitation_id}/respond", summary="Accept or decline an invitation")
def respond_invitation(invitation_id: str, body: LookBody, auth_user_id: str = Depends(get_current_user)):
    definition = next((i for i in INVITATIONS if i["id"] == invitation_id), None)
    if definition is None:
        raise HTTPException(status_code=404, detail="Invitation not found")
    db = database.get_db_session()
    try:
        row = _invitation_row(db, auth_user_id, invitation_id)
        if row is None:
            row = database.GameInvitation(user_id=auth_user_id, invitation_id=invitation_id, status="invited", score={})
            db.add(row)
            db.flush()
        if row.status != "attended":
            row.status = "accepted"
        db.commit()
        return {"success": True, "invitation_id": invitation_id, "status": row.status}
    finally:
        db.close()


@router.post("/invitations/{invitation_id}/attend", summary="Arrive in your look and get rated")
def attend_invitation(invitation_id: str, body: LookBody, auth_user_id: str = Depends(get_current_user)):
    definition = next((i for i in INVITATIONS if i["id"] == invitation_id), None)
    if definition is None:
        raise HTTPException(status_code=404, detail="Invitation not found")
    _gate_db = database.get_db_session()
    try:
        _gate_day = game_clock.resolve_day(_gate_db, auth_user_id, body.day_index)
    finally:
        _gate_db.close()
    if season_for_day(_gate_day) != definition["season"]:
        raise HTTPException(
            status_code=409,
            detail=f"This invitation belongs to {definition['season'].title()} — it arrives when the season turns.",
        )
    db = database.get_db_session()
    try:
        row = _invitation_row(db, auth_user_id, invitation_id)
        if row is None:
            raise HTTPException(status_code=409, detail="Accept the invitation before attending it")
        rating = score_outfit(body.items, definition["dress_code"], theme_tags=definition["theme_tags"])
        multiplier = _reward_multiplier(db, auth_user_id)
        xp_key = f"game:invitation:{invitation_id}:xp"
        coins_key = f"game:invitation:{invitation_id}:coins"
        stars = int(rating["stars"])
        xp_awarded = _grant_xp(db, auth_user_id, round((15 + stars * 5) * multiplier), xp_key,
                               {"invitation_id": invitation_id, "stars": stars})
        coins = _grant_coins(db, auth_user_id, round((20 + stars * 20) * multiplier), coins_key,
                             f"Invitation reward · {invitation_id}")
        unlock = None
        if definition.get("finale"):
            unlock_key = "title:winter-gala-guest"
            existing = db.query(database.GameUnlock).filter_by(user_id=auth_user_id, unlock_key=unlock_key).first()
            if existing is None:
                db.add(database.GameUnlock(
                    user_id=auth_user_id, unlock_key=unlock_key, unlock_kind="title",
                    label="Winter Gala Guest", source=f"invitation:{invitation_id}",
                ))
                db.flush()
                inventory_service.record_reward_unlock(
                    db, auth_user_id, unlock_key, unlock_kind="title",
                    label="Winter Gala Guest",
                    details={"source": f"invitation:{invitation_id}"},
                )
            unlock = unlock_key
        if row.status != "attended":
            row.status = "attended"
            row.score = rating
        db.commit()
        return {
            "success": True,
            "rating": rating,
            "rewards": {"coins": coins, "xp": xp_awarded, "unlock": unlock},
            "replayed": xp_awarded == 0,
        }
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.post("/runway/submit", summary="Runway walk: look + rhythm, once per day")
def runway_submit(body: LookBody, auth_user_id: str = Depends(get_current_user)):
    db = database.get_db_session()
    try:
        rhythm = max(0, min(100, int(body.rhythm_score or 0)))
        look_rating = score_outfit(body.items, "runway signature")
        total = round(look_rating["total"] * 0.6 + rhythm * 0.4)
        stars = 3 if total >= 78 else 2 if total >= 55 else 1
        multiplier = _reward_multiplier(db, auth_user_id)
        day = game_clock.resolve_day(db, auth_user_id, body.day_index)
        xp_awarded = _grant_xp(db, auth_user_id, round((10 + stars * 5) * multiplier), f"game:runway-day{day}:xp",
                               {"day_index": day, "total": total, "rhythm": rhythm})
        coins = _grant_coins(db, auth_user_id, round((20 + stars * 20) * multiplier), f"game:runway-day{day}:coins",
                             f"Runway reward · day {day}")
        db.commit()
        return {
            "success": True,
            "rating": {**look_rating, "total": total, "stars": stars, "rhythm": rhythm},
            "rewards": {"coins": coins, "xp": xp_awarded},
            "replayed": xp_awarded == 0,
        }
    finally:
        db.close()


@router.post("/battles/submit", summary="Submit this week's battle look")
def battle_submit(body: LookBody, auth_user_id: str = Depends(get_current_user)):
    db = database.get_db_session()
    try:
        week = max(0, int(body.week_index if body.week_index is not None else game_clock.resolve_day(db, auth_user_id, body.day_index) // 7))
        existing = (
            db.query(database.GameBattleEntry)
            .filter_by(user_id=auth_user_id, week_index=week)
            .first()
        )
        if existing is not None:
            return {"success": True, "replayed": True, "entry": {"look": existing.look, "score": existing.score}}
        rating = score_outfit(body.items, "signature")
        multiplier = _reward_multiplier(db, auth_user_id)
        row = database.GameBattleEntry(
            user_id=auth_user_id, week_index=week,
            look={"items": body.items}, score=rating,
        )
        db.add(row)
        xp_awarded = _grant_xp(db, auth_user_id, round(5 * multiplier), f"game:battle-week{week}:xp",
                               {"week_index": week, "total": rating["total"]})
        db.commit()
        return {"success": True, "replayed": False, "xp_awarded": xp_awarded,
                "entry": {"look": {"items": body.items}, "score": rating}}
    finally:
        db.close()


@router.get("/battles/current", summary="Current battle: your look vs the rival")
def battle_current(week_index: int = 0, auth_user_id: str = Depends(get_current_user)):
    week = max(0, int(week_index))
    db = database.get_db_session()
    try:
        entry = db.query(database.GameBattleEntry).filter_by(user_id=auth_user_id, week_index=week).first()
        vote = db.query(database.GameBattleVote).filter_by(user_id=auth_user_id, week_index=week).first()
        rival = _rival_for_week(week)
        your_score = int((entry.score or {}).get("total") or 0) if entry else None
        rival_score = int(rival["score"]["total"])
        winner = None
        if entry is not None and vote is not None:
            your_total = int(your_score or 0) + (3 if vote.choice == "you" else 0)
            rival_total = rival_score + (3 if vote.choice == "rival" else 0)
            winner = "you" if your_total >= rival_total else "rival"
        return {
            "success": True,
            "week_index": week,
            "theme": trend_for_week(week)["label"],
            "you": {"look": entry.look if entry else None, "score": entry.score if entry else None},
            "rival": rival,
            "your_vote": vote.choice if vote else None,
            "winner": winner,
        }
    finally:
        db.close()


@router.post("/battles/vote", summary="Vote once in this week's battle (friendly, no wagering)")
def battle_vote(body: LookBody, auth_user_id: str = Depends(get_current_user)):
    choice = str(body.choice or "").strip().lower()
    if choice not in ("you", "rival"):
        raise HTTPException(status_code=422, detail="Vote for 'you' or 'rival'.")
    db = database.get_db_session()
    try:
        week = max(0, int(body.week_index if body.week_index is not None else game_clock.resolve_day(db, auth_user_id, body.day_index) // 7))
        existing = db.query(database.GameBattleVote).filter_by(user_id=auth_user_id, week_index=week).first()
        if existing is not None:
            return {"success": True, "replayed": True, "your_vote": existing.choice}
        db.add(database.GameBattleVote(user_id=auth_user_id, week_index=week, choice=choice))
        db.commit()
        return {"success": True, "replayed": False, "your_vote": choice}
    finally:
        db.close()


# ── Pack 10: mini-games, side quests, travel packing, secrets ─────────────

MINIGAME_KEYS = ("colour-match", "fabric-touch", "tailoring", "sparkle", "latte", "daily-muse",
                  "cooking-challenge", "fashion-styling", "jewellery-design", "gardening",
                  "photography-contest", "dance-competition", "interior-design",
                  "jewel-crafting", "perfume-blend", "poetry-recital", "guitar-play")
TRAVEL_CLIMATES = ("sunny", "rainy", "snowy")
_CLIMATE_NEEDS = {
    "sunny": {"dress", "top", "shoes", "bag"},
    "rainy": {"outer", "shoes", "bag"},
    "snowy": {"outer", "top", "shoes"},
}

QUEST_TEMPLATES: List[Dict[str, Any]] = [
    {"kind": "errand", "title": "Café window parcels", "venue_id": "lane-cafe", "venue_label": "The Lane café",
     "theme_tags": ["warm"], "prompt": "Mara needs warm-toned parcels delivered looking sharp."},
    {"kind": "gift-look", "title": "A look for Theo", "venue_id": "lane-boutique", "venue_label": "Lane Boutique frontage",
     "theme_tags": ["bright"], "prompt": "Theo's market stall opens today — bright is the brief."},
    {"kind": "portrait", "title": "Suki's spare model", "venue_id": "neighbour-studio", "venue_label": "Studio 12 · ORVYNE Lane",
     "theme_tags": ["neutral", "dark"], "prompt": "Suki needs a monochrome stand-in for a lighting test."},
    {"kind": "mirror-fix", "title": "Mirror rescue", "venue_id": "home-mirror", "venue_label": "Your dressing mirror",
     "theme_tags": ["pale", "neutral"], "prompt": "A neighbour's look needs a pale, calm rescue at your mirror."},
    # Priority 6: destination quests — venue ids are the Studio catalogue's
    # 24 destinations (worldDestinations.ts), so daily errands now send the
    # player's style out across the whole ORVYNE world, gifted by the
    # Priority 5 cast who work those counters and stalls.
    {"kind": "destination", "title": "Boutique brave, avenue polish", "venue_id": "luxury-shopping-avenue",
     "venue_label": "Luxury Shopping Avenue", "giver_id": "petra",
     "theme_tags": ["bright", "dark"], "prompt": "Petra is dressing the avenue window from the Lane Boutique rail. Brave silhouette, avenue polish."},
    {"kind": "destination", "title": "A clasp worth keeping", "venue_id": "jewellery-district",
     "venue_label": "Jewellery District", "giver_id": "bea",
     "theme_tags": ["neutral", "warm"], "prompt": "Bea is testing a practice clasp at the district bench. Arrive with one perfect small accent."},
    {"kind": "destination", "title": "Market morning, museum calm", "venue_id": "orvyne-museum",
     "venue_label": "ORVYNE Museum", "giver_id": "omar",
     "theme_tags": ["bright", "neutral"], "prompt": "Omar's market honey funds the museum's new vitrine. Bright arrival, calm finish."},
    {"kind": "destination", "title": "Garden light at the botanicals", "venue_id": "botanical-gardens",
     "venue_label": "Botanical Gardens", "giver_id": "rhea",
     "theme_tags": ["warm", "bright"], "prompt": "Rhea teaches colour theory where Theo's planters learned it. Warm colour, garden light."},
    {"kind": "destination", "title": "Furniture market at dusk", "venue_id": "furniture-market",
     "venue_label": "Furniture Market", "giver_id": "otto",
     "theme_tags": ["warm", "dark"], "prompt": "Otto walks the furniture market on his evening round. Deep warm tones after lantern light."},
    {"kind": "destination", "title": "Wellness reset, gallery ready", "venue_id": "wellness-centre",
     "venue_label": "Wellness Centre", "giver_id": "rhea",
     "theme_tags": ["pale", "neutral"], "prompt": "Rhea books the wellness centre before gallery evenings. Pale, calm, considered."},
    # New activity quests - Phase 3
    {"kind": "activity", "title": "Café order challenge", "venue_id": "lane-cafe", "venue_label": "The Lane café",
     "theme_tags": ["warm"], "prompt": "Mara is testing a new seasonal drink. Prepare and serve it correctly.", "giver_id": "mara"},
    {"kind": "activity", "title": "Fashion styling challenge", "venue_id": "lane-boutique", "venue_label": "Lane Boutique frontage",
     "theme_tags": ["bright", "dark"], "prompt": "Petra needs an outfit styled for the season's bold theme.", "giver_id": "petra"},
    {"kind": "activity", "title": "Jewellery design challenge", "venue_id": "jewellery-district", "venue_label": "Jewellery District",
     "theme_tags": ["neutral", "warm"], "prompt": "Bea is launching a new clasp design. Submit your sketch.", "giver_id": "bea"},
    {"kind": "activity", "title": "Gardening challenge", "venue_id": "botanical-gardens", "venue_label": "Botanical Gardens",
     "theme_tags": ["warm", "bright"], "prompt": "Jun needs help arranging the spring flower beds.", "giver_id": "jun"},
    {"kind": "activity", "title": "Photography contest", "venue_id": "orvyne-beach", "venue_label": "ORVYNE Beach",
     "theme_tags": ["pale", "bright"], "prompt": "Ines is hosting a sunset photography contest.", "giver_id": "ines"},
    {"kind": "activity", "title": "Dance competition", "venue_id": "entertainment-complex", "venue_label": "Entertainment Complex",
     "theme_tags": ["bright", "dark"], "prompt": "Suki is holding a dance-off. Show your best moves.", "giver_id": "suki"},
    {"kind": "activity", "title": "Interior design challenge", "venue_id": "home-mirror", "venue_label": "Your home",
     "theme_tags": ["warm", "neutral"], "prompt": "Design a room layout using BATISSE furniture.", "giver_id": "luna"},
]


def _commissions_for_day(user_id: str, day_index: int) -> List[Dict[str, Any]]:
    day = max(0, int(day_index))
    seed = sum((index + 1) * ord(char) for index, char in enumerate(f"{user_id}:{day}"))
    start = seed % len(QUEST_TEMPLATES)
    return [
        {
            **QUEST_TEMPLATES[(start + index * 3) % len(QUEST_TEMPLATES)],
            "commission_id": f"commission-day{day}-offer{(start + index * 3) % len(QUEST_TEMPLATES)}",
            "day_index": day,
        }
        for index in range(3)
    ]


def _quest_for_day(user_id: str, day_index: int) -> Dict[str, Any]:
    day = max(0, int(day_index))
    # Bonus story chain: on an NPC's birthday the errand becomes theirs.
    for npc_id, persona in PERSONAS.items():
        if day % 28 == persona.get("birthday_day"):
            return {
                "kind": "birthday",
                "title": f"{persona['name']}'s birthday",
                "venue_id": "lane-cafe",
                "venue_label": "The Lane café",
                "theme_tags": ["bright", "warm"],
                "prompt": f"It's {persona['name']}'s birthday — arrive looking like a celebration and let them know you remembered.",
                "giver_id": npc_id,
                "quest_id": f"quest-day{day}-birthday-{npc_id}",
                "day_index": day,
            }
    seed = sum((i + 1) * ord(c) for i, c in enumerate(f"{user_id}:{day}"))
    template = QUEST_TEMPLATES[seed % len(QUEST_TEMPLATES)]
    return {**template, "quest_id": f"quest-day{day}-{template['kind']}", "day_index": day}


class Pack10Body(BaseModel):
    model_config = ConfigDict(extra="ignore")

    items: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    day_index: int = 0
    game: str = ""
    score: int = 0
    climate: str = ""


class CommissionCompleteBody(Pack10Body):
    commission_id: str = Field(default="", min_length=1, max_length=120)


@router.post("/commissions/roll", summary="Today's three generated style commissions")
def commission_roll(body: Pack10Body, auth_user_id: str = Depends(get_current_user)):
    db = database.get_db_session()
    try:
        day = game_clock.resolve_day(db, auth_user_id, body.day_index)
        commissions = _commissions_for_day(auth_user_id, day)
        paid_keys = {
            row.dedupe_key
            for row in db.query(database.ProgressionEvent)
            .filter_by(user_id=auth_user_id)
            .filter(database.ProgressionEvent.dedupe_key.in_([
                f"game:{commission['commission_id']}:xp" for commission in commissions
            ]))
            .all()
        }
        for commission in commissions:
            commission["completed"] = f"game:{commission['commission_id']}:xp" in paid_keys
        return {"success": True, "day_index": day, "commissions": commissions}
    finally:
        db.close()


@router.post("/commissions/complete", summary="Submit a look for a generated commission")
def commission_complete(body: CommissionCompleteBody, auth_user_id: str = Depends(get_current_user)):
    db = database.get_db_session()
    try:
        day = game_clock.resolve_day(db, auth_user_id, body.day_index)
        commission = next(
            (row for row in _commissions_for_day(auth_user_id, day)
             if row["commission_id"] == body.commission_id),
            None,
        )
        if commission is None:
            raise HTTPException(status_code=409, detail="That commission is not on today's board.")

        rating = score_outfit(body.items, commission["title"], theme_tags=commission["theme_tags"])
        multiplier = _reward_multiplier(db, auth_user_id)
        stars = int(rating["stars"])
        base_coins = 20 + stars * 15
        base_xp = 10 + stars * 5
        coins = round(base_coins * multiplier)
        xp = round(base_xp * multiplier)
        xp_awarded = _grant_xp(
            db, auth_user_id, xp, f"game:{commission['commission_id']}:xp",
            {"commission_id": commission["commission_id"], "stars": stars, "total": rating["total"]},
        )
        coins_awarded = _grant_coins(
            db, auth_user_id, coins, f"game:{commission['commission_id']}:coins",
            f"Daily commission · {commission['title']}",
        )
        replayed = xp_awarded == 0
        db.commit()
        return {
            "success": True,
            "commission": {**commission, "completed": True},
            "rating": rating,
            "replayed": replayed,
            "rewards": {
                "coins": 0 if replayed else coins_awarded,
                "xp": 0 if replayed else xp_awarded,
                "multiplier": multiplier,
            },
        }
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


@router.post("/minigame", summary="Mini-game score (once per game per day)")
def minigame_submit(body: Pack10Body, auth_user_id: str = Depends(get_current_user)):
    game = str(body.game or "").strip().lower()
    if game not in MINIGAME_KEYS:
        raise HTTPException(status_code=422, detail=f"Unknown mini-game. Play one of: {', '.join(MINIGAME_KEYS)}.")
    score = max(0, min(100, int(body.score or 0)))
    if score < 60:
        return {"success": True, "scored": False, "reason": "A score of 60+ earns the day's mini-game bonus — every try still counts as practice."}
    db = database.get_db_session()
    try:
        day = game_clock.resolve_day(db, auth_user_id, body.day_index)
        xp_awarded = _grant_xp(db, auth_user_id, 8, f"game:minigame-{game}-day{day}:xp",
                               {"game": game, "score": score, "day_index": day})
        db.commit()
        return {"success": True, "scored": True, "xp_awarded": xp_awarded, "replayed": xp_awarded == 0}
    finally:
        db.close()


@router.post("/minigame/cooking-challenge", summary="Cooking café order challenge mini-game")
def minigame_cooking_challenge(body: Pack10Body, auth_user_id: str = Depends(get_current_user)):
    game = "cooking-challenge"
    score = max(0, min(100, int(body.score or 0)))
    if score < 60:
        return {"success": True, "scored": False, "reason": "A score of 60+ earns the day's mini-game bonus — every try still counts as practice."}
    db = database.get_db_session()
    try:
        day = game_clock.resolve_day(db, auth_user_id, body.day_index)
        xp_awarded = _grant_xp(db, auth_user_id, 10, f"game:minigame-{game}-day{day}:xp",
                               {"game": game, "score": score, "day_index": day})
        coins = _grant_coins(db, auth_user_id, round(15 + score * 5), f"game:minigame-{game}-day{day}:coins",
                             f"Cooking challenge reward · day {day}")
        db.commit()
        return {"success": True, "scored": True, "xp_awarded": xp_awarded, "replayed": xp_awarded == 0,
                "rewards": {"coins": coins, "xp": xp_awarded}}
    finally:
        db.close()


@router.post("/minigame/fashion-styling", summary="Fashion styling challenge mini-game")
def minigame_fashion_styling(body: Pack10Body, auth_user_id: str = Depends(get_current_user)):
    game = "fashion-styling"
    score = max(0, min(100, int(body.score or 0)))
    if score < 60:
        return {"success": True, "scored": False, "reason": "A score of 60+ earns the day's mini-game bonus — every try still counts as practice."}
    db = database.get_db_session()
    try:
        day = game_clock.resolve_day(db, auth_user_id, body.day_index)
        xp_awarded = _grant_xp(db, auth_user_id, 10, f"game:minigame-{game}-day{day}:xp",
                               {"game": game, "score": score, "day_index": day})
        coins = _grant_coins(db, auth_user_id, round(15 + score * 5), f"game:minigame-{game}-day{day}:coins",
                             f"Fashion styling reward · day {day}")
        db.commit()
        return {"success": True, "scored": True, "xp_awarded": xp_awarded, "replayed": xp_awarded == 0,
                "rewards": {"coins": coins, "xp": xp_awarded}}
    finally:
        db.close()


@router.post("/minigame/jewellery-design", summary="Jewellery design challenge mini-game")
def minigame_jewellery_design(body: Pack10Body, auth_user_id: str = Depends(get_current_user)):
    game = "jewellery-design"
    score = max(0, min(100, int(body.score or 0)))
    if score < 60:
        return {"success": True, "scored": False, "reason": "A score of 60+ earns the day's mini-game bonus — every try still counts as practice."}
    db = database.get_db_session()
    try:
        day = game_clock.resolve_day(db, auth_user_id, body.day_index)
        xp_awarded = _grant_xp(db, auth_user_id, 10, f"game:minigame-{game}-day{day}:xp",
                               {"game": game, "score": score, "day_index": day})
        coins = _grant_coins(db, auth_user_id, round(15 + score * 5), f"game:minigame-{game}-day{day}:coins",
                             f"Jewellery design reward · day {day}")
        db.commit()
        return {"success": True, "scored": True, "xp_awarded": xp_awarded, "replayed": xp_awarded == 0,
                "rewards": {"coins": coins, "xp": xp_awarded}}
    finally:
        db.close()


@router.post("/minigame/gardening", summary="Gardening and flower arranging mini-game")
def minigame_gardening(body: Pack10Body, auth_user_id: str = Depends(get_current_user)):
    game = "gardening"
    score = max(0, min(100, int(body.score or 0)))
    if score < 60:
        return {"success": True, "scored": False, "reason": "A score of 60+ earns the day's mini-game bonus — every try still counts as practice."}
    db = database.get_db_session()
    try:
        day = game_clock.resolve_day(db, auth_user_id, body.day_index)
        xp_awarded = _grant_xp(db, auth_user_id, 8, f"game:minigame-{game}-day{day}:xp",
                               {"game": game, "score": score, "day_index": day})
        coins = _grant_coins(db, auth_user_id, round(10 + score * 3), f"game:minigame-{game}-day{day}:coins",
                             f"Gardening reward · day {day}")
        db.commit()
        return {"success": True, "scored": True, "xp_awarded": xp_awarded, "replayed": xp_awarded == 0,
                "rewards": {"coins": coins, "xp": xp_awarded}}
    finally:
        db.close()


@router.post("/minigame/photography-contest", summary="Photography contest mini-game")
def minigame_photography_contest(body: Pack10Body, auth_user_id: str = Depends(get_current_user)):
    game = "photography-contest"
    score = max(0, min(100, int(body.score or 0)))
    if score < 60:
        return {"success": True, "scored": False, "reason": "A score of 60+ earns the day's mini-game bonus — every try still counts as practice."}
    db = database.get_db_session()
    try:
        day = game_clock.resolve_day(db, auth_user_id, body.day_index)
        xp_awarded = _grant_xp(db, auth_user_id, 12, f"game:minigame-{game}-day{day}:xp",
                               {"game": game, "score": score, "day_index": day})
        coins = _grant_coins(db, auth_user_id, round(20 + score * 10), f"game:minigame-{game}-day{day}:coins",
                             f"Photography contest reward · day {day}")
        db.commit()
        return {"success": True, "scored": True, "xp_awarded": xp_awarded, "replayed": xp_awarded == 0,
                "rewards": {"coins": coins, "xp": xp_awarded}}
    finally:
        db.close()


@router.post("/minigame/dance-competition", summary="Dance competition mini-game")
def minigame_dance_competition(body: Pack10Body, auth_user_id: str = Depends(get_current_user)):
    game = "dance-competition"
    score = max(0, min(100, int(body.score or 0)))
    if score < 60:
        return {"success": True, "scored": False, "reason": "A score of 60+ earns the day's mini-game bonus — every try still counts as practice."}
    db = database.get_db_session()
    try:
        day = game_clock.resolve_day(db, auth_user_id, body.day_index)
        xp_awarded = _grant_xp(db, auth_user_id, 10, f"game:minigame-{game}-day{day}:xp",
                               {"game": game, "score": score, "day_index": day})
        coins = _grant_coins(db, auth_user_id, round(15 + score * 5), f"game:minigame-{game}-day{day}:coins",
                             f"Dance competition reward · day {day}")
        db.commit()
        return {"success": True, "scored": True, "xp_awarded": xp_awarded, "replayed": xp_awarded == 0,
                "rewards": {"coins": coins, "xp": xp_awarded}}
    finally:
        db.close()


@router.post("/minigame/interior-design", summary="Interior design challenge mini-game")
def minigame_interior_design(body: Pack10Body, auth_user_id: str = Depends(get_current_user)):
    game = "interior-design"
    score = max(0, min(100, int(body.score or 0)))
    if score < 60:
        return {"success": True, "scored": False, "reason": "A score of 60+ earns the day's mini-game bonus — every try still counts as practice."}
    db = database.get_db_session()
    try:
        day = game_clock.resolve_day(db, auth_user_id, body.day_index)
        xp_awarded = _grant_xp(db, auth_user_id, 10, f"game:minigame-{game}-day{day}:xp",
                               {"game": game, "score": score, "day_index": day})
        coins = _grant_coins(db, auth_user_id, round(15 + score * 5), f"game:minigame-{game}-day{day}:coins",
                             f"Interior design reward · day {day}")
        db.commit()
        return {"success": True, "scored": True, "xp_awarded": xp_awarded, "replayed": xp_awarded == 0,
                "rewards": {"coins": coins, "xp": xp_awarded}}
    finally:
        db.close()


@router.post("/minigame/jewel-crafting", summary="Jewellery crafting mini-game")
def minigame_jewel_crafting(body: Pack10Body, auth_user_id: str = Depends(get_current_user)):
    game = "jewel-crafting"
    score = max(0, min(100, int(body.score or 0)))
    if score < 60:
        return {"success": True, "scored": False, "reason": "A score of 60+ earns the day's mini-game bonus."}
    db = database.get_db_session()
    try:
        day = game_clock.resolve_day(db, auth_user_id, body.day_index)
        xp_awarded = _grant_xp(db, auth_user_id, 12, f"game:minigame-{game}-day{day}:xp",
                               {"game": game, "score": score, "day_index": day})
        coins = _grant_coins(db, auth_user_id, round(20 + score * 8), f"game:minigame-{game}-day{day}:coins",
                             f"Jewellery crafting reward · day {day}")
        db.commit()
        return {"success": True, "scored": True, "xp_awarded": xp_awarded, "replayed": xp_awarded == 0,
                "rewards": {"coins": coins, "xp": xp_awarded}}
    finally:
        db.close()


@router.post("/minigame/perfume-blend", summary="Perfume blending mini-game")
def minigame_perfume_blend(body: Pack10Body, auth_user_id: str = Depends(get_current_user)):
    game = "perfume-blend"
    score = max(0, min(100, int(body.score or 0)))
    if score < 60:
        return {"success": True, "scored": False, "reason": "A score of 60+ earns the day's mini-game bonus."}
    db = database.get_db_session()
    try:
        day = game_clock.resolve_day(db, auth_user_id, body.day_index)
        xp_awarded = _grant_xp(db, auth_user_id, 8, f"game:minigame-{game}-day{day}:xp",
                               {"game": game, "score": score, "day_index": day})
        coins = _grant_coins(db, auth_user_id, round(15 + score * 4), f"game:minigame-{game}-day{day}:coins",
                             f"Perfume blending reward · day {day}")
        db.commit()
        return {"success": True, "scored": True, "xp_awarded": xp_awarded, "replayed": xp_awarded == 0,
                "rewards": {"coins": coins, "xp": xp_awarded}}
    finally:
        db.close()


@router.post("/minigame/poetry-recital", summary="Poetry recital mini-game")
def minigame_poetry_recital(body: Pack10Body, auth_user_id: str = Depends(get_current_user)):
    game = "poetry-recital"
    score = max(0, min(100, int(body.score or 0)))
    if score < 60:
        return {"success": True, "scored": False, "reason": "A score of 60+ earns the day's mini-game bonus."}
    db = database.get_db_session()
    try:
        day = game_clock.resolve_day(db, auth_user_id, body.day_index)
        xp_awarded = _grant_xp(db, auth_user_id, 6, f"game:minigame-{game}-day{day}:xp",
                               {"game": game, "score": score, "day_index": day})
        coins = _grant_coins(db, auth_user_id, round(10 + score * 3), f"game:minigame-{game}-day{day}:coins",
                             f"Poetry recital reward · day {day}")
        db.commit()
        return {"success": True, "scored": True, "xp_awarded": xp_awarded, "replayed": xp_awarded == 0,
                "rewards": {"coins": coins, "xp": xp_awarded}}
    finally:
        db.close()


@router.post("/minigame/guitar-play", summary="Guitar play mini-game")
def minigame_guitar_play(body: Pack10Body, auth_user_id: str = Depends(get_current_user)):
    game = "guitar-play"
    score = max(0, min(100, int(body.score or 0)))
    if score < 60:
        return {"success": True, "scored": False, "reason": "A score of 60+ earns the day's mini-game bonus."}
    db = database.get_db_session()
    try:
        day = game_clock.resolve_day(db, auth_user_id, body.day_index)
        xp_awarded = _grant_xp(db, auth_user_id, 10, f"game:minigame-{game}-day{day}:xp",
                               {"game": game, "score": score, "day_index": day})
        coins = _grant_coins(db, auth_user_id, round(15 + score * 5), f"game:minigame-{game}-day{day}:coins",
                             f"Guitar play reward · day {day}")
        db.commit()
        return {"success": True, "scored": True, "xp_awarded": xp_awarded, "replayed": xp_awarded == 0,
                "rewards": {"coins": coins, "xp": xp_awarded}}
    finally:
        db.close()


@router.post("/quests/roll", summary="Today's procedural side quest (deterministic)")
def quest_roll(body: Pack10Body, auth_user_id: str = Depends(get_current_user)):
    db = database.get_db_session()
    try:
        day = game_clock.resolve_day(db, auth_user_id, body.day_index)
    finally:
        db.close()
    return {"success": True, "quest": _quest_for_day(auth_user_id, day)}


@router.post("/quests/complete", summary="Complete today's side quest in a fitting look")
def quest_complete(body: Pack10Body, auth_user_id: str = Depends(get_current_user)):
    db = database.get_db_session()
    try:
        day = game_clock.resolve_day(db, auth_user_id, body.day_index)
        quest = _quest_for_day(auth_user_id, day)
        rating = score_outfit(body.items, quest["title"], theme_tags=quest["theme_tags"])
        multiplier = _reward_multiplier(db, auth_user_id)
        xp_awarded = _grant_xp(db, auth_user_id, round(12 * multiplier), f"game:quest-day{day}:xp",
                               {"quest_id": quest["quest_id"], "total": rating["total"]})
        coins = _grant_coins(db, auth_user_id, round((15 + int(rating["stars"]) * 10) * multiplier), f"game:quest-day{day}:coins",
                             f"Side quest · day {day}")
        # Birthday friendship is part of the reward: only the first completion
        # of the day grants it (a replay must not farm +3 points per call).
        if quest.get("kind") == "birthday" and quest.get("giver_id") and xp_awarded > 0:
            rel = (
                db.query(database.NpcFriendship)
                .filter_by(user_id=auth_user_id, npc_id=quest["giver_id"])
                .first()
            )
            if rel is None:
                rel = database.NpcFriendship(
                    user_id=auth_user_id, npc_id=quest["giver_id"], points=0, talks=0, topics=[], seen_looks=[],
                )
                db.add(rel)
            rel.points = int(rel.points or 0) + 3
        db.commit()
        return {"success": True, "quest": quest, "rating": rating,
                "rewards": {"coins": coins if xp_awarded else 0, "xp": xp_awarded,
                            "multiplier": multiplier}, "replayed": xp_awarded == 0}
    finally:
        db.close()


@router.post("/travel/pack", summary="Pack a suitcase for a climate (practicality + style)")
def travel_pack(body: Pack10Body, auth_user_id: str = Depends(get_current_user)):
    climate = str(body.climate or "").strip().lower()
    if climate not in TRAVEL_CLIMATES:
        raise HTTPException(status_code=422, detail=f"Choose a climate: {', '.join(TRAVEL_CLIMATES)}.")
    categories = {str(i.get("category") or i.get("slot") or "").strip().lower() for i in body.items if isinstance(i, dict)}
    needed = _CLIMATE_NEEDS[climate]
    practicality = round(100 * len(categories & needed) / max(1, len(needed)))
    style = score_outfit(body.items, "travel signature")
    total = round(practicality * 0.55 + int(style["total"]) * 0.45)
    db = database.get_db_session()
    try:
        day = game_clock.resolve_day(db, auth_user_id, body.day_index)
        xp_awarded = 0
        coins = 0
        if total >= 50:
            xp_awarded = _grant_xp(db, auth_user_id, 12, f"game:travel-day{day}:xp",
                                   {"climate": climate, "total": total})
            coins = _grant_coins(db, auth_user_id, 20, f"game:travel-day{day}:coins",
                                 f"Travel packing · day {day}")
        db.commit()
        return {
            "success": True,
            "climate": climate,
            "practicality": practicality,
            "style_total": int(style["total"]),
            "total": total,
            "rewards": {"coins": coins, "xp": xp_awarded},
            "replayed": xp_awarded == 0 and total >= 50,
        }
    finally:
        db.close()


@router.post("/secrets/garden/claim", summary="Claim the hidden garden-nook secret (once ever)")
def claim_garden_secret(body: Pack10Body, auth_user_id: str = Depends(get_current_user)):
    db = database.get_db_session()
    try:
        xp_awarded = _grant_xp(db, auth_user_id, 25, "game:secret-garden:xp", {"secret": "garden-nook"})
        unlock_key = "cosmetic:garden-scarf"
        existing = db.query(database.GameUnlock).filter_by(user_id=auth_user_id, unlock_key=unlock_key).first()
        if existing is None:
            db.add(database.GameUnlock(
                user_id=auth_user_id, unlock_key=unlock_key, unlock_kind="cosmetic",
                label="Garden scarf", source="secret:garden-nook",
            ))
            db.flush()
            inventory_service.record_reward_unlock(
                db, auth_user_id, unlock_key, unlock_kind="cosmetic",
                label="Garden scarf", details={"source": "secret:garden-nook"},
            )
        db.commit()
        return {"success": True, "xp_awarded": xp_awarded, "unlock": unlock_key,
                "replayed": xp_awarded == 0 and existing is not None}
    finally:
        db.close()


@router.post("/secrets/rooftop/claim", summary="Claim the secret rooftop chest (once ever)")
def claim_rooftop_secret(body: Pack10Body, auth_user_id: str = Depends(get_current_user)):
    """R2 B1: the crate-and-ledge climb to Theo's lookout on the house roof.
    Separate reward key from the garden secret; replays pay nothing extra."""
    db = database.get_db_session()
    try:
        xp_awarded = _grant_xp(db, auth_user_id, 40, "game:secret-rooftop:xp", {"secret": "rooftop"})
        unlock_key = "cosmetic:rooftop-shawl"
        existing = db.query(database.GameUnlock).filter_by(user_id=auth_user_id, unlock_key=unlock_key).first()
        if existing is None:
            db.add(database.GameUnlock(
                user_id=auth_user_id, unlock_key=unlock_key, unlock_kind="cosmetic",
                label="Rooftop shawl", source="secret:rooftop",
            ))
            db.flush()
            inventory_service.record_reward_unlock(
                db, auth_user_id, unlock_key, unlock_kind="cosmetic",
                label="Rooftop shawl", details={"source": "secret:rooftop"},
            )
        db.commit()
        return {"success": True, "xp_awarded": xp_awarded, "unlock": unlock_key,
                "replayed": xp_awarded == 0 and existing is not None}
    finally:
        db.close()
