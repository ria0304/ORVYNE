"""Luna chat endpoints and orchestration helpers extracted from main.py."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from httpx import AsyncClient

from .. import config, database, metrics
from ..auth import get_current_user, get_wya_token
from ..gateway_helpers import _activity_dedupe, _record_activity
from ..luna import chat_actions as luna_chat_actions
from ..luna import context as luna_context
from ..luna import intent as luna_intent
from ..luna import memory as luna_memory
from ..luna import service as luna_service
from ..luna import tasks as luna_tasks
from ..luna import tools as luna_tools
from ..request_context import REQUEST_ID_HEADER, client_ip_var, get_request_id
from ..schemas import LunaChatBody, LunaTaskCreateBody, LunaTaskExecuteBody
from .wardrobe import _wya_call

router = APIRouter()

logger = logging.getLogger(__name__)

# ── Luna — AI fashion stylist chatbot ──────────────────────────────────────────


def _saved_look_summaries_for_luna(db: Any, user_id: str) -> list[Dict[str, Any]]:
    """Gateway saved-look summaries for the live Luna payload; never fatal."""
    try:
        from ..luna.context import saved_look_summaries
        return saved_look_summaries(db, user_id, 8)
    except Exception:
        logger.warning("unexpected error in %s", "_saved_look_summaries_for_luna", exc_info=True)
        return []


def _compact_world_awareness(ctx_dict: Dict[str, Any], memories: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Available context slices in a compact, provider-facing shape.

    Only slices that were actually retrieved are forwarded, so Luna can tell
    "no data" from "could not reach the service" and never invents either.
    """
    compact: Dict[str, Any] = {}
    for key in ("user", "world", "activity", "home", "wardrobe", "tryon", "jewellery", "core", "memory", "npc"):
        slice_data = ctx_dict.get(key) or {}
        if slice_data.get("status") == "available" and slice_data.get("value") is not None:
            compact[key] = slice_data["value"]
    if memories:
        compact["remembered"] = [
            {"content": str(entry.get("content") or "")[:160], "category": entry.get("category"), "importance": entry.get("importance")}
            for entry in memories[:8]
            if entry.get("content")
        ]
    return compact


def _luna_world_context(user_id: str) -> Dict[str, Any]:
    """Legacy world context snapshot (WYA-facing shape).

    Kept for backward compatibility with existing tests and the WYA Luna
    router's allowed context keys. Returns room, weather, time/season,
    inventory, equipped items, crafting and recent activity for the user.
    """
    db = database.get_db_session()
    try:
        player = db.query(database.PlayerState).filter_by(user_id=user_id).first()
        world = db.query(database.WorldStates).filter_by(user_id=user_id).first()
        companion = db.query(database.LunaState).filter_by(user_id=user_id).first()
        inventory = db.query(database.InventoryStates).filter_by(user_id=user_id).first()
        equipped = db.query(database.AvatarEquippedItems).filter_by(user_id=user_id).limit(12).all()
        jobs = db.query(database.CraftingJob).filter_by(user_id=user_id).order_by(database.CraftingJob.created_at.desc()).limit(6).all()
        activity = db.query(database.ActivityEvents).filter_by(user_id=user_id).order_by(database.ActivityEvents.created_at.desc()).limit(6).all()
        recent_luna = db.query(database.LunaMessage).filter_by(user_id=user_id).order_by(database.LunaMessage.id.desc()).limit(8).all()

        slots = inventory.slots if inventory is not None and isinstance(inventory.slots, list) else []
        inventory_items = []
        for entry in slots[:20]:
            if isinstance(entry, dict) and entry.get("label"):
                inventory_items.append({
                    "label": str(entry.get("label"))[:120],
                    "category": str(entry.get("category") or "materials")[:40],
                    "quantity": entry.get("quantity", 1),
                })

        return {
            "room": getattr(player, "current_room", None),
            "zone": getattr(companion, "zone", None),
            "weather": getattr(world, "weather", None),
            "time_of_day": getattr(world, "time_of_day", None),
            "season": getattr(world, "season", None),
            "inventory": inventory_items,
            "equipped": [
                {"slot": row.slot, "name": row.name, "category": row.category, "color": row.color}
                for row in equipped
            ],
            "saved_looks": [
                {
                    "name": look["name"],
                    "items": [item.get("name") for item in look["items"] if item.get("name")][:6],
                }
                for look in _saved_look_summaries_for_luna(db, user_id)
            ],
            "crafting": [
                {"recipe": row.recipe_id, "status": row.status, "output": row.output_item_id}
                for row in jobs
            ],
            "recent_activity": [row.kind for row in activity],
            "recent_messages": [{"role": row.role, "text": row.text} for row in reversed(recent_luna)],
        }
    finally:
        db.close()


