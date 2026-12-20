"""Optional contextual Luna and NPC commissions for ORVYNE."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..services import crafting_service, progression_service
from ...app import database


class CommissionError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _period_for_hour(time_of_day: float) -> str:
    safe = time_of_day % 1.0
    if safe < 0.25:
        return "night"
    if safe < 0.5:
        return "morning"
    if safe < 0.75:
        return "day"
    return "evening"


def _templates_for_context(
    weather: str,
    period: str,
    downstream_ready: dict[str, bool],
) -> list[dict[str, Any]]:
    """Build contextual commission templates, falling back gracefully when downstream apps are offline."""
    candidates: list[dict[str, Any]] = []

    if downstream_ready.get("wya") and downstream_ready.get("tryon"):
        if weather == "rain" and period in ("evening", "night"):
            candidates.append({
                "template_id": "luna-rainy-evening-look",
                "giver_kind": "luna",
                "giver_id": "luna",
                "mode": "live_app",
                "title": "Rainy-Evening Look",
                "prompt": "It's raining this evening—style an outfit in WYA/TryOn and save a Complete Look.",
                "requirements": {"event": "look_saved", "weather": "rain", "period": ["evening", "night"]},
                "rewards": {"pillar": "stylist", "xp": 30, "cosmetics": ["lamp-moonlight"]},
            })
        else:
            candidates.append({
                "template_id": "luna-fresh-wardrobe-look",
                "giver_kind": "luna",
                "giver_id": "luna",
                "mode": "live_app",
                "title": "Curate a Signature Look",
                "prompt": "Sync your wardrobe or try on a garment, then save a Complete Look for your home.",
                "requirements": {"event": "look_saved"},
                "rewards": {"pillar": "stylist", "xp": 25},
            })
    else:
        candidates.append({
            "template_id": "luna-cozy-living-glow",
            "giver_kind": "luna",
            "giver_id": "luna",
            "mode": "offline_safe",
            "title": "Cozy Room Glow-Up",
            "prompt": f"It's {weather} outside ({period}). Place a lamp or decor piece to brighten a room.",
            "requirements": {"event": "furniture_placed"},
            "rewards": {"pillar": "architect", "xp": 25, "cosmetics": ["lamp-warm-amber"]},
        })

    if downstream_ready.get("velaris"):
        candidates.append({
            "template_id": "npc-velaris-atelier",
            "giver_kind": "npc",
            "giver_id": "mia",
            "mode": "live_app",
            "title": "Atelier Jewellery Request",
            "prompt": "Design a custom piece in VELARIS and generate its 3D mesh for your home.",
            "requirements": {"event": "velaris_mesh_generated"},
            "rewards": {"pillar": "jeweller", "xp": 30, "cosmetics": ["lamp-rose-quartz"]},
        })
    else:
        candidates.append({
            "template_id": "npc-botanical-craft",
            "giver_kind": "npc",
            "giver_id": "lumi",
            "mode": "offline_safe",
            "title": "Botanical Workshop",
            "prompt": "Gather natural or household materials and finish crafting an item at a station.",
            "requirements": {"event": "item_crafted"},
            "rewards": {"pillar": "artisan", "xp": 25, "cosmetics": ["lamp-emerald-grove"]},
        })

    candidates.append({
        "template_id": "npc-lookbook-capture",
        "giver_kind": "npc",
        "giver_id": "orin",
        "mode": "offline_safe",
        "title": "Home Lookbook Snapshot",
        "prompt": "Capture a favorite corner of your home in the Gallery (G) to remember this moment.",
        "requirements": {"event": "capture_saved"},
        "steps": [
            {"id": "capture", "label": "Take a Gallery capture (G)", "event": "capture_saved", "waypoint": {"x": 0, "z": 0, "label": "Home"}},
        ],
        "rewards": {"pillar": "companion", "xp": 20},
    })

    candidates.append({
        "template_id": "story-district-tour",
        "giver_kind": "luna",
        "giver_id": "luna",
        "mode": "offline_safe",
        "title": "District Atelier Tour",
        "prompt": "Step outside to visit the VELARIS Atelier in the district, then place decor in your home.",
        "requirements": {"event": "furniture_placed"},
        "steps": [
            {"id": "visit-velaris", "label": "Visit VELARIS Atelier in the district", "event": "venue_visited", "venue_id": "jewellery-district", "waypoint": {"x": 53.4, "z": -10, "label": "Jewellery District (VELARIS Atelier door)"}},
            {"id": "decorate-home", "label": "Place a piece of furniture in your home", "event": "furniture_placed", "waypoint": {"x": 0, "z": 0, "label": "Home"}},
        ],
        "rewards": {"pillar": "architect", "xp": 40, "cosmetics": ["lamp-warm-amber"]},
    })

    return candidates


def _serialize(row: database.Commission) -> dict[str, Any]:
    steps = list(row.steps or []) if isinstance(row.steps, list) else []
    current_step = max(0, int(row.current_step or 0))
    active_step = steps[current_step] if current_step < len(steps) else (steps[-1] if steps else None)
    waypoint = active_step.get("waypoint") if isinstance(active_step, dict) else None
    return {
        "commission_id": row.commission_id,
        "giver_kind": row.giver_kind,
        "giver_id": row.giver_id,
        "template_id": row.template_id,
        "title": row.title,
        "prompt": row.prompt,
        "requirements": dict(row.requirements or {}),
        "steps": steps,
        "current_step": current_step,
        "total_steps": len(steps) if steps else 1,
        "waypoint": waypoint,
        "rewards": dict(row.rewards or {}),
        "status": row.status,
        "mode": row.mode,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "claimed_at": row.claimed_at.isoformat() if row.claimed_at else None,
    }


def list_commissions(
    db: Session,
    user_id: str,
    downstream_ready: dict[str, bool] | None = None,
) -> dict[str, Any]:
    ready = downstream_ready or {"wya": False, "tryon": False, "velaris": False}
    world = db.query(database.WorldStates).filter_by(user_id=user_id).first()
    weather = (world.weather if world else "clear") or "clear"
    period = _period_for_hour(float(world.time_of_day if world else 0.35))

    disabled_npcs = {
        row.npc_id
        for row in db.query(database.NpcStates).filter_by(user_id=user_id, enabled=False).all()
    }

    open_rows = (
        db.query(database.Commission)
        .filter(
            database.Commission.user_id == user_id,
            database.Commission.status.in_(("offered", "active", "ready")),
        )
        .order_by(database.Commission.created_at.desc())
        .all()
    )

    if len(open_rows) < 3:
        existing_templates = {row.template_id for row in open_rows}
        dismissed_templates = {
            row.template_id
            for row in db.query(database.Commission)
            .filter_by(user_id=user_id, status="dismissed")
            .all()
        }
        templates = _templates_for_context(weather, period, ready)
        for tpl in templates:
            if len(open_rows) >= 3:
                break
            if tpl["template_id"] in existing_templates or tpl["template_id"] in dismissed_templates:
                continue
            if tpl["giver_kind"] == "npc" and tpl["giver_id"] in disabled_npcs:
                continue
            row = database.Commission(
                user_id=user_id,
                commission_id=f"comm-{uuid.uuid4().hex[:12]}",
                giver_kind=tpl["giver_kind"],
                giver_id=tpl["giver_id"],
                template_id=tpl["template_id"],
                title=tpl["title"],
                prompt=tpl["prompt"],
                requirements=tpl["requirements"],
                steps=tpl.get("steps") or [],
                current_step=0,
                rewards=tpl["rewards"],
                status="offered",
                mode=tpl["mode"],
            )
            db.add(row)
            open_rows.append(row)
            existing_templates.add(tpl["template_id"])
        db.commit()

    return {
        "success": True,
        "downstream_ready": ready,
        "commissions": [_serialize(row) for row in open_rows],
    }


def accept_commission(db: Session, user_id: str, commission_id: str) -> dict[str, Any]:
    row = db.query(database.Commission).filter_by(user_id=user_id, commission_id=commission_id).first()
    if row is None:
        raise CommissionError(404, "Commission not found")
    if row.status in ("claimed", "dismissed"):
        raise CommissionError(409, "Commission is already closed")
    if row.status == "offered":
        row.status = "active"
        db.commit()
    return {"success": True, "commission": _serialize(row)}


def dismiss_commission(db: Session, user_id: str, commission_id: str) -> dict[str, Any]:
    row = db.query(database.Commission).filter_by(user_id=user_id, commission_id=commission_id).first()
    if row is None:
        raise CommissionError(404, "Commission not found")
    if row.status == "claimed":
        raise CommissionError(409, "Claimed commissions cannot be dismissed")
    row.status = "dismissed"
    db.commit()
    return {"success": True, "commission": _serialize(row)}


def _matches_requirements(
    db: Session,
    user_id: str,
    req: dict[str, Any],
    event_kind: str,
    detail: dict[str, Any],
) -> bool:
    if req.get("event") != event_kind:
        return False

    if req.get("furniture_type") and detail.get("furniture_type") != req["furniture_type"]:
        return False
    if req.get("venue_id"):
        # Legacy commissions were issued against the pre-catalogue district
        # id; the real VELARIS atelier door lives in the Jewellery District.
        # Canonicalise both sides so old and new ids match each other.
        venue_aliases = {"velaris-atelier": "jewellery-district"}
        wanted = venue_aliases.get(str(req["venue_id"]), req["venue_id"])
        actual = venue_aliases.get(str(detail.get("venue_id") or ""), detail.get("venue_id"))
        if actual != wanted:
            return False
    if req.get("room_id") and detail.get("room_id") != req["room_id"]:
        return False

    if req.get("weather") or req.get("period"):
        world = db.query(database.WorldStates).filter_by(user_id=user_id).first()
        current_weather = detail.get("weather") or (world.weather if world else "clear")
        if req.get("weather") and current_weather != req["weather"]:
            return False
        if req.get("period"):
            allowed = req["period"] if isinstance(req["period"], list) else [req["period"]]
            current_period = _period_for_hour(float(world.time_of_day if world else 0.35))
            if current_period not in allowed:
                return False

    if req.get("room_function"):
        room_id = str(detail.get("room_id") or "")
        meta = db.query(database.IntegrationMetadata).filter_by(user_id=user_id).first()
        assignments = dict(meta.room_assignments or {}) if meta else {}
        if assignments.get(room_id) != req["room_function"]:
            return False

    if req.get("min_harmony_tier") is not None:
        room_id = str(detail.get("room_id") or "")
        harmony = db.query(database.RoomHarmonyState).filter_by(user_id=user_id, room_id=room_id).first()
        if harmony is None or int(harmony.tier or 0) < int(req["min_harmony_tier"]):
            return False

    return True


def evaluate_commissions(
    db: Session,
    user_id: str,
    event_kind: str,
    detail: dict[str, Any],
) -> list[dict[str, Any]]:
    """Advance multi-step or single-step active commissions when server events fire."""
    active = (
        db.query(database.Commission)
        .filter_by(user_id=user_id, status="active")
        .all()
    )
    newly_ready: list[dict[str, Any]] = []
    for row in active:
        steps = list(row.steps or []) if isinstance(row.steps, list) else []
        if steps:
            idx = max(0, int(row.current_step or 0))
            if idx < len(steps) and isinstance(steps[idx], dict):
                if _matches_requirements(db, user_id, steps[idx], event_kind, detail):
                    row.current_step = idx + 1
                    if row.current_step >= len(steps):
                        row.status = "ready"
                        newly_ready.append(_serialize(row))
                    else:
                        db.flush()
            continue

        req = dict(row.requirements or {})
        if _matches_requirements(db, user_id, req, event_kind, detail):
            row.status = "ready"
            newly_ready.append(_serialize(row))
    if newly_ready:
        db.flush()
    return newly_ready


def claim_commission(
    db: Session,
    user_id: str,
    commission_id: str,
    request_id: str,
) -> dict[str, Any]:
    with crafting_service.user_lock(user_id):
        replay = (
            db.query(database.Commission)
            .filter_by(user_id=user_id, claim_request_id=request_id)
            .first()
        )
        if replay is not None:
            return {
                "success": True,
                "replayed": True,
                "commission": _serialize(replay),
                "mastery": progression_service.mastery_payload(db, user_id),
            }

        row = (
            db.query(database.Commission)
            .filter_by(user_id=user_id, commission_id=commission_id)
            .first()
        )
        if row is None:
            raise CommissionError(404, "Commission not found")
        if row.status == "claimed":
            raise CommissionError(409, "Commission already claimed")
        if row.status != "ready":
            raise CommissionError(409, "Commission requirements are not complete yet")

        rewards = dict(row.rewards or {})
        pillar = str(rewards.get("pillar") or "companion")
        xp = int(rewards.get("xp") or 20)
        cosmetics = [str(c) for c in (rewards.get("cosmetics") or []) if c]
        blueprints = [str(b) for b in (rewards.get("blueprints") or []) if b]

        row.status = "claimed"
        row.claimed_at = datetime.now(timezone.utc).replace(tzinfo=None)
        row.claim_request_id = request_id

        progression_service.award_xp(
            db,
            user_id,
            pillar=pillar,
            xp=xp,
            source_kind="commission_claimed",
            detail={"commission_id": row.commission_id, "template_id": row.template_id},
            dedupe_key=f"commission_claimed:{row.commission_id}",
        )
        progression_service.grant_rewards(db, user_id, cosmetics=cosmetics, blueprints=blueprints)
        try:
            db.commit()
        except IntegrityError as __exc_1:
            db.rollback()
            replay = (
                db.query(database.Commission)
                .filter_by(user_id=user_id, claim_request_id=request_id)
                .first()
            )
            if replay is not None:
                return {
                    "success": True,
                    "replayed": True,
                    "commission": _serialize(replay),
                    "mastery": progression_service.mastery_payload(db, user_id),
                }
            raise CommissionError(409, "Commission claim conflicted with another write") from __exc_1

        return {
            "success": True,
            "replayed": False,
            "commission": _serialize(row),
            "mastery": progression_service.mastery_payload(db, user_id),
        }


progression_service.register_commission_hook(evaluate_commissions)
