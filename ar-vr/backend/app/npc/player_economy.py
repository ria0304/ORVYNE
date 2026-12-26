"""Bridge between NPC-owned businesses and the player credit economy.

NPC business owners can receive ORV patronage from players. The credits move
into the NPC's durable mall wallet (no credits are minted), raise the
business's standing and deepen the owner's relationship with the patron.
Later player-facing business features can let the NPC spend that wallet back
into player boutiques; this module only owns the inbound side.

Economy-aware NPC shopping: NPCs consider current economic conditions
(money supply, concentration, marketplace activity) when deciding to
spend credits at player boutiques, making their behaviour responsive
to the broader world economy.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from .. import database, mall
from . import life as npc_life

logger = logging.getLogger(__name__)

MAX_PATRONAGE_CREDITS = 500
MAX_NPC_SHOPPING_CREDITS = 100
NPC_SHOPPING_SCAN_LIMIT = 500
NPC_ECONOMY_SENSITIVITY = 0.3


def _business(state: Any) -> Dict[str, Any]:
    return dict((state.career or {}).get("business") or {})


def _ensure_npc_wallet(db: Any, npc_id: str) -> database.MallWallets:
    """Create a zero-credit wallet; ``get_wallet`` would seed 300 free credits."""
    row = db.query(database.MallWallets).filter_by(user_id=npc_id).first()
    if row is None:
        row = database.MallWallets(
            user_id=npc_id, credits=0, currency="ORV", stock={}, owned={}, version=0,
        )
        db.add(row)
        db.flush()
    return row


def patronize_business(
    db: Any,
    player_id: str,
    npc_id: str,
    *,
    amount: int,
    day: float,
    idempotency_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Move ORV patronage from a player to one NPC business owner."""
    state = npc_life.load_or_create(db, str(npc_id))
    business = _business(state)
    if not business:
        return {"patronized": False, "reason": "no-business", "status_code": 409, "detail": "That NPC does not operate a business."}
    try:
        credits = int(amount)
    except (TypeError, ValueError):
        credits = 0
    if credits < 1 or credits > MAX_PATRONAGE_CREDITS:
        return {
            "patronized": False, "reason": "invalid-amount", "status_code": 422,
            "detail": f"Patronage must be between 1 and {MAX_PATRONAGE_CREDITS} credits.",
        }

    token = " ".join(str(idempotency_key or "").split())[:80] or f"day-{int(day)}"
    key = f"npc-patronage:{state.npc_id}:{player_id}:{token}"[:128]
    _ensure_npc_wallet(db, str(state.npc_id))
    try:
        transfer = mall.transfer_credits(
            db, sender_id=player_id, receiver_id=str(state.npc_id), amount=credits,
            kind="npc_business_patronage",
            description=f"Patronage for {business.get('name') or state.npc_id}",
            idempotency_key=key, details={"npc_id": str(state.npc_id)}, commit=False,
        )
    except mall.MallError as exc:
        db.rollback()
        return {"patronized": False, "reason": getattr(exc, "reason", "mall-error"), "status_code": exc.status_code, "detail": exc.detail}

    wallet = db.query(database.MallWallets).filter_by(user_id=str(state.npc_id)).first()
    if transfer.get("replayed"):
        db.rollback()
        return {
            "patronized": True, "replayed": True, "amount": credits,
            "npc_id": str(state.npc_id), "business": {
                "name": business.get("name"), "kind": business.get("kind"),
                "reputation": business.get("reputation"),
                "patronage_total": business.get("patronage_total", 0.0),
            },
            "npc_wallet_credits": int(wallet.credits or 0) if wallet is not None else 0,
        }

    business["orv_revenue_total"] = round(float(business.get("orv_revenue_total", 0.0)) + credits, 2)
    business["patronage_total"] = round(float(business.get("patronage_total", 0.0)) + credits, 2)
    business["reputation"] = round(npc_life.clamp(float(business.get("reputation", 0.5)) + min(0.05, credits / 2000.0)), 4)
    patrons = list(business.get("patrons") or [])
    patrons.append({"user_id": player_id, "amount": credits, "day": round(float(day), 3)})
    business["patrons"] = patrons[-20:]
    career = dict(state.career or {})
    career["business"] = business
    state.career = career
    npc_life.apply_social_event(
        state, player_id, "help", magnitude=min(3.0, credits / 50.0),
        now=day, note="patronised my business", entity_type="player",
    )
    npc_life.remember_event(
        state, kind="interaction",
        content=f"{player_id} patronised {business.get('name') or 'my business'} with {credits} ORV.",
        day=day, subject=player_id, participants=[player_id], importance=0.6, valence=0.7,
    )
    npc_life.save(db, state)
    db.commit()
    return {
        "patronized": True, "replayed": False, "amount": credits,
        "npc_id": str(state.npc_id), "business": {
            "name": business.get("name"), "kind": business.get("kind"),
            "reputation": business.get("reputation"),
            "patronage_total": business.get("patronage_total", 0.0),
        },
        "npc_wallet_credits": int(wallet.credits or 0) if wallet is not None else 0,
        "relationship": dict((state.relationships or {}).get(player_id) or {}).get("kind"),
    }


