"""Regression tests for the navigation, transit, snapshot, BATISSE and backup fixes."""

from __future__ import annotations

import asyncio
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
import sqlalchemy
from app import auth, database
from app.luna.context import ContextSource, RetrievalStatus, build_luna_context
from app.main import app
from app.services import batisse_ownership
from app.world import tick_loop as world_tick_loop
from app.world.living import core as living_core
from auth_support import ensure_account
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'remediation.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    client = TestClient(app)
    yield client
    client.close()
    engine.dispose()


def _headers(user_id: str = "fix-user") -> dict[str, str]:
    ensure_account(user_id)
    return {"Authorization": f"Bearer {auth.create_access_token(user_id)}"}


def _db_session(monkeypatch, tmp_path):
    engine = sqlalchemy.create_engine(
        f"sqlite:///{tmp_path / 'remediation-direct.db'}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", session_factory, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    return database.get_db_session()


def test_navigation_obstacle_endpoints_do_not_recurse(isolated_client):
    from app.routes import navigation

    navigation._dynamic_obstacles.clear()
    headers = _headers()
    added = isolated_client.post(
        "/api/navigation/obstacle/add",
        params={"obstacle_id": "cone-1", "x": 10, "z": 20, "kind": "road_work", "radius": 4},
        headers=headers,
    )
    assert added.status_code == 200, added.text

    nearby = isolated_client.get(
        "/api/navigation/obstacles/in-range",
        params={"x": 11, "z": 21, "radius": 50},
        headers=headers,
    )
    assert nearby.status_code == 200, nearby.text
    assert [item["id"] for item in nearby.json()["obstacles"]] == ["cone-1"]

    navigation._dynamic_obstacles["cone-1"]["last_seen"] = 0
    cleared = isolated_client.post("/api/navigation/obstacles/clear-stale", headers=headers)
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["removed_count"] == 1
    assert nearby.json()["obstacles"][0]["id"] == "cone-1"
    navigation._dynamic_obstacles.clear()


def test_transit_seed_key_changes_with_game_day_and_stays_stable_within_day(db_session):
    from app.npc import runtime as npc_runtime

    def anchor(days: int) -> None:
        row = db_session.query(database.WorldStates).filter_by(user_id="clock-owner").first()
        if row is None:
            row = database.WorldStates(user_id="clock-owner")
            db_session.add(row)
        row.game_clock_anchor_at = datetime.now(timezone.utc) - timedelta(seconds=240 * days + 84)
        db_session.commit()

    loop = world_tick_loop.WorldTickLoop(interval=60)
    anchor(1)
    first = loop.submit_due(db_session)
    second = loop.submit_due(db_session)
    assert first["submitted_segments"]["transit_seed_job"] == second["submitted_segments"]["transit_seed_job"]

    anchor(3)
    third = loop.submit_due(db_session)
    assert third["submitted_segments"]["transit_seed_job"] != first["submitted_segments"]["transit_seed_job"]

    from app.world.living import transit

    jobs = db_session.execute(
        database.JOBS_TABLE.select().where(database.JOBS_TABLE.c.job_type == transit.TRANSIT_SEED_JOB)
    ).mappings().all()
    keys = [job["idempotency_key"] for job in jobs]
    assert len(keys) == len(set(keys))
    assert any(":1:" in key for key in keys)
    assert any(":3:" in key for key in keys)


def test_snapshot_retention_uses_timestamps_and_preserves_milestones():
    now = datetime.now(timezone.utc)
    old = now - timedelta(days=45)
    fresh = now - timedelta(days=2)

    assert living_core.should_prune_snapshot(1, created_at=old, now=now) is True
    assert living_core.should_prune_snapshot(1, created_at=fresh, now=now) is False
    assert living_core.should_prune_snapshot(1, created_at=old, now=now, important=True) is False
    assert living_core.should_prune_snapshot(1, created_at=old, now=now, milestone=True) is False
    assert living_core.should_prune_snapshot(1, created_at=old, now=now, required_for_recovery=True) is False
    assert living_core.should_prune_snapshot(1, current_day=100, ttl_days=30) is True
    assert living_core.should_prune_snapshot(90, current_day=100, ttl_days=30) is False
    assert living_core.should_prune_snapshot(5) is False

    snapshots = [
        {"npc_id": "n1", "day_index": 1, "created_at": old.isoformat(), "ordinary": True},
        {"npc_id": "n1", "day_index": 2, "created_at": old.isoformat(), "milestone": True},
        {"npc_id": "n1", "day_index": 40, "created_at": fresh.isoformat()},
    ]
    result = living_core.prune_presentation_snapshots(snapshots, now=now)
    assert sorted(item["day_index"] for item in result["kept"]) == [2, 40]
    assert [item["day_index"] for item in result["removed"]] == [1]


def test_luna_batisse_context_uses_owned_project_and_is_unavailable_without_one(monkeypatch, tmp_path):
    db = _db_session(monkeypatch, tmp_path)
    try:
        calls: list[int] = []

        async def fake_geometry(self, project_id):
            calls.append(project_id)
            return {"geometry": {"floors": [{"rooms": [{"id": "r1", "name": "Kitchen"}]}]}}

        meta = database.IntegrationMetadata(
            user_id="batisse-owner",
            batisse_project_id=42,
            batisse_project_ids=[42],
            active_batisse_project_id=42,
            room_assignments={},
        )
        db.add(meta)
        db.add(database.IntegrationMetadata(
            user_id="multi-owner",
            batisse_project_ids=[10, 77],
            active_batisse_project_id=77,
            room_assignments={},
        ))
        db.commit()

        with patch("app.services.batisse_service.BatisseService.get_geometry", new=fake_geometry):
            ctx = asyncio.run(build_luna_context("batisse-owner", db, include=["batisse"]))
            assert ctx.batisse.status == RetrievalStatus.AVAILABLE
            assert ctx.batisse.source == ContextSource.BATISSE
            assert ctx.batisse.value["project_id"] == 42
            assert calls == [42]

            multi = asyncio.run(build_luna_context("multi-owner", db, include=["batisse"]))
            assert multi.batisse.value["project_id"] == 77
            assert calls[-1] == 77

            empty = asyncio.run(build_luna_context("no-batisse", db, include=["batisse"]))
            assert empty.batisse.status == RetrievalStatus.UNAVAILABLE
            assert "No linked BATISSE project" in (empty.batisse.error or "")

        assert batisse_ownership.resolve_project_id(db, "multi-owner") == 77
        assert batisse_ownership.resolve_project_id(db, "multi-owner", 10) == 10
        assert batisse_ownership.resolve_project_id(db, "multi-owner", 999) is None
        assert batisse_ownership.link_project(db, "multi-owner", 55) == [10, 77, 55]
        assert batisse_ownership.select_project(db, "multi-owner", 10) is True
        assert batisse_ownership.resolve_project_id(db, "multi-owner") == 10
    finally:
        db.close()


def test_postgres_backup_is_created_verified_and_restored(tmp_path, monkeypatch):
    created_dump = tmp_path / "database.dump"

    class _FakeUrl:
        password = "secret"

        def render_as_string(self, hide_password=False):
            return "postgresql+psycopg2://user:secret@db:5432/orvyne"

    class _FakeEngine:
        url = _FakeUrl()

        class dialect:
            name = "postgresql"

    monkeypatch.setattr(database, "engine", _FakeEngine(), raising=True)

    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        if argv[0].endswith("pg_dump"):
            out = next(arg for arg in argv if arg.startswith("--file="))
            Path(out.split("=", 1)[1]).write_bytes(b"PGDMP-fake-archive")
        stdout = ";\n1; 1259 16389 TABLE public accounts postgres\n" if argv[0].endswith("pg_restore") else ""
        return subprocess.CompletedProcess(argv, 0, stdout=stdout, stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    backup = database.create_backup(None, backup_dir=str(tmp_path / "backup"))
    assert backup is not None
    assert backup["kind"] == "postgres"
    assert backup["verified"] is True
    assert Path(backup["path"]).exists()
    assert database.verify_backup(backup["path"], {"accounts"}) is True
    assert database.verify_backup(backup["path"], {"missing_table"}) is False

    restored = database.restore_backup(backup["path"])
    assert restored["restored"] is True
    assert restored["kind"] == "postgres"
    restore_calls = [argv for argv in calls if argv[0].endswith("pg_restore")]
    assert any("--clean" in argv and "--if-exists" in argv for argv in restore_calls)
    assert all("secret" in str(argv) for argv in restore_calls if "--dbname=" in str(argv))
    assert "secret" not in repr(restored)
