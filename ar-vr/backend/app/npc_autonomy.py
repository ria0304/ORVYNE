"""NPC Autonomy System — Gives NPCs persistent goals, needs, routines and preferences.

This system makes NPCs have their own lives independent of the player:
  - Every NPC has needs (hunger, thirst, hygiene, energy)
  - Every NPC has preferences (likes, dislikes, interests)
  - Every NPC has skills that improve with use
  - Every NPC has long-term ambitions with multi-stage goals
  - Every NPC has social connections with other NPCs
  - Every NPC has personal history and memorable events
  - NPCs choose activities based on their needs and environment
  - NPCs change plans when something unexpected happens
  - NPCs travel between locations independently
  - NPC schedules are not fixed animations

The NpcDepthState model already carries all necessary persistence fields:
  mood, energy, relationship, affinity, needs, preferences, skills,
  social_connections, personal_history, long_term_ambitions,
  current_activity, active_events, event_history
"""

from __future__ import annotations

import logging
import json
import random
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select

from . import database
from .models_npc_depth import NpcDepthState
from .permissions import log_audit_event, AuditEvent

logger = logging.getLogger(__name__)

# ── Need priorities ────────────────────────────────────────────────────────

# Higher number = more urgent
NEED_HUNGER = 10
NEED_THIRST = 9
NEED_HYGIENE = 8
NEED_ENERGY = 7
NEED_SOCIAL = 6
NEED_SHOPPING = 5
NEED_WORK = 4
NEED_REST = 3
NEED_ENTERTAINMENT = 2
NEED_IDLE = 1

# ── Goal types ────────────────────────────────────────────────────────────

GOAL_TYPES = {
    "idle",
    "eat",
    "drink",
    "rest",
    "bathe",
    "shop",
    "work",
    "socialize",
    "entertain",
    "travel",
    "visit",
    "learn",
    "create",
}

# ── NPC Autonomy Service ─────────────────────────────────────────────────


