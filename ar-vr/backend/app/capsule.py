"""Capsule Wardrobe Challenge (R2 D5).

Pick exactly 10 pieces; the scorer enumerates the distinct outfits they
make, rewards versatility across climates and re-wear (pieces that work in
many outfits), and ties a Green Score gain to genuine versatility. Body
type is never scored. First scoring of a capsule fingerprint pays XP once
+ its Green gain; replays pay nothing (server-authoritative dedupe via the
progression ledger, same pattern as the colour-season quiz).

Kept in its own module so style_features.py (already over its size budget)
does not grow; it reuses that module's slot/colour helpers.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ..app import database
from .auth import get_current_user
from .game.scoring import classify_colour
from .style.features import _award_xp, _profile, _rgb_of, _slot_of

router = APIRouter(prefix="/api/style", tags=["capsule-challenge"])

CAPSULE_SIZE = 10
_OUTFIT_CAP = 2000


def _enumerate_outfits(by_slot: Dict[str, List[Dict[str, Any]]]) -> List[List[Dict[str, Any]]]:
    """Distinct complete outfits: dress+shoes, or top+bottom+shoes, each
    with no outer and with each available outer. Deterministic order."""
    outfits: List[List[Dict[str, Any]]] = []
    outers: List[Optional[Dict[str, Any]]] = [None, *by_slot.get("outer", [])]

    def emit(pieces: List[Dict[str, Any]]) -> None:
        if len(outfits) >= _OUTFIT_CAP:
            return
        for outer in outers:
            if len(outfits) >= _OUTFIT_CAP:
                return
            outfits.append([*pieces, outer] if outer else list(pieces))

    for dress in by_slot.get("dress", []):
        for shoes in by_slot.get("shoes", []):
            emit([dress, shoes])
    for top in by_slot.get("top", []):
        for bottom in by_slot.get("bottom", []):
            for shoes in by_slot.get("shoes", []):
                emit([top, bottom, shoes])
    return outfits


def score_capsule(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Pure scorer over validated pieces ({slot, color, item_id, name})."""
    by_slot: Dict[str, List[Dict[str, Any]]] = {}
    for item in items:
        by_slot.setdefault(item["slot"], []).append(item)
    outfits = _enumerate_outfits(by_slot)
    outfit_count = len(outfits)

    # Versatility (40): outfit count saturating at 30 distinct outfits,
    # plus a small completeness term for covering the core slots.
    versatility = round(min(outfit_count, 30) / 30 * 34)
    core = [s for s in ("top", "bottom", "shoes") if by_slot.get(s)]
    if by_slot.get("dress") and by_slot.get("shoes"):
        core.append("dress")
    versatility += round(len(set(core)) / 4 * 6)

    # Climate coverage (25): a base outfit dresses warm days, an outer
    # layer covers cold and rain.
    has_outer = bool(by_slot.get("outer"))
    climates = {
        "warm": outfit_count > 0,
        "cold": has_outer and outfit_count > 0,
        "rain": has_outer and bool(by_slot.get("shoes")),
    }
    climate = round(sum(1 for ok in climates.values() if ok) / 3 * 25)

    # Re-wear (20): share of pieces that appear in at least 3 outfits.
    participation: Dict[str, int] = {}
    for outfit in outfits:
        for piece in outfit:
            key = str(piece.get("item_id") or piece.get("name"))
            participation[key] = participation.get(key, 0) + 1
    reused = sum(1 for item in items
                 if participation.get(str(item.get("item_id") or item.get("name")), 0) >= 3)
    rewear = round(reused / max(1, len(items)) * 20)

    # Harmony (15): within-outfit colour-family agreement.
    harmony_total = 0.0
    scored_pairs = 0
    for outfit in outfits[:200]:
        fams = [classify_colour(str(p.get("color") or "")) for p in outfit]
        for i in range(len(fams)):
            for j in range(i + 1, len(fams)):
                scored_pairs += 1
                if fams[i] & fams[j]:
                    harmony_total += 1
    harmony = round((harmony_total / scored_pairs * 15)) if scored_pairs else 0

    total = versatility + climate + rewear + harmony
    green_gain = min(10, outfit_count // 3) if total >= 40 else 0
    examples = [
        " + ".join(str(p.get("name") or p.get("item_id")) for p in outfit)
        for outfit in outfits[:3]
    ]
    return {
        "total": total,
        "breakdown": {
            "versatility": versatility,
            "climate": climate,
            "rewear": rewear,
            "harmony": harmony,
        },
        "outfits": outfit_count,
        "outfit_examples": examples,
        "climates": climates,
        "green_gain": green_gain,
    }


def _fingerprint(pieces: List[Dict[str, Any]]) -> str:
    raw = "|".join(sorted(
        f"{p['slot']}:{p.get('item_id') or p.get('name')}:{p.get('color')}" for p in pieces
    ))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


class CapsuleBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    items: List[Dict[str, Any]] = Field(default_factory=list, max_length=40)


@router.post("/capsule/score", summary="Score a 10-piece capsule wardrobe")
def score_capsule_endpoint(body: CapsuleBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    pieces = []
    for item in body.items:
        if not isinstance(item, dict):
            continue
        slot = _slot_of(item)
        rgb = _rgb_of(str(item.get("color") or ""))
        if slot and rgb:
            pieces.append({**item, "slot": slot, "color": str(item.get("color") or "")})
    if len(pieces) != CAPSULE_SIZE:
        raise HTTPException(
            status_code=422,
            detail=f"A capsule is exactly {CAPSULE_SIZE} pieces — {len(pieces)} usable piece(s) were sent.",
        )
    result = score_capsule(pieces)
    db = database.get_db_session()
    try:
        profile = _profile(db, auth_user_id)
        fingerprint = _fingerprint(pieces)
        xp_awarded = _award_xp(
            db, auth_user_id, "stylist", 15, "capsule_challenge",
            f"capsule:{auth_user_id}:{fingerprint}", {"score": result["total"], "outfits": result["outfits"]},
        )
        green_awarded = 0
        if xp_awarded > 0 and result["green_gain"] > 0:
            green_awarded = result["green_gain"]
            profile.green_score = int(profile.green_score or 0) + green_awarded
        db.commit()
        total = result["total"]
        luna_line = (
            f"{result['outfits']} outfits from 10 pieces — versatility is the whole point. "
            + ("Capsule discipline like that is pure Green thinking." if total >= 70
               else "Swap a duplicate for a missing slot and watch the outfit count climb.")
        )
        return {
            "success": True,
            **result,
            "green_awarded": green_awarded,
            "green_score": int(profile.green_score or 0),
            "xp_awarded": xp_awarded,
            "replayed": xp_awarded == 0,
            "luna_line": luna_line,
        }
    finally:
        db.close()
