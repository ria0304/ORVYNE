"""Living-world simulation package.

Activates the world-events, player-impact, world-memory, environmental and
world-economy schema (migrations 0015-0019) and adds the public transport
tables, with durable job handlers wired into the world tick loop.
"""
from __future__ import annotations

from . import city_development, core, economy, environment, events, infrastructure, services, transit

__all__ = [
    "city_development",
    "core",
    "economy",
    "environment",
    "events",
    "infrastructure",
    "services",
    "transit",
]
