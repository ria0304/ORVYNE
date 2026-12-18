"""Hardening tests for Luna confirmations and proactive delivery.

Concurrency tests use several independent SQLAlchemy sessions/engines against
one SQLite file, which models multiple workers sharing a database. Each
thread owns its session. The same SQL (single conditional UPDATE / unique
INSERT) is what runs on PostgreSQL in docker-compose.
"""

from __future__ import annotations

import asyncio
import re
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy
from app import database, luna_memory
from app import luna_proactive as lp
from app.luna_proactive import (
    COOLDOWN_SECONDS,
    ProactiveEngine,
    Suggestion,
    get_proactive_config,
    set_proactive_config,
)
from app.luna_tools import (
    CONFIRMATION_TTL_SECONDS,
    _hash_token,
    consume_confirmation,
    execute_tool,
)
from sqlalchemy.orm import sessionmaker


def _make_engine(path):
    return sqlalchemy.create_engine(
        f"sqlite:///{path}", future=True,
        connect_args={"check_same_thread": False, "timeout": 30},
    )


@pytest.fixture
def shared_db(tmp_path, monkeypatch):
    """A file-backed database plus a factory for independent 'worker' sessions."""
    path = tmp_path / "hardening.db"
    engine = _make_engine(path)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True), raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()

    workers = []

    def new_worker_session():
        # Separate engine == separate connection pool, like a separate process.
        eng = _make_engine(path)
        workers.append(eng)
        return sessionmaker(autocommit=False, autoflush=False, bind=eng, future=True)()

    yield new_worker_session, path
    for eng in workers:
        eng.dispose()
    engine.dispose()


def _stage(session, user="u1"):
    res = asyncio.run(execute_tool("set_memory", user, session, {
        "content": "likes linen", "category": "long_term", "approved": False,
    }))
    assert res.confirmation_required and res.confirmation_token
    return res.confirmation_token


def _run_parallel(n, fn):
    barrier = threading.Barrier(n)
    results, errors = [None] * n, []

    def runner(i):
        try:
            barrier.wait(timeout=10)
            results[i] = fn(i)
        except Exception as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    threads = [threading.Thread(target=runner, args=(i,)) for i in range(n)]
    [t.start() for t in threads]
    [t.join(timeout=60) for t in threads]
    assert not errors, errors
    return results


# ── 1. Token security ──────────────────────────────────────────────────

def test_token_is_urlsafe_high_entropy_and_unique(shared_db):
    new_session, _ = shared_db
    s = new_session()
    tokens = {_stage(s) for _ in range(25)}
    assert len(tokens) == 25
    for t in tokens:
        assert t.startswith("cfm_")
        body = t[len("cfm_"):]
        assert re.fullmatch(r"[A-Za-z0-9_-]{43}", body)  # 32 random bytes, base64url


def test_only_hash_is_stored_and_ids_do_not_leak_token(shared_db):
    new_session, _ = shared_db
    s = new_session()
    token = _stage(s)
    row = s.query(database.LunaConfirmation).one()
    assert row.token_hash == _hash_token(token)
    assert token not in (row.confirmation_id, row.token_hash, row.prompt)
    assert token not in str(row.payload)
    assert row.confirmation_id != token


# ── 2. Atomic consumption ──────────────────────────────────────────────

def test_concurrent_consumption_only_one_wins(shared_db):
    new_session, _ = shared_db
    setup = new_session()
    token = _stage(setup)

    def attempt(_):
        s = new_session()
        try:
            return consume_confirmation(s, token, "u1", "set_memory")
        finally:
            s.close()

    results = _run_parallel(12, attempt)
    winners = [r for r in results if r is not None]
    assert len(winners) == 1
    assert winners[0]["content"] == "likes linen"


def test_concurrent_execute_tool_creates_one_memory(shared_db):
    new_session, _ = shared_db
    setup = new_session()
    token = _stage(setup)

    def attempt(_):
        s = new_session()
        try:
            return asyncio.run(execute_tool("set_memory", "u1", s, {}, confirm_token=token)).ok
        finally:
            s.close()

    outcomes = _run_parallel(8, attempt)
    assert outcomes.count(True) == 1
    check = new_session()
    assert luna_memory.list_memory(check, "u1").total == 1


def test_replay_rejected(shared_db):
    new_session, _ = shared_db
    s = new_session()
    token = _stage(s)
    assert consume_confirmation(s, token, "u1", "set_memory") is not None
    assert consume_confirmation(s, token, "u1", "set_memory") is None


def test_expired_token_rejected_and_not_consumed(shared_db):
    new_session, _ = shared_db
    s = new_session()
    token = _stage(s)
    row = s.query(database.LunaConfirmation).one()
    row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    s.commit()
    assert consume_confirmation(s, token, "u1", "set_memory") is None
    res = asyncio.run(execute_tool("set_memory", "u1", s, {}, confirm_token=token))
    assert res.ok is False and "Invalid or expired" in res.error
    assert luna_memory.list_memory(s, "u1").total == 0


