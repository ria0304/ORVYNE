"""Deterministic primitives shared across the NPC simulation.

Pure helpers only (hashing, clamped values, time buckets, tokenisation) so any
NPC module can import them without creating a cycle.
"""
from __future__ import annotations

import hashlib
import math
from typing import Any, Sequence


def _seed(*parts: Any) -> int:
    digest = hashlib.sha256("|".join(str(part) for part in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def _unit(*parts: Any) -> float:
    """Deterministic value in [0, 1)."""
    return (_seed(*parts) % 1_000_000) / 1_000_000.0


def _pick(options: Sequence[Any], seed: int) -> Any:
    if not options:
        return None
    return options[seed % len(options)]


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, float(value)))


def hour_of(t: float) -> float:
    return (float(t) % 1.0) * 24.0


def day_of(t: float) -> int:
    return int(math.floor(float(t)))


def _tokens(text: str) -> set[str]:
    return {word for word in "".join(ch if ch.isalnum() else " " for ch in text.lower()).split() if len(word) > 2}


