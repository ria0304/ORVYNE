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


def test_snapshot_plus_history_replays_environment_state(db_session):
    now = datetime.now(timezone.utc)
    base = {"weather": "clear", "season": "spring", "time_of_day": 0.1}
    db_session.add(
        database.WorldSnapshots(
            user_id="replay-user",
            snapshot_type="periodic",
            state_key="environment",
            state_data=base,
            generated_at=now - timedelta(minutes=5),
            checksum=history._digest(base),
        )
    )
    db_session.add_all(
        [
            database.WorldStateHistory(
                user_id="replay-user",
                change_type="day_tick",
                new_state={"season": "summer", "weather": ["rain", "clear"]},
                changed_at=now - timedelta(minutes=4),
            ),
            database.WorldStateHistory(
                user_id="replay-user",
                change_type="environment",
                new_state={"weather": "rain", "season": "summer", "time_of_day": 0.4},
                changed_at=now - timedelta(minutes=3),
            ),
            database.WorldStateHistory(
                user_id="replay-user",
                change_type="environment",
                new_state={"weather": "storm"},
                changed_at=now - timedelta(minutes=1),
            ),
        ]
    )
    db_session.commit()

    replay = history.replay_snapshot_state(db_session, "replay-user", "environment")
    assert replay["snapshot_found"] is True
    assert replay["replayed_changes"] == 2
    assert replay["reconstructed_state"]["weather"] == "storm"
    assert replay["reconstructed_state"]["season"] == "summer"
    assert replay["reconstructed_state"]["time_of_day"] == 0.4


def test_recovery_falls_back_to_older_valid_snapshot(db_session):
    now = datetime.now(timezone.utc)
    valid = {"weather": "cloudy", "season": "autumn"}
    db_session.add_all(
        [
            database.WorldSnapshots(
                user_id="corrupt-user",
                snapshot_type="periodic",
                state_key="environment",
                state_data=valid,
                generated_at=now - timedelta(minutes=10),
                checksum=history._digest(valid),
            ),
            database.WorldSnapshots(
                user_id="corrupt-user",
                snapshot_type="periodic",
                state_key="environment",
                state_data={"weather": "clear"},
                generated_at=now - timedelta(minutes=1),
                checksum="0" * 64,
            ),
        ]
    )
    db_session.commit()

    report = history.recovery_report(db_session, "corrupt-user", "environment")
    assert report["snapshot_found"] is True
    assert report["corrupt_snapshots"] == 1
    assert report["reconstructed_state"] == valid

    reconciled = history.reconcile_on_startup(db_session)
    assert reconciled["snapshots_corrupt"] == 1
    remaining = db_session.query(database.WorldSnapshots).filter_by(user_id="corrupt-user").all()
    assert len(remaining) == 1
    assert remaining[0].checksum == history._digest(valid)


def test_restore_world_state_replays_history_and_bumps_version(db_session):
    now = datetime.now(timezone.utc)
    row = _user_row(db_session, "restore-user")
    row.weather = "snow"
    row.world_state_version = 2
    base = {"weather": "rain", "season": "autumn", "time_of_day": 0.5}
    db_session.add(
        database.WorldSnapshots(
            user_id="restore-user",
            snapshot_type="periodic",
            state_key="environment",
            state_data=base,
            generated_at=now - timedelta(minutes=5),
            checksum=history._digest(base),
        )
    )
    db_session.add(
        database.WorldStateHistory(
            user_id="restore-user",
            change_type="environment",
            new_state={"weather": "clear"},
            changed_at=now - timedelta(minutes=1),
        )
    )
    db_session.commit()

    result = history.restore_world_state(db_session, "restore-user", "environment")
    assert result["restored"] is True
    assert result["version"] == 3
    assert result["restored_fields"] == ["season", "time_of_day", "weather"]
    db_session.expire_all()
    restored = db_session.query(database.WorldStates).filter_by(user_id="restore-user").one()
    assert restored.weather == "clear"
    assert restored.season == "autumn"
    assert restored.time_of_day == 0.5
    assert restored.world_state_version == 3
    assert result["matches_world_state"] is True
    version_row = (
        db_session.query(database.WorldStateVersions)
        .filter_by(user_id="restore-user", source_event="snapshot_restore")
        .one()
    )
    assert version_row.resolution == "restored"


