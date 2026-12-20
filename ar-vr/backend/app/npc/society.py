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

from ..npc import life as npc_life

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
    personality = state.personality or {}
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
        "furniture": ["bed", "table", "chair"] + (["bookshelf"] if float(personality.get("curiosity", 0.5)) > 0.6 else []),
        "inventory": ["bread", "tea"],
        "decor": {
            "style": _pick(["warm", "minimal", "cluttered", "botanical", "vintage"], _seed("decor", npc_id)),
            "colour": _pick(["terracotta", "sage", "cream", "indigo", "amber"], _seed("decor-colour", npc_id)),
        },
        "privacy": round(0.3 + 0.5 * float(personality.get("introversion", 0.5)), 3),
        "disputes": [],
        "visitors": [],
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
        "learning_style": (
            "hands_on" if float(personality.get("adaptability", 0.5)) > 0.6
            else "reading" if float(personality.get("intelligence", 0.5)) > 0.6
            else "social"
        ),
        "attendance": 0,
        "history": [],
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
        "grandparents": [],
        "extended": [],
        "partner": None,
        "children": [],
        "generated": {},
        "events": [],
        "reputation": 0.5,
        "support_given": 0.0,
        "support_received": 0.0,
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
        "goals": [],
        "market": {"index": 1.0, "phase": "stable"},
        "hardship": False,
        "emergencies": [],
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
    outcome["market"] = market_conditions(state, day)
    outcome["schedule"] = apply_occupation_schedule(state, now=day)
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


def business_day(state: Any, day: float, *, demand_boost: float = 0.0) -> Dict[str, Any]:
    ensure_society(state)
    career = dict(state.career)
    business = dict(career.get("business") or {})
    if not business:
        return {"operated": False}
    reputation = float(business.get("reputation", 0.5))
    price_index = float(business.get("price_index", 1.0))
    market = (state.finances or {}).get("market") or {}
    market_index = float(market.get("index", 1.0))
    capacity = float(business.get("capacity", 1.0))
    stock = int(business.get("stock", 10))
    demand = npc_life.clamp(
        0.5 + reputation * 0.5 - (price_index - 1.0) * 0.6
        + 0.2 * _unit("demand", state.npc_id, int(day))
        + 0.1 * float(demand_boost)
    ) * market_index
    customers = max(0, min(stock, int(round(demand * 10.0 * capacity))))
    revenue = round(customers * 2.0 * price_index, 2)
    business["stock"] = stock - customers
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
    return {
        "operated": True, "customers": customers, "stock": business["stock"],
        "revenue": revenue, "expenses": expenses, "profit": profit, "closed": closed,
    }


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


# ── Career choices, workplace life ──────────────────────────────────────

def career_preferences(state: Any) -> Dict[str, float]:
    """What this NPC wants from work, derived from personality."""
    p = state.personality or {}
    ext = npc_life.extraversion(p)
    return {
        "security": round(npc_life.clamp(0.6 * (1.0 - float(p.get("risk_tolerance", 0.5))) + 0.3 * float(p.get("discipline", 0.5))), 4),
        "growth": round(npc_life.clamp(0.5 * float(p.get("ambition", 0.5)) + 0.3 * float(p.get("curiosity", 0.5))), 4),
        "income": round(npc_life.clamp(0.4 * float(p.get("ambition", 0.5)) + 0.3 * (1.0 - float(p.get("generosity", 0.5)))), 4),
        "social": round(npc_life.clamp(0.5 * float(p.get("friendliness", 0.5)) + 0.3 * ext), 4),
        "autonomy": round(npc_life.clamp(0.5 * float(p.get("independence", 0.5)) + 0.2 * float(p.get("confidence", 0.5))), 4),
    }


def career_satisfaction(state: Any) -> Dict[str, Any]:
    """How well the current job matches this NPC's career preferences."""
    ensure_society(state)
    career = state.career or {}
    prefs = career_preferences(state)
    max_salary = max(float(profile["salary"]) for profile in OCCUPATION_PROFILES.values()) or 1.0
    aspects = {
        "security": 1.0 if career.get("status") in ("employed", "business_owner") else 0.2,
        "growth": npc_life.clamp(float(career.get("level", 1)) / float(len(TITLE_LADDER))),
        "income": npc_life.clamp(float(career.get("salary_per_day", 0.0)) / max_salary),
        "social": npc_life.clamp(float(career.get("reputation", 0.4))),
        "autonomy": 1.0 if career.get("status") == "business_owner" else npc_life.clamp(0.3 + 0.1 * float(career.get("level", 1))),
    }
    weighted = sum(prefs[key] * aspects[key] for key in prefs) / (sum(prefs.values()) or 1.0)
    weakest = min(aspects, key=lambda key: aspects[key] * prefs[key])
    return {
        "satisfaction": round(npc_life.clamp(weighted), 4),
        "aspects": {key: round(value, 4) for key, value in aspects.items()},
        "weakest": weakest,
    }


def consider_career_move(state: Any, *, day: float) -> Dict[str, Any]:
    """Personality-driven career choice: stay, apply, seek promotion or quit."""
    ensure_society(state)
    prefs = career_preferences(state)
    satisfaction = career_satisfaction(state)
    career = state.career or {}
    status = str(career.get("status", "employed"))
    reasons = [f"satisfaction {satisfaction['satisfaction']:.2f}", f"weakest {satisfaction['weakest']}"]
    if status in ("unemployed", "retired"):
        postings = job_postings(state)
        if not postings:
            return {"action": "stay", "reasons": reasons + ["no postings"]}
        best = max(postings, key=lambda posting: posting["score"] + 0.2 * prefs["income"] * float(posting.get("salary_per_day", 0.0)) / 100.0)
        outcome = apply_for_job(state, best, day=day)
        return {"action": "apply", "posting": best, "outcome": outcome, "reasons": reasons}
    if status == "business_owner":
        if float((state.emotions or {}).get("exhaustion", 0.0)) > 0.8 and float(prefs["security"]) < 0.5:
            return {"action": "consider_selling", "reasons": reasons + ["exhausted"]}
        return {"action": "run_business", "reasons": reasons}
    if float((state.emotions or {}).get("exhaustion", 0.0)) > 0.85 and float(prefs["security"]) < 0.6:
        resigned = resign(state, day=day)
        return {"action": "resign", "outcome": resigned, "reasons": reasons + ["burned out"]}
    if satisfaction["satisfaction"] < 0.45 and float(prefs["growth"]) > 0.5:
        postings = job_postings(state)
        if postings and float(postings[0]["fit"]) > 0.3:
            outcome = apply_for_job(state, postings[0], day=day)
            return {"action": "apply", "posting": postings[0], "outcome": outcome, "reasons": reasons}
    if float(career.get("performance", 0.5)) > 0.7 and float(prefs["growth"]) > 0.5:
        return {"action": "seek_promotion", "outcome": request_promotion(state, day=day), "reasons": reasons}
    return {"action": "stay", "reasons": reasons}


def request_promotion(state: Any, *, day: float) -> Dict[str, Any]:
    ensure_society(state)
    career = state.career or {}
    if career.get("status") != "employed":
        return {"promoted": False, "reason": "not-employed"}
    personality = state.personality or {}
    case = (
        0.5 * float(career.get("performance", 0.5))
        + 0.3 * float(career.get("reputation", 0.4))
        + 0.2 * float(personality.get("confidence", 0.5))
    )
    if case >= 0.6:
        return {"promoted": True, **promote(state, day=day)}
    npc_life.trigger_emotion(state, "disappointment", 0.2, reason="a refused promotion", now=day)
    return {"promoted": False, "case": round(case, 4)}


