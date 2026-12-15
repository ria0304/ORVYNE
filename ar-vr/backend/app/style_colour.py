"""Colour Season Quiz + Outfit Weather Forecast endpoints (routes unchanged)."""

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

router = APIRouter(prefix="/api/style", tags=["style-colour-season"])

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
