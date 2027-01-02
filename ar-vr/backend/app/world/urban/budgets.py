"""Per-domain processing budgets and the load-based capacity signal."""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Optional

from ... import database

# domain -> (critical, items per day at capacity 1.0)
DOMAINS = {
    "households": (True, 500),
    "businesses": (False, 200),
    "infrastructure": (False, 100),
    "environment": (False, 100),
}
BACKGROUND_MAX_SKIP = 3


def memory_mb() -> float:
    """Peak resident memory of this process (0 where unavailable)."""
    try:
        import resource
    except ImportError:  # Windows
        return 0.0
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (1024.0 * 1024.0) if sys.platform == "darwin" else peak / 1024.0


def spatial_backlog(db: Any) -> int:
    state = db.query(database.NpcSpatialPassState.pass_tick).filter_by(id=1).scalar() or 0
    slot = database.NpcSpatialSlot
    return db.query(slot).filter(slot.next_due_tick <= state).count()


def capacity_factor(db: Any, duration_factor: Optional[float] = None) -> float:
    """Combine step-duration feedback with backlog and memory pressure (0.25-2.0)."""
    factor = 1.0 if duration_factor is None else float(duration_factor)
    backlog = spatial_backlog(db)
    # Catch up on a backlog only while steps are not already running slowly.
    if backlog > 100 and factor >= 1.0:
        factor *= min(1.5, 1.0 + backlog / 2000.0)
    limit = float(os.environ.get("ORVYNE_SIM_MEMORY_LIMIT_MB", "2048") or 2048)
    if memory_mb() > limit:
        factor *= 0.5
    return max(0.25, min(2.0, factor))


def plan(day: int, factor: float) -> Dict[str, int]:
    """Item limits per domain; background domains run every third day under load."""
    limits: Dict[str, int] = {}
    for name, (critical, items) in DOMAINS.items():
        if not critical and factor < 0.75 and day % BACKGROUND_MAX_SKIP:
            limits[name] = 0
        else:
            limits[name] = max(25, int(items * factor))
    return limits
