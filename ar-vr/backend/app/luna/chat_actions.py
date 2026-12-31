"""Turn explicit chat requests into Luna tool plans.

The chat path is not only a narrator. When the player clearly asks Luna to
read or change world state ("open my wardrobe", "buy me the linen shirt",
"paint the bedroom sage"), the gateway stages that request through the same
tool registry the UI uses. State-changing tools still require confirmation;
read-only tools run immediately.

This module is deliberately pure: it parses a message and a context snapshot
into a tool name plus candidate arguments. The route resolves anything that
needs live catalogue/wardrobe data and then calls ``luna_tools.execute_tool``.
"""

from __future__ import annotations

import re
from typing import Any

COLOR_WORDS: dict[str, str] = {
    "cream": "#efe6d5",
    "ivory": "#f4efe4",
    "sage": "#9caf88",
    "olive": "#7b7f4a",
    "moss": "#6b7f5a",
    "forest": "#33553f",
    "burgundy": "#6d2433",
    "wine": "#5c2430",
    "terracotta": "#b4654a",
    "rust": "#9a4e2f",
    "rose": "#c98a8a",
    "blush": "#e8c4c0",
    "charcoal": "#3b3b3f",
    "graphite": "#4a4d52",
    "navy": "#2e3f5c",
    "cobalt": "#3557a8",
    "sky": "#a7c7e7",
    "mustard": "#c9a227",
    "ochre": "#b8863f",
    "sand": "#d8c7a8",
    "taupe": "#a89a88",
    "black": "#222222",
    "white": "#f5f5f0",
    "grey": "#8a8d91",
    "gray": "#8a8d91",
    "green": "#6f8f6a",
    "blue": "#5b7fa6",
    "red": "#a14a44",
    "yellow": "#d6b24a",
    "pink": "#dda7b4",
    "purple": "#7a668f",
    "lavender": "#b9a8d6",
    "brown": "#7a5c43",
}

FURNITURE_WORDS: dict[str, str] = {
    "chair": "chair",
    "stool": "chair",
    "sofa": "sofa",
    "couch": "sofa",
    "table": "table",
    "desk": "table",
    "lamp": "lamp",
    "light": "lamp",
    "plant": "plant",
    "rug": "rug",
    "carpet": "rug",
    "bed": "bed",
    "shelf": "shelf",
    "bookshelf": "shelf",
    "cabinet": "shelf",
    "mirror": "mirror",
}

ROOM_WORDS: dict[str, str] = {
    "living room": "living_room",
    "living": "living_room",
    "lounge": "living_room",
    "bedroom": "bedroom",
    "bed room": "bedroom",
    "kitchen": "kitchen",
    "studio": "studio",
    "study": "study",
    "hallway": "hallway",
    "bathroom": "bathroom",
    "garden": "garden",
    "courtyard": "courtyard",
    "wardrobe": "wardrobe",
}

KNOWN_NPC_NAMES: dict[str, str] = {
    "lumi": "lumi",
    "orin": "orin",
    "mia": "mia",
    "sora": "sora",
    "theo": "theo",
    "noor": "noor",
    "juno": "juno",
}


def _norm(message: str) -> str:
    return re.sub(r"\s+", " ", str(message or "").strip().lower())


def _slice_value(context: dict[str, Any] | None, name: str) -> dict[str, Any]:
    if not isinstance(context, dict):
        return {}
    raw = context.get(name)
    if not isinstance(raw, dict):
        return {}
    value = raw.get("value")
    return value if isinstance(value, dict) else {}


def _clean_query(text: str) -> str:
    cleaned = re.sub(
        r"\b(please|now|for me|my|the|a|an|some|this|that|to|in|at|on|and|"
        r"wear|wearing|put|putting|on|dress|outfit|buy|purchase|order|me|"
        r"place|placing|add|adding|set|change|repaint|paint|make|"
        r"look|looks|saved|item|piece|product|from|shop|store|catalog|catalogue)\b",
        " ",
        text,
    )
    return re.sub(r"\s+", " ", cleaned).strip(" .,!?:;")


def _matches(query: str, text: str) -> bool:
    q = _clean_query(query)
    if not q:
        return False
    candidates = [q] + [part for part in q.split() if len(part) > 2]
    haystack = re.sub(r"[^a-z0-9 ]+", " ", str(text or "").lower())
    return any(candidate in haystack for candidate in candidates)


def _find_entry(entries: Any, query: str) -> dict[str, Any] | None:
    if not isinstance(entries, list):
        return None
    rows = [entry for entry in entries if isinstance(entry, dict)]
    for entry in rows:
        if _matches(query, str(entry.get("name") or "")):
            return entry
    return None


def _find_colour(message: str) -> tuple[str, str] | None:
    for word in sorted(COLOR_WORDS, key=len, reverse=True):
        if re.search(rf"\b{re.escape(word)}\b", message):
            return word, COLOR_WORDS[word]
    return None