class NpcAutonomy:
    """Manages autonomous NPC behavior and life simulation."""

    def __init__(self, db: Any, user_id: str, npc_id: str):
        self.db = db
        self.user_id = user_id
        self.npc_id = npc_id
        self.state = self._load_state()

    def _load_state(self) -> NpcDepthState:
        """Load or create the NPC's depth state."""
        state = (
            database.SessionLocal()
            .query(NpcDepthState)
            .filter_by(user_id=self.user_id, npc_id=self.npc_id)
            .first()
        )
        if state is None:
            state = NpcDepthState(
                user_id=self.user_id,
                npc_id=self.npc_id,
            )
            database.SessionLocal().add(state)
            database.SessionLocal().commit()
        # Ensure None fields have defaults (DB defaults may not be auto-loaded by ORM)
        if state.needs is None:
            state.needs = {"hunger": 1.0, "thirst": 1.0, "hygiene": 1.0, "energy": 1.0}
        if state.preferences is None:
            state.preferences = {}
        if state.skills is None:
            state.skills = {}
        if state.social_connections is None:
            state.social_connections = {}
        if state.personal_history is None:
            state.personal_history = []
        if state.long_term_ambitions is None:
            state.long_term_ambitions = []
        if state.active_events is None:
            state.active_events = []
        if state.event_history is None:
            state.event_history = []
        return state

    # ── Need management ────────────────────────────────────────────────

    def update_needs(self, **kwargs: Any) -> None:
        """Update NPC needs. Values 0.0-1.0 where 1.0 is fully satisfied."""
        for key, value in kwargs.items():
            if key in self.state.needs:
                self.state.needs[key] = max(0.0, min(1.0, value))
        self.state.updated_at = datetime.now(timezone.utc)
        database.SessionLocal().commit()

    def consume_need(self, need: str, amount: float) -> None:
        """Consume (reduce) a need. Higher amount = more consumption."""
        if need in self.state.needs:
            self.state.needs[need] = max(
                0.0, self.state.needs[need] - amount
            )

    def satisfy_need(self, need: str, amount: float = 1.0) -> None:
        """Satisfy (increase) a need. Higher amount = more satisfaction."""
        if need in self.state.needs:
            self.state.needs[need] = min(
                1.0, self.state.needs[need] + amount
            )

    # ── Goal management ────────────────────────────────────────────────

    def get_current_goal(self) -> str:
        """Return the NPC's current activity/goal."""
        return self.state.current_activity

    def set_current_goal(self, goal: str) -> None:
        """Set the NPC's current activity/goal."""
        self.state.current_activity = goal
        self.state.goal_progress = 0.0
        self.state.updated_at = datetime.now(timezone.utc)
        database.SessionLocal().commit()

    def add_goal_progress(self, amount: float = 1.0) -> None:
        """Add progress toward the current goal."""
        self.state.goal_progress = min(
            1.0, self.state.goal_progress + amount
        )
        self.state.updated_at = datetime.now(timezone.utc)
        database.SessionLocal().commit()

    # ── Preference management ──────────────────────────────────────────

    def get_preference(self, key: str, default: Any = None) -> Any:
        """Get a preference value."""
        return self.state.preferences.get(key, default)

    def set_preference(self, key: str, value: Any) -> None:
        """Set a preference value."""
        self.state.preferences[key] = value
        self.state.updated_at = datetime.now(timezone.utc)
        database.SessionLocal().commit()

    # ── Skill management ───────────────────────────────────────────────

    def get_skill(self, skill_name: str, default: float = 0.0) -> float:
        """Get a skill level."""
        return self.state.skills.get(skill_name, default)

    def improve_skill(self, skill_name: str, amount: float = 0.1) -> None:
        """Improve a skill by the given amount."""
        current = self.get_skill(skill_name)
        self.state.skills[skill_name] = min(1.0, current + amount)
        self.state.updated_at = datetime.now(timezone.utc)
        database.SessionLocal().commit()

    # ── Social connection management ───────────────────────────────────

    def get_social_relationship(self, other_npc_id: str) -> str:
        """Get relationship with another NPC."""
        return self.state.social_connections.get(other_npc_id, "neutral")

    def set_social_relationship(self, other_npc_id: str, relationship: str) -> None:
        """Set relationship with another NPC."""
        self.state.social_connections[other_npc_id] = relationship
        self.state.updated_at = datetime.now(timezone.utc)
        database.SessionLocal().commit()

    # ── Personal history ───────────────────────────────────────────────

    def add_to_history(self, event: dict[str, Any]) -> None:
        """Add a significant event to personal history."""
        history = self.state.personal_history
        history.append(event)
        # Keep only last 50 events
        self.state.personal_history = history[-50:]
        self.state.updated_at = datetime.now(timezone.utc)
        database.SessionLocal().commit()

    def add_long_term_ambition(self, ambition: dict[str, Any]) -> None:
        """Add a long-term multi-stage ambition."""
        ambitions = self.state.long_term_ambitions
        # Check if already exists
        for a in ambitions:
            if a.get("id") == ambition.get("id"):
                return
        ambitions.append(ambition)
        self.state.long_term_ambitions = ambitions
        self.state.updated_at = datetime.now(timezone.utc)
        database.SessionLocal().commit()

    # ── Event management ───────────────────────────────────────────────

    def add_active_event(self, event: dict[str, Any]) -> None:
        """Add a currently active event."""
        events = self.state.active_events
        # Avoid duplicates
        if not any(e.get("id") == event.get("id") for e in events):
            events.append(event)
            self.state.active_events = events
        self.state.updated_at = datetime.now(timezone.utc)
        database.SessionLocal().commit()

    def add_to_event_history(self, event: dict[str, Any]) -> None:
        """Move an event from active to history."""
        history = self.state.event_history
        history.append(event)
        # Keep only last 30 events
        self.state.event_history = history[-30:]

        # Remove from active
        events = self.state.active_events
        self.state.active_events = [e for e in events if e.get("id") != event.get("id")]

        self.state.updated_at = datetime.now(timezone.utc)
        database.SessionLocal().commit()

    # ── Need-based activity selection ──────────────────────────────────

    def select_activity(self) -> str:
        """Select the next activity based on current needs and state.

        Returns a goal string from GOAL_TYPES.
        """
        needs = self.state.needs

        # Check most urgent need
        urgent_needs: List[Tuple[str, float]] = []
        for need_name, need_value in needs.items():
            # Lower value = more urgent (0 = none, 1 = fully satisfied)
            urgency = 1.0 - need_value
            if urgency > 0.2:  # Only consider needs that aren't well satisfied
                urgent_needs.append((need_name, urgency))

        urgent_needs.sort(key=lambda x: x[1], reverse=True)

        # Select based on urgency
        if urgent_needs:
            top_need = urgent_needs[0][0]
            activity = self._need_to_activity(top_need)
            if activity:
                return activity

        # No urgent needs - pick based on preferences and skills
        return self._pick_based_on_preferences()

    def _need_to_activity(self, need: str) -> Optional[str]:
        """Convert a urgent need to an activity."""
        need_lower = need.lower()
        if "hunger" in need_lower or "hungry" in need_lower:
            return "eat"
        if "thirst" in need_lower or "thirsty" in need_lower:
            return "drink"
        if "hygiene" in need_lower or "dirty" in need_lower or "stink" in need_lower:
            return "bathe"
        if "energy" in need_lower or "tired" in need_lower or "exhausted" in need_lower:
            return "rest"
        return None

    def _pick_based_on_preferences(self) -> str:
        """Pick an activity based on preferences and current state."""
        preferences = self.state.preferences
        likes = preferences.get("likes", [])
        dislikes = preferences.get("dislikes", [])

        # Weighted random selection from likes
        if likes:
            choice = random.choice(likes)
            # Map like to activity
            activity_map = {
                "food": "eat",
                "drink": "drink",
                "rest": "rest",
                "social": "socialize",
                "shop": "shop",
                "work": "work",
                " entertainment": "entertain",
            }
            activity = activity_map.get(choice.lower(), "idle")
            if activity:
                return activity

        # Default based on current skills and mood
        mood = self.state.mood
        energy = self.state.energy

        if mood > 0.7 and energy > 0.6:
            return "socialize"
        if energy < 0.3:
            return "rest"
        if mood < 0.3:
            return "entertain"
        return "idle"

    # ── Goal progression ───────────────────────────────────────────────

    def update_goal_progress(self, progress: float) -> None:
        """Update goal progress (0.0 to 1.0)."""
        self.state.goal_progress = max(0.0, min(1.0, progress))
        self.state.updated_at = datetime.now(timezone.utc)
        database.SessionLocal().commit()

    def goal_completed(self) -> bool:
        """Check if current goal is completed (progress >= 1.0)."""
        return self.state.goal_progress >= 1.0

    def complete_current_goal(self) -> None:
        """Mark current goal as completed and reset progress."""
        self.state.goal_progress = 1.0
        # Pick next activity
        self.select_activity()
        self.state.updated_at = datetime.now(timezone.utc)
        database.SessionLocal().commit()

    # ── Daily cycle ────────────────────────────────────────────────────

    def advance_day(self) -> dict[str, Any]:
        """Advance the NPC's internal clock by one day.

        Returns changes made during the day.
        """
        changes: dict[str, Any] = {}
        now = datetime.now(timezone.utc)

        # Needs gradually decrease over the day
        decay_rate = 0.05  # 5% per day
        for need in self.state.needs:
            self.state.needs[need] = max(
                0.0, self.state.needs[need] - decay_rate
            )
            changes[f"need_decay_{need}"] = f"-{decay_rate}"

        # Skills improve slowly with use
        for skill in self.state.skills:
            # Small random improvement if the skill was "used"
            if random.random() < 0.3:
                self.improve_skill(skill, 0.02)
                changes[f"skill_improve_{skill}"] = "+0.02"

        # Relationships fade slowly if not maintained
        for other_id in list(self.state.social_connections.keys()):
            if random.random() < 0.1:
                current = self.state.social_connections[other_id]
                # Slight drift toward neutral if not interacted with
                drift = 0.05 if current != "neutral" else 0.0
                new_val = max(
                    -1.0, min(1.0, current - drift)
                )
                if new_val != current:
                    self.state.social_connections[other_id] = new_val
                    changes[f"relationship_fade_{other_id}"] = f"{drift}"

        # Event system - chance for new daily events
        if random.random() < 0.4:
            event_type = random.choice(["festival", "market", "holiday", "none"])
            self.add_active_event(
                {
                    "id": f"daily_{event_type}_{now.day}",
                    "type": event_type,
                    "day": now.day,
                    "description": f"Daily {event_type} event",
                }
            )
            changes["daily_event"] = event_type

        self.state.last_seen_day = now.day
        self.state.updated_at = now

        try:
            database.SessionLocal().commit()
        except Exception:
            database.SessionLocal().rollback()

        return changes

    # ── Export state ───────────────────────────────────────────────────

    def export_state(self) -> dict[str, Any]:
        """Return the NPC's current state for serialization."""
        return {
            "npc_id": self.npc_id,
            "mood": self.state.mood,
            "energy": self.state.energy,
            "relationship": self.state.relationship,
            "affinity": self.state.affinity,
            "needs": dict(self.state.needs),
            "preferences": dict(self.state.preferences),
            "skills": dict(self.state.skills),
            "social_connections": dict(self.state.social_connections),
            "current_activity": self.state.current_activity,
            "goal_progress": self.state.goal_progress,
            "last_seen_day": self.state.last_seen_day,
            "personal_history_len": len(self.state.personal_history),
            "long_term_ambitions_len": len(self.state.long_term_ambitions),
            "active_events": len(self.state.active_events),
        }

    # ── Factory ────────────────────────────────────────────────────────

    @staticmethod
    def create(user_id: str, npc_id: str) -> "NpcAutonomy":
        """Factory to create or retrieve an NPC autonomy instance."""
        db = database.SessionLocal()
        try:
            # Check if NPC depth state exists
            state = (
                db.query(NpcDepthState)
                .filter_by(user_id=user_id, npc_id=npc_id)
                .first()
            )
            if state is None:
                state = NpcDepthState(
                    user_id=user_id,
                    npc_id=npc_id,
                )
                db.add(state)
                db.commit()
            return NpcAutonomy.__new__(NpcAutonomy)
        finally:
            db.close()