def workplace_relationships(state: Any) -> Dict[str, Any]:
    """Colleague, employer and professional ties in the relationship graph."""
    people = [
        {"id": other_id, **{key: record.get(key) for key in ("kind", "trust", "respect", "affection")}}
        for other_id, record in (state.relationships or {}).items()
        if isinstance(record, dict) and record.get("category") == "professional"
    ]
    people.sort(key=lambda item: (-float(item.get("trust") or 0.0), str(item["id"])))
    employer = (state.career or {}).get("employer_id")
    return {
        "colleagues": [item["id"] for item in people if item["id"] != employer],
        "employer": employer,
        "people": people,
    }


def colleague_day(state: Any, colleagues: Sequence[Any], *, day: float) -> Dict[str, Any]:
    """Spend a work day among colleagues; bonds and grudges both persist."""
    ensure_society(state)
    handled: List[Dict[str, Any]] = []
    for other in colleagues:
        other_id = str(other.npc_id)
        if other_id == str(state.npc_id):
            continue
        npc_life.ensure_relationship(
            state, other_id, category="professional", other_personality=other.personality or {},
        )
        compatibility = npc_life.personality_compatibility(state.personality or {}, other.personality or {})
        event = "help" if compatibility >= 0.3 else ("work_together" if compatibility >= -0.2 else "conflict")
        npc_life.npc_interaction(state, other, kind=event, now=day, note="a day at work")
        handled.append({"npc_id": other_id, "event": event, "compatibility": compatibility})
    return {"colleagues": len(handled), "interactions": handled}


def workplace_conflict(state: Any, other: Any, *, day: float, issue: str = "") -> Dict[str, Any]:
    """A disagreement at work; compatibility and stress decide escalation."""
    ensure_society(state)
    compatibility = npc_life.personality_compatibility(state.personality or {}, other.personality or {})
    stress = npc_life.clamp(
        0.5 * float((state.emotions or {}).get("frustration", 0.0))
        + 0.3 * float((state.emotions or {}).get("exhaustion", 0.0))
        + 0.2 * float((state.personality or {}).get("aggression", 0.5))
    )
    escalated = compatibility < -0.2 or stress > 0.6
    event = "conflict" if escalated else "apology"
    npc_life.npc_interaction(state, other, kind=event, now=day, note=issue or "a workplace disagreement")
    career = dict(state.career or {})
    career["reputation"] = round(npc_life.clamp(float(career.get("reputation", 0.4)) - (0.03 if escalated else 0.0)), 4)
    state.career = career
    return {
        "conflict": escalated, "event": event, "compatibility": compatibility,
        "stress": round(stress, 4), "issue": issue,
    }


def workplace_reputation(state: Any) -> Dict[str, Any]:
    ensure_society(state)
    career = state.career or {}
    ties = workplace_relationships(state)["people"]
    average_trust = sum(float(person.get("trust") or 0.0) for person in ties) / len(ties) if ties else 0.3
    score = npc_life.clamp(
        0.4 * float(career.get("reputation", 0.4))
        + 0.3 * float(career.get("performance", 0.5))
        + 0.3 * average_trust
    )
    label = "respected" if score >= 0.7 else ("reliable" if score >= 0.5 else ("doubted" if score >= 0.3 else "troubled"))
    return {"score": round(score, 4), "label": label, "colleagues": len(ties)}


def workplace_friendships(state: Any) -> List[Dict[str, Any]]:
    return [
        person for person in workplace_relationships(state)["people"]
        if person.get("kind") in ("friend", "close_friend")
    ]


def apply_occupation_schedule(state: Any, *, now: float) -> Dict[str, Any]:
    """Make the job's shift hours shape the weekday routine."""
    ensure_society(state)
    career = state.career or {}
    if career.get("status") not in ("employed", "business_owner"):
        return {"changed": []}
    contract = career.get("contract") or {}
    hours = contract.get("hours") or []
    if len(hours) != 2:
        return {"changed": []}
    start, end = float(hours[0]), float(hours[1])
    if end <= start:
        return {"changed": []}
    place = str(career.get("workplace") or "workplace")
    existing = [
        segment for segment in (state.routine or {}).get("weekday", [])
        if segment.get("activity") == "work"
    ]
    if existing and all(
        float(segment["from"]) == start and float(segment["to"]) == end and segment.get("place") == place
        for segment in existing
    ):
        return {"changed": [], "reason": "already scheduled"}
    # Work outside the contracted shift is no longer work.
    routine = dict(state.routine or {})
    cleaned: List[Dict[str, Any]] = []
    for segment in routine.get("weekday") or []:
        if segment.get("activity") == "work" and not (start <= float(segment["from"]) and float(segment["to"]) <= end):
            cleaned.append({**segment, "activity": "leisure", "place": "home"})
        else:
            cleaned.append(dict(segment))
    merged: List[Dict[str, Any]] = []
    for segment in sorted(cleaned, key=lambda item: float(item["from"])):
        if (
            merged and merged[-1]["activity"] == segment["activity"]
            and merged[-1]["place"] == segment["place"]
            and float(merged[-1]["to"]) == float(segment["from"])
        ):
            merged[-1]["to"] = segment["to"]
        else:
            merged.append(segment)
    routine["weekday"] = merged
    state.routine = routine
    return {
        **npc_life.evolve_routine(
            state, activity="work", place=place, from_hour=start, to_hour=end,
            days=("weekday",), reason=f"my {career.get('occupation')} shift", now=now,
        ),
        "hours": [start, end],
    }


# ── Economy beyond the basics ───────────────────────────────────────────

def net_worth(state: Any) -> float:
    ensure_society(state)
    finances = state.finances or {}
    business = (state.career or {}).get("business") or {}
    business_value = 120.0 * (1.0 + float(business.get("reputation", 0.0))) if business else 0.0
    return round(
        _money(finances.get("wallet"))
        + _money(finances.get("savings"))
        - _money(finances.get("debt"))
        + business_value,
        2,
    )


def wealth_band(state: Any) -> str:
    worth = net_worth(state)
    if worth < 0:
        return "in_debt"
    if worth < 100:
        return "struggling"
    if worth < 400:
        return "stable"
    if worth < 1000:
        return "comfortable"
    return "wealthy"


def financial_stability(state: Any) -> Dict[str, Any]:
    ensure_society(state)
    finances = state.finances or {}
    income = max(1.0, _money(finances.get("salary_per_day")) + _money(finances.get("pension_per_day")))
    obligations = max(
        1.0,
        _money(finances.get("rent_per_day")) + _money(finances.get("utilities_per_day"))
        + _money(finances.get("food_per_day")) + _money(finances.get("transport_per_day")),
    )
    buffer = _money(finances.get("savings")) + _money(finances.get("wallet"))
    debt = _money(finances.get("debt"))
    score = npc_life.clamp(
        0.5 * npc_life.clamp(income / obligations / 2.0)
        + 0.3 * npc_life.clamp(buffer / 300.0)
        + 0.2 * (1.0 - npc_life.clamp(debt / 300.0))
    )
    return {
        "score": round(score, 4),
        "income_per_day": round(income, 2),
        "obligations_per_day": round(obligations, 2),
        "buffer": round(buffer, 2),
        "debt": round(debt, 2),
        "hardship": score < 0.35,
    }


def set_financial_goal(
    state: Any,
    name: str,
    amount: float,
    *,
    priority: float = 0.5,
    day: float = 0.0,
) -> Dict[str, Any]:
    """Track a savings/spending goal in the finances record."""
    ensure_society(state)
    finances = dict(state.finances)
    goals = [dict(goal) for goal in (finances.get("goals") or []) if isinstance(goal, dict)]
    goal = {
        "name": str(name)[:120], "amount": round(_money(amount), 2), "priority": round(npc_life.clamp(priority), 4),
        "created": round(float(day), 4), "status": "active", "progress": 0.0,
    }
    goals = [existing for existing in goals if existing.get("name") != goal["name"]]
    goals.append(goal)
    finances["goals"] = goals[-10:]
    state.finances = finances
    return dict(goal)