def list_businesses(
    db: Any,
    *,
    query: str = "",
    limit: int = 50,
    scan_limit: int = NPC_SHOPPING_SCAN_LIMIT,
) -> Dict[str, Any]:
    """Public directory of NPC-owned businesses for player patronage."""
    needle = " ".join(str(query or "").lower().split())[:80]
    states = (
        db.query(database.NpcLifeState)
        .order_by(database.NpcLifeState.simulated_until.desc())
        .limit(max(1, int(scan_limit)))
        .all()
    )
    rows = []
    for state in states:
        business = _business(state)
        if not business:
            continue
        text = f"{state.npc_id} {state.name} {business.get('name')} {business.get('kind')}".lower()
        if needle and needle not in text:
            continue
        wallet = db.query(database.MallWallets).filter_by(user_id=str(state.npc_id)).first()
        rows.append({
            "npc_id": str(state.npc_id),
            "npc_name": state.name,
            "archetype": state.archetype,
            "business_name": business.get("name"),
            "kind": business.get("kind"),
            "reputation": float(business.get("reputation", 0.5)),
            "stock": int(business.get("stock", 0)),
            "patronage_total": float(business.get("patronage_total", 0.0)),
            "patron_count": len(business.get("patrons") or []),
            "orv_wallet_credits": int(wallet.credits or 0) if wallet is not None else 0,
            "current_place": state.current_place,
        })
    rows.sort(key=lambda row: (-row["reputation"], row["business_name"] or "", row["npc_id"]))
    bounded = max(1, min(int(limit or 50), 100))
    return {"businesses": rows[:bounded], "total": len(rows)}


def _world_hour(db: Any) -> Optional[float]:
    """World-clock hour (0..24) for shop opening hours, when one exists."""
    rows = (
        db.query(database.WorldStates)
        .order_by(database.WorldStates.id.asc())
        .limit(100)
        .all()
    )
    if not rows:
        return None
    canonical = rows[0]
    anchored = [row for row in rows if getattr(row, "game_clock_anchor_at", None) is not None]
    if anchored:
        from ..game import clock as game_clock

        canonical = min(
            anchored,
            key=lambda row: game_clock._as_utc(row.game_clock_anchor_at) is None,
        )
    value = getattr(canonical, "time_of_day", None)
    if value is None:
        return None
    return (float(value) % 1.0) * 24.0


def _buy_one(
    db: Any,
    state: Any,
    *,
    day_index: int,
    budget: int,
    hour: Optional[float] = None,
) -> Dict[str, Any]:
    from ..economy_health import snapshot as economy_snapshot
    from ..fashion.industry import boutiques

    rows = (
        db.query(database.FashionBoutique)
        .filter_by(status="open")
        .order_by(database.FashionBoutique.reputation.desc())
        .limit(20)
        .all()
    )

    # Get current economy state for NPC sensitivity adjustment
    try:
        econ_snapshot = economy_snapshot(db, window_days=7)
        gini = econ_snapshot.get("gini", 0.5)
        money_supply = econ_snapshot.get("money_supply", 0)
        # Adjust NPC spending budget based on economic conditions:
        # - In times of high concentration (wealthy few), NPCs save more
        # - In times of healthy circulation, NPCs spend more freely
        concentration_factor = max(0.0, min(1.0, gini))
        if concentration_factor > 0.7:
            # Economy concentrated - NPCs save 30% more
            effective_budget = int(budget * 0.7)
        elif concentration_factor > 0.5:
            # Moderate concentration - NPCs spend normally
            effective_budget = budget
        else:
            # Healthy circulation - NPCs spend 15% more as stimulus
            effective_budget = int(budget * 1.15)
    except Exception as e:
        logger.warning(f"Budget calculation error: {e}")
        effective_budget = budget

    candidates: List[tuple] = []
    for row in rows:
        # Residents only shop while the shutters are up.
        if not boutiques.is_open_at(row, hour):
            continue
        multiplier = float(row.price_multiplier or 1.0)
        for entry in row.stock or []:
            if int(entry.get("qty", 0)) < 1:
                continue
            price = int(round(int(entry.get("price", 0)) * multiplier))
            if 0 < price <= effective_budget:
                candidates.append((price, -int(row.reputation or 0), row.boutique_id, str(entry.get("item_id"))))
    candidates.sort()
    for price, _negative_reputation, boutique_id, item_id in candidates:
        try:
            result = boutiques.npc_purchase(
                db, str(state.npc_id), boutique_id, item_id, 1,
                idempotency_token=f"day-{day_index}", commit=False,
            )
        except Exception as exc:  # noqa: BLE001 - one broken shop must not stop the sweep
            return {"purchased": False, "reason": "purchase-failed", "detail": str(exc)[:120], "price": price}
        return {"purchased": not result.get("replayed"), "replayed": bool(result.get("replayed")), **result}
    return {"purchased": False, "reason": "no-affordable-stock"}


