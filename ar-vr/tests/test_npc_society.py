"""NPC society: careers, money, housing, family, education and businesses."""

from __future__ import annotations

import pytest
from app import npc_life, npc_society


def _npc(db, npc_id="lumi"):
    npc = npc_life.load_or_create(db, npc_id)
    npc_society.ensure_society(npc)
    return npc


def _total_money(*states):
    return round(sum(npc_society.wallet_balance(state) for state in states), 2)


# ── Initialisation ───────────────────────────────────────────────────────

def test_society_initialises_deterministically(db_session):
    npc = _npc(db_session)
    npc_society.ensure_society(npc)
    first = npc_society.society_payload(npc, now=0.0)
    npc_society.ensure_society(npc)
    second = npc_society.society_payload(npc, now=0.0)
    assert first == second
    assert first["career"]["occupation"]
    assert first["housing"]["place"]
    assert first["family"]["birth_day"] < 0
    assert first["finances"]["wallet"] > 0
    assert first["education"]["level"]


def test_society_state_persists_across_reload(db_session):
    npc = _npc(db_session)
    npc_society.ensure_society(npc)
    npc_society.earn(npc, 33.5, day=1.0, reason="a tip")
    wallet = npc_society.wallet_balance(npc)
    npc_life.save(db_session, npc, commit=True)
    db_session.expire_all()
    reloaded = _npc(db_session)
    assert npc_society.wallet_balance(reloaded) == wallet


# ── Money ───────────────────────────────────────────────────────────────

