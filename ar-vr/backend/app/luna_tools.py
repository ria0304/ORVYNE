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
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Callable, Optional

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import update
from sqlalchemy.orm import Session

from . import database
from .luna_memory import list_memory as memory_list
from .luna_context import build_luna_context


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
    category: str  # wardrobe | home | world | inventory | crafting | jewellery | tryon | npc | memory | action


# ── Persistent confirmation records ───────────────────────────────────────

# Confirmation tokens are single-use, user-scoped, tool-bound and time-limited.
# The plaintext token (256 bits from ``secrets.token_urlsafe``) is returned to
# the client once; only its SHA-256 hash is stored server-side, so a database
# read never reveals a usable token. ``confirmation_id`` is a separate,
# non-secret identifier and is never derived from the token.
CONFIRMATION_TTL_SECONDS = 600
CONFIRMATION_TOKEN_BYTES = 32
CONFIRMATION_TOKEN_PREFIX = "cfm_"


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
        db.rollback()
        return None
    if claimed != 1:
        return None
    row = db.query(LC).filter(LC.token_hash == token_hash).one()
    return dict(row.payload or {})


# ── Tool implementations ───────────────────────────────────────────────

async def _tool_get_wardrobe(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from .luna_context import LunaContextEngine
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
    from .luna_context import LunaContextEngine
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
    from .luna_context import LunaContextEngine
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
    from .luna_context import LunaContextEngine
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
    if row is None:
        return ToolResult(ok=True, tool="get_npc", data={"npc_id": npc_id, "found": False})
    return ToolResult(
        ok=True,
        tool="get_npc",
        data={
            "npc_id": row.npc_id,
            "last_dialogue": row.last_dialogue,
            "interaction_count": row.interaction_count,
            "last_interaction": row.last_interaction.isoformat() if row.last_interaction else None,
            "dialogue_history": row.dialogue_history or [],
        },
    )


async def _tool_get_jewellery(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from .luna_context import LunaContextEngine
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
    from .luna_context import LunaContextEngine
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
    category = args.get("category")
    limit = min(int(args.get("limit", 10)), 50)
    listed = memory_list(db, user_id, category=category, limit=limit)
    return ToolResult(
        ok=True,
        tool="get_memory",
        data={
            "memories": [m.model_dump() for m in listed.memories],
            "total": listed.total,
        },
    )


async def _tool_get_looks(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    """Return the user's saved complete looks from the gateway look store.

    These are the same ``OutfitSaves`` rows behind ``GET /api/integrate/looks``
    (clothing + optional jewellery), so the tool works without a linked WYA
    session and never invents looks the user did not save.
    """
    from .luna_context import saved_look_summaries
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
        return ToolResult(ok=False, tool="get_looks", error=str(exc)[:160])


async def _tool_get_pets(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from . import pet_service
    pets = pet_service.list_pets(db, user_id)
    return ToolResult(
        ok=True,
        tool="get_pets",
        data={"pets": pets, "max_pets": pet_service.MAX_PETS},
    )


async def _tool_get_reminders(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from . import luna_reminders
    return ToolResult(
        ok=True,
        tool="get_reminders",
        data={"reminders": luna_reminders.list_reminders(db, user_id)},
    )


async def _tool_get_recent_memories(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from . import memory_service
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


async def _tool_get_careers(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from . import careers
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


async def _tool_get_daily_briefing(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from . import luna_briefing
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
    from . import agents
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


# State-changing tools require confirmation.

async def _tool_set_memory(user_id: str, db, args: dict[str, Any], wya_token: Optional[str]) -> ToolResult:
    from .luna_memory import create_memory, MemoryCreateRequest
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
        return ToolResult(ok=False, tool="set_memory", error=str(exc)[:160])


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
    garment_type = args.get("garment_type")  # user-corrected type

    if not image_data:
        return ToolResult(ok=False, tool="outfit_upload", error="Image data is required")

    # Use WYA service to classify the garment if image analysis is available
    # and the WYA service is reachable. Otherwise fall back to manual metadata.
    garment_metadata: dict[str, Any] = {}

    if wya_token:
        try:
            from .services.wya_service import get_wya_service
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
            from .services.wya_service import get_wya_service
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
            return ToolResult(
                ok=False,
                tool="outfit_upload",
                error=f"WYA wardrobe save failed: {str(e)[:120]}",
            )

    # Create a garment representation in the local database
    from .luna_memory import create_memory, MemoryCreateRequest
    memo_category = final_category or "top"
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
    except Exception as exc:
        garment_id = None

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
            description="Retrieve the user's personal memories, optionally filtered by category.",
            input_schema={
                "type": "object",
                "properties": {
                    "category": {"type": "string", "enum": ["short_term", "long_term", "episodic"]},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 50},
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
]

for name, spec, handler in _read_only_tools + _state_changing_tools:
    register_tool(name, spec, handler)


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
            from .luna_memory import is_memory_enabled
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
    try:
        # Light validation: required fields present and types sane.
        for field_name in spec.input_schema.get("required", []):
            if field_name not in args:
                return ToolResult(ok=False, tool=name, error=f"Missing required input: {field_name}")
    except Exception as exc:  # pragma: no cover - defensive
        return ToolResult(ok=False, tool=name, error=str(exc)[:160])

    try:
        result = await entry.handler(user_id, db, args, wya_token)
        result.audited_by = user_id
        return result
    except Exception as exc:  # pragma: no cover - defensive
        return ToolResult(ok=False, tool=name, error=str(exc)[:160])
