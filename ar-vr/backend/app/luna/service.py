from __future__ import annotations

import json
import os
from typing import Any, Dict, Optional

from fastapi import HTTPException

from ..luna import local_replies as luna_local_replies

LUNA_INTENTS = ("outfit-help", "gap-analysis", "conversation")

# The live provider is the WYA Luna router, whose language-model call needs an
# OpenRouter key in the WYA process environment. The gateway reports readiness
# from the same variable when the deployment shares env, with an explicit
# LUNA_LIVE_PROVISIONED override for split deployments. Never a secret value.
PROVIDER_KEY_ENV = "OPENROUTER_API_KEY"


def provisioning_state() -> Dict[str, Any]:
    key_present = bool(os.getenv(PROVIDER_KEY_ENV, "").strip())
    override = os.getenv("LUNA_LIVE_PROVISIONED", "").strip().lower()
    if override in {"1", "true", "yes"}:
        provisioned = True
    elif override in {"0", "false", "no"}:
        provisioned = False
    else:
        provisioned = key_present
    return {"provisioned": provisioned, "provider_key_env": PROVIDER_KEY_ENV}

_MOCK_FIXTURES: Dict[str, Dict[str, Any]] = {
    "outfit-help": {
        "reply": "Mock fixture: outfit advice would come from the linked WYA wardrobe. No live provider was contacted.",
        "outfits": [],
        "gap_analysis": None,
    },
    "gap-analysis": {
        "reply": "Mock fixture: a wardrobe gap analysis would compare your linked WYA items with your style profile. No live provider was contacted.",
        "outfits": None,
        "gap_analysis": None,
    },
    "conversation": {
        "reply": "Mock fixture: a live OpenRouter Luna answer with conversation history would appear here. No live provider was contacted.",
        "outfits": None,
        "gap_analysis": None,
    },
}


def capabilities(mode: str, provider: str) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "mode": mode,
        "provider": provider if mode == "live" else "fixture",
        "source": "wya-luna-router" if mode == "live" else "mock-fixture",
        "intents": list(LUNA_INTENTS),
        # Both modes persist turns in the gateway; live also proxies WYA history.
        "conversation_history": True,
        "authenticated": True,
    }
    if mode == "live":
        state = provisioning_state()
        payload.update(state)
        if not state["provisioned"]:
            payload["blocker"] = (
                "Luna live provider is not provisioned: set OPENROUTER_API_KEY for the WYA "
                "service (or LUNA_LIVE_PROVISIONED=1 when it is configured elsewhere)."
            )
    return payload


def resolve_intent(message: str, requested: Optional[str] = None) -> str:
    candidate = (requested or "").strip().lower()
    if candidate:
        if candidate not in LUNA_INTENTS:
            raise HTTPException(status_code=422, detail=f"Unsupported Luna intent: {requested}")
        return candidate
    text = message.lower()
    if any(term in text for term in ("gap", "missing", "need to add", "wardrobe hole")):
        return "gap-analysis"
    if any(term in text for term in ("outfit", "wear", "style", "dress", "what should i")):
        return "outfit-help"
    return "conversation"


def _fixture_for(intent: str, fixture_path: str) -> Dict[str, Any]:
    if not fixture_path:
        return _MOCK_FIXTURES[intent]
    try:
        with open(fixture_path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"Luna mock fixture could not be loaded: {exc}") from exc
    if not isinstance(data, dict):
        raise HTTPException(status_code=422, detail="Luna mock fixture must be a JSON object")
    fixture = data.get(intent)
    if not isinstance(fixture, dict):
        raise HTTPException(status_code=422, detail=f"Luna mock fixture for intent '{intent}' is unavailable")
    return fixture


def mock_chat(
    message: str,
    requested: Optional[str],
    fixture_path: str = "",
    context: Optional[Dict[str, Any]] = None,
    memory: Any = None,
) -> Dict[str, Any]:
    intent = resolve_intent(message, requested)
    if fixture_path:
        fixture = _fixture_for(intent, fixture_path)
        reply = fixture.get("reply")
    else:
        # No checked-in fixture: compose a deterministic reply from the same
        # authenticated context the live provider would receive.
        fixture = {}
        reply = "Mock fixture: " + luna_local_replies.local_reply(message, intent, context, memory)
    if not isinstance(reply, str) or not reply.strip():
        raise HTTPException(status_code=422, detail="Luna mock fixture reply must be a non-empty string")
    if len(reply) > 2000:
        raise HTTPException(status_code=422, detail="Luna mock fixture reply is too long")
    return {
        "reply": reply,
        "outfits": fixture.get("outfits"),
        "gap_analysis": fixture.get("gap_analysis"),
        "mode": "mock",
        "source": "mock-fixture",
        "intent": intent,
        "fixture_id": intent,
        "warnings": ["Mock fixture response; no live provider was contacted."],
    }


def live_chat_response(data: Dict[str, Any], intent: str) -> Dict[str, Any]:
    source = data.get("source") or "wya-luna-router"
    warnings = data.get("warnings") if isinstance(data.get("warnings"), list) else []
    return {
        "reply": data.get("text", ""),
        "outfits": data.get("outfits"),
        "gap_analysis": data.get("gapAnalysis"),
        "mode": "live",
        "source": source,
        "intent": intent,
        "fixture_id": None,
        "warnings": warnings,
    }
