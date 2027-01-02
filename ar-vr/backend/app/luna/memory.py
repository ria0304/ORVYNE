"""Luna personal memory engine.

User-scoped, categorized memory (short_term / long_term / episodic) that
persists across sessions. Memories are explicit, user-owned and subject to
inspection, correction and deletion. Never stores secrets; never leaks across
accounts.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from .. import database

logger = logging.getLogger(__name__)

MEMORY_CATEGORIES = ("short_term", "long_term", "episodic")
CONFIDENCE_LEVELS = ("low", "medium", "high")
MAX_MEMORY_CONTENT_CHARS = 2000
MAX_MEMORY_SOURCE_CHARS = 120
DEFAULT_RETENTION_DAYS = 365


class MemoryCategory(str, Enum):
    SHORT_TERM = "short_term"
    LONG_TERM = "long_term"
    EPISODIC = "episodic"


class MemoryConfidence(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class MemoryCreateRequest(BaseModel):
    category: MemoryCategory = MemoryCategory.LONG_TERM
    content: str = Field(min_length=1, max_length=MAX_MEMORY_CONTENT_CHARS)
    source: Optional[str] = Field(default=None, max_length=MAX_MEMORY_SOURCE_CHARS)
    confidence: MemoryConfidence = MemoryConfidence.MEDIUM
    importance: int = Field(default=5, ge=1, le=10)
    expires_in_days: Optional[int] = Field(default=None, ge=1, le=3650)
    approved: bool = False

    @field_validator("content")
    @classmethod
    def _no_secrets(cls, value: str) -> str:
        lowered = value.lower()
        for token in ("sk-", "secret", "password", "api_key", "token", "authorization", "bearer "):
            if token in lowered:
                raise ValueError("memory content must not contain secrets or credentials")
        return value


class MemoryUpdateRequest(BaseModel):
    content: Optional[str] = Field(default=None, max_length=MAX_MEMORY_CONTENT_CHARS)
    category: Optional[MemoryCategory] = None
    confidence: Optional[MemoryConfidence] = None
    importance: Optional[int] = Field(default=None, ge=1, le=10)
    expires_in_days: Optional[int] = Field(default=None, ge=1, le=3650)
    approved: Optional[bool] = None


class MemoryResponse(BaseModel):
    memory_id: str
    user_id: str
    category: str
    content: str
    source: Optional[str]
    confidence: str
    importance: int
    expires_at: Optional[str]
    approved: bool
    updated_at: str
    created_at: str


class MemoryListResponse(BaseModel):
    memories: list[MemoryResponse]
    total: int


class MemoryOptOut(BaseModel):
    memory_enabled: bool


@dataclass
class MemoryOptOutState:
    user_id: str
    memory_enabled: bool
    updated_at: Optional[str]


def _new_memory_id() -> str:
    return f"mem_{uuid.uuid4().hex[:16]}"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _now_dt() -> datetime:
    return datetime.now(timezone.utc)


def _is_expired(row: database.LunaMemory) -> bool:
    if row.expires_at is None:
        return False
    try:
        return row.expires_at < _now_dt()
    except Exception:
        logger.warning("unexpected error in %s", "_is_expired", exc_info=True)
        return False


def create_memory(
    db: Session,
    user_id: str,
    request: MemoryCreateRequest,
) -> MemoryResponse:
    """Create a new memory for the authenticated user. User-scoped only."""
    if not is_memory_enabled(db, user_id):
        raise ValueError("Luna memory is disabled for this user")
    memory_id = _new_memory_id()
    expires_at = None
    if request.expires_in_days is not None:
        expires_at = datetime.fromtimestamp(
            __import__("time").time() + request.expires_in_days * 86400, tz=timezone.utc
        )
    row = database.LunaMemory(
        memory_id=memory_id,
        user_id=user_id,
        category=request.category,
        content=request.content,
        source=request.source,
        confidence=request.confidence,
        importance=request.importance,
        expires_at=expires_at,
        approved=request.approved,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _row_to_response(row)


def get_memory(db: Session, user_id: str, memory_id: str) -> Optional[MemoryResponse]:
    """Fetch one memory if it belongs to the user and is not expired."""
    row = (
        db.query(database.LunaMemory)
        .filter_by(user_id=user_id, memory_id=memory_id)
        .first()
    )
    if row is None:
        return None
    if _is_expired(row):
        return None
    return _row_to_response(row)


def list_memory(
    db: Session,
    user_id: str,
    category: Optional[str] = None,
    approved_only: bool = False,
    include_expired: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> MemoryListResponse:
    """List memories for the authenticated user, newest first."""
    # The opt-out flag lives in the same table but is a control, not a memory:
    # it is only reachable through the dedicated opt-out endpoints.
    query = db.query(database.LunaMemory).filter(
        database.LunaMemory.user_id == user_id,
        database.LunaMemory.memory_id != _MEMORY_ENABLED_KEY,
    )
    if category:
        query = query.filter_by(category=category)
    if approved_only:
        query = query.filter_by(approved=True)
    rows = query.order_by(database.LunaMemory.updated_at.desc(), database.LunaMemory.id.desc()).offset(offset).limit(max(limit * 3, limit)).all()
    memories = []
    for row in rows:
        if not include_expired and _is_expired(row):
            continue
        memories.append(_row_to_response(row))
        if len(memories) >= limit:
            break
    return MemoryListResponse(memories=memories, total=len(memories))


def _tokenize(text: str) -> set[str]:
    import re
    return {t for t in re.findall(r"[a-z0-9']+", (text or "").lower()) if len(t) > 2}


def _confidence_weight(confidence: str | None) -> float:
    return {"high": 1.0, "medium": 0.7, "low": 0.4}.get(str(confidence or "medium").lower(), 0.6)


def _category_weight(category: str | None) -> float:
    # Long-term preferences are most useful by default; episodic/short-term get
    # a recency bump below when they are recent.
    return {"long_term": 1.0, "episodic": 0.9, "short_term": 0.75}.get(str(category or "").lower(), 0.8)


def retrieve_relevant_memories(
    db: Session,
    user_id: str,
    query: str = "",
    *,
    category: Optional[str] = None,
    limit: int = 8,
    now: Optional[datetime] = None,
) -> MemoryListResponse:
    """Retrieve memories most relevant to a query for the authenticated user.

    Scoring is deterministic and local (no embeddings): lexical overlap with the
    query plus importance/confidence/recency. Expired memories are excluded and
    the opt-out control row is never returned. When query is empty, falls back
    to highest-value recent memories.
    """
    if not is_memory_enabled(db, user_id):
        return MemoryListResponse(memories=[], total=0)
    now_dt = now or _now_dt()
    q = db.query(database.LunaMemory).filter(
        database.LunaMemory.user_id == user_id,
        database.LunaMemory.memory_id != _MEMORY_ENABLED_KEY,
    )
    if category:
        q = q.filter_by(category=category)
    # Bounded candidate set: enough for scoring, never unbounded.
    rows = q.order_by(database.LunaMemory.updated_at.desc(), database.LunaMemory.id.desc()).limit(200).all()
    query_terms = _tokenize(query)
    scored: list[tuple[float, datetime, MemoryResponse]] = []
    for row in rows:
        if _is_expired(row):
            continue
        content = row.content or ""
        content_terms = _tokenize(content)
        overlap = 0.0
        if query_terms:
            matched = query_terms & content_terms
            if matched:
                overlap = len(matched) / max(1, len(query_terms))
                # Phrase/substring bonus for exact intent phrases.
                lowered = (query or "").lower()
                if lowered and lowered.strip() in content.lower():
                    overlap = min(1.0, overlap + 0.35)
            # Light semantic aliases for common Luna intents.
            aliases = {
                "outfit": {"wear", "style", "look", "clothes", "wardrobe"},
                "colour": {"color", "palette", "shade"},
                "color": {"colour", "palette", "shade"},
                "jewellery": {"jewelry", "ring", "necklace", "earring"},
                "jewelry": {"jewellery", "ring", "necklace", "earring"},
                "home": {"room", "house", "furniture", "decor"},
                "food": {"restaurant", "cafe", "dinner", "lunch"},
            }
            for term in list(query_terms):
                for alias in aliases.get(term, set()):
                    if alias in content_terms:
                        overlap = min(1.0, overlap + 0.1)
        importance = max(1, min(10, int(row.importance or 5))) / 10.0
        confidence = _confidence_weight(getattr(row, "confidence", None))
        category_w = _category_weight(getattr(row, "category", None))
        updated = row.updated_at or row.created_at or now_dt
        upd = updated.replace(tzinfo=None) if getattr(updated, "tzinfo", None) is not None else updated
        now_naive = now_dt.replace(tzinfo=None) if getattr(now_dt, "tzinfo", None) is not None else now_dt
        age_days = max(0.0, (now_naive - upd).total_seconds() / 86400.0)
        recency = 1.0 / (1.0 + (age_days / 30.0))
        approved_bonus = 0.15 if bool(row.approved) else 0.0
        # No-query mode: prefer important/approved/recent memories.
        if not query_terms:
            score = (0.45 * importance) + (0.25 * recency) + (0.15 * confidence) + (0.15 * category_w) + approved_bonus
        else:
            score = (0.55 * overlap) + (0.20 * importance) + (0.10 * recency) + (0.05 * confidence) + (0.05 * category_w) + approved_bonus
            # Ignore totally irrelevant rows when a concrete query was asked.
            if overlap == 0.0 and importance < 0.8 and not bool(row.approved):
                continue
        scored.append((score, updated, _row_to_response(row)))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    memories = [item[2] for item in scored[: max(1, min(limit, 50))]]
    return MemoryListResponse(memories=memories, total=len(memories))


def update_memory(
    db: Session,
    user_id: str,
    memory_id: str,
    request: MemoryUpdateRequest,
) -> Optional[MemoryResponse]:
    """Correct/update a memory owned by the user. Never lets one user touch another's."""
    if memory_id == _MEMORY_ENABLED_KEY:
        return None
    row = (
        db.query(database.LunaMemory)
        .filter_by(user_id=user_id, memory_id=memory_id)
        .first()
    )
    if row is None:
        return None
    if request.content is not None:
        row.content = request.content
    if request.category is not None:
        row.category = request.category
    if request.confidence is not None:
        row.confidence = request.confidence
    if request.importance is not None:
        row.importance = request.importance
    if request.expires_in_days is not None:
        row.expires_at = (
            datetime.fromtimestamp(__import__("time").time() + request.expires_in_days * 86400, tz=timezone.utc)
            if request.expires_in_days is not None
            else None
        )
    if request.approved is not None:
        row.approved = request.approved
    db.commit()
    db.refresh(row)
    return _row_to_response(row)


