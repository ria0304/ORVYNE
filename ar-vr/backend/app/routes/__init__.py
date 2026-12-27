"""ORVYNE API routes.

Provides FastAPI route handlers for all ORVYNE subsystems.
"""
from __future__ import annotations

from . import multiplayer
from . import world
from . import npc_families
from . import npc_life
from . import npc_society
from . import society
from . import world_objects
from . import presence
from . import experiences
from . import home
from . import creator
from . import appearance
from . import inventory
from . import echoes
from . import fashion
from . import market
from . import memories
from . import pets
from . import runway
from . import velaris
from . import wardrobe
from . import captures
from . import communities
from . import commissions
from . import stories
from . import batisse
from . import tryon
from . import luna
from . import liveness

__all__ = [
    "multiplayer", "world", "npc_families", "npc_life", "npc_society",
    "society", "world_objects", "presence", "experiences", "home",
    "creator", "appearance", "inventory", "echoes", "fashion", "market",
    "memories", "pets", "runway", "velaris", "wardrobe", "captures",
    "communities", "commissions", "stories", "batisse", "tryon", "luna",
    "liveness",
]