def test_ttl_is_applied(shared_db):
    new_session, _ = shared_db
    s = new_session()
    _stage(s)
    row = s.query(database.LunaConfirmation).one()
    expires = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
    delta = (expires - datetime.now(timezone.utc)).total_seconds()
    assert CONFIRMATION_TTL_SECONDS - 30 < delta <= CONFIRMATION_TTL_SECONDS


def test_wrong_user_and_wrong_tool_do_not_consume(shared_db):
    new_session, _ = shared_db
    s = new_session()
    token = _stage(s, "owner")
    assert consume_confirmation(s, token, "intruder", "set_memory") is None
    assert consume_confirmation(s, token, "owner", "some_other_tool") is None
    res = asyncio.run(execute_tool("set_memory", "intruder", s, {}, confirm_token=token))
    assert res.ok is False
    assert luna_memory.list_memory(s, "intruder").total == 0
    # The failed attempts did not burn the token: the owner can still confirm.
    ok = asyncio.run(execute_tool("set_memory", "owner", s, {}, confirm_token=token))
    assert ok.ok is True
    assert luna_memory.list_memory(s, "owner").total == 1


def test_garbage_tokens_rejected(shared_db):
    new_session, _ = shared_db
    s = new_session()
    for bad in ("", "cfm_", "nope", "cfm_" + "A" * 43, None):
        assert consume_confirmation(s, bad, "u1", "set_memory") is None


# ── 3. Proactive configuration consistency across workers ──────────────

def test_config_update_visible_to_other_worker_immediately(shared_db):
    new_session, _ = shared_db
    worker_a, worker_b = new_session(), new_session()
    assert get_proactive_config(worker_b, "u1").quiet_mode is False  # B reads (and would have cached)
    set_proactive_config(worker_a, "u1", quiet_mode=True, categories={"saved_outfit": False})
    seen = get_proactive_config(worker_b, "u1")
    assert seen.quiet_mode is True
    assert seen.per_category["saved_outfit"] is False
    set_proactive_config(worker_a, "u1", quiet_mode=False)
    assert get_proactive_config(worker_b, "u1").quiet_mode is False


def test_config_defaults_and_per_user_isolation(shared_db):
    new_session, _ = shared_db
    s = new_session()
    default = get_proactive_config(s, "fresh")
    assert default.enabled is True and default.quiet_mode is False
    assert set(default.per_category) == set(lp.SUGGESTION_CATEGORIES)
    assert all(default.per_category.values())
    set_proactive_config(s, "a", enabled=False, categories={"completed_craft": False})
    other = get_proactive_config(new_session(), "b")
    assert other.enabled is True and other.per_category["completed_craft"] is True
    a = get_proactive_config(s, "a")
    assert a.enabled is False and a.per_category["unfinished_design"] is True  # unspecified categories keep defaults


def test_no_process_local_config_cache():
    assert not hasattr(lp, "_CONFIG_CACHE")


def test_concurrent_first_config_writes_do_not_fail(shared_db):
    new_session, _ = shared_db

    def attempt(i):
        s = new_session()
        try:
            set_proactive_config(s, "racer", quiet_mode=bool(i % 2))
            return True
        finally:
            s.close()

    assert all(_run_parallel(6, attempt))
    assert new_session().query(database.LunaProactiveConfig).filter_by(user_id="racer").count() == 1


# ── 4. Proactive delivery concurrency ──────────────────────────────────

def _suggestion(category="completed_craft"):
    return Suggestion(category=category, title="t", body="b", relevance=0.8)


def test_concurrent_delivery_is_single(shared_db):
    new_session, _ = shared_db
    new_session().close()

    def attempt(_):
        s = new_session()
        try:
            return ProactiveEngine("u1", s).deliver(_suggestion())
        finally:
            s.close()

    results = _run_parallel(12, attempt)
    assert results.count("completed_craft") == 1
    check = new_session()
    assert check.query(database.LunaProactiveSuggestion).filter_by(user_id="u1").count() == 1


def test_concurrent_delivery_after_cooldown_expiry_is_single(shared_db):
    new_session, _ = shared_db
    s = new_session()
    assert ProactiveEngine("u1", s).deliver(_suggestion()) is not None
    state = s.query(database.LunaProactiveState).one()
    state.last_delivered_epoch = time.time() - COOLDOWN_SECONDS["completed_craft"] - 5
    s.commit()

    def attempt(_):
        w = new_session()
        try:
            return ProactiveEngine("u1", w).deliver(_suggestion())
        finally:
            w.close()

    assert _run_parallel(10, attempt).count("completed_craft") == 1
    assert new_session().query(database.LunaProactiveSuggestion).filter_by(user_id="u1").count() == 2


