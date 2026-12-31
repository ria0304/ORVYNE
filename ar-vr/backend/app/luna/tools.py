"""Luna controlled tool registry.

Each tool has a name, description, validated input schema, authentication and
ownership checks, permission requirements, a result contract and error handling.
Read-only actions are separated from state-changing actions. Consequential
actions return a confirmation-required result instead of executing directly.

Tools never execute arbitrary Python, SQL, shell or unrestricted URLs. They
call existing backend services and APIs only.
"""

from __future__ import annotations

import hashlib
import json
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Callable, Optional

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import update
from sqlalchemy.orm import Session

from .. import database
from .memory import list_memory as memory_list

logger = logging.getLogger(__name__)


class ToolPermission(str, Enum):
    READ_ONLY = "read_only"
    CONFIRMATION_REQUIRED = "confirmation_required"
    STATE_CHANGING = "state_changing"


class ToolResult(BaseModel):
    ok: bool
    tool: str
    data: Optional[dict[str, Any]] = None
    error: Optional[str] = None
    confirmation_required: bool = False
    confirmation_token: Optional[str] = None
    confirmation_prompt: Optional[str] = None
    audited_by: Optional[str] = None
    executed_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ToolSpec(BaseModel):
    name: str
    description: str
    input_schema: dict[str, Any]
    permission: ToolPermission
    category: str  # wardrobe | home | world | inventory | crafting | jewellery | tryon | npc | memory | economy | action


# ── Persistent confirmation records ───────────────────────────────────────

# Confirmation tokens are single-use, user-scoped, tool-bound and time-limited.
# The plaintext token (256 bits from ``secrets.token_urlsafe``) is returned to
# the client once; only its SHA-256 hash is stored server-side, so a database
# read never reveals a usable token. ``confirmation_id`` is a separate,
# non-secret identifier and is never derived from the token.
CONFIRMATION_TTL_SECONDS = 600
CONFIRMATION_TOKEN_BYTES = 32
CONFIRMATION_TOKEN_PREFIX = "cfm_"  # noqa: S105  (token prefix, not a password)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _new_confirmation_token() -> str:
    return CONFIRMATION_TOKEN_PREFIX + secrets.token_urlsafe(CONFIRMATION_TOKEN_BYTES)


def _register_confirmation(db: Session, user_id: str, tool: str, payload: dict[str, Any], prompt: str) -> str:
    """Create a persistent confirmation record and return the plaintext token."""
    token = _new_confirmation_token()
    now = datetime.now(timezone.utc)
    # Opportunistically drop long-expired records so the table stays small.
    db.query(database.LunaConfirmation).filter(
        database.LunaConfirmation.expires_at < now - timedelta(days=1)
    ).delete(synchronize_session=False)
    db.add(database.LunaConfirmation(
        confirmation_id=f"cid_{secrets.token_hex(8)}",
        user_id=user_id,
        tool=tool,
        token_hash=_hash_token(token),
        payload=payload,
        prompt=prompt[:400],
        expires_at=now + timedelta(seconds=CONFIRMATION_TTL_SECONDS),
    ))
    db.commit()
    return token


def consume_confirmation(db: Session, token: str, user_id: str, tool: Optional[str] = None) -> Optional[dict[str, Any]]:
    """Atomically consume a confirmation token.

    Returns the staged payload only if this call is the one that flipped the
    record from unconsumed to consumed. Validity (hash match, owner, tool,
    unconsumed, unexpired) and consumption happen in a single conditional
    UPDATE, so two simultaneous requests can never both succeed on any worker
    or database. Wrong-user, wrong-tool, expired, replayed and unknown tokens
    all return None and leave the record untouched.
    """
    if not isinstance(token, str) or not token:
        return None
    LC = database.LunaConfirmation
    token_hash = _hash_token(token)
    now = datetime.now(timezone.utc)
    conditions = [
        LC.token_hash == token_hash,
        LC.user_id == user_id,
        LC.consumed_at.is_(None),
        LC.expires_at > now,
    ]
    if tool is not None:
        conditions.append(LC.tool == tool)
    try:
        claimed = db.execute(
            update(LC).where(*conditions).values(consumed_at=now, consumed_by=user_id)
        ).rowcount
        db.commit()
    except Exception:
        logger.warning("unexpected error in %s", "consume_confirmation", exc_info=True)
        db.rollback()
        return None
    if claimed != 1:
        return None
    row = db.query(LC).filter(LC.token_hash == token_hash).one()
    return dict(row.payload or {})


# ── Tool implementations ───────────────────────────────────────────────

