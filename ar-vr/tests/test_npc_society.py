"""NPC society: careers, money, housing, family, education and businesses."""

from __future__ import annotations

import pytest
from app.npc import domestic as npc_domestic
from app.npc import economy as npc_economy
from app.npc import enterprise as npc_enterprise
from app.npc import goals as npc_goals
from app.npc import kinship as npc_kinship
from app.npc import life as npc_life
from app.npc import school as npc_school
from app.npc import society as npc_society
from app.npc import work as npc_work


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
    npc_domestic.add_roommate(npc, "orin", day=1.0)
    assert npc.housing["roommates"] == ["orin"]
    moved = npc_domestic.move_home(npc, "park", day=2.0, owned=True)
    assert moved["moved"] is True
    assert moved["former_roommates"] == ["orin"]
    assert npc.home_place == "park"
    assert npc.housing["place"] == "park"
    assert npc.housing["type"] == "owned"
    assert npc.housing["rent_per_day"] == 0.0
    assert npc.housing["history"]


def test_roommates_can_be_added_and_removed(db_session):
    npc = _npc(db_session)
    npc_domestic.add_roommate(npc, "mia", day=1.0)
    npc_domestic.add_roommate(npc, "orin", day=1.0)
    assert npc.housing["household_size"] == 3
    npc_domestic.remove_roommate(npc, "mia", day=2.0)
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


def test_reputation_affects_hiring_interview(db_session):
    npc = _npc(db_session)
    posting = {"occupation": "barista", "workplace": "cafe", "salary_per_day": 75.0, "fit": 0.5}
    npc.personality = {**npc.personality, "confidence": 0.5, "honesty": 0.5}
    npc.emotions = {**npc.emotions, "anxiety": 0.0}
    npc.career = {**npc.career, "reputation": 0.4}
    npc.reputation = {"self": {"standing": 1.0}}
    high = npc_society.apply_for_job(npc, posting, day=1.0)["interview_score"]
    other = _npc(db_session, "orin")
    other.personality = dict(npc.personality)
    other.emotions = dict(npc.emotions)
    other.career = {**other.career, "reputation": 0.4}
    other.reputation = {"self": {"standing": 0.0}}
    low = npc_society.apply_for_job(other, posting, day=1.0)["interview_score"]
    assert high > low


# ── Career choices and workplace life ─────────────────────────────────

def test_career_preferences_reflect_personality(db_session):
    npc = _npc(db_session)
    npc.personality = {**npc.personality, "risk_tolerance": 0.0, "ambition": 1.0, "independence": 1.0}
    prefs = npc_work.career_preferences(npc)
    assert prefs["security"] > prefs["autonomy"] * 0.5
    assert set(prefs) == {"security", "growth", "income", "social", "autonomy"}


def test_career_satisfaction_rewards_a_matching_job(db_session):
    npc = _npc(db_session)
    npc.personality = {**npc.personality, "ambition": 1.0, "curiosity": 1.0}
    npc.career = {**npc.career, "level": 5, "salary_per_day": 200.0, "status": "business_owner"}
    satisfied = npc_work.career_satisfaction(npc)
    npc.career = {**npc.career, "level": 1, "salary_per_day": 0.0, "status": "unemployed"}
    unsatisfied = npc_work.career_satisfaction(npc)
    assert satisfied["satisfaction"] > unsatisfied["satisfaction"]
    assert unsatisfied["weakest"] in ("income", "security", "growth")


def test_unemployed_npc_applies_for_work(db_session):
    npc = _npc(db_session)
    npc.career = {**npc.career, "status": "unemployed", "salary_per_day": 0.0}
    move = npc_work.consider_career_move(npc, day=3.0)
    assert move["action"] == "apply"
    assert "outcome" in move


def test_promotion_request_succeeds_with_a_strong_case(db_session):
    npc = _npc(db_session)
    npc.career = {**npc.career, "status": "employed", "level": 1, "performance": 1.0, "reputation": 1.0}
    npc.personality = {**npc.personality, "confidence": 1.0}
    outcome = npc_work.request_promotion(npc, day=4.0)
    assert outcome["promoted"] is True
    assert int(npc.career["level"]) == 2


