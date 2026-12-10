"""Luna intent detection and contextual reasoning.

Combines the user message, current world context, relevant memories, active
application, current task and available service capabilities into a structured
intent with confidence. Low confidence produces a clarification request rather
than a guess. Does not rely exclusively on brittle keyword matching.
"""

from __future__ import annotations

import math

from dataclasses import dataclass, field
from typing import Any, Optional

# Stable intent set. These map to capabilities / tools the gateway can actually serve.
LUNA_INTENTS = (
    "general_conversation",
    "world_navigation",
    "home_assistance",
    "furniture_assistance",
    "outfit_recommendation",
    "wardrobe_search",
    "tryon_assistance",
    "jewellery_design_assistance",
    "inventory_assistance",
    "crafting_assistance",
    "npc_social_assistance",
    "activity_recommendations",
    "memory_retrieval",
    "task_continuation",
    "authorised_action",
)

LOW_CONFIDENCE = 0.45
CLARIFICATION_CONFIDENCE = 0.30


@dataclass
class IntentContext:
    """All signals available to the intent engine for one turn."""
    message: str
    world: dict[str, Any] = field(default_factory=dict)
    activity: dict[str, Any] = field(default_factory=dict)
    home: dict[str, Any] = field(default_factory=dict)
    wardrobe: dict[str, Any] = field(default_factory=dict)
    tryon: dict[str, Any] = field(default_factory=dict)
    jewellery: dict[str, Any] = field(default_factory=dict)
    core: dict[str, Any] = field(default_factory=dict)
    memory: dict[str, Any] = field(default_factory=dict)
    active_application: Optional[str] = None
    current_task: Optional[str] = None
    available_capabilities: list[str] = field(default_factory=list)


@dataclass
class IntentResult:
    intent: str
    confidence: float
    signals: dict[str, float] = field(default_factory=dict)
    clarification: Optional[str] = None
    should_clarify: bool = False


