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

import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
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


# ── Persistent configuration ──────────────────────────────────────────────
#
# Configuration is always read from (and written to) the database. There is no
# process-local cache: with several workers a cache would serve stale settings
# after another worker updated them.

def _config_from_row(row: Optional[database.LunaProactiveConfig]) -> ProactiveConfig:
    per_category = {c: True for c in SUGGESTION_CATEGORIES}
    if row is None:
        return ProactiveConfig(per_category=per_category)
    if isinstance(row.per_category, dict):
        per_category.update(row.per_category)
    return ProactiveConfig(
        enabled=bool(row.enabled),
        quiet_mode=bool(row.quiet_mode),
        per_category=per_category,
    )


def get_proactive_config(db: Session, user_id: str) -> ProactiveConfig:
    """Load the user's persisted proactive configuration, with defaults."""
    # Drop any stale identity-map state so a long-lived session sees updates
    # committed by other workers.
    db.expire_all()
    row = db.query(database.LunaProactiveConfig).filter_by(user_id=user_id).first()
    return _config_from_row(row)


def set_proactive_config(db: Session, user_id: str, enabled: Optional[bool] = None,
                         quiet_mode: Optional[bool] = None,
                         categories: Optional[dict[str, bool]] = None) -> ProactiveConfig:
    """Update the user's persisted proactive configuration."""
    row = db.query(database.LunaProactiveConfig).filter_by(user_id=user_id).first()
    if row is None:
        row = database.LunaProactiveConfig(
            user_id=user_id,
            enabled=True,
            quiet_mode=False,
            per_category={c: True for c in SUGGESTION_CATEGORIES},
        )
        try:
            with db.begin_nested():
                db.add(row)
        except IntegrityError:
            # Another worker created the row first; update that one instead.
            row = db.query(database.LunaProactiveConfig).filter_by(user_id=user_id).one()
    if enabled is not None:
        row.enabled = bool(enabled)
    if quiet_mode is not None:
        row.quiet_mode = bool(quiet_mode)
    if categories is not None:
        merged = {c: True for c in SUGGESTION_CATEGORIES}
        if isinstance(row.per_category, dict):
            merged.update(row.per_category)
        merged.update(categories)
        row.per_category = merged
        # Re-enabling a category clears a previous dismissal, as documented.
        State = database.LunaProactiveState
        for category, is_enabled in categories.items():
            if is_enabled and category in SUGGESTION_CATEGORIES:
                db.execute(
                    update(State)
                    .where(State.user_id == user_id, State.category == category)
                    .values(dismissed_at=None)
                )
    db.commit()
    db.refresh(row)
    return _config_from_row(row)


# ── Persistent cooldown / dismissal state ─────────────────────────────────
#
# luna_proactive_state holds one row per (user, category). Delivery claims it
# with a single conditional UPDATE (or a unique INSERT the first time), so the
# database arbitrates concurrent requests.

def _state_row(db: Session, user_id: str, category: str) -> Optional[database.LunaProactiveState]:
    return (
        db.query(database.LunaProactiveState)
        .filter_by(user_id=user_id, category=category)
        .first()
    )


def _recently_delivered(db: Session, user_id: str, category: str, cooldown: float) -> bool:
    """True while (user, category) is inside its cooldown window."""
    db.expire_all()
    row = _state_row(db, user_id, category)
    if row is None or not row.last_delivered_epoch:
        return False
    return (time.time() - float(row.last_delivered_epoch)) < cooldown


def _dismissed(db: Session, user_id: str, category: str) -> bool:
    db.expire_all()
    row = _state_row(db, user_id, category)
    return row is not None and row.dismissed_at is not None


def _claim_delivery(db: Session, user_id: str, category: str, cooldown: float) -> bool:
    """Atomically claim the right to deliver ``category`` to ``user_id`` now.

    Succeeds for exactly one caller per cooldown window, and never for a
    dismissed category. Returns False if another request already holds it.
    """
    State = database.LunaProactiveState
    now = time.time()
    claimed = db.execute(
        update(State)
        .where(
            State.user_id == user_id,
            State.category == category,
            State.dismissed_at.is_(None),
            State.last_delivered_epoch <= now - cooldown,
        )
        .values(last_delivered_epoch=now)
    ).rowcount
    if claimed == 1:
        db.commit()
        return True
    if _state_row(db, user_id, category) is not None:
        db.rollback()
        return False  # inside cooldown, or dismissed
    try:
        with db.begin_nested():
            db.add(State(user_id=user_id, category=category, last_delivered_epoch=now))
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        return False  # lost the first-delivery race


def _record_suggestion(db: Session, user_id: str, category: str, title: str, body: str) -> str:
    """Append to the delivery history (the cooldown itself lives in the state row)."""
    suggestion_id = f"sugg_{category}_{int(time.time())}_{secrets.token_hex(4)}"
    db.add(database.LunaProactiveSuggestion(
        suggestion_id=suggestion_id,
        user_id=user_id,
        category=category,
        title=title[:160],
        body=body,
        enabled=True,
        delivered_epoch=time.time(),
    ))
    db.commit()
    return suggestion_id


def _dismiss_category(db: Session, user_id: str, category: str) -> None:
    """Dismiss a category until the user re-enables it. Idempotent."""
    State = database.LunaProactiveState
    now = datetime.now(timezone.utc)
    updated = db.execute(
        update(State)
        .where(State.user_id == user_id, State.category == category)
        .values(dismissed_at=now)
    ).rowcount
    if updated == 0:
        try:
            with db.begin_nested():
                db.add(State(user_id=user_id, category=category, last_delivered_epoch=0.0, dismissed_at=now))
        except IntegrityError:
            db.execute(
                update(State)
                .where(State.user_id == user_id, State.category == category)
                .values(dismissed_at=now)
            )
    db.query(database.LunaProactiveSuggestion).filter_by(
        user_id=user_id, category=category, dismissed_at=None
    ).update({"dismissed_at": now}, synchronize_session=False)
    db.commit()


class ProactiveEngine:
    """Decides which proactive suggestions are eligible right now."""

    def __init__(self, user_id: str, db: Session, config: Optional[ProactiveConfig] = None):
        self.user_id = user_id
        self.db = db
        self.config = config or get_proactive_config(db, user_id)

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
            if designs and not _recently_delivered(self.db, self.user_id, "unfinished_design", COOLDOWN_SECONDS["unfinished_design"]):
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
            if ready and not _recently_delivered(self.db, self.user_id, "completed_craft", COOLDOWN_SECONDS["completed_craft"]):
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
            if running and not _recently_delivered(self.db, self.user_id, "unfinished_objective", COOLDOWN_SECONDS["unfinished_objective"]):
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
            if outfits and not _recently_delivered(self.db, self.user_id, "saved_outfit", COOLDOWN_SECONDS["saved_outfit"]):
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
        """Persist a delivered suggestion; return its category, or None if suppressed.

        The cooldown/dismissal check and the claim are one atomic database
        operation, so concurrent requests cannot deliver the same suggestion.
        """
        category = suggestion.category
        if not _category_enabled(self.config, category):
            return None
        cooldown = COOLDOWN_SECONDS.get(category, 900)
        if not _claim_delivery(self.db, self.user_id, category, cooldown):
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
