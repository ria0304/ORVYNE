"""Continuous world heartbeat: durable simulation jobs driven by the game clock.

The world stays alive without a request loop: the Lane clock advances in real
time (``game.clock``) and this loop translates that into idempotent outbox jobs
-- NPC life sweeps and world day sweeps -- at a bounded cadence. Every gateway
may run the loop; the per-game-bucket idempotency keys collapse concurrent
submissions into a single job, and the job handlers are themselves lease-guarded
and idempotent, so a duplicate can never advance an NPC twice.
"""
from __future__ import annotations

import logging
import os
import threading
from typing import Any, Dict, Optional

from .. import database

logger = logging.getLogger(__name__)

TICK_INTERVAL_SECONDS = float(os.getenv("ORVYNE_WORLD_TICK_INTERVAL_SECONDS", "30"))


class WorldTickLoop:
    """Background thread that submits due simulation jobs on the game clock."""

    def __init__(self, interval: float = TICK_INTERVAL_SECONDS) -> None:
        self.interval = max(1.0, float(interval))
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.last_outcome: Dict[str, Any] = {}

    def submit_due(self, db: Any) -> Dict[str, Any]:
        """Submit the NPC sweep and world day sweep for the current game time.

        Keys are bucketed on game time (one NPC sweep per game hour, one world
        sweep per game day), so two gateways racing here create one job each,
        not two.
        """
        from .. import job_worker as jw
        from ..npc import runtime as npc_runtime
        from . import scheduler as world_scheduler

        delivery = None
        try:
            from .framework import durable_events
            from .framework.events import get_event_bus

            delivery = durable_events.pump_domain_events(db, bus=get_event_bus())
        except Exception:
            logger.warning("World domain event delivery failed", exc_info=True)
            db.rollback()
        game_now = npc_runtime.world_game_time(db)
        game_hour = int(game_now * 24.0)
        game_day = int(game_now)
        # Park vehicles whose driver stopped heartbeating (tab closed, gateway
        # crashed). Idempotent and cheap: only unparked rows are considered.
        from .. import vehicle_sessions

        parked_vehicles = vehicle_sessions.sweep_stale(db)
        npc_job = jw.submit_job(
            db,
            job_type=npc_runtime.NPC_TICK_JOB,
            payload={
                "max_batches": npc_runtime.NPC_TICK_MAX_BATCHES,
                "max_seconds": npc_runtime.NPC_TICK_MAX_SECONDS,
            },
            idempotency_key=f"npc-tick:{game_hour}",
        )
        world_job = jw.submit_job(
            db,
            job_type=world_scheduler.SWEEP_JOB,
            payload={},
            idempotency_key=f"world-sweep:{game_day}",
        )
        from . import history as world_history

        history_job = jw.submit_job(
            db,
            job_type=world_history.HISTORY_MAINTENANCE_JOB,
            payload={},
            idempotency_key=f"world-history-maintenance:{game_day}",
        )
        from ..fashion.industry import upkeep as fashion_upkeep
        from ..world import living as living_world
        from . import framework as world_framework

        upkeep_job = jw.submit_job(
            db,
            job_type=fashion_upkeep.FASHION_UPKEEP_JOB,
            payload={"day": game_day},
            idempotency_key=f"fashion-upkeep:{game_day}",
        )
        simulation_job = jw.submit_job(
            db,
            job_type=world_framework.SIMULATION_DAY_JOB,
            payload={"day": game_day},
            idempotency_key=f"world-simulation:{game_day}",
        )
        transit_seed_job = jw.submit_job(
            db,
            job_type=living_world.transit.TRANSIT_SEED_JOB,
            payload={},
            idempotency_key="living-transit-seed",
        )
        self.last_outcome = {
            "game_time": round(game_now, 6),
            "npc_job": npc_job.get("job_id"),
            "world_job": world_job.get("job_id"),
            "history_job": history_job.get("job_id"),
            "upkeep_job": upkeep_job.get("job_id"),
            "simulation_job": simulation_job.get("job_id"),
            "events_job": simulation_job.get("job_id"),
            "environment_job": simulation_job.get("job_id"),
            "economy_job": simulation_job.get("job_id"),
            "transit_seed_job": transit_seed_job.get("job_id"),
            "parked_vehicles": parked_vehicles,
            "domain_events_delivered": (delivery or {}).get("delivered", 0),
        }
        return self.last_outcome

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            db = database.get_db_session()
            try:
                self.submit_due(db)
            except Exception:
                logger.warning("World tick loop cycle failed", exc_info=True)
            finally:
                db.close()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="world-tick-loop", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
        self._thread = None


__all__ = ["TICK_INTERVAL_SECONDS", "WorldTickLoop"]
