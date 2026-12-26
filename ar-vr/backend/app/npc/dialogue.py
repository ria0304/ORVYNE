"""Persona-driven conversation for ORVYNE's world inhabitants.

Provider-independent by design: a reply is composed from the NPC's persona,
current world conditions and the per-user relationship state, so NPCs feel
distinct and remember regulars even when no AI service is available. The same
inputs always produce the same reply (deterministic, testable), while the
interaction counter rotates variants so an inhabitant does not repeat itself.
"""

from __future__ import annotations

import hashlib
from typing import Any, Dict, Iterable, List, Optional

MAX_FAMILIARITY = 100
MAX_AFFINITY = 100
MAX_TOPICS = 6
MAX_REPLY = 500

TIER_THRESHOLDS = ((25, "friend"), (8, "familiar"), (2, "acquaintance"), (0, "stranger"))

TIER_GREETINGS = {
    "stranger": ["Hello there.", "Oh, hello.", "Welcome in."],
    "acquaintance": ["Good to see you again.", "Hello again.", "Back so soon - nice."],
    "familiar": ["There you are.", "Ah, a familiar face.", "Good to see you."],
    "friend": ["Hey, friend!", "You again - wonderful.", "My day just improved."],
}

TIME_GREETINGS = {
    "morning": "Good morning",
    "afternoon": "Good afternoon",
    "evening": "Good evening",
    "night": "Still up?",
}

WEATHER_COMMENTS = {
    "rain": ["The rain is good for the garden, even if it ruins a walk.", "I have been listening to the rain between tasks."],
    "cloudy": ["A soft grey sky today.", "Clouds make the light gentle."],
    "clear": ["Lovely clear sky today.", "The light is beautiful this hour."],
}

ROLE_HINTS = {
    "gardener": "If you need directions, the garden paths and courtyard are safest this hour.",
    "reader": "If you want a tip, the study and lounge are quiet places to plan your next stop.",
    "maker": "I can point you to the studio or wardrobe if you are styling a look.",
    "shop_assistant": "I can help you find goods or point you to the right counter.",
    "visitor": "I am just exploring too - the plaza is usually busy and easy to navigate.",
    "barista": "If you are after a recommendation, the quiet corner seats are the best ones.",
    "shop_keeper": "New items are on display. I can help you compare them.",
}

LUNA_NOTES = [
    "Luna is keeping an eye on us - she is a good little companion.",
    "Your robot is hovering close. She seems curious about the conversation.",
    "Luna and I get along well. She has excellent timing.",
]

AVATAR_NOTES = [
    "That colour palette suits you.",
    "You look put together today.",
    "I like the way you have styled yourself.",
]

TOPIC_QUESTIONS = [
    "Have you had any time for {topic} lately?",
    "What do you think about {topic}?",
    "I have been thinking about {topic}.",
    "Anything new with {topic}?",
]


def time_bucket(hour: float) -> str:
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 17:
        return "afternoon"
    if 17 <= hour < 22:
        return "evening"
    return "night"


def familiarity_tier(familiarity: int) -> str:
    score = max(0, int(familiarity or 0))
    for threshold, tier in TIER_THRESHOLDS:
        if score >= threshold:
            return tier
    return "stranger"


def _seed(*parts: Any) -> int:
    digest = hashlib.sha256(":".join(str(part) for part in parts).encode("utf-8")).hexdigest()
    return int(digest[:12], 16)


def _pick(options: Iterable[Any], seed: int) -> Any:
    choices = list(options)
    if not choices:
        return None
    return choices[seed % len(choices)]


