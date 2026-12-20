"""AI-assisted experience endpoints extracted from main.py."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException

from . import config, experience_ai
from .auth import get_current_user
from .gateway_helpers import _record_activity
from .request_context import client_ip_var
from .routes_luna import _post_wya_luna_chat
from .routes_wardrobe import _wya_call
from .schemas import ExperienceAIBody

router = APIRouter()

@router.get("/api/experiences/ai/capabilities", tags=["experiences"], summary="AI experience generation availability")
async def experience_ai_capabilities(auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    return experience_ai.capabilities(config.LUNA_CHAT_MODE, config.LUNA_LIVE_PROVIDER)


@router.post("/api/experiences/ai/generate", tags=["experiences"], summary="Generate an AI-assisted design, story or recommendation")
async def experience_ai_generate(body: ExperienceAIBody, auth_user_id: str = Depends(get_current_user)) -> Dict[str, Any]:
    if config.LUNA_CHAT_MODE != "live":
        try:
            experience_ai.build_prompt(body.kind, body.prompt, body.context)
            content = experience_ai.local_generate(body.kind, body.prompt, body.context)
        except experience_ai.ExperienceAIError as error:
            raise HTTPException(status_code=error.status_code, detail=error.detail) from error
        _record_activity(auth_user_id, "ai_experience_generated", {"kind": body.kind, "mode": "local"})
        return {
            "kind": body.kind,
            "content": content,
            "mode": "local",
            "provider": "local-generator",
            "notice": "Generated locally without a language-model provider.",
        }
    try:
        prompt = experience_ai.build_prompt(body.kind, body.prompt, body.context)
    except experience_ai.ExperienceAIError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error

    async def run(token: str):
        return await _post_wya_luna_chat(
            token,
            {"message": prompt, "intent": "conversation", "context": {"zone": "experience-ai"}, "history": []},
            client_ip_var.get(),
        )

    data = await _wya_call(auth_user_id, run)
    if not isinstance(data, dict):
        raise HTTPException(status_code=502, detail="WYA Luna returned an invalid payload")
    try:
        content = experience_ai.validate_output(data.get("text"))
    except experience_ai.ExperienceAIError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    _record_activity(auth_user_id, "ai_experience_generated", {"kind": body.kind})
    return {"kind": body.kind, "content": content, "mode": "live", "provider": "wya-luna-router"}
