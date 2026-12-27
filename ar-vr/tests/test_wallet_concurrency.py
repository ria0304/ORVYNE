"""Wallet writers must not overwrite credits committed by another session."""
from __future__ import annotations

import pytest
from app import database, mall
from app.game import engine as game_engine
from app.game import events as game_events
from app.style import core as style_core
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

USER = "race-user"


@pytest.fixture
def sessions(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'race.db'}", future=True)
    factory = sessionmaker(autoflush=False, bind=engine, future=True)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", factory)
    monkeypatch.setattr(database, "_schema_ready", False)
    database.init_db()
    with factory() as db:
        mall.get_wallet(db, USER)
    stale, other = factory(), factory()
    yield stale, other, factory
    stale.close()
    other.close()
    engine.dispose()


def _load(db):
    return db.query(database.MallWallets).filter_by(user_id=USER).one()


def _spend_elsewhere(db, amount):
    mall.apply_credit_delta(db, USER, amount=-amount, kind="test", description="other session")


def _balance(factory):
    with factory() as db:
        return _load(db).credits


@pytest.mark.parametrize("grant", [
    lambda db: game_engine._grant_coins(db, USER, 50, "k-engine", "m1"),
    lambda db: game_events._grant_coins(db, USER, 50, "k-events", "reward"),
    lambda db: style_core._grant_coins_once(db, USER, 50, "k-style", "reward"),
], ids=["mission", "event", "style"])
def test_reward_does_not_undo_a_concurrent_spend(sessions, grant):
    stale, other, factory = sessions
    cached = _load(stale)  # held in the identity map with 300 credits
    _spend_elsewhere(other, 200)

    grant(stale)
    stale.commit()

    assert cached is not None
    assert _balance(factory) == 150  # 300 - 200 + 50


def test_thrift_spend_cannot_use_already_spent_credits(sessions):
    stale, other, factory = sessions
    cached = _load(stale)
    _spend_elsewhere(other, 250)

    with pytest.raises(HTTPException) as error:
        style_core._spend_coins(stale, USER, 100, "k-thrift", "thrift")
    stale.rollback()

    assert cached is not None
    assert error.value.status_code == 402
    assert _balance(factory) == 50


def test_locked_wallet_reads_the_committed_balance(sessions):
    stale, other, factory = sessions
    cached = _load(stale)
    _spend_elsewhere(other, 200)

    assert mall._locked_wallet(stale, USER).credits == 100
    assert cached.credits == 100
