"""One daily urban pass, bounded by per-domain budgets."""
from __future__ import annotations

from typing import Any, Dict, Optional

from . import budgets
from .business import advance_businesses
from .consistency import reconcile
from .environment import advance_environment
from .households import advance_households
from .infrastructure import advance_infrastructure

RECONCILE_EVERY_DAYS = 7


def advance_urban(db: Any, *, day: int, duration_factor: Optional[float] = None) -> Dict[str, Any]:
    from ...npc import runtime as npc_runtime

    try:
        weather = str(npc_runtime.world_environment(db).get("weather") or "clear")
    except Exception:  # noqa: BLE001 - environment optional in focused tests
        weather = "clear"
    factor = budgets.capacity_factor(db, duration_factor)
    limits = budgets.plan(int(day), factor)
    result: Dict[str, Any] = {"day": int(day), "capacity_factor": round(factor, 3), "budgets": limits}
    if int(day) % RECONCILE_EVERY_DAYS == 0:
        result["consistency"] = reconcile(db)
    result["households"] = advance_households(db, day=int(day), limit=limits["households"])
    if limits["infrastructure"]:
        result["infrastructure"] = advance_infrastructure(db, day=int(day), limit=limits["infrastructure"])
    if limits["businesses"]:
        result["businesses"] = advance_businesses(
            db, day=int(day), limit=limits["businesses"], weather=weather)
    if limits["environment"]:
        result["environment"] = advance_environment(
            db, day=int(day), limit=limits["environment"], weather=weather)
    return result