def test_restore_without_snapshot_raises_lookup_error(db_session):
    import pytest

    with pytest.raises(LookupError):
        history.restore_world_state(db_session, "no-snapshot-user", "environment")


def test_snapshot_plus_history_replays_event_state(db_session):
    now = datetime.now(timezone.utc)
    base = {"event": {"id": "spring-fair", "type": "festival", "active": True}}
    db_session.add(
        database.WorldSnapshots(
            user_id="event-replay-user",
            snapshot_type="periodic",
            state_key="environment",
            state_data=base,
            generated_at=now - timedelta(minutes=5),
            checksum=history._digest(base),
        )
    )
    db_session.add(
        database.WorldStateHistory(
            user_id="event-replay-user",
            change_type="event",
            new_state={"event": {"id": "spring-fair", "type": "festival", "active": False}},
            changed_at=now - timedelta(minutes=1),
        )
    )
    db_session.commit()

    replay = history.replay_snapshot_state(db_session, "event-replay-user", "environment")
    assert replay["replayed_changes"] == 1
    assert replay["reconstructed_state"]["event"]["active"] is False


def test_restore_world_state_restores_active_event(db_session):
    now = datetime.now(timezone.utc)
    row = _user_row(db_session, "event-restore-user")
    row.active_event = {"id": "old-event", "active": True}
    row.world_state_version = 1
    base = {"event": {"id": "spring-fair", "type": "festival", "active": True}}
    db_session.add(
        database.WorldSnapshots(
            user_id="event-restore-user",
            snapshot_type="periodic",
            state_key="environment",
            state_data=base,
            generated_at=now - timedelta(minutes=5),
            checksum=history._digest(base),
        )
    )
    db_session.add(
        database.WorldStateHistory(
            user_id="event-restore-user",
            change_type="event",
            new_state={"event": {"id": "spring-fair", "type": "festival", "active": False}},
            changed_at=now - timedelta(minutes=1),
        )
    )
    db_session.commit()

    result = history.restore_world_state(db_session, "event-restore-user", "environment")
    assert result["restored"] is True
    assert "active_event" in result["restored_fields"]
    assert result["matches_world_state"] is True
    db_session.expire_all()
    restored = db_session.query(database.WorldStates).filter_by(user_id="event-restore-user").one()
    assert restored.active_event["active"] is False


def test_concurrent_world_history_writes_converge_without_lost_versions(db_session, monkeypatch):
    """Concurrent history writes (including initial WorldStates creation) must
    all survive via CAS retries without losing a version or crashing on flush."""
    import threading
    import uuid

    from sqlalchemy.orm import sessionmaker

    factory = sessionmaker(autocommit=False, autoflush=False, bind=db_session.get_bind(), future=True)
    user_id = f"concurrent-hist-{uuid.uuid4().hex[:8]}"
    errors: list[Exception] = []
    results: list[dict] = []
    lock = threading.Lock()
    barrier = threading.Barrier(4)

    def worker(idx: int) -> None:
        session = factory()
        try:
            barrier.wait(timeout=5)
            res = history.handle_world_history_write(
                session,
                {
                    "user_id": user_id,
                    "change_type": "environment",
                    "new_state": {"weather": f"w-{idx}", "wind": float(idx)},
                    "changed_by": f"worker-{idx}",
                    "dedupe_key": f"history:{user_id}:env:{idx}",
                },
            )
            with lock:
                results.append(res)
        except Exception as exc:
            with lock:
                errors.append(exc)
        finally:
            session.close()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15)

    assert not errors, f"concurrent history writes raised: {errors}"
    assert len(results) == 4
    db_session.expire_all()
    world = db_session.query(database.WorldStates).filter_by(user_id=user_id).one()
    assert int(world.world_state_version or 0) == 4
    versions = db_session.query(database.WorldStateVersions).filter_by(user_id=user_id).count()
    assert versions == 4


