import logging
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from ai_model import FashionAIModel
from auth_utils import UserProfile, get_current_user
from database import get_db, get_recent_conversations, save_conversation
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from routers.ai_router import compute_gap_analysis

logger = logging.getLogger("uvicorn.error")

# The Luna reply helper lives in the sibling luna-stylist project. Resolve it
# when the monorepo layout is present, but never fail to boot without it: a
# standalone WYA deployment still serves the wardrobe and reports Luna as
# unavailable instead of crashing at import time.
get_llm_reply = None
_LUNA_STYLIST_SERVER = Path(__file__).resolve().parents[2] / "luna-stylist-main" / "server"
if _LUNA_STYLIST_SERVER.is_dir():
    if str(_LUNA_STYLIST_SERVER) not in sys.path:
        sys.path.insert(0, str(_LUNA_STYLIST_SERVER))
    try:
        from smart_reply import get_llm_reply  # type: ignore[no-redef]
    except ImportError:
        get_llm_reply = None

router = APIRouter(prefix="/api/luna", tags=["Luna AI Orchestrator"])

_ALLOWED_CONTEXT_KEYS = {
    "room", "zone", "weather", "time_of_day", "season",
    "inventory", "equipped", "crafting", "recent_activity", "saved_looks",
    # Compact ORVYNE world-awareness snapshot forwarded by the gateway
    # (available context slices plus retrieved memories for this turn).
    "orvyne_world",
}


def _safe_context_text(value: Any, limit: int = 120) -> str:
    text = str(value)
    text = re.sub(r"[\x00-\x1f\x7f]", " ", text)
    return re.sub(r"\s+", " ", text).strip()[:limit]


_CONTEXT_SENSITIVE_KEYS = {"api_key", "token", "secret", "password", "authorization"}


def _sanitize_context_value(value: Any, depth: int = 0) -> Any:
    if value is None:
        return None
    if depth >= 2:
        return _safe_context_text(value)
    if isinstance(value, dict):
        clean: Dict[str, Any] = {}
        for name, detail in list(value.items())[:8]:
            key = _safe_context_text(name, 40)
            if not key or key.lower() in _CONTEXT_SENSITIVE_KEYS:
                continue
            clean[key] = _sanitize_context_value(detail, depth + 1)
        return clean
    if isinstance(value, list):
        return [_sanitize_context_value(entry, depth + 1) for entry in value[:12] if entry is not None]
    return _safe_context_text(value)


