"""World-signals adapter.

NPCs and Luna read "district mood / style vector" input only through this
module. The default provider returns a neutral signal; the Echoes
 district-mood provider registers a real one (`register_provider`)
without touching any consumer. Signals are plain JSON-safe dicts and are
never treated as instructions — consumers may only *bias* deterministic
local behaviour (outfit colour palette hint, gathering place, greeting
tone). Unknown/missing input is neutral, never an invented fact.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional

NEUTRAL_STYLE_VECTOR: Dict[str, float] = {
    "warmth": 0.5, "formality": 0.5, "playfulness": 0.5, "colourfulness": 0.5,
}

_provider: Optional[Callable[..., Dict[str, Any]]] = None


def register_provider(fn: Callable[..., Dict[str, Any]]) -> None:
    """Register an external (e.g. Echoes) signals provider. Local-only hook."""
    global _provider
    _provider = fn


def clear_provider() -> None:
    global _provider
    _provider = None


def neutral_signals(district: str = "lane") -> Dict[str, Any]:
    return {
        "source": "neutral-default",
        "district": district or "lane",
        "district_mood": "neutral",
        "style_vector": dict(NEUTRAL_STYLE_VECTOR),
        "event_hint": None,
    }


def get_world_signals(db: Any = None, user_id: str = "", district: str = "lane") -> Dict[str, Any]:
    """Return world signals for a district; neutral when no provider is set."""
    if _provider is not None:
        try:
            raw = _provider(db, user_id, district)
        except Exception:
            return neutral_signals(district)
        if isinstance(raw, dict) and raw:
            merged = neutral_signals(district)
            merged.update(raw)
            merged.setdefault("source", "registered-provider")
            if not isinstance(merged.get("style_vector"), dict):
                merged["style_vector"] = dict(NEUTRAL_STYLE_VECTOR)
            else:
                vec = dict(NEUTRAL_STYLE_VECTOR)
                for k, v in merged["style_vector"].items():
                    try:
                        vec[str(k)] = max(0.0, min(1.0, float(v)))
                    except (TypeError, ValueError):
                        continue
                merged["style_vector"] = vec
            return merged
    return neutral_signals(district)