def test_restore_world_state_recomputes_replay_on_cas_conflict(db_session, monkeypatch):
    """If another writer commits a new history event while restore_world_state is
    in flight, the CAS conflict retry must recompute replay and preserve it."""
    now = datetime.now(timezone.utc)
    user_id = "restore-cas-user"
    db_session.add(database.WorldStates(user_id=user_id, weather="stale", season="spring", world_state_version=1))
    base = {"weather": "sunny", "season": "spring"}
    db_session.add(
        database.WorldSnapshots(
            user_id=user_id,
            snapshot_type="periodic",
            state_key="environment",
            state_data=base,
            generated_at=now - timedelta(minutes=5),
            checksum=history._digest(base),
        )
    )
    db_session.commit()

    from sqlalchemy.orm import sessionmaker

    factory = sessionmaker(autocommit=False, autoflush=False, bind=db_session.get_bind(), future=True)
    real_ensure = history._ensure_world_state
    calls = {"n": 0}

    def racing_ensure(db, uid):
        row = real_ensure(db, uid)
        calls["n"] += 1
        if calls["n"] == 1:
            # Force a CAS conflict in a separate session after `row` (v1) is
            # loaded, and record a newer history change that must be replayed.
            other = factory()
            try:
                other.query(database.WorldStates).filter_by(user_id=uid).update(
                    {"world_state_version": 2, "weather": "stormy"}
                )
                other.add(
                    database.WorldStateHistory(
                        user_id=uid,
                        change_type="environment",
                        new_state={"weather": "stormy"},
                        changed_at=now + timedelta(seconds=1),
                        dedupe_key=f"race-{uid}",
                    )
                )
                other.commit()
            finally:
                other.close()
        return row

    monkeypatch.setattr(history, "_ensure_world_state", racing_ensure)
    result = history.restore_world_state(db_session, user_id, "environment")
    assert result["restored"] is True
    assert result["version"] == 3
    db_session.expire_all()
    restored = db_session.query(database.WorldStates).filter_by(user_id=user_id).one()
    assert restored.weather == "stormy"


def test_maintenance_handler_runs_the_retention_pass(db_session):
    db_session.add(database.WorldStateHistory(
        user_id="maint-user", change_type="weather", new_state={},
        changed_at=datetime.now(timezone.utc) - timedelta(days=90),
    ))
    db_session.add(database.WorldStateHistory(
        user_id="maint-user", change_type="weather", new_state={},
        changed_at=datetime.now(timezone.utc),
    ))
    db_session.commit()

    outcome = history.handle_world_history_maintenance(db_session, {"keep_days": 30})
    assert outcome["history_removed"] == 1
    assert outcome["retention_days"] == 30
    assert db_session.query(database.WorldStateHistory).filter_by(user_id="maint-user").count() == 1


