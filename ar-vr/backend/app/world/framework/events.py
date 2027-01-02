"""In-process domain events for the shared world simulation framework."""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DomainEvent:
    type: str
    payload: Dict[str, Any] = field(default_factory=dict)
    day: int = 0
    occurred_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    source: str = "world-simulation"


class WorldEventBus:
    """Synchronous publish/subscribe bus with isolated subscriber failures."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._subscribers: Dict[str, List[Callable[[DomainEvent], Any]]] = {}

    def subscribe(self, event_type: str, handler: Callable[[DomainEvent], Any]) -> Callable[[], None]:
        with self._lock:
            self._subscribers.setdefault(str(event_type), []).append(handler)

        def unsubscribe() -> None:
            with self._lock:
                handlers = self._subscribers.get(str(event_type), [])
                if handler in handlers:
                    handlers.remove(handler)

        return unsubscribe

    def publish(
        self,
        event_type: str,
        payload: Dict[str, Any] | None = None,
        *,
        day: int = 0,
        source: str = "world-simulation",
    ) -> DomainEvent:
        event = DomainEvent(type=str(event_type), payload=dict(payload or {}), day=int(day), source=str(source))
        with self._lock:
            handlers = list(self._subscribers.get(event.type, ())) + list(self._subscribers.get("*", ()))
        for handler in handlers:
            try:
                handler(event)
            except Exception:
                logger.warning("world simulation subscriber failed for %s", event.type, exc_info=True)
        return event

    def clear(self) -> None:
        with self._lock:
            self._subscribers.clear()


_DEFAULT_BUS = WorldEventBus()


def get_event_bus() -> WorldEventBus:
    return _DEFAULT_BUS


def subscribe(event_type: str, handler: Callable[[DomainEvent], Any]) -> Callable[[], None]:
    return _DEFAULT_BUS.subscribe(event_type, handler)


def publish(
    event_type: str,
    payload: Dict[str, Any] | None = None,
    *,
    day: int = 0,
    source: str = "world-simulation",
) -> DomainEvent:
    return _DEFAULT_BUS.publish(event_type, payload, day=day, source=source)


__all__ = ["DomainEvent", "WorldEventBus", "get_event_bus", "publish", "subscribe"]
