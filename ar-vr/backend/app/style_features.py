"""ORVYNE style-life features (Passport, Colour Season, Forecast, Thrift
Market, Magazine, Dance Floor, Costume Challenges, Photo-to-Style Match).

These eight loops all read/write the same coordination DB as the game slice
(`game.py`): wallet ledger (`mall`), mastery XP (`progression_service`),
mission scores (`GameMissionProgress`) and the worn outfit
(`AvatarEquippedItems`). Everything is deterministic and body-neutral:
scoring reads garment colours/categories only, never a body. Rewards are
granted with stable dedupe keys so replays never double-pay.

The Lane clock mirror at the top (`day_hash`/`weather_for_day`) intentionally
matches `frontend/src/game/world/laneClock.ts` so the forecast the player
sees in the drawer is the sky they are walking under.
"""

from __future__ import annotations

import hashlib
import html
import io
import math
import random
import re
import uuid
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError

from . import database, image_inputs, mall, progression_service
from .auth import get_current_user
from .game_scoring import classify_colour, colour_key, item_key, look_signature

router = APIRouter(prefix="/api/style", tags=["style-features"])

# Reputation ranks mirror game.py (imported lazily inside helpers avoided:
# keep one local copy in sync with RANK_THRESHOLDS there).
RANK_THRESHOLDS: tuple[tuple[int, str], ...] = (
    (0, "Newcomer"),
    (300, "Regular"),
    (900, "Tastemaker"),
    (1800, "Muse"),
    (3000, "Icon"),
)


def _rank_for_xp(xp: int) -> tuple[str, int]:
    idx = 0
    for index, (threshold, _label) in enumerate(RANK_THRESHOLDS):
        if xp >= threshold:
            idx = index
    return RANK_THRESHOLDS[idx][1], idx


# --------------------------------------------------------------------------
# Lane clock mirror (frontend/src/game/world/laneClock.ts)
# --------------------------------------------------------------------------

def day_hash(day_index: int) -> float:
    mask = 0xFFFFFFFF
    x = ((int(day_index) + 1) * 2654435761) & mask
    x = (x ^ (x >> 15)) & mask
    x = (x * 2246822519) & mask
    x = (x ^ (x >> 13)) & mask
    return x / 4294967296


def weather_for_day(day_index: int) -> str:
    roll = day_hash(day_index)
    if roll < 0.6:
        return "clear"
    if roll < 0.85:
        return "cloudy"
    return "rain"


SEASON_ORDER = ["spring", "summer", "autumn", "winter"]
SEASON_LABELS = {"spring": "Spring", "summer": "Summer", "autumn": "Autumn", "winter": "Winter"}