def delete_memory(db: Session, user_id: str, memory_id: str) -> bool:
    """Delete one memory owned by the user."""
    if memory_id == _MEMORY_ENABLED_KEY:
        return False
    row = (
        db.query(database.LunaMemory)
        .filter_by(user_id=user_id, memory_id=memory_id)
        .first()
    )
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True


def _row_to_response(row: database.LunaMemory) -> MemoryResponse:
    return MemoryResponse(
        memory_id=row.memory_id,
        user_id=row.user_id,
        category=row.category,
        content=row.content,
        source=row.source,
        confidence=row.confidence,
        importance=row.importance,
        expires_at=row.expires_at.isoformat() if row.expires_at else None,
        approved=row.approved,
        updated_at=row.updated_at.isoformat() if row.updated_at else None,
        created_at=row.created_at.isoformat() if row.created_at else None,
    )


# ── Opt-out / retention ──────────────────────────────────────────────────────

_MEMORY_ENABLED_KEY = "luna_memory_enabled"


def get_memory_opt_out(db: Session, user_id: str) -> MemoryOptOutState:
    """Read the memory opt-out flag stored as a short_term preference-like row."""
    row = (
        db.query(database.LunaMemory)
        .filter_by(user_id=user_id, memory_id=_MEMORY_ENABLED_KEY)
        .first()
    )
    enabled = True
    updated_at = None
    if row is not None:
        enabled = bool(row.approved)  # reuse approved column as the enabled flag
        updated_at = row.updated_at
    return MemoryOptOutState(
        user_id=user_id,
        memory_enabled=enabled,
        updated_at=updated_at.isoformat() if updated_at else None,
    )


def set_memory_opt_out(db: Session, user_id: str, memory_enabled: bool) -> MemoryOptOutState:
    """Enable or disable personal memory for the user."""
    memory_id = _MEMORY_ENABLED_KEY
    row = (
        db.query(database.LunaMemory)
        .filter_by(user_id=user_id, memory_id=memory_id)
        .first()
    )
    if row is None:
        row = database.LunaMemory(
            memory_id=memory_id,
            user_id=user_id,
            category="short_term",
            content="memory opt-out flag",
            source="system",
            confidence="high",
            importance=1,
            approved=memory_enabled,
        )
        db.add(row)
    else:
        row.approved = memory_enabled
    db.commit()
    db.refresh(row)
    return MemoryOptOutState(
        user_id=user_id,
        memory_enabled=bool(row.approved),
        updated_at=row.updated_at.isoformat() if row.updated_at else None,
    )


def is_memory_enabled(db: Session, user_id: str) -> bool:
    """Whether personal memory is enabled for the user (defaults on)."""
    return get_memory_opt_out(db, user_id).memory_enabled
