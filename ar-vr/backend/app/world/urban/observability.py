"""Simulation metrics read from the shared database, so all gateways are included."""
from __future__ import annotations

from typing import Any, Dict

from sqlalchemy import case, func

from ... import database
from .budgets import memory_mb, spatial_backlog


def simulation_metrics(db: Any, *, days: int = 30) -> Dict[str, Any]:
    ledger = database.WorldSimulationStepLedger
    latest = db.query(func.max(ledger.day_index)).scalar() or 0
    rows = (
        db.query(
            ledger.step_id, func.count(ledger.id), func.avg(ledger.duration_ms),
            func.max(ledger.duration_ms),
            func.sum(case((ledger.status == "failed", 1), else_=0)),
        )
        .filter(ledger.day_index > latest - max(1, int(days)))
        .group_by(ledger.step_id).order_by(ledger.step_id)
    )
    slot = database.NpcSpatialSlot
    regions = db.query(slot.region, func.count(slot.npc_id)).group_by(slot.region)
    return {
        "latest_day": int(latest),
        "steps": [
            {"step": step, "runs": int(runs), "avg_ms": round(float(avg or 0), 1),
             "max_ms": int(peak or 0), "failures": int(failed or 0)}
            for step, runs, avg, peak, failed in rows
        ],
        "npcs_per_region": {region: int(count) for region, count in regions},
        "spatial_backlog": spatial_backlog(db),
        "gateway_peak_memory_mb": round(memory_mb(), 1),
    }