async def _run_luna_chat_tool(
    auth_user_id: str,
    message: str,
    context: Dict[str, Any],
    wya_token: Optional[str],
) -> Optional[Dict[str, Any]]:
    """Route a clear chat request through the shared Luna tool registry.

    Read-only requests run immediately. Consequential requests are staged and
    return the usual confirmation token; nothing changes until the player
    confirms. Unknown targets redirect to the honest read-only catalogue so
    Luna never invents an item.
    """
    plan = luna_chat_actions.detect_chat_tool(message, context)
    if plan is None:
        return None
    tool = plan.get("tool")
    db = database.get_db_session()
    try:
        resolved = plan
        if tool == "wear_outfit":
            wardrobe = (context.get("wardrobe") or {}).get("value") if isinstance(context.get("wardrobe"), dict) else {}
            garments = wardrobe.get("garments") if isinstance(wardrobe, dict) else None
            if not garments:
                lookup = await luna_tools.execute_tool("get_wardrobe", auth_user_id, db, {}, wya_token=wya_token)
                if lookup.ok and isinstance(lookup.data, dict):
                    context = {
                        **context,
                        "wardrobe": {"status": "available", "value": lookup.data},
                    }
        if tool == "buy_item":
            shop = await luna_tools.execute_tool("get_shop", auth_user_id, db, {}, wya_token=wya_token)
            products = shop.data.get("products") if shop.ok and isinstance(shop.data, dict) else []
            resolved = luna_chat_actions.resolve_chat_tool_plan(plan, context, products if isinstance(products, list) else [])
        elif tool == "travel_to":
            listed = await luna_tools.execute_tool("get_destinations", auth_user_id, db, {}, wya_token=wya_token)
            destinations = listed.data.get("destinations") if listed.ok and isinstance(listed.data, dict) else []
            resolved = luna_chat_actions.resolve_chat_tool_plan(plan, context, destinations=destinations if isinstance(destinations, list) else [])
        else:
            resolved = luna_chat_actions.resolve_chat_tool_plan(plan, context)
        if not isinstance(resolved, dict) or not resolved.get("tool"):
            return None
        args = resolved.get("args") if isinstance(resolved.get("args"), dict) else {}
        result = await luna_tools.execute_tool(
            str(resolved["tool"]), auth_user_id, db, args, wya_token=wya_token
        )
        payload = result.model_dump()
        payload["requested_tool"] = plan.get("tool")
        if resolved.get("note"):
            payload["note"] = str(resolved["note"])[:240]
        if payload.get("confirmation_required"):
            prompts = {
                "wear_outfit": "Put this on your shared avatar?",
                "buy_item": "Buy it with ORVYNE credits? No real money is used.",
                "place_furniture": "Place it in your home?",
                "style_home": "Apply this to your home?",
                "set_memory": "Save this to Luna's memory?",
                "travel_to": "Travel there now?",
                "interact_with_object": "Use this object?",
            }
            payload["confirmation_prompt"] = prompts.get(payload.get("tool"), payload.get("confirmation_prompt"))
        return payload
    except Exception as exc:
        logger.warning("unexpected error in %s", "_run_luna_chat_tool", exc_info=True)
        return {
            "ok": False,
            "tool": str(tool or "luna_action"),
            "error": str(exc)[:160],
            "confirmation_required": False,
        }
    finally:
        db.close()


