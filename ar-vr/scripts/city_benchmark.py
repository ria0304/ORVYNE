"""Measure simulation cost as NPC count grows.

Usage (from ar-vr/): PYTHONPATH=backend python scripts/city_benchmark.py 100 1000 5000
Uses a throwaway SQLite database; never point it at real data.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
import tracemalloc

PATH = os.path.join(tempfile.mkdtemp(), "bench.db")
os.environ["DATABASE_URL"] = f"sqlite:///{PATH}"
os.environ.setdefault("ORVYNE_ENV", "test")
os.environ.setdefault("INTEGRATION_JWT_SECRET", "benchmark-only-secret-at-least-32-characters")

from app import database  # noqa: E402
from app.npc import spatial  # noqa: E402
from app.world import city_development, urban  # noqa: E402
from sqlalchemy import event  # noqa: E402


def main(sizes: list[int]) -> None:
    database.Base.metadata.create_all(database.engine)
    queries = [0]
    event.listen(database.engine, "before_cursor_execute", lambda *a: queries.__setitem__(0, queries[0] + 1))
    db = database.SessionLocal()
    city_development.ensure_city(db)
    created = 0
    print("npcs,phase,seconds,cpu_seconds,queries,peak_mb,spatial_backlog")
    for day, size in enumerate(sorted(sizes), start=1):
        for i in range(created, size):
            db.add(database.NpcLifeState(
                npc_id=f"bench-{i}", name=f"Bench {i}", home_place="lane",
                current_place="lane", runtime={},
            ))
        db.commit()
        created = size
        phases = (
            ("spatial", lambda day=day: spatial.run_spatial_pass(db, tick=day, player_positions=[(0.0, 0.0)])),
            ("urban", lambda day=day: urban.advance_urban(db, day=day)),
        )
        for name, run in phases:
            queries[0] = 0
            tracemalloc.start()
            wall, cpu = time.perf_counter(), time.process_time()
            result = run()
            db.commit()
            wall, cpu = time.perf_counter() - wall, time.process_time() - cpu
            peak = tracemalloc.get_traced_memory()[1] / 1e6
            tracemalloc.stop()
            backlog = result.get("deferred", "")
            print(f"{size},{name},{wall:.3f},{cpu:.3f},{queries[0]},{peak:.1f},{backlog}")
    db.close()


if __name__ == "__main__":
    main([int(value) for value in sys.argv[1:]] or [100, 1000])