def evaluate_financial_goals(state: Any, *, day: float) -> List[Dict[str, Any]]:
    """Measure progress from real savings, complete goals, drop hopeless ones."""
    ensure_society(state)
    finances = dict(state.finances)
    available = _money(finances.get("wallet")) + _money(finances.get("savings"))
    results: List[Dict[str, Any]] = []
    goals = []
    for goal in finances.get("goals") or []:
        entry = dict(goal)
        if entry.get("status") != "active":
            goals.append(entry)
            continue
        amount = max(1.0, float(entry.get("amount", 1.0)))
        entry["progress"] = round(npc_life.clamp(available / amount), 4)
        if float(entry["progress"]) >= 1.0:
            entry["status"] = "reached"
            entry["reached_day"] = round(float(day), 4)
            npc_life.trigger_emotion(state, "happiness", 0.2, reason="a savings goal", now=day)
        elif float(day) - float(entry.get("created", 0.0)) > 90.0 and float(entry["progress"]) < 0.2:
            entry["status"] = "abandoned"
        goals.append(entry)
        results.append(entry)
    finances["goals"] = goals
    state.finances = finances
    return results


def financial_emergency(state: Any, *, cost: float, day: float, reason: str = "") -> Dict[str, Any]:
    """Pay an unexpected bill from wallet, then savings, then a loan."""
    ensure_society(state)
    remaining = _money(cost)
    paid = 0.0
    from_wallet = min(wallet_balance(state), remaining)
    if from_wallet > 0.0 and spend(state, from_wallet, day=day, reason=reason or "emergency"):
        paid = round(paid + from_wallet, 2)
        remaining = round(remaining - from_wallet, 2)
    if remaining > 0.0:
        finances = dict(state.finances)
        savings = _money(finances.get("savings"))
        used = min(savings, remaining)
        if used > 0.0:
            finances["savings"] = round(savings - used, 2)
            finances["wallet"] = round(_money(finances.get("wallet")) + used, 2)
            state.finances = finances
            if spend(state, used, day=day, reason=reason or "emergency"):
                paid = round(paid + used, 2)
                remaining = round(remaining - used, 2)
    loan = None
    if remaining > 0.0:
        loan = take_loan(state, remaining, day=day, interest=0.08)
        if spend(state, remaining, day=day, reason=reason or "emergency"):
            paid = round(paid + remaining, 2)
            remaining = 0.0
    npc_life.trigger_emotion(state, "anxiety", 0.3, reason="a financial emergency", now=day)
    finances = dict(state.finances)
    emergencies = list(finances.get("emergencies") or [])
    emergencies.append({"day": round(float(day), 3), "cost": _money(cost), "paid": paid, "reason": str(reason)[:160]})
    finances["emergencies"] = emergencies[-20:]
    state.finances = finances
    npc_life.remember_event(
        state, kind="event", content=f"Had an unexpected bill: {reason or 'emergency'} ({_money(cost)}).",
        day=day, importance=0.65, valence=-0.6,
    )
    return {"cost": _money(cost), "paid": round(paid, 2), "remaining": round(remaining, 2), "loan": loan}


def hardship(state: Any) -> Dict[str, Any]:
    ensure_society(state)
    stability = financial_stability(state)
    finances = state.finances or {}
    severity = npc_life.clamp(
        0.6 * float(financial_pressure(state)) + 0.4 * (1.0 - float(stability["score"]))
    )
    return {
        "in_hardship": severity >= 0.55,
        "flagged": bool(finances.get("hardship")),
        "severity": round(severity, 4),
        "band": wealth_band(state),
    }


def apply_hardship(state: Any, *, day: float) -> Dict[str, Any]:
    """When money is tight: cut spending, look for work and lean on community."""
    condition = hardship(state)
    finances = dict(state.finances)
    if not condition["in_hardship"]:
        was = bool(finances.get("hardship"))
        if was:
            finances["hardship"] = False
            if "entertainment_before_hardship" in finances:
                finances["entertainment_per_day"] = finances.pop("entertainment_before_hardship")
            state.finances = finances
            npc_life.trigger_emotion(state, "gratitude", 0.2, reason="getting back on my feet", now=day)
        return {"hardship": False, "recovered": was, "severity": condition["severity"]}
    if not finances.get("hardship"):
        finances["entertainment_before_hardship"] = finances.get("entertainment_per_day", 0.0)
        finances["entertainment_per_day"] = 0.0
        finances["hardship"] = True
        npc_life.trigger_emotion(state, "anxiety", 0.25, reason="money troubles", now=day)
        npc_life.trigger_emotion(state, "sadness", 0.2, reason="money troubles", now=day)
        npc_life.remember_event(
            state, kind="event", content="Money got tight; I cut back on everything I could.",
            day=day, importance=0.6, valence=-0.6,
        )
    state.finances = finances
    npc_life.set_objective(state, "Find more income", kind="personal", priority=0.8, now=day, reason="hardship")
    return {"hardship": True, "severity": condition["severity"], "band": condition["band"]}


def shopping_preferences(state: Any) -> Dict[str, Any]:
    ensure_society(state)
    identity = state.identity or {}
    preferences = identity.get("preferences") or {}
    finances = state.finances or {}
    return {
        "favourites": [preferences.get("favourite_food"), preferences.get("favourite_activity")],
        "favourite_place": preferences.get("favourite_place"),
        "price_sensitivity": float(finances.get("price_sensitivity", 0.5)),
        "budget_style": str(finances.get("budget_style", "balanced")),
        "dislikes": list(identity.get("dislikes") or []),
    }


def choose_purchase(state: Any, options: Sequence[Dict[str, Any]], *, day: float) -> Dict[str, Any]:
    """Pick the option that best matches taste and budget, then try to buy it."""
    ensure_society(state)
    preferences = shopping_preferences(state)
    favourites = {str(item) for item in preferences["favourites"] if item}
    ranked: List[Dict[str, Any]] = []
    for option in options:
        item = str(option.get("item") or "item")
        price = _money(option.get("price", 0.0))
        taste = 0.5
        if any(word and word in item for word in favourites):
            taste += 0.3
        if any(dislike and dislike in item for dislike in preferences["dislikes"]):
            taste -= 0.4
        value = taste - 0.01 * price * preferences["price_sensitivity"]
        ranked.append({"item": item, "price": price, "value": round(value, 4)})
    ranked.sort(key=lambda entry: (-entry["value"], entry["item"]))
    if not ranked:
        return {"bought": False, "reason": "nothing-to-buy"}
    best = ranked[0]
    if best["value"] <= 0.1:
        return {"bought": False, "reason": "not-worth-it", "best": best}
    outcome = purchase(state, best["price"], day=day, item=best["item"])
    return {"best": best, **outcome}


