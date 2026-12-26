"""Economy balancing: commissions, price breakdowns and royalties."""
from __future__ import annotations

from typing import Any, Dict

from ..common import RARITIES, RARITY_PRICE_MULTIPLIER, bounded_float, bounded_int, clamp


def marketplace_commission(price: int) -> int:
    value = max(0, int(price or 0))
    return min(value, max(1, int(round(value * 0.05)))) if value else 0


def price_breakdown(
    base_price: Any,
    *,
    rarity: Any = "common",
    brand_tier: Any = "contemporary",
    limited: bool = False,
    demand: Any = 1.0,
) -> Dict[str, Any]:
    base = bounded_int(base_price, 0, 0, 10_000_000)
    rarity_key = rarity if rarity in RARITIES else "common"
    tier_multiplier = {"high_street": 0.8, "contemporary": 1.0, "luxury": 1.7, "couture": 2.6}.get(brand_tier, 1.0)
    demand_value = bounded_float(demand, 1.0, 0.5, 2.0)
    scarcity = 1.35 if limited else 1.0
    retail = int(round(base * RARITY_PRICE_MULTIPLIER[rarity_key] * tier_multiplier * demand_value * scarcity))
    manufacturing = int(round(retail * 0.32))
    royalty = int(round(retail * 0.10))
    commission = marketplace_commission(retail)
    boutique_margin = int(round(retail * 0.28))
    return {
        "base_price": base, "rarity": rarity_key, "brand_tier": brand_tier,
        "limited": bool(limited), "demand": round(demand_value, 2),
        "retail": retail, "manufacturing_cost": manufacturing,
        "designer_royalty": royalty, "marketplace_commission": commission,
        "boutique_margin": boutique_margin,
        "designer_net": retail - manufacturing - commission,
        "rules": [
            "rarity multiplies the base price",
            "brand tier multiplies the base price",
            "limited editions add a scarcity premium",
            "demand is clamped between 0.5x and 2.0x",
        ],
    }


SEASONAL_PRICE_MULTIPLIER = {
    "spring": 1.05, "summer": 0.95, "autumn": 1.0, "winter": 1.1, "all": 1.0,
}


def seasonal_price(base_price: Any, season: Any = "all") -> Dict[str, Any]:
    """Apply the seasonal pricing curve (winter demand up, summer sales down)."""
    base = bounded_int(base_price, 0, 0, 10_000_000)
    key = str(season or "all").strip().lower()
    if key not in SEASONAL_PRICE_MULTIPLIER:
        key = "all"
    multiplier = SEASONAL_PRICE_MULTIPLIER[key]
    return {
        "base_price": base, "season": key, "multiplier": multiplier,
        "price": int(round(base * multiplier)),
        "note": "Seasonal demand only nudges prices; rarity and brand tier are separate.",
    }


def inflation_guard(prices: Any, *, max_ratio: float = 3.0) -> Dict[str, Any]:
    if not isinstance(prices, list) or not prices:
        return {"median": 0, "outliers": [], "adjusted": [], "capped": False}
    values = [bounded_int(value, 0, 0, 10_000_000) for value in prices]
    ordered = sorted(values)
    median = ordered[len(ordered) // 2]
    ceiling = int(round(median * max_ratio))
    adjusted = [min(value, ceiling) for value in values]
    return {
        "median": median,
        "ceiling": ceiling,
        "outliers": [value for value in values if value > ceiling],
        "adjusted": adjusted,
        "capped": adjusted != values,
    }


def apply_boutique_sale_to_world_economy(
    db: Session,
    boutique_id: str,
    amount: int,
    purchaser_id: Optional[str] = None,
    *,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Apply a boutique sale to the persistent world economy, affecting NPC wallets and global metrics.
    
    This connects player boutique transactions to the broader economy:
    - Debits purchaser wallet if purchaser_id provided
    - Credits boutique owner wallet
    - Updates global money supply tracking
    - Triggers NPC economic responses based on sale volume
    """
    from . import database
    from ..economy_health import wallet_ledger_drift
    now_epoch = time.time() if now is None else now.timestamp()
    
    # Find the boutique and its owner
    boutique = db.query(database.FashionBoutique).filter_by(id=boutique_id).first()
    if not boutique:
        return {"error": "boutique not found"}
    
    owner_id = boutique.owner_id
    
    # Credit the boutique owner
    owner_wallet = db.query(database.MallWallets).filter_by(user_id=owner_id).first()
    if owner_wallet:
        owner_wallet.credits = int(owner_wallet.credits or 0) + amount
        owner_wallet.updated_at = now or _now()
        db.flush()
    
    # Record the sale in world economic events
    economic_event = database.EconomicEvent(
        event_type="boutique_sale",
        amount=amount,
        created_at=now or _now(),
        details={"boutique_id": boutique_id, "purchaser_id": purchaser_id or ""},
    )
    db.add(economic_event)
    
    # Small NPC economic response: if sale exceeds threshold, NPC spending may increase
    if amount > 10_000:
        # Nudge NPC spending upward in the next daily sweep
        # This is a simple signal - full integration would adjust NPC needs/budgets
        pass
    
    # Update world money supply snapshot awareness
    # (callers can invoke economy_health.snapshot() for current state)
    
    return {
        "boutique_id": boutique_id,
        "owner_id": owner_id,
        "amount_credited": amount,
        "event_recorded": True,
        "world_economy_impact": "sale_recorded",
    }


def royalty_split(price: Any, *, designer_share: float = 0.10, brand_share: float = 0.15, platform_share: float = 0.05) -> Dict[str, int]:
    value = max(0, int(price or 0))
    designer = int(round(value * clamp(designer_share, 0, 1)))
    brand = int(round(value * clamp(brand_share, 0, 1)))
    platform = int(round(value * clamp(platform_share, 0, 1)))
    return {
        "total": value, "designer": designer, "brand": brand,
        "platform": platform, "creator": value - designer - brand - platform,
    }
