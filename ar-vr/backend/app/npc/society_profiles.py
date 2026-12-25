"""NPC society profiles and lazily created defaults.

Occupation and education catalogues plus the deterministic default records
(career, finances, housing, family, education) for an NPC that has never been
simulated. Pure data and pure functions; no dependency on the society runtime.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, Sequence, Tuple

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
    "bar tender": {"salary": 85.0, "workplace": "cafe", "skills": ("mixology", "service"), "title": "Bar tender"},    "chef": {"salary": 95.0, "workplace": "cafe", "skills": ("culinary", "service"), "title": "Chef"},    "barista lead": {"salary": 88.0, "workplace": "cafe", "skills": ("service", "management"), "title": "Barista lead"},    "shop manager": {"salary": 105.0, "workplace": "boutique", "skills": ("retail", "stock", "management"), "title": "Shop manager"},    "sales associate": {"salary": 65.0, "workplace": "boutique", "skills": ("retail", "customer service"), "title": "Sales associate"},    "office assistant": {"salary": 70.0, "workplace": "studio", "skills": ("administration", "organization"), "title": "Office assistant"},    "intern": {"salary": 35.0, "workplace": "studio", "skills": ("training", "observation"), "title": "Intern"},    " apprentice": {"salary": 45.0, "workplace": "market", "skills": ("trade", "mentoring"), "title": "Apprentice"},    "freelancer": {"salary": 70.0, "workplace": "studio", "skills": ("flexible", "self management"), "title": "Freelancer"},    "consultant": {"salary": 120.0, "workplace": "studio", "skills": ("analysis", "advice"), "title": "Consultant"},    "manager": {"salary": 115.0, "workplace": "studio", "skills": ("management", "leadership"), "title": "Manager"},    "director": {"salary": 150.0, "workplace": "studio", "skills": ("strategy", "leadership"), "title": "Director"},    "executive": {"salary": 200.0, "workplace": "studio", "skills": ("governance", "strategy"), "title": "Executive"},    "retired": {"salary": 0.0, "workplace": "home", "skills": ("wisdom", "mentoring"), "title": "Retired"},    "part timer": {"salary": 45.0, "workplace": "boutique", "skills": ("retail", "flexible"), "title": "Part-time"},    "contractor": {"salary": 95.0, "workplace": "market", "skills": ("trade", "project management"), "title": "Contractor"},    "coach": {"salary": 80.0, "workplace": "park", "skills": ("training", "motivation"), "title": "Coach"},    "librarian": {"salary": 55.0, "workplace": "garden", "skills": ("cataloging", "quiet service"), "title": "Librarian"},    "park ranger": {"salary": 68.0, "workplace": "garden", "skills": ("conservation", "public safety"), "title": "Park ranger"},    "negotiator": {"salary": 100.0, "workplace": "studio", "skills": ("negotiation", "conflict resolution"), "title": "Negotiator"},}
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


