"""Recurring player business costs: daily boutique rent, staff payroll and studio wages."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app import database, mall
from app.fashion import industry
from app.fashion.industry import upkeep
from app.world import tick_loop as world_tick_loop
from fashion_support import make_account, seed_wallet


def _credits(db, user_id: str) -> int:
    return int(mall.get_wallet(db, user_id)["credits"])


def test_daily_upkeep_charges_boutique_rent_and_staff_once(db_session):
    db = db_session
    make_account(db, "owner")
    seed_wallet(db, "owner", 1000)
    boutique = industry.open_boutique(db, "owner", name="Aster House", destination_id="luxury-shopping-avenue")
    boutique_id = boutique["boutique_id"]
    industry.hire_boutique_staff(db, "owner", boutique_id, name="Tailor", salary=30)
    industry.hire_boutique_staff(db, "owner", boutique_id, name="Aide", salary=20)
    before = _credits(db, "owner")

    first = industry.run_business_upkeep(db, 3)
    assert first["rent_paid"] == 1
    assert first["payroll_paid"] == 2
    assert _credits(db, "owner") == before - 50 - 30 - 20

    # A retried or re-run job for the same game day never charges twice.
    replay = industry.run_business_upkeep(db, 3)
    assert replay["rent_paid"] == 0
    assert replay["rent_replayed"] == 1
    assert replay["payroll_paid"] == 0
    assert replay["payroll_replayed"] == 2
    assert _credits(db, "owner") == before - 100

    # The next game day is charged again.
    next_day = industry.run_business_upkeep(db, 4)
    assert next_day["rent_paid"] == 1
    assert next_day["payroll_paid"] == 2
    assert _credits(db, "owner") == before - 200

    transactions = db.query(database.MallTransactions).filter_by(user_id="owner", type="boutique_rent").all()
    assert len(transactions) == 2
    payroll = db.query(database.MallTransactions).filter_by(user_id="owner", type="staff_payroll").all()
    assert len(payroll) == 4

    report = industry.boutique_report(db, boutique_id)
    assert report["payroll_daily"] == 50
    assert report["profit_estimate"] == -50 - 50


def test_upkeep_shortfall_never_goes_negative_and_is_recorded_once(db_session):
    db = db_session
    make_account(db, "broke")
    mall.get_wallet(db, "broke")
    mall.apply_credit_delta(
        db, "broke", amount=-270, kind="test_drain", description="drain",
        idempotency_key="drain:broke",
    )
    assert _credits(db, "broke") == 30
    boutique = industry.open_boutique(db, "broke", name="Tight Margins")
    boutique_id = boutique["boutique_id"]
    industry.hire_boutique_staff(db, "broke", boutique_id, name="Aide", salary=10)

    outcome = industry.run_business_upkeep(db, 1)
    assert outcome["rent_shortfall"] == 1
    assert outcome["payroll_paid"] == 1
    # Rent (50) was unaffordable and skipped; the affordable 10 salary was paid.
    assert _credits(db, "broke") == 20

    again = industry.run_business_upkeep(db, 1)
    assert _credits(db, "broke") == 20
    assert again["payroll_paid"] == 0
    assert again["payroll_replayed"] == 1
    shortfalls = db.query(database.EconomicEvent).filter_by(
        user_id="broke", event_type="upkeep_shortfall",
    ).all()
    assert len(shortfalls) == 1
    assert shortfalls[0].amount == -50


def test_studio_payroll_is_charged_and_closed_boutiques_are_skipped(db_session):
    db = db_session
    make_account(db, "maker")
    seed_wallet(db, "maker", 500)
    industry.hire_studio_employee(db, "maker", name="Pattern Cutter", salary=25)
    before = _credits(db, "maker")

    make_account(db, "closed_owner")
    seed_wallet(db, "closed_owner", 500)
    boutique = industry.open_boutique(db, "closed_owner", name="Shuttered")
    boutique_id = boutique["boutique_id"]
    industry.hire_boutique_staff(db, "closed_owner", boutique_id, name="Manager", salary=100)
    industry.close_boutique(db, "closed_owner", boutique_id)
    closed_before = _credits(db, "closed_owner")

    outcome = industry.run_business_upkeep(db, 7)
    assert outcome["boutiques_checked"] == 0
    assert outcome["rent_paid"] == 0
    assert outcome["payroll_paid"] == 1
    assert outcome["payroll_shortfall"] == 0
    assert _credits(db, "maker") == before - 25
    assert _credits(db, "closed_owner") == closed_before

    # Replay is idempotent for studio wages too.
    replay = industry.run_business_upkeep(db, 7)
    assert replay["payroll_paid"] == 0
    assert replay["payroll_replayed"] == 1
    assert _credits(db, "maker") == before - 25


def test_world_tick_loop_submits_one_upkeep_job_per_game_day(db_session):
    row = database.WorldStates(user_id="clock-owner")
    row.game_clock_anchor_at = datetime.now(timezone.utc) - timedelta(seconds=240 * 2 + 84)
    db_session.add(row)
    db_session.commit()

    loop = world_tick_loop.WorldTickLoop(interval=60)
    first = loop.submit_due(db_session)
    second = loop.submit_due(db_session)
    assert first["upkeep_job"]
    assert first["upkeep_job"] == second["upkeep_job"]

    jobs = db_session.execute(
        database.JOBS_TABLE.select().where(
            database.JOBS_TABLE.c.job_type == upkeep.FASHION_UPKEEP_JOB
        )
    ).mappings().all()
    assert len(jobs) == 1
    assert jobs[0]["idempotency_key"].startswith("fashion-upkeep:")

    # The handler itself is idempotent and runs on the payload's game day.
    result = upkeep.handle_fashion_business_upkeep(db_session, {"day": 2})
    assert result["day"] == 2
    assert "boutiques_checked" in result