def shop_local_boutiques(
    db: Any,
    gateway_id: str,
    *,
    now: float,
    limit: int = 5,
    scan_limit: int = NPC_SHOPPING_SCAN_LIMIT,
) -> Dict[str, Any]:
    """Let funded NPC business owners buy stock from player boutiques.

    Runs after the population tick in its own transactions, guarded by the
    same per-NPC gateway lease. One purchase per NPC per game day, capped by
    the NPC's ORV wallet and a daily budget, so NPC demand cannot outrun the
    credits players actually put into the NPC economy.
    """
    from . import runtime as npc_runtime

    moment = float(now)
    day_index = int(moment)
    states = (
        db.query(database.NpcLifeState)
        .order_by(database.NpcLifeState.simulated_until.desc())
        .limit(max(1, int(scan_limit)))
        .all()
    )
    purchased: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    for state in states:
        if len(purchased) >= max(0, int(limit)):
            break
        business = _business(state)
        if not business:
            continue
        if int(business.get("last_orv_purchase_day", -1)) >= day_index:
            continue
        wallet = db.query(database.MallWallets).filter_by(user_id=str(state.npc_id)).first()
        if wallet is None or int(wallet.credits or 0) <= 0:
            continue
        lease = npc_runtime.acquire_lease(db, str(state.npc_id), gateway_id, now=moment)
        if not lease.get("acquired"):
            skipped.append({"npc_id": str(state.npc_id), "reason": "lease-held"})
            continue
        try:
            db.refresh(state)
            business = _business(state)
            wallet = db.query(database.MallWallets).filter_by(user_id=str(state.npc_id)).first()
            if not business or wallet is None or int(wallet.credits or 0) <= 0:
                continue
            budget = min(int(wallet.credits or 0), MAX_NPC_SHOPPING_CREDITS)
            outcome = _buy_one(db, state, day_index=day_index, budget=budget, hour=_world_hour(db))
            business = dict(business)
            business["last_orv_purchase_day"] = day_index
            if outcome.get("purchased"):
                paid = int(outcome.get("paid") or 0)
                business["stock"] = int(business.get("stock", 0)) + int(outcome.get("quantity") or 1)
                business["orv_spent_total"] = round(float(business.get("orv_spent_total", 0.0)) + paid, 2)
                history = list(business.get("history") or [])
                history.append({
                    "day": day_index, "kind": "orv_purchase", "amount": paid,
                    "boutique_id": outcome.get("boutique", {}).get("boutique_id"),
                })
                business["history"] = history[-20:]
                purchased.append({
                    "npc_id": str(state.npc_id), "paid": paid,
                    "boutique_id": outcome.get("boutique", {}).get("boutique_id"),
                })
            else:
                skipped.append({"npc_id": str(state.npc_id), "reason": outcome.get("reason", "no-purchase")})
            career = dict(state.career or {})
            career["business"] = business
            state.career = career
            npc_life.save(db, state)
            db.commit()
        except Exception as exc:  # noqa: BLE001 - isolate one NPC's failed shopping
            db.rollback()
            skipped.append({"npc_id": str(state.npc_id), "reason": "error", "detail": str(exc)[:120]})
        finally:
            npc_runtime.release_lease(db, str(state.npc_id), gateway_id)
            db.commit()
    return {"purchased": purchased, "skipped": skipped, "count": len(purchased)}


__all__ = [
    "MAX_NPC_SHOPPING_CREDITS", "MAX_PATRONAGE_CREDITS", "list_businesses",
    "patronize_business", "shop_local_boutiques",
]
