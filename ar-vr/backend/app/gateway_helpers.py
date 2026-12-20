"""Shared gateway endpoint helpers (extracted from main.py).

Activity recording, story advancement and admin gating used across the
endpoint routers. Behaviour is unchanged; main.py and the routes_* modules
import these names from here.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import uuid
from typing import Any, Dict

import httpx
from fastapi import HTTPException

from ..app import config, database, mall
from .services import progression_service, story_service

logger = logging.getLogger(__name__)


def _advance_story_for_activity(user_id: str, activity: str, **kwargs: Any) -> None:
    """Best-effort story progression from a real activity; never breaks the request."""
    db = database.get_db_session()
    try:
        story_service.advance_for_activity(db, user_id, activity, **kwargs)
    except Exception:
        logger.debug("story activity advance failed for %s/%s", user_id, activity, exc_info=True)
    finally:
        db.close()


def _is_admin_user(user_id: str) -> bool:
    admins = {x.strip() for x in str(getattr(config, "ADMIN_USER_IDS", "") or os.getenv("ORVYNE_ADMIN_USER_IDS", "")).split(",") if x.strip()}
    if user_id in admins:
        return True
    email_admins = {
        x.strip().lower()
        for x in str(getattr(config, "ADMIN_EMAILS", "") or os.getenv("ORVYNE_ADMIN_EMAILS", "")).split(",")
        if x.strip()
    }
    if not email_admins:
        return False
    db = database.get_db_session()
    try:
        account = db.query(database.Account).filter_by(id=user_id).first()
        email = str(getattr(account, "email", "") or "").strip().lower()
        return bool(email and email in email_admins)
    except Exception:
        logger.warning("unexpected error in %s", "_is_admin_user", exc_info=True)
        return False
    finally:
        db.close()


def _require_admin(user_id: str) -> None:
    if not _is_admin_user(user_id):
        raise HTTPException(status_code=403, detail="Admin access required")

def downstream_error(service: str, exc: Exception) -> HTTPException:
    """Map a failed downstream call to an honest HTTP error (never a 200)."""
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        detail = f"{service} returned {code}"
        try:
            body = exc.response.json()
            msg = body.get("detail") or body.get("message") or (body.get("error") or {}).get("message")
            if isinstance(msg, str):
                detail += f": {msg[:160]}"
        except (json.JSONDecodeError, ValueError):
            pass  # unable to parse error body; detail already contains status code
        if code in (400, 404, 409, 413, 415, 422):
            return HTTPException(status_code=code, detail=detail)
        if code in (401, 403):
            return HTTPException(status_code=424, detail=f"{detail} (the {service} session was rejected; sign in again)")
        if code == 503:
            return HTTPException(status_code=503, detail=detail)
        if code == 429:
            # Preserve 429 with Retry‑After when available; do not convert to 502.
            retry_after = exc.response.headers.get("retry-after")
            if retry_after:
                return HTTPException(status_code=429, detail=detail, headers={"Retry-After": retry_after})
            return HTTPException(status_code=429, detail=detail)
        return HTTPException(status_code=502, detail=detail)
    if isinstance(exc, (httpx.TransportError, httpx.TimeoutException)):
        return HTTPException(status_code=503, detail=f"{service} is unavailable")
    return HTTPException(status_code=502, detail=f"{service} call failed: {str(exc)[:100]}")


def _raise_mall_error(error: mall.MallError) -> None:
    raise HTTPException(
        status_code=error.status_code,
        detail={"message": error.detail, "reason": error.reason},
    )

def _activity_dedupe(kind: str, material: Any) -> str:
    """Stable XP dedupe key from the request/entity material of an action.

    Reward-bearing activities must pass one of these (or an entity key) so a
    retried/replayed POST cannot farm XP: the same material dedupes forever in
    ``progression_events``; genuinely new actions have new material.
    """
    digest = hashlib.sha256(
        json.dumps(material, sort_keys=True, default=str).encode("utf-8", "ignore")
    ).hexdigest()[:24]
    return f"{kind}:{digest}"


def _record_activity(
    user_id: str,
    kind: str,
    detail: Dict[str, Any] | None = None,
    db: Any = None,
    dedupe_key: str | None = None,
) -> None:
    owns_session = db is None
    session = db or database.get_db_session()
    try:
        session.add(database.ActivityEvents(
            user_id=user_id,
            event_id=f"{kind}-{uuid.uuid4().hex[:12]}",
            kind=kind,
            detail=detail or {},
        ))
        progression_service.emit_world_event(
            session,
            user_id,
            kind,
            detail=detail or {},
            dedupe_key=dedupe_key,
        )
        session.commit()
    except Exception as e:
        session.rollback()
        logger.warning("Activity event could not be recorded (%s): %s", kind, e, exc_info=True)
    finally:
        if owns_session:
            session.close()