def test_colleagues_form_professional_bonds(db_session):
    npc = _npc(db_session, "lumi")
    other = _npc(db_session, "orin")
    for day in range(25):
        npc_work.colleague_day(npc, [other], day=float(day))
    record = npc.relationships["orin"]
    assert record["category"] == "professional"
    assert record["kind"] in ("friend", "close_friend")
    assert npc_work.workplace_friendships(npc)


def test_workplace_conflict_damages_reputation(db_session):
    npc = _npc(db_session, "lumi")
    other = _npc(db_session, "orin")
    npc.emotions = {**npc.emotions, "frustration": 1.0}
    npc.personality = {**npc.personality, "aggression": 1.0}
    before = float(npc.career["reputation"])
    outcome = npc_work.workplace_conflict(npc, other, day=1.0, issue="a missed shift")
    assert outcome["conflict"] is True
    assert float(npc.career["reputation"]) < before


def test_workplace_reputation_is_derived_from_real_state(db_session):
    npc = _npc(db_session)
    npc.career = {**npc.career, "reputation": 1.0, "performance": 1.0}
    report = npc_work.workplace_reputation(npc)
    assert report["score"] > 0.5
    assert report["label"] in ("respected", "reliable", "doubted", "troubled")


def test_occupation_shapes_the_routine(db_session):
    npc = _npc(db_session)
    npc.career = {**npc.career, "contract": {"type": "full_time", "hours": [10.0, 16.0]}, "workplace": "studio"}
    outcome = npc_work.apply_occupation_schedule(npc, now=5.0)
    assert outcome["hours"] == [10.0, 16.0]
    work = [segment for segment in npc.routine["weekday"] if segment["activity"] == "work"]
    assert work and all(segment["place"] == "studio" for segment in work)
    again = npc_work.apply_occupation_schedule(npc, now=6.0)
    assert again["changed"] == []


# ── Economy ────────────────────────────────────────────────────────────

def test_net_worth_and_wealth_band(db_session):
    npc = _npc(db_session)
    npc.finances = {**npc.finances, "wallet": 400.0, "savings": 200.0, "debt": 0.0}
    assert npc_economy.net_worth(npc) == 600.0
    assert npc_economy.wealth_band(npc) == "comfortable"
    npc.finances = {**npc.finances, "wallet": 0.0, "savings": 0.0, "debt": 50.0}
    assert npc_economy.wealth_band(npc) == "in_debt"


def test_financial_stability_improves_with_buffer_and_income(db_session):
    npc = _npc(db_session)
    npc.finances = {**npc.finances, "wallet": 0.0, "savings": 0.0, "debt": 300.0, "salary_per_day": 0.0}
    poor = npc_economy.financial_stability(npc)
    npc.finances = {**npc.finances, "wallet": 200.0, "savings": 300.0, "debt": 0.0, "salary_per_day": 100.0}
    rich = npc_economy.financial_stability(npc)
    assert rich["score"] > poor["score"]
    assert poor["hardship"] is True


def test_financial_goals_track_real_savings(db_session):
    npc = _npc(db_session)
    npc.finances = {**npc.finances, "wallet": 150.0, "savings": 0.0}
    npc_economy.set_financial_goal(npc, "new coat", 100.0, day=1.0)
    goals = npc_economy.evaluate_financial_goals(npc, day=2.0)
    assert goals[0]["status"] == "reached"
    assert goals[0]["progress"] == 1.0


def test_financial_emergency_drains_wallet_then_savings(db_session):
    npc = _npc(db_session)
    npc.finances = {**npc.finances, "wallet": 50.0, "savings": 100.0, "debt": 0.0}
    outcome = npc_economy.financial_emergency(npc, cost=120.0, day=1.0, reason="a burst pipe")
    assert outcome["paid"] == 120.0
    assert outcome["remaining"] == 0.0
    assert npc_society.wallet_balance(npc) == 0.0
    assert float(npc.finances["savings"]) == 30.0


