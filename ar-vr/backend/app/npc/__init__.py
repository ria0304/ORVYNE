"""ORVYNE NPC subsystem.

Provides NPC autonomy, society, families, population, economy, and life systems.
"""
from __future__ import annotations

from . import families
from . import population
from . import society
from . import life as npc_life
from . import goals
from . import primitives
from . import relationships
from . import autonomy

__all__ = [
    "families", "population", "society", "npc_life", "goals",
    "primitives", "relationships", "autonomy",
]