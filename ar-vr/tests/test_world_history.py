"""Durable world history: outbox writes, CAS versioning, snapshots, retention."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app import database
from app.world import history, objects
from app.world import simulation as world_simulation


def _user_row(db, user_id="hist-user"):
    row = db.query(database.WorldStates).filter_by(user_id=user_id).first()
    if row is None:
        row = database.WorldStates(user_id=user_id)
        db.add(row)
        db.commit()
    return row


def _run_job(db, job):
    handler = {"world_history_write": history.handle_world_history_write,
               "world_snapshot": history.handle_world_snapshot}[job["job_type"]]
    return handler(db, job["payload"])


def test_outbox_change_is_recorded_and_version_bumps(db_session):
    _user_row(db_session)
    job = history.enqueue_world_change(
        db_session, "hist-user", "weather",
        {"weather": "rain"}, {"weather": "clear"}, changed_by="test", reason="unit",
    )
    assert job["job_type"] == "world_history_write"

    result = _run_job(db_session, job)
    assert result["version"] == 1

    rows = db_session.query(database.WorldStateHistory).filter_by(user_id="hist-user").all()
    assert len(rows) == 1
    assert rows[0].change_type == "weather"
    assert rows[0].previous_state == {"weather": "clear"}
    assert rows[0].new_state == {"weather": "rain"}
    assert _user_row(db_session).world_state_version == 1


def test_identical_change_is_deduped_by_outbox_key(db_session):
    first = history.enqueue_world_change(db_session, "hist-user", "weather", {"weather": "rain"})
    second = history.enqueue_world_change(db_session, "hist-user", "weather", {"weather": "rain"})
    assert first["deduped"] is False
    assert second["deduped"] is True
    count = db_session.execute(
        database.JOBS_TABLE.select().where(database.JOBS_TABLE.c.job_type == history.HISTORY_JOB)
    ).mappings().all()
    assert len(count) == 1


def test_version_cas_never_loses_a_change(db_session):
    _user_row(db_session)
    for _ in range(3):
        job = history.enqueue_world_change(db_session, "hist-user", "object", {"n": _})
        _run_job(db_session, job)
    assert _user_row(db_session).world_state_version == 3
    assert db_session.query(database.WorldStateHistory).count() == 3


def test_snapshot_is_checksummed_deduped_and_pruned(db_session, monkeypatch):
    monkeypatch.setattr(history, "MAX_SNAPSHOTS_PER_KEY", 2)

    same = history.enqueue_snapshot(db_session, "snap-user", "economy", {"credits": 10})
    first = _run_job(db_session, same)
    assert first["pruned"] == 0

    again = history.enqueue_snapshot(db_session, "snap-user", "economy", {"credits": 10})
    assert again["deduped"] is True

    for credits in (20, 30):
        job = history.enqueue_snapshot(db_session, "snap-user", "economy", {"credits": credits})
        _run_job(db_session, job)

    rows = (
        db_session.query(database.WorldSnapshots)
        .filter_by(user_id="snap-user", state_key="economy")
        .order_by(database.WorldSnapshots.id.asc())
        .all()
    )
    assert len(rows) == 2  # oldest pruned, newest kept
    assert rows[-1].state_data == {"credits": 30}
    assert len(rows[-1].checksum) == 64


def test_reconcile_prunes_expired_history_and_closes_unresolved_versions(db_session):
    old = database.WorldStateHistory(
        user_id="u", change_type="weather", new_state={},
        changed_at=datetime.now(timezone.utc) - timedelta(days=90),
    )
    fresh = database.WorldStateHistory(
        user_id="u", change_type="weather", new_state={},
        changed_at=datetime.now(timezone.utc),
    )
    unresolved = database.WorldStateVersions(
        user_id="u", version=1, state_key="weather", state_hash="x" * 64,
    )
    db_session.add_all([old, fresh, unresolved])
    db_session.commit()

    result = history.reconcile_on_startup(db_session, keep_days=30)
    assert result["history_removed"] == 1
    assert result["versions_closed"] == 1
    assert db_session.query(database.WorldStateHistory).count() == 1
    assert db_session.query(database.WorldStateVersions).one().resolved_at is not None


def test_offline_summary_reports_recent_changes(db_session):
    _user_row(db_session)
    job = history.enqueue_world_change(db_session, "hist-user", "season", {"season": "winter"})
    _run_job(db_session, job)
    summary = history.offline_summary(db_session, "hist-user")
    assert summary["count"] == 1
    assert summary["highlights"][0]["change_type"] == "season"


def test_simulation_segment_change_enqueues_history(db_session):
    row = _user_row(db_session, "sim-hist")
    now = datetime.now(timezone.utc)
    row.game_clock_anchor_at = now - timedelta(hours=1)
    row.sim_last_at = now - timedelta(minutes=10)
    row.weather = "clear"
    row.season = "spring"
    db_session.commit()

    world_simulation.WorldSimulation(db_session, "sim-hist")

    jobs = db_session.execute(
        database.JOBS_TABLE.select().where(database.JOBS_TABLE.c.job_type == history.HISTORY_JOB)
    ).mappings().all()
    assert jobs, "a new weather segment must record a world change"
    results = [_run_job(db_session, dict(job)) for job in jobs]
    assert any(r["change_type"] == "environment" for r in results)


def test_object_interaction_enqueues_history(db_session):
    objects.interact(db_session, "obj-user", "home:kitchen:door", "door", "open")
    jobs = db_session.execute(
        database.JOBS_TABLE.select().where(database.JOBS_TABLE.c.job_type == history.HISTORY_JOB)
    ).mappings().all()
    assert jobs
    payloads = [dict(job)["payload"] for job in jobs]
    assert any(p["change_type"] == "object" for p in payloads)

def test_object_interaction_and_history_outbox_commit_together(db_session, monkeypatch):
    import pytest

    opened = objects.interact(db_session, "alice", "home:kitchen:door", "door", "open")

    def outbox_unavailable(*args, **kwargs):
        raise RuntimeError("outbox unavailable")

    monkeypatch.setattr(history, "enqueue_world_change", outbox_unavailable)
    with pytest.raises(RuntimeError):
        objects.interact(db_session, "alice", "home:kitchen:door", "door", "close")
    db_session.rollback()

    after = objects.inspect(db_session, "alice", "home:kitchen:door", "door", "home")
    assert after["state"] == opened["state"], "a failed outbox write must roll back the interaction"
    assert after["version"] == opened["version"]


def test_history_handler_retry_after_commit_is_idempotent(db_session):
    _user_row(db_session, "retry-user")
    job = history.enqueue_world_change(
        db_session, "retry-user", "object", {"object_key": "door", "state": {"open": True}},
    )
    db_session.commit()
    first = history.handle_world_history_write(db_session, job["payload"])
    second = history.handle_world_history_write(db_session, job["payload"])
    assert first["version"] == 1
    assert second.get("deduped") is True
    assert db_session.query(database.WorldStateHistory).filter_by(user_id="retry-user").count() == 1
    assert _user_row(db_session, "retry-user").world_state_version == 1


def test_history_handler_commits_version_and_record_together(db_session, monkeypatch):
    _user_row(db_session, "atomic-user")
    job = history.enqueue_world_change(db_session, "atomic-user", "weather", {"weather": "snow"})
    db_session.commit()

    original_commit = db_session.commit
    calls = []

    def failing_commit():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("crash before commit")
        return original_commit()

    monkeypatch.setattr(db_session, "commit", failing_commit)
    try:
        history.handle_world_history_write(db_session, job["payload"])
    except RuntimeError:
        pass
    db_session.rollback()

    assert db_session.query(database.WorldStateHistory).filter_by(user_id="atomic-user").count() == 0
    assert _user_row(db_session, "atomic-user").world_state_version == 0

    monkeypatch.setattr(db_session, "commit", original_commit)
    result = history.handle_world_history_write(db_session, job["payload"])
    assert result["version"] == 1
    assert db_session.query(database.WorldStateHistory).filter_by(user_id="atomic-user").count() == 1