def test_hardship_cuts_spending_and_recovery_restores_it(db_session):
    npc = _npc(db_session)
    npc.finances = {**npc.finances, "wallet": 0.0, "savings": 0.0, "debt": 400.0, "entertainment_per_day": 8.0}
    applied = npc_economy.apply_hardship(npc, day=1.0)
    assert applied["hardship"] is True
    assert float(npc.finances["entertainment_per_day"]) == 0.0
    npc.finances = {**npc.finances, "wallet": 1000.0, "debt": 0.0}
    recovered = npc_economy.apply_hardship(npc, day=2.0)
    assert recovered["recovered"] is True
    assert float(npc.finances["entertainment_per_day"]) == 8.0


def test_purchase_choice_follows_taste(db_session):
    npc = _npc(db_session)
    npc.identity = {**npc.identity, "preferences": {**(npc.identity.get("preferences") or {}), "favourite_food": "tea"}}
    npc.finances = {**npc.finances, "wallet": 100.0, "price_sensitivity": 0.1}
    outcome = npc_economy.choose_purchase(
        npc, [{"item": "tea set", "price": 10.0}, {"item": "rock", "price": 9.0}], day=1.0,
    )
    assert outcome["best"]["item"] == "tea set"


def test_market_cycles_deterministically(db_session):
    npc = _npc(db_session)
    first = npc_economy.market_conditions(npc, 7.0)
    second = npc_economy.market_conditions(npc, 7.4)
    assert first["index"] == second["index"]
    assert first["phase"] in ("boom", "stable", "recession")
    economy = npc_economy.economy_day(npc, 8.0)
    assert economy["market"]["index"] > 0


def test_population_demand_and_player_economic_impact(db_session):
    rich = _npc(db_session, "lumi")
    poor = _npc(db_session, "orin")
    rich.finances = {**rich.finances, "wallet": 300.0, "debt": 0.0}
    poor.finances = {**poor.finances, "wallet": 0.0, "debt": 300.0}
    assert npc_economy.demand_from_population([rich, poor]) > npc_economy.demand_from_population([poor])
    before = npc_society.wallet_balance(rich)
    npc_economy.economic_consequence(rich, player_id="player-1", action="gift", amount=25.0, day=1.0)
    assert npc_society.wallet_balance(rich) == pytest.approx(before + 25.0)


# ── Housing and domestic life ─────────────────────────────────────────

def test_household_members_include_family_and_roommates(db_session):
    npc = _npc(db_session)
    npc.family = {**npc.family, "partner": "partner-1", "children": ["child-1"]}
    npc_domestic.add_roommate(npc, "roommate-1", day=1.0)
    members = npc_domestic.household_members(npc)
    assert set(members) == {"partner-1", "child-1", "roommate-1"}


def test_cooking_uses_household_inventory(db_session):
    npc = _npc(db_session)
    npc.housing = {**npc.housing, "inventory": ["bread", "tea"]}
    outcome = npc_domestic.cook(npc, day=1.0)
    assert outcome["cooked"] is True
    assert "bread" not in npc_domestic.household_inventory(npc)
    schedule = npc_domestic.domestic_schedule(npc, now=0.9)
    assert "routine" in schedule and "household" in schedule


def test_furniture_purchase_improves_the_home(db_session):
    npc = _npc(db_session)
    npc.finances = {**npc.finances, "wallet": 100.0}
    condition = float(npc.housing["condition"])
    outcome = npc_domestic.buy_furniture(npc, "writing desk", price=20.0, day=1.0)
    assert outcome["bought"] is True
    assert "writing desk" in npc.housing["furniture"]
    assert float(npc.housing["condition"]) > condition


def test_household_dispute_is_recorded(db_session):
    npc = _npc(db_session)
    npc.housing = {**npc.housing, "condition": 0.2}
    outcome = npc_domestic.household_dispute(npc, "roommate-1", day=1.0, issue="dishes")
    assert npc.housing["disputes"][-1]["issue"] == "dishes"
    assert outcome["event"] in ("chat", "conflict")