def market_conditions(state: Any, day: float) -> Dict[str, Any]:
    """Deterministic local market cycle (stable, boom or recession)."""
    ensure_society(state)
    wave = _unit("market", int(day) // 7)
    index = round(0.9 + 0.2 * wave, 3)
    phase = "boom" if index > 1.02 else ("recession" if index < 0.98 else "stable")
    finances = dict(state.finances)
    market = {"index": index, "phase": phase, "day": int(day)}
    finances["market"] = market
    state.finances = finances
    return market


def economy_day(state: Any, day: float) -> Dict[str, Any]:
    """Daily economic update: market conditions plus goal and hardship checks."""
    market = market_conditions(state, day)
    goals = evaluate_financial_goals(state, day=day)
    condition = apply_hardship(state, day=day)
    return {"market": market, "goals": len(goals), "hardship": condition}


def demand_from_population(states: Sequence[Any]) -> float:
    """Aggregate buying appetite of the local population for business demand."""
    total = 0.0
    for state in states:
        finances = state.finances or {}
        pressure = npc_life.clamp(
            _money(finances.get("debt")) / 200.0 + max(0.0, 50.0 - _money(finances.get("wallet"))) / 100.0
        )
        total += npc_life.clamp(0.6 - 0.5 * pressure)
    return round(total, 4)


def economic_consequence(state: Any, *, player_id: str, action: str, amount: float, day: float) -> Dict[str, Any]:
    """NPCs feel the economic fallout of player actions (jobs, closures, gifts)."""
    ensure_society(state)
    value = _money(amount)
    if action in ("gift", "spend", "invest"):
        earn(state, value, day=day, reason=f"player {action}")
    elif action in ("fine", "theft", "loss"):
        spend(state, value, day=day, reason=f"player {action}", allow_debt=True)
    npc_life.apply_social_event(state, player_id, "help" if action in ("gift", "invest") else "insult", now=day, entity_type="player")
    npc_life.remember_event(
        state, kind="interaction",
        content=f"The player's {action} changed my finances by {value}.",
        day=day, subject=player_id, participants=[player_id], importance=0.55,
        valence=0.5 if action in ("gift", "invest") else -0.5,
    )
    return {"action": action, "amount": value, "wallet": wallet_balance(state), "band": wealth_band(state)}


# ── Housing and domestic life ──────────────────────────────────────────

def household_members(state: Any) -> List[str]:
    """Everyone who lives in this NPC's home, with stable identities."""
    ensure_society(state)
    members: List[str] = []
    for person in (state.housing or {}).get("roommates") or []:
        members.append(str(person))
    family = state.family or {}
    if family.get("partner"):
        members.append(str(family["partner"]))
    for child in family.get("children") or []:
        members.append(str(child))
    return list(dict.fromkeys(members))


def domestic_schedule(state: Any, now: float) -> Dict[str, Any]:
    """What domestic life looks like at this moment."""
    ensure_society(state)
    routine = npc_life.routine_at(state, now)
    housing = state.housing or {}
    tasks: List[str] = []
    if routine["place"] == housing.get("place", "home"):
        if npc_life.hour_of(now) < 8:
            tasks.append("breakfast")
        elif npc_life.hour_of(now) >= 18:
            tasks.append("dinner")
        if float(housing.get("condition", 0.8)) < 0.6:
            tasks.append("tidying")
    return {"routine": routine, "home_tasks": tasks, "household": household_members(state)}


def cook(state: Any, *, day: float, servings: int = 1) -> Dict[str, Any]:
    """Cook at home from the household inventory; shopping replaces missing food."""
    ensure_society(state)
    housing = dict(state.housing)
    inventory = list(housing.get("inventory") or [])
    ingredients = [item for item in inventory if item in ("bread", "vegetables", "rice", "tea", "flour")]
    bought = 0.0
    if len(ingredients) < servings:
        price = round(4.0 * servings, 2)
        if not spend(state, price, day=day, reason="groceries"):
            return {"cooked": False, "reason": "cannot-afford-groceries"}
        bought = price
        ingredients = ingredients + ["vegetables"] * servings
    used = ingredients[:servings]
    for item in used:
        inventory.remove(item)
    housing["inventory"] = inventory
    state.housing = housing
    learn_skill(state, "cooking", 0.01 * servings)
    npc_life.apply_activity_effects(state, "eat", 0.5)
    npc_life.trigger_emotion(state, "happiness", 0.05, reason="a home-cooked meal", now=day)
    return {"cooked": True, "servings": servings, "used": used, "spent": bought}


def home_decor_preferences(state: Any) -> Dict[str, Any]:
    ensure_society(state)
    housing = state.housing or {}
    personality = state.personality or {}
    identity = state.identity or {}
    return {
        "style": (housing.get("decor") or {}).get("style", "warm"),
        "colour": (housing.get("decor") or {}).get("colour", "cream"),
        "likes_plants": float(personality.get("curiosity", 0.5)) > 0.5,
        "likes_books": "reading" in (identity.get("interests") or []),
        "clutter_tolerance": round(float(personality.get("adaptability", 0.5)), 3),
    }


def buy_furniture(state: Any, item: str, *, price: float, day: float) -> Dict[str, Any]:
    ensure_society(state)
    if not spend(state, price, day=day, reason=f"bought {item}"):
        return {"bought": False, "reason": "cannot-afford"}
    housing = dict(state.housing)
    furniture = list(housing.get("furniture") or [])
    if item not in furniture:
        furniture.append(item)
    housing["furniture"] = furniture
    housing["condition"] = round(npc_life.clamp(float(housing.get("condition", 0.8)) + 0.02), 4)
    state.housing = housing
    npc_life.trigger_emotion(state, "happiness", 0.08, reason=f"new {item}", now=day)
    return {"bought": True, "item": item, "furniture": furniture}


def household_inventory(state: Any) -> List[str]:
    ensure_society(state)
    return list((state.housing or {}).get("inventory") or [])


def household_dispute(state: Any, other_id: str, *, day: float, issue: str = "") -> Dict[str, Any]:
    """Tension at home escalates when compatibility is low and the house is worn."""
    ensure_society(state)
    housing = state.housing or {}
    record = (state.relationships or {}).get(other_id) or {}
    compatibility = float(record.get("compatibility", 0.0)) if isinstance(record, dict) else 0.0
    crowding = npc_life.clamp(len(household_members(state)) / 4.0)
    strain = npc_life.clamp(
        0.4 * crowding + 0.4 * (1.0 - float(housing.get("condition", 0.8)))
        + 0.2 * float((state.emotions or {}).get("frustration", 0.0))
    )
    serious = strain > 0.55 or compatibility < -0.2
    event = "conflict" if serious else "chat"
    npc_life.apply_social_event(state, other_id, event, now=day, note=issue or "household tension")
    npc_life.trigger_emotion(state, "frustration" if serious else "affection", 0.2, reason="life at home", now=day)
    updated = dict(state.housing)
    disputes = list(updated.get("disputes") or [])
    disputes.append({"day": round(float(day), 3), "with": other_id, "serious": serious, "issue": str(issue)[:160]})
    updated["disputes"] = disputes[-20:]
    state.housing = updated
    return {"serious": serious, "strain": round(strain, 4), "compatibility": compatibility, "event": event}


def allow_entry(state: Any, visitor_id: str, *, hour: float = 18.0) -> bool:
    """Home privacy: trusted people are let in, especially outside quiet hours."""
    ensure_society(state)
    trust = float(((state.relationships or {}).get(visitor_id) or {}).get("trust", 0.2))
    privacy = float((state.housing or {}).get("privacy", 0.5))
    quiet = 1.0 if (hour < 8 or hour >= 22) else 0.0
    return trust >= privacy * 0.8 + quiet * 0.3


def receive_visitor(state: Any, visitor_id: str, *, day: float, hour: float = 18.0) -> Dict[str, Any]:
    ensure_society(state)
    if not allow_entry(state, visitor_id, hour=hour):
        npc_life.apply_social_event(state, visitor_id, "ignore", now=day, note="turned away at the door")
        return {"admitted": False, "reason": "privacy"}
    housing = dict(state.housing)
    visitors = list(housing.get("visitors") or [])
    visitors.append({"day": round(float(day), 3), "npc_id": visitor_id})
    housing["visitors"] = visitors[-20:]
    state.housing = housing
    npc_life.apply_social_event(state, visitor_id, "chat", now=day, note="visited my home")
    npc_life.trigger_emotion(state, "affection", 0.08, reason="a visitor", now=day)
    return {"admitted": True, "visitor": visitor_id}


def neighbourhood_attachment(state: Any) -> Dict[str, Any]:
    """How rooted the NPC is where they live, from time, ties and memories."""
    ensure_society(state)
    housing = state.housing or {}
    place = str(housing.get("place", "plaza"))
    days = max(0.0, float(state.simulated_until or 0.0) - float(housing.get("moved_in_day", 0)))
    ties = sum(
        1 for record in (state.relationships or {}).values()
        if isinstance(record, dict) and float(record.get("trust", 0.0)) > 0.4
    )
    place_memories = sum(
        1 for memory in (state.memories or [])
        if isinstance(memory, dict) and memory.get("kind") == "location" and memory.get("subject") == place
    )
    score = npc_life.clamp(0.3 * npc_life.clamp(days / 28.0) + 0.4 * npc_life.clamp(ties / 5.0) + 0.3 * npc_life.clamp(place_memories / 10.0))
    return {"place": place, "score": round(score, 4), "days": round(days, 2), "ties": ties}


def consider_moving(state: Any, *, day: float) -> Dict[str, Any]:
    """Stay or move, weighing attachment against money, space and condition."""
    attachment = neighbourhood_attachment(state)
    stability = financial_stability(state)
    housing = state.housing or {}
    space = npc_life.clamp(len(household_members(state)) / 4.0)
    reasons: List[str] = []
    pull = 0.6 * float(attachment["score"]) + 0.2 * (1.0 - space)
    if float(stability["score"]) < 0.4:
        pull -= 0.2
        reasons.append("money is tight")
    if float(housing.get("condition", 0.8)) < 0.4:
        pull -= 0.2
        reasons.append("the home is worn out")
    if space > 0.6:
        pull -= 0.1
        reasons.append("it is crowded")
    move = pull < 0.35
    return {"move": move, "pull": round(pull, 4), "attachment": attachment, "reasons": reasons}


# ── Family depth: extended relations, support and history ──────────────

def family_members(state: Any) -> List[str]:
    family = state.family or {}
    people = (
        list(family.get("parents") or []) + list(family.get("siblings") or [])
        + list(family.get("grandparents") or []) + list(family.get("extended") or [])
        + list(family.get("children") or [])
    )
    if family.get("partner"):
        people.append(str(family["partner"]))
    return list(dict.fromkeys(str(person) for person in people if person))


def family_history(state: Any) -> List[Dict[str, Any]]:
    """Chronological family record from persisted events."""
    ensure_society(state)
    events = [dict(event) for event in (state.family or {}).get("events") or [] if isinstance(event, dict)]
    events.sort(key=lambda event: float(event.get("day", 0.0)))
    return events


def life_history(state: Any) -> Dict[str, Any]:
    """A continuous personal history compiled from real persisted records."""
    ensure_society(state)
    career = state.career or {}
    entries: List[Dict[str, Any]] = []
    for event in family_history(state):
        entries.append({"day": event.get("day", 0.0), "kind": f"family:{event.get('kind', 'event')}", "detail": event})
    for event in career.get("history") or []:
        entries.append({"day": event.get("day", 0.0), "kind": f"career:{event.get('kind', 'event')}", "detail": event})
    for memory in state.memories or []:
        if not isinstance(memory, dict) or float(memory.get("importance", 0.0)) < 0.6:
            continue
        entries.append({"day": memory.get("day", 0.0), "kind": f"memory:{memory.get('kind', 'event')}", "detail": memory.get("content", "")})
    entries.sort(key=lambda entry: float(entry["day"]))
    return {
        "npc_id": str(state.npc_id), "events": len(entries),
        "first_day": entries[0]["day"] if entries else None,
        "last_day": entries[-1]["day"] if entries else None,
        "recent": entries[-20:],
    }


def family_disagreement(state: Any, relative_id: str, *, day: float, issue: str = "") -> Dict[str, Any]:
    """A family argument; closeness and personality decide how harsh it gets."""
    ensure_society(state)
    record = (state.relationships or {}).get(relative_id) or {}
    affection = float(record.get("affection", 0.2)) if isinstance(record, dict) else 0.2
    aggression = float((state.personality or {}).get("aggression", 0.5))
    serious = aggression > 0.55 or affection < 0.25
    npc_life.apply_social_event(state, relative_id, "conflict" if serious else "apology", now=day, note=issue or "a family argument")
    npc_life.trigger_emotion(state, "frustration" if serious else "gratitude", 0.2, reason="family tension", now=day)
    family = dict(state.family)
    events = list(family.get("events") or [])
    events.append({"day": round(float(day), 3), "kind": "disagreement", "with": relative_id, "serious": serious, "issue": str(issue)[:160]})
    family["events"] = events[-30:]
    state.family = family
    return {"serious": serious, "relative": relative_id, "issue": issue}


def family_support(helper: Any, receiver: Any, *, amount: float, day: float) -> Dict[str, Any]:
    """Give money to a relative in need; both sides remember it."""
    ensure_society(helper)
    ensure_society(receiver)
    moved = transfer(helper, receiver, amount, day=day, reason="family support")
    if not moved:
        return {"supported": False, "reason": "cannot-afford"}
    family = dict(helper.family)
    family["support_given"] = round(float(family.get("support_given", 0.0)) + _money(amount), 2)
    helper.family = family
    receiver_family = dict(receiver.family)
    receiver_family["support_received"] = round(float(receiver_family.get("support_received", 0.0)) + _money(amount), 2)
    receiver.family = receiver_family
    npc_life.apply_social_event(helper, str(receiver.npc_id), "help", now=day, note="supported family")
    npc_life.apply_social_event(receiver, str(helper.npc_id), "help", now=day, note="was supported by family")
    npc_life.remember_friend_event(helper, friend_id=str(receiver.npc_id), what="Helped family with money", now=day, valence=0.5)
    npc_life.remember_friend_event(receiver, friend_id=str(helper.npc_id), what="Family helped me with money", now=day, valence=0.6)
    return {"supported": True, "amount": _money(amount)}


def family_loan(lender: Any, borrower: Any, *, amount: float, day: float, interest: float = 0.0) -> Dict[str, Any]:
    """A loan inside the family: money moves once and the debt is recorded."""
    ensure_society(lender)
    ensure_society(borrower)
    if not transfer(lender, borrower, amount, day=day, reason="family loan"):
        return {"lent": False}
    borrower_finances = dict(borrower.finances)
    borrower_finances["debt"] = round(_money(borrower_finances.get("debt")) + _money(amount) * (1.0 + interest), 2)
    borrower.finances = borrower_finances
    return {"lent": True, "amount": _money(amount), "owed": round(_money(amount) * (1.0 + interest), 2)}


def inherit_estate(heir: Any, deceased: Any, *, day: float) -> Dict[str, Any]:
    """A relative's estate passes to the heir; nothing is created from thin air."""
    ensure_society(heir)
    ensure_society(deceased)
    deceased_finances = dict(deceased.finances)
    estate = round(_money(deceased_finances.get("wallet")) + _money(deceased_finances.get("savings")), 2)
    deceased_finances["wallet"] = 0.0
    deceased_finances["savings"] = 0.0
    deceased.finances = deceased_finances
    if estate > 0.0:
        earn(heir, estate, day=day, reason="inheritance")
    business = inherit_business(heir, deceased, day=day)
    npc_life.remember_friend_event(heir, friend_id=str(deceased.npc_id), what="Inherited from family", now=day, valence=0.4)
    npc_life.trigger_emotion(heir, "sadness", 0.2, reason="losing family", now=day)
    return {"estate": estate, "business": business}


def caregiving(state: Any, dependent_id: str, *, day: float, hours: float = 2.0) -> Dict[str, Any]:
    """Look after a child or older relative; costs energy but deepens the bond."""
    ensure_society(state)
    hours = max(0.0, float(hours))
    npc_life.apply_activity_effects(state, "chores", hours)
    npc_life.apply_social_event(state, dependent_id, "help", now=day, note="caregiving")
    npc_life.trigger_emotion(state, "affection", 0.1 * hours, reason="caring for family", now=day)
    family = dict(state.family)
    responsibilities = dict(family.get("responsibilities") or {})
    responsibilities[dependent_id] = round(float(responsibilities.get(dependent_id, 0.0)) + hours, 2)
    family["responsibilities"] = responsibilities
    state.family = family
    return {"cared_for": dependent_id, "hours": hours, "responsibilities": responsibilities}


def intergenerational_time(state: Any, relative: Any, *, day: float) -> Dict[str, Any]:
    """Time shared between generations: stories, advice and skills."""
    ensure_society(state)
    ensure_society(relative)
    older = state if age_years(state, day) >= age_years(relative, day) else relative
    younger = relative if older is state else state
    skills = list(((older.career or {}).get("skills") or {}).keys())
    taught = None
    if skills:
        taught = teach(older, younger, skills[0], day=day)
    npc_life.apply_social_event(younger, str(older.npc_id), "help", now=day, note="learned from family")
    npc_life.apply_social_event(older, str(younger.npc_id), "chat", now=day, note="shared family stories")
    npc_life.trigger_emotion(younger, "gratitude", 0.15, reason="family wisdom", now=day)
    npc_life.trigger_emotion(older, "affection", 0.15, reason="time with family", now=day)
    return {"older": str(older.npc_id), "younger": str(younger.npc_id), "teaching": taught}


def family_reputation(state: Any, relatives: Sequence[Any] = ()) -> Dict[str, Any]:
    """The family's shared standing, averaged from real member reputations."""
    members = list(relatives) + [state]
    scores = []
    for member in members:
        self_rep = ((getattr(member, "reputation", None) or {}).get("self") or {})
        scores.append(float(self_rep.get("standing", 0.5)))
    score = round(sum(scores) / len(scores), 4) if scores else 0.5
    family = dict(state.family or {})
    family["reputation"] = score
    state.family = family
    return {"score": score, "members": len(scores), "label": "well regarded" if score >= 0.65 else ("ordinary" if score >= 0.4 else "poorly regarded")}


def sync_family_life_stages(db: Any, state: Any, *, now: float) -> Dict[str, Any]:
    """Advance every relative's life stage from their own persisted age."""
    stages: Dict[str, Any] = {}
    for relative_id in family_members(state):
        relative = npc_life.load_or_create(db, relative_id)
        ensure_society(relative)
        stages[relative_id] = life_stage(relative, now)
    return stages


# ── Business competitiveness ───────────────────────────────────────────

def open_restaurant(state: Any, *, name: str, day: float, capital: float = 120.0) -> Dict[str, Any]:
    """Open a restaurant business with a kitchen-capable profile."""
    return open_business(state, name=name, kind="restaurant", day=day, capital=capital)


def restock_business(state: Any, *, units: int, day: float, unit_cost: float = 2.0) -> Dict[str, Any]:
    """Buy stock for a business; no stock is added unless the money moved."""
    ensure_society(state)
    career = dict(state.career or {})
    business = dict(career.get("business") or {})
    if not business:
        return {"restocked": False, "reason": "no-business"}
    units = max(0, int(units))
    cost = round(units * _money(unit_cost), 2)
    if not spend(state, cost, day=day, reason=f"{business.get('name')} stock"):
        return {"restocked": False, "reason": "cannot-afford"}
    business["stock"] = int(business.get("stock", 0)) + units
    career["business"] = business
    state.career = career
    return {"restocked": True, "units": units, "cost": cost, "stock": business["stock"]}


def restock_from_supplier(state: Any, supplier: Any, *, units: int, day: float, unit_cost: float = 2.0) -> Dict[str, Any]:
    """Order stock from another NPC supplier; payment and goods move together."""
    ensure_society(state)
    ensure_society(supplier)
    career = dict(state.career or {})
    business = dict(career.get("business") or {})
    if not business:
        return {"restocked": False, "reason": "no-business"}
    units = max(0, int(units))
    cost = round(units * _money(unit_cost), 2)
    if not transfer(state, supplier, cost, day=day, reason=f"{business.get('name')} stock from {supplier.npc_id}"):
        return {"restocked": False, "reason": "cannot-afford"}
    business["stock"] = int(business.get("stock", 0)) + units
    suppliers = list(business.get("suppliers") or [])
    suppliers.append({"npc_id": str(supplier.npc_id), "units": units, "cost": cost, "day": round(float(day), 3)})
    business["suppliers"] = suppliers[-20:]
    career["business"] = business
    state.career = career
    npc_life.apply_social_event(state, str(supplier.npc_id), "work_together", now=day, note="supplier")
    npc_life.apply_social_event(supplier, str(state.npc_id), "work_together", now=day, note="customer")
    return {"restocked": True, "units": units, "cost": cost, "stock": business["stock"]}


def serve_customer(owner: Any, customer: Any, *, day: float, price: Optional[float] = None) -> Dict[str, Any]:
    """An NPC customer buys from an NPC business; loyalty grows with repeats."""
    ensure_society(owner)
    ensure_society(customer)
    career = dict(owner.career or {})
    business = dict(career.get("business") or {})
    if not business:
        return {"served": False, "reason": "no-business"}
    stock = int(business.get("stock", 0))
    if stock <= 0:
        return {"served": False, "reason": "out-of-stock"}
    asking = _money(price if price is not None else 8.0 * float(business.get("price_index", 1.0)))
    purchase_result = purchase(customer, asking, day=day, item=str(business.get("name", "item")))
    if not purchase_result.get("bought"):
        return {"served": False, "reason": purchase_result.get("reason", "declined"), "price": asking}
    earn(owner, asking, day=day, reason=f"{business.get('name')} sale")
    business["stock"] = stock - 1
    business["revenue_total"] = round(float(business.get("revenue_total", 0.0)) + asking, 2)
    business["reputation"] = round(npc_life.clamp(float(business.get("reputation", 0.5)) + 0.01), 4)
    career["business"] = business
    owner.career = career
    customer_finances = dict(customer.finances)
    loyalty = dict(customer_finances.get("loyalty") or {})
    loyalty[str(owner.npc_id)] = int(loyalty.get(str(owner.npc_id), 0)) + 1
    customer_finances["loyalty"] = loyalty
    customer.finances = customer_finances
    npc_life.apply_social_event(owner, str(customer.npc_id), "chat", now=day, note="served them")
    npc_life.apply_social_event(customer, str(owner.npc_id), "chat", now=day, note="bought from them")
    return {"served": True, "price": asking, "loyalty": loyalty[str(owner.npc_id)], "stock": business["stock"]}


def customer_loyalty(customer: Any, owner_id: str) -> int:
    ensure_society(customer)
    return int(((customer.finances or {}).get("loyalty") or {}).get(str(owner_id), 0))


def form_partnership(first: Any, second: Any, *, day: float) -> Dict[str, Any]:
    """Two business owners formally partner; both business records link."""
    ensure_society(first)
    ensure_society(second)
    first_business = dict((first.career or {}).get("business") or {})
    second_business = dict((second.career or {}).get("business") or {})
    if not first_business or not second_business:
        return {"partnered": False, "reason": "both-owners-need-a-business"}
    for owner, other, business in ((first, second, first_business), (second, first, second_business)):
        partners = list(business.get("partners") or [])
        if str(other.npc_id) not in partners:
            partners.append(str(other.npc_id))
        business["partners"] = partners
        career = dict(owner.career)
        career["business"] = business
        owner.career = career
    npc_life.apply_social_event(first, str(second.npc_id), "work_together", now=day, note="partners")
    npc_life.apply_social_event(second, str(first.npc_id), "work_together", now=day, note="partners")
    npc_life.remember_friend_event(first, friend_id=str(second.npc_id), what="Formed a business partnership", now=day, valence=0.5)
    npc_life.remember_friend_event(second, friend_id=str(first.npc_id), what="Formed a business partnership", now=day, valence=0.5)
    return {"partnered": True, "partners": [str(first.npc_id), str(second.npc_id)]}


def dissolve_partnership(first: Any, second: Any, *, day: float) -> Dict[str, Any]:
    for owner, other in ((first, second), (second, first)):
        career = dict(owner.career or {})
        business = dict(career.get("business") or {})
        if not business:
            continue
        business["partners"] = [p for p in business.get("partners") or [] if p != str(other.npc_id)]
        career["business"] = business
        owner.career = career
    npc_life.apply_social_event(first, str(second.npc_id), "conflict", now=day, note="partnership ended")
    npc_life.apply_social_event(second, str(first.npc_id), "conflict", now=day, note="partnership ended")
    return {"dissolved": True}


def collaborate_business(first: Any, second: Any, *, day: float) -> Dict[str, Any]:
    """A joint promotion: both businesses share the cost and the reputation."""
    first_business = dict((first.career or {}).get("business") or {})
    second_business = dict((second.career or {}).get("business") or {})
    if not first_business or not second_business:
        return {"collaborated": False}
    cost = 10.0
    if not spend(first, cost, day=day, reason="joint promotion") or not spend(second, cost, day=day, reason="joint promotion"):
        return {"collaborated": False, "reason": "cannot-afford"}
    for owner, business in ((first, first_business), (second, second_business)):
        business["reputation"] = round(npc_life.clamp(float(business.get("reputation", 0.5)) + 0.05), 4)
        career = dict(owner.career)
        career["business"] = business
        owner.career = career
    npc_life.apply_social_event(first, str(second.npc_id), "work_together", now=day, note="collaboration")
    npc_life.apply_social_event(second, str(first.npc_id), "work_together", now=day, note="collaboration")
    return {"collaborated": True, "cost_each": cost}


def compete_business(state: Any, rival: Any, *, day: float) -> Dict[str, Any]:
    """Rival businesses compete: price, reputation and drive decide the edge."""
    ensure_society(state)
    ensure_society(rival)
    mine = dict((state.career or {}).get("business") or {})
    theirs = dict((rival.career or {}).get("business") or {})
    if not mine or not theirs:
        return {"competed": False}
    edge = (
        0.5 * float((state.personality or {}).get("competitiveness", 0.5))
        + 0.3 * float(mine.get("reputation", 0.5))
        - 0.3 * float(theirs.get("reputation", 0.5))
        - 0.2 * (float(mine.get("price_index", 1.0)) - float(theirs.get("price_index", 1.0)))
    )
    winner, loser = (state, rival) if edge >= 0 else (rival, state)
    winner_business = dict((winner.career or {}).get("business") or {})
    loser_business = dict((loser.career or {}).get("business") or {})
    winner_business["reputation"] = round(npc_life.clamp(float(winner_business.get("reputation", 0.5)) + 0.03), 4)
    loser_business["reputation"] = round(npc_life.clamp(float(loser_business.get("reputation", 0.5)) - 0.02), 4)
    for owner, business in ((winner, winner_business), (loser, loser_business)):
        career = dict(owner.career)
        career["business"] = business
        owner.career = career
    npc_life.apply_social_event(state, str(rival.npc_id), "conflict" if edge < 0 else "chat", now=day, note="business rivalry")
    npc_life.apply_social_event(rival, str(state.npc_id), "conflict" if edge >= 0 else "chat", now=day, note="business rivalry")
    npc_life.trigger_emotion(loser, "frustration", 0.15, reason="losing customers", now=day)
    return {"competed": True, "winner": str(winner.npc_id), "edge": round(edge, 4)}


def expand_business(state: Any, *, cost: float = 100.0, day: float) -> Dict[str, Any]:
    """Invest in a business to raise its capacity and standing."""
    ensure_society(state)
    career = dict(state.career or {})
    business = dict(career.get("business") or {})
    if not business:
        return {"expanded": False, "reason": "no-business"}
    if not spend(state, cost, day=day, reason=f"expanding {business.get('name')}"):
        return {"expanded": False, "reason": "cannot-afford"}
    business["capacity"] = round(float(business.get("capacity", 1.0)) + 0.5, 2)
    business["reputation"] = round(npc_life.clamp(float(business.get("reputation", 0.5)) + 0.06), 4)
    history = list(business.get("history") or [])
    history.append({"day": round(float(day), 3), "kind": "expanded", "cost": _money(cost)})
    business["history"] = history[-20:]
    career["business"] = business
    state.career = career
    npc_life.trigger_emotion(state, "excitement", 0.25, reason="expanding the business", now=day)
    return {"expanded": True, "capacity": business["capacity"], "reputation": business["reputation"]}


# ── Education depth ────────────────────────────────────────────────────

def learning_style(state: Any) -> Dict[str, Any]:
    ensure_society(state)
    education = state.education or {}
    personality = state.personality or {}
    style = str(education.get("learning_style", "social"))
    weights = {
        "hands_on": round(0.5 * float(personality.get("adaptability", 0.5)) + 0.3 * float(personality.get("curiosity", 0.5)), 4),
        "reading": round(0.5 * float(personality.get("intelligence", 0.5)) + 0.3 * float(personality.get("discipline", 0.5)), 4),
        "social": round(0.5 * npc_life.extraversion(personality) + 0.3 * float(personality.get("friendliness", 0.5)), 4),
    }
    preferred = max(weights, key=lambda key: (weights[key], key))
    return {"style": style, "preferred": preferred, "weights": weights, "bonus": round(weights[preferred], 4)}


def set_learning_goal(state: Any, skill: str, *, target: float = 1.0, priority: float = 0.5, day: float = 0.0) -> Dict[str, Any]:
    ensure_society(state)
    education = dict(state.education)
    goals = [dict(goal) for goal in (education.get("learning_goals") or []) if isinstance(goal, dict)]
    goals = [goal for goal in goals if goal.get("skill") != skill]
    goal = {"skill": skill, "target": round(npc_life.clamp(target), 4), "priority": round(npc_life.clamp(priority), 4), "created": round(float(day), 4)}
    goals.append(goal)
    education["learning_goals"] = goals[-8:]
    state.education = education
    return goal


def pursue_learning(state: Any, *, day: float) -> Dict[str, Any]:
    """Work on the highest-priority learning goal: enrol if needed, else study."""
    ensure_society(state)
    goals = [goal for goal in (state.education or {}).get("learning_goals") or [] if isinstance(goal, dict)]
    if not goals:
        return {"pursued": False, "reason": "no-goals"}
    goals.sort(key=lambda goal: (-float(goal.get("priority", 0.5)), str(goal.get("skill"))))
    goal = goals[0]
    skill = str(goal["skill"])
    current = float((state.career or {}).get("skills", {}).get(skill, 0.0))
    if current >= float(goal.get("target", 1.0)):
        return {"pursued": False, "reason": "goal-reached", "skill": skill}
    if not (state.education or {}).get("programme"):
        for programme, spec in EDUCATION_PROGRAMMES.items():
            if spec["skill"] == skill:
                enrolled = enrol(state, programme, day=day)
                if enrolled.get("enrolled"):
                    return {"pursued": True, "action": "enrolled", "programme": programme, "skill": skill}
    studied = study(state, 2.0, day=day)
    return {"pursued": bool(studied.get("studied")), "action": "studied", "skill": skill, "progress": studied.get("progress")}


def school_day(state: Any, *, day: float) -> Dict[str, Any]:
    """Attendance for students: school for the young, programme study for the rest."""
    ensure_society(state)
    age = age_years(state, day)
    education = dict(state.education)
    if age < CHILD_AGE:
        education["attendance"] = int(education.get("attendance", 0)) + 1
        state.education = education
        if int(education["attendance"]) % 28 == 0:
            learn_skill(state, "study", 0.05)
        return {"attended": "school", "attendance": education["attendance"]}
    if education.get("programme"):
        education["attendance"] = int(education.get("attendance", 0)) + 1
        state.education = education
        studied = study(state, 1.5, day=day)
        return {"attended": "programme", "attendance": education["attendance"], "study": studied}
    return {"attended": None}


def decay_skills(state: Any, *, days: float = 1.0) -> Dict[str, Any]:
    """Skills the NPC no longer uses fade slowly; current-job skills do not."""
    ensure_society(state)
    career = dict(state.career or {})
    skills = dict(career.get("skills") or {})
    current = set(_profile(str(career.get("occupation", "resident")))["skills"])
    programme_skill = None
    programme = (state.education or {}).get("programme")
    if programme:
        programme_skill = EDUCATION_PROGRAMMES.get(programme, {}).get("skill")
    decayed: Dict[str, float] = {}
    for skill, value in skills.items():
        if skill in current or skill == programme_skill:
            continue
        new_value = round(max(0.0, float(value) - 0.005 * max(0.0, days)), 4)
        if new_value != float(value):
            decayed[skill] = new_value
        skills[skill] = new_value
    career["skills"] = skills
    state.career = career
    return {"decayed": decayed}


def skill_employment_opportunities(state: Any) -> List[Dict[str, Any]]:
    """Postings ranked with the skill premium this NPC could earn there."""
    postings = job_postings(state)
    skills = (state.career or {}).get("skills") or {}
    for posting in postings:
        needed = OCCUPATION_PROFILES.get(posting["occupation"], DEFAULT_PROFILE)["skills"]
        owned = [float(skills.get(skill, 0.0)) for skill in needed]
        premium = sum(owned) / len(owned) if owned else 0.0
        posting["skill_premium"] = round(premium, 4)
        posting["expected_salary"] = round(float(posting["salary_per_day"]) * (1.0 + 0.5 * premium), 2)
    postings.sort(key=lambda posting: (-posting["expected_salary"], posting["occupation"]))
    return postings


def skill_economy(state: Any) -> Dict[str, Any]:
    """How this NPC's skills translate into earnings power."""
    ensure_society(state)
    skills = (state.career or {}).get("skills") or {}
    average = sum(float(value) for value in skills.values()) / len(skills) if skills else 0.0
    salary = _money((state.career or {}).get("salary_per_day"))
    return {
        "average_skill": round(average, 4),
        "current_salary": salary,
        "expected_salary": round(salary * (1.0 + 0.5 * average), 2),
        "negotiable": round(salary * 0.5 * average, 2),
        "skills": dict(skills),
    }


def negotiate_salary(state: Any, *, day: float) -> Dict[str, Any]:
    """Ask for a raise backed by skills, performance and confidence."""
    economy = skill_economy(state)
    personality = state.personality or {}
    leverage = npc_life.clamp(
        0.5 * float(economy["average_skill"])
        + 0.3 * float((state.career or {}).get("performance", 0.5))
        + 0.2 * float(personality.get("confidence", 0.5))
    )
    if leverage < 0.5:
        npc_life.trigger_emotion(state, "disappointment", 0.15, reason="a refused raise", now=day)
        return {"raised": False, "leverage": round(leverage, 4)}
    career = dict(state.career or {})
    raise_amount = round(_money(career.get("salary_per_day")) * 0.1 * leverage, 2)
    career["salary_per_day"] = round(_money(career.get("salary_per_day")) + raise_amount, 2)
    state.career = career
    finances = dict(state.finances)
    finances["salary_per_day"] = career["salary_per_day"]
    state.finances = finances
    npc_life.trigger_emotion(state, "confidence", 0.2, reason="a raise", now=day)
    return {"raised": True, "amount": raise_amount, "salary": career["salary_per_day"], "leverage": round(leverage, 4)}


# ── Advanced: the autonomous economy ──────────────────────────────────

def autonomous_economy(states: Sequence[Any], day: float) -> Dict[str, Any]:
    """Run one day of economic life without a player.

    Every NPC works, meets the market, operates a business if they own one and
    reacts to hardship. All money moves through the same primitives, so the
    total across the population is conserved except for wages created by work.
    """
    people = sorted([state for state in states if state is not None], key=lambda state: str(state.npc_id))
    if not people:
        return {"day": int(day), "people": 0, "results": []}
    demand = demand_from_population(people)
    results: List[Dict[str, Any]] = []
    for state in people:
        ensure_society(state)
        results.append({
            "npc_id": str(state.npc_id),
            "career": career_day(state, day),
            "market": market_conditions(state, day),
            "business": business_day(state, day, demand_boost=demand / len(people)),
            "hardship": apply_hardship(state, day=day),
            "wealth_band": wealth_band(state),
        })
    return {
        "day": int(day), "people": len(people), "demand": demand,
        "total_wealth": round(sum(net_worth(state) for state in people), 2),
        "results": results,
    }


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
        "net_worth": net_worth(state),
        "wealth_band": wealth_band(state),
        "stability": financial_stability(state),
        "career_satisfaction": career_satisfaction(state),
        "workplace_reputation": workplace_reputation(state),
        "household": household_members(state),
        "attachment": neighbourhood_attachment(state),
    }


