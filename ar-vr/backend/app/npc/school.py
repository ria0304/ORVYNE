"""NPC 2.0 education, learning goals and skills.

Focused part of the society record; depends on the core society
primitives and is imported lazily by society.py where needed.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import life as npc_life, society as npc_society

# ── Education depth ────────────────────────────────────────────────────

def learning_style(state: Any) -> Dict[str, Any]:
    npc_society.ensure_society(state)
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
    npc_society.ensure_society(state)
    education = dict(state.education)
    goals = [dict(goal) for goal in (education.get("learning_goals") or []) if isinstance(goal, dict)]
    goals = [goal for goal in goals if goal.get("skill") != skill]
    goal = {"skill": skill, "target": round(npc_life.clamp(target), 4), "priority": round(npc_life.clamp(priority), 4), "created": round(float(day), 4)}
    goals.append(goal)
    education["learning_goals"] = goals[-8:]
    state.education = education
    return goal


def pursue_learning(state: Any, *, day: float) -> Dict[str, Any]:
    """Work on the highest-priority learning goal: npc_society.enrol if needed, else npc_society.study."""
    npc_society.ensure_society(state)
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
        for programme, spec in npc_society.EDUCATION_PROGRAMMES.items():
            if spec["skill"] == skill:
                enrolled = npc_society.enrol(state, programme, day=day)
                if enrolled.get("enrolled"):
                    return {"pursued": True, "action": "enrolled", "programme": programme, "skill": skill}
    studied = npc_society.study(state, 2.0, day=day)
    return {"pursued": bool(studied.get("studied")), "action": "studied", "skill": skill, "progress": studied.get("progress")}


def school_day(state: Any, *, day: float) -> Dict[str, Any]:
    """Attendance for students: school for the young, programme npc_society.study for the rest."""
    npc_society.ensure_society(state)
    age = npc_society.age_years(state, day)
    education = dict(state.education)
    if age < npc_society.CHILD_AGE:
        education["attendance"] = int(education.get("attendance", 0)) + 1
        state.education = education
        if int(education["attendance"]) % 28 == 0:
            npc_society.learn_skill(state, "npc_society.study", 0.05)
        return {"attended": "school", "attendance": education["attendance"]}
    if education.get("programme"):
        education["attendance"] = int(education.get("attendance", 0)) + 1
        state.education = education
        studied = npc_society.study(state, 1.5, day=day)
        return {"attended": "programme", "attendance": education["attendance"], "npc_society.study": studied}
    return {"attended": None}


def decay_skills(state: Any, *, days: float = 1.0) -> Dict[str, Any]:
    """Skills the NPC no longer uses fade slowly; current-job skills do not."""
    npc_society.ensure_society(state)
    career = dict(state.career or {})
    skills = dict(career.get("skills") or {})
    current = set(npc_society._profile(str(career.get("occupation", "resident")))["skills"])
    programme_skill = None
    programme = (state.education or {}).get("programme")
    if programme:
        programme_skill = npc_society.EDUCATION_PROGRAMMES.get(programme, {}).get("skill")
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
    postings = npc_society.job_postings(state)
    skills = (state.career or {}).get("skills") or {}
    for posting in postings:
        needed = npc_society.OCCUPATION_PROFILES.get(posting["occupation"], npc_society.DEFAULT_PROFILE)["skills"]
        owned = [float(skills.get(skill, 0.0)) for skill in needed]
        premium = sum(owned) / len(owned) if owned else 0.0
        posting["skill_premium"] = round(premium, 4)
        posting["expected_salary"] = round(float(posting["salary_per_day"]) * (1.0 + 0.5 * premium), 2)
    postings.sort(key=lambda posting: (-posting["expected_salary"], posting["occupation"]))
    return postings


def skill_economy(state: Any) -> Dict[str, Any]:
    """How this NPC's skills translate into earnings power."""
    npc_society.ensure_society(state)
    skills = (state.career or {}).get("skills") or {}
    average = sum(float(value) for value in skills.values()) / len(skills) if skills else 0.0
    salary = npc_society._money((state.career or {}).get("salary_per_day"))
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
    raise_amount = round(npc_society._money(career.get("salary_per_day")) * 0.1 * leverage, 2)
    career["salary_per_day"] = round(npc_society._money(career.get("salary_per_day")) + raise_amount, 2)
    state.career = career
    finances = dict(state.finances)
    finances["salary_per_day"] = career["salary_per_day"]
    state.finances = finances
    npc_life.trigger_emotion(state, "confidence", 0.2, reason="a raise", now=day)
    return {"raised": True, "amount": raise_amount, "salary": career["salary_per_day"], "leverage": round(leverage, 4)}