def test_multi_week_world_evolution_replays_and_restores(db_session):
    from app.game.clock import DAY_SECONDS

    user_id = "long-run-user"
    anchor = datetime.now(timezone.utc)
    row = _user_row(db_session, user_id)
    row.game_clock_anchor_at = anchor
    row.sim_last_at = anchor
    db_session.commit()

    state = None
    for day in range(1, 15):
        sim = world_simulation.WorldSimulation(
            db_session, user_id, now=anchor + timedelta(seconds=DAY_SECONDS * day),
        )
        state = sim.advance_time()
    assert state is not None
    assert state["day_index"] >= 14

    jobs = db_session.execute(
        database.JOBS_TABLE.select()
        .where(database.JOBS_TABLE.c.job_type == history.HISTORY_JOB)
        .order_by(database.JOBS_TABLE.c.id.asc())
    ).mappings().all()
    assert len(jobs) >= 14
    for job in jobs:
        _run_job(db_session, dict(job))

    world = _user_row(db_session, user_id)
    saved = {
        "weather": world.weather, "season": world.season,
        "time_of_day": world.time_of_day,
    }
    snapshot = history.enqueue_snapshot(db_session, user_id, "environment", saved)
    _run_job(db_session, snapshot)

    world.weather = "storm"
    world.season = "winter"
    world.time_of_day = 0.99
    db_session.commit()
    before = history.recovery_report(db_session, user_id, "environment")
    assert before["snapshot_found"] is True
    assert before["matches_world_state"] is False

    restored = history.restore_world_state(db_session, user_id, "environment")
    assert restored["restored"] is True
    assert restored["current_state"]["weather"] == saved["weather"]
    assert restored["current_state"]["season"] == saved["season"]
    assert restored["current_state"]["time_of_day"] == saved["time_of_day"]
    after = history.recovery_report(db_session, user_id, "environment")
    assert after["matches_world_state"] is True


def test_cross_gateway_recovery_drill_recovers_consistent_state(db_session):
    now = datetime.now(timezone.utc)
    row = _user_row(db_session, "xgw-user")
    saved = {"weather": "rain", "season": "autumn", "time_of_day": 0.5}
    row.weather = saved["weather"]
    row.season = saved["season"]
    row.time_of_day = saved["time_of_day"]
    db_session.add(
        database.WorldSnapshots(
            user_id="xgw-user",
            snapshot_type="periodic",
            state_key="environment",
            state_data=saved,
            generated_at=now - timedelta(minutes=5),
            checksum=history._digest(saved),
        )
    )
    db_session.add(
        database.WorldStateHistory(
            user_id="xgw-user",
            change_type="environment",
            new_state={"weather": "rain"},
            changed_at=now - timedelta(minutes=2),
        )
    )
    db_session.commit()

    from app.world.framework import coordinator

    result = coordinator.recover_cross_gateway_world_history(
        db_session, "gateway-a", "gateway-b", user_id="xgw-user"
    )
    assert result["consistent"] is True
    assert result["source_gateway"] == "gateway-a"
    assert result["target_gateway"] == "gateway-b"
    assert result["verified_snapshots"] == 1
    assert result["verified_steps"] == 1
    assert result["corrupt_snapshots"] == 0
    assert result["reconstructed_state"] == saved


def test_cross_gateway_recovery_drill_skips_corrupt_snapshots(db_session):
    now = datetime.now(timezone.utc)
    row = _user_row(db_session, "xgw-corrupt")
    valid = {"weather": "cloudy", "season": "spring"}
    row.weather = valid["weather"]
    row.season = valid["season"]
    db_session.add_all(
        [
            database.WorldSnapshots(
                user_id="xgw-corrupt",
                snapshot_type="periodic",
                state_key="environment",
                state_data=valid,
                generated_at=now - timedelta(minutes=10),
                checksum=history._digest(valid),
            ),
            database.WorldSnapshots(
                user_id="xgw-corrupt",
                snapshot_type="periodic",
                state_key="environment",
                state_data={"weather": "storm"},
                generated_at=now - timedelta(minutes=1),
                checksum="0" * 64,
            ),
        ]
    )
    db_session.commit()

    result = history.cross_gateway_recovery_drill(
        db_session, "xgw-corrupt", source_gateway="a", target_gateway="b"
    )
    assert result["consistent"] is True
    assert result["verified_snapshots"] == 1
    assert result["corrupt_snapshots"] == 1
    assert result["reconstructed_state"] == valid


def test_cross_gateway_recovery_drill_defaults_to_first_world_row(db_session):
    row = _user_row(db_session, "xgw-default")
    row.weather = "clear"
    db_session.commit()
    from app.world.framework import coordinator

    result = coordinator.recover_cross_gateway_world_history(db_session)
    assert result["source_gateway"] == "gateway-a"
    assert result["target_gateway"] == "gateway-b"
    assert result["state_key"] == "environment"
