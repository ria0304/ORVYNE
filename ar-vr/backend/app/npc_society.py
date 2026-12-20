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

import hashlib
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import npc_life

DAYS_PER_YEAR = 28
MAX_TRANSACTIONS = 40
MAX_HISTORY = 60
CHILD_AGE = 18
RETIREMENT_AGE = 65
TITLE_LADDER: Tuple[str, ...] = ("Assistant", "Specialist", "Senior", "Lead", "Master")

OCCUPATION_PROFILES: Dict[str, Dict[str, Any]] = {
    "shopkeeper": {"salary": 95.0, "workplace": "boutique", "skills": ("retail", "stock"), "title": "Shopkeeper"},
    "vendor": {"salary": 80.0, "workplace": "market", "skills": ("sales", "haggling"), "title": "Vendor"},
    "barista": {"salary": 75.0, "workplace": "cafe", "skills": ("service", "coffee"), "title": "Barista"},
    "gallery host": {"salary": 85.0, "workplace": "studio", "skills": ("hosting", "curation"), "title": "Gallery host"},
    "student": {"salary": 25.0, "workplace": "school", "skills": ("study", "research"), "title": "Student"},
    "designer": {"salary": 100.0, "workplace": "studio", "skills": ("design", "craft"), "title": "Designer"},
    "collector": {"salary": 60.0, "workplace": "market", "skills": ("appraisal", "haggling"), "title": "Collector"},
    "visitor": {"salary": 40.0, "workplace": "plaza", "skills": ("wandering", "chatting"), "title": "Visitor"},
    "artist": {"salary": 70.0, "workplace": "studio", "skills": ("painting", "craft"), "title": "Artist"},
    "gardener": {"salary": 65.0, "workplace": "garden", "skills": ("botany", "patience"), "title": "Gardener"},
    "musician": {"salary": 72.0, "workplace": "plaza", "skills": ("music", "performance"), "title": "Musician"},
    "host": {"salary": 68.0, "workplace": "cafe", "skills": ("hosting", "listening"), "title": "Host"},
    "teacher": {"salary": 90.0, "workplace": "school", "skills": ("teaching", "research"), "title": "Teacher"},
    "mechanic": {"salary": 88.0, "workplace": "market", "skills": ("repair", "tools"), "title": "Mechanic"},
    "writer": {"salary": 62.0, "workplace": "studio", "skills": ("writing", "research"), "title": "Writer"},
    "engineer": {"salary": 110.0, "workplace": "studio", "skills": ("build", "math"), "title": "Engineer"},
    "resident": {"salary": 55.0, "workplace": "plaza", "skills": ("neighbouring",), "title": "Resident"},
}
DEFAULT_PROFILE = OCCUPATION_PROFILES["resident"]

EDUCATION_PROGRAMMES: Dict[str, Dict[str, Any]] = {
    "certificate": {"cost": 30.0, "institution": "studio", "skill": "craft", "level": "certificate"},
    "vocational": {"cost": 60.0, "institution": "school", "skill": "trade", "level": "vocational"},
    "university": {"cost": 150.0, "institution": "school", "skill": "research", "level": "university"},
}


# ── Helpers ──────────────────────────────────────────────────────────────

