"""Luna companion identity.

Every ORVYNE account owns exactly one Luna. This module is the single source
of truth for that identity: it provisions the row lazily on first use, applies
validated cosmetic updates, and serialises it for the API.

Identity (this module) is deliberately separate from ``LunaState`` (following,
expression, battery, speech) and from conversational memory. The 3D robot can
therefore keep its identity and physical behaviour working even when the AI
provider is unavailable.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import database

DEFAULT_NAME = "Luna"
DEFAULT_SHELL_COLOR = "#4a3d67"
DEFAULT_EYE_COLOR = "#00ffcc"
DEFAULT_ACCENT_COLOR = "#5d5185"
DEFAULT_THEME = "companion"
DEFAULT_ACCESSORY = "none"

ALLOWED_THEMES = ("companion", "aurora", "ember", "mint", "midnight")
ALLOWED_ACCESSORIES = ("none", "antenna", "visor", "halo")

_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
MAX_NAME_LENGTH = 40

# Time-of-day based expression scheduling
LUNA_EXPRESSION_SCHEDULE: Dict[int, str] = {
    0: "sleepy", 1: "sleepy", 2: "sleepy", 3: "sleepy", 4: "sleepy", 5: "sleepy",
    6: "happy", 7: "happy", 8: "happy", 9: "happy", 10: "happy", 11: "happy",
    12: "thinking", 13: "thinking", 14: "thinking", 15: "thinking",
    16: "idle", 17: "idle", 18: "idle", 19: "idle",
    20: "happy", 21: "happy", 22: "happy", 23: "sleepy",
}


def _clean_name(raw: Any) -> str:
    if not isinstance(raw, str):
        return DEFAULT_NAME
    name = " ".join(raw.split())
    if not name:
        return DEFAULT_NAME
    return name[:MAX_NAME_LENGTH]


def _clean_color(raw: Any, default: str) -> str:
    if isinstance(raw, str) and _HEX_COLOR.fullmatch(raw.strip()):
        return raw.strip().lower()
    return default


def _clean_choice(raw: Any, allowed: tuple[str, ...], default: str) -> str:
    if isinstance(raw, str) and raw.strip().lower() in allowed:
        return raw.strip().lower()
    return default


def luna_expression_for_hour(hour: int) -> str:
    """Get Luna's expression based on the hour of day (0-23)."""
    return LUNA_EXPRESSION_SCHEDULE.get(hour, "idle")


def companion_to_dict(row: database.LunaCompanion) -> Dict[str, Any]:
    """Serialise one companion row. Never includes another user's data."""
    return {
        "user_id": row.user_id,
        "name": row.name,
        "shell_color": row.shell_color,
        "eye_color": row.eye_color,
        "accent_color": row.accent_color,
        "theme": row.theme,
        "accessory": row.accessory,
        "share_in_presence": bool(row.share_in_presence),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def get_or_create(db: Session, user_id: str) -> database.LunaCompanion:
    """Return the user's single Luna, provisioning defaults on first use.

    Two concurrent first requests race on the unique ``user_id`` index; the
    loser rolls back and returns the winner's row instead of creating a second
    companion.
    """
    row = db.query(database.LunaCompanion).filter_by(user_id=user_id).first()
    if row is not None:
        return row
    row = database.LunaCompanion(
        user_id=user_id,
        name=DEFAULT_NAME,
        shell_color=DEFAULT_SHELL_COLOR,
        eye_color=DEFAULT_EYE_COLOR,
        accent_color=DEFAULT_ACCENT_COLOR,
        theme=DEFAULT_THEME,
        accessory=DEFAULT_ACCESSORY,
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.query(database.LunaCompanion).filter_by(user_id=user_id).first()
        if existing is None:
            raise
        return existing
    db.refresh(row)
    return row


def apply_update(
    db: Session,
    row: database.LunaCompanion,
    updates: Dict[str, Optional[Any]],
) -> database.LunaCompanion:
    """Apply already-shape-validated cosmetic updates and persist them.

    Unknown keys are ignored here because the API schema rejects them first;
    this function still normalises values so a direct caller cannot write an
    invalid colour or theme.
    """
    if "name" in updates and updates["name"] is not None:
        row.name = _clean_name(updates["name"])
    if "shell_color" in updates and updates["shell_color"] is not None:
        row.shell_color = _clean_color(updates["shell_color"], row.shell_color)
    if "eye_color" in updates and updates["eye_color"] is not None:
        row.eye_color = _clean_color(updates["eye_color"], row.eye_color)
    if "accent_color" in updates and updates["accent_color"] is not None:
        row.accent_color = _clean_color(updates["accent_color"], row.accent_color)
    if "theme" in updates and updates["theme"] is not None:
        row.theme = _clean_choice(updates["theme"], ALLOWED_THEMES, row.theme)
    if "accessory" in updates and updates["accessory"] is not None:
        row.accessory = _clean_choice(updates["accessory"], ALLOWED_ACCESSORIES, row.accessory)
    if "share_in_presence" in updates and updates["share_in_presence"] is not None:
        row.share_in_presence = bool(updates["share_in_presence"])
    db.commit()
    db.refresh(row)
    return row