# Message-level keyword signals -> intent scores. Weighted, not exclusive.
_MESSAGE_SIGNALS: dict[str, list[tuple[str, float]]] = {
    "world_navigation": [
        (r"\bnavigate\b", 0.35), (r"\bgo to\b", 0.3), (r"\bget to\b", 0.3),
        (r"\breach\b", 0.25), (r"\btravel\b", 0.25),
        (r"\bdestination\b", 0.25), (r"\bwhere is\b", 0.2), (r"\bheading\b", 0.2),
    ],
    "home_assistance": [
        (r"\bhome\b", 0.2), (r"\broom\b", 0.2), (r"\bbedroom\b", 0.25),
        (r"\bliving room\b", 0.25), (r"\bkitchen\b", 0.2), (r"\bat home\b", 0.2),
    ],
    "furniture_assistance": [
        (r"\bfurniture\b", 0.35), (r"\bchair\b", 0.3), (r"\btable\b", 0.3),
        (r"\bsofa\b", 0.3), (r"\bplaced\b", 0.2), (r"\bwhere did i put\b", 0.35),
    ],
    "outfit_recommendation": [
        (r"\boutfit\b", 0.35), (r"\bwear\b", 0.25), (r"\bstyle\b", 0.25),
        (r"\bdress\b", 0.2), (r"\bsuggest\b", 0.2), (r"\bwhat should i\b", 0.25),
    ],
    "wardrobe_search": [
        (r"\bwardrobe\b", 0.35), (r"\bgarment\b", 0.3), (r"\bitem\b", 0.15),
        (r"\bcloset\b", 0.25), (r"\bsearch\b.*\bitem\b", 0.2),
    ],
    "tryon_assistance": [
        (r"\btry on\b", 0.4), (r"\btryon\b", 0.4), (r"\bfitting\b", 0.35),
        (r"\bpreview\b", 0.25), (r"\bfit\b", 0.15),
    ],
    "jewellery_design_assistance": [
        (r"\bjewellery\b", 0.35), (r"\bjewelry\b", 0.35), (r"\bring\b", 0.25),
        (r"\bnecklace\b", 0.25), (r"\bdesign\b.*\b(jewellery|jewelry|ring|necklace)\b", 0.35),
        (r"\bcontinue.*design\b", 0.35),
    ],
    "inventory_assistance": [
        (r"\binventory\b", 0.4), (r"\bcrafted\b", 0.2), (r"\bgathered\b", 0.2),
        (r"\bcollected\b", 0.2),
    ],
    "crafting_assistance": [
        (r"\bcraft\b", 0.35), (r"\bcrafting\b", 0.35), (r"\brecipe\b", 0.3),
        (r"\bstation\b", 0.25), (r"\bbuild\b", 0.2),
    ],
    "npc_social_assistance": [
        (r"\bnpc\b", 0.4), (r"\binhabitant\b", 0.35), (r"\bcharacter\b", 0.2),
        (r"\btalk to\b", 0.2), (r"\bconversation\b.*\bnpc\b", 0.3),
    ],
    "activity_recommendations": [
        (r"\bactivity\b", 0.35), (r"\brecommend\b", 0.25), (r"\bwhat to do\b", 0.3),
        (r"\bsomething to do\b", 0.3),
    ],
    "memory_retrieval": [
        (r"\bremember\b", 0.35), (r"\bdecide\b", 0.3), (r"\bdecided\b", 0.3),
        (r"\bpreviously\b", 0.25), (r"\blast time\b", 0.25),
        (r"\bsaved\b.*\boutfit\b", 0.25), (r"\bmy preference\b", 0.25),
    ],
    "task_continuation": [
        (r"\bcontinue\b", 0.3), (r"\bresume\b", 0.35), (r"\bunfinished\b", 0.35),
        (r"\bwhere was i\b", 0.3),
    ],
    "authorised_action": [
        (r"\bopen\b", 0.15), (r"\bshow\b", 0.15), (r"\bnavigate to\b", 0.2),
        (r"\bresume\b.*\bactivity\b", 0.25),
    ],
}

# Contextual boosts: presence of actual data in a domain raises that intent.
_CONTEXT_SIGNALS: dict[str, list[tuple[str, float]]] = {
    "wardrobe_search": [("wardrobe.garments", 0.25), ("wardrobe.saved_outfits", 0.2)],
    "outfit_recommendation": [("wardrobe.garments", 0.25), ("wardrobe.style_preferences", 0.2)],
    "tryon_assistance": [("tryon.previews", 0.3), ("tryon.selected_garment", 0.25)],
    "jewellery_design_assistance": [("jewellery.saved_designs", 0.3), ("jewellery.equipped_items", 0.2)],
    "furniture_assistance": [("home.furniture", 0.3), ("home.room_functions", 0.2)],
    "home_assistance": [("home.room_functions", 0.25), ("home.furniture", 0.2)],
    "world_navigation": [("world.room", 0.2), ("world.location", 0.15)],
    "crafting_assistance": [("core.inventory", 0.15), ("activity.crafting", 0.25)],
    "inventory_assistance": [("core.inventory", 0.3)],
    "npc_social_assistance": [("core.npc_interactions", 0.3)],
    "activity_recommendations": [("activity.recent_activity", 0.2)],
    "memory_retrieval": [("memory.relevant_facts", 0.25)],
    "task_continuation": [("activity.crafting", 0.2)],
}


def _count_regex_matches(text: str, patterns: list[tuple[str, float]]) -> float:
    import re
    score = 0.0
    for pattern, weight in patterns:
        if re.search(pattern, text, re.IGNORECASE):
            score += weight
    return score


