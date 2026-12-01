"""Luna proactive suggestion engine.

Event-driven, non-intrusive suggestions based on actual ORVYNE events.
Deterministic rules decide eligibility; the LLM is invoked only when
natural-language generation adds value.

- Relevance thresholds
- Per-category cooldowns and duplicate suppression
- User preferences, quiet mode and per-category controls
- Explicit dismissal; no repeated interruptions
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from dataclasses import dataclass, field
from typing import Any, Optional

from sqlalchemy.orm import Session

from . import database
from .luna_context import LunaContextEngine

SUGGESTION_CATEGORIES = (
    "unfinished_design",
    "completed_craft",
    "venue_entry",
    "saved_outfit",
    "returned_to_room",
    "unfinished_objective",
)

# Per-category minimum cooldown between suggestions (seconds).
COOLDOWN_SECONDS = {
    "unfinished_design": 1800,
    "completed_craft": 900,
    "venue_entry": 600,
    "saved_outfit": 1200,
    "returned_to_room": 900,
    "unfinished_objective": 1800,
}

RELEVANCE_THRESHOLD = 0.5

# In-memory delivery timestamps keyed by (user_id, category). Used for
# cooldowns because SQLite TIMESTAMP round-trips are timezone-sensitive.
_LAST_DELIVERY: dict[tuple[str, str], float] = {}
_MAX_LAST_DELIVERY = 500


@dataclass
class ProactiveConfig:
    enabled: bool = True
    quiet_mode: bool = False
    per_category: dict[str, bool] = field(default_factory=lambda: {c: True for c in SUGGESTION_CATEGORIES})


@dataclass
class Suggestion:
    category: str
    title: str
    body: str
    relevance: float
    action: Optional[str] = None  # tool name to offer
    action_args: dict[str, Any] = field(default_factory=dict)


def _category_enabled(config: ProactiveConfig, category: str) -> bool:
    return config.enabled and not config.quiet_mode and config.per_category.get(category, True)


def _recently_delivered(user_id: str, category: str, cooldown: float) -> bool:
    epoch = _LAST_DELIVERY.get((user_id, category))
    if epoch is None:
        return False
    return (time.time() - epoch) < cooldown


def _dismissed(db: Session, user_id: str, category: str) -> bool:
    row = (
        db.query(database.LunaProactiveSuggestion)
        .filter_by(user_id=user_id, category=category)
        .order_by(database.LunaProactiveSuggestion.delivered_at.desc())
        .first()
    )
    return row is not None and row.dismissed_at is not None


def _record_suggestion(db: Session, user_id: str, category: str, title: str, body: str) -> None:
    suggestion_id = f"sugg_{category}_{int(time.time())}"
    existing = (
        db.query(database.LunaProactiveSuggestion)
        .filter_by(user_id=user_id, suggestion_id=suggestion_id)
        .first()
    )
    if existing:
        return
    row = database.LunaProactiveSuggestion(
        suggestion_id=suggestion_id,
        user_id=user_id,
        category=category,
        title=title,
        body=body,
        enabled=True,
    )
    db.add(row)
    db.commit()
    # Track delivery epoch in memory for cooldown enforcement.
    if len(_LAST_DELIVERY) >= _MAX_LAST_DELIVERY:
        _LAST_DELIVERY.pop(next(iter(_LAST_DELIVERY)))
    _LAST_DELIVERY[(user_id, category)] = time.time()


def _dismiss_category(db: Session, user_id: str, category: str) -> None:
    row = (
        db.query(database.LunaProactiveSuggestion)
        .filter_by(user_id=user_id, category=category)
        .order_by(database.LunaProactiveSuggestion.delivered_at.desc())
        .first()
    )
    if row is None:
        row = database.LunaProactiveSuggestion(
            suggestion_id=f"dismissed_{category}_{int(time.time())}",
            user_id=user_id,
            category=category,
            title="dismissed",
            body="dismissed",
            enabled=False,
        )
        db.add(row)
    else:
        row.dismissed_at = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
    db.commit()


class ProactiveEngine:
    """Decides which proactive suggestions are eligible right now."""

    def __init__(self, user_id: str, db: Session, config: Optional[ProactiveConfig] = None):
        self.user_id = user_id
        self.db = db
        self.config = config or ProactiveConfig()

    def eligible(self, context) -> list[Suggestion]:
        """Return eligible suggestions for the current context snapshot."""
        if not self.config.enabled or self.config.quiet_mode:
            return []

        out: list[Suggestion] = []

        # unfinished_design: user has a saved jewellery design with no recent activity.
        if _category_enabled(self.config, "unfinished_design"):
            jewellery = getattr(context, "jewellery", None)
            value = jewellery.value if jewellery else None
            designs = (value or {}).get("saved_designs", []) if isinstance(value, dict) else []
            if designs and not _recently_delivered(self.user_id, "unfinished_design", COOLDOWN_SECONDS["unfinished_design"]):
                out.append(Suggestion(
                    category="unfinished_design",
                    title="Continue a jewellery design",
                    body=f"You have {len(designs)} saved jewellery design(s). Would you like to resume one?",
                    relevance=0.7,
                    action="get_jewellery",
                ))

        # completed_craft: a crafting job is ready.
        if _category_enabled(self.config, "completed_craft"):
            activity = getattr(context, "activity", None)
            value = activity.value if activity else None
            crafting = (value or {}).get("crafting", []) if isinstance(value, dict) else []
            ready = [c for c in crafting if c.get("status") == "ready"]
            if ready and not _recently_delivered(self.user_id, "completed_craft", COOLDOWN_SECONDS["completed_craft"]):
                out.append(Suggestion(
                    category="completed_craft",
                    title="A crafting job is ready",
                    body=f"A crafting job ({ready[0].get('recipe') if isinstance(ready[0], dict) else 'item'}) is ready to collect.",
                    relevance=0.8,
                    action="get_inventory",
                ))

        # unfinished_objective: there are recent unfinished activities.
        if _category_enabled(self.config, "unfinished_objective"):
            activity = getattr(context, "activity", None)
            value = activity.value if activity else None
            crafting = (value or {}).get("crafting", []) if isinstance(value, dict) else []
            running = [c for c in crafting if c.get("status") == "running"]
            if running and not _recently_delivered(self.user_id, "unfinished_objective", COOLDOWN_SECONDS["unfinished_objective"]):
                out.append(Suggestion(
                    category="unfinished_objective",
                    title="Resume a crafting job",
                    body=f"You have {len(running)} crafting job(s) in progress. Would you like to check on them?",
                    relevance=0.6,
                    action="get_inventory",
                ))

        # saved_outfit: a saved outfit exists for the current room/activity.
        if _category_enabled(self.config, "saved_outfit"):
            wardrobe = getattr(context, "wardrobe", None)
            value = wardrobe.value if wardrobe else None
            outfits = (value or {}).get("saved_outfits", []) if isinstance(value, dict) else []
            if outfits and not _recently_delivered(self.user_id, "saved_outfit", COOLDOWN_SECONDS["saved_outfit"]):
                out.append(Suggestion(
                    category="saved_outfit",
                    title="A saved outfit may suit the occasion",
                    body=f"You have {len(outfits)} saved outfit(s). Would you like to see one?",
                    relevance=0.55,
                    action="get_wardrobe",
                ))

        # Sort by relevance desc, apply threshold.
        out = [s for s in out if s.relevance >= RELEVANCE_THRESHOLD]
        out.sort(key=lambda s: s.relevance, reverse=True)
        return out

    def deliver(self, suggestion: Suggestion) -> Optional[str]:
        """Persist a delivered suggestion and return its id (or None if suppressed)."""
        category = suggestion.category
        if not _category_enabled(self.config, category):
            return None
        cooldown = COOLDOWN_SECONDS.get(category, 900)
        if _recently_delivered(self.user_id, category, cooldown):
            return None
        if _dismissed(self.db, self.user_id, category):
            return None
        _record_suggestion(self.db, self.user_id, category, suggestion.title, suggestion.body)
        return suggestion.category

    def dismiss(self, category: str) -> bool:
        _dismiss_category(self.db, self.user_id, category)
        return True

    def set_config(self, config: ProactiveConfig) -> None:
        self.config = config


def build_proactive_config(enabled: bool = True, quiet_mode: bool = False,
                           categories: Optional[dict[str, bool]] = None) -> ProactiveConfig:
    per_category = {c: True for c in SUGGESTION_CATEGORIES}
    if categories:
        per_category.update(categories)
    return ProactiveConfig(enabled=enabled, quiet_mode=quiet_mode, per_category=per_category)
