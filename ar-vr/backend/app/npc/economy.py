"""NPC 2.0 economy, goals, hardship and the autonomous market.

Focused part of the society record; depends on the core society
primitives and is imported lazily by society.py where needed.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import goals as npc_goals, life as npc_life, society as npc_society

# ── Economy beyond the basics ───────────────────────────────────────────

def net_worth(state: Any) -> float:
    npc_society.ensure_society(state)
    finances = state.finances or {}
    business = (state.career or {}).get("business") or {}
    business_value = 120.0 * (1.0 + float(business.get("reputation", 0.0))) if business else 0.0
    return round(
        npc_society._money(finances.get("wallet"))
        + npc_society._money(finances.get("savings"))
        - npc_society._money(finances.get("debt"))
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
    npc_society.ensure_society(state)
    finances = state.finances or {}
    income = max(1.0, npc_society._money(finances.get("salary_per_day")) + npc_society._money(finances.get("pension_per_day")))
    obligations = max(
        1.0,
        npc_society._money(finances.get("rent_per_day")) + npc_society._money(finances.get("utilities_per_day"))
        + npc_society._money(finances.get("food_per_day")) + npc_society._money(finances.get("transport_per_day")),
    )
    buffer = npc_society._money(finances.get("savings")) + npc_society._money(finances.get("wallet"))
    debt = npc_society._money(finances.get("debt"))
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
    npc_society.ensure_society(state)
    finances = dict(state.finances)
    goals = [dict(goal) for goal in (finances.get("goals") or []) if isinstance(goal, dict)]
    goal = {
        "name": str(name)[:120], "amount": round(npc_society._money(amount), 2), "priority": round(npc_life.clamp(priority), 4),
        "created": round(float(day), 4), "status": "active", "progress": 0.0,
    }
    goals = [existing for existing in goals if existing.get("name") != goal["name"]]
    goals.append(goal)
    finances["goals"] = goals[-10:]
    state.finances = finances
    return dict(goal)


def evaluate_financial_goals(state: Any, *, day: float) -> List[Dict[str, Any]]:
    """Measure progress from real savings, complete goals, drop hopeless ones."""
    npc_society.ensure_society(state)
    finances = dict(state.finances)
    available = npc_society._money(finances.get("wallet")) + npc_society._money(finances.get("savings"))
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
    npc_society.ensure_society(state)
    remaining = npc_society._money(cost)
    paid = 0.0
    from_wallet = min(npc_society.wallet_balance(state), remaining)
    if from_wallet > 0.0 and npc_society.spend(state, from_wallet, day=day, reason=reason or "emergency"):
        paid = round(paid + from_wallet, 2)
        remaining = round(remaining - from_wallet, 2)
    if remaining > 0.0:
        finances = dict(state.finances)
        savings = npc_society._money(finances.get("savings"))
        used = min(savings, remaining)
        if used > 0.0:
            finances["savings"] = round(savings - used, 2)
            finances["wallet"] = round(npc_society._money(finances.get("wallet")) + used, 2)
            state.finances = finances
            if npc_society.spend(state, used, day=day, reason=reason or "emergency"):
                paid = round(paid + used, 2)
                remaining = round(remaining - used, 2)
    loan = None
    if remaining > 0.0:
        loan = npc_society.take_loan(state, remaining, day=day, interest=0.08)
        if npc_society.spend(state, remaining, day=day, reason=reason or "emergency"):
            paid = round(paid + remaining, 2)
            remaining = 0.0
    npc_life.trigger_emotion(state, "anxiety", 0.3, reason="a financial emergency", now=day)
    finances = dict(state.finances)
    emergencies = list(finances.get("emergencies") or [])
    emergencies.append({"day": round(float(day), 3), "cost": npc_society._money(cost), "paid": paid, "reason": str(reason)[:160]})
    finances["emergencies"] = emergencies[-20:]
    state.finances = finances
    npc_life.remember_event(
        state, kind="event", content=f"Had an unexpected bill: {reason or 'emergency'} ({npc_society._money(cost)}).",
        day=day, importance=0.65, valence=-0.6,
    )
    return {"cost": npc_society._money(cost), "paid": round(paid, 2), "remaining": round(remaining, 2), "loan": loan}


def hardship(state: Any) -> Dict[str, Any]:
    npc_society.ensure_society(state)
    stability = financial_stability(state)
    finances = state.finances or {}
    severity = npc_life.clamp(
        0.6 * float(npc_society.financial_pressure(state)) + 0.4 * (1.0 - float(stability["score"]))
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
    npc_goals.set_objective(state, "Find more income", kind="personal", priority=0.8, now=day, reason="hardship")
    return {"hardship": True, "severity": condition["severity"], "band": condition["band"]}


def shopping_preferences(state: Any) -> Dict[str, Any]:
    npc_society.ensure_society(state)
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
    npc_society.ensure_society(state)
    preferences = shopping_preferences(state)
    favourites = {str(item) for item in preferences["favourites"] if item}
    ranked: List[Dict[str, Any]] = []
    for option in options:
        item = str(option.get("item") or "item")
        price = npc_society._money(option.get("price", 0.0))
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
    outcome = npc_society.purchase(state, best["price"], day=day, item=best["item"])
    return {"best": best, **outcome}


def market_conditions(state: Any, day: float) -> Dict[str, Any]:
    """Deterministic local market cycle (stable, boom or recession)."""
    npc_society.ensure_society(state)
    wave = npc_society._unit("market", int(day) // 7)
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
            npc_society._money(finances.get("debt")) / 200.0 + max(0.0, 50.0 - npc_society._money(finances.get("wallet"))) / 100.0
        )
        total += npc_life.clamp(0.6 - 0.5 * pressure)
    return round(total, 4)


def economic_consequence(state: Any, *, player_id: str, action: str, amount: float, day: float) -> Dict[str, Any]:
    """NPCs feel the economic fallout of player actions (jobs, closures, gifts)."""
    npc_society.ensure_society(state)
    value = npc_society._money(amount)
    if action in ("gift", "npc_society.spend", "invest"):
        npc_society.earn(state, value, day=day, reason=f"player {action}")
    elif action in ("fine", "theft", "loss"):
        npc_society.spend(state, value, day=day, reason=f"player {action}", allow_debt=True)
    npc_life.apply_social_event(state, player_id, "help" if action in ("gift", "invest") else "insult", now=day, entity_type="player")
    npc_life.remember_event(
        state, kind="interaction",
        content=f"The player's {action} changed my finances by {value}.",
        day=day, subject=player_id, participants=[player_id], importance=0.55,
        valence=0.5 if action in ("gift", "invest") else -0.5,
    )
    return {"action": action, "amount": value, "wallet": npc_society.wallet_balance(state), "band": wealth_band(state)}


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
        npc_society.ensure_society(state)
        results.append({
            "npc_id": str(state.npc_id),
            "career": npc_society.career_day(state, day),
            "market": market_conditions(state, day),
            "business": npc_society.business_day(state, day, demand_boost=demand / len(people)),
            "hardship": apply_hardship(state, day=day),
            "wealth_band": wealth_band(state),
        })
    return {
        "day": int(day), "people": len(people), "demand": demand,
        "total_wealth": round(sum(net_worth(state) for state in people), 2),
        "results": results,
    }


