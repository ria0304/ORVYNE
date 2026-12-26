"""NPC 2.0 business ownership, competition and partnerships.

Focused part of the society record; depends on the core society
primitives and is imported lazily by society.py where needed.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from .. import database
from . import goals as npc_goals
from . import life as npc_life
from . import society as npc_society

# ── Business competitiveness ───────────────────────────────────────────

def open_restaurant(state: Any, *, name: str, day: float, capital: float = 120.0) -> Dict[str, Any]:
    """Open a restaurant business with a kitchen-capable profile."""
    return npc_society.open_business(state, name=name, kind="restaurant", day=day, capital=capital)


def restock_business(state: Any, *, units: int, day: float, unit_cost: float = 2.0) -> Dict[str, Any]:
    """Buy stock for a business; no stock is added unless the money moved."""
    npc_society.ensure_society(state)
    career = dict(state.career or {})
    business = dict(career.get("business") or {})
    if not business:
        return {"restocked": False, "reason": "no-business"}
    units = max(0, int(units))
    cost = round(units * npc_society._money(unit_cost), 2)
    if not npc_society.spend(state, cost, day=day, reason=f"{business.get('name')} stock"):
        return {"restocked": False, "reason": "cannot-afford"}
    business["stock"] = int(business.get("stock", 0)) + units
    history = list(business.get("history") or [])
    history.append({"day": round(float(day), 3), "kind": "restock", "units": units, "cost": cost})
    business["history"] = history[-20:]
    career["business"] = business
    state.career = career
    return {"restocked": True, "units": units, "cost": cost, "stock": business["stock"]}


def restock_from_supplier(state: Any, supplier: Any, *, units: int, day: float, unit_cost: float = 2.0) -> Dict[str, Any]:
    """Order stock from another NPC supplier; payment and goods move together."""
    npc_society.ensure_society(state)
    npc_society.ensure_society(supplier)
    career = dict(state.career or {})
    business = dict(career.get("business") or {})
    if not business:
        return {"restocked": False, "reason": "no-business"}
    units = max(0, int(units))
    cost = round(units * npc_society._money(unit_cost), 2)
    if not npc_society.transfer(state, supplier, cost, day=day, reason=f"{business.get('name')} stock from {supplier.npc_id}"):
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
    npc_society.ensure_society(owner)
    npc_society.ensure_society(customer)
    career = dict(owner.career or {})
    business = dict(career.get("business") or {})
    if not business:
        return {"served": False, "reason": "no-business"}
    stock = int(business.get("stock", 0))
    if stock <= 0:
        return {"served": False, "reason": "out-of-stock"}
    asking = npc_society._money(price if price is not None else 8.0 * float(business.get("price_index", 1.0)))
    purchase_result = npc_society.purchase(customer, asking, day=day, item=str(business.get("name", "item")))
    if not purchase_result.get("bought"):
        return {"served": False, "reason": purchase_result.get("reason", "declined"), "price": asking}
    npc_society.earn(owner, asking, day=day, reason=f"{business.get('name')} sale")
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
    npc_society.ensure_society(customer)
    return int(((customer.finances or {}).get("loyalty") or {}).get(str(owner_id), 0))


def form_partnership(first: Any, second: Any, *, day: float) -> Dict[str, Any]:
    """Two business owners formally partner; both business records link."""
    npc_society.ensure_society(first)
    npc_society.ensure_society(second)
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
    npc_goals.remember_friend_event(first, friend_id=str(second.npc_id), what="Formed a business partnership", now=day, valence=0.5)
    npc_goals.remember_friend_event(second, friend_id=str(first.npc_id), what="Formed a business partnership", now=day, valence=0.5)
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
    if not npc_society.spend(first, cost, day=day, reason="joint promotion") or not npc_society.spend(second, cost, day=day, reason="joint promotion"):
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
    npc_society.ensure_society(state)
    npc_society.ensure_society(rival)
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
    npc_society.ensure_society(state)
    career = dict(state.career or {})
    business = dict(career.get("business") or {})
    if not business:
        return {"expanded": False, "reason": "no-business"}
    if not npc_society.spend(state, cost, day=day, reason=f"expanding {business.get('name')}"):
        return {"expanded": False, "reason": "cannot-afford"}
    business["capacity"] = round(float(business.get("capacity", 1.0)) + 0.5, 2)
    business["reputation"] = round(npc_life.clamp(float(business.get("reputation", 0.5)) + 0.06), 4)
    history = list(business.get("history") or [])
    history.append({"day": round(float(day), 3), "kind": "expanded", "cost": npc_society._money(cost)})
    business["history"] = history[-20:]
    career["business"] = business
    state.career = career
    npc_life.trigger_emotion(state, "excitement", 0.25, reason="expanding the business", now=day)
    return {"expanded": True, "capacity": business["capacity"], "reputation": business["reputation"]}




def _mutual_affinity(first: Any, second: Any) -> float:
    """Weakest link in the two directional relationship records (0 if absent)."""
    a_to_b = (first.relationships or {}).get(str(second.npc_id)) or {}
    b_to_a = (second.relationships or {}).get(str(first.npc_id)) or {}
    if not isinstance(a_to_b, dict) or not isinstance(b_to_a, dict):
        return 0.0
    values = [
        float(a_to_b.get("trust", 0.0)), float(b_to_a.get("trust", 0.0)),
        float(a_to_b.get("affection", 0.0)), float(b_to_a.get("affection", 0.0)),
    ]
    return min(values)


def emergent_partnerships(
    db: Any,
    gateway_id: str,
    *,
    now: float,
    limit: int = 2,
    scan_limit: int = 500,
    threshold: float = 0.4,
) -> Dict[str, Any]:
    """Pair mutually warm NPC business owners into formal partnerships.

    Runs after the population sweep in separate lease-guarded transactions.
    Both owners must hold a business, not already be partners, and have a
    mutual trust/affection floor. The relationship engine already records the
    social history; this turns it into a persistent business consequence.
    """
    from . import runtime as npc_runtime

    moment = float(now)
    states = (
        db.query(database.NpcLifeState)
        .order_by(database.NpcLifeState.simulated_until.desc())
        .limit(max(1, int(scan_limit)))
        .all()
    )
    owners = [state for state in states if (state.career or {}).get("business")]
    formed: list[dict[str, str]] = []
    skipped = []
    for index, first in enumerate(owners):
        if len(formed) >= max(0, int(limit)):
            break
        for second in owners[index + 1:]:
            if len(formed) >= max(0, int(limit)):
                break
            if str(first.npc_id) == str(second.npc_id):
                continue
            first_business = dict((first.career or {}).get("business") or {})
            second_business = dict((second.career or {}).get("business") or {})
            if (
                str(second.npc_id) in (first_business.get("partners") or [])
                or str(first.npc_id) in (second_business.get("partners") or [])
            ):
                continue
            if _mutual_affinity(first, second) < float(threshold):
                continue

            first_lease = npc_runtime.acquire_lease(db, str(first.npc_id), gateway_id, now=moment)
            if not first_lease.get("acquired"):
                continue
            second_lease = npc_runtime.acquire_lease(db, str(second.npc_id), gateway_id, now=moment)
            if not second_lease.get("acquired"):
                npc_runtime.release_lease(db, str(first.npc_id), gateway_id)
                db.commit()
                continue
            try:
                db.refresh(first)
                db.refresh(second)
                if _mutual_affinity(first, second) < float(threshold):
                    skipped.append({"first": str(first.npc_id), "second": str(second.npc_id), "reason": "affinity-changed"})
                    continue
                outcome = form_partnership(first, second, day=moment)
                if outcome.get("partnered"):
                    npc_life.save(db, first)
                    npc_life.save(db, second)
                    formed.append({"first": str(first.npc_id), "second": str(second.npc_id)})
                else:
                    skipped.append({"first": str(first.npc_id), "second": str(second.npc_id), "reason": outcome.get("reason", "not-partnered")})
            except Exception as exc:  # noqa: BLE001 - isolate one failed pairing
                db.rollback()
                skipped.append({"first": str(first.npc_id), "second": str(second.npc_id), "reason": "error", "detail": str(exc)[:120]})
            finally:
                npc_runtime.release_lease(db, str(first.npc_id), gateway_id)
                npc_runtime.release_lease(db, str(second.npc_id), gateway_id)
                db.commit()
    return {"formed": formed, "skipped": skipped}
