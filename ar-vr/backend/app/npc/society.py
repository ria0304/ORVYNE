"""NPC society: careers, economy, housing, families and education.

Extends the world-scoped life state (``npc_life``) with persistent social
circumstances that survive restarts and are shared by every player:

  - occupations, contracts, wages, promotions, dismissals, job search [7]
  - wallets, income, expenses, savings, debt, loans, atomic transfers [8]
  - homes (rented/owned), roommates, maintenance, moving [9]
  - family trees with real persistent identities, life stages, retirement [10]
  - skills, study, certifications, teaching and mentoring [29]
  - NPC-owned businesses: staff, pricing, revenue, closure, sale, inheritance [28]

Every function is deterministic for a given state and day, and mutations are
written back through whole top-level JSON assignments so the ORM's mutable
tracking sees them. Money moves through ``earn``/``spend``/``transfer`` only;
``transfer`` checks the payer's balance first, so currency can never be
duplicated by a failed or repeated transaction.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import life as npc_life
from .society_profiles import (
    CHILD_AGE,
    DAYS_PER_YEAR,
    EDUCATION_PROGRAMMES,
    OCCUPATION_PROFILES,
    RETIREMENT_AGE,
    TITLE_LADDER,
    _log,
    _money,
    _pick,
    _profile,
    _record,
    _salary_for,
    _seed,
    _stage_for_age,
    _unit,
    ensure_society,
)
from .society_profiles import (
    DEFAULT_PROFILE as DEFAULT_PROFILE,
)

# ── Money primitives (atomic, non-duplicating) ────────────────────────

def wallet_balance(state: Any) -> float:
    ensure_society(state)
    return _money((state.finances or {}).get("wallet", 0.0))


def earn(state: Any, amount: float, *, day: float, reason: str = "income") -> float:
    ensure_society(state)
    finances = dict(state.finances)
    value = _money(amount)
    if value <= 0.0:
        return float(_money(finances.get("wallet")))
    finances["wallet"] = round(max(0.0, _money(finances.get("wallet"))) + value, 2)
    finances["income_total"] = round(max(0.0, float(finances.get("income_total", 0.0))) + value, 2)
    _log(finances, {"day": round(float(day), 3), "kind": "income", "amount": value,
                    "reason": reason, "balance": finances["wallet"]})
    state.finances = finances
    return float(finances["wallet"])


def spend(state: Any, amount: float, *, day: float, reason: str = "expense", allow_debt: bool = False) -> bool:
    ensure_society(state)
    finances = dict(state.finances)
    value = _money(amount)
    if value <= 0.0:
        return True
    wallet = max(0.0, _money(finances.get("wallet")))
    if wallet >= value:
        finances["wallet"] = round(wallet - value, 2)
        finances["expenses_total"] = round(max(0.0, float(finances.get("expenses_total", 0.0))) + value, 2)
        _log(finances, {"day": round(float(day), 3), "kind": "expense", "amount": value,
                        "reason": reason, "balance": finances["wallet"]})
        state.finances = finances
        return True
    if allow_debt:
        shortfall = round(value - wallet, 2)
        finances["wallet"] = 0.0
        finances["debt"] = round(max(0.0, float(finances.get("debt", 0.0))) + shortfall, 2)
        finances["expenses_total"] = round(max(0.0, float(finances.get("expenses_total", 0.0))) + value, 2)
        _log(finances, {"day": round(float(day), 3), "kind": "expense_debt", "amount": value,
                        "borrowed": shortfall, "reason": reason, "balance": 0.0})
        state.finances = finances
        return True
    _log(finances, {"day": round(float(day), 3), "kind": "declined", "amount": value,
                    "reason": reason, "balance": wallet})
    state.finances = finances
    return False


def transfer(payer: Any, payee: Any, amount: float, *, day: float, reason: str = "transfer") -> bool:
    """Move money between two NPCs; the total across both is conserved."""
    value = _money(amount)
    if value <= 0.0:
        return False
    payer_balance = wallet_balance(payer)
    if payer_balance < value:
        return False
    # Re-check after read to reduce concurrent double-spend risk.
    if not spend(payer, value, day=day, reason=reason):
        return False
    if wallet_balance(payer) < 0:
        # defensive rollback should never trigger
        earn(payer, value, day=day, reason=f"{reason}:rollback")
        return False
    earn(payee, value, day=day, reason=reason)
    return True


def take_loan(state: Any, amount: float, *, day: float, interest: float = 0.05) -> Dict[str, Any]:
    ensure_society(state)
    principal = _money(amount)
    if principal <= 0.0:
        return {"taken": False}
    finances = dict(state.finances)
    owed = round(principal * (1.0 + max(0.0, float(interest))), 2)
    finances["wallet"] = round(_money(finances.get("wallet")) + principal, 2)
    finances["debt"] = round(float(finances.get("debt", 0.0)) + owed, 2)
    _log(finances, {"day": round(float(day), 3), "kind": "loan", "amount": principal,
                    "owed": owed, "balance": finances["wallet"]})
    state.finances = finances
    return {"taken": True, "principal": principal, "owed": owed}


def repay_loan(state: Any, amount: float, *, day: float) -> float:
    ensure_society(state)
    finances = dict(state.finances)
    wallet = _money(finances.get("wallet"))
    debt = _money(finances.get("debt"))
    paid = round(min(_money(amount), wallet, debt), 2)
    if paid <= 0.0:
        return 0.0
    finances["wallet"] = round(wallet - paid, 2)
    finances["debt"] = round(debt - paid, 2)
    _log(finances, {"day": round(float(day), 3), "kind": "repayment", "amount": paid,
                    "balance": finances["wallet"], "debt": finances["debt"]})
    state.finances = finances
    return paid


def financial_pressure(state: Any) -> float:
    ensure_society(state)
    finances = state.finances or {}
    debt = _money(finances.get("debt"))
    wallet = _money(finances.get("wallet"))
    return round(npc_life.clamp(debt / 200.0 + max(0.0, 50.0 - wallet) / 100.0), 4)


def haggled_price(state: Any, asking_price: float) -> float:
    ensure_society(state)
    skills = (state.career or {}).get("skills") or {}
    skill = float(skills.get("haggling", 0.0))
    sensitivity = float((state.finances or {}).get("price_sensitivity", 0.5))
    factor = npc_life.clamp(0.95 - 0.15 * skill - 0.10 * sensitivity, 0.6, 0.95)
    return round(max(0.0, float(asking_price)) * factor, 2)


def purchase(state: Any, price: float, *, day: float, item: str = "item") -> Dict[str, Any]:
    """An NPC decides whether to buy something, respecting budget and taste."""
    ensure_society(state)
    finances = state.finances or {}
    wallet = _money(finances.get("wallet"))
    sensitivity = float(finances.get("price_sensitivity", 0.5))
    value = _money(price)
    if wallet < value:
        return {"bought": False, "reason": "cannot-afford", "price": value}
    willing_ceiling = max(5.0, wallet * max(0.15, 0.5 - 0.3 * sensitivity))
    if value > willing_ceiling:
        return {"bought": False, "reason": "too-expensive", "price": value, "ceiling": round(willing_ceiling, 2)}
    spend(state, value, day=day, reason=f"bought {item}")
    return {"bought": True, "price": value, "item": item}


# ── Careers ─────────────────────────────────────────────────────────────

def work_shift(state: Any, hours: float, *, day: float) -> Dict[str, Any]:
    """Work for ``hours``: earn skill, experience, performance and pending wages."""
    ensure_society(state)
    career = dict(state.career)
    if str(career.get("status")) != "employed" or hours <= 0:
        return {"worked": False}
    day_index = int(day)
    # idempotency guard: only one paid shift per NPC per game day
    if int(career.get("last_wage_day", -1)) == day_index:
        return {"worked": False, "idempotent": True, "day": day_index}
    personality = state.personality or {}
    emotions = state.emotions or {}
    skills = dict(career.get("skills") or {})
    average_skill = sum(float(value) for value in skills.values()) / len(skills) if skills else 0.3
    target = npc_life.clamp(
        0.25 + 0.35 * float(personality.get("discipline", 0.5)) + 0.25 * average_skill
        - 0.35 * float(emotions.get("exhaustion", 0.0)) + 0.10 * float(emotions.get("confidence", 0.0))
    )
    performance = float(career.get("performance", 0.5))
    performance = npc_life.clamp(performance + (target - performance) * min(1.0, 0.2 * hours))
    career["performance"] = round(performance, 4)
    career["experience"] = round(float(career.get("experience", 0.0)) + hours * (0.5 + performance) * 0.15, 4)
    curiosity = float(personality.get("curiosity", 0.5))
    for skill in skills:
        skills[skill] = round(npc_life.clamp(float(skills[skill]) + 0.01 * hours * (0.5 + curiosity)), 4)
    career["skills"] = skills
    wages = round(max(0.0, float(career.get("salary_per_day", 0.0))) * hours / 8.0, 2)
    career["last_wage_day"] = day_index
    career["last_wage_hours"] = round(float(hours), 3)
    state.career = career
    finances = dict(state.finances)
    finances["pending_wages"] = round(max(0.0, float(finances.get("pending_wages", 0.0))) + wages, 2)
    state.finances = finances
    result: Dict[str, Any] = {"worked": True, "wages": wages, "performance": career["performance"]}
    if float(career["experience"]) >= int(career.get("level", 1)) * 3.0 and performance >= 0.65:
        result["promotion"] = promote(state, day=day)
    
    # Add a subtle personal event based on work type and personality
    work_type = str(career.get("occupation", "resident"))
    if _unit("work-mood", state.npc_id, int(day)) > 0.5:
        emotion = "satisfaction" if performance > 0.6 else "tiredness"
        npc_life.trigger_emotion(state, emotion, 0.15, reason=f"worked as {work_type}", now=day)
    
    return result


def promote(state: Any, *, day: float) -> Dict[str, Any]:
    ensure_society(state)
    career = dict(state.career)
    level = int(career.get("level", 1))
    day_index = int(day)
    if int(career.get("last_promotion_day", -1)) == day_index:
        return {"promoted": False, "reason": "already-promoted-today"}
    if level >= len(TITLE_LADDER):
        return {"promoted": False, "reason": "top-level"}
    occupation = str(career.get("occupation", "resident"))
    career["level"] = level + 1
    career["salary_per_day"] = _salary_for(occupation, level + 1)
    career["title"] = f"{TITLE_LADDER[level]} {_profile(occupation)['title']}"
    career["experience"] = 0.0
    career["last_promotion_day"] = day_index
    history = list(career.get("history") or [])
    event = {"day": round(float(day), 3), "kind": "promotion", "level": level + 1}
    if not any(h.get("kind") == "promotion" and int(h.get("day", -1)) == day_index and int(h.get("level", -1)) == level + 1 for h in history):
        history.append(event)
    career["history"] = history[-20:]
    state.career = career
    finances = dict(state.finances)
    finances["salary_per_day"] = career["salary_per_day"]
    state.finances = finances
    npc_life.remember_event(
        state, kind="event", content=f"Got promoted to {career['title']}.", day=day,
        importance=0.75, valence=0.8,
    )
    npc_life.trigger_emotion(state, "happiness", 0.35, reason="a promotion", now=day)
    _record(state, {"day": round(float(day), 3), "kind": "promotion", "title": career["title"]})
    return {"promoted": True, "level": career["level"], "title": career["title"], "salary": career["salary_per_day"]}


def demote(state: Any, *, day: float, reason: str = "performance") -> Dict[str, Any]:
    ensure_society(state)
    career = dict(state.career)
    level = int(career.get("level", 1))
    if level <= 1:
        return {"demoted": False}
    occupation = str(career.get("occupation", "resident"))
    career["level"] = level - 1
    career["salary_per_day"] = _salary_for(occupation, level - 1)
    career["title"] = f"{TITLE_LADDER[level - 2]} {_profile(occupation)['title']}"
    history = list(career.get("history") or [])
    history.append({"day": round(float(day), 3), "kind": "demotion", "reason": reason})
    career["history"] = history[-20:]
    state.career = career
    finances = dict(state.finances)
    finances["salary_per_day"] = career["salary_per_day"]
    state.finances = finances
    npc_life.trigger_emotion(state, "disappointment", 0.35, reason="a demotion", now=day)
    return {"demoted": True, "level": career["level"], "title": career["title"]}


def resign(state: Any, *, day: float) -> Dict[str, Any]:
    ensure_society(state)
    career = dict(state.career)
    day_index = int(day)
    if career.get("status") != "employed":
        return {"resigned": False}
    history = list(career.get("history") or [])
    if any(h.get("kind") == "resignation" and int(h.get("day", -1)) == day_index for h in history):
        return {"resigned": False, "idempotent": True}
    previous = career.get("occupation")
    career["status"] = "unemployed"
    career["salary_per_day"] = 0.0
    career["employer_id"] = None
    history.append({"day": round(float(day), 3), "kind": "resignation", "from": previous})
    career["history"] = history[-20:]
    state.career = career
    finances = dict(state.finances)
    finances["salary_per_day"] = 0.0
    finances["pending_wages"] = round(max(0.0, _money(finances.get("pending_wages", 0.0))), 2)
    state.finances = finances
    npc_life.remember_event(state, kind="event", content=f"Left the job as {previous}.", day=day, valence=-0.2)
    return {"resigned": True, "previous": previous}


def dismiss(state: Any, *, day: float, reason: str = "performance") -> Dict[str, Any]:
    ensure_society(state)
    career = dict(state.career)
    day_index = int(day)
    if career.get("status") != "employed":
        return {"dismissed": False}
    history = list(career.get("history") or [])
    if any(h.get("kind") == "dismissal" and int(h.get("day", -1)) == day_index and h.get("reason") == reason for h in history):
        return {"dismissed": False, "idempotent": True}
    career["status"] = "unemployed"
    career["salary_per_day"] = 0.0
    career["employer_id"] = None
    history.append({"day": round(float(day), 3), "kind": "dismissal", "reason": reason})
    career["history"] = history[-20:]
    state.career = career
    finances = dict(state.finances)
    finances["salary_per_day"] = 0.0
    finances["pending_wages"] = round(max(0.0, _money(finances.get("pending_wages", 0.0))), 2)
    state.finances = finances
    npc_life.remember_event(
        state, kind="event", content=f"Lost the job ({reason}).", day=day, importance=0.7, valence=-0.8,
    )
    npc_life.trigger_emotion(state, "sadness", 0.4, reason="losing a job", now=day)
    npc_life.trigger_emotion(state, "anxiety", 0.3, reason="losing a job", now=day)
    return {"dismissed": True, "reason": reason}


def job_postings(state: Any) -> List[Dict[str, Any]]:
    ensure_society(state)
    career = state.career or {}
    skills = set((career.get("skills") or {}).keys())
    postings: List[Dict[str, Any]] = []
    for occupation, profile in sorted(OCCUPATION_PROFILES.items()):
        if occupation == career.get("occupation") and career.get("status") == "employed":
            continue
        needed = set(profile["skills"])
        fit = len(skills & needed) / len(needed) if needed else 0.0
        score = round(0.6 * fit + 0.4 * _unit("posting", state.npc_id, occupation), 4)
        postings.append({
            "occupation": occupation,
            "workplace": profile["workplace"],
            "salary_per_day": _salary_for(occupation, 1),
            "fit": round(fit, 4),
            "score": score,
        })
    postings.sort(key=lambda posting: (-posting["score"], posting["occupation"]))
    return postings[:3]


def apply_for_job(state: Any, posting: Dict[str, Any], *, day: float) -> Dict[str, Any]:
    ensure_society(state)
    personality = state.personality or {}
    emotions = state.emotions or {}
    career = dict(state.career or {})
    day_index = int(day)
    # idempotency: same job application on same day should not reapply side effects
    history = list(career.get("history") or [])
    for entry in reversed(history[-10:]):
        if int(entry.get("day", -1)) == day_index and entry.get("kind") in {"hired", "job_rejected"} and entry.get("occupation") == posting.get("occupation"):
            return {"hired": entry.get("kind") == "hired", "idempotent": True, "posting": posting}
    standing = float(((getattr(state, "reputation", None) or {}).get("self") or {}).get("standing", 0.5))
    interview = (
        0.40 * float(posting.get("fit", 0.0))
        + 0.30 * float(personality.get("confidence", 0.5))
        + 0.20 * float(career.get("reputation", 0.4))
        + 0.10 * float(personality.get("honesty", 0.5))
        - 0.20 * float(emotions.get("anxiety", 0.0))
        + 0.15 * (standing - 0.5)
    )
    hired = interview >= 0.5
    if hired:
        updated = dict(career)
        updated.update({
            "occupation": posting["occupation"],
            "workplace": posting.get("workplace", updated.get("workplace")),
            "title": f"{TITLE_LADDER[0]} {_profile(str(posting['occupation']))['title']}",
            "level": 1,
            "salary_per_day": _money(posting.get("salary_per_day", 60.0)),
            "experience": 0.0,
            "performance": 0.5,
            "status": "employed",
            "employer_id": None,
        })
        history = list(updated.get("history") or [])
        history.append({"day": round(float(day), 3), "kind": "hired", "occupation": posting["occupation"]})
        updated["history"] = history[-20:]
        state.career = updated
        finances = dict(state.finances)
        finances["salary_per_day"] = updated["salary_per_day"]
        finances["pending_wages"] = round(max(0.0, _money(finances.get("pending_wages", 0.0))), 2)
        state.finances = finances
        npc_life.trigger_emotion(state, "happiness", 0.3, reason="getting a new job", now=day)
        npc_life.remember_event(
            state, kind="event", content=f"Was hired as {updated['title']}.", day=day, importance=0.7, valence=0.7,
        )
    else:
        history = list(career.get("history") or [])
        history.append({"day": round(float(day), 3), "kind": "job_rejected", "occupation": posting.get("occupation")})
        career["history"] = history[-20:]
        state.career = career
        npc_life.trigger_emotion(state, "disappointment", 0.25, reason="a rejected application", now=day)
        npc_life.remember_event(
            state, kind="event", content=f"Applied for {posting['occupation']} and was turned down.", day=day,
            valence=-0.4,
        )
    return {"hired": hired, "interview_score": round(interview, 4), "posting": posting}


def career_day(state: Any, day: float, *, hours: float = 6.0) -> Dict[str, Any]:
    ensure_society(state)
    career = state.career or {}
    status = str(career.get("status", "employed"))
    if status == "retired":
        finances = dict(state.finances)
        pension = _money(finances.get("pension_per_day"))
        if pension:
            earn(state, pension, day=day, reason="pension")
        return {"worked": False, "retired": True, "pension": pension}
    if status != "employed":
        return {"worked": False, "status": status}
    identity = state.identity or {}
    # Weekly day off check
    if int(day) % 7 == int(identity.get("weekly_day_off", 0)):
        return {"worked": False, "day_off": True}
    
    # Time-of-day awareness: morning people vs night owls
    time_of_day = int(day) % 24
    morning_person = identity.get("chronotype", "normal") == "morning"
    is_morning = 5 <= time_of_day <= 10
    is_evening = 17 <= time_of_day <= 22
    
    # Adjust work efficiency based on chronotype
    efficiency_modifier = 1.0
    if morning_person:
        if is_morning:
            efficiency_modifier = 1.1  # peak productivity
        elif is_evening:
            efficiency_modifier = 0.8  # decreased productivity
    else:
        if is_evening:
            efficiency_modifier = 1.1  # peak productivity for night owls
        elif is_morning:
            efficiency_modifier = 0.8  # groggy in early morning
    
    # Apply efficiency modifier to hours worked
    effective_hours = hours * efficiency_modifier
    
    return work_shift(state, effective_hours, day=day)


# ── Daily settlement ───────────────────────────────────────────────────

def settle_day(state: Any, day: float) -> Dict[str, Any]:
    """Pay wages and living costs once for a game day (idempotent per day)."""
    ensure_society(state)
    finances = dict(state.finances)
    day_index = int(day)
    if day_index <= int(finances.get("last_settled_day", 0)):
        return {"settled": False, "day": day_index}
    finances["wallet"] = round(max(0.0, _money(finances.get("wallet", 0.0))), 2)
    finances["savings"] = round(max(0.0, _money(finances.get("savings", 0.0))), 2)
    finances["debt"] = round(max(0.0, _money(finances.get("debt", 0.0))), 2)
    wages = _money(finances.get("pending_wages"))
    wallet = round(_money(finances.get("wallet")) + wages, 2)
    finances["pending_wages"] = 0.0
    housing = state.housing or {}
    style = str(finances.get("budget_style", "balanced"))
    style_multiplier = {"careful": 0.7, "balanced": 1.0, "spontaneous": 1.35}.get(style, 1.0)
    pressure = npc_life.clamp(_money(finances.get("debt")) / 200.0)
    expenses = round(
        _money(housing.get("rent_per_day", finances.get("rent_per_day")))
        + _money(finances.get("utilities_per_day"))
        + _money(finances.get("food_per_day")) * style_multiplier
        + _money(finances.get("transport_per_day"))
        + _money(finances.get("entertainment_per_day")) * style_multiplier * (1.0 - 0.6 * pressure),
        2,
    )
    shortfall = 0.0
    if wallet >= expenses:
        wallet = round(wallet - expenses, 2)
    else:
        shortfall = round(expenses - wallet, 2)
        wallet = 0.0
        finances["debt"] = round(_money(finances.get("debt")) + shortfall, 2)
        npc_life.trigger_emotion(state, "anxiety", 0.15, reason="money running short", now=day)
    finances["wallet"] = wallet
    finances["expenses_total"] = round(float(finances.get("expenses_total", 0.0)) + expenses, 2)
    _log(finances, {"day": day_index, "kind": "settlement", "wages": wages,
                    "expenses": expenses, "shortfall": shortfall, "balance": wallet})
    # Save a little when comfortable, repay a little when indebted.
    if wallet > 150.0:
        saved = round((wallet - 150.0) * 0.25, 2)
        finances["wallet"] = round(wallet - saved, 2)
        finances["savings"] = round(_money(finances.get("savings")) + saved, 2)
    elif _money(finances.get("debt")) > 0.0 and wallet > 60.0:
        repaid = round(min(10.0, wallet - 60.0, _money(finances.get("debt"))), 2)
        finances["wallet"] = round(wallet - repaid, 2)
        finances["debt"] = round(_money(finances.get("debt")) - repaid, 2)
        _log(finances, {"day": day_index, "kind": "repayment", "amount": repaid,
                        "balance": finances["wallet"], "debt": finances["debt"]})
    finances["last_settled_day"] = day_index
    state.finances = finances
    return {"settled": True, "day": day_index, "wages": wages, "expenses": expenses, "shortfall": shortfall}


def _leisure_activity(state: Any, day: float) -> Dict[str, Any]:
    """Add a random leisure activity based on life stage and personality."""
    ensure_society(state)
    personality = state.personality or {}
    age = age_years(state, day)
    activities = []
    
    # Different activities based on life stage
    if age < 18:  # Young NPCs
        if _unit("teen-activity", state.npc_id, int(day)) > 0.5:
            activities.append("social_media")
        if _unit("school-interest", state.npc_id, int(day)) > 0.5:
            activities.append("studying")
    elif age < 60:  # Adult NPCs
        if _unit("hobby", state.npc_id, int(day)) > 0.7:
            hobby_type = _pick(("reading", "gaming", "fitness", "music", "cooking", "art"), _seed("hobby", state.npc_id, int(day)))
            activities.append(hobby_type)
        if _unit("social-event", state.npc_id, int(day)) > 0.6:
            activities.append("social_visit")
    else:  # Older NPCs
        if _unit("reflection", state.npc_id, int(day)) > 0.6:
            activities.append("reflection")
        if _unit("storytelling", state.npc_id, int(day)) > 0.5:
            activities.append("storytelling")
    
    # Execute a deterministically selected activity
    if activities:
        roll = _unit("leisure-pick", state.npc_id, int(day))
        activity = activities[min(len(activities) - 1, int(roll * len(activities)))]
        if activity == "social_media":
            npc_life.remember_event(
                state, kind="social", content="Browsed social media feed.", day=day,
                importance=0.2, valence=0.1,
            )
        elif activity == "studying":
            npc_life.remember_event(
                state, kind="social", content="Reviewed notes for upcoming exam.", day=day,
                importance=0.3, valence=0.2,
            )
        elif activity == "hobby":
            hobby_type = "reading"  # simplified - in full would use the actual hobby
            npc_life.remember_event(
                state, kind="social", content=f"Spent time on {hobby_type}.", day=day,
                importance=0.3, valence=0.3,
            )
        elif activity == "social_visit":
            npc_life.remember_event(
                state, kind="social", content="Visited a friend.", day=day,
                importance=0.4, valence=0.5,
            )
        elif activity == "reflection":
            npc_life.remember_event(
                state, kind="social", content="Spent time in quiet reflection.", day=day,
                importance=0.3, valence=0.4,
            )
        elif activity == "storytelling":
            npc_life.remember_event(
                state, kind="social", content="Shared a story from the past.", day=day,
                importance=0.5, valence=0.6,
            )
    
    return {"leisure": activities}


def society_day(state: Any, now: float) -> Dict[str, Any]:
    """One simulated day of society: career, money, study, family, home.

    Suitable as the ``daily_hook`` for ``npc_life.simulate``. Every sub-step is
    idempotent for a given day where it matters (settlement is keyed on the day).
    """
    day = float(now)
    ensure_society(state)
    finances = dict(state.finances)
    day_index = int(day)
    if day_index <= int(finances.get("last_society_day", 0)):
        return {"day": day_index, "skipped": True}
    outcome: Dict[str, Any] = {"day": day_index}
    outcome["career"] = career_day(state, day)
    outcome["settlement"] = settle_day(state, day)
    from . import domestic as npc_domestic
    outcome["home"] = npc_domestic.maintain_home(state)
    outcome["education"] = study(state, 1.5, day=day)
    outcome["family"] = daily_family(state, day)
    from . import economy as npc_economy
    from . import work as npc_work
    # Market conditions belong to today: decide them before businesses trade.
    outcome["market"] = npc_economy.market_conditions(state, day)
    outcome["business"] = business_day(state, day)
    outcome["economy"] = npc_economy.economy_day(state, day)
    outcome["schedule"] = npc_work.apply_occupation_schedule(state, now=day)
    # Add leisure activity
    outcome["leisure"] = _leisure_activity(state, day)
    stage = life_stage(state, day)
    if stage.get("changed"):
        outcome["life_stage"] = stage
    finances = dict(state.finances)
    finances["last_society_day"] = day_index
    state.finances = finances
    return outcome


# ── Family and life stages ────────────────────────────────────────────

def age_years(state: Any, now: float) -> float:
    ensure_society(state)
    birth_day = float((state.family or {}).get("birth_day", 0.0))
    return max(0.0, (float(now) - birth_day) / DAYS_PER_YEAR)


def life_stage(state: Any, now: float) -> Dict[str, Any]:
    """Deliberate life-stage model: ages are explicit, transitions persist."""
    ensure_society(state)
    family = dict(state.family)
    age = age_years(state, now)
    stage = _stage_for_age(age)
    previous = str(family.get("life_stage", stage))
    if stage == previous:
        return {"life_stage": stage, "age_years": round(age, 2), "changed": False}
    family["life_stage"] = stage
    events = list(family.get("events") or [])
    events.append({"day": round(float(now), 3), "kind": "life_stage", "from": previous, "to": stage})
    family["events"] = events[-30:]
    state.family = family
    npc_life.remember_event(
        state, kind="event", content=f"Became {stage.replace('_', ' ')}.",
        day=now, importance=0.8, valence=0.3,
    )
    retired = None
    if stage == "older_adult" and (state.career or {}).get("status") == "employed":
        retired = retire(state, day=now)
    _record(state, {"day": round(float(now), 3), "kind": "life_stage", "to": stage})
    return {"life_stage": stage, "age_years": round(age, 2), "changed": True, "retirement": retired}


def retire(state: Any, *, day: float) -> Dict[str, Any]:
    ensure_society(state)
    career = dict(state.career)
    if career.get("status") != "employed":
        return {"retired": False}
    salary = _money(career.get("salary_per_day"))
    career["status"] = "retired"
    career["salary_per_day"] = 0.0
    history = list(career.get("history") or [])
    history.append({"day": round(float(day), 3), "kind": "retirement", "from_salary": salary})
    career["history"] = history[-20:]
    state.career = career
    finances = dict(state.finances)
    finances["salary_per_day"] = 0.0
    finances["pension_per_day"] = round(salary * 0.4, 2)
    state.finances = finances
    npc_life.remember_event(
        state, kind="event", content="Retired after years of work.", day=day, importance=0.8, valence=0.4,
    )
    npc_life.trigger_emotion(state, "gratitude", 0.3, reason="retirement", now=day)
    return {"retired": True, "pension_per_day": finances["pension_per_day"]}


def family_member_id(state: Any, role: str, index: int) -> str:
    return f"{state.npc_id}:{role}:{index}"


def seed_family(db: Any, state: Any, *, now: float) -> Dict[str, Any]:
    """Create real, persistent family members and reciprocal links.

    Each relative is an actual ``NpcLifeState`` row with its own stable id, so
    family relations can never point at phantom people. Idempotent: generated
    roles are recorded and never re-created. Caller commits the session.
    """
    ensure_society(state)
    family = dict(state.family)
    for key in ("parents", "siblings", "children", "grandparents"):
        family[key] = list(family.get(key) or [])
    family["extended"] = list(family.get("extended") or [])
    generated = dict(family.get("generated") or {})
    seed = _seed("family", state.npc_id)
    wanted: List[Tuple[str, int]] = [
        ("parent", 2),
        ("grandparent", 1 if seed % 2 else 0),
        ("sibling", 1 if seed % 2 else 0),
        ("partner", 1 if seed % 3 else 0),
        ("child", 1 if seed % 4 == 0 else 0),
        ("aunt", 1 if seed % 3 == 0 else 0),
        ("cousin", 1 if seed % 2 == 0 else 0),
    ]
    created: List[Dict[str, Any]] = []
    for role, count in wanted:
        if generated.get(role):
            continue
        ids: List[str] = []
        for index in range(count):
            member_id = family_member_id(state, role, index)
            member = npc_life.load_or_create(db, member_id, archetype="resident", home_place=state.home_place)
            ensure_society(member)
            member_family = dict(member.family)
            if role == "parent":
                family.setdefault("parents", []).append(member_id)
                member_family["children"] = list(member_family.get("children") or []) + [str(state.npc_id)]
            elif role == "grandparent":
                family.setdefault("grandparents", []).append(member_id)
                parent_id = (family.get("parents") or [None])[0]
                if parent_id:
                    member_family["children"] = list(member_family.get("children") or []) + [parent_id]
                    parent = npc_life.load_or_create(db, parent_id)
                    parent_family = dict(parent.family)
                    parent_family["parents"] = list(parent_family.get("parents") or []) + [member_id]
                    parent.family = parent_family
                    npc_life.save(db, parent)
            elif role == "sibling":
                family.setdefault("siblings", []).append(member_id)
                member_family["siblings"] = list(member_family.get("siblings") or []) + [str(state.npc_id)]
            elif role == "partner":
                family["partner"] = member_id
                member_family["partner"] = str(state.npc_id)
            elif role == "child":
                family.setdefault("children", []).append(member_id)
                member_family["parents"] = list(member_family.get("parents") or []) + [str(state.npc_id)]
            elif role == "aunt":
                family.setdefault("extended", []).append(member_id)
                member_family["extended"] = list(member_family.get("extended") or []) + [str(state.npc_id)]
            elif role == "cousin":
                family.setdefault("extended", []).append(member_id)
                member_family["extended"] = list(member_family.get("extended") or []) + [str(state.npc_id)]
            member.family = member_family
            npc_life.save(db, member)
            ids.append(member_id)
            created.append({"role": role, "npc_id": member_id})
        if ids:
            generated[role] = ids
    family["generated"] = generated
    state.family = family
    if created:
        npc_life.remember_event(
            state, kind="relationship", content="Spent time with family.", day=now, importance=0.5, valence=0.4,
        )
    return {"created": created, "generated": generated}


def family_gathering(state: Any, relatives: Iterable[str], *, day: float) -> Dict[str, Any]:
    ensure_society(state)
    people = [person for person in dict.fromkeys(relatives) if person]
    for person in people:
        npc_life.apply_social_event(state, person, "chat", now=day, note="family gathering", entity_type="npc")
    family = dict(state.family)
    events = list(family.get("events") or [])
    events.append({"day": round(float(day), 3), "kind": "gathering", "people": people})
    family["events"] = events[-30:]
    state.family = family
    if people:
        npc_life.trigger_emotion(state, "affection", 0.2, reason="a family gathering", now=day)
        npc_life.remember_event(
            state, kind="social", content=f"Family gathering with {len(people)} relative(s).",
            day=day, participants=people, importance=0.55, valence=0.5,
        )
    return {"gathered": len(people)}


def daily_family(state: Any, day: float) -> Dict[str, Any]:
    ensure_society(state)
    family = dict(state.family or {})
    # keep relationship references valid
    for key in ("parents", "siblings", "children", "grandparents", "extended"):
        family[key] = [str(x) for x in (family.get(key) or []) if str(x) and str(x) != str(getattr(state, "npc_id", ""))]
    partner = family.get("partner")
    if partner == str(getattr(state, "npc_id", "")):
        partner = None
    family["partner"] = partner
    state.family = family
    relatives = (
        list(family.get("parents") or []) + list(family.get("siblings") or [])
        + ([family["partner"]] if family.get("partner") else []) + list(family.get("children") or [])
    )
    if not relatives:
        return {"gathered": 0}
    is_special = npc_life.is_holiday(int(day), state.identity or {}) or npc_life.is_weekend(int(day), state.routine or {})
    if is_special and _unit("family-gather", state.npc_id, int(day)) < 0.5:
        return family_gathering(state, relatives, day=day)
    return {"gathered": 0}


# ── Education and skills ───────────────────────────────────────────────

def learn_skill(state: Any, skill: str, amount: float) -> float:
    ensure_society(state)
    career = dict(state.career)
    skills = dict(career.get("skills") or {})
    skills[skill] = round(npc_life.clamp(float(skills.get(skill, 0.0)) + float(amount)), 4)
    career["skills"] = skills
    state.career = career
    return float(skills[skill])


def enrol(state: Any, programme: str, *, day: float) -> Dict[str, Any]:
    ensure_society(state)
    spec = EDUCATION_PROGRAMMES.get(programme)
    if spec is None:
        return {"enrolled": False, "reason": "unknown-programme"}
    education = dict(state.education)
    if education.get("programme"):
        return {"enrolled": False, "reason": "already-enrolled"}
    if not spend(state, float(spec["cost"]), day=day, reason=f"enrolled in {programme}"):
        return {"enrolled": False, "reason": "cannot-afford"}
    education["programme"] = programme
    education["institution"] = spec["institution"]
    education["progress"] = 0.0
    state.education = education
    _record(state, {"day": round(float(day), 3), "kind": "enrolled", "programme": programme})
    return {"enrolled": True, "programme": programme, "cost": spec["cost"]}


def study(state: Any, hours: float, *, day: float) -> Dict[str, Any]:
    ensure_society(state)
    education = dict(state.education)
    programme = education.get("programme")
    if not programme or hours <= 0:
        return {"studied": False}
    personality = state.personality or {}
    gain = 0.02 * hours * (0.5 + float(personality.get("intelligence", 0.5))) * (0.5 + float(personality.get("discipline", 0.5)))
    progress = round(min(1.0, float(education.get("progress", 0.0)) + gain), 4)
    education["progress"] = progress
    state.education = education
    learn_skill(state, str(EDUCATION_PROGRAMMES[programme]["skill"]), 0.02 * hours)
    graduated = graduate(state, day=day) if progress >= 1.0 else {"graduated": False}
    return {"studied": True, "progress": progress, "graduated": graduated.get("graduated", False)}


def graduate(state: Any, *, day: float) -> Dict[str, Any]:
    ensure_society(state)
    education = dict(state.education)
    programme = education.get("programme")
    if not programme:
        return {"graduated": False}
    spec = EDUCATION_PROGRAMMES[programme]
    education["certifications"] = list(education.get("certifications") or []) + [programme]
    education["level"] = spec["level"]
    education["programme"] = None
    education["progress"] = 0.0
    state.education = education
    career = dict(state.career)
    career["reputation"] = round(npc_life.clamp(float(career.get("reputation", 0.4)) + 0.1), 4)
    state.career = career
    npc_life.remember_event(
        state, kind="event", content=f"Graduated from the {programme} programme.", day=day,
        importance=0.75, valence=0.7,
    )
    npc_life.trigger_emotion(state, "happiness", 0.3, reason="graduating", now=day)
    _record(state, {"day": round(float(day), 3), "kind": "graduated", "programme": programme})
    return {"graduated": True, "programme": programme, "certifications": education["certifications"]}


def teach(teacher: Any, learner: Any, skill: str, *, day: float) -> Dict[str, Any]:
    ensure_society(teacher)
    ensure_society(learner)
    teacher_skill = float((teacher.career.get("skills") or {}).get(skill, 0.0))
    amount = round(0.05 * (0.5 + teacher_skill), 4)
    new_level = learn_skill(learner, skill, amount)
    npc_life.apply_social_event(teacher, str(learner.npc_id), "help", now=day, note=f"taught {skill}", entity_type="npc")
    npc_life.apply_social_event(learner, str(teacher.npc_id), "help", now=day, note=f"learned {skill}", entity_type="npc")
    npc_life.remember_event(
        teacher, kind="social", content=f"Taught {learner.name} some {skill}.", day=day,
        subject=str(learner.npc_id), participants=[str(learner.npc_id)], valence=0.5,
    )
    npc_life.remember_event(
        learner, kind="social", content=f"{teacher.name} taught me some {skill}.", day=day,
        subject=str(teacher.npc_id), participants=[str(teacher.npc_id)], valence=0.5,
    )
    return {"taught": True, "skill": skill, "amount": amount, "learner_level": new_level}


# ── Business ownership ─────────────────────────────────────────────────

def open_business(
    state: Any,
    *,
    name: str,
    kind: str = "shop",
    day: float,
    capital: float = 80.0,
) -> Dict[str, Any]:
    ensure_society(state)
    if wallet_balance(state) < _money(capital):
        return {"opened": False, "reason": "insufficient-capital"}
    spend(state, capital, day=day, reason=f"opened {name}")
    career = dict(state.career)
    career["business"] = {
        "name": name,
        "kind": kind,
        "opened_day": round(float(day), 3),
        "employees": [],
        "stock": 10,
        "price_index": 1.0,
        "reputation": 0.5,
        "revenue_total": 0.0,
        "loss_streak": 0,
        "history": [],
    }
    career["status"] = "business_owner"
    state.career = career
    npc_life.remember_event(
        state, kind="event", content=f"Opened {name}.", day=day, importance=0.8, valence=0.7,
    )
    npc_life.trigger_emotion(state, "excitement", 0.4, reason="opening a business", now=day)
    _record(state, {"day": round(float(day), 3), "kind": "business_opened", "name": name})
    return {"opened": True, "name": name, "capital": _money(capital)}


def hire_employee(owner: Any, employee: Any, *, day: float, salary: Optional[float] = None) -> Dict[str, Any]:
    ensure_society(owner)
    ensure_society(employee)
    career = dict(owner.career)
    business = dict(career.get("business") or {})
    if not business:
        return {"hired": False, "reason": "no-business"}
    employees = list(business.get("employees") or [])
    wage = _money(salary if salary is not None else 40.0)
    if any(entry.get("npc_id") == employee.npc_id for entry in employees):
        return {"hired": False, "reason": "already-employed"}
    employees.append({"npc_id": str(employee.npc_id), "salary": wage, "hired_day": round(float(day), 3)})
    business["employees"] = employees
    career["business"] = business
    owner.career = career
    employee_career = dict(employee.career)
    employee_career["employer_id"] = str(owner.npc_id)
    employee_career["workplace"] = str(business.get("kind", "shop"))
    employee_career["salary_per_day"] = wage
    employee_career["status"] = "employed"
    employee.career = employee_career
    employee_finances = dict(employee.finances)
    employee_finances["salary_per_day"] = wage
    employee.finances = employee_finances
    npc_life.apply_social_event(owner, str(employee.npc_id), "work_together", now=day, note="hired them")
    npc_life.apply_social_event(employee, str(owner.npc_id), "work_together", now=day, note="got hired")
    return {"hired": True, "npc_id": str(employee.npc_id), "salary": wage}


def set_business_price(state: Any, price_index: float) -> Dict[str, Any]:
    ensure_society(state)
    career = dict(state.career)
    business = dict(career.get("business") or {})
    if not business:
        return {"updated": False}
    business["price_index"] = round(npc_life.clamp(price_index, 0.6, 1.8), 3)
    career["business"] = business
    state.career = career
    return {"updated": True, "price_index": business["price_index"]}


def _district_demand_modifier(state: Any, day: float, db: Any = None) -> float:
    """Compute district-based demand modifier for NPC businesses.
    Businesses in growing, attractive districts have higher demand."""
    from .. import database

    district_id = (state.housing or {}).get("place") or ""
    if not district_id:
        return 1.0
    
    dist = None
    if db is not None:
        try:
            dist = db.query(database.CityDistrict).filter_by(destination_id=district_id).first()
        except Exception:
            return 1.0
    
    if dist is None:
        # Fallback: use state-held district info
        district_name = district_id.split(":")[-1] if ":" in str(district_id) else str(district_id)
        # Estimate based on housing place
        place_map = {"orvyne-lane": 1.1, "food-markets": 1.0, "botanical-gardens": 1.05, "art-galleries": 1.05, "apartment-towers": 1.0}
        return place_map.get(district_name, 1.0)
    
    attractiveness = float(dist.attractiveness or 0.0)
    population = int(dist.population or 0)
    level = int(dist.development_level or 1)
    
    # Growing districts: more demand
    growth_factor = 1.0 + max(0, population - 100) * 0.002
    # Attractive districts: more demand
    attractiveness_factor = 1.0 + attractiveness * 0.3
    # More developed districts: more demand
    development_factor = 1.0 + (level - 1) * 0.1
    
    return npc_life.clamp(growth_factor * attractiveness_factor * development_factor, 0.7, 1.5)


def business_day(state: Any, day: float, *, demand_boost: float = 0.0, db: Any = None) -> Dict[str, Any]:
    ensure_society(state)
    career = dict(state.career)
    business = dict(career.get("business") or {})
    if not business:
        return {"operated": False}
    restock_outcome: Optional[Dict[str, Any]] = None
    capacity = float(business.get("capacity", 1.0))
    target_stock = max(3, int(round(8.0 * max(1.0, capacity))))
    if int(business.get("stock", 0)) < target_stock:
        from . import enterprise as npc_enterprise
        restock_outcome = npc_enterprise.restock_business(
            state,
            units=target_stock - int(business.get("stock", 0)),
            day=day,
        )
        career = dict(state.career)
        business = dict(career.get("business") or {})
        if not business:
            return {"operated": False, "restock": restock_outcome}
    reputation = float(business.get("reputation", 0.5))
    price_index = float(business.get("price_index", 1.0))
    market = (state.finances or {}).get("market") or {}
    market_index = float(market.get("index", 1.0))
    stock = int(business.get("stock", 10))
    district_modifier = _district_demand_modifier(state, day, db=db)
    demand = npc_life.clamp(
        0.5 + reputation * 0.5 - (price_index - 1.0) * 0.6
        + 0.2 * _unit("demand", state.npc_id, int(day))
        + 0.1 * float(demand_boost)
        + 0.1 * float(district_modifier - 1.0)
    ) * market_index
    customers = max(0, min(stock, int(round(demand * 10.0 * capacity))))
    revenue = round(customers * 2.0 * price_index, 2)
    business["stock"] = stock - customers
    wages = sum(_money(entry.get("salary")) * 0.5 for entry in business.get("employees") or [])
    restock_cost = float((restock_outcome or {}).get("cost") or 0.0)
    expenses = round(wages + 4.0 + restock_cost, 2)
    earn(state, revenue, day=day, reason=f"{business.get('name')} revenue")
    spend(state, expenses, day=day, reason=f"{business.get('name')} costs", allow_debt=True)
    profit = round(revenue - expenses, 2)
    business["revenue_total"] = round(float(business.get("revenue_total", 0.0)) + revenue, 2)
    business["reputation"] = round(npc_life.clamp(reputation + (0.01 if profit > 0 else -0.02)), 4)
    business["loss_streak"] = 0 if profit > 0 else int(business.get("loss_streak", 0)) + 1
    career["business"] = business
    state.career = career
    closed = False
    if int(business["loss_streak"]) >= 5:
        close_business(state, day=day, reason="sustained losses")
        closed = True
    return {
        "operated": True, "customers": customers, "stock": business["stock"],
        "revenue": revenue, "expenses": expenses, "profit": profit, "closed": closed,
        "restock": restock_outcome,
    }


def close_business(state: Any, *, day: float, reason: str = "decision", employee_states: Sequence[Any] = ()) -> Dict[str, Any]:
    ensure_society(state)
    career = dict(state.career)
    business = dict(career.get("business") or {})
    if not business:
        return {"closed": False, "reason": "no-business"}
    day_index = int(day)
    history = list(business.get("history") or [])
    if any(h.get("kind") == "closed" and int(h.get("day", -1)) == day_index and h.get("reason") == reason for h in history):
        return {"closed": False, "idempotent": True, "name": business.get("name")}
    released: List[str] = []
    for employee in employee_states:
        employee_career = dict(employee.career or {})
        if employee_career.get("employer_id") != str(state.npc_id):
            continue
        employee_career["status"] = "unemployed"
        employee_career["employer_id"] = None
        employee_career["salary_per_day"] = 0.0
        emp_fin = dict(employee.finances or {})
        emp_fin["salary_per_day"] = 0.0
        employee.finances = emp_fin
        employee.career = employee_career
        released.append(str(employee.npc_id))
    history.append({"day": round(float(day), 3), "kind": "closed", "reason": reason, "released": released})
    business["history"] = history[-20:]
    business["closed_day"] = round(float(day), 3)
    career["business"] = None
    career["status"] = "unemployed"
    career["salary_per_day"] = 0.0
    state.career = career
    finances = dict(state.finances)
    finances["salary_per_day"] = 0.0
    state.finances = finances
    npc_life.remember_event(
        state, kind="event", content=f"Closed {business.get('name')} ({reason}).", day=day,
        importance=0.75, valence=-0.5,
    )
    _record(state, {"day": round(float(day), 3), "kind": "business_closed", "name": business.get("name")})
    return {"closed": True, "name": business.get("name"), "released_employees": released}


def sell_business(owner: Any, buyer: Any, *, day: float, price: float = 200.0) -> Dict[str, Any]:
    ensure_society(owner)
    ensure_society(buyer)
    if str(getattr(owner, "npc_id", "")) == str(getattr(buyer, "npc_id", "")):
        return {"sold": False, "reason": "same-person"}
    owner_career = dict(owner.career)
    business = dict(owner_career.get("business") or {})
    if not business:
        return {"sold": False, "reason": "no-business"}
    buyer_career = dict(buyer.career)
    if buyer_career.get("business"):
        return {"sold": False, "reason": "buyer-already-owns-business"}
    day_index = int(day)
    history = list(business.get("history") or [])
    if any(h.get("kind") == "sold" and int(h.get("day", -1)) == day_index and h.get("to") == str(getattr(buyer, "npc_id", "")) for h in history):
        return {"sold": False, "idempotent": True, "name": business.get("name")}
    if not transfer(buyer, owner, price, day=day, reason=f"bought {business.get('name')}"):
        return {"sold": False, "reason": "buyer-cannot-afford"}
    owner_career["business"] = None
    owner_career["status"] = "unemployed"
    owner.career = owner_career
    sold = dict(business)
    sold["owner_id"] = str(getattr(buyer, "npc_id", ""))
    history = list(sold.get("history") or [])
    history.append({"day": round(float(day), 3), "kind": "sold", "from": str(getattr(owner, "npc_id", "")), "to": str(getattr(buyer, "npc_id", "")), "price": _money(price)})
    sold["history"] = history[-20:]
    buyer_career["business"] = sold
    buyer_career["status"] = "business_owner"
    buyer.career = buyer_career
    _record(owner, {"day": round(float(day), 3), "kind": "business_sold", "name": business.get("name"), "to": str(getattr(buyer, "npc_id", ""))})
    _record(buyer, {"day": round(float(day), 3), "kind": "business_bought", "name": business.get("name"), "from": str(getattr(owner, "npc_id", ""))})
    return {"sold": True, "name": business.get("name"), "price": _money(price)}


def inherit_business(heir: Any, predecessor: Any, *, day: float) -> Dict[str, Any]:
    ensure_society(heir)
    ensure_society(predecessor)
    predecessor_career = dict(predecessor.career)
    business = dict(predecessor_career.get("business") or {})
    if not business:
        return {"inherited": False, "reason": "no-business"}
    if str(getattr(heir, "npc_id", "")) == str(getattr(predecessor, "npc_id", "")):
        return {"inherited": False, "reason": "same-person"}
    heir_career = dict(heir.career)
    existing = dict(heir_career.get("business") or {})
    if existing:
        return {"inherited": False, "reason": "already-owned", "name": business.get("name")}
    # Transfer ownership atomically in state: remove from predecessor first.
    predecessor_career["business"] = None
    if str(predecessor_career.get("status") or "") == "business_owner":
        predecessor_career["status"] = "retired" if _stage_for_age(age_years(predecessor, day)) == "older_adult" else "unemployed"
    predecessor.career = predecessor_career

    inherited = dict(business)
    inherited["owner_id"] = str(getattr(heir, "npc_id", ""))
    inherited["inherited_from"] = str(getattr(predecessor, "npc_id", ""))
    inherited["inherited_day"] = round(float(day), 3)
    history = list(inherited.get("history") or [])
    event = {"day": round(float(day), 3), "kind": "inherited", "from": str(getattr(predecessor, "npc_id", "")), "to": str(getattr(heir, "npc_id", ""))}
    if not any(h.get("kind") == "inherited" and int(h.get("day", -1)) == int(day) and h.get("from") == event["from"] and h.get("to") == event["to"] for h in history):
        history.append(event)
    inherited["history"] = history[-20:]
    heir_career["business"] = inherited
    heir_career["status"] = "business_owner"
    heir.career = heir_career
    npc_life.remember_event(
        heir, kind="event", content=f"Inherited {inherited.get('name')}.", day=day, importance=0.8, valence=0.5,
    )
    _record(heir, {"day": round(float(day), 3), "kind": "business_inherited", "name": inherited.get("name"), "from": str(getattr(predecessor, "npc_id", ""))})
    _record(predecessor, {"day": round(float(day), 3), "kind": "business_bequeathed", "name": inherited.get("name"), "to": str(getattr(heir, "npc_id", ""))})
    return {"inherited": True, "name": inherited.get("name"), "from": str(getattr(predecessor, "npc_id", "")), "to": str(getattr(heir, "npc_id", ""))}


# ── Subsystem accessors (lazy to avoid import cycles) ──────────────────

def _work() -> Any:
    from . import work
    return work


def _economy() -> Any:
    from . import economy
    return economy


def _domestic() -> Any:
    from . import domestic
    return domestic


# ── Inspection ─────────────────────────────────────────────────────────

def society_payload(state: Any, *, now: float = 0.0) -> Dict[str, Any]:
    ensure_society(state)
    family = state.family or {}
    return {
        "npc_id": str(state.npc_id),
        "career": dict(state.career or {}),
        "finances": {
            **{key: value for key, value in (state.finances or {}).items() if key != "transactions"},
            "recent_transactions": list((state.finances or {}).get("transactions") or [])[-5:],
        },
        "housing": dict(state.housing or {}),
        "family": {
            **family,
            "age_years": round(age_years(state, now), 2) if now else None,
        },
        "education": dict(state.education or {}),
        "financial_pressure": financial_pressure(state),
        "net_worth": _economy().net_worth(state),
        "wealth_band": _economy().wealth_band(state),
        "stability": _economy().financial_stability(state),
        "career_satisfaction": _work().career_satisfaction(state),
        "workplace_reputation": _work().workplace_reputation(state),
        "household": _domestic().household_members(state),
        "attachment": _domestic().neighbourhood_attachment(state),
    }


__all__ = [
    "CHILD_AGE", "DAYS_PER_YEAR", "EDUCATION_PROGRAMMES", "OCCUPATION_PROFILES", "RETIREMENT_AGE", "age_years",
    "apply_for_job", "business_day", "career_day", "close_business", "demote", "dismiss", "earn", "enrol",
    "ensure_society", "family_gathering", "family_member_id", "financial_pressure", "graduate", "haggled_price",
    "hire_employee", "inherit_business", "job_postings", "learn_skill", "life_stage", "open_business", "promote",
    "purchase", "repay_loan", "resign", "retire", "seed_family", "sell_business", "set_business_price", "settle_day",
    "society_day", "society_payload", "spend", "study", "take_loan", "teach", "transfer", "wallet_balance",
    "work_shift",
]