def _find_room(message: str, context: dict[str, Any] | None) -> str | None:
    for word in sorted(ROOM_WORDS, key=len, reverse=True):
        if re.search(rf"\b{re.escape(word)}s?\b", message):
            return ROOM_WORDS[word]
    home = _slice_value(context, "home")
    current = home.get("current_room")
    if isinstance(current, str) and current:
        return current
    functions = home.get("room_functions")
    if isinstance(functions, dict) and functions:
        return str(next(iter(functions)))
    return None


def detect_chat_tool(message: str, context: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Return a tool plan for a clear request, else ``None``.

    The plan carries ``tool`` and optional routing hints. It never invents a
    target: if the requested item/look cannot be found, callers fall back to
    the matching read-only catalogue tool.
    """
    text = _norm(message)
    if not text:
        return None

    remembered = re.search(r"\bremember(?: that)?\s+(.+)$", text)
    if remembered and len(remembered.group(1).strip()) >= 3:
        content = remembered.group(1).strip(" .!?")[:500]
        return {
            "tool": "set_memory",
            "args": {
                "category": "long_term",
                "content": content,
                "source": "luna",
                "confidence": "high",
                "importance": 6,
                "approved": False,
            },
            "summary": f"Remember that {content}",
        }

    wear = re.search(r"\b(wear|put on|dress me|outfit me)\b", text)
    if wear and not re.search(r"\b(buy|purchase|order)\b", text):
        raw = text[wear.end():].strip(" .,!?:;")
        if raw:
            return {
                "tool": "wear_outfit",
                "target": "look" if re.search(r"\b(look|outfit)\b", raw) else "garment",
                "query": raw,
                "fallback_tool": "get_wardrobe",
            }

    buy = re.search(r"\b(buy|purchase|order)\b", text)
    if buy and not re.search(r"\b(where|how do i|can i|should i|would)\b", text):
        raw = text[buy.end():].strip(" .,!?:;")
        if raw:
            return {
                "tool": "buy_item",
                "query": raw,
                "fallback_tool": "get_shop",
            }

    if re.search(r"\b(place|put|add)\b", text):
        for word in sorted(FURNITURE_WORDS, key=len, reverse=True):
            if re.search(rf"\b{re.escape(word)}s?\b", text):
                return {
                    "tool": "place_furniture",
                    "furniture_kind": FURNITURE_WORDS[word],
                    "room": _find_room(text, context),
                    "fallback_tool": "get_home",
                }

    if re.search(r"\b(paint|repaint|wall|walls|floor|flooring|lighting|lights)\b", text):
        colour = _find_colour(text)
        lighting_match = re.search(r"\b(warm|bright|romantic|studio)\b", text)
        floor_match = re.search(r"\b(wood|wooden|tile|tiled|tiles|carpet|carpeted)\b", text)
        if colour or lighting_match or floor_match:
            args: dict[str, Any] = {}
            if colour:
                room = _find_room(text, context)
                if room:
                    args["wall_colors"] = {room: colour[1]}
            if floor_match:
                raw = floor_match.group(1)
                args["floor_style"] = "tile" if raw.startswith("tile") else "carpet" if raw.startswith("carpet") else "wood"
            if lighting_match:
                args["lighting"] = lighting_match.group(1)
            if args:
                return {
                    "tool": "style_home",
                    "args": args,
                    "fallback_tool": "get_home",
                }

    travel = re.search(r"\b(go to|head to|travel to|take me to|visit|walk to)\b", text)
    if travel:
        raw = text[travel.end():].strip(" .,!?:;")
        if raw and not re.search(r"\b(who is|tell me about)\b", text):
            return {
                "tool": "travel_to",
                "query": raw,
                "fallback_tool": "get_destinations",
            }

    for name, npc_id in KNOWN_NPC_NAMES.items():
        if re.search(rf"\b(who is|tell me about|what does|where is)\b.*\b{name}\b", text):
            return {"tool": "get_npc", "args": {"npc_id": npc_id}}

    if re.search(r"\b(reputation|standing|leaderboard rank)\b", text):
        return {"tool": "get_reputation"}
    if re.search(r"\b(shared ride|shared vehicle|car seats?|who is driving)\b", text):
        return {"tool": "get_vehicle"}
    if re.search(r"\b(businesses?|shops?)\b", text) and re.search(r"\b(open|around|nearby|list|what|which|who)\b", text) and not re.search(r"\b(my|our)\b", text):
        return {"tool": "get_npc_businesses"}
    support = re.search(r"\b(support|patronize|patronise|tip|invest in)\b", text)
    if support:
        target = next(
            (npc_id for name, npc_id in KNOWN_NPC_NAMES.items() if re.search(rf"\b{name}\b", text)),
            None,
        )
        if target:
            amount_match = re.search(r"(\d{1,3})", text[support.end():])
            amount = max(1, min(500, int(amount_match.group(1)))) if amount_match else 25
            return {"tool": "patronize_npc_business", "args": {"npc_id": target, "amount": amount}}
        return {"tool": "get_npc_businesses"}
    if re.search(r"\b(my|our)\s+(boutiques?|businesses?|shops?)\b", text) or re.search(r"\bbusiness (report|overview)\b", text):
        return {"tool": "get_my_businesses"}
    if re.search(r"\bproduction\b|\bmanufactur\w*\b|\bwhat am i (making|producing)\b|\bstudio orders?\b|\bproduction (line|order|queue|run)s?\b", text):
        return {"tool": "get_production"}
    if re.search(r"\b(my|the)\s+(looks|saved looks|saved outfits)\b", text) or re.search(r"\bshow me my looks\b", text):
        return {"tool": "get_looks"}
    if re.search(r"\b(wardrobe|clothes|closet)\b", text):
        return {"tool": "get_wardrobe"}
    if re.search(r"\b(shop|catalog|catalogue|store|mall)\b", text):
        return {"tool": "get_shop"}
    if re.search(r"\b(my|the)\s+(home|house|rooms?)\b", text) or re.search(r"\bhome build\b", text):
        return {"tool": "get_home"}
    if re.search(r"\b(briefing|what should i do|plan my day|today'?s plan)\b", text):
        return {"tool": "get_daily_briefing"}
    if re.search(r"\b(where am i|my location|what zone|weather|time of day)\b", text):
        return {"tool": "get_world"}
    if re.search(r"\b(what do you remember|memories|memory)\b", text):
        q = re.sub(r"\b(what do you remember|do you remember|remember|memories|memory|about|my|me)\b", " ", text)
        q = re.sub(r"\s+", " ", q).strip(" ?!.")[:120]
        return {"tool": "get_memory", "args": {"query": q} if q else {}}

    if re.search(r"\b(sync|reconcile)\b.*\b(wardrobe|inventory|ownership|purchases?)\b|\b(reconcile|sync)\b", text):
        return {"tool": "reconcile_state"}
    if re.search(r"\b(inventory|bag|items i own)\b", text):
        return {"tool": "get_inventory"}
    if re.search(r"\b(pets?|companions?)\b", text):
        return {"tool": "get_pets"}
    if re.search(r"\b(reminders?|remind me)\b", text):
        return {"tool": "get_reminders"}
    return None


def _garment_item(entry: dict[str, Any]) -> dict[str, Any]:
    category = str(entry.get("category") or "top").lower()
    return {
        "kind": "wya_garment",
        "item_id": str(entry.get("item_id") or entry.get("id") or ""),
        "name": str(entry.get("name") or category),
        "category": category,
        "color": entry.get("color") or entry.get("colour"),
        "image_url": entry.get("image_url"),
        "source": "wya",
    }


def resolve_chat_tool_plan(
    plan: dict[str, Any],
    context: dict[str, Any] | None = None,
    products: list[dict[str, Any]] | None = None,
    destinations: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Fill live-data-dependent arguments, or redirect to a read-only tool."""
    tool = plan.get("tool")
    if tool == "wear_outfit":
        wardrobe = _slice_value(context, "wardrobe")
        query = str(plan.get("query") or "")
        if plan.get("target") == "look":
            look = _find_entry(wardrobe.get("saved_outfits"), query)
            if look and look.get("look_id"):
                return {**plan, "args": {"look_id": str(look["look_id"])}}
        garment = _find_entry(wardrobe.get("garments"), query)
        if garment:
            return {**plan, "args": {"items": [_garment_item(garment)]}}
        look = _find_entry(wardrobe.get("saved_outfits"), query)
        if look and look.get("look_id"):
            return {**plan, "args": {"look_id": str(look["look_id"])}}
        return {"tool": "get_wardrobe", "note": f"No wardrobe item matched “{query}”."}

    if tool == "buy_item":
        query = str(plan.get("query") or "")
        match = _find_entry(products, query)
        if match and match.get("product_id"):
            return {**plan, "args": {"product_id": str(match["product_id"]), "qty": 1}}
        return {"tool": "get_shop", "note": f"No shop product matched “{query}”."}

    if tool == "travel_to":
        query = str(plan.get("query") or "")
        match = None
        for entry in destinations or []:
            if not isinstance(entry, dict):
                continue
            if _matches(query, str(entry.get("name") or "")) or _matches(query, str(entry.get("destination_id") or "")):
                match = entry
                break
        if match and match.get("destination_id"):
            return {**plan, "args": {"destination_id": str(match["destination_id"])}}
        return {"tool": "get_destinations", "note": f"No destination matched “{query}”."}

    if tool == "place_furniture":
        home = _slice_value(context, "home")
        functions = home.get("room_functions") if isinstance(home.get("room_functions"), dict) else {}
        room = plan.get("room")
        if room not in functions and functions:
            room = str(next(iter(functions)))
        if not room:
            room = home.get("current_room")
        if not isinstance(room, str) or not room:
            return {"tool": "get_home", "note": "Luna could not read the room plan."}
        kind = str(plan.get("furniture_kind") or "chair")
        return {
            **plan,
            "args": {
                "items": [{
                    "kind": kind,
                    "room_id": room,
                    "x": 5,
                    "z": 4,
                    "rotation": 0,
                    "color": "#8f6448",
                }],
            },
        }

    if tool == "style_home":
        args = plan.get("args") if isinstance(plan.get("args"), dict) else {}
        if not args:
            return {"tool": "get_home"}
        return plan

    return plan