def _context_signal_score(ctx: IntentContext, signals: list[tuple[str, float]]) -> float:
    total = 0.0
    for dotted, weight in signals:
        parts = dotted.split(".")
        node: Any = getattr(ctx, parts[0], None)
        if node is None:
            continue
        value = node
        for part in parts[1:]:
            if isinstance(value, dict):
                value = value.get(part)
            else:
                value = None
                break
        if value is None:
            continue
        if isinstance(value, list):
            present = len(value) > 0
        elif isinstance(value, dict):
            present = len(value) > 0
        else:
            present = value not in (None, "", [], {})
        if present:
            total += weight
    return total


def detect_intent(ctx: IntentContext) -> IntentResult:
    """Detect the user's intent from message + context with confidence."""
    text = (ctx.message or "").strip()
    lowered = text.lower()

    scores: dict[str, float] = {intent: 0.0 for intent in LUNA_INTENTS}

    # Message-level signals.
    for intent in LUNA_INTENTS:
        patterns = _MESSAGE_SIGNALS.get(intent, [])
        scores[intent] += _count_regex_matches(lowered, patterns)

    # Contextual boosts.
    for intent in LUNA_INTENTS:
        signals = _CONTEXT_SIGNALS.get(intent, [])
        scores[intent] += _context_signal_score(ctx, signals)

    # Active application / current task boosts.
    app = (ctx.active_application or "").lower()
    task = (ctx.current_task or "").lower()
    if "wardrobe" in app or "wardrobe" in task:
        scores["wardrobe_search"] += 0.2
        scores["outfit_recommendation"] += 0.15
    if "tryon" in app or "fitting" in app or "tryon" in task:
        scores["tryon_assistance"] += 0.25
    if "velaris" in app or "jewellery" in app or "atelier" in app:
        scores["jewellery_design_assistance"] += 0.25
    if "crafting" in app or "workbench" in app:
        scores["crafting_assistance"] += 0.25

    # Normalise to a 0..1 confidence for the top intent.
    top_intent = max(scores, key=scores.get)
    top_score = scores[top_intent]
    # Saturating evidence: one weak keyword must not read as certain just
    # because nothing else matched.
    confidence = min(0.99, 1.0 - math.exp(-top_score / 0.5)) if top_score > 0 else 0.0

    # If the top signal is purely generic "help"/"hi", bias toward conversation.
    if top_score == 0.0:
        top_intent = "general_conversation"
        confidence = 0.5

    result = IntentResult(
        intent=top_intent,
        confidence=round(confidence, 2),
        signals={k: round(v, 2) for k, v in scores.items() if v > 0},
    )

    if confidence < CLARIFICATION_CONFIDENCE:
        result.should_clarify = True
        result.clarification = (
            "I'm not sure what you'd like help with. Could you say whether you mean "
            "wardrobe, home, jewellery, crafting, navigation, or something else?"
        )
    elif confidence < LOW_CONFIDENCE:
        result.should_clarify = False  # proceed but low confidence; the provider can handle

    return result


def clarification_for(intent: str) -> str:
    """A concise clarification prompt for a given ambiguous intent."""
    return {
        "wardrobe_search": "Would you like me to search your wardrobe, suggest an outfit, or compare looks?",
        "outfit_recommendation": "Shall I suggest an outfit from your wardrobe, or score one you have in mind?",
        "jewellery_design_assistance": "Are you looking to continue a saved jewellery design, or start a new one?",
        "home_assistance": "Do you need help with a room, furniture placement, or your home layout?",
        "furniture_assistance": "Are you looking for a specific piece of furniture, or help placing something?",
        "crafting_assistance": "Do you want to check a crafting job, start one, or see what you can craft?",
        "world_navigation": "Where would you like to go, or which room are you trying to reach?",
        "inventory_assistance": "Would you like to see your inventory, or check a particular item?",
        "npc_social_assistance": "Which inhabitant would you like to recall a conversation with?",
        "activity_recommendations": "Shall I suggest activities based on what you've done recently?",
        "memory_retrieval": "What would you like me to recall — a saved outfit, a design, or a preference?",
        "task_continuation": "Which unfinished activity or project would you like to resume?",
    }.get(intent, "Could you tell me a little more about what you'd like help with?")
