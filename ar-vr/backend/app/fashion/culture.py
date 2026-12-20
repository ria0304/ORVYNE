"""NPC fashion culture: personal style identities and weekly trend response.

Each Lane neighbour already has interests and favourite colour families in
``npc_friendship.PERSONAS``. This module turns those into a readable style
identity and blends it with the deterministic weekly trend so NPCs have their
own taste, follow or sit out trends, and can lead a look instead of only
reacting to the player.

Everything is deterministic per (npc, day): no LLM and no hidden randomness.
"""
from __future__ import annotations

from typing import Any, Dict, List

from ..game import events as game_events
from ..npc.friendship import PERSONAS

STYLE_ARCHETYPES: Dict[str, Dict[str, Any]] = {
    "warm": {"label": "Sun-warm classic", "palette": ["#c68b59", "#e9dcc6", "#8b5e3c"]},
    "bright": {"label": "Jewel maximalist", "palette": ["#7a1f2b", "#1f3f9e", "#c9a24a"]},
    "neutral": {"label": "Quiet minimalist", "palette": ["#23202a", "#f1e6d4", "#77777f"]},
    "cool": {"label": "Cool modernist", "palette": ["#33524f", "#4a6b8a", "#b9bec7"]},
    "pale": {"label": "Soft romantic", "palette": ["#f4efe7", "#e08aa8", "#d9b99b"]},
    "dark": {"label": "After-dark editor", "palette": ["#101010", "#6e2b35", "#b9bec7"]},
}

SIGNATURE_OCCASIONS = (
    "morning market", "gallery evening", "runway front row", "café table", "studio day",
)


def _primary_tag(persona: Dict[str, Any]) -> str:
    tags = persona.get("fav_tags") or ["neutral"]
    return str(tags[0]) if tags else "neutral"


def _occasion(persona: Dict[str, Any]) -> str:
    interests = persona.get("interests") or []
    seed = sum(len(str(interest)) for interest in interests) + len(persona.get("name") or "")
    return SIGNATURE_OCCASIONS[seed % len(SIGNATURE_OCCASIONS)]


def npc_style_identity(npc_id: str) -> Dict[str, Any]:
    """A stable style identity for one NPC, derived from their persona."""
    persona = PERSONAS.get(npc_id)
    if persona is None:
        raise KeyError(npc_id)
    tag = _primary_tag(persona)
    archetype = STYLE_ARCHETYPES.get(tag, STYLE_ARCHETYPES["neutral"])
    return {
        "npc_id": npc_id,
        "name": persona.get("name") or npc_id,
        "role": persona.get("role") or "",
        "style_label": archetype["label"],
        "signature_tags": list(persona.get("fav_tags") or []),
        "signature_palette": list(archetype["palette"]),
        "favourite_look": persona.get("fav_label") or "",
        "signature_occasion": _occasion(persona),
        "interests": list(persona.get("interests") or []),
    }


def npc_trend_view(npc_id: str, day_index: int = 0) -> Dict[str, Any]:
    """One NPC's stance on this week's trend, with a blended palette."""
    identity = npc_style_identity(npc_id)
    trend = game_events.trend_for_day(day_index)
    trend_tags = set(trend.get("tags") or [])
    overlap = len(trend_tags & set(identity["signature_tags"]))
    affinity = min(100, 30 + overlap * 35)
    if affinity >= 65:
        stance = "setting the trend"
    elif affinity >= 45:
        stance = "following along"
    else:
        stance = "sitting this one out"
    accent = str(trend.get("accent") or "")
    palette = identity["signature_palette"]
    if affinity >= 45 and accent:
        palette = [accent] + [colour for colour in palette if colour != accent]
    return {
        **identity,
        "trend": trend,
        "affinity": affinity,
        "stance": stance,
        "palette": palette,
        "comment": (
            f"{identity['name']} is {stance} this week: “{trend.get('label', '')}”."
        ),
    }


def culture_snapshot(day_index: int = 0) -> Dict[str, Any]:
    """The whole Lane's fashion mood for one day."""
    views: List[Dict[str, Any]] = [
        npc_trend_view(npc_id, day_index) for npc_id in PERSONAS
    ]
    trend = game_events.trend_for_day(day_index)
    return {
        "day_index": int(day_index),
        "trend": trend,
        "npcs": views,
        "leaders": [view["name"] for view in views if view["stance"] == "setting the trend"],
        "following": [view["name"] for view in views if view["stance"] == "following along"],
        "sitting_out": [view["name"] for view in views if view["stance"] == "sitting this one out"],
        "dominant_style": max(
            views,
            key=lambda view: view["affinity"],
        )["style_label"] if views else "",
    }