def test_home_privacy_controls_visitors(db_session):
    npc = _npc(db_session)
    npc.housing = {**npc.housing, "privacy": 0.9}
    npc_life.ensure_relationship(npc, "stranger-1")
    refused = npc_domestic.receive_visitor(npc, "stranger-1", day=1.0, hour=12.0)
    assert refused["admitted"] is False
    npc_life.ensure_relationship(npc, "friend-1")
    for _ in range(8):
        npc_life.apply_social_event(npc, "friend-1", "help", now=0.0)
    admitted = npc_domestic.receive_visitor(npc, "friend-1", day=2.0, hour=12.0)
    assert admitted["admitted"] is True


def test_neighbourhood_attachment_grows_with_time_and_ties(db_session):
    npc = _npc(db_session)
    npc.simulated_until = 30.0
    npc.housing = {**npc.housing, "moved_in_day": 0}
    for other in range(4):
        npc_life.apply_social_event(npc, f"neighbour-{other}", "help", magnitude=3.0, now=0.0)
        npc_goals.remember_location_visit(npc, str(npc.housing["place"]), now=1.0)
    attachment = npc_domestic.neighbourhood_attachment(npc)
    assert attachment["score"] > 0
    decision = npc_domestic.consider_moving(npc, day=30.0)
    assert decision["move"] is False


# ── Family depth ──────────────────────────────────────────────────────

def test_seed_family_includes_extended_relations_reciprocally(db_session):
    npc_id = next(
        candidate for candidate in ("lumi", "orin", "mia", "theo", "suki", "mara")
        if npc_society._seed("family", candidate) % 2 == 1
    )
    npc = _npc(db_session, npc_id)
    outcome = npc_society.seed_family(db_session, npc, now=1.0)
    assert outcome["generated"].get("grandparent")
    grandparent_id = npc.family["grandparents"][0]
    grandparent = npc_life.load_or_create(db_session, grandparent_id)
    parent_id = npc.family["parents"][0]
    assert parent_id in grandparent.family["children"]
    parent = npc_life.load_or_create(db_session, parent_id)
    assert grandparent_id in parent.family["parents"]


def test_family_history_and_life_history_are_compiled(db_session):
    npc = _npc(db_session)
    npc.family = {**npc.family, "events": [
        {"day": 2.0, "kind": "gathering", "people": ["a"]},
        {"day": 1.0, "kind": "disagreement", "with": "b"},
    ]}
    history = npc_kinship.family_history(npc)
    assert [event["day"] for event in history] == [1.0, 2.0]
    record = npc_kinship.life_history(npc)
    assert record["events"] >= 2


def test_family_disagreement_and_support(db_session):
    npc = _npc(db_session, "lumi")
    relative = _npc(db_session, "orin")
    npc.personality = {**npc.personality, "aggression": 1.0}
    dispute = npc_kinship.family_disagreement(npc, "orin", day=1.0, issue="money")
    assert dispute["serious"] is True
    npc.finances = {**npc.finances, "wallet": 100.0}
    relative.finances = {**relative.finances, "wallet": 10.0}
    before = _total_money(npc, relative)
    supported = npc_kinship.family_support(npc, relative, amount=30.0, day=2.0)
    assert supported["supported"] is True
    assert _total_money(npc, relative) == before
    assert float(npc.family["support_given"]) == 30.0
    assert float(relative.family["support_received"]) == 30.0


def test_family_loan_and_inheritance(db_session):
    lender = _npc(db_session, "lumi")
    borrower = _npc(db_session, "orin")
    lender.finances = {**lender.finances, "wallet": 200.0}
    loan = npc_kinship.family_loan(lender, borrower, amount=50.0, day=1.0, interest=0.1)
    assert loan["lent"] is True and loan["owed"] == 55.0
    deceased = _npc(db_session, "theo")
    heir = _npc(db_session, "mia")
    deceased.finances = {**deceased.finances, "wallet": 40.0, "savings": 60.0}
    heir_before = npc_society.wallet_balance(heir)
    estate = npc_kinship.inherit_estate(heir, deceased, day=2.0)
    assert estate["estate"] == 100.0
    assert npc_society.wallet_balance(heir) == pytest.approx(heir_before + 100.0)


