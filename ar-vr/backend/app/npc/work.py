"""NPC 2.0 career choices and workplace life.

Focused part of the society record; depends on the core society
primitives and is imported lazily by society.py where needed.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import habits as npc_habits, life as npc_life, society as npc_society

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
    npc_society.ensure_society(state)
    career = state.career or {}
    prefs = career_preferences(state)
    max_salary = max(float(profile["salary"]) for profile in npc_society.OCCUPATION_PROFILES.values()) or 1.0
    aspects = {
        "security": 1.0 if career.get("status") in ("employed", "business_owner") else 0.2,
        "growth": npc_life.clamp(float(career.get("level", 1)) / float(len(npc_society.TITLE_LADDER))),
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
    npc_society.ensure_society(state)
    prefs = career_preferences(state)
    satisfaction = career_satisfaction(state)
    career = state.career or {}
    status = str(career.get("status", "employed"))
    reasons = [f"satisfaction {satisfaction['satisfaction']:.2f}", f"weakest {satisfaction['weakest']}"]
    if status in ("unemployed", "retired"):
        postings = npc_society.job_postings(state)
        if not postings:
            return {"action": "stay", "reasons": reasons + ["no postings"]}
        best = max(postings, key=lambda posting: posting["score"] + 0.2 * prefs["income"] * float(posting.get("salary_per_day", 0.0)) / 100.0)
        outcome = npc_society.apply_for_job(state, best, day=day)
        return {"action": "apply", "posting": best, "outcome": outcome, "reasons": reasons}
    if status == "business_owner":
        if float((state.emotions or {}).get("exhaustion", 0.0)) > 0.8 and float(prefs["security"]) < 0.5:
            return {"action": "consider_selling", "reasons": reasons + ["exhausted"]}
        return {"action": "run_business", "reasons": reasons}
    if float((state.emotions or {}).get("exhaustion", 0.0)) > 0.85 and float(prefs["security"]) < 0.6:
        resigned = npc_society.resign(state, day=day)
        return {"action": "npc_society.resign", "outcome": resigned, "reasons": reasons + ["burned out"]}
    if satisfaction["satisfaction"] < 0.45 and float(prefs["growth"]) > 0.5:
        postings = npc_society.job_postings(state)
        if postings and float(postings[0]["fit"]) > 0.3:
            outcome = npc_society.apply_for_job(state, postings[0], day=day)
            return {"action": "apply", "posting": postings[0], "outcome": outcome, "reasons": reasons}
    if float(career.get("performance", 0.5)) > 0.7 and float(prefs["growth"]) > 0.5:
        return {"action": "seek_promotion", "outcome": request_promotion(state, day=day), "reasons": reasons}
    return {"action": "stay", "reasons": reasons}


def request_promotion(state: Any, *, day: float) -> Dict[str, Any]:
    npc_society.ensure_society(state)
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
        return {"promoted": True, **npc_society.promote(state, day=day)}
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
    npc_society.ensure_society(state)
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
    npc_society.ensure_society(state)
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
    npc_society.ensure_society(state)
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
    npc_society.ensure_society(state)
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
        **npc_habits.evolve_routine(
            state, activity="work", place=place, from_hour=start, to_hour=end,
            days=("weekday",), reason=f"my {career.get('occupation')} shift", now=now,
        ),
        "hours": [start, end],
    }