def _seed(*parts: Any) -> int:
    digest = hashlib.sha256("|".join(str(part) for part in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def _unit(*parts: Any) -> float:
    return (_seed(*parts) % 1_000_000) / 1_000_000.0


def _pick(options: Sequence[Any], seed: int) -> Any:
    return options[seed % len(options)] if options else None


def _money(value: Any) -> float:
    return round(max(0.0, float(value or 0.0)), 2)


def _record(state: Any, entry: Dict[str, Any]) -> None:
    history = list(state.history or [])
    history.append(entry)
    state.history = history[-MAX_HISTORY:]


def _log(finances: Dict[str, Any], entry: Dict[str, Any]) -> None:
    transactions = list(finances.get("transactions") or [])
    transactions.append(entry)
    finances["transactions"] = transactions[-MAX_TRANSACTIONS:]


def _profile(occupation: str) -> Dict[str, Any]:
    return OCCUPATION_PROFILES.get(occupation, DEFAULT_PROFILE)


def _salary_for(occupation: str, level: int) -> float:
    return round(float(_profile(occupation)["salary"]) * (1.0 + 0.2 * (max(1, int(level)) - 1)), 2)


def _stage_for_age(age: float) -> str:
    if age < CHILD_AGE:
        return "child"
    if age < RETIREMENT_AGE:
        return "adult"
    return "older_adult"


# ── Initialisation ─────────────────────────────────────────────────────

def ensure_society(state: Any) -> None:
    """Lazily create the social circumstances for an NPC (idempotent)."""
    if not state.housing:
        state.housing = _default_housing(state)
    if not state.career:
        state.career = _default_career(state)
    if not state.education:
        state.education = _default_education(state)
    if not state.family:
        state.family = _default_family(state)
    if not state.finances:
        state.finances = _default_finances(state)


def _default_housing(state: Any) -> Dict[str, Any]:
    npc_id = str(state.npc_id)
    identity = state.identity or {}
    place = str(identity.get("home_place") or state.home_place or "plaza")
    owned = _unit("housing-owned", npc_id) < 0.35
    rent = 0.0 if owned else round(12.0 + 18.0 * _unit("housing-rent", npc_id), 2)
    return {
        "type": "owned" if owned else "rented",
        "place": place,
        "rent_per_day": rent,
        "roommates": [],
        "household_size": 1,
        "condition": round(0.6 + 0.3 * _unit("housing-condition", npc_id), 3),
        "moved_in_day": 0,
        "history": [],
    }


def _default_career(state: Any) -> Dict[str, Any]:
    npc_id = str(state.npc_id)
    personality = state.personality or {}
    identity = state.identity or {}
    occupation = str(identity.get("occupation") or "resident")
    profile = _profile(occupation)
    level = 1 + _seed("career-level", npc_id) % 2
    skills = {
        skill: round(0.25 + 0.5 * _unit("career-skill", npc_id, skill), 3)
        for skill in profile["skills"]
    }
    ambition = "own a business" if float(personality.get("ambition", 0.5)) > 0.7 else (
        "master the craft" if float(personality.get("curiosity", 0.5)) > 0.6 else "steady work"
    )
    return {
        "occupation": occupation,
        "workplace": profile["workplace"],
        "title": f"{TITLE_LADDER[level - 1]} {profile['title']}",
        "level": level,
        "salary_per_day": _salary_for(occupation, level),
        "experience": 0.0,
        "performance": 0.5,
        "reputation": 0.4,
        "status": "employed",
        "employer_id": None,
        "contract": {
            "type": "full_time",
            "started_day": 0,
            "hours": [float(identity.get("work_start", 9.0)), float(identity.get("work_end", 17.0))],
        },
        "skills": skills,
        "ambition": ambition,
        "business": None,
        "history": [],
    }


def _default_education(state: Any) -> Dict[str, Any]:
    personality = state.personality or {}
    intelligence = float(personality.get("intelligence", 0.5))
    ambition = float(personality.get("ambition", 0.5))
    discipline = float(personality.get("discipline", 0.5))
    if intelligence > 0.66 or ambition > 0.7:
        level = "university"
    elif discipline > 0.5:
        level = "vocational"
    else:
        level = "secondary"
    return {
        "level": level,
        "institution": "school",
        "programme": None,
        "progress": 0.0,
        "certifications": [],
        "learning_goals": [],
    }


def _default_family(state: Any) -> Dict[str, Any]:
    npc_id = str(state.npc_id)
    age = 22 + int(30 * _unit("family-age", npc_id))
    birth_day = -round(float(age) * DAYS_PER_YEAR, 2)
    return {
        "birth_day": birth_day,
        "life_stage": _stage_for_age(float(age)),
        "parents": [],
        "siblings": [],
        "partner": None,
        "children": [],
        "generated": {},
        "events": [],
        "traditions": [
            _pick(["birthday dinner", "weekend walk", "shared breakfast", "holiday visit"], _seed("tradition", npc_id)),
        ],
    }


def _default_finances(state: Any) -> Dict[str, Any]:
    npc_id = str(state.npc_id)
    personality = state.personality or {}
    housing = state.housing or {}
    career = state.career or {}
    discipline = float(personality.get("discipline", 0.5))
    impulsiveness = float(personality.get("impulsiveness", 0.5))
    budget_style = "careful" if discipline > 0.66 else ("spontaneous" if impulsiveness > 0.6 else "balanced")
    sensitivity = round(0.2 + 0.6 * (1.0 - impulsiveness), 3)
    return {
        "wallet": round(30.0 + 170.0 * _unit("wallet", npc_id), 2),
        "savings": round(200.0 * _unit("savings", npc_id), 2),
        "debt": 0.0,
        "pending_wages": 0.0,
        "pension_per_day": 0.0,
        "rent_per_day": _money(housing.get("rent_per_day", 0.0)),
        "utilities_per_day": round(3.0 + 4.0 * _unit("utilities", npc_id), 2),
        "food_per_day": round(6.0 + 6.0 * _unit("food", npc_id), 2),
        "transport_per_day": round(1.0 + 4.0 * _unit("transport", npc_id), 2),
        "entertainment_per_day": round(2.0 + 6.0 * _unit("entertainment", npc_id), 2),
        "income_total": 0.0,
        "expenses_total": 0.0,
        "budget_style": budget_style,
        "price_sensitivity": sensitivity,
        "transactions": [],
        "last_settled_day": 0,
        "salary_per_day": _money(career.get("salary_per_day", 0.0)),
    }


# ── Money primitives (atomic, non-duplicating) ────────────────────────

def wallet_balance(state: Any) -> float:
    ensure_society(state)
    return _money((state.finances or {}).get("wallet", 0.0))


def earn(state: Any, amount: float, *, day: float, reason: str = "income") -> float:
    ensure_society(state)
    finances = dict(state.finances)
    value = _money(amount)
    finances["wallet"] = round(_money(finances.get("wallet")) + value, 2)
    finances["income_total"] = round(float(finances.get("income_total", 0.0)) + value, 2)
    _log(finances, {"day": round(float(day), 3), "kind": "income", "amount": value,
                    "reason": reason, "balance": finances["wallet"]})
    state.finances = finances
    return float(finances["wallet"])


def spend(state: Any, amount: float, *, day: float, reason: str = "expense", allow_debt: bool = False) -> bool:
    ensure_society(state)
    finances = dict(state.finances)
    value = _money(amount)
    wallet = _money(finances.get("wallet"))
    if wallet >= value:
        finances["wallet"] = round(wallet - value, 2)
        finances["expenses_total"] = round(float(finances.get("expenses_total", 0.0)) + value, 2)
        _log(finances, {"day": round(float(day), 3), "kind": "expense", "amount": value,
                        "reason": reason, "balance": finances["wallet"]})
        state.finances = finances
        return True
    if allow_debt:
        shortfall = round(value - wallet, 2)
        finances["wallet"] = 0.0
        finances["debt"] = round(float(finances.get("debt", 0.0)) + shortfall, 2)
        finances["expenses_total"] = round(float(finances.get("expenses_total", 0.0)) + value, 2)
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
    if value <= 0.0 or wallet_balance(payer) < value:
        return False
    if not spend(payer, value, day=day, reason=reason):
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
    wages = round(float(career.get("salary_per_day", 0.0)) * hours / 8.0, 2)
    state.career = career
    finances = dict(state.finances)
    finances["pending_wages"] = round(float(finances.get("pending_wages", 0.0)) + wages, 2)
    state.finances = finances
    result: Dict[str, Any] = {"worked": True, "wages": wages, "performance": career["performance"]}
    if float(career["experience"]) >= int(career.get("level", 1)) * 3.0 and performance >= 0.65:
        result["promotion"] = promote(state, day=day)
    return result


def promote(state: Any, *, day: float) -> Dict[str, Any]:
    ensure_society(state)
    career = dict(state.career)
    level = int(career.get("level", 1))
    if level >= len(TITLE_LADDER):
        return {"promoted": False, "reason": "top-level"}
    occupation = str(career.get("occupation", "resident"))
    career["level"] = level + 1
    career["salary_per_day"] = _salary_for(occupation, level + 1)
    career["title"] = f"{TITLE_LADDER[level]} {_profile(occupation)['title']}"
    career["experience"] = 0.0
    history = list(career.get("history") or [])
    history.append({"day": round(float(day), 3), "kind": "promotion", "level": level + 1})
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
    if career.get("status") != "employed":
        return {"resigned": False}
    previous = career.get("occupation")
    career["status"] = "unemployed"
    career["salary_per_day"] = 0.0
    history = list(career.get("history") or [])
    history.append({"day": round(float(day), 3), "kind": "resignation", "from": previous})
    career["history"] = history[-20:]
    state.career = career
    finances = dict(state.finances)
    finances["salary_per_day"] = 0.0
    state.finances = finances
    npc_life.remember_event(state, kind="event", content=f"Left the job as {previous}.", day=day, valence=-0.2)
    return {"resigned": True, "previous": previous}


def dismiss(state: Any, *, day: float, reason: str = "performance") -> Dict[str, Any]:
    ensure_society(state)
    career = dict(state.career)
    if career.get("status") != "employed":
        return {"dismissed": False}
    career["status"] = "unemployed"
    career["salary_per_day"] = 0.0
    history = list(career.get("history") or [])
    history.append({"day": round(float(day), 3), "kind": "dismissal", "reason": reason})
    career["history"] = history[-20:]
    state.career = career
    finances = dict(state.finances)
    finances["salary_per_day"] = 0.0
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
    career = state.career or {}
    interview = (
        0.40 * float(posting.get("fit", 0.0))
        + 0.30 * float(personality.get("confidence", 0.5))
        + 0.20 * float(career.get("reputation", 0.4))
        + 0.10 * float(personality.get("honesty", 0.5))
        - 0.20 * float(emotions.get("anxiety", 0.0))
    )
    hired = interview >= 0.5
    if hired:
        updated = dict(career)
        updated.update({
            "occupation": posting["occupation"],
            "workplace": posting["workplace"],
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
        state.finances = finances
        npc_life.trigger_emotion(state, "happiness", 0.3, reason="getting a new job", now=day)
        npc_life.remember_event(
            state, kind="event", content=f"Was hired as {updated['title']}.", day=day, importance=0.7, valence=0.7,
        )
    else:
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
    if int(day) % 7 == int(identity.get("weekly_day_off", 0)):
        return {"worked": False, "day_off": True}
    return work_shift(state, hours, day=day)


# ── Daily settlement ───────────────────────────────────────────────────

def settle_day(state: Any, day: float) -> Dict[str, Any]:
    """Pay wages and living costs once for a game day (idempotent per day)."""
    ensure_society(state)
    finances = dict(state.finances)
    day_index = int(day)
    if day_index <= int(finances.get("last_settled_day", 0)):
        return {"settled": False, "day": day_index}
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


def society_day(state: Any, now: float) -> Dict[str, Any]:
    """One simulated day of society: career, money, study, family, home.

    Suitable as the ``daily_hook`` for ``npc_life.simulate``. Every sub-step is
    idempotent for a given day where it matters (settlement is keyed on the day).
    """
    day = float(now)
    ensure_society(state)
    finances = dict(state.finances)
    if int(day) <= int(finances.get("last_society_day", 0)):
        return {"day": int(day), "skipped": True}
    outcome: Dict[str, Any] = {"day": int(day)}
    outcome["career"] = career_day(state, day)
    outcome["settlement"] = settle_day(state, day)
    outcome["home"] = maintain_home(state)
    outcome["education"] = study(state, 1.5, day=day)
    outcome["family"] = daily_family(state, day)
    outcome["business"] = business_day(state, day)
    stage = life_stage(state, day)
    if stage.get("changed"):
        outcome["life_stage"] = stage
    finances = dict(state.finances)
    finances["last_society_day"] = int(day)
    state.finances = finances
    return outcome


# ── Housing ────────────────────────────────────────────────────────────

def move_home(state: Any, place: str, *, day: float, owned: bool = False, rent_per_day: Optional[float] = None) -> Dict[str, Any]:
    ensure_society(state)
    housing = dict(state.housing)
    old_place = str(housing.get("place"))
    old_roommates = list(housing.get("roommates") or [])
    rent = 0.0 if owned else _money(rent_per_day if rent_per_day is not None else housing.get("rent_per_day", 20.0))
    history = list(housing.get("history") or [])
    history.append({"day": round(float(day), 3), "from": old_place, "to": place, "owned": owned})
    housing.update({
        "place": place, "type": "owned" if owned else "rented",
        "rent_per_day": rent, "moved_in_day": int(day),
        "roommates": [], "household_size": 1, "history": history[-20:],
    })
    state.housing = housing
    state.home_place = place
    finances = dict(state.finances)
    finances["rent_per_day"] = rent
    state.finances = finances
    npc_life.remember_event(
        state, kind="location", content=f"Moved to a new home at {place}.", day=day,
        importance=0.7, valence=0.4,
    )
    _record(state, {"day": round(float(day), 3), "kind": "moved_home", "from": old_place, "to": place})
    return {"moved": True, "from": old_place, "to": place, "former_roommates": old_roommates}


def add_roommate(state: Any, other_id: str, *, day: float) -> Dict[str, Any]:
    ensure_society(state)
    housing = dict(state.housing)
    roommates = list(housing.get("roommates") or [])
    if other_id not in roommates:
        roommates.append(other_id)
    housing["roommates"] = roommates
    housing["household_size"] = len(roommates) + 1
    state.housing = housing
    npc_life.apply_social_event(state, other_id, "chat", now=day, note="became roommates", entity_type="npc")
    _record(state, {"day": round(float(day), 3), "kind": "roommate_added", "npc_id": other_id})
    return {"roommates": roommates, "household_size": housing["household_size"]}


def remove_roommate(state: Any, other_id: str, *, day: float) -> Dict[str, Any]:
    ensure_society(state)
    housing = dict(state.housing)
    roommates = [person for person in (housing.get("roommates") or []) if person != other_id]
    housing["roommates"] = roommates
    housing["household_size"] = len(roommates) + 1
    state.housing = housing
    _record(state, {"day": round(float(day), 3), "kind": "roommate_removed", "npc_id": other_id})
    return {"roommates": roommates, "household_size": housing["household_size"]}


def maintain_home(state: Any, days: float = 1.0) -> Dict[str, Any]:
    ensure_society(state)
    housing = dict(state.housing)
    occupants = 1 + len(housing.get("roommates") or [])
    condition = npc_life.clamp(float(housing.get("condition", 0.8)) - 0.01 * max(0.0, days) * (1.0 + 0.2 * occupants))
    repaired = False
    if condition < 0.35 and spend(state, 20.0, day=float(state.simulated_until or 0.0), reason="home repair"):
        condition = 0.8
        repaired = True
    housing["condition"] = round(condition, 4)
    state.housing = housing
    return {"condition": housing["condition"], "repaired": repaired}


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
    for key in ("parents", "siblings", "children"):
        family[key] = list(family.get(key) or [])
    generated = dict(family.get("generated") or {})
    seed = _seed("family", state.npc_id)
    wanted: List[Tuple[str, int]] = [
        ("parent", 2),
        ("sibling", 1 if seed % 2 else 0),
        ("partner", 1 if seed % 3 else 0),
        ("child", 1 if seed % 4 == 0 else 0),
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
            elif role == "sibling":
                family.setdefault("siblings", []).append(member_id)
                member_family["siblings"] = list(member_family.get("siblings") or []) + [str(state.npc_id)]
            elif role == "partner":
                family["partner"] = member_id
                member_family["partner"] = str(state.npc_id)
            elif role == "child":
                family.setdefault("children", []).append(member_id)
                member_family["parents"] = list(member_family.get("parents") or []) + [str(state.npc_id)]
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
    family = state.family or {}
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


def business_day(state: Any, day: float) -> Dict[str, Any]:
    ensure_society(state)
    career = dict(state.career)
    business = dict(career.get("business") or {})
    if not business:
        return {"operated": False}
    reputation = float(business.get("reputation", 0.5))
    price_index = float(business.get("price_index", 1.0))
    demand = npc_life.clamp(
        0.5 + reputation * 0.5 - (price_index - 1.0) * 0.6 + 0.2 * _unit("demand", state.npc_id, int(day))
    )
    revenue = round(demand * 20.0 * price_index, 2)
    wages = sum(_money(entry.get("salary")) * 0.5 for entry in business.get("employees") or [])
    expenses = round(wages + 4.0, 2)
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
    return {"operated": True, "revenue": revenue, "expenses": expenses, "profit": profit, "closed": closed}


def close_business(state: Any, *, day: float, reason: str = "decision", employee_states: Sequence[Any] = ()) -> Dict[str, Any]:
    ensure_society(state)
    career = dict(state.career)
    business = dict(career.get("business") or {})
    if not business:
        return {"closed": False}
    released: List[str] = []
    for employee in employee_states:
        employee_career = dict(employee.career or {})
        if employee_career.get("employer_id") != str(state.npc_id):
            continue
        employee_career["status"] = "unemployed"
        employee_career["employer_id"] = None
        employee_career["salary_per_day"] = 0.0
        employee.career = employee_career
        released.append(str(employee.npc_id))
    history = list(business.get("history") or [])
    history.append({"day": round(float(day), 3), "kind": "closed", "reason": reason, "released": released})
    business["history"] = history[-20:]
    business["closed_day"] = round(float(day), 3)
    career["business"] = None
    career["status"] = "unemployed"
    state.career = career
    npc_life.remember_event(
        state, kind="event", content=f"Closed {business.get('name')} ({reason}).", day=day,
        importance=0.75, valence=-0.5,
    )
    _record(state, {"day": round(float(day), 3), "kind": "business_closed", "name": business.get("name")})
    return {"closed": True, "name": business.get("name"), "released_employees": released}


def sell_business(owner: Any, buyer: Any, *, day: float, price: float = 200.0) -> Dict[str, Any]:
    ensure_society(owner)
    ensure_society(buyer)
    owner_career = dict(owner.career)
    business = dict(owner_career.get("business") or {})
    if not business:
        return {"sold": False, "reason": "no-business"}
    if not transfer(buyer, owner, price, day=day, reason=f"bought {business.get('name')}"):
        return {"sold": False, "reason": "buyer-cannot-afford"}
    buyer_career = dict(buyer.career)
    buyer_career["business"] = business
    buyer_career["status"] = "business_owner"
    buyer.career = buyer_career
    owner_career["business"] = None
    owner_career["status"] = "unemployed"
    owner.career = owner_career
    _record(owner, {"day": round(float(day), 3), "kind": "business_sold", "name": business.get("name")})
    _record(buyer, {"day": round(float(day), 3), "kind": "business_bought", "name": business.get("name")})
    return {"sold": True, "name": business.get("name"), "price": _money(price)}


def inherit_business(heir: Any, predecessor: Any, *, day: float) -> Dict[str, Any]:
    ensure_society(heir)
    ensure_society(predecessor)
    predecessor_career = dict(predecessor.career)
    business = dict(predecessor_career.get("business") or {})
    if not business:
        return {"inherited": False}
    heir_career = dict(heir.career)
    heir_career["business"] = business
    heir_career["status"] = "business_owner"
    heir.career = heir_career
    predecessor_career["business"] = None
    predecessor.career = predecessor_career
    npc_life.remember_event(
        heir, kind="event", content=f"Inherited {business.get('name')}.", day=day, importance=0.8, valence=0.5,
    )
    _record(heir, {"day": round(float(day), 3), "kind": "business_inherited", "name": business.get("name")})
    return {"inherited": True, "name": business.get("name")}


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
    }


__all__ = [
    "CHILD_AGE", "DAYS_PER_YEAR", "EDUCATION_PROGRAMMES", "OCCUPATION_PROFILES", "RETIREMENT_AGE",
    "add_roommate", "age_years", "apply_for_job", "business_day", "career_day", "close_business",
    "demote", "dismiss", "earn", "enrol", "ensure_society", "family_gathering", "family_member_id",
    "financial_pressure", "graduate", "haggled_price", "hire_employee", "inherit_business",
    "job_postings", "learn_skill", "life_stage", "maintain_home", "move_home", "open_business",
    "promote", "purchase", "remove_roommate", "repay_loan", "resign", "retire", "seed_family",
    "sell_business", "set_business_price", "settle_day", "society_day", "society_payload",
    "spend", "study", "take_loan", "teach", "transfer", "wallet_balance", "work_shift",
]
