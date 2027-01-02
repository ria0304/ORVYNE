"""Persistent multi-step Luna task plans.

Small, safe foundation for #41/#42:
- plans are user-scoped and stored in DB
- steps call only registered Luna tools (no arbitrary code)
- confirmation-required tools pause execution (never auto-confirm)
- failures are recorded per step; execution can resume/retry
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from ..models.luna_state import LunaTask
from . import tools as luna_tools


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _new_task_id() -> str:
    return f"task_{uuid.uuid4().hex[:16]}"


def _normalize_steps(steps: Any) -> list[dict[str, Any]]:
    if not isinstance(steps, list) or not steps:
        raise ValueError("steps must be a non-empty list")
    normalized: list[dict[str, Any]] = []
    known = {spec.name for spec in luna_tools.list_tools()}
    for i, raw in enumerate(steps, start=1):
        if not isinstance(raw, dict):
            raise ValueError(f"step {i} must be an object")
        tool = str(raw.get("tool") or "").strip()
        if tool not in known:
            raise ValueError(f"step {i} uses unknown tool: {tool or '(missing)'}")
        args = raw.get("args") if isinstance(raw.get("args"), dict) else {}
        title = str(raw.get("title") or tool)[:120]
        max_attempts = raw.get("max_attempts", 1)
        try:
            max_attempts = max(1, min(int(max_attempts), 3))
        except (TypeError, ValueError):
            max_attempts = 1
        normalized.append({
            "id": str(raw.get("id") or f"step_{i}"),
            "title": title,
            "tool": tool,
            "args": args,
            "max_attempts": max_attempts,
            "status": "pending",
            "attempts": 0,
            "result": None,
            "error": None,
        })
    return normalized


def _task_payload(row: LunaTask) -> dict[str, Any]:
    return {
        "task_id": row.task_id,
        "user_id": row.user_id,
        "goal": row.goal,
        "status": row.status,
        "current_step": int(row.current_step or 0),
        "steps": row.steps if isinstance(row.steps, list) else [],
        "error": row.error,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def plan_for_goal(goal: str) -> list[dict[str, Any]]:
    """Deterministic, safe plan builder for common Luna goals.

    Only emits registered tool steps with conservative args. Unknown goals return
    an empty list so callers can fall back to manual planning/chat.
    Each step carries ``depends_on`` (prior step IDs) and ``verification``
    flags so later steps can validate earlier ones and the system never treats
    successful tool execution as proof that the intended world state changed.
    """
    text = " ".join(str(goal or "").lower().split())
    if not text:
        return []
    if any(k in text for k in ("reconcile", "sync state", "sync jobs", "repair sync", "ownership sync")):
        return [
            {
                "tool": "reconcile_state",
                "args": {},
                "depends_on": [],
                "verification": True,
            },
            {
                "tool": "get_inventory",
                "args": {},
                "depends_on": ["step_0"],
                "verification": True,
            },
        ]
    if any(k in text for k in ("wardrobe", "outfit", "what am i wearing")):
        return [
            {
                "tool": "get_wardrobe",
                "args": {},
                "depends_on": [],
                "verification": True,
            },
        ]
    if any(k in text for k in ("shop", "catalog", "browse")):
        return [
            {
                "tool": "get_shop",
                "args": {},
                "depends_on": [],
                "verification": True,
            },
        ]
    if any(k in text for k in ("home", "room", "furniture", "house")):
        return [
            {
                "tool": "get_home",
                "args": {},
                "depends_on": [],
                "verification": True,
            },
        ]
    if any(k in text for k in ("memory", "remembered", "what do you remember")):
        query = text.replace("what do you remember about", "").replace("remember", "").strip() or "user preference"
        return [
            {
                "tool": "get_memory",
                "args": {"query": query, "limit": 6},
                "depends_on": [],
                "verification": True,
            },
        ]
    if any(k in text for k in ("buy", "purchase", "order")):
        query = text.split(maxsplit=1)[1] if len(text.split()) > 1 else ""
        return [
            {
                "tool": "get_shop",
                "args": {"query": query},
                "depends_on": [],
                "verification": True,
            },
        ]
    if any(k in text for k in ("wear", "dress", "outfit")):
        query = text.split(maxsplit=1)[1] if len(text.split()) > 1 else ""
        return [
            {
                "tool": "get_wardrobe",
                "args": {"query": query},
                "depends_on": [],
                "verification": True,
            },
        ]
    if any(k in text for k in ("place", "furniture", "arrange")):
        query = text.split(maxsplit=1)[1] if len(text.split()) > 1 else ""
        return [
            {
                "tool": "get_home",
                "args": {"query": query},
                "depends_on": [],
                "verification": True,
            },
        ]
    # Multi-step sequential goals: "do X then Y then Z"
    if "then" in text:
        parts = [p.strip() for p in text.split("then")]
        steps: list[dict[str, Any]] = []
        for i, part in enumerate(parts):
            part_lower = part.lower()
            step_id = f"step_{i}"
            if "outfit" in part_lower or "decorate" in part_lower:
                steps.append({
                    "tool": "wardrobe.select_outfit",
                    "args": {"style_hint": part_lower},
                    "depends_on": [step_id] if i > 0 else [],
                    "verification": True,
                })
            elif "shop" in part_lower or "buy" in part_lower:
                steps.append({
                    "tool": "economy.choose_purchase",
                    "args": {"options": [{"item": "generic_gift", "price": 50.0}]},
                    "depends_on": [step_id] if i > 0 else [],
                    "verification": True,
                })
            elif "travel" in part_lower or "visit" in part_lower:
                steps.append({
                    "tool": "multiplayer.enter",
                    "args": {"destination_id": "plaza"},
                    "depends_on": [step_id] if i > 0 else [],
                    "verification": True,
                })
            elif "social" in part_lower or "friend" in part_lower:
                steps.append({
                    "tool": "npc.social_initiate",
                    "args": {"target_npc_id": None, "intent": "friend"},
                    "depends_on": [step_id] if i > 0 else [],
                    "verification": True,
                })
            else:
                steps.append({
                    "tool": "npc.social_initiate",
                    "args": {"target_npc_id": None, "intent": "friend"},
                    "depends_on": [step_id] if i > 0 else [],
                    "verification": True,
                })
        return steps
    return []


def create_task(db: Session, user_id: str, goal: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
    clean_goal = str(goal or "").strip()[:240]
    if not clean_goal:
        raise ValueError("goal is required")
    row = LunaTask(
        task_id=_new_task_id(),
        user_id=user_id,
        goal=clean_goal,
        status="pending",
        current_step=0,
        steps=_normalize_steps(steps),
        error=None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _task_payload(row)


def get_task(db: Session, user_id: str, task_id: str) -> Optional[dict[str, Any]]:
    row = db.query(LunaTask).filter_by(user_id=user_id, task_id=task_id).first()
    return _task_payload(row) if row else None


def cancel_task(db: Session, user_id: str, task_id: str) -> Optional[dict[str, Any]]:
    row = db.query(LunaTask).filter_by(user_id=user_id, task_id=task_id).first()
    if row is None:
        return None
    if row.status not in {"completed", "cancelled"}:
        row.status = "cancelled"
        row.error = row.error or "cancelled by user"
        row.updated_at = _now()
        db.commit()
        db.refresh(row)
    return _task_payload(row)


def list_tasks(db: Session, user_id: str, limit: int = 20) -> list[dict[str, Any]]:
    rows = (
        db.query(LunaTask)
        .filter_by(user_id=user_id)
        .order_by(LunaTask.updated_at.desc(), LunaTask.id.desc())
        .limit(max(1, min(limit, 100)))
        .all()
    )
    return [_task_payload(row) for row in rows]


async def execute_task(
    db: Session,
    user_id: str,
    task_id: str,
    *,
    wya_token: str | None = None,
    confirm_token: str | None = None,
    max_steps: int = 5,
) -> dict[str, Any]:
    row = db.query(LunaTask).filter_by(user_id=user_id, task_id=task_id).first()
    if row is None:
        raise KeyError("task not found")
    steps = row.steps if isinstance(row.steps, list) else []
    if row.status in {"completed", "cancelled"}:
        return _task_payload(row)
    # Resume: a failed step is retried from the same position.
    if row.status == "failed":
        row.status = "pending"
        row.error = None
    row.status = "running"
    row.error = None
    executed = 0
    i = max(0, int(row.current_step or 0))
    pending_confirm_used = False
    while i < len(steps) and executed < max(1, min(max_steps, 20)):
        step = steps[i] if isinstance(steps[i], dict) else {"tool": "", "args": {}}
        tool = str(step.get("tool") or "")
        args = step.get("args") if isinstance(step.get("args"), dict) else {}
        max_attempts = max(1, min(int(step.get("max_attempts") or 1), 3))
        step_token = None
        if confirm_token and step.get("status") == "awaiting_confirmation" and not pending_confirm_used:
            step_token = confirm_token
            pending_confirm_used = True
        while True:
            step["status"] = "running"
            step["attempts"] = int(step.get("attempts") or 0) + 1
            row.steps = list(steps)
            row.current_step = i
            db.commit()
            result = await luna_tools.execute_tool(tool, user_id, db, args, wya_token=wya_token, confirm_token=step_token)
            payload = result.model_dump()
            step["result"] = {
                "ok": payload.get("ok"),
                "tool": payload.get("tool"),
                "data": payload.get("data"),
                "error": payload.get("error"),
                "confirmation_required": payload.get("confirmation_required"),
                "confirmation_prompt": payload.get("confirmation_prompt"),
                "confirmation_token": payload.get("confirmation_token"),
            }
            if payload.get("confirmation_required"):
                step["status"] = "awaiting_confirmation"
                row.status = "awaiting_confirmation"
                row.steps = list(steps)
                row.current_step = i
                row.updated_at = _now()
                db.commit()
                db.refresh(row)
                return _task_payload(row)
            if payload.get("ok"):
                step["status"] = "completed"
                step["error"] = None
                i += 1
                executed += 1
                row.current_step = i
                row.steps = list(steps)
                row.updated_at = _now()
                db.commit()
                break
            err = str(payload.get("error") or "tool failed")[:300]
            step["error"] = err
            # Bad/expired confirmation: keep awaiting so user can retry confirmation.
            if step_token and "confirmation" in err.lower():
                step["status"] = "awaiting_confirmation"
                row.status = "awaiting_confirmation"
                row.steps = list(steps)
                row.current_step = i
                row.updated_at = _now()
                db.commit()
                db.refresh(row)
                return _task_payload(row)
            retryable = not step_token and int(step.get("attempts") or 0) < max_attempts
            if retryable:
                step["status"] = "pending_retry"
                row.steps = list(steps)
                row.current_step = i
                row.updated_at = _now()
                db.commit()
                continue
            step["status"] = "failed"
            row.status = "failed"
            row.error = err
            row.steps = list(steps)
            row.current_step = i
            row.updated_at = _now()
            db.commit()
            db.refresh(row)
            return _task_payload(row)

    row = db.query(LunaTask).filter_by(user_id=user_id, task_id=task_id).first()
    if row is None:
        raise KeyError("task not found")
    if i >= len(steps):
        row.status = "completed"
        row.error = None
    elif row.status == "running":
        row.status = "pending"
    row.steps = list(steps)
    row.current_step = i
    row.updated_at = _now()
    db.commit()
    db.refresh(row)
    return _task_payload(row)