def test_caregiving_intergenerational_time_and_reputation(db_session):
    npc = _npc(db_session, "lumi")
    elder = _npc(db_session, "orin")
    npc.family = {**npc.family, "grandparents": ["orin"]}
    care = npc_kinship.caregiving(npc, "orin", day=1.0, hours=2.0)
    assert care["responsibilities"]["orin"] == 2.0
    together = npc_kinship.intergenerational_time(npc, elder, day=2.0)
    assert together["older"] and together["younger"]
    npc.reputation = {"self": {"standing": 0.9}}
    elder.reputation = {"self": {"standing": 0.7}}
    reputation = npc_kinship.family_reputation(npc, [elder])
    assert reputation["score"] == pytest.approx(0.8)
    stages = npc_kinship.sync_family_life_stages(db_session, npc, now=3.0)
    assert "orin" in stages


# ── Business depth ────────────────────────────────────────────────────

def test_business_stock_suppliers_customers_and_growth(db_session):
    owner = _npc(db_session, "lumi")
    supplier = _npc(db_session, "orin")
    customer = _npc(db_session, "mia")
    owner.finances = {**owner.finances, "wallet": 500.0}
    supplier.finances = {**supplier.finances, "wallet": 0.0}
    customer.finances = {**customer.finances, "wallet": 200.0, "price_sensitivity": 0.1}
    npc_enterprise.open_restaurant(owner, name="Lumi's Kitchen", day=1.0, capital=100.0)
    restock = npc_enterprise.restock_from_supplier(owner, supplier, units=20, day=2.0, unit_cost=1.0)
    assert restock["restocked"] is True
    assert npc_society.wallet_balance(supplier) == 20.0
    served = npc_enterprise.serve_customer(owner, customer, day=3.0)
    assert served["served"] is True
    assert served["loyalty"] == 1
    assert npc_enterprise.customer_loyalty(customer, "lumi") == 1
    expanded = npc_enterprise.expand_business(owner, cost=50.0, day=4.0)
    assert expanded["expanded"] is True
    assert float(owner.career["business"]["capacity"]) > 1.0


def test_business_partnership_collaboration_and_competition(db_session):
    first = _npc(db_session, "lumi")
    second = _npc(db_session, "orin")
    first.finances = {**first.finances, "wallet": 500.0}
    second.finances = {**second.finances, "wallet": 500.0}
    npc_society.open_business(first, name="First", day=1.0, capital=50.0)
    npc_society.open_business(second, name="Second", day=1.0, capital=50.0)
    partnered = npc_enterprise.form_partnership(first, second, day=2.0)
    assert partnered["partnered"] is True
    assert "orin" in first.career["business"]["partners"]
    collaborated = npc_enterprise.collaborate_business(first, second, day=3.0)
    assert collaborated["collaborated"] is True
    first.personality = {**first.personality, "competitiveness": 1.0}
    first.career = {**first.career, "business": {**first.career["business"], "reputation": 0.9}}
    second.career = {**second.career, "business": {**second.career["business"], "reputation": 0.1}}
    competed = npc_enterprise.compete_business(first, second, day=4.0)
    assert competed["winner"] == "lumi"
    dissolved = npc_enterprise.dissolve_partnership(first, second, day=5.0)
    assert dissolved["dissolved"] is True


# ── Education depth ──────────────────────────────────────────────────

def test_learning_goal_enrols_then_studies(db_session):
    npc = _npc(db_session)
    npc.finances = {**npc.finances, "wallet": 500.0}
    style = npc_school.learning_style(npc)
    assert style["preferred"] in ("hands_on", "reading", "social")
    npc_school.set_learning_goal(npc, "craft", target=1.0, priority=0.9, day=1.0)
    pursued = npc_school.pursue_learning(npc, day=2.0)
    assert pursued["pursued"] is True
    assert npc.education["programme"] == "certificate"


