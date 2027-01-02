"""Cross-service reconciliation and disaster recovery for ORVYNE.

Identifies and repairs inconsistencies across connected services:
  - Missing inventory records
  - Inconsistent ownership
  - Incomplete purchases
  - Failed wardrobe synchronization
  - Missing creation assets

Reconciliation works even when downstream services are temporarily unavailable.
Every repair is recorded to maintain an audit trail.
Never overwrites newer authoritative data.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from sqlalchemy.orm import Session

from . import database
from .permissions import AuditEvent, log_audit_event
from .services.inventory_service import (
    _clean,
    find_by_transaction,
    get_pending_sync_jobs,
    grant,
    kind_for_wya_category,
    list_owned,
    list_owned_rows,
    owns,
    reconcile_sync_jobs,
    record_marketplace_purchase,
    record_wya_garment,
    sync_wya_wardrobe,
)

logger = logging.getLogger(__name__)


async def fetch_wya_wardrobe(user_id: str) -> tuple[list | None, str]:
    """Fetch the authoritative WYA wardrobe for a user.

    Returns (items, status) where status is one of:
      - "ok"           : authoritative listing retrieved (items may be empty)
      - "unavailable"  : downstream WYA unavailable / transport failure
      - "unauthorized" : user is not linked / token invalid
      - "error"        : unexpected error
    A missing/empty authoritative wardrobe is ("[]", "ok") — NOT unavailable.
    """
    try:
        from .auth import get_wya_token
        token = get_wya_token(user_id)
    except Exception as e:  # noqa: BLE001
        logger.warning("WYA wardrobe fetch skipped for %s: no token (%s)", user_id, e)
        return None, "unauthorized"

    try:
        from .services.wya_service import get_wya_service

        items = await get_wya_service().get_wardrobe(token)
        if isinstance(items, list):
            return items, "ok"
        logger.warning("WYA wardrobe fetch for %s returned non-list payload", user_id)
        return None, "unavailable"
    except Exception as e:  # noqa: BLE001
        logger.warning("WYA wardrobe fetch failed for %s: %s", user_id, e)
        return None, "unavailable"


def fetch_wya_wardrobe_sync(user_id: str) -> tuple[list | None, str]:
    """Sync wrapper for contexts without a running event loop (worker thread)."""
    try:
        return asyncio.run(fetch_wya_wardrobe(user_id))
    except RuntimeError:
        # A loop exists in this thread (rare for our worker thread). Run in a
        # dedicated loop to avoid clobbering an existing one.
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(fetch_wya_wardrobe(user_id))
        finally:
            loop.close()


# ── Reconciliation result ───────────────────────────────────────────────────

class ReconcileResult:
    """Result of a reconciliation operation."""

    def __init__(
        self,
        missing_inventory: int = 0,
        inconsistent_ownership: int = 0,
        incomplete_purchases: int = 0,
        failed_wardrobe_sync: int = 0,
        missing_creation_assets: int = 0,
        repairs: int = 0,
        records: list[dict[str, Any]] | None = None,
        errors: list[str] | None = None,
    ):
        self.missing_inventory = missing_inventory
        self.inconsistent_ownership = inconsistent_ownership
        self.incomplete_purchases = incomplete_purchases
        self.failed_wardrobe_sync = failed_wardrobe_sync
        self.missing_creation_assets = missing_creation_assets
        self.repairs = repairs
        self.records = records or []
        # Operation-level failures that must be surfaced honestly to callers.
        self.errors = errors or []

    def __add__(self, other: "ReconcileResult") -> "ReconcileResult":
        return ReconcileResult(
            missing_inventory=self.missing_inventory + other.missing_inventory,
            inconsistent_ownership=self.inconsistent_ownership + other.inconsistent_ownership,
            incomplete_purchases=self.incomplete_purchases + other.incomplete_purchases,
            failed_wardrobe_sync=self.failed_wardrobe_sync + other.failed_wardrobe_sync,
            missing_creation_assets=self.missing_creation_assets + other.missing_creation_assets,
            repairs=self.repairs + other.repairs,
            records=self.records + other.records,
            errors=self.errors + other.errors,
        )

    @property
    def ok(self) -> bool:
        """True only if no operation-level errors occurred."""
        return not self.errors

    def __bool__(self) -> bool:
        return any(
            [
                self.missing_inventory > 0,
                self.inconsistent_ownership > 0,
                self.incomplete_purchases > 0,
                self.failed_wardrobe_sync > 0,
                self.missing_creation_assets > 0,
                self.repairs > 0,
            ]
        )


# ── Core reconciliation operations ──────────────────────────────────────────


def reconcile_inventory_gaps(db: Session, user_id: str) -> ReconcileResult:
    """Identify and repair missing inventory records.

    Checks for:
    - Owned items referenced in wardrobe/homes that have no unified inventory row
    - Wallet-owned items not mirrored in unified inventory
    - Creation assets purchased but not recorded in owned_items
    """
    result = ReconcileResult()
    records: list[dict[str, Any]] = []

    # 1. Check mall wallet vs unified inventory drift
    from . import mall
    wallet = db.query(database.MallWallets).filter_by(user_id=user_id).first()
    wallet_owned: dict[str, Any] = wallet.owned if wallet and isinstance(wallet.owned, dict) else {}

    # Get all unified inventory rows
    unified_rows = {str(row["item_id"]): row for row in list_owned(db, user_id)}

    # Check for mall products in wallet that have no unified row
    for product_id, qty in wallet_owned.items():
        if product_id in mall.PRODUCTS:
            item_id = f"mall:{product_id}"
            if item_id not in unified_rows:
                # Missing unified inventory row - grant it
                try:
                    grant(
                        db,
                        user_id,
                        item_id=item_id,
                        source="mall",
                        kind=_coerce_kind_for_product(mall.PRODUCTS[product_id]),
                        name=str(mall.PRODUCTS[product_id].get("name") or product_id),
                        quantity=qty,
                        details={"mall_product_id": product_id, "reconciliation": True},
                        transaction_id=f"reconcile-mall:{product_id}",
                        commit=True,
                    )
                    records.append({
                        "type": "missing_inventory",
                        "item_id": item_id,
                        "action": "granted_from_wallet",
                        "quantity": qty,
                    })
                    result.missing_inventory += 1
                except Exception as e:  # noqa: BLE001 - best-effort fallback must not abort the request
                    logger.warning("Failed to grant missing inventory row for %s: %s", item_id, e)

    # 2. Check unified inventory rows that reference unknown products
    for row in list_owned_rows(db, user_id):
        item_id = str(row.item_id or "")
        if item_id.startswith("mall:") and item_id[5:] not in mall.PRODUCTS:
            # Unknown product - mark as discrepancy but don't auto-delete
            records.append({
                "type": "inconsistent_inventory",
                "item_id": item_id,
                "action": "unknown_product_in_wallet",
                "quantity": int(row.quantity or 0),
            })
            result.inconsistent_ownership += 1

    # 3. Check thrift purchases with no unified row
    thrift_rows = db.query(database.ThriftPurchases).filter_by(user_id=user_id).all()
    for thrift in thrift_rows:
        item: dict[str, Any] = thrift.item if isinstance(thrift.item, dict) else {}
        item_id = _clean(item.get("item_id") or f"thrift:{thrift.listing_id}")
        if item_id and not owns(db, user_id, item_id):
            # Missing unified row for thrift purchase
            try:
                grant(
                    db,
                    user_id,
                    item_id=item_id,
                    source="thrift",
                    kind=kind_for_wya_category(item.get("slot") or item.get("category")),
                    name=_clean(item.get("name") or "Thrifted piece"),
                    details={
                        "listing_id": thrift.listing_id,
                        "seller": _clean(item.get("seller"), 120),
                        "condition": _clean(item.get("condition"), 60),
                        "reconciliation": True,
                    },
                    transaction_id=f"reconcile-thrift:{thrift.listing_id}",
                    commit=True,
                )
                records.append({
                    "type": "missing_inventory",
                    "item_id": item_id,
                    "action": "granted_from_thrift",
                    "listing_id": thrift.listing_id,
                })
                result.missing_inventory += 1
            except Exception as e:  # noqa: BLE001 - best-effort fallback must not abort the request
                logger.warning("Failed to grant missing thrift inventory: %s", e)

    result.records = records
    return result


def _coerce_kind_for_product(product: dict[str, Any]) -> str:
    """Determine the kind from a mall product dict."""
    category = product.get("category", "").lower()
    kind_map = {
        "clothing": "garment",
        "footwear": "garment",
        "jewellery": "jewellery",
        "accessories": "accessory",
        "decoration": "decoration",
    }
    return kind_map.get(category, "item")


def reconcile_ownership_consistency(db: Session, user_id: str) -> ReconcileResult:
    """Detect and repair inconsistent ownership across services.

    Checks for:
    - Items owned in one service but not another
    - Wardrobe items not in unified inventory
    - Creation assets with missing ownership records
    """
    result = ReconcileResult()
    records: list[dict[str, Any]] = []

    # 1. Wardrobe vs unified inventory consistency
    # Get WYA wardrobe items and check they have unified rows
    try:
        # The gateway's local record of WYA wardrobe items is the mall mirror
        # table (WYA owns the canonical wardrobe downstream).
        wya_wardrobe_rows = db.query(database.MallWardrobePurchase).filter_by(user_id=user_id).all()
        for wya_item in wya_wardrobe_rows:
            item_id = _clean(wya_item.wya_item_id)
            if item_id and not owns(db, user_id, item_id):
                # WYA has the item but unified inventory doesn't.
                # Check if it's already been mirrored.
                existing = find_by_transaction(db, user_id, f"wya-add:{item_id}", item_id)
                if existing is None:
                    # Mirror the WYA garment.
                    try:
                        record_wya_garment(
                            db,
                            user_id,
                            item={"item_id": item_id},
                            category="",
                            name="Wardrobe piece",
                            commit=True,
                        )
                        records.append({
                            "type": "inconsistent_ownership",
                            "item_id": item_id,
                            "source": "wya",
                            "action": "mirrored_to_unified",
                        })
                        result.inconsistent_ownership += 1
                    except Exception as e:  # noqa: BLE001 - best-effort fallback must not abort the request
                        logger.warning("Failed to mirror WYA garment %s: %s", item_id, e)
    except Exception as e:
        logger.warning("Wardrobe ownership reconciliation error: %s", e, exc_info=True)

    # 2. Creation assets - check marketplace purchases
    # Look for creation assets in user reports or other markers
    # that lack unified inventory rows
    try:
        created_assets = db.query(database.CreatedAssets).filter_by(user_id=user_id).all() if hasattr(
            database, "CreatedAssets") else []
        for asset in created_assets:
            creation_id = asset.creation_id
            item_id = f"creation:{creation_id}"
            if not owns(db, user_id, item_id):
                # Missing unified row
                try:
                    # Try to find the listing
                    from . import creation_studio
                    listing = creation_studio._listing_row(db, f"creation:{creation_id}")  # simplified
                    if listing:
                        record_marketplace_purchase(
                            db,
                            user_id,
                            purchase=listing,
                            listing=listing,
                        )
                        records.append({
                            "type": "missing_creation_asset",
                            "item_id": item_id,
                            "source": "marketplace",
                            "action": "granted_from_marker",
                        })
                        result.missing_creation_assets += 1
                    else:
                        # No listing found - create minimal record
                        grant(
                            db,
                            user_id,
                            item_id=item_id,
                            source="creator",
                            kind="decoration",
                            name=f"Creation {creation_id}",
                            details={"creation_id": creation_id, "reconciliation": True},
                            transaction_id=f"reconcile-creation:{creation_id}",
                            commit=True,
                        )
                        records.append({
                            "type": "missing_creation_asset",
                            "item_id": item_id,
                            "source": "creator",
                            "action": "granted_minimal",
                        })
                        result.missing_creation_assets += 1
                except Exception as e:  # noqa: BLE001 - best-effort fallback must not abort the request
                    logger.warning("Failed to reconcile creation asset %s: %s", creation_id, e)
    except Exception as e:
        logger.warning("Creation asset reconciliation error: %s", e, exc_info=True)

    result.records = records
    return result


def reconcile_wardrobe_sync(
    db: Session,
    user_id: str,
    wya_wardrobe: Any | None = None,
    *,
    wya_status: str | None = None,
) -> ReconcileResult:
    """Identify and repair failed wardrobe synchronization.

    When ``wya_wardrobe`` is not provided, this attempts a real downstream
    fetch via the WYA service. WYA is authoritative for wardrobe state; an
    authoritative empty list is valid (it means the wardrobe is empty) and
    is reconciled. A downstream outage/auth failure is reported as a failed
    sync and MUST NOT delete local mirror rows.
    """
    result = ReconcileResult()
    records: list[dict[str, Any]] = []

    if wya_wardrobe is None:
        fetched, status = fetch_wya_wardrobe_sync(user_id)
        wya_status = status
        if status != "ok":
            pending = [job for job in get_pending_sync_jobs(db, user_id, service="wya") if job.get("job_type") == "wardrobe_sync"]
            records.append({
                "type": "failed_wardrobe_sync",
                "action": f"skipped_wya_{status}",
                "pending_jobs": len(pending),
            })
            # Downstream unavailable is a reported sync failure but not an
            # operation error that makes the whole reconciliation dishonest.
            result.failed_wardrobe_sync += 1
            result.records = records
            return result
        wya_wardrobe = fetched if fetched is not None else []
        wya_status = "ok"

    # WYA wardrobe data is available (authoritative, may be empty) - perform sync.
    try:
        sync_result = sync_wya_wardrobe(db, user_id, wya_wardrobe)
        # Mark sync jobs as succeeded now that we have authoritative data.
        outcome = reconcile_sync_jobs(db, user_id, wya_wardrobe=wya_wardrobe)
        records.append({
            "type": "wardrobe_sync",
            "status": wya_status or "ok",
            "seen": sync_result.get("seen", 0),
            "upserted": sync_result.get("upserted", 0),
            "removed": sync_result.get("removed", 0),
            "sync_jobs_reconciled": outcome.get("succeeded", 0),
        })
        if sync_result.get("removed", 0) > 0:
            result.repairs += sync_result["removed"]
        if sync_result.get("upserted", 0) > 0:
            result.repairs += sync_result["upserted"]
    except Exception as e:
        logger.warning("Wardrobe sync failed: %s", e, exc_info=True)
        records.append({
            "type": "failed_wardrobe_sync",
            "action": "sync_error",
            "error": str(e)[:200],
        })
        result.failed_wardrobe_sync += 1
        result.errors.append(f"wardrobe_sync:{e.__class__.__name__}")

    result.records = records
    return result


def reconcile_purchase_completeness(db: Session, user_id: str) -> ReconcileResult:
    """Detect and repair incomplete purchases.

    Checks for:
    - Purchase records without corresponding inventory grants
    - Wallet transactions not mirrored in unified inventory
    - Marketplace purchases without ownership records
    """
    result = ReconcileResult()
    records: list[dict[str, Any]] = []

    # 1. Check mall transactions vs inventory
    from . import mall
    wallet = db.query(database.MallWallets).filter_by(user_id=user_id).first()
    if wallet and isinstance(wallet.owned, dict):
        for product_id, qty in wallet.owned.items():
            if product_id in mall.PRODUCTS:
                item_id = f"mall:{product_id}"
                if not owns(db, user_id, item_id):
                    # Purchase exists in wallet but not in unified inventory
                    try:
                        grant(
                            db,
                            user_id,
                            item_id=item_id,
                            source="mall",
                            kind=_coerce_kind_for_product(mall.PRODUCTS[product_id]),
                            name=str(mall.PRODUCTS[product_id].get("name") or product_id),
                            quantity=qty,
                            details={"mall_product_id": product_id, "reconciliation": True, "from_wallet": True},
                            transaction_id=f"reconcile-purchase:{product_id}",
                            commit=True,
                        )
                        records.append({
                            "type": "incomplete_purchase",
                            "item_id": item_id,
                            "action": "granted_from_wallet",
                            "quantity": qty,
                        })
                        result.incomplete_purchases += 1
                    except Exception as e:  # noqa: BLE001 - best-effort fallback must not abort the request
                        logger.warning("Failed to grant purchase from wallet: %s", e)

    # 2. Check sync jobs that failed but may have succeeded
    pending_jobs = get_pending_sync_jobs(db, user_id)
    for job in pending_jobs:
        if job["job_type"] in ("purchase_mirror", "equip_state", "fashion_purchase_sync"):
            records.append({
                "type": "incomplete_purchase",
                "job_id": job["id"],
                "service": job["service"],
                "job_type": job["job_type"],
                "action": "pending_reconciliation",
            })
            result.incomplete_purchases += 1

    result.records = records
    return result


# ── Full reconciliation report ──────────────────────────────────────────────

def full_reconciliation(
    db: Session,
    user_id: str,
    *,
    wya_wardrobe: Any | None = None,
    wya_status: str | None = None,
) -> ReconcileResult:
    """Run complete cross-service reconciliation.

    Identifies and repairs all classes of inconsistencies.
    Tolerates downstream services being unavailable (will retry on next startup).
    Records every repair in the result for audit purposes.

    Order matters: we check inventory gaps first, then ownership consistency,
    then wardrobe sync, then purchase completeness. This ensures that
    repairing one area doesn't overwrite newer data from another.
    """
    result = ReconcileResult()

    # 1. Inventory gaps (missing rows)
    try:
        inv_result = reconcile_inventory_gaps(db, user_id)
        result += inv_result
    except Exception as e:
        result.errors.append(f"inventory_gaps: {type(e).__name__}: {e}")
        logger.warning("Inventory gap reconciliation error: %s", e, exc_info=True)

    # 2. Ownership consistency
    try:
        own_result = reconcile_ownership_consistency(db, user_id)
        result += own_result
    except Exception as e:
        result.errors.append(f"ownership_consistency: {type(e).__name__}: {e}")
        logger.warning("Ownership consistency reconciliation error: %s", e, exc_info=True)

    # 3. Wardrobe sync (may fail if WYA is down - that's OK)
    try:
        ws_result = reconcile_wardrobe_sync(db, user_id, wya_wardrobe, wya_status=wya_status)
        result += ws_result
    except Exception as e:
        result.errors.append(f"wardrobe_sync: {type(e).__name__}: {e}")
        logger.warning("Wardrobe sync reconciliation error (non-fatal): %s", e, exc_info=True)

    # 4. Purchase completeness
    try:
        purchase_result = reconcile_purchase_completeness(db, user_id)
        result += purchase_result
    except Exception as e:
        result.errors.append(f"purchase_completeness: {type(e).__name__}: {e}")
        logger.warning("Purchase completeness reconciliation error: %s", e, exc_info=True)

    # 5. Retry pending sync jobs (best-effort; only marks jobs that are actually resolved).
    try:
        sync_result = reconcile_sync_jobs(
            db,
            user_id,
            wya_wardrobe=wya_wardrobe if wya_status == "ok" else None,
        )
        result.repairs += int(sync_result.get("succeeded") or 0)
        result.records.append({"type": "sync_jobs", **sync_result})
    except Exception as e:
        result.errors.append(f"sync_jobs: {type(e).__name__}: {e}")
        logger.warning("Sync job reconciliation error: %s", e, exc_info=True)

    # 6. Record all repairs in audit
    if result.repairs > 0 or result.missing_inventory > 0 or result.missing_creation_assets > 0:
        log_audit_event(
            AuditEvent(
                event_type="cross_service_reconciliation",
                user_id=user_id,
                details={
                    "missing_inventory": result.missing_inventory,
                    "inconsistent_ownership": result.inconsistent_ownership,
                    "incomplete_purchases": result.incomplete_purchases,
                    "failed_wardrobe_sync": result.failed_wardrobe_sync,
                    "missing_creation_assets": result.missing_creation_assets,
                    "total_repairs": result.repairs,
                },
                outcome="success" if result.ok and result.repairs > 0 else ("failed" if not result.ok else "info"),
            )
        )
    elif not result.ok:
        # Surface the failure in the audit trail even when no repairs ran.
        log_audit_event(
            AuditEvent(
                event_type="cross_service_reconciliation",
                user_id=user_id,
                details={"errors": result.errors},
                outcome="failed",
            )
        )

    return result


# ── Export commonly used functions ─────────────────────────────────────────

__all__ = [
    "ReconcileResult",
    "full_reconciliation",
    "reconcile_inventory_gaps",
    "reconcile_ownership_consistency",
    "reconcile_purchase_completeness",
    "reconcile_wardrobe_sync",
]
