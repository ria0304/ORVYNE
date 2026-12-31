"""Population and NPC-state benchmark for ORVYNE.

Measures latency and throughput for the core population-planning and
state-aggregation code paths.  Runs against the same in-process SQLite
engine used by the test suite, so no external services are required.

import sys  # noqa: E402
import os as _os  # noqa: E402
# Use an absolute path so that sys.path.insert works regardless of cwd.
_script_dir = _os.path.dirname(_os.path.abspath(__file__))
_backend_dir = _os.path.join(_script_dir, '..', 'backend')
if _backend_dir not in sys.path:
    sys.path.insert(0, _backend_dir)

Output
------
A JSON object written to stdout with the following shape::

  {
    "population_plan": { "mean_ms": ..., "p95_ms": ..., "throughput_rps": ... },
    "distribute_population": { "mean_ms": ..., "p95_ms": ..., "throughput_rps": ... },
    "deep_state_from_rows": { "mean_ms": ..., "p95_ms": ..., "throughput_rps": ... },
    "state_payload": { "mean_ms": ..., "p95_ms": ..., "throughput_rps": ... },
    "simulate_batch": { "mean_ms": ..., "p95_ms": ..., "throughput_rps": ... },
    "iterations": N
  }

The script is deliberately I/O-free; all measurements are pure CPU timing.
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# ---------------------------------------------------------------------------
# Engine setup – mirrors the conftest fixtures so we hit real ORM paths.
# ---------------------------------------------------------------------------

TMP_DIR = os.getenv("TMPDIR", "/tmp")
DB_PATH = os.getenv(
    "BENCH_DB_PATH", os.path.join(TMP_DIR, "orvyne_bench.db")
)
engine = create_engine(
    f"sqlite:///{DB_PATH}", future=True, connect_args={"check_same_thread": False}
)
session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)

# Monkeypatch the package-level engine so the imported modules use it.
import app.database as _db_mod
_db_mod.engine = engine
_db_mod.SessionLocal = session_factory
_db_mod._schema_ready = False
from app import database  # re-bind after engine set
database.engine = engine
database.SessionLocal = session_factory
database._schema_ready = False
database.init_db()

# ---------------------------------------------------------------------------
# Imports after engine is wired up
# ---------------------------------------------------------------------------

from app.npc.population import (
    population_plan,
    distribute_population,
    MAX_TOTAL_POPULATION,
)
from app.npc.runtime import (
    plan_tick,
    simulate_batch,
    DEFAULT_LEASE_SECONDS,
    acquire_lease,
    release_lease,
)
from app.npc.state import (
    deep_state_from_rows,
    deep_state,
    summarize_deep_state,
)
from app.npc.life import (
    state as npc_life_state,
    load_or_create,
    simulated_until,
)
from app.npc.depth import state_payload as depth_state_payload
from app.world.history import (
    enqueue_snapshot,
    recovery_report,
    WorldSnapshots,
    WorldStateHistory,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def now_epoch() -> float:
    return datetime.now(timezone.utc).timestamp()


def bench_func(name: str, fn, *args, repeats: int = 100) -> Dict[str, Any]:
    """Run *fn* *repeats* times and collect timing statistics."""
    durations: List[float] = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        fn(*args)
        durations.append(time.perf_counter() - t0)
    durations.sort()
    mean_ms = sum(durations) / len(durations) * 1000.0
    p95_ms = durations[int(0.95 * len(durations))] * 1000.0
    throughput = len(durations) / sum(durations)  # calls per second
    return {
        f"{name}_mean_ms": round(mean_ms, 3),
        f"{name}_p95_ms": round(p95_ms, 3),
        f"{name}_throughput_rps": round(throughput, 3),
    }


def main() -> None:
    # Ensure we have a fresh clean state for each measurement.
    # Drop/recreate the schema each run so we don't accumulate history.
    database.SessionLocal.remove()
    # Warm‑up.
    population_plan(hour=12.0, day=1)
    distribute_population([], plan={"places": {}, "total": 0}, hour=12.0, day=1)
    plan_tick([], now=now_epoch(), budget=8)
    simulate_batch([], now=now_epoch(), budget=8, weather="clear")
    deep_state_from_rows(
        user_id="bench",
        npc_id="bench",
        life_state=None,
        depth_row=None,
        legacy_row=None,
        friendship_row=None,
        hour=12.0,
        weather="clear",
    )
    # Run actual benchmarks.
    results: Dict[str, Any] = {}

    # 1. population_plan
    results.update(bench_func("population_plan", population_plan, hour=12.0, day=1, repeats=200))

    # 2. distribute_population – needs a small population of states.
    # Build a minimal roster via load_or_create for a few NPCs.
    states: List[Any] = []
    for i in range(5):
        sid = f"bench-npc-{i}"
        load_or_create(database.SessionLocal(), sid)
        row = database.SessionLocal().query(database.NpcLifeState).filter_by(npc_id=sid).first()
        states.append(row)
    # distribute_population needs a plan dict; we create one based on hour 14, day 3.
    plan = population_plan(hour=14.0, day=3)
    results.update(
        bench_func(
            "distribute_population",
            distribute_population,
            states,
            plan,
            hour=14.0,
            day=3,
            repeats=200,
        )
    )

    # 3. deep_state_from_rows (no life row => depth only)
    results.update(
        bench_func(
            "deep_state_from_rows",
            deep_state_from_rows,
            user_id="bench",
            npc_id="bench",
            life_state=None,
            depth_row=None,
            legacy_row=None,
            friendship_row=None,
            hour=12.0,
            weather="clear",
            repeats=200,
        )
    )

    # 4. deep_state_from_rows with a life row.
    load_or_create(database.SessionLocal(), "bench-life")
    life_row = database.SessionLocal().query(database.NpcLifeState).filter_by(npc_id="bench-life").first()
    results.update(
        bench_func(
            "deep_state_from_rows_life",
            deep_state_from_rows,
            user_id="bench",
            npc_id="bench",
            life_state=life_row,
            depth_row=None,
            legacy_row=None,
            friendship_row=None,
            hour=12.0,
            weather="clear",
            repeats=200,
        )
    )

    # 5. state_payload (depth) – the per-user depth payload.
    results.update(
        bench_func(
            "state_payload",
            depth_state_payload,
            user_id="bench",
            npc_id="bench",
            hour=12.0,
            weather="clear",
            repeats=200,
        )
    )

    # 6. plan_tick / simulate_batch with a small state list.
    more_states: List[Any] = []
    for i in range(10):
        sid = f"bench-npc-{i + 100}"
        load_or_create(database.SessionLocal(), sid)
        more_states.append(database.SessionLocal().query(database.NpcLifeState).filter_by(npc_id=sid).first())
    results.update(
        bench_func(
            "simulate_batch",
            simulate_batch,
            more_states,
            now=now_epoch(),
            budget=8,
            weather="clear",
            repeats=100,
        )
    )

    # 7. summarize_deep_state (post-processing)
    # Build a minimal deep_state dict first.
    base_deep = deep_state_from_rows(
        user_id="bench",
        npc_id="bench",
        life_state=None,
        depth_row=None,
        legacy_row=None,
        friendship_row=None,
        hour=12.0,
        weather="clear",
    )
    results.update(
        bench_func(
            "summarize_deep_state",
            summarize_deep_state,
            base_deep,
            repeats=500,
        )
    )

    # ------------------------------------------------------------------
    # Print JSON to stdout
    # ------------------------------------------------------------------
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()