def _list(value: Any) -> List[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        import json
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else []
        except ValueError:
            return []
    return []


def persona_summary(npc: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "traits": list(npc.get("traits") or []),
        "personality": dict(npc.get("personality") or {}),
        "interests": list(npc.get("interests") or []),
        "relationships": dict(npc.get("relationships") or {}),
    }


def build_npc_reply(
    npc: Dict[str, Any],
    *,
    hour: float,
    weather: str,
    activity: str,
    interaction_count: int,
    familiarity: int,
    affinity: int,
    topics: Optional[List[Any]] = None,
    avatar: Optional[Dict[str, Any]] = None,
    luna_present: bool = False,
    history: Optional[List[Dict[str, Any]]] = None,
    dialogue: str = "",
) -> Dict[str, Any]:
    """Compose one contextual reply and the relationship delta it earns.

    ``dialogue`` is the inhabitant's scheduled line for this hour; when given it
    opens the reply so the character stays grounded in their current activity.
    """
    npc_id = str(npc.get("npc_id") or "npc")
    name = str(npc.get("name") or "Neighbour")
    tier = familiarity_tier(familiarity)
    prior_topics = [str(topic) for topic in _list(topics)]
    prior_history = [entry for entry in (history or []) if isinstance(entry, dict)]
    seed = _seed(npc_id, interaction_count, time_bucket(hour))

    interests = [str(item) for item in (npc.get("interests") or [])] or ["the neighbourhood"]
    topic_index = seed % len(interests)
    chosen_topic = interests[topic_index]
    if prior_topics and chosen_topic == prior_topics[-1]:
        chosen_topic = interests[(topic_index + 1) % len(interests)]

    sentences: List[str] = []
    if dialogue.strip():
        sentences.append(dialogue.strip())
    sentences.append(f"{TIME_GREETINGS[time_bucket(hour)]}. {_pick(TIER_GREETINGS[tier], seed)}")
    sentences.append(_pick(WEATHER_COMMENTS.get(weather, WEATHER_COMMENTS["clear"]), seed >> 3))
    sentences.append(f"I am {activity} just now.")
    sentences.append(_pick(TOPIC_QUESTIONS, seed >> 5).format(topic=chosen_topic))

    # Reference the previous conversation, if there was one, so regulars feel remembered.
    if prior_history:
        last = prior_history[-1]
        last_topic = str(last.get("topic") or "").strip()
        last_activity = str(last.get("activity") or "").strip()
        if last_topic and last_topic == chosen_topic:
            sentences.append(f"We talked about {last_topic} last time - did that go anywhere?")
        elif last_activity:
            sentences.append(f"Last time you stopped by, I was {last_activity}.")

    if seed % 2 == 0:
        hint = ROLE_HINTS.get(str(npc.get("role") or ""))
        if hint:
            sentences.append(hint)

    relationships = npc.get("relationships") or {}
    if relationships and seed % 3 == 0:
        other_id = list(relationships)[seed % len(relationships)]
        other_name = str(relationships[other_id]).split("|")[0]
        relation = str(relationships[other_id]).split("|")[-1]
        sentences.append(f"Have you seen {other_name}? {other_name} is {relation}.")

    if avatar:
        avatar_kind = str(avatar.get("type") or "human")
        if avatar_kind and avatar_kind != "human":
            sentences.append(f"Your {avatar_kind} avatar is charming.")
        else:
            sentences.append(_pick(AVATAR_NOTES, seed >> 7))

    if luna_present:
        sentences.append(_pick(LUNA_NOTES, seed >> 9))

    new_familiarity = min(MAX_FAMILIARITY, max(0, int(familiarity or 0)) + 1)
    new_affinity = min(
        MAX_AFFINITY,
        max(0, int(affinity or 0)) + (2 if chosen_topic in prior_topics else 1) + (1 if luna_present else 0),
    )
    next_topics = (prior_topics + [chosen_topic])[-MAX_TOPICS:]

    return {
        "reply": " ".join(sentences)[:MAX_REPLY],
        "topic": chosen_topic,
        "tier": familiarity_tier(new_familiarity),
        "familiarity": new_familiarity,
        "affinity": new_affinity,
        "topics": next_topics,
        "speaker": name,
    }