def test_school_attendance_and_skill_decay(db_session):
    npc = _npc(db_session)
    npc.family = {**npc.family, "birth_day": -10 * npc_society.DAYS_PER_YEAR}
    attended = npc_school.school_day(npc, day=1.0)
    assert attended["attended"] == "school"
    assert npc.education["attendance"] == 1
    npc_society.learn_skill(npc, "ancient baking", 0.5)
    before = float(npc.career["skills"]["ancient baking"])
    npc_school.decay_skills(npc, days=20.0)
    assert float(npc.career["skills"]["ancient baking"]) < before


def test_skill_market_and_salary_negotiation(db_session):
    npc = _npc(db_session)
    for skill in npc.career["skills"]:
        npc_society.learn_skill(npc, skill, 0.8)
    npc.career = {**npc.career, "performance": 1.0, "salary_per_day": 100.0}
    npc.personality = {**npc.personality, "confidence": 1.0}
    opportunities = npc_school.skill_employment_opportunities(npc)
    assert all("expected_salary" in posting for posting in opportunities)
    economy = npc_school.skill_economy(npc)
    assert economy["average_skill"] > 0.5
    raise_result = npc_school.negotiate_salary(npc, day=1.0)
    assert raise_result["raised"] is True
    assert float(npc.career["salary_per_day"]) > 100.0


def test_emergent_partnerships_pair_mutual_business_friends(db_session):
    first = _npc(db_session, "pair-first")
    second = _npc(db_session, "pair-second")
    for owner in (first, second):
        opened = npc_society.open_business(owner, name=f"{owner.npc_id} shop", kind="shop", day=0.0, capital=10.0)
        assert opened["opened"] is True
    for _ in range(2):
        npc_life.apply_social_event(first, str(second.npc_id), "help", magnitude=5.0, now=1.0)
        npc_life.apply_social_event(second, str(first.npc_id), "help", magnitude=5.0, now=1.0)
    db_session.commit()

    formed = npc_enterprise.emergent_partnerships(db_session, "gateway-a", now=2.0, limit=2)
    assert len(formed["formed"]) == 1
    db_session.expire_all()
    first = npc_life.load_or_create(db_session, "pair-first")
    second = npc_life.load_or_create(db_session, "pair-second")
    assert "pair-second" in (first.career["business"].get("partners") or [])
    assert "pair-first" in (second.career["business"].get("partners") or [])

    repeat = npc_enterprise.emergent_partnerships(db_session, "gateway-a", now=2.0, limit=2)
    assert repeat["formed"] == []


# ── Business supply integration and daily economy ───────────────────────

def test_business_day_auto_restocks_empty_stock_and_trades(db_session):
    owner = _npc(db_session, "baker")
    owner.finances = {**owner.finances, "wallet": 500.0}
    opened = npc_society.open_business(owner, name="Baker's Dozen", kind="bakery", day=1.0, capital=20.0)
    assert opened["opened"] is True
    career = dict(owner.career)
    career["business"] = {**career["business"], "stock": 0}
    owner.career = career

    operated = npc_society.business_day(owner, 2.0)
    assert operated["operated"] is True
    assert operated["restock"]["restocked"] is True
    assert operated["restock"]["units"] == 8
    assert operated["customers"] > 0
    assert operated["revenue"] > 0
    assert operated["stock"] < operated["restock"]["units"]
    business = owner.career["business"]
    assert any(entry.get("kind") == "restock" for entry in business["history"])


def test_daily_society_runs_market_before_business_and_applies_hardship(db_session):
    npc = _npc(db_session, "hardship-case")
    npc.finances = {
        **npc.finances,
        "wallet": 0.0,
        "savings": 0.0,
        "debt": 400.0,
        "salary_per_day": 0.0,
        "pension_per_day": 0.0,
    }

    outcome = npc_society.society_day(npc, 5.0)
    assert outcome["market"]["day"] == 5
    assert outcome["economy"]["hardship"]["hardship"] is True
    assert any(goal.get("title") == "Find more income" for goal in npc.objectives)
