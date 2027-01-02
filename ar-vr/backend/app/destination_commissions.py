"""Daily, server-adjudicated gameplay commissions for ORVYNE destinations.

Existing destination activities are movement/exploration goals reported by the
client. Commissions add a different loop inside each venue: a short reasoning
challenge drawn from that venue's trade, answered round by round under a
limited focus budget. The server owns the puzzle, the answers, the attempt and
the reward, so reloading or switching devices cannot reroll a puzzle or farm a
solved day.

One commission exists per (user, destination, game day), keyed to the
server-anchored game clock. Solving pays a small credit reward through the
mall ledger (idempotently) and mastery XP through the progression service once.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from datetime import datetime, timezone
from typing import Any, cast

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import database, mall
from .auth import get_current_user
from .game import clock as game_clock
from .rate_limiter import limiter
from .services import progression_service
from .world import sessions as world_sessions

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/world", tags=["world"])

ROUNDS_PER_COMMISSION = 3
STARTING_FOCUS = 4
XP_REWARD = 8
CREDIT_REWARD = 4
MAX_CHOICE_ID = 2
STREAK_MILESTONES = ((3, 6), (7, 15), (14, 30), (30, 75))
EXPLORER_ROUTE_TARGET = 3
EXPLORER_ROUTE_BONUS = 8
_LOCK = threading.Lock()


class CommissionError(Exception):
    """A user-correctable commission failure carrying an HTTP status."""

    def __init__(self, status_code: int, detail: str, reason: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.reason = reason


def _round(round_id: str, title: str, prompt: str, brief: str, options: list[tuple[str, bool]]) -> dict[str, Any]:
    return {
        "id": round_id,
        "title": title,
        "prompt": prompt,
        "brief": brief,
        "options": [{"label": label, "correct": correct} for label, correct in options],
    }


MECHANICS: dict[str, dict[str, Any]] = {
    "interiors": {
        "label": "Interior Studio",
        "pillar": "architect",
        "rounds": [
            _round(
                "interiors-reading-nook", "The Reading Nook",
                "A tenant wants a quiet corner they can rearrange on their own.",
                "Pick the seat that is light to move, upholstered in soft oatmeal fabric, and has no leather.",
                [
                    ("Low oak armchair in oatmeal linen", True),
                    ("Low oak armchair in tan leather", False),
                    ("Deep walnut sofa in charcoal velvet", False),
                ],
            ),
            _round(
                "interiors-gallery-wall", "The Gallery Wall",
                "A small painting sits above a desk that is used every evening.",
                "Choose a wall light with a warm diffuser that can be aimed and raised without glare.",
                [
                    ("Fixed chrome spotlight with a cool beam", False),
                    ("Brass picture light with warm diffuser and adjustable arm", True),
                    ("Floor lamp with a wide linen shade", False),
                ],
            ),
            _round(
                "interiors-entryway", "The Entryway",
                "A narrow hall needs storage for two people's shoes.",
                "Choose closed storage in a natural wood finish that can be secured to the wall.",
                [
                    ("Open oak bench with a wire shoe rack", False),
                    ("Painted steel locker with open shelves", False),
                    ("Slim birch shoe cabinet with closed doors and anti-tip strap", True),
                ],
            ),
            _round(
                "interiors-dining-table", "The Dining Table",
                "A family with young children wants to host six people comfortably.",
                "Pick a light timber table that seats six, has an oval top, and wipes clean without glass.",
                [
                    ("Round glass table with chrome pedestal", False),
                    ("Dark mahogany table with wax-only finish", False),
                    ("Oval ash table with matte lacquer finish", True),
                ],
            ),
        ],
    },
    "atelier": {
        "label": "Atelier Bench",
        "pillar": "jeweller",
        "rounds": [
            _round(
                "atelier-sapphire", "The Sapphire Brief",
                "A client wants a ring built around a deep blue stone with soft rounded corners.",
                "Choose a cushion-cut blue sapphire set in yellow gold.",
                [
                    ("Oval blue topaz in yellow gold", False),
                    ("Cushion-cut blue sapphire in yellow gold", True),
                    ("Cushion-cut blue sapphire in white gold", False),
                ],
            ),
            _round(
                "atelier-bridal-band", "The Bridal Band",
                "The wearer works with their hands and has a nickel allergy.",
                "Choose a plain, scratch-resistant comfort-fit band in a pale warm metal.",
                [
                    ("Comfort-fit 18k rose gold band", True),
                    ("Platinum band with milgrain edging", False),
                    ("Sterling silver band with a polished groove", False),
                ],
            ),
            _round(
                "atelier-emerald-care", "Emerald Aftercare",
                "A customer asks how to clean an emerald ring at home.",
                "Pick the method that avoids heat, vibration and harsh chemicals.",
                [
                    ("Ultrasonic cleaner with an ammonia solution", False),
                    ("Lukewarm water, mild soap and a soft brush", True),
                    ("High-pressure steam cleaner", False),
                ],
            ),
            _round(
                "atelier-display-case", "The Display Case",
                "An opal is going into a glass case beside a sunny window.",
                "Choose lighting that is low-heat, UV-filtered and warm white.",
                [
                    ("3000K UV-filtered LED spotlight", True),
                    ("Halogen accent lamp", False),
                    ("Daylight fluorescent tube", False),
                ],
            ),
        ],
    },
    "harbour": {
        "label": "Harbour Watch",
        "pillar": "companion",
        "rounds": [
            _round(
                "harbour-tide-window", "The Tide Window",
                "A small boat must reach the inner quay before 14:10 and avoid the shoals.",
                "Choose the plan that departs early, stays in the marked channel and keeps a 15 litre reserve.",
                [
                    ("Depart 13:40, inner channel, 5 litre reserve", False),
                    ("Depart 13:40, outer reef route, 15 litre reserve", False),
                    ("Depart 13:40, inner channel, 15 litre reserve", True),
                ],
            ),
            _round(
                "harbour-ledger", "The Harbour Ledger",
                "A crate arrives on the rising tide with its seal intact, but nobody signed for it.",
                "Choose the action that keeps the manifest honest without opening or releasing the crate.",
                [
                    ("Log the missing signature and hold the crate for inspection", True),
                    ("Sign on the courier's behalf and send it to market", False),
                    ("Open the crate, check the contents, then sign", False),
                ],
            ),
            _round(
                "harbour-fog-signal", "Fog at the Entrance",
                "A pleasure craft is approaching a narrow harbour entrance as fog closes in.",
                "Pick the response that reduces speed, signals presence and keeps the channel clear.",
                [
                    ("Increase speed to clear the entrance first", False),
                    ("Sound one long blast, slow down and keep to the starboard channel", True),
                    ("Anchor in the middle of the channel and wait", False),
                ],
            ),
            _round(
                "harbour-mooring", "The Crosswind Mooring",
                "The wind is pushing a two-person boat away from the dock and there is no bow thruster.",
                "Choose the approach that uses the windward side and secures a spring line first.",
                [
                    ("Approach from leeward and stop with fenders only", False),
                    ("Approach from windward bow-first and wait to tie off", False),
                    ("Approach from leeward, take a spring line first, then reverse gently", True),
                ],
            ),
        ],
    },
    "greenhouse": {
        "label": "Greenhouse Shift",
        "pillar": "artisan",
        "rounds": [
            _round(
                "greenhouse-orchid", "The Orchid Shelf",
                "A potted orchid has stopped flowering and its roots look pale.",
                "Choose the spot and watering routine that gives bright indirect light, airflow and drainage.",
                [
                    ("South window, peat soil, saucer kept full", False),
                    ("East window, bark mix, drain fully after watering", True),
                    ("Dark corner, moss wrap, mist every day", False),
                ],
            ),
            _round(
                "greenhouse-tomatoes", "Leggy Seedlings",
                "Tomato seedlings are tall, pale and leaning toward the window.",
                "Pick the fix that strengthens them without drowning the roots.",
                [
                    ("Move to stronger light, add supports, water when the topsoil dries", True),
                    ("Keep them in shade, reduce light and flood the soil", False),
                    ("Move them outside overnight and remove the supports", False),
                ],
            ),
            _round(
                "greenhouse-rosemary", "The Herb Bed",
                "A sunny bed is being planted with rosemary.",
                "Choose the position and soil that suit a drought-tolerant Mediterranean herb.",
                [
                    ("Shaded bed, clay-rich wet soil, water the leaves daily", False),
                    ("South-facing bed, sandy mix, water at the base when dry", True),
                    ("East-facing bed, rich compost, keep constantly wet", False),
                ],
            ),
            _round(
                "greenhouse-compost", "The Wet Compost Bin",
                "The compost bin smells sour, is wet and has fruit flies around the lid.",
                "Pick the correction that restores airflow and balances the mixture.",
                [
                    ("Add kitchen scraps and water, then seal the lid", False),
                    ("Turn in dry leaves, add browns and cover with airflow", True),
                    ("Spread the wet compost straight onto the orchid roots", False),
                ],
            ),
        ],
    },
    "workshop": {
        "label": "Workshop Bench",
        "pillar": "artisan",
        "rounds": [
            _round(
                "workshop-avatar-frame", "The Shaky Avatar Frame",
                "A motion-tracking frame jitters near the mirror but works elsewhere.",
                "Choose the cheapest-first fix that checks the mount before replacing parts.",
                [
                    ("Replace the whole sensor array immediately", False),
                    ("Replace the marker mount, recalibrate tracking, then retest", True),
                    ("Ignore it and ship the build", False),
                ],
            ),
            _round(
                "workshop-arcade", "The Silent Buttons",
                "An arcade cabinet lights up, but the action buttons do nothing.",
                "Pick the safe diagnostic step before changing the screen or cabinet.",
                [
                    ("Check the harness and inspect microswitch contacts with power off", True),
                    ("Wiggle the powered connectors and replace the screen", False),
                    ("Replace the whole cabinet", False),
                ],
            ),
            _round(
                "workshop-brake", "The Squealing Brake",
                "A ride's brake pads are down to 20 percent and the rotor has a visible warp.",
                "Choose the response that takes the ride out of service until the fault is corrected.",
                [
                    ("Oil the pads and reopen the ride", False),
                    ("Run one more cycle to wear the warp down", False),
                    ("Stop operating, replace the rotor and pads, test at low speed", True),
                ],
            ),
            _round(
                "workshop-climbing-hold", "The Spinning Hold",
                "A climbing wall hold rotates under load and its threads are intact.",
                "Pick the secure fix that uses the correct insert and torque.",
                [
                    ("Use a slightly larger insert and torque the bolt to spec", True),
                    ("Drive a wood screw through the hold", False),
                    ("Over-tighten with an impact driver", False),
                ],
            ),
        ],
    },
    "archive": {
        "label": "Archive Desk",
        "pillar": "companion",
        "rounds": [
            _round(
                "archive-provenance", "The Unsigned Sketch",
                "A nineteenth-century sketch has no signature and no owner's mark.",
                "Choose the cataloguing step that stays honest and leaves room for future evidence.",
                [
                    ("Attribute it to a famous local artist", False),
                    ("Catalogue it as unattributed, record paper and period, and consult a specialist", True),
                    ("Discard it as a fake", False),
                ],
            ),
            _round(
                "archive-rare-book", "The Loose Binding",
                "A rare book has brittle paper and a detached section; a reader wants a copy.",
                "Pick the handling method that protects the binding rather than pressing it flat.",
                [
                    ("Support it in an acid-free cradle, scan carefully and limit handling", True),
                    ("Photocopy it on a flatbed with the lid pressed down", False),
                    ("Tape the spine and scan it page by page", False),
                ],
            ),
            _round(
                "archive-oral-history", "The Pause",
                "An interviewee pauses and asks that a sensitive family story be left out.",
                "Choose the ethical response about consent and the recording.",
                [
                    ("Keep recording quietly and edit it out later", False),
                    ("Stop recording at the request and ask what may be used", True),
                    ("Publish the transcript before the interviewee reviews it", False),
                ],
            ),
            _round(
                "archive-exhibition-label", "The Exhibition Label",
                "An object is well documented, but its exact production year is uncertain.",
                "Pick the label wording that communicates the uncertainty.",
                [
                    ("1920, stated as exact", False),
                    ("c. 1920, with the uncertainty explained in the catalogue", True),
                    ("Omit the date and maker entirely", False),
                ],
            ),
        ],
    },
    "stage": {
        "label": "Stage Call",
        "pillar": "stylist",
        "rounds": [
            _round(
                "stage-light-cue", "The Sunset Cue",
                "A sunset scene needs a thirty-second transition without dropping to black.",
                "Choose the cue that crossfades warm amber into rose and holds a low level.",
                [
                    ("Slow crossfade from amber to rose, holding ten percent", True),
                    ("Snap instantly to red, then black out", False),
                    ("Strobe white and bring up the house lights", False),
                ],
            ),
            _round(
                "stage-soundcheck", "Centre Mic Feedback",
                "The centre microphone rings during a quiet soundcheck and time is short.",
                "Pick the measured fix that reduces the offending frequency before raising anything.",
                [
                    ("Raise every stage wedge", False),
                    ("Lower the wedge, cut two decibels at the ringing frequency and retest", True),
                    ("Only tell the singer to stand farther back", False),
                ],
            ),
            _round(
                "stage-curtain", "The Stuck Curtain",
                "The orchestra is playing, the curtain is stuck half-closed and the audience is seated.",
                "Choose the safe recovery that keeps the audience informed and avoids a sudden blackout.",
                [
                    ("Cut the power and ask the audience to leave", False),
                    ("Leave the curtain, bring the company downstage, announce a short pause and fix it manually", True),
                    ("Black out abruptly and end the show", False),
                ],
            ),
            _round(
                "stage-rain", "Lightning at the Festival",
                "An outdoor acoustic set has two hundred people and lightning is eight kilometres away.",
                "Pick the plan that prioritises shelter and waits for a clear period before restarting.",
                [
                    ("Keep playing under the canopy", False),
                    ("Move onto the metal stage roof to finish the song", False),
                    ("Pause, direct everyone to shelter and reassess after thirty clear minutes", True),
                ],
            ),
        ],
    },
    "kitchen": {
        "label": "Market Kitchen",
        "pillar": "artisan",
        "rounds": [
            _round(
                "kitchen-storage", "Market Storage",
                "A basket holds eggplant, tomatoes and fresh basil.",
                "Choose the storage that keeps each ingredient in its best condition.",
                [
                    ("Keep tomatoes at room temperature, basil stems in water, eggplant cool and dry", True),
                    ("Refrigerate all three together in a sealed bag", False),
                    ("Put basil in the fridge and tomatoes in direct sun", False),
                ],
            ),
            _round(
                "kitchen-soup", "The Oversalted Soup",
                "A vegetable soup is too salty, a little acidic and thinner than intended.",
                "Pick the correction that uses ingredients already in the kitchen and avoids adding more salt.",
                [
                    ("Add more salt and boil hard", False),
                    ("Add potato or rice to absorb salt, tomato for acidity and simmer gently", True),
                    ("Add sugar and milk", False),
                ],
            ),
            _round(
                "kitchen-fish", "The Sticking Fish",
                "A fish fillet is sticking to a smoking pan and is still cold in the centre.",
                "Choose the method that gives crisp skin and cooks the middle without tearing it.",
                [
                    ("Move the fish at once and raise the heat", False),
                    ("Cover and steam it for fifteen minutes", False),
                    ("Dry the fish, preheat the pan, lower the heat, press briefly and finish in the oven", True),
                ],
            ),
            _round(
                "kitchen-bread", "The Proofed Loaf",
                "Dough has doubled and a finger dent springs back slowly.",
                "Pick the next step for an open, well-risen loaf.",
                [
                    ("Punch it down, add flour and reshape", False),
                    ("Shape it, proof again and bake in a preheated Dutch oven", True),
                    ("Bake immediately at low heat", False),
                ],
            ),
        ],
    },
}

DESTINATION_MECHANICS: dict[str, str] = {
    "luxury-residences": "interiors",
    "apartment-towers": "interiors",
    "furniture-market": "interiors",
    "mountain-retreats": "interiors",
    "jewellery-district": "atelier",
    "luxury-shopping-avenue": "atelier",
    "waterfront-residences": "harbour",
    "orvyne-beach": "harbour",
    "island-getaway": "harbour",
    "countryside-villas": "greenhouse",
    "botanical-gardens": "greenhouse",
    "wellness-centre": "greenhouse",
    "technology-centre": "workshop",
    "entertainment-complex": "workshop",
    "theme-parks": "workshop",
    "sports-complex": "workshop",
    "libraries-bookstores": "archive",
    "orvyne-museum": "archive",
    "art-galleries": "archive",
    "historical-quarter": "archive",
    "concert-venues": "stage",
    "theatres": "stage",
    "cultural-festivals": "stage",
    "food-markets": "kitchen",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash(seed: str, *parts: Any) -> str:
    return hashlib.sha256(":".join([seed, *[str(part) for part in parts]]).encode("utf-8")).hexdigest()


def _mechanic_for(destination_id: str) -> str:
    mechanic = DESTINATION_MECHANICS.get(destination_id)
    if mechanic is None:
        raise CommissionError(404, "That destination has no commission board.", "unknown-destination")
    return mechanic


def _generate_rounds(user_id: str, destination_id: str, day_index: int, mechanic: str) -> list[dict[str, Any]]:
    spec = MECHANICS[mechanic]
    seed = f"{user_id}:{destination_id}:{day_index}:{mechanic}"
    selected = sorted(
        spec["rounds"],
        key=lambda item: _hash(seed, "select", item["id"]),
    )[:ROUNDS_PER_COMMISSION]
    rounds: list[dict[str, Any]] = []
    for definition in selected:
        ordered = sorted(
            enumerate(definition["options"]),
            key=lambda pair: _hash(seed, "option", definition["id"], pair[0]),
        )
        options: list[dict[str, str]] = []
        correct_id = ""
        for index, (_, option) in enumerate(ordered):
            choice_id = chr(ord("a") + index)
            options.append({"id": choice_id, "label": option["label"]})
            if option["correct"]:
                correct_id = choice_id
        rounds.append({
            "id": definition["id"],
            "title": definition["title"],
            "prompt": definition["prompt"],
            "brief": definition["brief"],
            "options": options,
            "correct": correct_id,
        })
    return rounds


def _public_round(round_data: dict[str, Any] | None) -> dict[str, Any] | None:
    if round_data is None:
        return None
    return {
        "id": round_data["id"],
        "title": round_data["title"],
        "prompt": round_data["prompt"],
        "brief": round_data["brief"],
        "options": [{"id": option["id"], "label": option["label"]} for option in round_data["options"]],
    }


def current_day(db: Session, user_id: str) -> tuple[int, bool]:
    clock = game_clock.clock_payload(db, user_id)
    anchored = bool(clock.get("anchored"))
    try:
        day = int(clock.get("day_index") or 0)
    except (TypeError, ValueError):
        day = 0
    return max(0, day), anchored


def _commission_id(destination_id: str, day_index: int) -> str:
    return f"{destination_id}:{day_index}"


def _state(row: database.WorldDestinationCommissions) -> dict[str, Any]:
    return row.state if isinstance(row.state, dict) else {}


def _rounds(row: database.WorldDestinationCommissions) -> list[dict[str, Any]]:
    rounds = _state(row).get("rounds")
    return rounds if isinstance(rounds, list) else []


def _payload(row: database.WorldDestinationCommissions, *, anchored: bool = True) -> dict[str, Any]:
    r: Any = row
    mechanic = r.mechanic if r.mechanic in MECHANICS else _mechanic_for(r.destination_id)
    rounds = _rounds(row)
    active = r.status == "active"
    current = rounds[r.round_index] if active and 0 <= r.round_index < len(rounds) else None
    return {
        "commission_id": r.commission_id,
        "destination_id": r.destination_id,
        "day_index": int(r.day_index),
        "clock_anchored": anchored,
        "mechanic": mechanic,
        "mechanic_label": MECHANICS[mechanic]["label"],
        "status": r.status,
        "focus": int(r.focus),
        "focus_max": STARTING_FOCUS,
        "round_index": int(r.round_index),
        "rounds_total": int(r.rounds_total),
        "solved_rounds": min(int(r.round_index), int(r.rounds_total)),
        "current_round": _public_round(current),
        "xp_reward": XP_REWARD,
        "xp_awarded": int(r.xp_awarded or 0),
        "reward_credits": int(r.reward_credits or 0) if r.status == "solved" else (CREDIT_REWARD if active else 0),
        "reward_paid": bool(r.reward_paid),
        "started": True,
        "completed_at": r.completed_at.isoformat() if r.completed_at else None,
        "destination_required": False,
    }


def _preview_payload(user_id: str, destination_id: str, day_index: int, mechanic: str, anchored: bool) -> dict[str, Any]:
    rounds = _generate_rounds(user_id, destination_id, day_index, mechanic)
    return {
        "commission_id": _commission_id(destination_id, day_index),
        "destination_id": destination_id,
        "day_index": day_index,
        "clock_anchored": anchored,
        "mechanic": mechanic,
        "mechanic_label": MECHANICS[mechanic]["label"],
        "status": "available",
        "focus": STARTING_FOCUS,
        "focus_max": STARTING_FOCUS,
        "round_index": 0,
        "rounds_total": ROUNDS_PER_COMMISSION,
        "solved_rounds": 0,
        "current_round": _public_round(rounds[0]),
        "xp_reward": XP_REWARD,
        "xp_awarded": 0,
        "reward_credits": CREDIT_REWARD,
        "reward_paid": False,
        "started": False,
        "completed_at": None,
        "destination_required": True,
    }


def _find(db: Session, user_id: str, commission_id: str) -> database.WorldDestinationCommissions | None:
    return (
        db.query(database.WorldDestinationCommissions)
        .filter_by(user_id=user_id, commission_id=commission_id)
        .first()
    )


def _settle_solved(db: Session, user_id: str, row: database.WorldDestinationCommissions) -> None:
    """Pay mastery XP and credits once for a solved commission.

    Completion is committed before settlement, and every downstream write has a
    durable idempotency key (progression dedupe key / mall ledger key). A crash
    between completion and settlement is healed by the next read of the card.
    """
    r = cast(Any, row)
    if r.status != "solved":
        return
    mechanic = r.mechanic if r.mechanic in MECHANICS else _mechanic_for(r.destination_id)
    if int(r.xp_awarded or 0) == 0:
        try:
            progression_service.award_xp(
                db,
                user_id,
                pillar=MECHANICS[mechanic]["pillar"],
                xp=XP_REWARD,
                source_kind="destination_commission_completed",
                detail={"destination_id": r.destination_id, "commission_id": r.commission_id, "mechanic": mechanic},
                dedupe_key=f"commission-xp:{r.commission_id}",
            )
            r.xp_awarded = XP_REWARD
            db.commit()
        except Exception:
            db.rollback()
            logger.warning("Commission XP settlement failed for %s", r.commission_id, exc_info=True)
    if int(r.reward_credits or 0) > 0 and not r.reward_paid:
        try:
            mall.apply_credit_delta(
                db,
                user_id,
                amount=int(r.reward_credits),
                kind="destination_commission",
                description=f"Commission solved at {r.destination_id} (day {r.day_index})",
                idempotency_key=f"commission-credit:{r.commission_id}",
                details={"commission_id": r.commission_id, "destination_id": r.destination_id, "day_index": r.day_index},
            )
            r.reward_paid = True
            db.commit()
        except Exception:
            db.rollback()
            logger.warning("Commission credit settlement failed for %s", r.commission_id, exc_info=True)
    try:
        settle_streak_milestones(db, user_id)
    except Exception:
        db.rollback()
        logger.warning("Commission streak settlement failed for %s", user_id, exc_info=True)


def get_commission(db: Session, user_id: str, destination_id: str) -> dict[str, Any]:
    mechanic = _mechanic_for(destination_id)
    day_index, anchored = current_day(db, user_id)
    commission_id = _commission_id(destination_id, day_index)
    row = _find(db, user_id, commission_id)
    if row is None:
        payload = _preview_payload(user_id, destination_id, day_index, mechanic, anchored)
        payload["history"] = list_commission_history(db, user_id, destination_id=destination_id, limit=10)
        payload["issuer"] = {"type": "destination", "id": destination_id, "name": MECHANICS[mechanic]["label"]}
        return payload
    if row.status == "solved" and (not row.reward_paid or not row.xp_awarded):
        _settle_solved(db, user_id, row)
        row = _find(db, user_id, commission_id) or row
    payload = _payload(row, anchored=anchored)
    payload["history"] = list_commission_history(db, user_id, destination_id=destination_id, limit=10)
    payload["issuer"] = {"type": "destination", "id": destination_id, "name": MECHANICS[row.mechanic]["label"]}
    return payload


def list_commission_history(db: Session, user_id: str, destination_id: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
    q = db.query(database.WorldDestinationCommissions).filter_by(user_id=user_id)
    if destination_id:
        q = q.filter_by(destination_id=destination_id)
    rows = q.order_by(database.WorldDestinationCommissions.updated_at.desc()).limit(max(1, min(100, limit))).all()
    out: list[dict[str, Any]] = []
    for row in rows:
        state = row.state if isinstance(row.state, dict) else {}
        raw_history = state.get("history")
        history = raw_history if isinstance(raw_history, list) else []
        out.append({
            "commission_id": row.commission_id,
            "destination_id": row.destination_id,
            "day_index": int(row.day_index or 0),
            "status": row.status,
            "rounds_total": int(row.rounds_total or ROUNDS_PER_COMMISSION),
            "solved_rounds": sum(1 for h in history if isinstance(h, dict) and h.get("correct")),
            "reward_credits": int(row.reward_credits or 0),
            "reward_paid": bool(row.reward_paid),
            "completed_at": row.completed_at.isoformat() if row.completed_at else None,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        })
    return out


def commission_leaderboard(db: Session, destination_id: str, limit: int = 20) -> list[dict[str, Any]]:
    rows = (
        db.query(database.WorldDestinationCommissions.user_id, func.count(database.WorldDestinationCommissions.id).label("solved"))
        .filter_by(destination_id=destination_id, status="solved")
        .group_by(database.WorldDestinationCommissions.user_id)
        .order_by(func.count(database.WorldDestinationCommissions.id).desc())
        .limit(max(1, min(100, limit)))
        .all()
    )
    return [{"user_id": str(uid), "solved_commissions": int(count or 0)} for uid, count in rows]


def commission_streak(db: Session, user_id: str) -> dict[str, Any]:
    day_index, anchored = current_day(db, user_id)
    rows = (
        db.query(database.WorldDestinationCommissions.day_index)
        .filter_by(user_id=user_id, status="solved")
        .distinct()
        .order_by(database.WorldDestinationCommissions.day_index.asc())
        .all()
    )
    days = sorted({int(row[0] or 0) for row in rows})
    day_set = set(days)
    best = 0
    run = 0
    previous: int | None = None
    for day in days:
        run = run + 1 if previous is not None and day == previous + 1 else 1
        best = max(best, run)
        previous = day
    active = 0
    cursor = day_index if day_index in day_set else day_index - 1
    while cursor in day_set:
        active += 1
        cursor -= 1
    solved_commissions = int(
        db.query(func.count(database.WorldDestinationCommissions.id))
        .filter_by(user_id=user_id, status="solved")
        .scalar()
        or 0
    )
    milestones = [
        {"streak": target, "bonus_credits": bonus, "reached": best >= target}
        for target, bonus in STREAK_MILESTONES
    ]
    next_milestone = next((item for item in milestones if not item["reached"]), None)
    return {
        "user_id": user_id,
        "day_index": day_index,
        "clock_anchored": anchored,
        "current_streak": active,
        "best_streak": best,
        "solved_days": len(days),
        "solved_commissions": solved_commissions,
        "milestones": milestones,
        "next_milestone": next_milestone,
    }


def settle_streak_milestones(db: Session, user_id: str) -> dict[str, Any]:
    summary = commission_streak(db, user_id)
    awarded: list[dict[str, Any]] = []
    already_claimed: list[dict[str, Any]] = []
    for target, bonus in STREAK_MILESTONES:
        if summary["best_streak"] < target:
            break
        result = mall.apply_credit_delta(
            db,
            user_id,
            amount=bonus,
            kind="destination_commission_streak",
            description=f"Commission streak milestone: {target} day(s)",
            idempotency_key=f"commission-streak:{user_id}:{target}",
            details={"streak": target, "bonus_credits": bonus},
        )
        entry = {"streak": target, "bonus_credits": bonus}
        (already_claimed if result.get("replayed") else awarded).append(entry)
    summary["awarded_bonuses"] = awarded
    summary["already_claimed_bonuses"] = already_claimed
    return summary


def start_commission(db: Session, user_id: str, destination_id: str) -> dict[str, Any]:
    mechanic = _mechanic_for(destination_id)
    day_index, anchored = current_day(db, user_id)
    commission_id = _commission_id(destination_id, day_index)
    with _LOCK:
        existing = _find(db, user_id, commission_id)
        if existing is not None:
            if existing.status == "solved" and (not existing.reward_paid or not existing.xp_awarded):
                _settle_solved(db, user_id, existing)
                existing = _find(db, user_id, commission_id) or existing
            return _payload(existing, anchored=anchored)
        if world_sessions.active_destination(db, user_id) != destination_id:
            raise CommissionError(409, "Enter the destination before starting its commission.", "not-at-destination")
        rounds = _generate_rounds(user_id, destination_id, day_index, mechanic)
        row = database.WorldDestinationCommissions(
            user_id=user_id,
            destination_id=destination_id,
            day_index=day_index,
            commission_id=commission_id,
            mechanic=mechanic,
            status="active",
            focus=STARTING_FOCUS,
            round_index=0,
            rounds_total=ROUNDS_PER_COMMISSION,
            state={"rounds": rounds, "history": []},
            xp_awarded=0,
            reward_credits=0,
            reward_paid=False,
            started_at=_now(),
        )
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = _find(db, user_id, commission_id)
            if existing is None:
                raise
            return _payload(existing, anchored=anchored)
        db.refresh(row)
        return _payload(row, anchored=anchored)


def answer_commission(
    db: Session,
    user_id: str,
    destination_id: str,
    commission_id: str,
    round_index: int,
    choice_id: str,
) -> dict[str, Any]:
    _mechanic_for(destination_id)
    choice = (choice_id or "").strip()
    if len(choice) > MAX_CHOICE_ID or not choice:
        raise CommissionError(422, "choice_id is invalid.", "invalid-choice")
    if not isinstance(round_index, int) or isinstance(round_index, bool) or round_index < 0:
        raise CommissionError(422, "round_index is invalid.", "invalid-round")
    with _LOCK:
        query = db.query(database.WorldDestinationCommissions).filter_by(
            commission_id=commission_id, user_id=user_id,
        ).with_for_update()
        found = query.first()
        r: Any = found
        if found is None or r.destination_id != destination_id:
            raise CommissionError(404, "No commission with that id exists for this destination.", "unknown-commission")
        _, anchored = current_day(db, user_id)
        if r.status != "active":
            return {"commission": _payload(found, anchored=anchored), "outcome": r.status, "replayed": True, "focus_delta": 0, "round_delta": 0}
        if int(round_index) != int(r.round_index):
            raise CommissionError(409, "This commission round has already advanced.", "stale-round")
        rounds = _rounds(found)
        if not (0 <= r.round_index < len(rounds)):
            raise CommissionError(500, "Commission state is incomplete.", "corrupt-state")
        current = rounds[r.round_index]
        valid_ids = {option.get("id") for option in current.get("options", []) if isinstance(option, dict)}
        if choice not in valid_ids:
            raise CommissionError(422, "That option is not available in this round.", "invalid-choice")
        correct = choice == current.get("correct")
        state = dict(_state(found))
        history = list(state.get("history") or [])
        submission_key = f"{commission_id}:{int(round_index)}:{int(r.focus)}:{choice}"
        history.append({
            "submission_key": submission_key,
            "round_id": current["id"],
            "round_index": int(r.round_index),
            "choice_id": choice,
            "correct": correct,
            "at": _now().isoformat(),
        })
        state["history"] = history[-30:]
        next_round = int(r.round_index)
        next_focus = int(r.focus)
        next_status = str(r.status)
        next_completed = r.completed_at
        next_reward = int(r.reward_credits or 0)
        focus_delta = 0
        round_delta = 0
        if correct:
            next_round = int(r.round_index) + 1
            round_delta = 1
            if next_round >= int(r.rounds_total):
                next_status = "solved"
                next_reward = CREDIT_REWARD
                next_completed = _now()
            outcome = "solved" if next_status == "solved" else "correct"
        else:
            next_focus = max(0, int(r.focus) - 1)
            focus_delta = -1
            if next_focus <= 0:
                next_status = "failed"
                next_completed = _now()
            outcome = "failed" if next_status == "failed" else "wrong"
        updated = db.query(database.WorldDestinationCommissions).filter(
            database.WorldDestinationCommissions.id == r.id,
            database.WorldDestinationCommissions.status == "active",
            database.WorldDestinationCommissions.round_index == int(round_index),
            database.WorldDestinationCommissions.focus == int(r.focus),
        ).update({
            "state": state,
            "round_index": next_round,
            "focus": next_focus,
            "status": next_status,
            "completed_at": next_completed,
            "reward_credits": next_reward,
        }, synchronize_session=False)
        if not updated:
            db.rollback()
            fresh = _find(db, user_id, commission_id)
            if fresh is None:
                raise CommissionError(404, "No commission with that id exists for this destination.", "unknown-commission")
            return {"commission": _payload(fresh, anchored=anchored), "outcome": "stale", "replayed": True, "focus_delta": 0, "round_delta": 0}
        db.commit()
        row = _find(db, user_id, commission_id)
        if row is None:
            raise CommissionError(404, "No commission with that id exists for this destination.", "unknown-commission")
        if row.status == "solved":
            _settle_solved(db, user_id, row)
            row = _find(db, user_id, commission_id) or row
        return {"commission": _payload(row, anchored=anchored), "outcome": outcome, "replayed": False, "focus_delta": focus_delta, "round_delta": round_delta}


class CommissionAnswerBody(BaseModel):
    commission_id: str = Field(min_length=1, max_length=120)
    round_index: int = Field(ge=0, le=100)
    choice_id: str = Field(min_length=1, max_length=MAX_CHOICE_ID)


@router.get("/destinations/{destination_id}/commission", summary="Daily commission preview or state for a destination")
def commission_detail(destination_id: str, user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        return get_commission(db, user_id, destination_id[:80])
    except CommissionError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    finally:
        db.close()


@router.post("/destinations/{destination_id}/commission/start", summary="Begin today's commission while inside the destination")
@limiter.limit("120/minute")
def commission_start(request: Request, response: Response, destination_id: str, user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        return start_commission(db, user_id, destination_id[:80])
    except CommissionError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    finally:
        db.close()


@router.post("/destinations/{destination_id}/commission/answer", summary="Answer one round of today's destination commission")
@limiter.limit("240/minute")
def commission_answer(request: Request, response: Response, destination_id: str, body: CommissionAnswerBody, user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        return answer_commission(
            db, user_id, destination_id[:80], body.commission_id.strip(), body.round_index, body.choice_id,
        )
    except CommissionError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    finally:
        db.close()


@router.get("/destinations/{destination_id}/commission/history", summary="Commission history for a destination")
def commission_history(destination_id: str, limit: int = 20, user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"destination_id": destination_id[:80], "history": list_commission_history(db, user_id, destination_id=destination_id[:80], limit=limit)}
    finally:
        db.close()


@router.get("/destinations/{destination_id}/commission/leaderboard", summary="Commission leaderboard for a destination")
def commission_leaderboard_route(destination_id: str, limit: int = 20, user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"destination_id": destination_id[:80], "leaderboard": commission_leaderboard(db, destination_id=destination_id[:80], limit=limit)}
    finally:
        db.close()


def explorer_route(db: Session, user_id: str) -> dict[str, Any]:
    day_index, anchored = current_day(db, user_id)
    state = db.query(database.WorldStates).filter_by(user_id=user_id).first()
    anchor = getattr(state, "game_clock_anchor_at", None) if state is not None else None
    rows = (
        db.query(database.WorldDestinationSessions.destination_id, database.WorldDestinationSessions.updated_at,
                 database.WorldDestinationSessions.entered_at)
        .filter_by(user_id=user_id)
        .all()
    )
    visited = sorted({
        str(destination_id)
        for destination_id, updated_at, entered_at in rows
        if game_clock.derived_day(anchor, updated_at or entered_at) == day_index
    })
    key = f"explorer-route:{user_id}:{day_index}"
    paid = db.query(database.MallTransactions.id).filter_by(user_id=user_id, idempotency_key=key).first() is not None
    return {
        "user_id": user_id,
        "day_index": day_index,
        "clock_anchored": anchored,
        "target": EXPLORER_ROUTE_TARGET,
        "visited": visited,
        "visited_count": len(visited),
        "completed": len(visited) >= EXPLORER_ROUTE_TARGET,
        "bonus_credits": EXPLORER_ROUTE_BONUS,
        "reward_paid": paid,
    }


def claim_explorer_route(db: Session, user_id: str) -> dict[str, Any]:
    summary = explorer_route(db, user_id)
    if not summary["completed"]:
        return {**summary, "awarded": False, "replayed": False}
    key = f"explorer-route:{user_id}:{summary['day_index']}"
    result = mall.apply_credit_delta(
        db,
        user_id,
        amount=EXPLORER_ROUTE_BONUS,
        kind="explorer_route",
        description=f"Daily explorer route completed on day {summary['day_index']}",
        idempotency_key=key,
        details={"day_index": summary["day_index"], "visited": summary["visited"]},
    )
    return {
        **summary,
        "reward_paid": True,
        "awarded": not bool(result.get("replayed")),
        "replayed": bool(result.get("replayed")),
    }


@router.get("/explorer-route", summary="Daily destination discovery route progress")
def explorer_route_route(user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        return explorer_route(db, user_id)
    finally:
        db.close()


@router.post("/explorer-route/claim", summary="Claim the daily explorer route bonus")
def explorer_route_claim_route(user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        return claim_explorer_route(db, user_id)
    finally:
        db.close()


@router.get("/commissions/streak", summary="Daily commission streak and milestone bonuses")
def commission_streak_route(user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        return commission_streak(db, user_id)
    finally:
        db.close()


@router.post("/commissions/streak/claim", summary="Claim earned daily commission streak bonuses")
def commission_streak_claim_route(user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    db = database.get_db_session()
    try:
        return settle_streak_milestones(db, user_id)
    finally:
        db.close()