__all__ = [
    "CHILD_AGE", "DAYS_PER_YEAR", "EDUCATION_PROGRAMMES", "OCCUPATION_PROFILES", "RETIREMENT_AGE",
    "add_roommate", "age_years", "allow_entry", "apply_for_job", "apply_hardship",
    "apply_occupation_schedule", "business_day", "buy_furniture", "career_day",
    "career_preferences", "career_satisfaction", "caregiving", "close_business",
    "colleague_day", "collaborate_business", "compete_business", "consider_career_move",
    "consider_moving", "cook", "customer_loyalty", "decay_skills", "demand_from_population",
    "demote", "dismiss", "dissolve_partnership", "domestic_schedule", "earn",
    "economic_consequence", "economy_day", "enrol", "ensure_society", "evaluate_financial_goals",
    "expand_business", "family_disagreement", "family_gathering", "family_history",
    "family_loan", "family_member_id", "family_members", "family_reputation",
    "family_support", "financial_emergency", "financial_pressure", "financial_stability",
    "form_partnership", "graduate", "haggled_price", "hire_employee", "home_decor_preferences",
    "household_dispute", "household_inventory", "household_members", "hardship",
    "inherit_business", "inherit_estate", "intergenerational_time", "job_postings",
    "learn_skill", "learning_style", "life_history", "life_stage", "maintain_home",
    "market_conditions", "move_home", "negotiate_salary", "neighbourhood_attachment",
    "net_worth", "open_business", "open_restaurant", "promote", "purchase",
    "pursue_learning", "receive_visitor", "remove_roommate", "repay_loan", "request_promotion",
    "resign", "restock_business", "restock_from_supplier", "retire", "school_day",
    "seed_family", "sell_business", "serve_customer", "set_business_price",
    "set_financial_goal", "set_learning_goal", "settle_day", "shopping_preferences",
    "skill_economy", "skill_employment_opportunities", "society_day", "society_payload",
    "spend", "study", "sync_family_life_stages", "take_loan", "teach", "transfer",
    "wallet_balance", "wealth_band", "work_shift", "workplace_conflict",
    "workplace_friendships", "workplace_relationships", "workplace_reputation",
]
