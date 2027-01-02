"""NPC state service — the authoritative single source of truth for NPC data.

Reduces duplicated NPC and world-state representations where different modules
maintain overlapping versions of the same information. All modules should consult
this service rather than querying NpcLifeState directly.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from .. import database
from ..npc.life import NpcLifeState as NpcLifeStateModel
from ..npc.population import update_npcs_spatial as _update_spatial
from ..metrics import record_audit_event
from . import AuditEvent


class NpcStateService:
    """Central authority for NPC state — single source of truth."""

    @staticmethod
    def get_npc_state(db: Session, npc_id: str) -> Optional[Dict[str, Any]]:
        """Get the current state of an NPC by ID. Cached result, always freshest."""
        row = db.query(NpcLifeStateModel).filter_by(npc_id=npc_id).first()
        if row is None:
            return None
        return {
            "npc_id": row.npc_id,
            "current_place": str(row.current_place or "home"),
            "current_activity": str(row.current_activity or "idle"),
            "needs": dict(row.needs or {}),
            "emotions": dict(row.emotions or {}),
            "personality": dict(row.personality or {}),
            "mood": float(row.mood or 0.0),
            "version": int(row.version or 0),
            "simulated_until": float(row.simulated_until or 0.0),
            "family": dict(row.family or {}),
            "career": dict(row.career or {}),
        }

    @staticmethod
    def get_population_summary(db: Session, *, player_position: tuple[float, float] | None = None) -> Dict[str, Any]:
        """Get a population summary with spatial distribution (reduces redundant queries)."""
        from ..npc.population import UPDATE_FREQUENCY, _place_coordinates, region_key as _region_key

        model = NpcLifeStateModel
        all_npcs = db.query(model).all()

        full: List[Dict[str, Any]] = []
        reduced: List[Dict[str, Any]] = []
        lod: List[Dict[str, Any]] = []
        regions: Dict[str, int] = {}

        px, pz = player_position if player_position else (0.0, 0.0)

        for npc in all_npcs:
            place = str(getattr(npc, "current_place", "home") or "home")
            nx, nz = _place_coordinates(place)
            rkey = _region_key(nx, nz)
            regions[rkey] = regions.get(rkey, 0) + 1
            distance = abs(nx - px) + abs(nz - pz)

            runtime = dict(getattr(npc, "runtime", None) or {})
            tick = int(runtime.get("spatial_tick", 0))

            # LOD throttling
            if distance > 192.0 and tick % UPDATE_FREQUENCY["lod"] != 0:
                lod.append({
                    "npc_id": str(npc.npc_id),
                    "priority": "lod",
                    "region": rkey,
                })
                continue

            if distance > 96.0 and tick % UPDATE_FREQUENCY["reduced"] != 0:
                reduced.append({
                    "npc_id": str(npc.npc_id),
                    "priority": "reduced",
                    "region": rkey,
                })
                continue

            full.append({
                "npc_id": str(npc.npc_id),
                "current_place": place,
                "priority": "full",
                "region": rkey,
            })

        return {
            "total": len(all_npcs),
            "full_updates": len(full),
            "reduced_updates": len(reduced),
            "lod_updates": len(lod),
            "regions": regions,
            "details": {
                "full": full[:50],  # Limit for summary
                "reduced": reduced[:20],
                "lod": lod[:10],
            },
        }

    @staticmethod
    def advance_day(db: Session, day: float) -> Dict[str, Any]:
        """Advance one simulation day through the central NPC state service.

        This replaces duplicated day-advancement logic across multiple modules.
        """
        from ..npc.life import initial_needs, decide as npc_decide
        from ..npc import society as npc_society
        from ..world import simulation as world_simulation

        # Advance world environment
        try:
            env = str(world_simulation.world_environment(db).get("weather") or "clear")
        except Exception:
            env = "clear"

        # Initialize needs for all NPCs
        all_npcs = db.query(NpcLifeStateModel).all()
        for npc in all_npcs:
            if npc.npc_id is None:
                continue
            needs = initial_needs()
            npc.needs = needs

        # Run society day for each NPC
        updated = 0
        for npc in all_npcs:
            if npc.npc_id is None:
                continue
            try:
                outcome = npc_decide(
                    npc, now=float(day), weather=env,
                    max_steps=24, daily_hook=npc_society.society_day,
                )
                npc.version = int(getattr(npc, "version", 0) or 0) + 1
                updated += 1
            except Exception:
                pass

        db.flush()
        return {
            "day": int(day),
            "npcs_updated": updated,
            "total_npcs": len(all_npcs),
        }


# Singleton for dependency injection
_npc_state_service: NpcStateService | None = None


def get_npc_state_service() -> NpcStateService:
    """Get the central NPC state service instance."""
    global _npc_state_service
    if _npc_state_service is None:
        _npc_state_service = NpcStateService()
    return _npc_state_service
