"""Fashion Magazine cover + Style Passport + profile endpoints (routes unchanged)."""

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

router = APIRouter(prefix="/api/style", tags=["style-showcase"])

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
