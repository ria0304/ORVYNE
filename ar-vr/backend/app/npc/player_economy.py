"""Bridge between NPC-owned businesses and the player credit economy.

NPC business owners can receive ORV patronage from players. The credits move
into the NPC's durable mall wallet (no credits are minted), raise the
business's standing and deepen the owner's relationship with the patron.
Later player-facing business features can let the NPC spend that wallet back
into player boutiques; this module only owns the inbound side.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from .. import database, mall
from . import life as npc_life

MAX_PATRONAGE_CREDITS = 500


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
    state = db.query(database.NpcLifeState).filter_by(npc_id=str(npc_id)).first()
    if state is None:
        return {"patronized": False, "reason": "npc-not-found", "status_code": 404, "detail": "NPC not found"}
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


__all__ = ["MAX_PATRONAGE_CREDITS", "patronize_business"]
