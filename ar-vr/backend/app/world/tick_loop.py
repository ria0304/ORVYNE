"""Continuous world heartbeat: durable simulation jobs driven by the game clock.

The world stays alive without a request loop: the Lane clock advances in real
time (``game.clock``) and this loop translates that into idempotent outbox jobs
-- NPC life sweeps and world day sweeps -- at a bounded cadence. Every gateway
may run the loop; the per-game-bucket idempotency keys collapse concurrent
submissions into a single job, and the job handlers are themselves lease-guarded
and idempotent, so a duplicate can never advance an NPC twice.

For load balancing across multiple instances, buckets are subdivided into
sub-hour segments (every 2 hours) so that different instances can process
different segments of the same game day without contention.
"""
from __future__ import annotations

import logging
import os
import threading
from typing import Any, Dict, Optional

from .. import database

logger = logging.getLogger(__name__)

TICK_INTERVAL_SECONDS = float(os.getenv("ORVYNE_WORLD_TICK_INTERVAL_SECONDS", "30"))

# ─── Sub-day bucketing for distributed load balancing ────────────────────
# Each game day is divided into segments of SUB_DAY_SECONDS seconds.
# Default is 7200 seconds (2 hours), giving 12 segments per day.
SUB_DAY_SECONDS = 7200
SEGMENTS_PER_DAY = int(86400.0 / SUB_DAY_SECONDS)
# World identity keeps job keys unique when several persistent worlds share a queue.
WORLD_ID = os.getenv("ORVYNE_WORLD_ID", "orvyne")


def _world_id() -> str:
    return os.getenv("ORVYNE_WORLD_ID", WORLD_ID) or "orvyne"


class WorldTickLoop:
    """Background thread that submits due simulation jobs on the game clock."""

    def __init__(self, interval: float = TICK_INTERVAL_SECONDS) -> None:
        self.interval = max(1.0, float(interval))
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.last_outcome: Dict[str, Any] = {}

    @staticmethod
    def _game_segment(game_day: int, segment_index: int) -> Tuple[int, int, int]:
        """Compute game day/hour/segment for a given segment index.
        
        Each game day is divided into SUB_DAY_SECONDS-second segments.
        The segment_index is 0-based (0 = first segment of the day).
        """
        segment_start_sec = segment_index * SUB_DAY_SECONDS
        seg_hour = (segment_start_sec // 3600) % 24
        seg_day = game_day + (segment_start_sec // 86400)
        seg_index = segment_index
        return seg_day, seg_hour, seg_index

    def submit_due(self, db: Any) -> Dict[str, Any]:
        """Submit simulation jobs for the current game time, subdivided into
        segments for distributed load balancing across multiple instances.

        Each game day is split into ``SEGMENTS_PER_DAY`` segments (default 12,
        each 2 hours). Idempotency keys include the segment index so that
        different instances can submit different segments without conflict.
        """
        from .. import job_worker as jw
        from ..npc import runtime as npc_runtime
        from . import scheduler as world_scheduler
        from ..world import history as world_history
        from ..fashion.industry.upkeep import FASHION_UPKEEP_JOB as fashion_upkeep
        from ..world.framework import coordinator as world_framework
        from ..world.living import transit as living_world

        delivery = None
        try:
            from .framework import durable_events
            from .framework.events import get_event_bus

            delivery = durable_events.pump_domain_events(db, bus=get_event_bus())
        except Exception:
            logger.warning("World domain event delivery failed", exc_info=True)
            db.rollback()
        game_now = npc_runtime.world_game_time(db)
        game_day = int(game_now)
        game_hour = int(game_now * 24.0)

        # Determine which segments are due based on current game time.
        # The current segment index is based on elapsed game seconds.
        elapsed_seconds = int((game_now - float(game_day)) * 86400.0)
        current_segment = elapsed_seconds // SUB_DAY_SECONDS
        current_segment = min(current_segment, SEGMENTS_PER_DAY - 1)

        # Park vehicles whose driver stopped heartbeating (tab closed, gateway
        # crashed). Idempotent and cheap: only unparked rows are considered.
        from .. import vehicle_sessions

        parked_vehicles = vehicle_sessions.sweep_stale(db)

        # Submit jobs for all segments up to and including the current one,
        # so that lagging instances can catch up.
        submitted: Dict[str, Any] = {}
        for seg in range(SEGMENTS_PER_DAY):
            if seg > current_segment + 1:
                # Don't submit future segments; let them be submitted when
                # the game clock reaches that time.
                break
            seg_day, seg_hour, seg_index = self._game_segment(game_day, seg)

            # NPC tick job per segment - more granular distribution
            npc_key = f"npc-tick:{seg_day}:{seg_hour}:{seg_index}"
            npc_job = jw.submit_job(
                db,
                job_type=npc_runtime.NPC_TICK_JOB,
                payload={
                    "max_batches": npc_runtime.NPC_TICK_MAX_BATCHES,
                    "max_seconds": npc_runtime.NPC_TICK_MAX_SECONDS,
                    "segment_index": seg_index,
                },
                idempotency_key=npc_key,
            )
            submitted["npc_job"] = npc_job.get("job_id")

            # World sweep job per segment
            world_key = f"world-sweep:{seg_day}:{seg_index}"
            world_job = jw.submit_job(
                db,
                job_type=world_scheduler.SWEEP_JOB,
                payload={"segment_index": seg_index},
                idempotency_key=world_key,
            )
            submitted["world_job"] = world_job.get("job_id")

            # History maintenance per segment
            history_key = f"world-history-maintenance:{seg_day}:{seg_index}"
            history_job = jw.submit_job(
                db,
                job_type=world_history.HISTORY_MAINTENANCE_JOB,
                payload={"segment_index": seg_index},
                idempotency_key=history_key,
            )
            submitted["history_job"] = history_job.get("job_id")

            # Fashion upkeep per segment
            fashion_key = f"fashion-upkeep:{seg_day}:{seg_index}"
            upkeep_job = jw.submit_job(
                db,
                job_type=fashion_upkeep,
                payload={"day": seg_day, "segment_index": seg_index},
                idempotency_key=fashion_key,
            )
            submitted["upkeep_job"] = upkeep_job.get("job_id")

            # Simulation day job - only for the current segment
            if seg == current_segment:
                sim_key = f"world-simulation:{seg_day}:{seg_index}"
                simulation_job = jw.submit_job(
                    db,
                    job_type=world_framework.SIMULATION_DAY_JOB,
                    payload={"day": seg_day, "segment_index": seg_index},
                    idempotency_key=sim_key,
                )
                submitted["simulation_job"] = simulation_job.get("job_id")

            # Transit seed job per segment; the key includes world, game day and
            # segment so a later day never collides with a retained completed key.
            transit_key = f"living-transit-seed:{_world_id()}:{seg_day}:{seg_index}"
            transit_seed_job = jw.submit_job(
                db,
                job_type=living_world.TRANSIT_SEED_JOB,
                payload={"segment_index": seg_index, "day": seg_day, "world_id": _world_id()},
                idempotency_key=transit_key,
            )
            submitted["transit_seed_job"] = transit_seed_job.get("job_id")

        self.last_outcome = {
            "game_time": round(game_now, 6),
            "submitted_segments": submitted,
            "current_segment": current_segment,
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


__all__ = ["TICK_INTERVAL_SECONDS", "WorldTickLoop", "SUB_DAY_SECONDS", "SEGMENTS_PER_DAY"]