def test_cooldown_and_dismissal_semantics_preserved(shared_db):
    new_session, _ = shared_db
    s = new_session()
    eng = ProactiveEngine("u1", s)
    assert eng.deliver(_suggestion()) == "completed_craft"
    assert eng.deliver(_suggestion()) is None            # inside cooldown
    assert eng.deliver(_suggestion("saved_outfit")) == "saved_outfit"  # categories independent
    assert ProactiveEngine("u2", s).deliver(_suggestion()) == "completed_craft"  # users independent

    eng.dismiss("saved_outfit")
    state = s.query(database.LunaProactiveState).filter_by(user_id="u1", category="saved_outfit").one()
    state.last_delivered_epoch = 0  # even with cooldown elapsed, dismissal holds
    s.commit()
    assert eng.deliver(_suggestion("saved_outfit")) is None
    eng.dismiss("saved_outfit")  # idempotent


def test_dismiss_before_any_delivery_blocks_delivery(shared_db):
    new_session, _ = shared_db
    s = new_session()
    eng = ProactiveEngine("u1", s)
    eng.dismiss("venue_entry")
    assert eng.deliver(_suggestion("venue_entry")) is None


def test_config_disabled_category_not_delivered(shared_db):
    new_session, _ = shared_db
    s = new_session()
    set_proactive_config(s, "u1", categories={"completed_craft": False})
    assert ProactiveEngine("u1", s).deliver(_suggestion()) is None


# ── Restart persistence ────────────────────────────────────────────────

def test_state_survives_restart(shared_db, monkeypatch):
    new_session, path = shared_db
    s = new_session()
    token = _stage(s)
    assert ProactiveEngine("u1", s).deliver(_suggestion("saved_outfit")) is not None
    set_proactive_config(s, "u1", quiet_mode=True)
    s.close()

    # "Restart": brand-new engine, schema init and session on the same file.
    fresh = _make_engine(path)
    monkeypatch.setattr(database, "engine", fresh, raising=True)
    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    s2 = sessionmaker(bind=fresh, future=True)()
    try:
        assert get_proactive_config(s2, "u1").quiet_mode is True
        set_proactive_config(s2, "u1", quiet_mode=False)
        assert ProactiveEngine("u1", s2).deliver(_suggestion("saved_outfit")) is None  # cooldown persisted
        assert consume_confirmation(s2, token, "u1", "set_memory") is not None          # token persisted
        assert consume_confirmation(s2, token, "u1", "set_memory") is None
    finally:
        s2.close()
        fresh.dispose()


# ── Migration from an existing database ────────────────────────────────

def test_migration_from_pre_state_table_database(tmp_path, monkeypatch):
    """A database from before luna_proactive_state keeps cooldowns/dismissals."""
    path = tmp_path / "legacy.db"
    engine = _make_engine(path)
    monkeypatch.setattr(database, "engine", engine, raising=True)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine, future=True), raising=True)
    database.Base.metadata.create_all(bind=engine)

    now = time.time()
    with engine.begin() as c:
        c.execute(sqlalchemy.text("DROP TABLE luna_proactive_state"))
        ins = sqlalchemy.text(
            "INSERT INTO luna_proactive_suggestions "
            "(suggestion_id,user_id,category,title,body,delivered_epoch,dismissed_at,enabled) "
            "VALUES (:sid,:u,:c,'t','b',:e,:d,1)"
        )
        c.execute(ins, {"sid": "old1", "u": "legacy", "c": "completed_craft", "e": now - 60, "d": None})
        c.execute(ins, {"sid": "old2", "u": "legacy", "c": "completed_craft", "e": now - 30, "d": None})
        c.execute(ins, {"sid": "old3", "u": "legacy", "c": "venue_entry", "e": now - 5000, "d": "2024-01-01 00:00:00"})
    # A pre-existing, still-valid confirmation (hash only, as before).
    legacy_token = "cfm_" + "a" * 16
    with engine.begin() as c:
        c.execute(sqlalchemy.text(
            "INSERT INTO luna_confirmations (confirmation_id,user_id,tool,token_hash,payload,prompt,expires_at) "
            "VALUES (:cid,'legacy','set_memory',:h,:p,'p',:x)"
        ), {"cid": legacy_token, "h": _hash_token(legacy_token), "p": '{"content": "old fact"}',
            "x": (datetime.now(timezone.utc) + timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S.%f")})

    monkeypatch.setattr(database, "_schema_ready", False, raising=True)
    database.init_db()
    database.init_db()  # idempotent

    s = sessionmaker(bind=engine, future=True)()
    try:
        states = {r.category: r for r in s.query(database.LunaProactiveState).filter_by(user_id="legacy")}
        assert states["completed_craft"].last_delivered_epoch == pytest.approx(now - 30, abs=1)
        assert states["venue_entry"].dismissed_at is not None
        eng = ProactiveEngine("legacy", s)
        assert eng.deliver(_suggestion("completed_craft")) is None   # cooldown carried over
        assert eng.deliver(_suggestion("venue_entry")) is None       # dismissal carried over
        assert consume_confirmation(s, legacy_token, "legacy", "set_memory") == {"content": "old fact"}
        assert s.query(database.LunaProactiveState).filter_by(user_id="legacy").count() == 2
    finally:
        s.close()
        engine.dispose()