async def _tool_get_wardrobe(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from .context import LunaContextEngine
    engine = LunaContextEngine(user_id, db, wya_token=wya_token)
    ctx = await engine.aggregate(include=["wardrobe"])
    value = ctx.wardrobe.value or {}
    return ToolResult(
        ok=ctx.wardrobe.status == "available",
        tool="get_wardrobe",
        data={
            "garments": value.get("garments", []),
            "saved_outfits": value.get("saved_outfits", []),
            "style_preferences": value.get("style_preferences", {}),
            "status": ctx.wardrobe.status,
            "error": ctx.wardrobe.error,
        },
    )


async def _tool_get_home(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from .context import LunaContextEngine
    engine = LunaContextEngine(user_id, db, wya_token=wya_token)
    ctx = await engine.aggregate(include=["home", "world"])
    value = ctx.home.value or {}
    return ToolResult(
        ok=ctx.home.status == "available",
        tool="get_home",
        data={
            "current_room": value.get("current_room"),
            "room_functions": value.get("room_functions", {}),
            "furniture": value.get("furniture", []),
            "world_room": (ctx.world.value or {}).get("room"),
            "status": ctx.home.status,
            "error": ctx.home.error,
        },
    )


async def _tool_get_world(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from .context import LunaContextEngine
    engine = LunaContextEngine(user_id, db, wya_token=wya_token)
    ctx = await engine.aggregate(include=["world", "activity"])
    return ToolResult(
        ok=ctx.world.status == "available",
        tool="get_world",
        data={
            "location": (ctx.world.value or {}).get("location"),
            "room": (ctx.world.value or {}).get("room"),
            "weather": (ctx.world.value or {}).get("weather"),
            "simulated_time": (ctx.world.value or {}).get("simulated_time"),
            "season": (ctx.world.value or {}).get("season"),
            "crafting": (ctx.activity.value or {}).get("crafting", []),
            "status": ctx.world.status,
            "error": ctx.world.error,
        },
    )


async def _tool_get_inventory(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from .context import LunaContextEngine
    engine = LunaContextEngine(user_id, db, wya_token=wya_token)
    ctx = await engine.aggregate(include=["core"])
    value = ctx.core.value or {}
    return ToolResult(
        ok=ctx.core.status == "available",
        tool="get_inventory",
        data={
            "inventory": value.get("inventory", []),
            "npc_interactions": value.get("npc_interactions", []),
            "status": ctx.core.status,
            "error": ctx.core.error,
        },
    )


async def _tool_get_npc(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    npc_id = args.get("npc_id")
    if not npc_id or not isinstance(npc_id, str):
        return ToolResult(ok=False, tool="get_npc", error="npc_id is required")
    row = db.query(database.NpcStates).filter_by(user_id=user_id, npc_id=npc_id).first()
    friendship = db.query(database.NpcFriendship).filter_by(user_id=user_id, npc_id=npc_id).first()
    if row is None and friendship is None:
        return ToolResult(ok=True, tool="get_npc", data={"npc_id": npc_id, "found": False})
    memories = [
        {key: entry.get(key) for key in ("kind", "label", "day", "location")}
        for entry in (getattr(friendship, "memories", None) or [])
        if isinstance(entry, dict)
    ]
    return ToolResult(
        ok=True,
        tool="get_npc",
        data={
            "npc_id": npc_id,
            "found": True,
            "last_dialogue": getattr(row, "last_dialogue", None),
            "interaction_count": getattr(row, "interaction_count", None),
            "last_interaction": row.last_interaction.isoformat() if row is not None and row.last_interaction else None,
            "dialogue_history": (row.dialogue_history or []) if row is not None else [],
            "points": int(friendship.points or 0) if friendship is not None else 0,
            "talks": int(friendship.talks or 0) if friendship is not None else 0,
            "seen_looks": (friendship.seen_looks or []) if friendship is not None else [],
            "memories": memories,
        },
    )


async def _tool_get_jewellery(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from .context import LunaContextEngine
    engine = LunaContextEngine(user_id, db, wya_token=wya_token)
    ctx = await engine.aggregate(include=["jewellery"])
    value = ctx.jewellery.value or {}
    return ToolResult(
        ok=ctx.jewellery.status == "available",
        tool="get_jewellery",
        data={
            "saved_designs": value.get("saved_designs", []),
            "equipped_items": value.get("equipped_items", []),
            "status": ctx.jewellery.status,
            "error": ctx.jewellery.error,
        },
    )


async def _tool_get_tryon(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from .context import LunaContextEngine
    engine = LunaContextEngine(user_id, db, wya_token=wya_token)
    ctx = await engine.aggregate(include=["tryon"])
    value = ctx.tryon.value or {}
    return ToolResult(
        ok=True,
        tool="get_tryon",
        data={
            "selected_garment": value.get("selected_garment"),
            "previews": value.get("previews", []),
            "note": value.get("note"),
            "status": ctx.tryon.status,
        },
    )


async def _tool_get_memory(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from .memory import retrieve_relevant_memories
    category = args.get("category")
    query = str(args.get("query") or "").strip()
    try:
        limit = min(max(int(args.get("limit", 10)), 1), 50)
    except (TypeError, ValueError):
        limit = 10
    if query:
        listed = retrieve_relevant_memories(db, user_id, query=query, category=category, limit=limit)
    else:
        listed = memory_list(db, user_id, category=category, limit=limit)
    return ToolResult(
        ok=True,
        tool="get_memory",
        data={
            "memories": [m.model_dump() for m in listed.memories],
            "total": listed.total,
            "query": query or None,
        },
    )


async def _tool_get_looks(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    """Return the user's saved complete looks from the gateway look store.

    These are the same ``OutfitSaves`` rows behind ``GET /api/integrate/looks``
    (clothing + optional jewellery), so the tool works without a linked WYA
    session and never invents looks the user did not save.
    """
    from .context import saved_look_summaries
    try:
        limit = int(args.get("limit", 10))
    except (TypeError, ValueError):
        limit = 10
    try:
        looks = saved_look_summaries(db, user_id, limit)
        return ToolResult(
            ok=True,
            tool="get_looks",
            data={"looks": looks, "total": len(looks), "source": "gateway-saved-looks"},
        )
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("unexpected error in %s", "_tool_get_looks", exc_info=True)
        return ToolResult(ok=False, tool="get_looks", error=str(exc)[:160])


async def _tool_get_pets(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from ..services import pet_service
    pets = pet_service.list_pets(db, user_id)
    return ToolResult(
        ok=True,
        tool="get_pets",
        data={"pets": pets, "max_pets": pet_service.MAX_PETS},
    )


async def _tool_get_reminders(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from . import reminders as luna_reminders
    return ToolResult(
        ok=True,
        tool="get_reminders",
        data={"reminders": luna_reminders.list_reminders(db, user_id)},
    )


async def _tool_get_recent_memories(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from ..services import memory_service
    limit = min(max(int(args.get("limit", 8)), 1), 20)
    entries = memory_service.collect_memories(db, user_id, limit=limit)
    return ToolResult(
        ok=True,
        tool="get_recent_memories",
        data={
            "memories": [
                {"source": entry["source"], "title": entry["title"], "at": entry["at"]}
                for entry in entries
            ],
        },
    )


async def _tool_reconcile_state(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    """Run safe cross-service reconciliation (read/repair only; no purchases)."""
    from .. import reconciliation
    wya_wardrobe = None
    wya_status = "not_requested"
    if wya_token:
        try:
            wya_wardrobe, wya_status = await reconciliation.fetch_wya_wardrobe(user_id)
            if wya_status != "ok":
                wya_wardrobe = None
        except Exception:  # noqa: BLE001 - reconciliation must report status, not crash tool
            wya_wardrobe = None
            wya_status = "error"
    result = reconciliation.full_reconciliation(db, user_id, wya_wardrobe=wya_wardrobe, wya_status=wya_status)
    return ToolResult(
        ok=result.ok,
        tool="reconcile_state",
        data={
            "ok": result.ok,
            "errors": result.errors[:10],
            "wya_wardrobe_status": wya_status,
            "missing_inventory": result.missing_inventory,
            "inconsistent_ownership": result.inconsistent_ownership,
            "incomplete_purchases": result.incomplete_purchases,
            "failed_wardrobe_sync": result.failed_wardrobe_sync,
            "missing_creation_assets": result.missing_creation_assets,
            "repairs": result.repairs,
        },
        error=("; ".join(result.errors[:3])[:300] if not result.ok else None),
    )


async def _tool_get_careers(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from .. import careers
    data = careers.payload(db, user_id)
    return ToolResult(
        ok=True,
        tool="get_careers",
        data={
            "careers": [
                {
                    "career_key": item["career_key"], "title": item["title"], "skill": item["skill"],
                    "level": item["level"], "xp": item["xp"], "reputation": item["reputation"],
                    "projects_completed": item["projects_completed"],
                }
                for item in data["careers"]
            ],
            "skills": data["skills"],
            "active_projects": [
                {"project_id": p["project_id"], "title": p["title"], "career_key": p["career_key"], "complete": p["complete"]}
                for p in data["projects"]
            ],
        },
    )


async def _tool_get_reputation(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from .. import reputation
    payload = reputation.reputation_for(db, user_id)
    return ToolResult(
        ok=True,
        tool="get_reputation",
        data={
            "score": payload["score"],
            "tier": payload["tier"],
            "perks": payload["perks"],
            "breakdown": payload["breakdown"],
            "leaderboard_rank": reputation.rank_for(db, user_id),
        },
    )


async def _tool_get_my_businesses(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from ..fashion.industry import boutiques
    payload = boutiques.list_my_boutiques(db, user_id)
    return ToolResult(ok=True, tool="get_my_businesses", data=payload)


async def _tool_get_production(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from ..fashion.industry import studio as fashion_studio
    orders = fashion_studio.list_production_orders(db, user_id)
    counts: dict[str, int] = {}
    for order in orders:
        status = str(order.get("status") or "unknown")
        counts[status] = counts.get(status, 0) + 1
    active = [order for order in orders if order.get("status") == "running"]
    return ToolResult(
        ok=True,
        tool="get_production",
        data={
            "counts": counts,
            "active": active,
            "orders": orders[:20],
            "total": len(orders),
        },
    )


def _npc_day(db: Any, user_id: str) -> float:
    """The player's game time as a day fraction, for NPC patronage records."""
    from ..game import clock as game_clock
    world = db.query(database.WorldStates).filter_by(user_id=user_id).first()
    anchor = getattr(world, "game_clock_anchor_at", None) if world is not None else None
    day = game_clock.derived_day(anchor) if anchor is not None else 0
    fraction = float(world.time_of_day) if world is not None and world.time_of_day is not None else 0.35
    return max(0.0, float(day)) + min(max(0.0, fraction) * 24.0, 23.99) / 24.0


async def _tool_get_npc_businesses(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from ..npc import player_economy
    query = str(args.get("query") or "")[:80]
    directory = player_economy.list_businesses(db, query=query, limit=20)
    return ToolResult(ok=True, tool="get_npc_businesses", data=directory)


async def _tool_patronize_npc_business(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from ..npc import player_economy
    npc_id = str(args.get("npc_id") or "").strip()
    if not npc_id:
        return ToolResult(ok=False, tool="patronize_npc_business", error="npc_id is required")
    try:
        amount = int(args.get("amount", 25))
    except (TypeError, ValueError):
        amount = 0
    key = args.get("idempotency_key") if isinstance(args.get("idempotency_key"), str) else None
    outcome = player_economy.patronize_business(
        db, user_id, npc_id, amount=amount, day=_npc_day(db, user_id), idempotency_key=key,
    )
    if not outcome.get("patronized"):
        return ToolResult(
            ok=False, tool="patronize_npc_business",
            error=str(outcome.get("detail") or "Patronage could not be completed"),
        )
    return ToolResult(ok=True, tool="patronize_npc_business", data=outcome)


async def _tool_get_vehicle(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from .. import vehicle_sessions
    shared = vehicle_sessions.list_shared(db, user_id)["vehicles"]
    personal_row = (
        db.query(database.UserVehicleSessions)
        .filter_by(user_id=user_id, vehicle_id="personal-cruiser")
        .first()
    )
    personal = {
        "vehicle_id": "personal-cruiser",
        "parked": bool(personal_row.parked) if personal_row is not None else True,
        "position": personal_row.position if personal_row is not None else None,
        "yaw": float(personal_row.yaw or 0.0) if personal_row is not None else 0.0,
    }
    return ToolResult(ok=True, tool="get_vehicle", data={"personal": personal, "shared": shared[:20]})


async def _tool_set_vehicle_seat(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from .. import vehicle_sessions
    vehicle_id = str(args.get("vehicle_id") or "").strip()
    action = str(args.get("action") or "enter").strip().lower()
    if not vehicle_id:
        return ToolResult(ok=False, tool="set_vehicle_seat", error="vehicle_id is required")
    try:
        if action == "enter":
            result = vehicle_sessions.enter(db, vehicle_id, user_id)
        elif action == "exit":
            result = vehicle_sessions.exit_vehicle(db, vehicle_id, user_id, strict=False)
        else:
            return ToolResult(ok=False, tool="set_vehicle_seat", error="action must be enter or exit")
    except vehicle_sessions.VehicleError as exc:
        db.rollback()
        return ToolResult(ok=False, tool="set_vehicle_seat", error=exc.detail)
    return ToolResult(ok=True, tool="set_vehicle_seat", data=result)


async def _tool_get_daily_briefing(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from . import briefing as luna_briefing
    briefing = luna_briefing.build_briefing(db, user_id)
    return ToolResult(
        ok=True,
        tool="get_daily_briefing",
        data={
            "greeting": briefing["greeting"],
            "headline": briefing["headline"],
            "sections": [
                {"key": section["key"], "title": section["title"], "count": section["count"], "lines": section["lines"]}
                for section in briefing["sections"]
            ],
        },
    )


async def _tool_consult_agent(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from .. import agents
    name = args.get("agent")
    if not isinstance(name, str) or not name.strip():
        return ToolResult(ok=False, tool="consult_agent", error="agent is required")
    try:
        brief = await agents.build_brief(name, user_id, db, wya_token)
    except agents.AgentError as exc:
        return ToolResult(ok=False, tool="consult_agent", error=exc.detail)
    return ToolResult(
        ok=True,
        tool="consult_agent",
        data={
            "agent": brief["agent"],
            "highlights": brief["highlights"],
            "unavailable": brief["unavailable"],
        },
    )


async def _tool_get_destinations(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    """List known world destinations, optionally filtered by a free-text query."""
    from ..world import destinations
    query = str(args.get("query") or "").strip().lower()
    rows = []
    for info in destinations.list_destinations():
        if query and query not in info.name.lower() and query not in info.id.lower() and query not in info.category.lower():
            continue
        rows.append({
            "destination_id": info.id, "name": info.name, "kind": info.kind,
            "category": info.category, "access": info.access,
            "accessible": destinations.check_access(info, user_id),
        })
    return ToolResult(ok=True, tool="get_destinations", data={"destinations": rows, "total": len(rows)})


# State-changing tools require confirmation.

async def _tool_set_memory(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from .memory import MemoryCreateRequest, create_memory
    try:
        req = MemoryCreateRequest(**args)
    except ValidationError as exc:
        return ToolResult(ok=False, tool="set_memory", error=str(exc)[:160])
    if not req.approved:
        # Require explicit user approval before persisting a preference as fact.
        token = _register_confirmation(
            db, user_id, "set_memory", args,
            "Save this as a remembered preference? Luna will not remember it unless you confirm.",
        )
        return ToolResult(
            ok=True,
            tool="set_memory",
            confirmation_required=True,
            confirmation_token=token,
            confirmation_prompt="Save this as a remembered preference? Luna will not remember it unless you confirm.",
            data={"staged": args},
        )
    try:
        row = create_memory(db, user_id, req)
        return ToolResult(ok=True, tool="set_memory", data=row.model_dump())
    except Exception as exc:
        logger.warning("unexpected error in %s", "_tool_set_memory", exc_info=True)
        return ToolResult(ok=False, tool="set_memory", error=str(exc)[:160])


async def _tool_travel_to(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    """Record authoritative travel to a known destination and journey progress."""
    from ..world import destinations
    from ..world import objects as world_objects
    from ..world import sessions as world_sessions
    destination_id = str(args.get("destination_id") or "").strip()
    if not destination_id:
        return ToolResult(ok=False, tool="travel_to", error="destination_id is required")
    try:
        info = destinations.require(destination_id)
    except destinations.UnknownDestination:
        return ToolResult(ok=False, tool="travel_to", error=f"Unknown destination: {destination_id}")
    if not destinations.check_access(info, user_id):
        return ToolResult(ok=False, tool="travel_to", error="That destination is not accessible right now")
    try:
        session = world_sessions.record_entry(
            db, user_id, info.id, commit=False,
            idempotency_key=args.get("idempotency_key") if isinstance(args.get("idempotency_key"), str) else None,
        )
        visit = world_objects.record_destination_visit(
            db, user_id, info.id, info.category, commit=False,
        )
        stages = world_sessions.advance_journey(
            db, user_id, "destination.entered", source_event="luna_travel",
            context={"destinationKind": info.kind, "destinationId": info.id},
            commit=False,
        )
        db.commit()
    except Exception as exc:  # noqa: BLE001 - surface a tool error instead of crashing the turn
        db.rollback()
        return ToolResult(ok=False, tool="travel_to", error=str(exc)[:160])
    return ToolResult(
        ok=True,
        tool="travel_to",
        data={
            "destination": {"destination_id": info.id, "name": info.name, "kind": info.kind, "category": info.category},
            "session": session,
            "visit": visit,
            "journey_stages_completed": stages,
        },
    )


async def _tool_interact_with_object(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    """Apply a validated interaction to a persistent world object."""
    from ..world import objects as world_objects
    object_key = str(args.get("object_key") or "").strip()
    kind = str(args.get("kind") or "").strip().lower()
    action = str(args.get("action") or "").strip().lower()
    if not object_key or not kind or not action:
        return ToolResult(ok=False, tool="interact_with_object", error="object_key, kind and action are required")
    payload = args.get("payload") if isinstance(args.get("payload"), dict) else None
    try:
        result = world_objects.interact(
            db, user_id, object_key, kind, action,
            location_id=str(args.get("location_id") or "home")[:80],
            payload=payload,
            shared=bool(args.get("shared")) and str(args.get("location_id") or "home") != "home",
        )
    except world_objects.WorldObjectError as exc:
        db.rollback()
        return ToolResult(ok=False, tool="interact_with_object", error=exc.detail)
    except Exception as exc:  # noqa: BLE001 - surface a tool error instead of crashing the turn
        db.rollback()
        return ToolResult(ok=False, tool="interact_with_object", error=str(exc)[:160])
    return ToolResult(ok=True, tool="interact_with_object", data=result)


# ── Outfit upload tool ──────────────────────────────────────────────────

async def _tool_outfit_upload(
    user_id: str, db, args: dict[str, Any], wya_token: Optional[str]
) -> ToolResult:
    """Upload an outfit image through Luna and save it to the user's WYA wardrobe.

    The workflow:
    1. User provides an image (base64 or URL).
    2. Luna assists with garment identification (category, colour, type).
    3. User can correct detected metadata.
    4. Garment is saved to the user's WYA wardrobe.
    5. Garment becomes available in the ORVYNE 3D wardrobe.

    Supports tops, bottoms, dresses, outerwear and other currently supported
    garment categories. If image analysis is unavailable, allows manual
    metadata entry. The original image is preserved.
    """
    image_data = args.get("image_data")
    image_type = args.get("image_type", "base64")  # "base64" or "url"
    category = args.get("category")  # user-corrected category
    colour = args.get("colour")  # user-corrected colour
    args.get("garment_type")  # user-corrected type

    if not image_data:
        return ToolResult(ok=False, tool="outfit_upload", error="Image data is required")

    # Use WYA service to classify the garment if image analysis is available
    # and the WYA service is reachable. Otherwise fall back to manual metadata.
    garment_metadata: dict[str, Any] = {}

    if wya_token:
        try:
            from ..services.wya_service import get_wya_service
            svc = get_wya_service()
            # Try to classify the garment using WYA's fabric/colour/classification
            # If the service doesn't support image classification, it will return
            # an error that we gracefully fall back from.
            classification = await svc.scan_fabric(wya_token, image_data)
            garment_metadata = {
                "category": classification.get("category", category or "top"),
                "colour": classification.get("colour", colour),
                "fabric": classification.get("fabric"),
                "pattern": classification.get("pattern"),
                "material": classification.get("material"),
            }
        except Exception:
            # WYA service unavailable or image classification not supported;
            # fall back to user-provided or default metadata
            logger.warning("unexpected error in %s", "_tool_outfit_upload", exc_info=True)
            pass

    # Build garment metadata from user corrections or defaults
    final_category = category or garment_metadata.get("category", "top")
    final_colour = colour or garment_metadata.get("colour")
    final_fabric = garment_metadata.get("fabric")
    final_pattern = garment_metadata.get("pattern")
    final_material = garment_metadata.get("material")

    # Save garment to WYA wardrobe via the WYA service
    saved_garment: dict[str, Any] = {}
    if wya_token:
        try:
            from ..services.wya_service import get_wya_service
            svc = get_wya_service()
            # Use WYA's add_wardrobe_item endpoint: POST /api/wardrobe with form data
            # Fields: name (required), category (required), color, fabric, image_url, price, brand, sustainability_score
            # WYA's wardrobe endpoint takes form fields (no file upload); the
            # image is kept as its data/URL string so it is actually preserved.
            form_data = {
                'name': final_category or 'Garment',
                'category': final_category or 'top',
                'color': final_colour or '',
                'fabric': final_fabric or '',
                'image_url': image_data if image_type in ('url', 'base64') else '',
                'price': 0.0,
                'brand': 'Luna Upload',
                'sustainability_score': 0,
            }
            resp = await svc.client.post(
                f"{svc.base_url}/api/wardrobe",
                data=form_data,
                headers={"Authorization": f"Bearer {wya_token}"},
            )
            resp.raise_for_status()
            saved_garment = resp.json()
        except Exception as e:
            # If WYA service fails, return an error - do not persist to local memory
            logger.warning("unexpected error in %s", "_tool_outfit_upload", exc_info=True)
            return ToolResult(
                ok=False,
                tool="outfit_upload",
                error=f"WYA wardrobe save failed: {str(e)[:120]}",
            )

    # Mirror the WYA save into the unified inventory (best-effort compensation:
    # if the mirror fails, remove the WYA garment so the two stores cannot
    # silently disagree about ownership).
    if saved_garment:
        try:
            from ..services import inventory_service
            inventory_service.record_wya_garment(
                db, user_id, saved_garment,
                category=final_category or "", name=str(saved_garment.get("name") or final_category or "Wardrobe piece"),
                color=final_colour or "", fabric=final_fabric or "", commit=True,
            )
        except Exception as exc:
            logger.warning("unexpected error in %s", "_tool_outfit_upload", exc_info=True)
            db.rollback()
            try:
                from ..services.wya_service import get_wya_service
                wya_item_id = str(saved_garment.get("item_id") or "")
                if wya_token and wya_item_id:
                    await get_wya_service().delete_wardrobe_item(wya_token, wya_item_id)
            except Exception:
                logger.warning("unexpected error in %s", "_tool_outfit_upload", exc_info=True)
                pass  # surfaced below via the error result
            return ToolResult(
                ok=False,
                tool="outfit_upload",
                error=f"Garment was saved but could not be recorded in your inventory and was removed: {str(exc)[:120]}",
            )

    # Create a garment representation in the local database
    from .memory import MemoryCreateRequest, create_memory
    memo_content = json.dumps({
        "category": final_category,
        "colour": final_colour,
        "fabric": final_fabric,
        "pattern": final_pattern,
        "material": final_material,
        "saved_from": "luna_upload",
    })

    try:
        memo_req = MemoryCreateRequest(
            category="long_term",
            content=memo_content,
            source="luna",
            confidence="high",
            importance=8,
            approved=True,
        )
        memo = create_memory(db, user_id, memo_req)
        garment_id = memo.memory_id
    except Exception:
        logger.warning("unexpected error in %s", "_tool_outfit_upload", exc_info=True)
        garment_id = None

    if saved_garment:
        try:
            inventory_service.record_wya_garment(
                db, user_id,
                {
                    **saved_garment,
                    "item_id": saved_garment.get("item_id")
                    or saved_garment.get("garment_id")
                    or saved_garment.get("id"),
                },
                category=final_category or "",
                name=str(saved_garment.get("name") or final_category or "Garment"),
                color=str(final_colour or ""),
                fabric=str(final_fabric or ""),
                commit=True,
            )
        except Exception:
            # The WYA wardrobe is saved; the mirror reconciles on next browse.
            logger.warning("unexpected error in %s", "_tool_outfit_upload", exc_info=True)
            pass

    # Return the saved garment information
    result_data: dict[str, Any] = {
        "garment_id": garment_id,
        "category": final_category,
        "colour": final_colour,
        # The image is preserved only when WYA stored the image_url.
        "image_preserved": bool(saved_garment) and image_type in ('url', 'base64'),
    }
    if saved_garment:
        result_data["wya_garment_id"] = saved_garment.get("garment_id")
        result_data["wya_item_id"] = saved_garment.get("item_id")
        result_data["wya_name"] = saved_garment.get("name")

    if not saved_garment and garment_id is None:
        return ToolResult(ok=False, tool="outfit_upload", error="Garment could not be saved to the wardrobe or memory")

    return ToolResult(
        ok=True,
        tool="outfit_upload",
        data=result_data,
    )

# ── Game-state action tools ─────────────────────────────────────────────

_OUTFIT_SLOTS = {
    "top", "outer", "dress", "bottom", "shoes", "bag",
    "necklace", "ring", "earrings", "bracelet", "watch",
}
_SLOT_BY_CATEGORY = {
    "top": "top", "shirt": "top", "blouse": "top", "knitwear": "top",
    "outer": "outer", "outerwear": "outer", "jacket": "outer", "coat": "outer",
    "dress": "dress", "bottom": "bottom", "trousers": "bottom", "skirt": "bottom",
    "shoes": "shoes", "bag": "bag", "necklace": "necklace", "ring": "ring",
    "earrings": "earrings", "bracelet": "bracelet", "watch": "watch",
}


def _saved_look_items(db, user_id: str, look_id: str) -> tuple[list[dict[str, Any]], str | None]:
    """Read one saved complete look and return its raw item list."""
    saves = db.query(database.OutfitSaves).filter_by(user_id=user_id).all()
    for save in saves:
        raw = getattr(save, "items_json", None)
        parsed: Any = []
        if raw:
            try:
                parsed = json.loads(raw)
            except (TypeError, json.JSONDecodeError):
                parsed = []
        stored_id = parsed.get("look_id") if isinstance(parsed, dict) else None
        name = getattr(save, "outfit_name", "") or ""
        candidate = stored_id or (name[13:] if name.startswith("Saved Look - ") else f"legacy-{getattr(save, 'id', 0)}")
        if candidate != look_id:
            continue
        items = parsed.get("items") if isinstance(parsed, dict) else parsed
        return (items if isinstance(items, list) else []), candidate
    return [], None


def _equipped_rows(user_id: str, raw_items: Any, look_id: str | None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen_slots: set[str] = set()
    for raw in raw_items if isinstance(raw_items, list) else []:
        if not isinstance(raw, dict):
            continue
        kind = str(raw.get("kind") or "").strip().lower()
        category = str(raw.get("category") or "").strip().lower()
        slot = str(raw.get("slot") or "").strip().lower()
        if slot not in _OUTFIT_SLOTS:
            slot = _SLOT_BY_CATEGORY.get(category, "")
        if slot not in _OUTFIT_SLOTS or slot in seen_slots:
            continue
        seen_slots.add(slot)
        metadata = raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {}
        source = str(raw.get("source") or "").strip().lower()
        if not source:
            source = "velaris" if kind == "velaris_design" else "wya" if kind in ("wya_garment", "garment") else "custom"
        item_id = raw.get("item_id") or raw.get("design_id") or raw.get("garment_id") or raw.get("id") or f"{slot}-{len(rows)}"
        rows.append({
            "slot": slot,
            "source": source[:32],
            "item_id": str(item_id)[:255],
            "name": str(raw.get("name") or raw.get("title") or slot)[:255],
            "category": str(raw.get("category") or slot)[:100],
            "color": (str(raw.get("color") or raw.get("colour"))[:100] if raw.get("color") or raw.get("colour") else None),
            "preview_url": raw.get("image_url") or raw.get("preview_url") or raw.get("url"),
            "asset_url": raw.get("asset_url") or raw.get("glb_url"),
            "metadata": {**metadata, "equipped_by": "luna", **({"look_id": look_id} if look_id else {})},
        })
    return rows


async def _tool_wear_outfit(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    """Put a saved look (or explicit items) on the shared avatar."""
    look_id = args.get("look_id") if isinstance(args.get("look_id"), str) else None
    raw_items = args.get("items")
    resolved_look = None
    if not isinstance(raw_items, list) or not raw_items:
        if not look_id:
            return ToolResult(ok=False, tool="wear_outfit", error="Provide a saved look_id or a list of outfit items")
        raw_items, resolved_look = _saved_look_items(db, user_id, look_id)
        if not raw_items:
            return ToolResult(ok=False, tool="wear_outfit", error="Saved look was not found")
    rows = _equipped_rows(user_id, raw_items, resolved_look or look_id)
    if not rows:
        return ToolResult(ok=False, tool="wear_outfit", error="None of those items are wearable avatar slots")
    try:
        # Preserve the same ownership rule as PUT /api/identity/outfit: a
        # VELARIS catalogue piece can only be worn by its owner.
        from .. import velaris_catalogue
        velaris_catalogue.assert_catalogue_ownership(
            db, user_id, [{**row, "metadata": row["metadata"]} for row in rows]
        )
        # Same unified-inventory gate as PUT /api/identity/outfit: Luna must
        # not dress the avatar in gateway items the user does not own.
        from ..services import inventory_service
        inventory_service.assert_gateway_ownership(db, user_id, rows)
    except Exception:
        logger.warning("unexpected error in %s", "_tool_wear_outfit", exc_info=True)
        db.rollback()
        return ToolResult(ok=False, tool="wear_outfit", error="That jewellery is not owned by this user")
    try:
        db.query(database.AvatarEquippedItems).filter_by(user_id=user_id).delete(synchronize_session=False)
        for row in rows:
            values = dict(row)
            detail = values.pop("metadata")
            db.add(database.AvatarEquippedItems(user_id=user_id, detail=detail, **values))
        db.commit()
        return ToolResult(
            ok=True,
            tool="wear_outfit",
            data={"look_id": resolved_look or look_id, "items": rows, "worn_count": len(rows)},
        )
    except Exception as exc:
        logger.warning("unexpected error in %s", "_tool_wear_outfit", exc_info=True)
        db.rollback()
        return ToolResult(ok=False, tool="wear_outfit", error=str(exc)[:160])


async def _tool_place_furniture(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    """Place validated furniture in the user's own home build."""
    from ..home import build as home_build
    raw = args.get("items")
    if not isinstance(raw, list) or not raw:
        single = {key: args.get(key) for key in ("id", "kind", "room_id", "x", "z", "rotation", "color", "product_id", "item_id") if key in args}
        raw = [single] if single.get("kind") else []
    cleaned = home_build._clean_furniture(raw)
    if not cleaned:
        return ToolResult(ok=False, tool="place_furniture", error="No valid furniture placement was supplied")
    try:
        row = home_build._state_row(db, user_id)
        existing = list(row.furniture or [])
        # Same ownership gate as HTTP furniture saves for newly placed or
        # modified purchasable/crafted pieces.
        from ..services import inventory_service
        existing_by_id = {
            str(item.get("id") or ""): item
            for item in existing
            if isinstance(item, dict)
        }
        to_gate = []
        for item in cleaned:
            previous = existing_by_id.get(str(item.get("id") or ""))
            if (
                previous is None
                or str(previous.get("kind") or "") != str(item.get("kind") or "")
                or str(previous.get("product_id") or "") != str(item.get("product_id") or "")
            ):
                to_gate.append(item)
        inventory_service.assert_furniture_ownership(db, user_id, to_gate)
        # Match the HTTP furniture gate: crafted-only pieces need unified
        # ownership; a mall reference is not a substitute.
        for item in to_gate:
            inventory_service.assert_crafted_furniture_ownership(
                db, user_id, item.get("kind")
            )
        row.furniture = (existing + cleaned)[-60:]
        payload = home_build._payload(row)
        db.commit()
        return ToolResult(
            ok=True,
            tool="place_furniture",
            data={"placed": cleaned, "furniture": row.furniture, "harmony": payload.get("harmony")},
        )
    except Exception as exc:
        logger.warning("unexpected error in %s", "_tool_place_furniture", exc_info=True)
        db.rollback()
        return ToolResult(ok=False, tool="place_furniture", error=str(exc)[:160])


async def _tool_style_home(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    """Apply paint, floor or lighting choices to the user's home."""
    from ..home import build as home_build
    wall_colors = args.get("wall_colors") if isinstance(args.get("wall_colors"), dict) else None
    floor_style = args.get("floor_style") if isinstance(args.get("floor_style"), str) else None
    lighting = args.get("lighting") if isinstance(args.get("lighting"), str) else None
    if wall_colors is None and floor_style is None and lighting is None:
        return ToolResult(ok=False, tool="style_home", error="Provide wall_colors, floor_style or lighting")
    try:
        row = home_build._state_row(db, user_id)
        if wall_colors:
            row.wall_colors = {str(k)[:40]: str(v)[:16] for k, v in list(wall_colors.items())[:24]}
            for room in row.rooms or []:
                if room.get("id") in row.wall_colors:
                    room["wallColor"] = row.wall_colors[room["id"]]
            row.rooms = row.rooms
        if floor_style:
            row.floor_style = floor_style if floor_style in home_build.FLOOR_STYLES else "wood"
        if lighting:
            row.lighting = lighting if lighting in home_build.LIGHTING_PRESETS else "warm"
        payload = home_build._payload(row)
        db.commit()
        return ToolResult(
            ok=True,
            tool="style_home",
            data={
                "wall_colors": row.wall_colors,
                "floor_style": row.floor_style,
                "lighting": row.lighting,
                "harmony": payload.get("harmony"),
            },
        )
    except Exception as exc:
        logger.warning("unexpected error in %s", "_tool_style_home", exc_info=True)
        db.rollback()
        return ToolResult(ok=False, tool="style_home", error=str(exc)[:160])


async def _tool_get_shop(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    """Read the mall catalogue and the user's credits/owned items."""
    from .. import mall
    category = str(args.get("category") or "").strip().lower()
    query = str(args.get("query") or "").strip().lower()
    products = []
    for product in mall.PRODUCTS.values():
        if category and str(product.get("category") or "").lower() != category:
            continue
        if query and query not in product["name"].lower() and query not in product.get("description", "").lower():
            continue
        products.append({
            "product_id": product["id"],
            "store_id": product["storeId"],
            "name": product["name"],
            "price": product["price"],
            "category": product.get("category"),
            "subcategory": product.get("subcategory"),
            "colors": product.get("colors", []),
            "sizes": product.get("sizes", []),
        })
    wallet = mall.get_wallet(db, user_id)
    db.commit()
    return ToolResult(
        ok=True,
        tool="get_shop",
        data={"products": products[:40], "total": len(products), "wallet": wallet},
    )


async def _tool_buy_item(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    """Buy catalogue items with in-world ORVYNE credits (never real money)."""
    from .. import mall
    raw_items = args.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raw_items = [{
            "product_id": args.get("product_id"),
            "qty": args.get("qty", args.get("quantity", 1)),
        }] if args.get("product_id") else []
    if not raw_items:
        return ToolResult(ok=False, tool="buy_item", error="Provide product_id/qty or an items list")
    first = raw_items[0] if isinstance(raw_items[0], dict) else {}
    product = mall.PRODUCTS.get(str(first.get("product_id") or ""))
    if product is None:
        return ToolResult(ok=False, tool="buy_item", error="That product is not sold in ORVYNE")
    store_id = product["storeId"]
    idempotency_key = args.get("idempotency_key") if isinstance(args.get("idempotency_key"), str) else None
    try:
        result = mall.purchase(db, user_id, store_id, raw_items, idempotency_key=idempotency_key)
        return ToolResult(ok=True, tool="buy_item", data=result)
    except mall.MallError as exc:
        return ToolResult(ok=False, tool="buy_item", error=exc.detail)
    except Exception as exc:
        logger.warning("unexpected error in %s", "_tool_buy_item", exc_info=True)
        db.rollback()
        return ToolResult(ok=False, tool="buy_item", error=str(exc)[:160])


# ── Registry ───────────────────────────────────────────────────────────

ToolHandler = Callable[[str, Any, dict[str, Any], Optional[str]], Any]


@dataclass
class ToolEntry:
    spec: ToolSpec
    handler: ToolHandler


TOOL_REGISTRY: dict[str, ToolEntry] = {}


def register_tool(name: str, spec: ToolSpec, handler: ToolHandler) -> None:
    TOOL_REGISTRY[name] = ToolEntry(spec=spec, handler=handler)


def list_tools() -> list[ToolSpec]:
    return [entry.spec for entry in TOOL_REGISTRY.values()]


def get_tool(name: str) -> Optional[ToolEntry]:
    return TOOL_REGISTRY.get(name)


# ── Register built-in read-only tools ──────────────────────────────────

_read_only_tools = [
    (
        "get_wardrobe",
        ToolSpec(
            name="get_wardrobe",
            description="Retrieve the authenticated user's WYA wardrobe garments, saved outfits and style preferences.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            permission=ToolPermission.READ_ONLY,
            category="wardrobe",
        ),
        _tool_get_wardrobe,
    ),
    (
        "get_home",
        ToolSpec(
            name="get_home",
            description="Retrieve the user's home: current room, room functions and saved furniture placements.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            permission=ToolPermission.READ_ONLY,
            category="home",
        ),
        _tool_get_home,
    ),
    (
        "get_world",
        ToolSpec(
            name="get_world",
            description="Retrieve the user's world state: location, room, weather, simulated time and season.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            permission=ToolPermission.READ_ONLY,
            category="world",
        ),
        _tool_get_world,
    ),
    (
        "get_inventory",
        ToolSpec(
            name="get_inventory",
            description="Retrieve the user's inventory and nearby NPC interactions.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            permission=ToolPermission.READ_ONLY,
            category="inventory",
        ),
        _tool_get_inventory,
    ),
    (
        "get_destinations",
        ToolSpec(
            name="get_destinations",
            description="List known ORVYNE destinations (venues, districts, home) with kind, category and access.",
            input_schema={
                "type": "object",
                "properties": {"query": {"type": "string", "maxLength": 80}},
                "additionalProperties": False,
            },
            permission=ToolPermission.READ_ONLY,
            category="world",
        ),
        _tool_get_destinations,
    ),
    (
        "get_npc",
        ToolSpec(
            name="get_npc",
            description="Retrieve a recorded conversation history with a specific inhabitant (saved history, not autonomous NPC intelligence).",
            input_schema={
                "type": "object",
                "properties": {"npc_id": {"type": "string", "description": "The inhabitant id"}},
                "required": ["npc_id"],
                "additionalProperties": False,
            },
            permission=ToolPermission.READ_ONLY,
            category="npc",
        ),
        _tool_get_npc,
    ),
    (
        "get_jewellery",
        ToolSpec(
            name="get_jewellery",
            description="Retrieve the user's saved VELARIS jewellery designs and equipped jewellery items.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            permission=ToolPermission.READ_ONLY,
            category="jewellery",
        ),
        _tool_get_jewellery,
    ),
    (
        "get_tryon",
        ToolSpec(
            name="get_tryon",
            description="Retrieve the current TryOn fitting preview and selected garment (image-based preview, not 3D cloth simulation).",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            permission=ToolPermission.READ_ONLY,
            category="tryon",
        ),
        _tool_get_tryon,
    ),
    (
        "get_memory",
        ToolSpec(
            name="get_memory",
            description="Retrieve the user's personal memories, ranked by relevance when a query is provided.",
            input_schema={
                "type": "object",
                "properties": {
                    "category": {"type": "string", "enum": ["short_term", "long_term", "episodic"]},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 50},
                    "query": {"type": "string", "description": "What to recall (keywords/topic)."},
                },
                "additionalProperties": False,
            },
            permission=ToolPermission.READ_ONLY,
            category="memory",
        ),
        _tool_get_memory,
    ),
    (
        "get_looks",
        ToolSpec(
            name="get_looks",
            description="Retrieve the user's saved complete looks from the gateway look store.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            permission=ToolPermission.READ_ONLY,
            category="wardrobe",
        ),
        _tool_get_looks,
    ),
    (
        "get_shop",
        ToolSpec(
            name="get_shop",
            description="Retrieve mall products plus the authenticated user's ORVYNE credits, stock and owned items for shopping advice.",
            input_schema={
                "type": "object",
                "properties": {
                    "category": {"type": "string", "maxLength": 60},
                    "query": {"type": "string", "maxLength": 80},
                },
                "additionalProperties": False,
            },
            permission=ToolPermission.READ_ONLY,
            category="inventory",
        ),
        _tool_get_shop,
    ),
    (
        "get_pets",
        ToolSpec(
            name="get_pets",
            description="Retrieve the user's adopted pets with their needs, mood and care cooldowns.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            permission=ToolPermission.READ_ONLY,
            category="home",
        ),
        _tool_get_pets,
    ),
    (
        "get_reminders",
        ToolSpec(
            name="get_reminders",
            description="Retrieve the user's pending personal reminders with due times.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            permission=ToolPermission.READ_ONLY,
            category="memory",
        ),
        _tool_get_reminders,
    ),
    (
        "get_recent_memories",
        ToolSpec(
            name="get_recent_memories",
            description="Retrieve a short recent slice of the user's personal ORVYNE timeline (activities, captures, purchases, pets, reminders, achievements).",
            input_schema={
                "type": "object",
                "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 8}},
                "additionalProperties": False,
            },
            permission=ToolPermission.READ_ONLY,
            category="memory",
        ),
        _tool_get_recent_memories,
    ),
    (
        "get_careers",
        ToolSpec(
            name="get_careers",
            description="Retrieve the user's career levels, skills and active career projects.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            permission=ToolPermission.READ_ONLY,
            category="home",
        ),
        _tool_get_careers,
    ),
    (
        "get_reputation",
        ToolSpec(
            name="get_reputation",
            description="Retrieve the user's cross-system reputation score, tier progression, breakdown, unlocked perks and leaderboard rank.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            permission=ToolPermission.READ_ONLY,
            category="economy",
        ),
        _tool_get_reputation,
    ),
    (
        "get_my_businesses",
        ToolSpec(
            name="get_my_businesses",
            description="Retrieve boutiques the user owns or partners in, including role, revenue share, stock, sales and reputation perks.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            permission=ToolPermission.READ_ONLY,
            category="economy",
        ),
        _tool_get_my_businesses,
    ),
    (
        "get_production",
        ToolSpec(
            name="get_production",
            description="Retrieve the user's fashion studio production orders with status, progress, materials and due day.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            permission=ToolPermission.READ_ONLY,
            category="economy",
        ),
        _tool_get_production,
    ),
    (
        "get_npc_businesses",
        ToolSpec(
            name="get_npc_businesses",
            description="List NPC-owned businesses with owner, kind, reputation, stock, shop wallet and patronage totals.",
            input_schema={
                "type": "object",
                "properties": {"query": {"type": "string", "maxLength": 80}},
                "additionalProperties": False,
            },
            permission=ToolPermission.READ_ONLY,
            category="economy",
        ),
        _tool_get_npc_businesses,
    ),
    (
        "get_vehicle",
        ToolSpec(
            name="get_vehicle",
            description="Read the user's personal cruiser state and the shared world vehicle fleet with seats and occupants.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            permission=ToolPermission.READ_ONLY,
            category="world",
        ),
        _tool_get_vehicle,
    ),
    (
        "get_daily_briefing",
        ToolSpec(
            name="get_daily_briefing",
            description="Summarise the user's reminders, companions, career projects, community duties and recent memories.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            permission=ToolPermission.READ_ONLY,
            category="memory",
        ),
        _tool_get_daily_briefing,
    ),
    (
        "reconcile_state",
        ToolSpec(
            name="reconcile_state",
            description="Safely reconcile cross-service inventory/ownership/purchase/wardrobe drift for the current user. Repairs only missing/unlinked records; does not buy items.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            permission=ToolPermission.READ_ONLY,
            category="inventory",
        ),
        _tool_reconcile_state,
    ),
    (
        "consult_agent",
        ToolSpec(
            name="consult_agent",
            description="Ask one specialised ORVYNE agent (fashion, architecture, jewellery, world, organiser) for a brief built from the user's authorised context.",
            input_schema={
                "type": "object",
                "properties": {"agent": {"type": "string", "minLength": 1, "maxLength": 40}},
                "required": ["agent"],
                "additionalProperties": False,
            },
            permission=ToolPermission.READ_ONLY,
            category="home",
        ),
        _tool_consult_agent,
    ),
]

_state_changing_tools = [
    (
        "set_memory",
        ToolSpec(
            name="set_memory",
            description="Record a user-approved preference or fact as personal memory. Requires explicit confirmation before persisting.",
            input_schema={
                "type": "object",
                "properties": {
                    "category": {"type": "string", "enum": ["short_term", "long_term", "episodic"], "default": "long_term"},
                    "content": {"type": "string", "minLength": 1, "maxLength": 2000},
                    "source": {"type": "string", "maxLength": 120},
                    "confidence": {"type": "string", "enum": ["low", "medium", "high"], "default": "medium"},
                    "importance": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5},
                    "approved": {"type": "boolean", "default": False},
                },
                "required": ["content"],
                "additionalProperties": False,
            },
            permission=ToolPermission.CONFIRMATION_REQUIRED,
            category="memory",
        ),
        _tool_set_memory,
    ),
    (
        "wear_outfit",
        ToolSpec(
            name="wear_outfit",
            description="Put a saved complete look or explicit outfit items on the shared avatar. Requires confirmation.",
            input_schema={
                "type": "object",
                "properties": {
                    "look_id": {"type": "string", "maxLength": 255},
                    "items": {"type": "array", "maxItems": 20, "items": {"type": "object"}},
                },
                "additionalProperties": False,
            },
            permission=ToolPermission.CONFIRMATION_REQUIRED,
            category="wardrobe",
        ),
        _tool_wear_outfit,
    ),
    (
        "place_furniture",
        ToolSpec(
            name="place_furniture",
            description="Place one or more validated furniture pieces in the user's home. Requires confirmation.",
            input_schema={
                "type": "object",
                "properties": {
                    "items": {"type": "array", "maxItems": 20, "items": {"type": "object"}},
                    "id": {"type": "string", "maxLength": 80},
                    "kind": {"type": "string", "maxLength": 30},
                    "room_id": {"type": "string", "maxLength": 40},
                    "x": {"type": "number"},
                    "z": {"type": "number"},
                    "rotation": {"type": "number"},
                    "color": {"type": "string", "maxLength": 16},
                    "product_id": {"type": "string", "maxLength": 120},
                    "item_id": {"type": "string", "maxLength": 120},
                },
                "additionalProperties": False,
            },
            permission=ToolPermission.CONFIRMATION_REQUIRED,
            category="home",
        ),
        _tool_place_furniture,
    ),
    (
        "style_home",
        ToolSpec(
            name="style_home",
            description="Apply paint, floor and lighting choices to the user's home. Requires confirmation.",
            input_schema={
                "type": "object",
                "properties": {
                    "wall_colors": {"type": "object"},
                    "floor_style": {"type": "string", "enum": ["wood", "tile", "carpet"]},
                    "lighting": {"type": "string", "enum": ["warm", "bright", "romantic", "studio"]},
                },
                "additionalProperties": False,
            },
            permission=ToolPermission.CONFIRMATION_REQUIRED,
            category="home",
        ),
        _tool_style_home,
    ),
    (
        "buy_item",
        ToolSpec(
            name="buy_item",
            description="Buy mall products with in-world ORVYNE credits. Never charges real money. Requires confirmation.",
            input_schema={
                "type": "object",
                "properties": {
                    "product_id": {"type": "string", "maxLength": 120},
                    "qty": {"type": "integer", "minimum": 1, "maximum": 99},
                    "quantity": {"type": "integer", "minimum": 1, "maximum": 99},
                    "items": {"type": "array", "maxItems": 20, "items": {"type": "object"}},
                    "idempotency_key": {"type": "string", "maxLength": 128},
                },
                "additionalProperties": False,
            },
            permission=ToolPermission.CONFIRMATION_REQUIRED,
            category="inventory",
        ),
        _tool_buy_item,
    ),
    (
        "outfit_upload",
        ToolSpec(
            name="outfit_upload",
            description="Upload an outfit image through Luna and save it to the user's WYA wardrobe.",
            input_schema={
                "type": "object",
                "properties": {
                    "image_data": {"type": "string", "minLength": 1},
                    "image_type": {"type": "string", "enum": ["base64", "url"], "default": "base64"},
                    "category": {"type": "string", "enum": ["top", "bottom", "dress", "outerwear", "accessory"], "default": "top"},
                    "colour": {"type": "string", "maxLength": 50},
                    "garment_type": {"type": "string", "maxLength": 100},
                },
                "required": ["image_data"],
                "additionalProperties": False,
            },
            permission=ToolPermission.CONFIRMATION_REQUIRED,
            category="wardrobe",
        ),
        _tool_outfit_upload,
    ),
    (
        "patronize_npc_business",
        ToolSpec(
            name="patronize_npc_business",
            description="Spend ORV at an NPC-owned business, raising its standing and your relationship with the owner. Requires confirmation.",
            input_schema={
                "type": "object",
                "properties": {
                    "npc_id": {"type": "string", "minLength": 1, "maxLength": 80},
                    "amount": {"type": "integer", "minimum": 1, "maximum": 500},
                    "idempotency_key": {"type": "string", "maxLength": 80},
                },
                "required": ["npc_id", "amount"],
                "additionalProperties": False,
            },
            permission=ToolPermission.CONFIRMATION_REQUIRED,
            category="economy",
        ),
        _tool_patronize_npc_business,
    ),
    (
        "set_vehicle_seat",
        ToolSpec(
            name="set_vehicle_seat",
            description="Enter or leave a seat in a shared world vehicle. Requires confirmation.",
            input_schema={
                "type": "object",
                "properties": {
                    "vehicle_id": {"type": "string", "minLength": 1, "maxLength": 64},
                    "action": {"type": "string", "enum": ["enter", "exit"]},
                },
                "required": ["vehicle_id"],
                "additionalProperties": False,
            },
            permission=ToolPermission.CONFIRMATION_REQUIRED,
            category="world",
        ),
        _tool_set_vehicle_seat,
    ),
    (
        "travel_to",
        ToolSpec(
            name="travel_to",
            description="Travel the player to a known ORVYNE destination, recording the visit and journey progress. Requires confirmation.",
            input_schema={
                "type": "object",
                "properties": {
                    "destination_id": {"type": "string", "minLength": 1, "maxLength": 80},
                    "idempotency_key": {"type": "string", "maxLength": 128},
                },
                "required": ["destination_id"],
                "additionalProperties": False,
            },
            permission=ToolPermission.CONFIRMATION_REQUIRED,
            category="world",
        ),
        _tool_travel_to,
    ),
    (
        "interact_with_object",
        ToolSpec(
            name="interact_with_object",
            description="Use or change a persistent world object (doors, elevators, lights, signs, benches, shared activities). Requires confirmation.",
            input_schema={
                "type": "object",
                "properties": {
                    "object_key": {"type": "string", "minLength": 1, "maxLength": 120},
                    "kind": {"type": "string", "minLength": 1, "maxLength": 40},
                    "action": {"type": "string", "minLength": 1, "maxLength": 40},
                    "location_id": {"type": "string", "maxLength": 80},
                    "shared": {"type": "boolean"},
                    "payload": {"type": "object"},
                },
                "required": ["object_key", "kind", "action"],
                "additionalProperties": False,
            },
            permission=ToolPermission.CONFIRMATION_REQUIRED,
            category="world",
        ),
        _tool_interact_with_object,
    ),
]

for name, spec, handler in _read_only_tools + _state_changing_tools:
    register_tool(name, spec, handler)


def _type_ok(expected: str, value: Any) -> bool:
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "null":
        return value is None
    return True


def validate_tool_args(schema: dict[str, Any], args: Any) -> list[str]:
    """Validate arguments against a tool's JSON-schema subset.

    Enforces required fields, declared types, enums and the length/bounds
    limits the schemas declare, and rejects undeclared fields when the schema
    is closed. Handlers must never receive unchecked shapes.
    """
    if not isinstance(args, dict):
        return ["Tool input must be an object"]
    errors: list[str] = []
    properties = schema.get("properties") or {}
    for field_name in schema.get("required", []):
        if field_name not in args:
            errors.append(f"Missing required input: {field_name}")
    if schema.get("additionalProperties") is False:
        for field_name in args:
            if field_name not in properties:
                errors.append(f"Unknown input: {field_name}")
    for field_name, value in args.items():
        rule = properties.get(field_name)
        if not isinstance(rule, dict):
            continue
        expected = rule.get("type")
        if isinstance(expected, str) and not _type_ok(expected, value):
            errors.append(f"{field_name} must be a {expected}")
            continue
        if "enum" in rule and value not in (rule.get("enum") or []):
            errors.append(f"{field_name} must be one of: {', '.join(map(str, rule['enum']))}")
        if isinstance(value, str):
            if "minLength" in rule and len(value) < int(rule["minLength"]):
                errors.append(f"{field_name} is too short")
            if "maxLength" in rule and len(value) > int(rule["maxLength"]):
                errors.append(f"{field_name} is too long")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if "minimum" in rule and value < rule["minimum"]:
                errors.append(f"{field_name} must be at least {rule['minimum']}")
            if "maximum" in rule and value > rule["maximum"]:
                errors.append(f"{field_name} must be at most {rule['maximum']}")
        if isinstance(value, list):
            if "minItems" in rule and len(value) < int(rule["minItems"]):
                errors.append(f"{field_name} needs at least {rule['minItems']} item(s)")
            if "maxItems" in rule and len(value) > int(rule["maxItems"]):
                errors.append(f"{field_name} has too many items")
        if isinstance(value, dict) and isinstance(rule.get("properties"), dict):
            errors.extend(
                f"{field_name}.{nested}" for nested in validate_tool_args(rule, value)
            )
    return errors


async def execute_tool(
    name: str,
    user_id: str,
    db,
    args: dict[str, Any],
    wya_token: Optional[str] = None,
    confirm_token: Optional[str] = None,
) -> ToolResult:
    """Execute a registered tool with ownership checks and confirmation handling."""
    entry = get_tool(name)
    if entry is None:
        return ToolResult(ok=False, tool=name, error=f"Unknown tool: {name}")

    spec = entry.spec

    # Ownership: every tool is user-scoped by the authenticated user_id; no
    # client-supplied user id is ever trusted.

    if spec.permission == ToolPermission.CONFIRMATION_REQUIRED:
        if spec.name == "set_memory":
            from .memory import is_memory_enabled
            if not is_memory_enabled(db, user_id):
                return ToolResult(ok=False, tool=name, error="Luna memory is disabled for this user")
        if confirm_token:
            entry_confirm = consume_confirmation(db, confirm_token, user_id, spec.name)
            if entry_confirm is None:
                return ToolResult(ok=False, tool=name, error="Invalid or expired confirmation token")
            args = dict(entry_confirm) if isinstance(entry_confirm, dict) else {}
            # If the tool schema has an 'approved' field, mark it as approved
            # since the confirmation token represents explicit user consent.
            if "approved" in spec.input_schema.get("properties", {}):
                args = {**args, "approved": True}
        else:
            token = _register_confirmation(db, user_id, name, args, spec.description)
            return ToolResult(
                ok=True,
                tool=name,
                confirmation_required=True,
                confirmation_token=token,
                confirmation_prompt=spec.description,
                data={"staged": args},
            )

    # Validate input schema on the (possibly confirmed) resolved args.
    errors = validate_tool_args(spec.input_schema, args)
    if errors:
        return ToolResult(ok=False, tool=name, error=errors[0])

    try:
        result = await entry.handler(user_id, db, args, wya_token)
        result.audited_by = user_id
        return result
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("unexpected error in %s", "execute_tool", exc_info=True)
        return ToolResult(ok=False, tool=name, error=str(exc)[:160])
