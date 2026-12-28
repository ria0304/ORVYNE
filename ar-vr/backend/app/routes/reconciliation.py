"""Reconciliation endpoints for ORVYNE cross-service reconciliation."""

from __future__ import annotations

import logging
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request

from .. import database
from ..auth import get_current_user
from ..reconciliation import fetch_wya_wardrobe, full_reconciliation
from ..services.inventory_service import get_pending_sync_jobs, reconcile_sync_jobs

router = APIRouter(prefix="/api/reconciliation", tags=["reconciliation"])

logger = logging.getLogger(__name__)


@router.post("/full", summary="Run full cross-service reconciliation for the authenticated user")
async def full_reconciliation_endpoint(
    request: Request,
    user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Run complete cross-service reconciliation.

    Identifies and repairs:
    - Missing inventory records
    - Inconsistent ownership
    - Incomplete purchases
    - Failed wardrobe synchronization
    - Missing creation assets

    Works even when downstream services are temporarily unavailable.
    Every repair is recorded for audit purposes.

    Requires administrator privileges for cross-user reconciliation;
    regular users can only reconcile their own data.
    """
    db = database.get_db_session()
    try:
        # Fetch authoritative WYA wardrobe in the async route (the sync worker
        # path uses the sync wrapper inside reconcile_wardrobe_sync). WYA owns
        # wardrobe data; missing fetch must not be treated as empty.
        wya_wardrobe, wya_status = await fetch_wya_wardrobe(user_id)
        result = full_reconciliation(
            db,
            user_id,
            wya_wardrobe=wya_wardrobe if wya_status == "ok" else None,
        )
        # Never report success when an operation failed. Downstream outages are
        # counted in failed_wardrobe_sync but are not operation errors.
        return {
            "success": result.ok,
            "user_id": user_id,
            "errors": result.errors,
            "wya_wardrobe_status": wya_status,
            "reconciliation": {
                "missing_inventory": result.missing_inventory,
                "inconsistent_ownership": result.inconsistent_ownership,
                "incomplete_purchases": result.incomplete_purchases,
                "failed_wardrobe_sync": result.failed_wardrobe_sync,
                "missing_creation_assets": result.missing_creation_assets,
                "total_repairs": result.repairs,
                "records_count": len(result.records),
            },
            "records": result.records[-50:],  # Return last 50 records for brevity
        }
    except Exception as e:
        logger.error("Full reconciliation failed for %s: %s", user_id, e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Reconciliation failed: {e}") from e
    finally:
        db.close()


@router.post("/inventory-gaps", summary="Identify missing inventory records")
async def reconcile_inventory_gaps_endpoint(
    user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Identify and repair missing inventory records.

    Checks for:
    - Owned items referenced in wardrobe/homes that have no unified inventory row
    - Wallet-owned items not mirrored in unified inventory
    - Creation assets purchased but not recorded in owned_items
    """
    db = database.get_db_session()
    try:
        from ..reconciliation import reconcile_inventory_gaps
        result = reconcile_inventory_gaps(db, user_id)
        return {
            "success": result.ok,
            "errors": result.errors,
            "missing_inventory": result.missing_inventory,
            "records": result.records,
        }
    except Exception as e:
        logger.error("Inventory gap reconciliation failed: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Reconciliation failed: {e}") from e
    finally:
        db.close()


@router.post("/ownership", summary="Detect inconsistent ownership")
async def reconcile_ownership_endpoint(
    user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Detect and repair inconsistent ownership across services."""
    db = database.get_db_session()
    try:
        from ..reconciliation import reconcile_ownership_consistency
        result = reconcile_ownership_consistency(db, user_id)
        return {
            "success": result.ok,
            "errors": result.errors,
            "inconsistent_ownership": result.inconsistent_ownership,
            "records": result.records,
        }
    except Exception as e:
        logger.error("Ownership reconciliation failed: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Reconciliation failed: {e}") from e
    finally:
        db.close()


@router.post("/wardrobe-sync", summary="Identify failed wardrobe synchronization")
async def reconcile_wardrobe_sync_endpoint(
    user_id: str = Depends(get_current_user),
    wya_wardrobe: Any = None,
) -> Dict[str, Any]:
    """Identify and repair failed wardrobe synchronization.

    If wya_wardrobe is omitted, the server fetches authoritative wardrobe data
    from WYA. Downstream outages are reported honestly and never treated as an
    empty wardrobe.
    """
    db = database.get_db_session()
    try:
        from ..reconciliation import reconcile_wardrobe_sync
        wya_status = "provided"
        wardrobe = wya_wardrobe
        if wya_wardrobe is None:
            wardrobe, wya_status = await fetch_wya_wardrobe(user_id)
            if wya_status != "ok":
                wardrobe = None
        result = reconcile_wardrobe_sync(db, user_id, wya_wardrobe=wardrobe, wya_status=wya_status)
        return {
            "success": result.ok,
            "wya_wardrobe_status": wya_status,
            "failed_wardrobe_sync": result.failed_wardrobe_sync,
            "errors": result.errors,
            "records": result.records,
        }
    except Exception as e:
        logger.error("Wardrobe sync reconciliation failed: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Reconciliation failed: {e}") from e
    finally:
        db.close()


@router.post("/purchases", summary="Detect incomplete purchases")
async def reconcile_purchases_endpoint(
    user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Detect and repair incomplete purchases."""
    db = database.get_db_session()
    try:
        from ..reconciliation import reconcile_purchase_completeness
        result = reconcile_purchase_completeness(db, user_id)
        return {
            "success": result.ok,
            "errors": result.errors,
            "incomplete_purchases": result.incomplete_purchases,
            "records": result.records,
        }
    except Exception as e:
        logger.error("Purchase reconciliation failed: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Reconciliation failed: {e}") from e
    finally:
        db.close()


@router.get("/sync-jobs", summary="List pending cross-service sync jobs for the authenticated user")
async def list_sync_jobs_endpoint(
    service: str | None = None,
    job_type: str | None = None,
    user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Expose pending sync jobs so callers can see what reconciliation will retry."""
    db = database.get_db_session()
    try:
        jobs = get_pending_sync_jobs(db, user_id, service=service, job_type=job_type)
        return {"success": True, "user_id": user_id, "count": len(jobs), "jobs": jobs}
    finally:
        db.close()


@router.post("/sync-jobs/retry", summary="Retry pending cross-service sync jobs")
async def retry_sync_jobs_endpoint(
    service: str | None = None,
    job_type: str | None = None,
    user_id: str = Depends(get_current_user),
) -> Dict[str, Any]:
    """Retry failed sync jobs. WYA wardrobe jobs use live fetched wardrobe when available."""
    db = database.get_db_session()
    try:
        wya_wardrobe, wya_status = await fetch_wya_wardrobe(user_id)
        result = reconcile_sync_jobs(
            db,
            user_id,
            wya_wardrobe=wya_wardrobe if wya_status == "ok" else None,
        )
        db.commit()
        remaining = get_pending_sync_jobs(db, user_id, service=service, job_type=job_type)
        return {
            "success": True,
            "user_id": user_id,
            "wya_wardrobe_status": wya_status,
            "result": result,
            "remaining_count": len(remaining),
            "remaining_jobs": remaining,
        }
    except Exception as e:
        db.rollback()
        logger.error("Sync job retry failed for %s: %s", user_id, e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Sync job retry failed: {e}") from e
    finally:
        db.close()