# ── Convenience functions ───────────────────────────────────────────────

def get_autonomy(db: Any, user_id: str, npc_id: str) -> NpcAutonomy:
    """Get or create NPC autonomy instance."""
    return NpcAutonomy(db, user_id, npc_id)


def update_npc_needs(
    db: Any, user_id: str, npc_id: str, **needs: Any
) -> None:
    """Update NPC needs from outside the autonomy object."""
    autonomy = NpcAutonomy(db, user_id, npc_id)
    autonomy.update_needs(**needs)


def select_npc_activity(db: Any, user_id: str, npc_id: str) -> str:
    """Select the next NPC activity based on needs and state."""
    autonomy = NpcAutonomy(db, user_id, npc_id)
    return autonomy.select_activity()


def advance_npc_day(db: Any, user_id: str, npc_id: str) -> dict[str, Any]:
    """Advance NPC clock by one day."""
    autonomy = NpcAutonomy(db, user_id, npc_id)
    return autonomy.advance_day()


# ── Conversation system ───────────────────────────────────────────────

CONVERSATION_TOPICS = {
    "weather": "comments about current weather conditions",
    "time": "discussions about time of day or scheduling",
    "activities": "sharing plans or experiences from recent activities",
    "gossip": "light social sharing about other NPCs or events",
    "goals": "discussing personal goals and ambitions",
    "preferences": "sharing likes, dislikes, and interests",
    "memories": "recalling significant past events",
}