def season_for_day(day_index: int) -> str:
    return SEASON_ORDER[(max(0, int(day_index)) // 30) % 4]


# --------------------------------------------------------------------------
# Shared helpers
# --------------------------------------------------------------------------

def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return slug[:40] or "item"


def _profile(db: Any, user_id: str) -> database.StyleProfiles:
    row = db.query(database.StyleProfiles).filter_by(user_id=user_id).first()
    if row is None:
        row = database.StyleProfiles(user_id=user_id)
        db.add(row)
        db.flush()
    return row


def _grant_coins_once(db: Any, user_id: str, amount: int, key: str, description: str) -> int:
    """Idempotent coin grant on the mall ledger (mirrors game._grant_coins)."""
    amount = max(0, int(amount))
    if amount <= 0:
        return 0
    existing = (
        db.query(database.MallTransactions)
        .filter_by(user_id=user_id, idempotency_key=key)
        .first()
    )
    if existing is not None:
        return 0
    row = db.query(database.MallWallets).filter_by(user_id=user_id).first()
    if row is None:
        mall.get_wallet(db, user_id)
        row = db.query(database.MallWallets).filter_by(user_id=user_id).one()
    balance = int(row.credits or 0) + amount
    row.credits = balance
    row.version = int(row.version or 0) + 1
    db.add(database.MallTransactions(
        user_id=user_id,
        wallet_id=row.id,
        type="style_reward",
        amount=amount,
        balance_after=balance,
        currency=row.currency or "ORV",
        idempotency_key=key,
        description=description,
        details={"source": "style-features"},
        created_at=datetime.now(timezone.utc),
    ))
    db.flush()
    return amount


def _spend_coins(db: Any, user_id: str, amount: int, key: str, description: str) -> int:
    row = db.query(database.MallWallets).filter_by(user_id=user_id).first()
    if row is None:
        mall.get_wallet(db, user_id)
        row = db.query(database.MallWallets).filter_by(user_id=user_id).one()
    if int(row.credits or 0) < int(amount):
        raise HTTPException(status_code=402, detail="Not enough ORV credits for this piece")
    balance = int(row.credits or 0) - int(amount)
    row.credits = balance
    row.version = int(row.version or 0) + 1
    db.add(database.MallTransactions(
        user_id=user_id,
        wallet_id=row.id,
        type="thrift_purchase",
        amount=-int(amount),
        balance_after=balance,
        currency=row.currency or "ORV",
        idempotency_key=key,
        description=description,
        details={"source": "thrift-market"},
        created_at=datetime.now(timezone.utc),
    ))
    db.flush()
    return balance


def _award_xp(db: Any, user_id: str, pillar: str, xp: int, source: str, dedupe: str, detail: dict) -> int:
    result = progression_service.award_xp(
        db, user_id, pillar=pillar, xp=int(xp), source_kind=source, detail=detail, dedupe_key=dedupe,
    )
    return int(result.get("awarded") or 0)


def _completed_rows(db: Any, user_id: str) -> list:
    return (
        db.query(database.GameMissionProgress)
        .filter_by(user_id=user_id, status="completed")
        .order_by(database.GameMissionProgress.completed_at.asc())
        .all()
    )


def _display_name(db: Any, user_id: str) -> str:
    profile = db.query(database.AvatarProfiles).filter_by(user_id=user_id).first()
    if profile and profile.display_name:
        return profile.display_name
    return "Newcomer"


def _avatar_colours(db: Any, user_id: str) -> tuple[str, str]:
    profile = db.query(database.AvatarProfiles).filter_by(user_id=user_id).first()
    if profile:
        return (profile.primary_color or "#6c5ce7"), (profile.secondary_color or "#a29bfe")
    return "#6c5ce7", "#a29bfe"


def _favourite_colours(db: Any, user_id: str) -> List[Dict[str, Any]]:
    counts: Counter[str] = Counter()
    for row in _completed_rows(db, user_id):
        score = row.score if isinstance(row.score, dict) else {}
        for item in score.get("items") or []:
            if isinstance(item, dict) and colour_key(item.get("color")):
                counts[str(item["color"])] += 1
    equipped = db.query(database.AvatarEquippedItems).filter_by(user_id=user_id).all()
    for piece in equipped:
        if colour_key(piece.color):
            counts[str(piece.color)] += 2  # what you wear now counts double
    if not counts:
        primary, secondary = _avatar_colours(db, user_id)
        return [{"color": primary, "count": 1}, {"color": secondary, "count": 1}]
    return [{"color": c, "count": n} for c, n in counts.most_common(5)]


def _top_looks(db: Any, user_id: str) -> List[Dict[str, Any]]:
    from .game_missions import MISSIONS

    rows = []
    for row in _completed_rows(db, user_id):
        score = row.score if isinstance(row.score, dict) else {}
        mission = MISSIONS.get(row.mission_id, {})
        rows.append({
            "mission_id": row.mission_id,
            "title": mission.get("title", row.mission_id),
            "total": int(score.get("total") or 0),
            "stars": int(row.stars or score.get("stars") or 0),
            "items": score.get("items") or [],
        })
    rows.sort(key=lambda r: (-r["total"], r["mission_id"]))
    return rows[:3]


def _esc(value: Any) -> str:
    return html.escape(str(value or ""), quote=True)


def _stars_for(total: int) -> int:
    return 3 if total >= 78 else 2 if total >= 55 else 1


# --------------------------------------------------------------------------
# Starter catalogue (mirrors frontend STARTER_LOOKS + pieces for matching)
# --------------------------------------------------------------------------

STARTER_LOOKS: Dict[str, Any] = {
    "warm-lane": {
        "id": "warm-lane", "name": "Warm Lane",
        "note": "Camel knit, espresso trousers, tan loafers and a cream coat.",
        "items": [
            {"slot": "top", "category": "top", "item_id": "starter-camel-knit", "name": "Camel knit", "color": "#C68B59"},
            {"slot": "bottom", "category": "bottom", "item_id": "starter-espresso-trouser", "name": "Espresso trousers", "color": "#5A3E2B"},
            {"slot": "shoes", "category": "shoes", "item_id": "starter-tan-loafer", "name": "Tan loafers", "color": "#8B5E3C"},
            {"slot": "outer", "category": "outer", "item_id": "starter-cream-coat", "name": "Cream coat", "color": "#D9B99B"},
        ],
    },
    "studio-night": {
        "id": "studio-night", "name": "Studio Night",
        "note": "Ink dress, bronze earrings and a burgundy bag.",
        "items": [
            {"slot": "dress", "category": "dress", "item_id": "starter-ink-dress", "name": "Ink slip dress", "color": "#23202A"},
            {"slot": "shoes", "category": "shoes", "item_id": "starter-black-heel", "name": "Black heels", "color": "#1B1A1F"},
            {"slot": "earrings", "category": "earrings", "item_id": "starter-bronze-earring", "name": "Bronze drops", "color": "#B07A45"},
            {"slot": "bag", "category": "bag", "item_id": "starter-burgundy-bag", "name": "Burgundy bag", "color": "#6E2B35"},
        ],
    },
    "soft-tailoring": {
        "id": "soft-tailoring", "name": "Soft Tailoring",
        "note": "Ivory shirt, rust skirt, gold jewellery and nude flats.",
        "items": [
            {"slot": "top", "category": "top", "item_id": "starter-ivory-shirt", "name": "Ivory shirt", "color": "#F1E6D4"},
            {"slot": "bottom", "category": "bottom", "item_id": "starter-rust-skirt", "name": "Rust skirt", "color": "#A9522F"},
            {"slot": "shoes", "category": "shoes", "item_id": "starter-nude-flat", "name": "Nude flats", "color": "#C99A7A"},
            {"slot": "necklace", "category": "necklace", "item_id": "starter-gold-chain", "name": "Gold chain", "color": "#C9A24A"},
        ],
    },
}

STARTER_PIECES: List[Dict[str, Any]] = [
    piece for look in STARTER_LOOKS.values() for piece in look["items"]
]

SLOT_FOR_CATEGORY = {
    "top": "top", "shirt": "top", "blouse": "top", "sweater": "top", "knit": "top",
    "knitwear": "top", "tshirt": "top", "t-shirt": "top", "tee": "top",
    "bottom": "bottom", "pants": "bottom", "trousers": "bottom", "jeans": "bottom",
    "skirt": "bottom", "shorts": "bottom",
    "outer": "outer", "jacket": "outer", "coat": "outer", "blazer": "outer", "cardigan": "outer",
    "dress": "dress", "gown": "dress", "jumpsuit": "dress",
    "shoes": "shoes", "footwear": "shoes", "boots": "shoes", "heels": "shoes",
    "sneakers": "shoes", "loafers": "shoes", "sandals": "shoes",
    "bag": "bag", "handbag": "bag",
    "necklace": "necklace", "earrings": "earrings", "ring": "ring", "bracelet": "bracelet",
    "jewellery": "necklace", "jewelry": "necklace", "accessories": "bag", "accessory": "bag",
}


def _slot_of(item: Dict[str, Any]) -> Optional[str]:
    slot = str(item.get("slot") or "").strip().lower()
    if slot in {"top", "outer", "dress", "bottom", "shoes", "bag", "necklace", "ring", "earrings", "bracelet"}:
        return slot
    return SLOT_FOR_CATEGORY.get(str(item.get("category") or "").strip().lower())


# --------------------------------------------------------------------------
# 2 · Colour Season Quiz
# --------------------------------------------------------------------------

SEASON_PALETTES: Dict[str, Any] = {
    "spring": {
        "label": "Spring",
        "tagline": "Warm, bright and clear",
        "palette": ["#FFB59E", "#FF7F6B", "#F5D67B", "#A8D8B9", "#6EC6C6", "#C68B59"],
        "tags": ["warm", "bright", "pale"],
        "avoid": "muddy browns and icy greys can wash the glow out",
        "luna_tip": "Spring loves clear warmth: peach, coral, butter yellow and gold. Lean into lightness.",
        "description": "Golden warmth with brightness. Clear, fresh colour brings your features forward.",
    },
    "summer": {
        "label": "Summer",
        "tagline": "Cool, soft and light",
        "palette": ["#A7C4E2", "#C9B8E8", "#E8A9BF", "#B5C9B8", "#8FA3BF", "#EAD9E2"],
        "tags": ["cool", "pale"],
        "avoid": "harsh black and neon orange fight your softness",
        "luna_tip": "Summer is softness: powder blue, lavender, blush and sage. Misty tones are your superpower.",
        "description": "Cool softness with low contrast. Gentle, misty colour flatters you most.",
    },
    "autumn": {
        "label": "Autumn",
        "tagline": "Warm, deep and muted",
        "palette": ["#A9522F", "#C9A24A", "#6B7048", "#6E2B35", "#8B5E3C", "#D9B99B"],
        "tags": ["warm", "dark"],
        "avoid": "icy pastels and electric brights can drain your richness",
        "luna_tip": "Autumn is grounded richness: rust, olive, mustard and bronze. Earth tones sing on you.",
        "description": "Warm depth with muted richness. Grounded, earthy colour is your home key.",
    },
    "winter": {
        "label": "Winter",
        "tagline": "Cool, deep and high-contrast",
        "palette": ["#1B2A4A", "#F1E6D4", "#C2187A", "#1F6B4A", "#23202A", "#2A5FAA"],
        "tags": ["cool", "bright", "dark"],
        "avoid": "dusty oranges and warm browns blur your crisp edge",
        "luna_tip": "Winter loves contrast: navy, icy white, jewel magenta and emerald. Bold is beautiful on you.",
        "description": "Cool contrast with jewel depth. Crisp, saturated colour makes you unforgettable.",
    },
}

QUIZ_QUESTIONS: List[Dict[str, Any]] = [
    {
        "id": "undertone",
        "question": "In daylight, your skin's undertone reads…",
        "options": [
            {"id": "golden", "label": "Golden / warm", "swatches": ["#E8C39A", "#C68B59"], "scores": {"spring": 2, "autumn": 1}},
            {"id": "rosy", "label": "Rosy / cool pink", "swatches": ["#E8B4B8", "#C9B8E8"], "scores": {"summer": 2, "winter": 1}},
            {"id": "olive", "label": "Olive / neutral-warm", "swatches": ["#B5B08A", "#6B7048"], "scores": {"autumn": 2, "spring": 1}},
            {"id": "porcelain", "label": "Porcelain / icy blue-vein", "swatches": ["#EDE8E0", "#A7C4E2"], "scores": {"winter": 2, "summer": 1}},
        ],
    },
    {
        "id": "contrast",
        "question": "How much contrast is there between your eyes/hair and your skin?",
        "options": [
            {"id": "high", "label": "High — dark hair or eyes against lighter skin", "swatches": ["#23202A", "#2A5FAA"], "scores": {"winter": 2, "spring": 1}},
            {"id": "soft", "label": "Soft — everything blends gently", "swatches": ["#EAD9E2", "#B5C9B8"], "scores": {"summer": 2, "spring": 1}},
            {"id": "rich", "label": "Rich and deep", "swatches": ["#5A3E2B", "#A9522F"], "scores": {"autumn": 2, "winter": 1}},
            {"id": "fresh", "label": "Fresh and clear", "swatches": ["#FFB59E", "#A8D8B9"], "scores": {"spring": 2, "summer": 1}},
        ],
    },
    {
        "id": "hair",
        "question": "Which hair family feels most like you?",
        "options": [
            {"id": "honey", "label": "Honey blonde / golden brown", "swatches": ["#D9B99B", "#C68B59"], "scores": {"spring": 2, "autumn": 1}},
            {"id": "ash", "label": "Ash blonde / cool brown", "swatches": ["#C9C2B8", "#8FA3BF"], "scores": {"summer": 2, "winter": 1}},
            {"id": "auburn", "label": "Auburn / rich chocolate", "swatches": ["#A9522F", "#5A3E2B"], "scores": {"autumn": 2, "spring": 1}},
            {"id": "jet", "label": "Jet black / silver", "swatches": ["#1B1A1F", "#B9BEC7"], "scores": {"winter": 2, "autumn": 1}},
        ],
    },
    {
        "id": "reach_for",
        "question": "The colours you reach for without thinking…",
        "options": [
            {"id": "peach", "label": "Peach, coral, butter yellow", "swatches": ["#FFB59E", "#F5D67B"], "scores": {"spring": 2, "summer": 1}},
            {"id": "powder", "label": "Powder blue, blush, lavender", "swatches": ["#A7C4E2", "#E8A9BF"], "scores": {"summer": 2, "winter": 1}},
            {"id": "rust", "label": "Rust, camel, bronze", "swatches": ["#A9522F", "#C68B59"], "scores": {"autumn": 2, "spring": 1}},
            {"id": "jewel", "label": "Navy, jewel magenta, emerald", "swatches": ["#1B2A4A", "#C2187A"], "scores": {"winter": 2, "summer": 1}},
        ],
    },
    {
        "id": "metal",
        "question": "Your metal, honestly…",
        "options": [
            {"id": "gold", "label": "Gold", "swatches": ["#C9A24A"], "scores": {"spring": 2, "autumn": 1}},
            {"id": "silver", "label": "Silver", "swatches": ["#B9BEC7"], "scores": {"summer": 2, "winter": 1}},
            {"id": "rose", "label": "Rose gold", "swatches": ["#E08AA8"], "scores": {"spring": 1, "summer": 2}},
            {"id": "bronze", "label": "Mixed / antique bronze", "swatches": ["#8B5E3C"], "scores": {"autumn": 2, "winter": 1}},
        ],
    },
    {
        "id": "vibe",
        "question": "Pick the vibe you want the Lane to feel from you…",
        "options": [
            {"id": "fresh", "label": "Fresh and optimistic", "swatches": ["#FF7F6B", "#A8D8B9"], "scores": {"spring": 2, "summer": 1}},
            {"id": "gentle", "label": "Gentle and romantic", "swatches": ["#E8A9BF", "#C9B8E8"], "scores": {"summer": 2, "spring": 1}},
            {"id": "grounded", "label": "Grounded and earthy", "swatches": ["#6B7048", "#A9522F"], "scores": {"autumn": 2, "winter": 1}},
            {"id": "bold", "label": "Bold and crisp", "swatches": ["#23202A", "#2A5FAA"], "scores": {"winter": 2, "autumn": 1}},
        ],
    },
]


def _palette_match_ratio(colours: Iterable[Any], season: Optional[str]) -> float:
    if not season or season not in SEASON_PALETTES:
        return 0.0
    tags = set(SEASON_PALETTES[season]["tags"])
    rows = [c for c in colours if colour_key(c)]
    if not rows:
        return 0.0
    return sum(1 for c in rows if classify_colour(c) & tags) / len(rows)


def _season_suggested_looks(season: Optional[str]) -> List[Dict[str, Any]]:
    ranked = []
    for look in STARTER_LOOKS.values():
        ratio = _palette_match_ratio([i["color"] for i in look["items"]], season)
        ranked.append({"id": look["id"], "name": look["name"], "note": look["note"],
                       "palette_match": round(ratio * 100), "items": look["items"]})
    ranked.sort(key=lambda r: (-r["palette_match"], r["name"]))
    return ranked


class QuizBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    answers: Dict[str, str] = Field(default_factory=dict)


class ColourMatchBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    items: List[Dict[str, Any]] = Field(default_factory=list, max_length=20)


@router.get("/colour-season/quiz", summary="Colour Season Quiz questions")
def get_colour_quiz(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return {"success": True, "questions": QUIZ_QUESTIONS, "seasons": [
        {"id": key, **{k: v for k, v in value.items() if k in ("label", "tagline", "palette")}}
        for key, value in SEASON_PALETTES.items() if key in SEASON_ORDER
    ]}


@router.post("/colour-season/quiz", summary="Submit the Colour Season Quiz")
def submit_colour_quiz(body: QuizBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        scores: Dict[str, int] = {season: 0 for season in SEASON_ORDER}
        answered = 0
        for question in QUIZ_QUESTIONS:
            chosen = (body.answers or {}).get(question["id"])
            if not chosen:
                continue
            option = next((o for o in question["options"] if o["id"] == chosen), None)
            if option is None:
                raise HTTPException(status_code=422, detail=f"Unknown answer for {question['id']}")
            answered += 1
            for season, points in option["scores"].items():
                scores[season] = scores.get(season, 0) + int(points)
        if answered == 0:
            raise HTTPException(status_code=422, detail="Answer at least one question")
        # Deterministic winner: highest score, ties broken by SEASON_ORDER.
        winner = max(SEASON_ORDER, key=lambda s: (scores.get(s, 0), -SEASON_ORDER.index(s)))
        palette = SEASON_PALETTES[winner]
        profile = _profile(db, auth_user_id)
        changed = profile.colour_season != winner
        profile.colour_season = winner
        profile.season_scores = scores
        profile.season_answers = dict(body.answers or {})
        xp_awarded = _award_xp(
            db, auth_user_id, "stylist", 20, "colour_season_quiz",
            f"colour-season:{auth_user_id}:{winner}:v1", {"season": winner, "scores": scores},
        ) if changed else 0
        luna_line = (
            f"Your season is {palette['label']} — {palette['tagline'].lower()}. {palette['luna_tip']} "
            f"I'll tint your suggestions and advice to match."
        )
        db.commit()
        return {
            "success": True,
            "season": winner,
            "label": palette["label"],
            "scores": scores,
            "palette": palette["palette"],
            "tags": palette["tags"],
            "tagline": palette["tagline"],
            "description": palette["description"],
            "avoid": palette["avoid"],
            "luna_tip": palette["luna_tip"],
            "luna_line": luna_line,
            "suggested_looks": _season_suggested_looks(winner),
            "xp_awarded": xp_awarded,
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Quiz failed: {str(exc)[:120]}") from exc
    finally:
        db.close()


@router.get("/colour-season", summary="My saved colour season and palette")
def get_colour_season(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        profile = _profile(db, auth_user_id)
        db.commit()
        season = profile.colour_season
        if season not in SEASON_PALETTES:
            return {"success": True, "season": None, "palette": [], "suggested_looks": []}
        palette = SEASON_PALETTES[season]
        return {
            "success": True, "season": season, "label": palette["label"],
            "scores": profile.season_scores or {}, "palette": palette["palette"],
            "tags": palette["tags"], "tagline": palette["tagline"],
            "description": palette["description"], "avoid": palette["avoid"],
            "luna_tip": palette["luna_tip"],
            "suggested_looks": _season_suggested_looks(season),
        }
    finally:
        db.close()


@router.post("/colour-season/match", summary="How well a look fits my colour season palette")
def colour_match(body: ColourMatchBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        profile = _profile(db, auth_user_id)
        db.commit()
        season = profile.colour_season if profile.colour_season in SEASON_PALETTES else None
        rows = [i for i in (body.items or []) if isinstance(i, dict)]
        per_item = []
        for item in rows:
            colour = item.get("color")
            families = sorted(classify_colour(colour)) if colour else []
            in_palette = bool(season and set(families) & set(SEASON_PALETTES[season]["tags"]))
            per_item.append({"name": item.get("name") or item.get("slot") or "piece",
                             "color": colour, "families": families, "in_palette": in_palette})
        ratio = _palette_match_ratio([i.get("color") for i in rows], season)
        return {"success": True, "season": season, "palette_match": round(ratio * 100),
                "items": per_item,
                "luna_line": (
                    f"{round(ratio * 100)}% of this look sits in your {SEASON_PALETTES[season]['label']} palette."
                    if season else "Take the Colour Season Quiz and I'll tint matching advice to your palette."
                )}
    finally:
        db.close()


# --------------------------------------------------------------------------
# 3 · Outfit Weather Forecast
# --------------------------------------------------------------------------

WEATHER_ADVICE: Dict[str, Any] = {
    "clear": {
        "headline": "Bright and clear on the Lane",
        "wear": ["Light, breathable layers", "Closed-toe shoes or loafers for cobbles", "A light outer you can carry by noon"],
        "luna_line": "Clear Lane day ahead — light layers, happy shoes. I added a small bonus if you dress for the sun.",
    },
    "cloudy": {
        "headline": "Cloudy with a soft breeze",
        "wear": ["A mid layer or light coat", "Comfortable closed shoes", "One warm colour pop against the grey"],
        "luna_line": "Cloudy and cool — bring the layer Luna believes in. Dress for the breeze and I'll rate the effort.",
    },
    "rain": {
        "headline": "Rain on the Lane today",
        "wear": ["A proper outer layer — rain is not a styling suggestion", "Closed shoes or boots, never suede flats", "Darker hemlines; save the pale trousers for tomorrow"],
        "luna_line": "Rain deserves respect, darling. Coat on, sensible shoes, deep tones — bonus points for following the forecast.",
    },
}


@router.get("/forecast", summary="What to wear today (Outfit Weather Forecast)")
def get_forecast(day_index: int = Query(0), weather: str = Query(""),
                 auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    chosen = weather if weather in WEATHER_ADVICE else weather_for_day(day_index)
    db = database.get_db_session()
    try:
        profile = _profile(db, auth_user_id)
        db.commit()
        season = profile.colour_season if profile.colour_season in SEASON_PALETTES else None
        advice = WEATHER_ADVICE[chosen]
        palette = SEASON_PALETTES[season]["palette"][:3] if season else []
        return {
            "success": True,
            "day_index": int(day_index),
            "day_label": f"Day {int(day_index) + 1}",
            "weather": chosen,
            "season": season_for_day(day_index),
            "colour_season": season,
            "headline": advice["headline"],
            "wear_today": advice["wear"],
            "luna_line": advice["luna_line"],
            "palette_hint": palette,
            "palette_label": SEASON_PALETTES[season]["label"] if season else None,
        }
    finally:
        db.close()


class ForecastRateBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    day_index: int = Field(default=0)
    weather: str = Field(default="")
    items: List[Dict[str, Any]] = Field(default_factory=list, max_length=20)


@router.post("/forecast/rate", summary="Rate a look against today's forecast (bonus, once per day)")
def rate_forecast(body: ForecastRateBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        existing = (
            db.query(database.ForecastClaims)
            .filter_by(user_id=auth_user_id, day_index=int(body.day_index))
            .first()
        )
        if existing is not None:
            return {"success": True, "replayed": True, "rating": existing.rating,
                    "rewards": {"coins": int(existing.coins or 0), "xp": 0}}
        weather = body.weather if body.weather in WEATHER_ADVICE else weather_for_day(body.day_index)
        rows = [i for i in (body.items or []) if isinstance(i, dict)]
        cats = [str(i.get("category") or i.get("slot") or "").strip().lower() for i in rows]
        has_outer = any(c in {"outer", "jacket", "coat", "blazer", "cardigan"} for c in cats)
        has_shoes = any(c in {"shoes", "boots", "heels", "sneakers", "loafers", "sandals"} for c in cats)
        has_dress = any(c in {"dress", "gown", "jumpsuit"} for c in cats)
        has_top = any(c in {"top", "shirt", "blouse", "sweater", "knit"} for c in cats)
        has_bottom = any(c in {"bottom", "pants", "trousers", "skirt", "jeans"} for c in cats)

        completeness = 10
        completeness += 15 if (has_dress or (has_top and has_bottom)) else 0
        completeness += 10 if has_shoes else 0
        completeness += 5 if has_outer else 0

        if weather == "rain":
            weather_fit = (22 if has_outer else 0) + (10 if has_shoes else 0)
            dark_ok = any("dark" in classify_colour(i.get("color")) for i in rows)
            weather_fit += 8 if dark_ok else 0
        elif weather == "cloudy":
            weather_fit = (25 if (has_outer or has_top) else 0) + (15 if has_shoes else 0)
        else:  # clear
            weather_fit = (15 if (has_top or has_dress) else 0) + (10 if has_shoes else 0)
            weather_fit += 8 if not has_outer else 0  # light touch wins on a bright day
            weather_fit += 7  # shorts/skirt-friendly day: forgiving baseline

        profile = _profile(db, auth_user_id)
        season = profile.colour_season if profile.colour_season in SEASON_PALETTES else None
        ratio = _palette_match_ratio([i.get("color") for i in rows], season)
        if season:
            colour_score = round(ratio * 20)
        else:
            families = {colour_key(i.get("color")) for i in rows if colour_key(i.get("color"))}
            colour_score = 14 if len(families) <= 3 else 8

        total = int(min(100, completeness + weather_fit + colour_score))
        stars = _stars_for(total)
        follows = total >= 60
        coins = (20 + stars * 10) if follows else 0
        xp = _award_xp(
            db, auth_user_id, "stylist", max(0, total // 10), "outfit_forecast_rated",
            f"forecast:{auth_user_id}:day-{int(body.day_index)}",
            {"day_index": int(body.day_index), "total": total, "weather": weather},
        ) if follows else 0
        if coins:
            _grant_coins_once(db, auth_user_id, coins, f"forecast:{auth_user_id}:day-{int(body.day_index)}",
                              f"Forecast bonus · day {int(body.day_index) + 1}")
        rating = {
            "total": total, "stars": stars, "weather": weather,
            "follows_forecast": follows,
            "breakdown": {"weather_fit": int(weather_fit), "completeness": int(completeness),
                          "colour_season": int(colour_score)},
            "luna_line": (
                f"{total}/100 for a {weather} Lane day — you dressed for the sky. Bonus banked."
                if follows else
                f"{total}/100 against a {weather} day. Add the missing layer and Luna will cheer."
            ),
        }
        db.add(database.ForecastClaims(
            user_id=auth_user_id, day_index=int(body.day_index), weather=weather,
            rating=rating, coins=coins,
        ))
        db.commit()
        return {"success": True, "replayed": False, "rating": rating,
                "rewards": {"coins": coins, "xp": xp}}
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Forecast rating failed: {str(exc)[:120]}") from exc
    finally:
        db.close()


# --------------------------------------------------------------------------
# 4 · Thrift Market day
# --------------------------------------------------------------------------

THRIFT_BASE_ITEMS: List[Dict[str, Any]] = [
    {"name": "Vintage denim jacket", "slot": "outer", "category": "jacket", "color": "#4A6B8A", "condition": "Good", "sustainability": 88, "original_price": 180},
    {"name": "Silk slip dress", "slot": "dress", "category": "dress", "color": "#6E2B35", "condition": "Excellent", "sustainability": 74, "original_price": 240},
    {"name": "Camel trench coat", "slot": "outer", "category": "coat", "color": "#C68B59", "condition": "Good", "sustainability": 81, "original_price": 320},
    {"name": "Ivory knit sweater", "slot": "top", "category": "sweater", "color": "#F1E6D4", "condition": "Vintage", "sustainability": 92, "original_price": 140},
    {"name": "Rust corduroy skirt", "slot": "bottom", "category": "skirt", "color": "#A9522F", "condition": "Good", "sustainability": 85, "original_price": 120},
    {"name": "Tan leather loafers", "slot": "shoes", "category": "loafers", "color": "#8B5E3C", "condition": "Excellent", "sustainability": 68, "original_price": 200},
    {"name": "Emerald party heels", "slot": "shoes", "category": "heels", "color": "#1F6B4A", "condition": "Good", "sustainability": 61, "original_price": 220},
    {"name": "Linen summer shirt", "slot": "top", "category": "shirt", "color": "#E9DCC6", "condition": "Good", "sustainability": 95, "original_price": 110},
    {"name": "Burgundy leather bag", "slot": "bag", "category": "bag", "color": "#6E2B35", "condition": "Vintage", "sustainability": 79, "original_price": 260},
    {"name": "Charcoal tailored trousers", "slot": "bottom", "category": "trousers", "color": "#77777F", "condition": "Excellent", "sustainability": 83, "original_price": 170},
    {"name": "Gold pendant necklace", "slot": "necklace", "category": "necklace", "color": "#C9A24A", "condition": "Vintage", "sustainability": 70, "original_price": 300},
    {"name": "Navy sailor top", "slot": "top", "category": "top", "color": "#1B2A4A", "condition": "Good", "sustainability": 90, "original_price": 95},
]
THRIFT_SELLERS = ["Mara", "Jun", "Theo", "Suki", "Ines"]
THRIFT_UPCYCLE_HINTS = [
    "Swap the buttons for horn or pearl — instant heirloom energy.",
    "Hem it yourself, add a sash, and nobody will ever know it was thrifted.",
    "Layer it under a blazer: vintage pieces love a tailored comeback.",
    "Steam, tailor, repeat — a good press is the cheapest makeover in ORVYNE.",
]


def _thrift_catalogue(week_index: int) -> List[Dict[str, Any]]:
    rng = random.Random(1000 + int(week_index) * 7919)
    order = list(range(len(THRIFT_BASE_ITEMS)))
    rng.shuffle(order)
    chosen = order[:6]
    items = []
    for idx, base_idx in enumerate(chosen):
        base = THRIFT_BASE_ITEMS[base_idx]
        discount = rng.uniform(0.35, 0.6)
        price = max(15, round(base["original_price"] * discount))
        green_gain = max(3, round(base["sustainability"] / 10))
        seller = THRIFT_SELLERS[(idx + int(week_index)) % len(THRIFT_SELLERS)]
        listing_id = f"thrift-w{int(week_index)}-{_slug(base['name'])}"
        items.append({
            "listing_id": listing_id,
            "item_id": f"thrift-{_slug(base['name'])}",
            "name": base["name"], "slot": base["slot"], "category": base["category"],
            "color": base["color"], "condition": base["condition"],
            "sustainability_score": base["sustainability"],
            "original_price": base["original_price"], "price": price,
            "green_gain": green_gain, "seller": seller,
            "story": f"{seller} kept this {base['condition'].lower()} piece in circulation — good clothes deserve second lives.",
        })
    return items


def _market_open(day_index: int) -> bool:
    return int(day_index) % 7 == 5


def _next_market_day(day_index: int) -> int:
    day = int(day_index)
    while not _market_open(day):
        day += 1
    return day


@router.get("/thrift/market", summary="Weekly Thrift Market stalls (Green Score shop)")
def get_thrift_market(day_index: int = Query(0), auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    week = max(0, int(day_index)) // 7
    is_open = _market_open(day_index)
    db = database.get_db_session()
    try:
        profile = _profile(db, auth_user_id)
        wallet = mall.get_wallet(db, auth_user_id)
        db.commit()
        owned_ids = {
            row.listing_id for row in
            db.query(database.ThriftPurchases).filter_by(user_id=auth_user_id).all()
        }
        stalls: Dict[str, List[Dict[str, Any]]] = {}
        for item in _thrift_catalogue(week):
            entry = {**item, "owned": item["listing_id"] in owned_ids,
                     "affordable": int(wallet.get("credits") or 0) >= item["price"]}
            stalls.setdefault(item["seller"], []).append(entry)
        return {
            "success": True,
            "day_index": int(day_index), "week_index": week, "is_open": is_open,
            "next_market_day": _next_market_day(day_index),
            "green_score": int(profile.green_score or 0),
            "thrift_buys": int(profile.thrift_buys or 0),
            "wallet_credits": int(wallet.get("credits") or 0),
            "stalls": [{"seller": seller, "items": items} for seller, items in stalls.items()],
            "luna_line": (
                "Thrift Market day on the Lane pavement. Second-hand, first-class — and every buy feeds your Green Score."
                if is_open else
                f"The Thrift Market sets up on Lane day {_next_market_day(day_index) % 7 + 1} of the week. Browse coming stalls below; buy when market day lands."
            ),
        }
    finally:
        db.close()


class ThriftBuyBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    listing_id: str = Field(..., max_length=160)
    day_index: int = Field(default=0)


@router.post("/thrift/market/buy", summary="Buy a second-hand piece at the Thrift Market")
def buy_thrift(body: ThriftBuyBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        if not _market_open(body.day_index):
            raise HTTPException(status_code=409, detail="The Thrift Market is closed today — it opens on market day (day 6 of each Lane week)")
        week = max(0, int(body.day_index)) // 7
        catalogue = {item["listing_id"]: item for item in _thrift_catalogue(week)}
        item = catalogue.get(body.listing_id)
        if item is None:
            raise HTTPException(status_code=404, detail="That thrift listing is not at this week's market")
        existing = (
            db.query(database.ThriftPurchases)
            .filter_by(user_id=auth_user_id, listing_id=body.listing_id)
            .first()
        )
        profile = _profile(db, auth_user_id)
        if existing is not None:
            return {"success": True, "replayed": True, "item": existing.item,
                    "purchase": {"listing_id": existing.listing_id, "price": int(existing.price or 0),
                                 "green_gain": int(existing.green_gain or 0)},
                    "green_score": int(profile.green_score or 0),
                    "thrift_buys": int(profile.thrift_buys or 0),
                    "wallet_credits": int(mall.get_wallet(db, auth_user_id).get("credits") or 0)}
        balance_after = _spend_coins(db, auth_user_id, item["price"],
                                     f"thrift:{auth_user_id}:{body.listing_id}",
                                     f"Thrift Market · {item['name']}")
        profile.green_score = int(profile.green_score or 0) + int(item["green_gain"])
        profile.thrift_buys = int(profile.thrift_buys or 0) + 1
        purchase = database.ThriftPurchases(
            user_id=auth_user_id, listing_id=body.listing_id, item=item,
            price=int(item["price"]), green_gain=int(item["green_gain"]), week_index=week,
        )
        db.add(purchase)
        xp = _award_xp(db, auth_user_id, "artisan", 8, "thrift_purchase",
                       f"thrift-buy:{auth_user_id}:{body.listing_id}",
                       {"listing_id": body.listing_id, "green_gain": item["green_gain"]})
        hint = THRIFT_UPCYCLE_HINTS[week % len(THRIFT_UPCYCLE_HINTS)]
        db.commit()
        return {"success": True, "replayed": False, "item": item,
                "purchase": {"listing_id": body.listing_id, "price": item["price"], "green_gain": item["green_gain"]},
                "green_score": int(profile.green_score), "thrift_buys": int(profile.thrift_buys),
                "wallet_credits": balance_after, "xp_awarded": xp,
                "upcycle_hint": hint,
                "luna_line": f"{item['name']} is yours — +{item['green_gain']} Green Score. {hint}"}
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="That piece was just bought") from None
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Thrift purchase failed: {str(exc)[:120]}") from exc
    finally:
        db.close()


class ThriftUpcycleBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    listing_id: str = Field(..., max_length=160)


@router.post("/thrift/upcycle", summary="Upcycle a thrifted piece (Green Score)")
def upcycle_thrift(body: ThriftUpcycleBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        purchase = (
            db.query(database.ThriftPurchases)
            .filter_by(user_id=auth_user_id, listing_id=body.listing_id)
            .first()
        )
        if purchase is None:
            raise HTTPException(status_code=404, detail="Buy that piece at the Thrift Market before upcycling it")
        profile = _profile(db, auth_user_id)
        done = list(profile.upcycled or [])
        if body.listing_id in done:
            return {"success": True, "replayed": True, "green_score": int(profile.green_score or 0),
                    "upcycle_hint": THRIFT_UPCYCLE_HINTS[0]}
        done.append(body.listing_id)
        profile.upcycled = done
        profile.green_score = int(profile.green_score or 0) + 5
        xp = _award_xp(db, auth_user_id, "artisan", 6, "thrift_upcycle",
                       f"thrift-upcycle:{auth_user_id}:{body.listing_id}", {"listing_id": body.listing_id})
        db.commit()
        return {"success": True, "replayed": False, "green_score": int(profile.green_score),
                "xp_awarded": xp,
                "luna_line": "Upcycled like a pro — +5 Green Score. Sustainable never looked this deliberate."}
    except HTTPException:
        db.rollback()
        raise
    finally:
        db.close()


# --------------------------------------------------------------------------
# 5 · Fashion Magazine cover
# --------------------------------------------------------------------------

def _magazine_headline(db: Any, user_id: str, season_label: str) -> tuple[str, List[str], List[Dict[str, Any]], str]:
    name = _display_name(db, user_id)
    rows = _completed_rows(db, user_id)
    count = len(rows)
    families: Counter[str] = Counter()
    for row in rows:
        score = row.score if isinstance(row.score, dict) else {}
        for item in score.get("items") or []:
            if isinstance(item, dict):
                for fam in classify_colour(item.get("color")):
                    families[fam] += 1
    top_family = families.most_common(1)[0][0] if families else "warm"
    family_adj = {"warm": "Golden", "cool": "Crisp cool", "neutral": "Monochrome",
                  "pale": "Cloud-soft", "bright": "Electric", "dark": "Midnight"}.get(top_family, "Golden")
    profile_row = db.query(database.StyleProfiles).filter_by(user_id=user_id).first()
    colour_season = profile_row.colour_season if profile_row else None
    season_word = SEASON_PALETTES[colour_season]["label"] if colour_season in SEASON_PALETTES else season_label
    mastery = progression_service.mastery_payload(db, user_id)
    rank, _idx = _rank_for_xp(int(mastery.get("global_xp") or 0))
    headline = f"The {family_adj} Issue: {name} turns {top_family} into a signature"
    best_total = max((int((r.score or {}).get("total") or 0) for r in rows), default=0)
    cover_lines = [
        f"{count} looks judged on the Lane — best {best_total}/100",
        f"Inside {name}'s {season_word} palette workings",
        f"{rank} energy: how repetition became a signature",
    ]
    top = _top_looks(db, user_id)
    palette_items = top[0]["items"] if top else []
    return headline, cover_lines, palette_items, season_word


class MagazineBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    season_label: str = Field(default="", max_length=64)
    force: bool = False


@router.post("/magazine/generate", summary="Build my end-of-season magazine cover")
def generate_magazine(body: MagazineBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = _completed_rows(db, auth_user_id)
        latest_season = None
        if rows:
            from .game_missions import MISSIONS
            latest_season = MISSIONS.get(rows[-1].mission_id, {}).get("season")
        season_label = body.season_label.strip() or latest_season or "Spring"
        user_tag = hashlib.sha1(auth_user_id.encode()).hexdigest()[:8]
        cover_id = f"magazine-{user_tag}-{_slug(season_label)}"
        existing = db.query(database.MagazineCovers).filter_by(user_id=auth_user_id, cover_id=cover_id).first()
        if existing is not None and not body.force:
            return {"success": True, "replayed": True, "cover": {"cover_id": existing.cover_id, **existing.cover}}
        headline, cover_lines, palette_items, season_word = _magazine_headline(db, auth_user_id, season_label)
        cover: Dict[str, Any] = {
            "cover_id": cover_id,
            "masthead": "ORVYNE",
            "season_label": season_label,
            "season_word": season_word,
            "issue": f"{season_label} Issue · No. {len(rows) + 1}",
            "headline": headline,
            "cover_lines": cover_lines,
            "display_name": _display_name(db, auth_user_id),
            "palette_items": palette_items,
            "palette": [i.get("color") for i in palette_items if isinstance(i, dict) and i.get("color")],
            "avatar_initial": (_display_name(db, auth_user_id)[:1] or "N").upper(),
            "avatar_primary": _avatar_colours(db, auth_user_id)[0],
            "luna_line": f"Front page, darling. {headline} — your Lane season, framed.",
        }
        if existing is None:
            db.add(database.MagazineCovers(user_id=auth_user_id, cover_id=cover_id,
                                            season_label=season_label, headline=headline, cover=cover))
        else:
            existing.headline = headline
            existing.cover = cover
            existing.season_label = season_label
        xp = _award_xp(db, auth_user_id, "stylist", 15, "magazine_cover",
                       f"magazine:{auth_user_id}:{cover_id}", {"cover_id": cover_id, "headline": headline})
        db.commit()
        return {"success": True, "replayed": False, "cover": cover, "xp_awarded": xp}
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Magazine generation failed: {str(exc)[:120]}") from exc
    finally:
        db.close()


@router.get("/magazine", summary="My latest magazine cover")
def get_magazine(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = (
            db.query(database.MagazineCovers)
            .filter_by(user_id=auth_user_id)
            .order_by(database.MagazineCovers.created_at.desc())
            .first()
        )
        if row is None:
            return {"success": True, "cover": None}
        return {"success": True, "cover": {"cover_id": row.cover_id, **(row.cover or {})}}
    finally:
        db.close()


def _magazine_svg(cover: Dict[str, Any]) -> str:
    palette = list(cover.get("palette") or []) or ["#C68B59", "#6E2B35", "#1B2A4A"]
    stops = "".join(
        f'<stop offset="{i * 100 // max(1, len(palette) - 1) if len(palette) > 1 else 0}%" stop-color="{_esc(c)}"/>'
        for i, c in enumerate(palette)
    )
    lines = cover.get("cover_lines") or []
    lines_svg = "".join(
        f'<text x="70" y="{760 + i * 52}" font-family="Georgia, serif" font-size="34" fill="#f4efe7">{_esc(line)}</text>'
        for i, line in enumerate(lines[:3])
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="900" height="1200" viewBox="0 0 900 1200">'
        f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">{stops}</linearGradient></defs>'
        '<rect width="900" height="1200" fill="#14121c"/>'
        '<rect x="34" y="34" width="832" height="1132" fill="none" stroke="#d8b98a" stroke-width="3"/>'
        f'<rect x="60" y="250" width="780" height="430" rx="18" fill="url(#g)" opacity="0.92"/>'
        f'<circle cx="450" cy="465" r="120" fill="{_esc(cover.get("avatar_primary") or "#6c5ce7")}"/>'
        f'<text x="450" y="505" text-anchor="middle" font-family="Georgia, serif" font-size="120" fill="#fff">{_esc(cover.get("avatar_initial") or "N")}</text>'
        f'<text x="450" y="120" text-anchor="middle" font-family="Georgia, serif" font-size="92" letter-spacing="14" fill="#d8b98a">{_esc(cover.get("masthead") or "ORVYNE")}</text>'
        f'<text x="450" y="175" text-anchor="middle" font-family="Arial, sans-serif" font-size="30" fill="#a29bfe">{_esc(cover.get("issue") or "")}</text>'
        f'<text x="450" y="225" text-anchor="middle" font-family="Georgia, serif" font-size="44" fill="#f4efe7">{_esc(cover.get("display_name") or "")}</text>'
        # Headline wrapped crudely to at most two lines of ~34 chars.
        f'<text x="450" y="735" text-anchor="middle" font-family="Georgia, serif" font-size="46" font-style="italic" fill="#f4efe7">{_esc((cover.get("headline") or "")[:72])}</text>'
        f'{lines_svg}'
        '<text x="450" y="1110" text-anchor="middle" font-family="Arial, sans-serif" font-size="24" fill="#8f96a3">ORVYNE · built from your style history</text>'
        '</svg>'
    )


@router.get("/magazine/{cover_id}/image.svg", summary="Download my magazine cover as an SVG image")
def magazine_image(cover_id: str, auth_user_id: str = Depends(get_current_user)) -> Response:
    db = database.get_db_session()
    try:
        row = db.query(database.MagazineCovers).filter_by(user_id=auth_user_id, cover_id=cover_id).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Magazine cover not found")
        return Response(content=_magazine_svg(row.cover or {}), media_type="image/svg+xml")
    finally:
        db.close()


# --------------------------------------------------------------------------
# 1 · Style Passport
# --------------------------------------------------------------------------

def _passport_payload(db: Any, user_id: str) -> Dict[str, Any]:
    mastery = progression_service.mastery_payload(db, user_id)
    xp = int(mastery.get("global_xp") or 0)
    rank, rank_index = _rank_for_xp(xp)
    profile = _profile(db, user_id)
    primary, secondary = _avatar_colours(db, user_id)
    name = _display_name(db, user_id)
    favourites = _favourite_colours(db, user_id)
    top_looks = _top_looks(db, user_id)
    season = profile.colour_season if profile.colour_season in SEASON_PALETTES else None
    avatar_profile = db.query(database.AvatarProfiles).filter_by(user_id=user_id).first()
    return {
        "success": True,
        "display_name": name,
        "avatar_type": (avatar_profile.avatar_type if avatar_profile else "human") or "human",
        "avatar_initial": (name[:1] or "N").upper(),
        "primary_color": primary,
        "secondary_color": secondary,
        "rank": rank,
        "rank_index": rank_index,
        "style_level": int(mastery.get("global_level") or 1),
        "style_xp": xp,
        "title": mastery.get("active_title") or rank,
        "colour_season": season,
        "colour_season_label": SEASON_PALETTES[season]["label"] if season else None,
        "favourite_colours": favourites,
        "top_looks": top_looks,
        "green_score": int(profile.green_score or 0),
        "thrift_buys": int(profile.thrift_buys or 0),
        "missions_completed": len(_completed_rows(db, user_id)),
        "share_text": (
            f"{name} · {rank} (Lv {int(mastery.get('global_level') or 1)}) · "
            f"{SEASON_PALETTES[season]['label'] + ' palette' if season else 'colour season still unfolding'} · "
            f"favourite colours {', '.join(str(f['color']) for f in favourites[:3])}"
        ),
    }


@router.get("/passport", summary="My shareable Style Passport card data")
def get_passport(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        payload = _passport_payload(db, auth_user_id)
        db.commit()
        return payload
    finally:
        db.close()


@router.get("/passport/image.svg", summary="Download my Style Passport as an SVG image")
def passport_image(auth_user_id: str = Depends(get_current_user)) -> Response:
    db = database.get_db_session()
    try:
        card = _passport_payload(db, auth_user_id)
        db.commit()
        favourites = card.get("favourite_colours") or []
        swatches = "".join(
            f'<rect x="{520 + i * 110}" y="430" width="80" height="80" rx="14" fill="{_esc(f["color"])}" stroke="rgba(255,255,255,0.35)"/>'
            for i, f in enumerate(favourites[:5])
        )
        looks_svg = "".join(
            f'<text x="520" y="{560 + i * 44}" font-family="Arial, sans-serif" font-size="30" fill="#f4efe7">{i + 1}. {_esc(look["title"])} — {_esc(look["total"])}/100</text>'
            for i, look in enumerate(card.get("top_looks") or [])
        ) or '<text x="520" y="560" font-family="Arial, sans-serif" font-size="28" fill="#8f96a3">Complete a Lane mission to feature a look</text>'
        season_line = card.get("colour_season_label") or "Colour season unfolding"
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">'
            '<rect width="1200" height="630" fill="#14121c"/>'
            '<rect x="24" y="24" width="1152" height="582" rx="28" fill="none" stroke="#d8b98a" stroke-width="3"/>'
            f'<circle cx="260" cy="300" r="150" fill="{_esc(card["primary_color"])}"/>'
            f'<text x="260" y="345" text-anchor="middle" font-family="Georgia, serif" font-size="150" fill="#ffffff">{_esc(card["avatar_initial"])}</text>'
            f'<text x="520" y="150" font-family="Arial, sans-serif" font-size="26" letter-spacing="6" fill="#d8b98a">STYLE PASSPORT</text>'
            f'<text x="520" y="215" font-family="Georgia, serif" font-size="64" fill="#f4efe7">{_esc(card["display_name"])}</text>'
            f'<text x="520" y="275" font-family="Arial, sans-serif" font-size="34" fill="#a29bfe">{_esc(card["rank"])} · Level {_esc(card["style_level"])} · {_esc(card["title"])}</text>'
            f'<text x="520" y="330" font-family="Arial, sans-serif" font-size="30" fill="#8f96a3">{_esc(season_line)} · {_esc(card["green_score"])} Green Score</text>'
            f'<text x="520" y="385" font-family="Arial, sans-serif" font-size="24" fill="#8f96a3">Favourite colours</text>'
            f'{swatches}{looks_svg}'
            '<text x="520" y="590" font-family="Arial, sans-serif" font-size="22" fill="#8f96a3">ORVYNE · made on the Lane</text>'
            '</svg>'
        )
        return Response(content=svg, media_type="image/svg+xml")
    finally:
        db.close()


@router.get("/profile", summary="Aggregate style profile (season, Green Score, features)")
def get_style_profile(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        profile = _profile(db, auth_user_id)
        db.commit()
        dance_rows = (
            db.query(database.DanceSessions)
            .filter_by(user_id=auth_user_id, status="scored")
            .order_by(database.DanceSessions.created_at.desc())
            .all()
        )
        best_grade = None
        grade_rank = {"S": 5, "A": 4, "B": 3, "C": 2, "D": 1}
        for row in dance_rows:
            grade = (row.score or {}).get("grade")
            if grade and (best_grade is None or grade_rank.get(grade, 0) > grade_rank.get(best_grade, 0)):
                best_grade = grade
        costumes = db.query(database.CostumeChallengeProgress).filter_by(user_id=auth_user_id).all()
        return {
            "success": True,
            "colour_season": profile.colour_season,
            "season_scores": profile.season_scores or {},
            "green_score": int(profile.green_score or 0),
            "thrift_buys": int(profile.thrift_buys or 0),
            "upcycled_count": len(profile.upcycled or []),
            "dance_sessions": len(dance_rows),
            "dance_best_grade": best_grade,
            "costume_briefs_tried": len(costumes),
            "costume_briefs_starred": sum(1 for c in costumes if int(c.best_stars or 0) >= 2),
            "magazine_covers": db.query(database.MagazineCovers).filter_by(user_id=auth_user_id).count(),
            "forecast_days": db.query(database.ForecastClaims).filter_by(user_id=auth_user_id).count(),
        }
    finally:
        db.close()


# --------------------------------------------------------------------------
# 6 · Dance Floor event
# --------------------------------------------------------------------------

DANCE_BPM = 112
DANCE_LANES = [
    {"lane": "left", "key": "A", "label": "←"},
    {"lane": "down", "key": "S", "label": "↓"},
    {"lane": "up", "key": "D", "label": "↑"},
    {"lane": "right", "key": "F", "label": "→"},
]
DANCE_WINDOWS = {"perfect": 90, "good": 180, "ok": 300}


def _dance_chart(day_index: int) -> Dict[str, Any]:
    rng = random.Random(4242 + int(day_index) * 31)
    notes = []
    beat = 4
    index = 0
    while beat <= 31:
        lane = rng.randrange(4)
        notes.append({
            "index": index, "beat": beat, "lane": lane,
            "lane_name": DANCE_LANES[lane]["lane"],
            "key": DANCE_LANES[lane]["key"], "label": DANCE_LANES[lane]["label"],
            "time_ms": round(beat * 60000 / DANCE_BPM),
        })
        index += 1
        beat += rng.choice([1, 1, 2])
    return {"bpm": DANCE_BPM, "notes": notes, "duration_beats": 32,
            "duration_ms": round(32 * 60000 / DANCE_BPM)}


class DanceSessionBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    day_index: int = Field(default=0)
    hour: float = Field(default=20)


class DanceScoreBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    hits: List[Dict[str, Any]] = Field(default_factory=list, max_length=64)


def grade_dance_hits(chart_notes: List[Dict[str, Any]], hits: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Forgiving rhythm grading shared by the API (frontend mirrors windows)."""
    best_offset: Dict[int, int] = {}
    for hit in hits or []:
        if not isinstance(hit, dict):
            continue
        try:
            idx = int(hit.get("note_index"))
            offset = int(round(abs(float(hit.get("offset_ms") or 0))))
        except (TypeError, ValueError):
            continue
        if idx not in best_offset or offset < best_offset[idx]:
            best_offset[idx] = offset
    counts = {"perfect": 0, "good": 0, "ok": 0, "miss": 0}
    combo = 0
    max_combo = 0
    points = 0
    for note in chart_notes:
        idx = int(note["index"])
        offset = best_offset.get(idx)
        if offset is None or offset > DANCE_WINDOWS["ok"]:
            counts["miss"] += 1
            combo = 0
            continue
        if offset <= DANCE_WINDOWS["perfect"]:
            counts["perfect"] += 1
            points += 100
        elif offset <= DANCE_WINDOWS["good"]:
            counts["good"] += 1
            points += 70
        else:
            counts["ok"] += 1
            points += 40
        combo += 1
        max_combo = max(max_combo, combo)
    total_notes = len(chart_notes) or 1
    accuracy = points / (total_notes * 100)
    percent = round(accuracy * 100)
    grade = "S" if percent >= 90 else "A" if percent >= 75 else "B" if percent >= 60 else "C" if percent >= 40 else "D"
    return {"percent": percent, "score": int(percent * 10), "grade": grade,
            "counts": counts, "max_combo": max_combo, "total_notes": total_notes,
            "windows_ms": dict(DANCE_WINDOWS)}


@router.post("/dance/session", summary="Start a club-night Dance Floor session")
def start_dance(body: DanceSessionBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        chart = _dance_chart(body.day_index)
        session_id = f"dance-{hashlib.sha1(auth_user_id.encode()).hexdigest()[:6]}-d{int(body.day_index)}-{uuid.uuid4().hex[:8]}"
        db.add(database.DanceSessions(user_id=auth_user_id, session_id=session_id,
                                      day_index=int(body.day_index), chart=chart, status="open"))
        db.commit()
        is_night = float(body.hour) >= 18 or float(body.hour) < 6
        return {"success": True, "session_id": session_id, "chart": chart,
                "is_club_night": is_night,
                "luna_line": "Club night on the Lane — tap A S D F (or the arrows) as notes cross the line. Forgiving windows, no failing the groove."}
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Dance session failed: {str(exc)[:120]}") from exc
    finally:
        db.close()


@router.post("/dance/session/{session_id}/score", summary="Score a Dance Floor session (forgiving rhythm)")
def score_dance(session_id: str, body: DanceScoreBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        row = (
            db.query(database.DanceSessions)
            .filter_by(user_id=auth_user_id, session_id=session_id)
            .first()
        )
        if row is None:
            raise HTTPException(status_code=404, detail="Dance session not found")
        if row.status == "scored" and row.score:
            return {"success": True, "replayed": True, "grade_result": row.score,
                    "rewards": (row.score or {}).get("rewards", {"coins": 0, "xp": 0})}
        chart = row.chart or {}
        result = grade_dance_hits(chart.get("notes") or [], body.hits)
        percent = int(result["percent"])
        # R2 D2: the reward is once per night — later sets the same day are
        # graded (and fun) but pay nothing, so the floor cannot be farmed.
        paid_tonight = db.query(database.DanceSessions).filter_by(
            user_id=auth_user_id, day_index=int(row.day_index), status="scored").first() is not None
        night_key = f"dance:{auth_user_id}:d{int(row.day_index)}"
        if paid_tonight:
            coins = 0
            xp = 0
        else:
            coins = 15 + round(percent / 100 * 45)
            xp = _award_xp(db, auth_user_id, "companion", 5 + round(percent / 20), "dance_floor_scored",
                           night_key, {"grade": result["grade"], "percent": percent})
            coins = _grant_coins_once(db, auth_user_id, coins, night_key,
                                      f"Dance Floor · {result['grade']}")
        result["night_replay"] = paid_tonight
        result["rewards"] = {"coins": coins, "xp": xp}
        result["luna_line"] = (
            f"Grade {result['grade']} — {result['counts']['perfect']} perfect, max combo {result['max_combo']}. "
            f"The Lane floor remembers that one."
        )
        row.score = result
        row.status = "scored"
        row.scored_at = datetime.now(timezone.utc)
        db.commit()
        return {"success": True, "replayed": False, "grade_result": result,
                "rewards": {"coins": coins, "xp": xp}}
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Dance scoring failed: {str(exc)[:120]}") from exc
    finally:
        db.close()


@router.get("/dance/history", summary="My Dance Floor history")
def dance_history(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = (
            db.query(database.DanceSessions)
            .filter_by(user_id=auth_user_id)
            .order_by(database.DanceSessions.created_at.desc())
            .limit(10)
            .all()
        )
        sessions = []
        for row in rows:
            score = row.score or {}
            sessions.append({"session_id": row.session_id, "day_index": int(row.day_index or 0),
                             "status": row.status, "grade": score.get("grade"),
                             "percent": score.get("percent"), "created_at": str(row.created_at) if row.created_at else None})
        return {"success": True, "sessions": sessions}
    finally:
        db.close()


# --------------------------------------------------------------------------
# 7 · Costume Design Challenge
# --------------------------------------------------------------------------

COSTUME_BRIEFS: List[Dict[str, Any]] = [
    {
        "id": "ghost-story", "title": "The Lantern Ghost Story", "client": "Mara", "client_id": "mara",
        "story": "Mara is telling a ghost story in the library corner after dark and wants an outfit with spine-chilling elegance — something that belongs in candlelight.",
        "tags": ["dark", "neutral"], "required": ["dress_or_top_bottom", "shoes"],
        "keywords": ["cloak", "veil", "lace", "boots", "gloves", "velvet", "ink", "black"],
        "quote_good": "Mara whispers: “Now that is a story walking in.”",
    },
    {
        "id": "beach-wedding", "title": "A Beach Wedding at Noon", "client": "Theo", "client_id": "theo",
        "story": "Theo's sister is marrying on the sand at noon. He needs a look that is joyful, light and photograph-ready — sand-friendly elegance.",
        "tags": ["pale", "warm", "bright"], "required": ["dress_or_top_bottom", "shoes"],
        "keywords": ["linen", "sandal", "straw", "pearl", "floral", "ivory", "cream", "sand"],
        "quote_good": "Theo grins: “The photos are going to glow.”",
    },
    {
        "id": "cyberpunk-night", "title": "Cyberpunk Night Run", "client": "Suki", "client_id": "suki",
        "story": "Suki is shooting a cyberpunk night editorial on the Lane rooftop. She wants electric contrast, a strong outer layer and boots that mean business.",
        "tags": ["bright", "dark", "cool"], "required": ["outer", "shoes"],
        "keywords": ["neon", "jacket", "metallic", "visor", "boots", "electric", "chrome", "leather"],
        "quote_good": "Suki: “That silhouette is the cover.”",
    },
    {
        "id": "royal-ball", "title": "The Royal Ball", "client": "Ines", "client_id": "ines",
        "story": "Ines has been invited to a small royal-style ball. Refined, considered, unmistakably elegant — one flawless finishing piece matters here.",
        "tags": ["dark", "bright", "pale"], "required": ["dress", "shoes"],
        "keywords": ["gown", "silk", "pearl", "jewel", "gold", "velvet", "elegant", "heel"],
        "quote_good": "Ines nods slowly: “Mm. Considered. Exactly right.”",
    },
    {
        "id": "desert-festival", "title": "Desert Festival Dusk", "client": "Jun", "client_id": "jun",
        "story": "Jun is heading to a desert music festival at dusk — warm colour, layers for cooling sand winds, and pieces you can dance in until the stars argue.",
        "tags": ["warm", "bright"], "required": ["dress_or_top_bottom", "shoes"],
        "keywords": ["scarf", "wrap", "fringe", "turquoise", "sandal", "rust", "tan", "layer"],
        "quote_good": "Jun laughs: “Dusk-proof. Festival approved.”",
    },
]


def _brief_by_id(brief_id: str) -> Optional[Dict[str, Any]]:
    return next((b for b in COSTUME_BRIEFS if b["id"] == brief_id), None)


def _score_costume(brief: Dict[str, Any], items: List[Dict[str, Any]],
                   previous_signatures: List[str], previously_worn_ids=frozenset()) -> Dict[str, Any]:
    rows = [i for i in items if isinstance(i, dict)]
    colours = [i.get("color") for i in rows if colour_key(i.get("color"))]
    tags = set(brief["tags"])
    if colours:
        matched_ratio = sum(1 for c in colours if classify_colour(c) & tags) / len(colours)
    else:
        matched_ratio = 0.0
    brief_fit = round(matched_ratio * 35)  # R2 D3 rebalance: sustainability axis added below

    slots = {slot for slot in (_slot_of(i) for i in rows) if slot}
    cats = {str(i.get("category") or "").lower() for i in rows}
    def _has(*names: str) -> bool:
        return bool(slots & set(names)) or bool(cats & set(names))
    completeness_parts = 0
    total_parts = 0
    for req in brief["required"]:
        total_parts += 1
        if req == "dress_or_top_bottom":
            completeness_parts += 1 if _has("dress") or (_has("top") and _has("bottom")) else 0
        elif _has(req):
            completeness_parts += 1
    completeness = round(20 * completeness_parts / total_parts) if total_parts else 0

    families = {colour_key(c) for c in colours}
    harmony = 15 if len(families) <= 2 else 12 if len(families) == 3 else 9 if len(families) == 4 else 6

    signature = look_signature(rows)
    originality = 10
    if signature in previous_signatures:
        originality = 4
    elif previous_signatures:
        # Near-duplicate of an earlier attempt at this same brief.
        mine = {item_key(i) for i in rows}
        # Recompute jaccard against stored signatures is not possible without
        # items; signature equality above is the honest repeat check here.
        originality = 8 if len(mine) >= 3 else 6

    haystack = " ".join(
        f"{i.get('name') or ''} {i.get('category') or ''} {i.get('color') or ''}".lower() for i in rows
    )
    keyword_hits = [kw for kw in brief["keywords"] if kw in haystack]
    story_bonus = min(5, len(keyword_hits))
    # Sustainability (R2 D3): share of pieces already worn in earlier
    # submissions (re-wear/upcycle over buy-new). Body type is never scored.
    worn_keys = {item_key(i) for i in rows}
    sustainability = round(len(worn_keys & set(previously_worn_ids)) / len(worn_keys) * 15) if worn_keys else 0
    total = int(min(100, brief_fit + completeness + harmony + originality + story_bonus + sustainability))
    return {
        "total": total, "stars": _stars_for(total),
        "breakdown": {"brief_fit": brief_fit, "completeness": completeness,
                      "harmony": harmony, "originality": originality, "story_details": story_bonus,
                      "sustainability": sustainability},
        "theme": brief["title"], "theme_tags": brief["tags"],
        "keyword_hits": keyword_hits, "signature": signature,
        "judge": "local-deterministic", "source": "local-deterministic", "body_neutral": True,
        "items": [{"slot": str(i.get("slot") or ""), "category": str(i.get("category") or i.get("slot") or ""),
                   "color": str(i.get("color") or ""), "name": str(i.get("name") or "")} for i in rows],
    }


@router.get("/costume/briefs", summary="NPC costume design briefs and my best scores")
def list_costume_briefs(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        progress = {
            row.brief_id: row for row in
            db.query(database.CostumeChallengeProgress).filter_by(user_id=auth_user_id).all()
        }
        briefs = []
        for brief in COSTUME_BRIEFS:
            row = progress.get(brief["id"])
            briefs.append({**brief,
                           "my_best_total": int(row.best_total or 0) if row else None,
                           "my_best_stars": int(row.best_stars or 0) if row else None,
                           "attempts": int(row.attempts or 0) if row else 0})
        return {"success": True, "briefs": briefs}
    finally:
        db.close()


class CostumeSubmitBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    items: List[Dict[str, Any]] = Field(default_factory=list, max_length=20)


@router.post("/costume/briefs/{brief_id}/submit", summary="Submit a costume design for an NPC brief")
def submit_costume(brief_id: str, body: CostumeSubmitBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    brief = _brief_by_id(brief_id)
    if brief is None:
        raise HTTPException(status_code=404, detail="Unknown costume brief")
    if not [i for i in body.items if isinstance(i, dict)]:
        raise HTTPException(status_code=422, detail="Submit at least one garment")
    db = database.get_db_session()
    try:
        row = (
            db.query(database.CostumeChallengeProgress)
            .filter_by(user_id=auth_user_id, brief_id=brief_id)
            .first()
        )
        if row is None:
            row = database.CostumeChallengeProgress(user_id=auth_user_id, brief_id=brief_id)
            db.add(row)
            db.flush()
        worn_before = set()
        for prior in db.query(database.CostumeChallengeProgress).filter_by(user_id=auth_user_id).all():
            for prev_item in ((prior.last_score or {}).get("items") or []):
                if isinstance(prev_item, dict):
                    worn_before.add(item_key(prev_item))
        rating = _score_costume(brief, body.items, list(row.signatures or []), worn_before)
        stars = int(rating["stars"])
        first_reward = not bool(row.rewarded)
        coins = xp = 0
        if first_reward:
            coins = 30 + stars * 20
            _grant_coins_once(db, auth_user_id, coins,
                              f"costume:{auth_user_id}:{brief_id}:coins",
                              f"Costume design · {brief['title']}")
            xp = _award_xp(db, auth_user_id, "stylist", 10 + stars * 10, "costume_design_submitted",
                           f"costume:{auth_user_id}:{brief_id}:xp", {"brief_id": brief_id, "total": rating["total"]})
            row.rewarded = True
        row.attempts = int(row.attempts or 0) + 1
        signatures = list(row.signatures or [])
        signatures.append(str(rating.get("signature") or ""))
        row.signatures = signatures[-10:]
        if int(rating["total"]) > int(row.best_total or 0):
            row.best_total = int(rating["total"])
            row.best_stars = stars
        row.last_score = rating
        db.commit()
        quote = brief["quote_good"] if rating["total"] >= 55 else (
            f"{brief['client']} tilts their head: “Interesting — but the brief asked for more. One more pass?”"
        )
        return {
            "success": True, "brief_id": brief_id, "rating": rating, "client_quote": quote,
            "first_reward_paid": first_reward,
            "rewards": {"coins": coins, "xp": xp},
            "my_best_total": int(row.best_total or 0), "attempts": int(row.attempts or 0),
            "luna_line": f"{brief['client']} rated your {brief['title']} costume {rating['total']}/100. {quote}",
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Costume submission failed: {str(exc)[:120]}") from exc
    finally:
        db.close()


@router.get("/costume/my", summary="My costume challenge progress")
def my_costumes(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        rows = db.query(database.CostumeChallengeProgress).filter_by(user_id=auth_user_id).all()
        return {"success": True, "progress": [
            {"brief_id": row.brief_id, "attempts": int(row.attempts or 0),
             "best_total": int(row.best_total or 0), "best_stars": int(row.best_stars or 0),
             "last_score": row.last_score or {}}
            for row in rows
        ]}
    finally:
        db.close()


# --------------------------------------------------------------------------
# 8 · Photo-to-Style Match (local extraction, image never stored)
# --------------------------------------------------------------------------

def _rgb_of(hex_value: str) -> Optional[tuple[int, int, int]]:
    text = colour_key(hex_value)
    if len(text) == 6 and all(ch in "0123456789abcdef" for ch in text):
        return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)
    if len(text) == 3 and all(ch in "0123456789abcdef" for ch in text):
        return tuple(int(ch * 2, 16) for ch in text)  # type: ignore[return-value]
    return None


def _hex_of(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*(max(0, min(255, int(v))) for v in rgb))


def _dominant_colours(pil_image: Any, limit: int = 6) -> List[tuple[int, tuple[int, int, int]]]:
    """(count, rgb) histogram via adaptive quantise — fully local, no uploads."""
    small = pil_image.copy()
    small.thumbnail((160, 160))
    quantized = small.quantize(colors=8, method=2)  # MEDIANCUT
    palette = quantized.getpalette() or []
    counts = sorted(quantized.getcolors(100000) or [], reverse=True)
    rows = []
    for count, index in counts[:limit]:
        base = int(index) * 3
        if base + 2 < len(palette):
            rows.append((int(count), (palette[base], palette[base + 1], palette[base + 2])))
    return rows


class PhotoMatchBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    image_data_url: str = Field(default="", max_length=12_000_000)
    wardrobe_items: List[Dict[str, Any]] = Field(default_factory=list, max_length=60)


@router.post("/photo-match", summary="Match a real outfit photo against my in-game wardrobe (local)")
def photo_match(body: PhotoMatchBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if not body.image_data_url:
        raise HTTPException(status_code=422, detail="Send an outfit photo (data URL) to match")
    try:
        raw, _mime = image_inputs.decode_image_data_url(body.image_data_url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        from PIL import Image

        with Image.open(io.BytesIO(raw)) as probe:
            image = probe.convert("RGB")
            width, height = image.size
            histogram = _dominant_colours(image)
            total_px = sum(count for count, _rgb in histogram) or 1
            colours = [{
                "hex": _hex_of(rgb), "families": sorted(classify_colour(_hex_of(rgb))),
                "share": round(count / total_px * 100, 1),
            } for count, rgb in histogram]

            third = max(1, height // 3)
            bands: Dict[str, Optional[str]] = {}
            for name, box in {
                "upper": (0, 0, width, third),
                "middle": (0, third, width, 2 * third),
                "lower": (0, 2 * third, width, height),
            }.items():
                band_rows = _dominant_colours(image.crop(box), limit=1)
                bands[name] = _hex_of(band_rows[0][1]) if band_rows else None

            thumb = image.copy()
            thumb.thumbnail((96, 96))
            pixels = list(thumb.get_flattened_data()) if hasattr(thumb, "get_flattened_data") else list(thumb.getdata())
            luminances = [0.2126 * r + 0.7152 * g + 0.0722 * b for r, g, b in pixels] or [128.0]
            mean_lum = sum(luminances) / len(luminances)
            dark_share = round(sum(1 for v in luminances if v < 60) / len(luminances) * 100, 1)
            pale_share = round(sum(1 for v in luminances if v > 200) / len(luminances) * 100, 1)
            contrast = "high" if (max(luminances) - min(luminances)) > 140 else "soft"
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Photo could not be read: {str(exc)[:120]}") from exc

    return _match_from_extracted(
        colours, bands, contrast, dark_share, pale_share, mean_lum, width, height,
        body.wardrobe_items,
        "Processed locally in memory on the gateway and never stored — the photo is not saved.",
    )


class PhotoTagsBody(BaseModel):
    """On-device extraction tags (R2 D7): colour data only, never the photo."""
    model_config = ConfigDict(extra="ignore")
    colours: List[Dict[str, Any]] = Field(default_factory=list, max_length=12)
    bands: Dict[str, Any] = Field(default_factory=dict)
    contrast: str = Field(default="soft", max_length=16)
    dark_share: float = 0.0
    pale_share: float = 0.0
    mean_luminance: float = 128.0
    wardrobe_items: List[Dict[str, Any]] = Field(default_factory=list, max_length=60)


@router.post("/photo-match/tags", summary="Match on-device photo colour tags (no image uploaded)")
def photo_match_tags(body: PhotoTagsBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """R2 D7 local-only path: the browser extracts palette/bands on-device
    and sends only hex tags + shares. No photo bytes reach the server."""
    colours = []
    for entry in body.colours:
        hex_value = str(entry.get("hex") or "")
        if _rgb_of(hex_value) is None:
            raise HTTPException(status_code=422, detail=f"Invalid colour hex: {hex_value[:24]}")
        try:
            share = float(entry.get("share", 0))
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail="Colour share must be a number")
        colours.append({
            "hex": hex_value, "families": sorted(classify_colour(hex_value)),
            "share": round(max(0.0, min(100.0, share)), 1),
        })
    if not colours:
        raise HTTPException(status_code=422, detail="Send at least one extracted colour")
    bands: Dict[str, Optional[str]] = {}
    for name in ("upper", "middle", "lower"):
        raw = body.bands.get(name) if isinstance(body.bands, dict) else None
        bands[name] = raw if raw and _rgb_of(str(raw)) else None
    contrast = body.contrast if body.contrast in ("high", "soft") else "soft"
    return _match_from_extracted(
        colours, bands, contrast,
        max(0.0, min(100.0, float(body.dark_share))), max(0.0, min(100.0, float(body.pale_share))),
        float(body.mean_luminance), 0, 0, body.wardrobe_items,
        "Extracted on your device — only colour tags were sent for matching. No photo left your browser and nothing was stored.",
    )


def _match_from_extracted(colours, bands, contrast, dark_share, pale_share, mean_lum, width, height, supplied_items, privacy_text):
    """Shared matching core for /photo-match (image) and /photo-match/tags (on-device tags)."""
    # Candidate pool: the caller's wardrobe when supplied, else the starter
    # capsule the game guarantees every player owns.
    supplied = [i for i in (supplied_items or []) if isinstance(i, dict)]
    pool_source = "wardrobe" if supplied else "starter-capsule"
    pool_raw = supplied if supplied else STARTER_PIECES
    pool: List[Dict[str, Any]] = []
    for item in pool_raw:
        slot = _slot_of(item)
        rgb = _rgb_of(str(item.get("color") or ""))
        if slot and rgb:
            pool.append({**item, "slot": slot, "_rgb": rgb})

    def _distance(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
        return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))

    targets: Dict[str, Optional[tuple[int, int, int]]] = {
        "top": _rgb_of(bands["upper"] or ""),
        "dress": _rgb_of(colours[0]["hex"]) if colours else None,
        "outer": _rgb_of(bands["upper"] or ""),
        "bottom": _rgb_of(bands["lower"] or ""),
        "shoes": _rgb_of(bands["lower"] or ""),
        "bag": _rgb_of(colours[0]["hex"]) if colours else None,
        "necklace": _rgb_of(colours[0]["hex"]) if colours else None,
        "earrings": _rgb_of(colours[0]["hex"]) if colours else None,
        "ring": _rgb_of(colours[0]["hex"]) if colours else None,
        "bracelet": _rgb_of(colours[0]["hex"]) if colours else None,
    }
    picked: List[Dict[str, Any]] = []
    used_ids: set[str] = set()
    for slot in ("top", "dress", "outer", "bottom", "shoes", "bag", "necklace"):
        target = targets.get(slot)
        if target is None:
            continue
        candidates = [p for p in pool if p["slot"] == slot and str(p.get("item_id")) not in used_ids]
        if slot == "dress":
            # A dress replaces top+bottom in a recreation.
            has_dress_already = any(p["slot"] == "dress" for p in picked)
            if has_dress_already or any(p["slot"] == "top" for p in picked):
                # Prefer a complete top+bottom pairing over forcing a dress.
                if any(p["slot"] == "top" for p in picked):
                    continue
        if not candidates:
            continue
        best = min(candidates, key=lambda p: _distance(p["_rgb"], target))
        score = max(0, round(100 * (1 - _distance(best["_rgb"], target) / 441.7)))
        if score < 15:
            continue
        used_ids.add(str(best.get("item_id")))
        picked.append({
            "slot": slot, "category": str(best.get("category") or slot),
            "item_id": str(best.get("item_id") or _slug(str(best.get("name") or slot))),
            "name": str(best.get("name") or slot), "color": str(best.get("color") or ""),
            "match": score,
        })
    match_score = round(sum(p["match"] for p in picked) / len(picked)) if picked else 0
    if dark_share >= 45:
        mood = "deep and moody"
    elif pale_share >= 40:
        mood = "light and airy"
    else:
        mood = "balanced and wearable"
    silhouette = "colour-blocked" if _rgb_of(bands["upper"] or "#000000") and _rgb_of(bands["lower"] or "#ffffff") \
        and _distance(_rgb_of(bands["upper"] or "#000000"), _rgb_of(bands["lower"] or "#ffffff")) > 160 else "tonal"
    return {
        "success": True,
        "privacy": privacy_text,
        "image": {"width": width, "height": height},
        "extracted": {
            "colours": colours, "bands": bands,
            "mean_luminance": round(mean_lum),
            "dark_share": dark_share, "pale_share": pale_share, "contrast": contrast,
            "mood": mood, "silhouette": silhouette,
        },
        "pool_source": pool_source,
        "suggested_look": {
            "id": "photo-recreation", "name": "Photo Recreation",
            "note": f"Recreated from your photo — {mood}, {silhouette} lines.",
            "items": [{k: v for k, v in p.items() if k != "match"} for p in picked],
        },
        "match_score": match_score,
        "luna_line": (
            f"I read {mood} energy and a {silhouette} silhouette, {contrast} contrast. "
            f"Closest wardrobe recreation scores {match_score}/100 — want to wear it?"
        ),
    }