def _sanitize_context(value: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    clean: Dict[str, Any] = {}
    for key in _ALLOWED_CONTEXT_KEYS:
        if key not in value or value[key] is None:
            continue
        clean[key] = _sanitize_context_value(value[key])
    return clean


class LunaChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    intent: str
    history: Optional[List[Dict[str, Any]]] = None
    context: Optional[Dict[str, Any]] = None


class LunaChatResponse(BaseModel):
    text: str
    outfits: Optional[List[Any]] = None
    gapAnalysis: Optional[dict] = None
    source: str = "wya-luna-router"


def _wardrobe_items(user_id: str) -> List[dict]:
    conn = get_db()
    try:
        rows = conn.execute("SELECT * FROM wardrobe_items WHERE user_id = ?", (user_id,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def _conversation_rows(user_id: str, limit: int = 12) -> List[dict]:
    conn = get_db()
    try:
        rows = get_recent_conversations(conn, user_id, limit)
        return [dict(row) for row in rows]
    finally:
        conn.close()


def _conversation_messages(user_id: str) -> List[Dict[str, str]]:
    messages: List[Dict[str, str]] = []
    for row in reversed(_conversation_rows(user_id)):
        message = str(row.get("message") or "").strip()
        if message:
            messages.append({"role": "user", "content": message[:1000]})
        response = str(row.get("response") or "").strip()
        if response:
            messages.append({"role": "assistant", "content": response[:1000]})
    return messages[-12:]


def _save_turn(user_id: str, message: str, response: str, intent: str) -> None:
    conn = get_db()
    try:
        save_conversation(conn, user_id, message, response[:2000], intent)
    finally:
        conn.close()


@router.get("/status", response_model=Dict[str, Any])
async def handle_luna_status():
    """Report whether the live language-model provider is actually ready.

    Booleans only - never the key itself. `ready` is the honest answer to
    "can Luna hold a live conversation in this deployment right now?".
    """
    key_configured = bool(os.getenv("OPENROUTER_API_KEY", "").strip())
    helper_loaded = get_llm_reply is not None
    return {
        "provider": "openrouter",
        "llm_helper_loaded": helper_loaded,
        "provider_key_configured": key_configured,
        "ready": helper_loaded and key_configured,
        "blocker": None if helper_loaded and key_configured else (
            "Luna live provider is not provisioned: "
            + ("OPENROUTER_API_KEY is missing" if not key_configured else "the language-model helper failed to import")
        ),
    }


@router.get("/history", response_model=Dict[str, Any])
async def handle_luna_history(current_user: UserProfile = Depends(get_current_user)):
    """Return the signed-in user's persisted Luna conversation."""
    messages = []
    for row in reversed(_conversation_rows(current_user.user_id, 24)):
        message = str(row.get("message") or "").strip()
        if message:
            messages.append({
                "role": "user",
                "text": message,
                "intent": row.get("intent"),
                "created_at": row.get("created_at"),
            })
        response = str(row.get("response") or "").strip()
        if response:
            messages.append({
                "role": "assistant",
                "text": response,
                "intent": row.get("intent"),
                "created_at": row.get("created_at"),
            })
    return {"messages": messages, "source": "wya-conversation-memory"}


@router.post("/chat", response_model=LunaChatResponse)
async def handle_luna_chat(payload: LunaChatRequest, current_user: UserProfile = Depends(get_current_user)):
    """Luna chat turn for the signed-in user.

    Failures are real HTTP errors (never a friendly 200), so callers such as the
    ORVYNE gateway can tell a real answer from a failure.
    """
    intent = payload.intent.lower().strip()
    user_id = current_user.user_id

    if intent == "conversation":
        items = _wardrobe_items(user_id)
        history = _conversation_messages(user_id)
        context = _sanitize_context(payload.context)
        if get_llm_reply is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Luna's language model helper is unavailable in this deployment")
        try:
            reply = await get_llm_reply(
                payload.message,
                items,
                history=history,
                context=context,
                strict=True,
            )
        except Exception as e:
            logger.error("Luna conversation failed user=%s: %s", user_id[:8], e, exc_info=True)
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Luna provider is unavailable") from e
        _save_turn(user_id, payload.message, reply, intent)
        return LunaChatResponse(text=reply, source="wya-openrouter-luna-stylist")

    if intent == "outfit-help":
        items = _wardrobe_items(user_id)
        if not items:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Your wardrobe is empty: add items before asking for outfits")
        try:
            outfits = await FashionAIModel.generate_outfits_from_wardrobe(items)
        except Exception as e:
            logger.error("Luna outfit-help failed user=%s: %s", user_id[:8], e, exc_info=True)
            raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Outfit generation failed") from e
        if not outfits:
            reply = f"I could not put together an outfit from your {len(items)} items yet."
            _save_turn(user_id, payload.message, reply, intent)
            return LunaChatResponse(text=reply, outfits=[], source="wya-luna-router")
        reply = f"Here are {len(outfits)} outfit ideas from your {len(items)} wardrobe items."
        _save_turn(user_id, payload.message, reply, intent)
        return LunaChatResponse(text=reply, outfits=outfits, source="wya-luna-router")

    if intent == "gap-analysis":
        try:
            gaps = await compute_gap_analysis(current_user, {})
        except HTTPException:
            raise
        except Exception as e:
            logger.error("Luna gap-analysis failed user=%s: %s", user_id[:8], e, exc_info=True)
            raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Gap analysis failed") from e
        reply = f"I found {len(gaps.get('gaps', []))} gaps across {gaps.get('wardrobeCount', 0)} items."
        _save_turn(user_id, payload.message, reply, intent)
        return LunaChatResponse(text=reply, gapAnalysis=gaps, source="wya-luna-router")

    raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unsupported intent '{intent}'. Supported: outfit-help, gap-analysis, conversation")