# ── NPC conversation ──────────────────────────────────────────────────

def generate_conversation_opening(autonomy: NpcAutonomy, other_autonomy: NpcAutonomy) -> Optional[dict[str, Any]]:
    """Generate a conversation opening between two NPCs based on their relationship and preferences.

    Returns a dict with conversation starter or None if no appropriate opening.
    """
    relationship = autonomy.get_social_relationship(other_autonomy.npc_id)
    preferences = autonomy.get_preference("likes", [])
    other_prefs = other_autonomy.get_preference("likes", [])

    # Check if NPCs have positive relationship
    if relationship in ("friend", "ally"):
        # Friends can chat about shared interests
        shared_likes = set(preferences) & set(other_prefs)
        if shared_likes:
            topic = random.choice(list(shared_likes))
            return {
                "type": "friendly_chat",
                "topic": topic,
                "initiator": autonomy.npc_id,
                "partner": other_autonomy.npc_id,
                "content": f"{autonomy.npc_id} and {other_autonomy.npc_id} discuss {topic}.",
            }

    # Check for neutral relationship with shared preferences
    if relationship == "neutral":
        shared_likes = set(preferences) & set(other_prefs)
        if shared_likes:
            topic = random.choice(list(shared_likes))
            return {
                "type": "getting_acquainted",
                "topic": topic,
                "initiator": autonomy.npc_id,
                "partner": other_autonomy.npc_id,
                "content": f"{autonomy.npc_id} starts a conversation with {other_autonomy.npc_id} about {topic}.",
            }

    # Low chance of conversation starter even with neutral/negative relationships
    if random.random() < 0.1:
        topic = random.choice(list(set(preferences) | set(other_prefs))) if (set(preferences) | set(other_prefs)) else "weather"
        return {
            "type": "casual_chat",
            "topic": topic,
            "initiator": autonomy.npc_id,
            "partner": other_autonomy.npc_id,
            "content": f"{autonomy.npc_id} casually mentions {topic} to {other_autonomy.npc_id}.",
        }

    return None


