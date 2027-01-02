"""Deterministic, context-grounded Luna replies for the offline (mock) mode.

The live provider composes answers from the same authenticated context snapshot
built by ``luna_context``. The mock mode used to return a fixed string, which
made offline Luna unable to answer even trivial world questions ("what's the
weather?", "where am I?"). This module turns the *same* context into a short,
honest, local reply. It never invents facts that are absent from the context and
never claims to be the live model.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

_MAX_REPLY = 900

_OUTFIT_SLOTS = (
    ("top", ("top", "shirt", "blouse", "jumper", "sweater", "jacket", "coat")),
    ("bottom", ("bottom", "trousers", "pants", "skirt", "jeans", "shorts")),
    ("shoes", ("shoe", "boot", "sneaker", "sandal", "heel")),
    ("accessory", ("accessory", "ring", "necklace", "earring", "bag", "hat", "watch")),
)


def _slice_value(context: Dict[str, Any], key: str) -> Dict[str, Any]:
    entry = context.get(key) if isinstance(context, dict) else None
    if not isinstance(entry, dict):
        return {}
    value = entry.get("value")
    return value if isinstance(value, dict) else {}


def _clean(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _time_phrase(time_of_day: Any) -> Optional[str]:
    try:
        hour = float(time_of_day) % 24.0
    except (TypeError, ValueError):
        return None
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 17:
        return "afternoon"
    if 17 <= hour < 21:
        return "evening"
    return "night"


def _location_phrase(world: Dict[str, Any]) -> Optional[str]:
    room = _clean(world.get("room"))
    if room:
        return f"you are in {room}"
    location = world.get("location")
    if isinstance(location, dict):
        x, z = location.get("x"), location.get("z")
        if isinstance(x, (int, float)) and isinstance(z, (int, float)):
            return f"you are near ({round(float(x), 1)}, {round(float(z), 1)})"
    return None


def _weather_phrase(world: Dict[str, Any]) -> Optional[str]:
    weather = _clean(world.get("weather"))
    return f"it is {weather.lower()}" if weather else None


def _equipped(user: Dict[str, Any]) -> List[Dict[str, Any]]:
    items = user.get("equipped")
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def _describe_equipped(items: Iterable[Dict[str, Any]]) -> Optional[str]:
    labels = [_clean(item.get("name")) for item in items]
    labels = [label for label in labels if label]
    if not labels:
        return None
    if len(labels) == 1:
        return labels[0]
    return ", ".join(labels[:-1]) + f" and {labels[-1]}"


def _missing_slots(items: Iterable[Dict[str, Any]]) -> List[str]:
    present = " ".join(
        f"{item.get('slot') or ''} {item.get('name') or ''} {item.get('category') or ''}".lower()
        for item in items
    )
    return [slot for slot, terms in _OUTFIT_SLOTS if not any(term in present for term in terms)]


def _active_crafts(activity: Dict[str, Any]) -> List[Dict[str, Any]]:
    jobs = activity.get("crafting")
    if not isinstance(jobs, list):
        return []
    return [
        job for job in jobs
        if isinstance(job, dict) and str(job.get("status") or "").lower() not in ("complete", "completed", "collected", "cancelled")
    ]


def _recent_kinds(activity: Dict[str, Any]) -> List[str]:
    events = activity.get("recent_activity")
    if not isinstance(events, list):
        return []
    kinds = []
    for event in events:
        if isinstance(event, dict) and _clean(event.get("kind")):
            kinds.append(_clean(event.get("kind")) or "")
    return kinds


def _context_tail(world: Dict[str, Any]) -> str:
    parts = [phrase for phrase in (_weather_phrase(world), _location_phrase(world)) if phrase]
    return f" Right now {', and '.join(parts)}." if parts else ""


def _memory_phrase(memory: Any) -> Optional[str]:
    if not isinstance(memory, dict):
        return None
    for key in ("relevant_facts", "memories"):
        facts = memory.get(key)
        if not isinstance(facts, list) or not facts:
            continue
        first = facts[0]
        content = _clean(first.get("content")) if isinstance(first, dict) else None
        if content:
            return content
    return None


def _conversation(message: str, world: Dict[str, Any], user: Dict[str, Any], activity: Dict[str, Any], core: Dict[str, Any], memory: Any) -> str:
    text = message.lower()
    time_phrase = _time_phrase(world.get("simulated_time"))
    weather = _weather_phrase(world)
    location = _location_phrase(world)
    equipped = _equipped(user)
    outfit = _describe_equipped(equipped)
    inventory = core.get("inventory") if isinstance(core.get("inventory"), list) else []
    crafts = _active_crafts(activity)
    recent = _recent_kinds(activity)
    season = _clean(world.get("season"))

    if any(word in text for word in ("hello", "hi ", "hey", "good morning", "good evening")) or text.strip() in ("hi", "hey"):
        greeting = f"Good {time_phrase}" if time_phrase else "Hello"
        tail = _context_tail(world)
        return f"{greeting}. I am here with you.{tail}"

    if "weather" in text or "raining" in text or "sunny" in text:
        if weather:
            advice = " Take an umbrella." if "rain" in weather.lower() else ""
            return f"Right now {weather}{'.' if not advice else ','}{advice}".replace(",.", ".").strip()
        return "I do not have a current weather reading for your world right now."

    if any(word in text for word in ("time", "season", "what day")):
        parts = []
        if time_phrase:
            parts.append(f"it is {time_phrase}")
        if season:
            parts.append(f"the season is {season}")
        if parts:
            return f"For you {', and '.join(parts)}."
        return "I do not have your simulated time right now."

    if any(word in text for word in ("where am i", "where are you", "location", "which room", "what room", "zone")):
        return f"You are here with me: {location}." if location else "I cannot read your exact location right now."

    if any(word in text for word in ("wearing", "outfit", "look like")):
        if outfit:
            return f"You are wearing {outfit}."
        return "I do not have a synced outfit yet. Visit WYA and I can talk through the pieces with you."

    if any(word in text for word in ("inventory", "what do i have", "carrying", "in my bag")):
        if inventory:
            counts: Dict[str, int] = {}
            for item in inventory:
                if not isinstance(item, dict):
                    continue
                category = _clean(item.get("category")) or "items"
                try:
                    counts[category] = counts.get(category, 0) + int(item.get("quantity") or 1)
                except (TypeError, ValueError):
                    counts[category] = counts.get(category, 0) + 1
            summary = ", ".join(f"{count} {category}" for category, count in sorted(counts.items()))
            return f"You are carrying {len(inventory)} stacks: {summary}."
        return "Your inventory looks empty from what I can see."

    if any(word in text for word in ("crafting", "making", "working on", "job")):
        if crafts:
            recipes = [_clean(job.get("recipe")) or "an item" for job in crafts]
            return f"You have {len(crafts)} active job(s): {', '.join(recipes)}."
        return "You have no crafting jobs running right now."

    if any(word in text for word in ("remember", "know about me", "memory")):
        fact = _memory_phrase(memory)
        return f"I remember this about you: {fact}." if fact else "I do not have a saved memory for that yet."

    if any(word in text for word in ("suggest", "what should i do", "what can i do", "bored")):
        suggestions = []
        if weather and "rain" in weather.lower():
            suggestions.append("stay indoors and work on a creation")
        elif time_phrase in ("evening", "night"):
            suggestions.append("visit a venue or unwind at home")
        else:
            suggestions.append("explore the city")
        if crafts:
            suggestions.append("check your crafting jobs")
        if recent:
            suggestions.append(f"follow up on your last activity ({recent[0]})")
        return "I would suggest you " + ", or ".join(suggestions) + _context_tail(world)

    tail = _context_tail(world)
    if tail:
        return f"I am listening.{tail} Ask me about the weather, your outfit, your inventory or what to do next."
    return "I am listening. Ask me about the weather, your outfit, your inventory or what to do next."


def local_reply(
    message: str,
    intent: str,
    context: Optional[Dict[str, Any]] = None,
    memory: Any = None,
) -> str:
    """Compose a deterministic reply from the authenticated context snapshot."""
    context = context if isinstance(context, dict) else {}
    world = _slice_value(context, "world")
    user = _slice_value(context, "user")
    activity = _slice_value(context, "activity")
    core = _slice_value(context, "core")
    equipped = _equipped(user)
    outfit = _describe_equipped(equipped)

    if intent == "gap-analysis":
        if not equipped:
            reply = "No wardrobe items are synced yet, so I cannot spot gaps. Link WYA and I can compare your pieces against your usual style."
        else:
            missing = _missing_slots(equipped)
            if missing:
                reply = f"You have {outfit}. I would look for a {', '.join(missing)} to round the wardrobe out."
            else:
                reply = f"Your wardrobe already covers the basics: {outfit}."
    elif intent == "outfit-help":
        weather = _weather_phrase(world)
        if outfit:
            reply = f"You are wearing {outfit}."
            if weather:
                reply += f" {weather.capitalize()}, so layer up or swap a piece if that feels light."
            else:
                reply += " Browse WYA if you want to swap a piece."
        else:
            reply = "I do not have a synced outfit yet. Open WYA, pick a piece, and I can help you style it."
    else:
        reply = _conversation(message, world, user, activity, core, memory)

    reply = " ".join(reply.split())
    if len(reply) > _MAX_REPLY:
        reply = reply[: _MAX_REPLY - 1].rstrip() + "…"
    return reply
