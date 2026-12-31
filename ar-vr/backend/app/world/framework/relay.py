"""Tell connected players that the shared world has moved on.

Domain events reach each gateway's in-process bus (its own directly, other
gateways' through ``pump_domain_events``). This forwards a small notice to the
players connected to this gateway. Event payloads stay server-side: they can
name other players, so clients refetch what they are allowed to see.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable, List

from .events import DomainEvent, WorldEventBus, get_event_bus

logger = logging.getLogger(__name__)

RELAYED_EVENTS = (
    "world.events.ticked",
    "world.environment.ticked",
    "world.economy.ticked",
    "city.day_advanced",
    "city.building_completed",
    "city.building_upgraded",
    "city.building_demolished",
    "city.building_rebuilt",
    "npc.families.advanced",
    "npc.society.advanced",
    "npc.migration.advanced",
    "world.civilization.advanced",
    "world.society.advanced",
)


def attach_world_relay(hub: Any, loop: asyncio.AbstractEventLoop, *, bus: WorldEventBus | None = None) -> Callable[[], None]:
    """Subscribe ``hub`` to world events; returns a function that detaches it.

    Events are published from worker threads, so sends are handed to ``loop``.
    """
    target = bus or get_event_bus()

    def forward(event: DomainEvent) -> None:
        if loop.is_closed():
            return
        notice = {"type": "world_event", "event": event.type, "day": int(event.day)}
        asyncio.run_coroutine_threadsafe(hub.announce(notice), loop)

    removers: List[Callable[[], None]] = [target.subscribe(name, forward) for name in RELAYED_EVENTS]

    def detach() -> None:
        for remove in removers:
            remove()

    return detach


__all__ = ["RELAYED_EVENTS", "attach_world_relay"]