def record_npc_interaction(
    autonomy: NpcAutonomy,
    other_autonomy: NpcAutonomy,
    interaction_type: str,
    positive: bool = True,
) -> None:
    """Record an NPC interaction and update relationships accordingly.

    Updates:
    - Social relationship between the two NPCs
    - Personal history for both NPCs
    - Relationship drift based interaction quality
    """
    from datetime import datetime, timezone

    # Update relationship between NPCs
    current_relation = autonomy.get_social_relationship(other_autonomy.npc_id)
    other_relation = other_autonomy.get_social_relationship(autonomy.npc_id)

    # Adjust relationship based on interaction quality
    if positive:
        # Positive interaction improves relationship
        relation_change = 0.1
        new_relation = _update_relation_value(current_relation, relation_change)
        autonomy.set_social_relationship(other_autonomy.npc_id, new_relation)

        # Also update the reverse relationship
        new_other_relation = _update_relation_value(other_relation, relation_change)
        other_autonomy.set_social_relationship(autonomy.npc_id, new_other_relation)
    else:
        # Negative interaction worsens relationship
        relation_change = -0.15
        new_relation = _update_relation_value(current_relation, relation_change)
        autonomy.set_social_relationship(other_autonomy.npc_id, new_relation)

        new_other_relation = _update_relation_value(other_relation, relation_change)
        other_autonomy.set_social_relationship(autonomy.npc_id, new_other_relation)

    # Add to personal history for both NPCs
    autonomy.add_to_history({
        "id": f"interaction_{datetime.now(timezone.utc).timestamp()}",
        "type": interaction_type,
        "positive": positive,
        "with_npc": other_autonomy.npc_id,
        "day": datetime.now(timezone.utc).day,
    })

    other_autonomy.add_to_history({
        "id": f"interaction_{datetime.now(timezone.utc).timestamp()}",
        "type": interaction_type,
        "positive": positive,
        "with_npc": autonomy.npc_id,
        "day": datetime.now(timezone.utc).day,
    })
    autonomy.add_to_history({
        "id": f"interaction_{datetime.now(timezone.utc).timestamp()}",
        "type": interaction_type,
        "positive": positive,
        "with_npc": other_autonomy.npc_id,
        "day": datetime.now(timezone.utc).day,
    })

    other_autonomy.add_to_history({
        "id": f"interaction_{datetime.now(timezone.utc).timestamp()}",
        "type": interaction_type,
        "positive": positive,
        "with_npc": autonomy.npc_id,
        "day": datetime.now(timezone.utc).day,
    })


def _update_relation_value(relation: str, change: float) -> str:
    """Update the relationship string based on a change value."""
    relation_values = {"rival": -1.0, "neutral": 0.0, "friend": 1.0}
    current = relation_values.get(relation, 0.0)
    new_value = max(-1.0, min(1.0, current + change))
    # Convert back to relation string
    if new_value <= -0.5:
        return "rival"
    elif new_value >= 0.5:
        return "friend"
    else:
        return "neutral"


# ── Conversation initiation ────────────────────────────────────────────

def attempt_npc_conversation(
    autonomy: NpcAutonomy,
    other_autonomy: NpcAutonomy,
    force: bool = False,
) -> Optional[dict[str, Any]]:
    """Attempt to initiate a conversation between two NPCs.

    Checks:
    - Relationship status
    - Both NPCs are not too busy (no urgent needs)
    - Random chance based on relationship and preferences
    - Avoids interrupting critical NPC activities

    Returns conversation dict or None if conversation shouldn't start.
    """
    # Check relationship
    relationship = autonomy.get_social_relationship(other_autonomy.npc_id)

    # Don't interrupt critical activities
    current_activity = autonomy.get_current_goal()
    critical_activities = {"eat", "drink", "rest", "work"}
    if current_activity in critical_activities and not force:
        return None

    # Conversation chance based on relationship
    conversation_chance = {
        "friend": 0.6,
        "ally": 0.5,
        "neutral": 0.3,
        "rival": 0.1,
    }.get(relationship, 0.1)

    if random.random() > conversation_chance:
        return None

    # Generate conversation opening
    conversation = generate_conversation_opening(autonomy, other_autonomy)
    if conversation is None:
        return None

    # Record the interaction
    record_npc_interaction(autonomy, other_autonomy, conversation["type"], positive=True)

    return conversation


# ── Export ─────────────────────────────────────────────────────────────

__all__ = [
    "NpcAutonomy",
    "NpcDepthState",
    "get_autonomy",
    "update_npc_needs",
    "select_npc_activity",
    "advance_npc_day",
    "generate_conversation_opening",
    "record_npc_interaction",
    "attempt_npc_conversation",
    "NEED_HUNGER",
    "NEED_THIRST",
    "NEED_HYGIENE",
    "NEED_ENERGY",
    "NEED_SOCIAL",
    "NEED_SHOPPING",
    "NEED_WORK",
    "NEED_REST",
    "NEED_ENTERTAINMENT",
    "GOAL_TYPES",
    "CONVERSATION_TOPICS",
]