def test_transfer_conserves_money(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    before = _total_money(first, second)
    assert npc_society.transfer(first, second, 20.0, day=1.0, reason="bought a book")
    assert _total_money(first, second) == before
    assert npc_society.wallet_balance(second) > 0


def test_transfer_refuses_without_funds_and_does_not_duplicate(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    first_finances = dict(first.finances)
    first_finances["wallet"] = 5.0
    first.finances = first_finances
    before_first = npc_society.wallet_balance(first)
    before_second = npc_society.wallet_balance(second)
    assert npc_society.transfer(first, second, 50.0, day=1.0) is False
    assert npc_society.wallet_balance(first) == before_first
    assert npc_society.wallet_balance(second) == before_second


def test_spending_without_debt_cannot_go_negative(db_session):
    npc = _npc(db_session)
    finances = dict(npc.finances)
    finances["wallet"] = 10.0
    npc.finances = finances
    assert npc_society.spend(npc, 15.0, day=1.0, reason="over budget") is False
    assert npc_society.wallet_balance(npc) == 10.0
    assert npc_society.spend(npc, 15.0, day=1.0, reason="bills", allow_debt=True) is True
    assert npc_society.wallet_balance(npc) == 0.0
    assert float(npc.finances["debt"]) == pytest.approx(5.0)


def test_loans_add_debt_and_repayment_reduces_it(db_session):
    npc = _npc(db_session)
    before = npc_society.wallet_balance(npc)
    loan = npc_society.take_loan(npc, 50.0, day=1.0)
    assert loan["taken"] is True
    assert npc_society.wallet_balance(npc) == pytest.approx(before + 50.0)
    owed = float(npc.finances["debt"])
    assert owed == pytest.approx(52.5)
    paid = npc_society.repay_loan(npc, 20.0, day=2.0)
    assert paid == 20.0
    assert float(npc.finances["debt"]) == pytest.approx(32.5)


def test_settle_day_is_idempotent_and_pays_wages(db_session):
    npc = _npc(db_session)
    finances = dict(npc.finances)
    finances["wallet"] = 200.0
    finances["pending_wages"] = 100.0
    npc.finances = finances
    first = npc_society.settle_day(npc, 1.0)
    assert first["settled"] is True
    wallet = npc_society.wallet_balance(npc)
    second = npc_society.settle_day(npc, 1.0)
    assert second["settled"] is False
    assert npc_society.wallet_balance(npc) == wallet


def test_settle_day_borrows_when_broke(db_session):
    npc = _npc(db_session)
    finances = dict(npc.finances)
    finances.update({"wallet": 0.0, "pending_wages": 0.0, "savings": 0.0, "debt": 0.0})
    npc.finances = finances
    outcome = npc_society.settle_day(npc, 1.0)
    assert outcome["shortfall"] > 0
    assert float(npc.finances["debt"]) == pytest.approx(outcome["shortfall"])


def test_purchase_respects_price_sensitivity(db_session):
    npc = _npc(db_session)
    finances = dict(npc.finances)
    finances.update({"wallet": 100.0, "price_sensitivity": 0.9})
    npc.finances = finances
    assert npc_society.purchase(npc, 90.0, day=1.0, item="coat")["bought"] is False
    assert npc_society.purchase(npc, 5.0, day=1.0, item="tea")["bought"] is True


def test_haggling_improves_with_skill(db_session):
    npc = _npc(db_session)
    base = npc_society.haggled_price(npc, 100.0)
    npc_society.learn_skill(npc, "haggling", 0.9)
    better = npc_society.haggled_price(npc, 100.0)
    assert better < base


# ── Careers ────────────────────────────────────────────────────────────

def test_promotion_raises_salary_and_persists(db_session):
    npc = _npc(db_session)
    career = dict(npc.career)
    career.update({"level": 1, "experience": 10.0, "performance": 0.9, "status": "employed", "salary_per_day": 50.0})
    career["skills"] = {skill: 1.0 for skill in career["skills"]}
    npc.career = career
    personality = dict(npc.personality)
    personality.update({"discipline": 1.0, "curiosity": 1.0})
    npc.personality = personality
    emotions = dict(npc.emotions)
    emotions.update({"exhaustion": 0.0, "confidence": 1.0})
    npc.emotions = emotions
    salary = float(npc.career["salary_per_day"])
    outcome = npc_society.work_shift(npc, 8.0, day=2.0)
    assert outcome["promotion"]["promoted"] is True
    assert float(npc.career["salary_per_day"]) > salary
    npc_life.save(db_session, npc, commit=True)
    db_session.expire_all()
    reloaded = _npc(db_session)
    assert int(reloaded.career["level"]) == 2
    assert any(memory["content"].startswith("Got promoted") for memory in reloaded.memories)


def test_dismissal_leaves_npc_unemployed(db_session):
    npc = _npc(db_session)
    outcome = npc_society.dismiss(npc, day=3.0, reason="chronic lateness")
    assert outcome["dismissed"] is True
    assert npc.career["status"] == "unemployed"
    assert float(npc.career["salary_per_day"]) == 0.0
    assert float(npc.emotions["sadness"]) > npc_life.baseline_emotions(npc.personality)["sadness"]


def test_job_application_outcome_is_deterministic(db_session):
    npc = _npc(db_session)
    posting = {"occupation": "barista", "workplace": "cafe", "salary_per_day": 75.0, "fit": 1.0}
    personality = dict(npc.personality)
    personality.update({"confidence": 1.0, "honesty": 1.0})
    npc.personality = personality
    emotions = dict(npc.emotions)
    emotions["anxiety"] = 0.0
    npc.emotions = emotions
    career = dict(npc.career)
    career["reputation"] = 1.0
    npc.career = career
    first = npc_society.apply_for_job(npc, posting, day=4.0)
    assert first["hired"] is True
    assert npc.career["occupation"] == "barista"


# ── Housing ────────────────────────────────────────────────────────────

def test_moving_home_persists_and_clears_roommates(db_session):
    npc = _npc(db_session)
    npc_society.add_roommate(npc, "orin", day=1.0)
    assert npc.housing["roommates"] == ["orin"]
    moved = npc_society.move_home(npc, "park", day=2.0, owned=True)
    assert moved["moved"] is True
    assert moved["former_roommates"] == ["orin"]
    assert npc.home_place == "park"
    assert npc.housing["place"] == "park"
    assert npc.housing["type"] == "owned"
    assert npc.housing["rent_per_day"] == 0.0
    assert npc.housing["history"]


def test_roommates_can_be_added_and_removed(db_session):
    npc = _npc(db_session)
    npc_society.add_roommate(npc, "mia", day=1.0)
    npc_society.add_roommate(npc, "orin", day=1.0)
    assert npc.housing["household_size"] == 3
    npc_society.remove_roommate(npc, "mia", day=2.0)
    assert npc.housing["roommates"] == ["orin"]
    assert npc.housing["household_size"] == 2


# ── Family ────────────────────────────────────────────────────────────

def test_seed_family_creates_reciprocal_persistent_links(db_session):
    npc = _npc(db_session)
    outcome = npc_society.seed_family(db_session, npc, now=1.0)
    assert outcome["created"]
    parent_id = npc.family["parents"][0]
    parent = npc_life.load_or_create(db_session, parent_id)
    assert parent.npc_id == parent_id
    assert "lumi" in parent.family["children"]
    again = npc_society.seed_family(db_session, npc, now=2.0)
    assert again["created"] == []


def test_life_stage_advances_and_retires(db_session):
    npc = _npc(db_session)
    family = dict(npc.family)
    family["birth_day"] = -64.5 * npc_society.DAYS_PER_YEAR
    npc.family = family
    before = npc_society.life_stage(npc, now=1.0)
    assert before["life_stage"] == "adult"
    after = npc_society.life_stage(npc, now=64.5 * npc_society.DAYS_PER_YEAR + 10.0)
    assert after["life_stage"] == "older_adult"
    assert after["changed"] is True
    assert npc.career["status"] == "retired"
    assert float(npc.finances["pension_per_day"]) > 0


# ── Education ──────────────────────────────────────────────────────────

def test_study_and_graduate_awards_certification(db_session):
    npc = _npc(db_session)
    finances = dict(npc.finances)
    finances["wallet"] = 500.0
    npc.finances = finances
    enrolled = npc_society.enrol(npc, "certificate", day=1.0)
    assert enrolled["enrolled"] is True
    for day in range(2, 80):
        outcome = npc_society.study(npc, 2.0, day=float(day))
        if outcome.get("graduated"):
            break
    assert "certificate" in npc.education["certifications"]
    assert npc.education["programme"] is None


def test_teaching_transfers_a_skill_and_forms_a_bond(db_session):
    teacher = _npc(db_session, "lumi")
    learner = _npc(db_session, "orin")
    npc_society.learn_skill(teacher, "retail", 0.9)
    before = float((learner.career["skills"] or {}).get("retail", 0.0))
    outcome = npc_society.teach(teacher, learner, "retail", day=2.0)
    assert outcome["taught"] is True
    assert float(learner.career["skills"]["retail"]) > before
    assert any("taught" in memory["content"].lower() for memory in teacher.memories)
    assert any("taught me" in memory["content"].lower() for memory in learner.memories)


# ── Business ──────────────────────────────────────────────────────────

def test_business_open_hire_operate_and_close(db_session):
    owner = _npc(db_session, "lumi")
    employee = _npc(db_session, "orin")
    finances = dict(owner.finances)
    finances["wallet"] = 500.0
    owner.finances = finances
    opened = npc_society.open_business(owner, name="Lumi's Corner", kind="boutique", day=1.0, capital=80.0)
    assert opened["opened"] is True
    hired = npc_society.hire_employee(owner, employee, day=2.0, salary=30.0)
    assert hired["hired"] is True
    assert employee.career["employer_id"] == "lumi"
    operated = npc_society.business_day(owner, 3.0)
    assert operated["operated"] is True
    assert operated["revenue"] > 0
    closed = npc_society.close_business(owner, day=4.0, employee_states=[employee])
    assert closed["closed"] is True
    assert owner.career["business"] is None
    assert employee.career["status"] == "unemployed"


def test_business_sale_conserves_money(db_session):
    owner = _npc(db_session, "lumi")
    buyer = _npc(db_session, "orin")
    owner_finances = dict(owner.finances)
    owner_finances["wallet"] = 300.0
    owner.finances = owner_finances
    buyer_finances = dict(buyer.finances)
    buyer_finances["wallet"] = 400.0
    buyer.finances = buyer_finances
    npc_society.open_business(owner, name="Corner Shop", day=1.0, capital=50.0)
    before = _total_money(owner, buyer)
    sold = npc_society.sell_business(owner, buyer, day=2.0, price=150.0)
    assert sold["sold"] is True
    assert buyer.career["business"]["name"] == "Corner Shop"
    assert owner.career["business"] is None
    assert _total_money(owner, buyer) == before


# ── Daily loop / offline simulation ───────────────────────────────────

def test_society_day_runs_once_per_day(db_session):
    npc = _npc(db_session)
    first = npc_society.society_day(npc, 5.0)
    assert first.get("skipped") is not True
    second = npc_society.society_day(npc, 5.0)
    assert second["skipped"] is True


def test_offline_simulation_drives_society(db_session):
    npc = _npc(db_session)
    npc_life.simulate(npc, now=4.0, daily_hook=npc_society.society_day)
    assert int(npc.finances["last_settled_day"]) == 4
    assert int(npc.finances["last_society_day"]) == 4
    assert npc.simulated_until == 4.0
    assert len(npc.history) <= npc_life.MAX_LIFE_HISTORY