# ── Provider tool-calling loop ────────────────────────────────────────────────
# Luna combines deterministic chat-action routing with a bounded provider tool
# loop: when the WYA router returns tool calls (OpenAI-style or flat), the
# gateway executes them against the authenticated tool registry and feeds the
# results back to the provider for the next turn. Consequential tools still
# stage a confirmation token instead of mutating anything automatically.

LUNA_MAX_TOOL_ROUNDS = 3
_MAX_TOOL_RESULT_CHARS = 4000

_TOOL_CONFIRMATION_PROMPTS = {
    "wear_outfit": "Put this on your shared avatar?",
    "buy_item": "Buy it with ORVYNE credits? No real money is used.",
    "place_furniture": "Place it in your home?",
    "style_home": "Apply this to your home?",
    "set_memory": "Save this to Luna's memory?",
    "travel_to": "Travel there now?",
    "interact_with_object": "Use this object?",
}


def _compact_tool_result(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Trim a tool result to a provider-safe, bounded representation."""
    out: Dict[str, Any] = {}
    for key in (
        "ok",
        "tool",
        "error",
        "confirmation_required",
        "confirmation_token",
        "confirmation_prompt",
        "note",
        "requested_tool",
    ):
        if payload.get(key) is not None:
            out[key] = payload[key]
    if "data" in payload and payload.get("data") is not None:
        data = payload["data"]
        try:
            encoded = json.dumps(data, default=str)
        except (TypeError, ValueError, RecursionError):
            encoded = str(data)
        if len(encoded) <= _MAX_TOOL_RESULT_CHARS:
            out["data"] = data
        else:
            out["data"] = {"truncated": True, "preview": encoded[:_MAX_TOOL_RESULT_CHARS]}
    if "result" in payload and payload.get("result") is not None and "data" not in out:
        result = payload["result"]
        encoded = json.dumps(result, default=str)
        out["data"] = result if len(encoded) <= _MAX_TOOL_RESULT_CHARS else {
            "truncated": True,
            "preview": encoded[:_MAX_TOOL_RESULT_CHARS],
        }
    return out


def _extract_provider_tool_calls(data: Any) -> List[Dict[str, Any]]:
    """Normalise tool calls returned by the provider (OpenAI or flat shape)."""
    if not isinstance(data, dict):
        return []
    raw_calls = data.get("tool_calls")
    if raw_calls is None and isinstance(data.get("tool_call"), dict):
        raw_calls = [data["tool_call"]]
    if not isinstance(raw_calls, list):
        return []
    calls: List[Dict[str, Any]] = []
    for raw in raw_calls:
        if not isinstance(raw, dict):
            continue
        function = raw.get("function") if isinstance(raw.get("function"), dict) else raw
        name = str(function.get("name") or function.get("tool") or "").strip()
        if not name:
            continue
        arguments = function.get("arguments", function.get("args", {}))
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments) if arguments.strip() else {}
            except ValueError:
                arguments = {}
        calls.append({"name": name[:80], "arguments": arguments if isinstance(arguments, dict) else {}})
    return calls[:8]


async def _execute_provider_tool(
    auth_user_id: str,
    name: str,
    args: Dict[str, Any],
    wya_token: Optional[str],
) -> Dict[str, Any]:
    known = {spec.name for spec in luna_tools.list_tools()}
    if name not in known:
        return {
            "ok": False,
            "tool": name,
            "error": f"Unknown Luna tool: {name}",
            "confirmation_required": False,
        }
    db = database.get_db_session()
    try:
        result = await luna_tools.execute_tool(name, auth_user_id, db, dict(args or {}), wya_token=wya_token)
        payload = result.model_dump()
        if payload.get("confirmation_required"):
            payload["confirmation_prompt"] = (
                payload.get("confirmation_prompt")
                or _TOOL_CONFIRMATION_PROMPTS.get(str(payload.get("tool") or name))
            )
        return payload
    except Exception as exc:
        logger.warning("provider tool %s failed", name, exc_info=True)
        return {
            "ok": False,
            "tool": name,
            "error": str(exc)[:160],
            "confirmation_required": False,
        }
    finally:
        db.close()


def _luna_zone_label(zone: str) -> str:
    labels = {
        "orvyne-lane": "ORVYNE Lane",
        "home": "BATISSE (home)",
        "galleria-ground": "The Galleria (ground floor)",
        "galleria-level-1": "The Galleria (level 1)",
        "galleria-level-2": "The Galleria (level 2)",
    }
    if zone in labels:
        return labels[zone]
    if zone.startswith("venue:"):
        slug = zone[6:].replace("-", " ").replace("_", " ").strip()
        return slug.title() if slug else "a venue on ORVYNE Lane"
    return zone


async def _build_chat_payload(
    auth_user_id: str,
    message: str,
    requested_intent: Optional[str],
    activity: Optional[str] = None,
    zone: Optional[str] = None,
) -> Dict[str, Any]:
    db = database.get_db_session()
    wya_token = None
    try:
        wya_token = get_wya_token(auth_user_id)
    except Exception:
        logger.warning("unexpected error in %s", "_build_chat_payload", exc_info=True)
        wya_token = None

    # ── Context snapshot (only domains relevant to the current turn) ──
    include_domains = ["user", "world", "activity", "home", "core", "memory", "npc"]
    if requested_intent in (None, "outfit_recommendation", "wardrobe_search", "general_conversation"):
        include_domains.append("wardrobe")
    if requested_intent in (None, "jewellery_design_assistance"):
        include_domains.append("jewellery")
    if requested_intent in (None, "tryon_assistance"):
        include_domains.append("tryon")

    try:
        ctx = await luna_context.build_luna_context(auth_user_id, db, wya_token=wya_token, include=include_domains, query=message)
    except Exception:
        logger.warning("unexpected error in %s", "_build_chat_payload", exc_info=True)
        ctx = luna_context.LunaContext()
    finally:
        db.close()

    # ── Intent detection (message + context + memories + capabilities) ──
    if activity:
        world_value = ctx.world.value if isinstance(ctx.world.value, dict) else {}
        ctx.world.value = {**world_value, "player_activity": activity}
        activity_value = ctx.activity.value if isinstance(ctx.activity.value, dict) else {}
        ctx.activity.value = {**activity_value, "current_activity": activity}
    if zone:
        world_value = ctx.world.value if isinstance(ctx.world.value, dict) else {}
        ctx.world.value = {**world_value, "zone": zone, "location_label": _luna_zone_label(zone)}
        if ctx.world.status in (luna_context.RetrievalStatus.EMPTY, luna_context.RetrievalStatus.UNAVAILABLE):
            ctx.world.status = luna_context.RetrievalStatus.AVAILABLE
    ctx_dict = ctx.to_dict()
    world_value = (ctx_dict.get("world") or {}).get("value") if (ctx_dict.get("world") or {}).get("status") == "available" else {}
    activity_value = (ctx_dict.get("activity") or {}).get("value") if (ctx_dict.get("activity") or {}).get("status") == "available" else {}
    home_value = (ctx_dict.get("home") or {}).get("value") if (ctx_dict.get("home") or {}).get("status") == "available" else {}
    wardrobe_value = (ctx_dict.get("wardrobe") or {}).get("value") if (ctx_dict.get("wardrobe") or {}).get("status") == "available" else {}
    tryon_value = (ctx_dict.get("tryon") or {}).get("value") if (ctx_dict.get("tryon") or {}).get("status") == "available" else {}
    jewellery_value = (ctx_dict.get("jewellery") or {}).get("value") if (ctx_dict.get("jewellery") or {}).get("status") == "available" else {}
    core_value = (ctx_dict.get("core") or {}).get("value") if (ctx_dict.get("core") or {}).get("status") == "available" else {}
    memory_value = (ctx_dict.get("memory") or {}).get("value") if (ctx_dict.get("memory") or {}).get("status") == "available" else {}

    ictx = luna_intent.IntentContext(
        message=message,
        world=world_value if isinstance(world_value, dict) else {},
        activity=activity_value if isinstance(activity_value, dict) else {},
        home=home_value if isinstance(home_value, dict) else {},
        wardrobe=wardrobe_value if isinstance(wardrobe_value, dict) else {},
        tryon=tryon_value if isinstance(tryon_value, dict) else {},
        jewellery=jewellery_value if isinstance(jewellery_value, dict) else {},
        core=core_value if isinstance(core_value, dict) else {},
        memory=memory_value if isinstance(memory_value, dict) else {},
        available_capabilities=[t.name for t in luna_tools.list_tools()],
    )
    intent_result = luna_intent.detect_intent(ictx)
    # Provider-facing intent keeps the original supported set (outfit-help,
    # gap-analysis, conversation) so WYA and existing fixtures keep working.
    # The detailed detection is exposed as metadata for the frontend.
    provider_intent = luna_service.resolve_intent(message, requested_intent)
    resolved_intent = provider_intent if provider_intent in luna_service.LUNA_INTENTS else "conversation"

    # ── Relevant memories (short_term + long_term + episodic) ──
    memories = []
    memory_status = "unavailable"
    memory_enabled = False
    try:
        mem_db = database.get_db_session()
        try:
            memory_enabled = luna_memory.is_memory_enabled(mem_db, auth_user_id)
            if memory_enabled:
                listed = luna_memory.list_memory(mem_db, auth_user_id, limit=8)
                memories = [m.model_dump() for m in listed.memories]
                memory_status = "available"
        finally:
            mem_db.close()
    except Exception:
        logger.warning("unexpected error in %s", "_build_chat_payload", exc_info=True)
        memories = []
        memory_status = "unavailable"

    return {
        "context": ctx_dict,
        "intent": {
            "resolved": resolved_intent,
            "detected": intent_result.intent,
            "confidence": intent_result.confidence,
            "signals": intent_result.signals,
            "should_clarify": intent_result.should_clarify,
            "clarification": intent_result.clarification,
        },
        "memory": {
            "enabled": memory_enabled,
            "status": memory_status,
            "memories": memories,
        },
        "tools": [t.model_dump() for t in luna_tools.list_tools()],
    }


async def _post_wya_luna_chat(token: str, payload: Dict[str, Any], forwarded_for: str | None) -> Dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
    if forwarded_for:
        headers["X-Forwarded-For"] = forwarded_for
    request_id = get_request_id()
    if request_id:
        headers[REQUEST_ID_HEADER] = request_id
    async with AsyncClient(timeout=config.LUNA_CHAT_TIMEOUT_SECONDS) as client:
        response = await client.post(
            f"{config.WYA_BASE_URL}/api/luna/chat",
            json=payload,
            headers=headers,
        )
        response.raise_for_status()
        return response.json()


async def _get_wya_luna_history(token: str, forwarded_for: str | None) -> Dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
    if forwarded_for:
        headers["X-Forwarded-For"] = forwarded_for
    request_id = get_request_id()
    if request_id:
        headers[REQUEST_ID_HEADER] = request_id
    async with AsyncClient(timeout=config.LUNA_CHAT_TIMEOUT_SECONDS) as client:
        response = await client.get(
            f"{config.WYA_BASE_URL}/api/luna/history",
            headers=headers,
        )
        response.raise_for_status()
        return response.json()


@router.get("/api/luna/capabilities", tags=["luna"], summary="Get configured Luna chat capabilities")
async def luna_capabilities(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Describe the configured Luna chat mode without contacting a provider."""
    return luna_service.capabilities(config.LUNA_CHAT_MODE, config.LUNA_LIVE_PROVIDER)


@router.get("/api/luna/history", tags=["luna"], summary="Get the persisted Luna conversation")
async def luna_history(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Return persisted Luna turns from the configured provider or gateway memory."""
    if config.LUNA_CHAT_MODE == "mock":
        db = database.get_db_session()
        try:
            # Newest 24 turns, returned oldest-first for display.
            rows = list(reversed(
                db.query(database.LunaMessage)
                .filter_by(user_id=auth_user_id)
                .order_by(database.LunaMessage.id.desc())
                .limit(24)
                .all()
            ))
            return {
                "messages": [
                    {
                        "role": r.role,
                        "text": r.text,
                        "intent": r.intent,
                        "created_at": r.created_at.isoformat() if r.created_at else None,
                    }
                    for r in rows
                ],
                "mode": "mock",
                "source": "mock-fixture",
                "conversation_history": len(rows) > 0,
            }
        finally:
            db.close()

    async def run(token: str):
        return await _get_wya_luna_history(token, client_ip_var.get())

    data = await _wya_call(auth_user_id, run)
    if not isinstance(data, dict):
        raise HTTPException(status_code=502, detail="WYA Luna history returned an invalid payload")
    messages = data.get("messages")
    if not isinstance(messages, list):
        messages = []
    return {
        "messages": messages[:24],
        "mode": "live",
        "source": data.get("source") or "wya-conversation-memory",
        "conversation_history": True,
    }


def _record_luna_turn(
    user_id: str,
    user_text: str,
    assistant_text: str,
    intent: str,
    source: str,
) -> None:
    db = database.get_db_session()
    try:
        db.add(database.LunaMessage(user_id=user_id, role="user", text=user_text[:2000], intent=intent, source=source))
        db.add(database.LunaMessage(user_id=user_id, role="assistant", text=assistant_text[:2000], intent=intent, source=source))
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.warning("Failed to persist Luna turn: %s", exc, exc_info=True)
    finally:
        db.close()



@router.post("/api/luna/tasks", tags=["luna"], summary="Create a Luna multi-step task plan")
async def luna_create_task(
    body: LunaTaskCreateBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        try:
            return luna_tasks.create_task(db, auth_user_id, body.goal, [s.model_dump() for s in body.steps])
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        db.close()


@router.post("/api/luna/tasks/plan", tags=["luna"], summary="Create a safe deterministic Luna task plan from a goal")
async def luna_plan_task(
    body: Dict[str, Any],
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    goal = str((body or {}).get("goal") or "").strip()
    steps = luna_tasks.plan_for_goal(goal)
    if not steps:
        raise HTTPException(status_code=400, detail="No safe deterministic plan for goal; provide explicit steps")
    db = database.get_db_session()
    try:
        return luna_tasks.create_task(db, auth_user_id, goal, steps)
    finally:
        db.close()


@router.get("/api/luna/tasks", tags=["luna"], summary="List Luna task plans")
async def luna_list_tasks(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        return {"tasks": luna_tasks.list_tasks(db, auth_user_id)}
    finally:
        db.close()


@router.get("/api/luna/tasks/{task_id}", tags=["luna"], summary="Get a Luna task plan")
async def luna_get_task(task_id: str, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        task = luna_tasks.get_task(db, auth_user_id, task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")
        return task
    finally:
        db.close()


@router.post("/api/luna/tasks/{task_id}/execute", tags=["luna"], summary="Execute/resume a Luna task plan")
async def luna_execute_task(
    task_id: str,
    body: LunaTaskExecuteBody,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        wya_token = None
        try:
            wya_token = get_wya_token(auth_user_id)
        except Exception:  # noqa: BLE001 - missing/invalid WYA link should not block task
            wya_token = None
        try:
            return await luna_tasks.execute_task(
                db, auth_user_id, task_id, wya_token=wya_token,
                confirm_token=body.confirm_token, max_steps=body.max_steps,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Task not found") from exc
    finally:
        db.close()


@router.post("/api/luna/tasks/{task_id}/cancel", tags=["luna"], summary="Cancel a Luna task plan")
async def luna_cancel_task(
    task_id: str,
    auth_user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    db = database.get_db_session()
    try:
        task = luna_tasks.cancel_task(db, auth_user_id, task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")
        return task
    finally:
        db.close()

@router.post("/api/luna/chat", tags=["luna"], summary="Chat with Luna AI stylist")
async def luna_chat(body: LunaChatBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    """Return a Luna turn from the configured provider with an explicit source label.

    The turn is grounded in an authenticated context snapshot, detected intent
    and relevant personal memory. Provider failures are reported honestly; no
    silent fallback to fixtures.
    """
    payload = await _build_chat_payload(
        auth_user_id, body.message, body.intent, body.activity, body.zone
    )
    resolved_intent = payload["intent"]["resolved"]
    try:
        wya_token = get_wya_token(auth_user_id)
    except Exception:
        logger.warning("unexpected error in %s", "luna_chat", exc_info=True)
        wya_token = None
    tool_action = await _run_luna_chat_tool(auth_user_id, body.message, payload["context"], wya_token)

    def with_tool(reply: Dict[str, Any]) -> Dict[str, Any]:
        if not tool_action:
            return reply
        text = str(reply.get("reply") or "")
        if tool_action.get("ok") is False:
            # The service did not confirm the action. Replace the reply instead
            # of repeating a success claim the model produced from the request
            # text alone.
            reason = str(tool_action.get("error") or "that did not work")[:160]
            return {
                **reply,
                "reply": f"I couldn't do that: {reason} Nothing was changed.",
                "tool_action": tool_action,
            }
        if tool_action.get("confirmation_required") and tool_action.get("confirmation_prompt"):
            prompt = str(tool_action["confirmation_prompt"])
            if prompt.lower() not in text.lower():
                text = f"{text} {prompt}".strip()
        return {**reply, "reply": text, "tool_action": tool_action}

    if config.LUNA_CHAT_MODE == "mock":
        try:
            reply = luna_service.mock_chat(
                body.message,
                resolved_intent,
                config.LUNA_MOCK_FIXTURE_PATH,
                context=payload["context"],
                memory=payload["memory"],
            )
        except Exception:
            metrics.record_luna_call("mock", "failure")
            raise
        metrics.record_luna_call("mock", "success")
        reply = with_tool(reply)
        _record_luna_turn(auth_user_id, body.message, str(reply.get("reply") or ""), resolved_intent, "mock-fixture")
        _record_activity(auth_user_id, "luna_chat", {"mode": "mock", "intent": resolved_intent},
                         dedupe_key=_activity_dedupe("luna_chat", {
                             "date": datetime.now(timezone.utc).date().isoformat(), "message": body.message,
                         }))
        return {
            **reply,
            "intent": resolved_intent,
            "intent_detail": payload["intent"],
            "context": payload["context"],
            "memory": payload["memory"],
        }

    hist_db = database.get_db_session()
    try:
        hist_rows = (
            hist_db.query(database.LunaMessage)
            .filter_by(user_id=auth_user_id)
            .order_by(database.LunaMessage.id.desc())
            .limit(12)
            .all()
        )
        history = [{"role": row.role, "content": row.text} for row in reversed(hist_rows)]
    finally:
        hist_db.close()
    provider_context: Dict[str, Any] = {
        **_luna_world_context(auth_user_id),
        # The versioned context snapshot and retrieved memories reach the
        # model, not just the client response.
        "orvyne_world": _compact_world_awareness(
            payload.get("context") or {}, payload.get("memory", {}).get("memories") or []
        ),
    }
    if body.zone:
        provider_context["zone"] = body.zone
    if body.activity:
        provider_context["player_activity"] = body.activity
    if tool_action:
        # Deterministic chat-action results are grounded in the same turn the
        # model answers, so Luna quotes real data instead of guessing.
        provider_context["tool_result"] = _compact_tool_result(tool_action)
        if isinstance(tool_action.get("tool"), str):
            provider_context.setdefault("tool_results", []).append(_compact_tool_result(tool_action))

    wya_payload = {
        "message": body.message,
        "intent": resolved_intent,
        "context": provider_context,
        "history": history,
    }

    executed_calls: List[Dict[str, Any]] = []
    actor = auth_user_id
    provider_token = wya_token

    data: Any = None
    try:
        for round_index in range(LUNA_MAX_TOOL_ROUNDS + 1):
            async def run(token: str, current_payload=wya_payload):
                return await _post_wya_luna_chat(token, current_payload, client_ip_var.get())

            data = await _wya_call(actor, run)
            if not isinstance(data, dict):
                raise HTTPException(status_code=502, detail="WYA Luna returned an invalid payload")
            calls = _extract_provider_tool_calls(data)
            if not calls or round_index >= LUNA_MAX_TOOL_ROUNDS:
                break
            round_results: List[Dict[str, Any]] = []
            staged_confirmation = False
            for call in calls:
                signature = (call["name"], json.dumps(call["arguments"], sort_keys=True, default=str))
                # Deduplicate identical calls within the loop and against the
                # deterministic heuristic action so side effects never repeat.
                if any(
                    item.get("signature") == signature for item in executed_calls
                ):
                    continue
                if (
                    isinstance(tool_action, dict)
                    and str(tool_action.get("tool") or "") == call["name"]
                    and round_index == 0
                ):
                    # The deterministic chat action already ran this tool and
                    # its result is in provider_context; avoid a duplicate run.
                    compact = _compact_tool_result(tool_action)
                    executed_calls.append({"signature": signature, **compact})
                    if tool_action.get("confirmation_required"):
                        staged_confirmation = True
                    continue
                tool_result = await _execute_provider_tool(
                    actor, call["name"], call["arguments"], wya_token or provider_token
                )
                compact = _compact_tool_result(tool_result)
                compact["signature"] = signature
                round_results.append(compact)
                executed_calls.append({"signature": signature, **compact})
                if tool_result.get("confirmation_required"):
                    staged_confirmation = True
                    # Surface the staged action exactly like heuristic actions.
                    tool_action = tool_result
            if round_results:
                provider_context["tool_results"] = list(provider_context.get("tool_results") or []) + [
                    {k: v for k, v in item.items() if k != "signature"} for item in round_results
                ]
                provider_context["tool_result"] = {k: v for k, v in round_results[-1].items() if k != "signature"}
                wya_payload = {**wya_payload, "context": provider_context}
            if staged_confirmation and not str(data.get("text") or "").strip():
                # Nothing more to ask the model: the UI will append the prompt.
                break
    except HTTPException:
        metrics.record_luna_call("live", "failure")
        raise
    except Exception:
        metrics.record_luna_call("live", "failure")
        raise
    metrics.record_luna_call("live", "success")
    result = with_tool(luna_service.live_chat_response(data, resolved_intent))
    if executed_calls:
        result["tool_calls"] = [
            {k: v for k, v in item.items() if k != "signature"} for item in executed_calls
        ]
    _record_luna_turn(auth_user_id, body.message, str(result.get("reply") or ""), resolved_intent, str(result.get("source") or "wya-luna-router"))
    _record_activity(auth_user_id, "luna_chat", {"mode": "live", "intent": resolved_intent},
                     dedupe_key=_activity_dedupe("luna_chat", {
                         "date": datetime.now(timezone.utc).date().isoformat(), "message": body.message,
                     }))
    return {
        **result,
        "intent": resolved_intent,
        "intent_detail": payload["intent"],
        "context": payload["context"],
        "memory": payload["memory"],
    }


