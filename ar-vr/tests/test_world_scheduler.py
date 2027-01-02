"""Durable world scheduler: idempotent day ticks and bounded offline replay.

The worker is modelled faithfully: draining executes each pending job once and
marks it succeeded, so idempotency is exercised at the job-key level exactly as
it is in production.
"""

from __future__ import annotations

from app import database
from app.world import history, scheduler


def _tick_jobs(db):
    return db.execute(
        database.JOBS_TABLE.select().where(database.JOBS_TABLE.c.job_type == scheduler.DAY_TICK_JOB)
    ).mappings().all()


def _drain(db) -> list[str]:
    """Execute every pending job once (history/snapshot handlers), mark succeeded."""
    processed: list[str] = []
    jobs = db.execute(
        database.JOBS_TABLE.select().where(database.JOBS_TABLE.c.status == "pending")
    ).mappings().all()
    for raw in jobs:
        job = dict(raw)
        if job["job_type"] == history.HISTORY_JOB:
            history.handle_world_history_write(db, job["payload"])
        elif job["job_type"] == history.SNAPSHOT_JOB:
            history.handle_world_snapshot(db, job["payload"])
        elif job["job_type"] == scheduler.DAY_TICK_JOB:
            scheduler.handle_world_day_tick(db, job["payload"])
        else:
            continue
        db.execute(
            database.JOBS_TABLE.update()
            .where(database.JOBS_TABLE.c.job_id == job["job_id"])
            .values(status="succeeded")
        )
        db.commit()
        processed.append(job["job_type"])
    return processed


def test_day_summary_is_deterministic_and_complete():
    first = scheduler.day_summary("alice", 8)
    assert first == scheduler.day_summary("alice", 8)
    assert first["season"] == "summer"
    assert len(first["weather"]) == 4
    assert set(first["event"]) == {"id", "type", "title"}
    assert "holiday" in first


def test_run_due_ticks_is_idempotent_per_user_day(db_session):
    scheduler.run_due_ticks(db_session, "alice", 5)
    first = len(_tick_jobs(db_session))
    assert first == 6  # days 0..5

    scheduler.run_due_ticks(db_session, "alice", 5)
    assert len(_tick_jobs(db_session)) == first  # no duplicates

    scheduler.run_due_ticks(db_session, "alice", 6)
    assert len(_tick_jobs(db_session)) == first + 1


def test_long_absence_is_bounded_by_replay_window(db_session):
    result = scheduler.run_due_ticks(db_session, "alice", 400, max_replay_days=30)
    assert result["replay_days"] == 30
    assert result["first_day"] == 371
    assert len(_tick_jobs(db_session)) == 30


def test_day_tick_effects_are_idempotent(db_session):
    payload = scheduler.day_summary("alice", 3)
    scheduler.handle_world_day_tick(db_session, payload)
    _drain(db_session)
    after_first = db_session.query(database.WorldStateHistory).count()
    assert after_first == 1
    version_after_first = db_session.query(database.WorldStates).filter_by(user_id="alice").one().world_state_version

    # A second tick for the same day enqueues with the same key: no new work.
    scheduler.handle_world_day_tick(db_session, payload)
    assert _drain(db_session) == []
    assert db_session.query(database.WorldStateHistory).count() == after_first
    assert db_session.query(database.WorldStates).filter_by(user_id="alice").one().world_state_version == version_after_first


def test_season_boundary_records_a_snapshot(db_session):
    payload = scheduler.day_summary("alice", 7)  # 7 = season boundary
    scheduler.handle_world_day_tick(db_session, payload)
    _drain(db_session)
    snaps = db_session.query(database.WorldSnapshots).filter_by(user_id="alice", state_key="environment").all()
    assert len(snaps) == 1


def test_scheduled_events_activate_by_day(db_session):
    db_session.add(
        database.WorldEventManagement(
            event_id="evt-festival-1",
            organizer_user_id="admin",
            event_type="festival",
            title="Lane Festival",
            scheduled_day=6,
        )
    )
    db_session.commit()

    assert scheduler._activate_scheduled_events(db_session, 5) == 0
    assert scheduler._activate_scheduled_events(db_session, 6) == 1
    assert db_session.query(database.WorldEventManagement).one().is_active is True

    assert scheduler._activate_scheduled_events(db_session, 20) == 1
    assert db_session.query(database.WorldEventManagement).one().is_active is False


def test_offline_summary_after_replayed_days(db_session):
    for day in range(3):
        scheduler.handle_world_day_tick(db_session, scheduler.day_summary("alice", day))
    _drain(db_session)
    summary = history.offline_summary(db_session, "alice")
    assert summary["count"] == 3
    assert {h["change_type"] for h in summary["highlights"]} == {"day_tick"}

def test_sweep_active_users_reads_presence_sessions(db_session):
    from app.presence.store import DatabasePresenceStore

    store = DatabasePresenceStore()
    store.upsert_session(user_id="present-user", scope="mall", instance_id="i1", display_name="P", state={})

    result = scheduler.sweep_active_users(db_session, limit=10)

    assert result["users"] == 1
    jobs = _tick_jobs(db_session)
    assert jobs
    assert {job["payload"]["user_id"] for job in jobs} == {"present-user"}


def test_season_boundary_snapshot_stores_restorable_weather(db_session):
    payload = scheduler.day_summary("alice", 7)
    assert isinstance(payload["weather"], list)
    scheduler.handle_world_day_tick(db_session, payload)
    _drain(db_session)
    snap = db_session.query(database.WorldSnapshots).filter_by(user_id="alice", state_key="environment").one()
    assert isinstance(snap.state_data["weather"], str)
    assert snap.state_data["weather"] in payload["weather"]
    result = history.restore_world_state(db_session, "alice", "environment")
    assert result["restored"] is True
    db_session.expire_all()
    world = db_session.query(database.WorldStates).filter_by(user_id="alice").one()
    assert world.weather in payload["weather"]
