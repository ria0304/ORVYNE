"""Weekly Thrift Market endpoints (routes unchanged)."""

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

from . import database, image_inputs, inventory_service, mall, progression_service
from .auth import get_current_user
from .game_scoring import classify_colour, colour_key, item_key, look_signature
from .style_core import (_rank_for_xp, day_hash, weather_for_day, season_for_day, _slug, _profile, _grant_coins_once, _spend_coins, _award_xp, _completed_rows, _display_name, _avatar_colours, _favourite_colours, _top_looks, _esc, _stars_for, _slot_of, _palette_match_ratio, _season_suggested_looks, RANK_THRESHOLDS, SEASON_ORDER, SEASON_LABELS, STARTER_LOOKS, STARTER_PIECES, SLOT_FOR_CATEGORY, SEASON_PALETTES, QUIZ_QUESTIONS)

router = APIRouter(prefix="/api/style", tags=["style-thrift-market"])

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
        inventory_service.record_thrift_purchase(
            db, auth_user_id, body.listing_id, item,
        )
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
