"""Costume Design Challenge endpoints (routes unchanged)."""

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
from .style_core import (_rank_for_xp, day_hash, weather_for_day, season_for_day, _slug, _profile, _grant_coins_once, _spend_coins, _award_xp, _completed_rows, _display_name, _avatar_colours, _favourite_colours, _top_looks, _esc, _stars_for, _slot_of, _palette_match_ratio, _season_suggested_looks, RANK_THRESHOLDS, SEASON_ORDER, SEASON_LABELS, STARTER_LOOKS, STARTER_PIECES, SLOT_FOR_CATEGORY, SEASON_PALETTES, QUIZ_QUESTIONS)

router = APIRouter(prefix="/api/style", tags=["style-costume-challenge"])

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
