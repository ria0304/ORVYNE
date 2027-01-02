"""Economy health: money supply, flows and exploit signals.

Read-only snapshot over the durable wallet/ledger plus the player marketplace
and boutique records. It gives operators (and balance tests) one place to see
whether credits are concentrating, which sinks/faucets dominate a window, and
which transfer pairs or listing prices look like wash trading or manipulation.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from . import database
from .fashion.industry.economy import inflation_guard

WASH_TRANSFER_THRESHOLD = 5
CONCENTRATION_WARNING = 0.85


def _gini(values: List[int]) -> float:
    if not values:
        return 0.0
    ordered = sorted(max(0, int(value)) for value in values)
    total = sum(ordered)
    if total <= 0:
        return 0.0
    count = len(ordered)
    weighted = sum((index + 1) * value for index, value in enumerate(ordered))
    return round((2.0 * weighted) / (count * total) - (count + 1.0) / count, 4)


def _counterparty(row: Any) -> str:
    details = row.details if isinstance(row.details, dict) else {}
    return str(details.get("counterparty") or "")


def _price_outliers(listings: List[Any]) -> List[Dict[str, Any]]:
    by_ref: Dict[str, List[int]] = {}
    for listing in listings:
        by_ref.setdefault(str(listing.ref_id), []).append(max(0, int(listing.price or 0)))
    outliers: List[Dict[str, Any]] = []
    for ref_id, prices in sorted(by_ref.items()):
        if len(prices) < 3:
            continue
        guard = inflation_guard(prices)
        if guard["capped"]:
            outliers.append({
                "ref_id": ref_id,
                "median": guard["median"],
                "ceiling": guard["ceiling"],
                "outliers": guard["outliers"],
            })
    return outliers


def snapshot(
    db: Session,
    *,
    window_days: int = 7,
    now: Optional[datetime] = None,
    wash_threshold: int = WASH_TRANSFER_THRESHOLD,
) -> Dict[str, Any]:
    """Compute one bounded economy-health snapshot."""
    days = max(1, min(int(window_days or 7), 90))
    moment = now or datetime.now(timezone.utc)
    since = moment - timedelta(days=days)

    wallets = db.query(database.MallWallets).all()
    balances = [max(0, int(row.credits or 0)) for row in wallets]
    supply = sum(balances)
    top_holder_share = round((max(balances) / supply), 4) if supply else 0.0

    recent = (
        db.query(database.MallTransactions)
        .filter(database.MallTransactions.created_at >= since)
        .order_by(database.MallTransactions.id.asc())
        .all()
    )
    flows: Dict[str, Dict[str, int]] = {}
    pairs: Dict[tuple, int] = {}
    large_transfers: List[Dict[str, Any]] = []
    for row in recent:
        amount = int(row.amount or 0)
        bucket = flows.setdefault(str(row.type), {"count": 0, "credited": 0, "debited": 0, "net": 0})
        bucket["count"] += 1
        bucket["net"] += amount
        if amount >= 0:
            bucket["credited"] += amount
        else:
            bucket["debited"] += -amount
            counterparty = _counterparty(row)
            if counterparty:
                pair = (str(row.user_id), counterparty)
                pairs[pair] = pairs.get(pair, 0) + 1
            if amount <= -50_000:
                large_transfers.append({
                    "sender": str(row.user_id), "receiver": counterparty or None,
                    "amount": -amount, "kind": str(row.type),
                })

    wash_suspected = [
        {"sender": sender, "receiver": receiver, "transfers": count}
        for (sender, receiver), count in sorted(pairs.items(), key=lambda item: -item[1])
        if count >= max(2, int(wash_threshold))
    ]

    active_listings = (
        db.query(database.FashionMarketListing)
        .filter(database.FashionMarketListing.status == "active")
        .all()
    )
    sold_listings = (
        db.query(database.FashionMarketListing)
        .filter(
            database.FashionMarketListing.status == "sold",
            database.FashionMarketListing.sold_at >= since,
        )
        .all()
    )
    price_outliers = _price_outliers(active_listings)

    boutique_sales = (
        db.query(database.FashionBoutiqueSale)
        .filter(database.FashionBoutiqueSale.created_at >= since)
        .all()
    )
    supply_orders = (
        db.query(database.FashionSupplyOrder)
        .filter(database.FashionSupplyOrder.created_at >= since)
        .all()
    )
    economic_events = (
        db.query(database.EconomicEvent.event_type, func.count(database.EconomicEvent.id), func.sum(database.EconomicEvent.amount))
        .filter(database.EconomicEvent.created_at >= since)
        .group_by(database.EconomicEvent.event_type)
        .all()
    )

    alerts: List[Dict[str, Any]] = []
    if any(int(row.credits or 0) < 0 for row in wallets):
        alerts.append({"severity": "critical", "code": "negative-wallet", "message": "A wallet has a negative credit balance."})
    if supply and top_holder_share >= CONCENTRATION_WARNING:
        alerts.append({
            "severity": "info", "code": "wallet-concentration",
            "message": f"The largest wallet holds {round(top_holder_share * 100, 1)}% of all credits.",
        })
    if wash_suspected:
        alerts.append({
            "severity": "warning", "code": "wash-transfer-pattern",
            "message": f"{len(wash_suspected)} sender/receiver pair(s) transferred repeatedly in {days} day(s).",
        })
    if price_outliers:
        alerts.append({
            "severity": "warning", "code": "listing-price-outliers",
            "message": f"{len(price_outliers)} item reference(s) have listings above 3x their median price.",
        })
    if large_transfers:
        alerts.append({
            "severity": "info", "code": "large-transfers",
            "message": f"{len(large_transfers)} transfer(s) of 50,000+ credits in the window.",
        })

    return {
        "generated_at": moment.isoformat(),
        "window_days": days,
        "window_start": since.isoformat(),
        "money_supply": supply,
        "wallets": len(balances),
        "top_holder_share": top_holder_share,
        "gini": _gini(balances),
        "flows": dict(sorted(flows.items())),
        "economic_events": {
            str(event_type): {"count": int(count or 0), "amount": int(total or 0)}
            for event_type, count, total in economic_events
        },
        "marketplace": {
            "active_listings": len(active_listings),
            "sold_in_window": len(sold_listings),
            "sold_volume": sum(int(row.price or 0) for row in sold_listings),
            "commission_in_window": int(flows.get("fashion_marketplace_commission", {}).get("debited", 0)),
        },
        "boutiques": {
            "sales_in_window": len(boutique_sales),
            "units_sold": sum(int(row.qty or 1) for row in boutique_sales),
            "revenue": sum(int(row.price or 0) for row in boutique_sales),
            "partner_payouts": sum(
                int(payout.get("amount") or 0)
                for row in boutique_sales for payout in (row.payouts or [])
            ),
            "supply_spend": sum(int(row.total_cost or 0) for row in supply_orders),
        },
        "wash_suspected": wash_suspected,
        "large_transfers": large_transfers[:20],
        "price_outliers": price_outliers,
        "alerts": alerts,
        "healthy": not any(alert["severity"] in ("critical", "warning") for alert in alerts),
        "wallet_ledger_drift": wallet_ledger_drift(db),
    }


def wallet_ledger_drift(db: Session) -> Dict[str, Any]:
    """Verify each wallet's credits against its transaction ledger sum."""
    wallets = db.query(database.MallWallets).all()
    tx_by_wallet: Dict[Any, int] = {}
    for row in db.query(database.MallTransactions).all():
        if row.wallet_id is not None:
            tx_by_wallet[row.wallet_id] = tx_by_wallet.get(row.wallet_id, 0) + int(row.amount or 0)
    drift = []
    for row in wallets:
        expected = int(row.credits or 0)
        actual = int(tx_by_wallet.get(row.id, 0))
        if expected != actual:
            drift.append({"wallet_id": str(row.id), "credits": expected, "ledger_sum": actual})
    return {"drift": drift, "wallets": len(wallets)}


__all__ = ["snapshot", "wallet_ledger_drift"]
