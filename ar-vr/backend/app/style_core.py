"""Shared helpers/constants for the style-life features (split from style_features.py, R3 Priority 1). Pure moves: behaviour unchanged."""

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
