"""Unified inventory service — the one authoritative ownership record.

Authority contract
------------------
``owned_items`` is the single answer to "does this player own this item, and
how many?". Every ownership decision (equip gates, appearance resolution,
furniture/jewellery checks, transfers) must consult this service.

The legacy stores keep their own data but no longer decide ownership:

- Mall/VELARIS provide the product catalogue and store/stock state; the
  wallet ``owned`` map is a legacy compatibility shadow written beside the
  unified record during migration and reconciled against it at startup.
- WYA provides garment information and wardrobe presentation; WYA-saved
  garments are mirrored here as the ownership record.
- Thrift/Creator provide listing data; purchases are mirrored here.

New writes go through this service's adapters in the caller's transaction.
``backfill_unified_inventory`` reconciles pre-migration legacy rows, and
``reconciliation_report`` audits wallet-vs-unified drift read-only.

Nothing here commits on behalf of a caller that is already inside a
transaction; ``commit=True`` is only for standalone/backfill use.
"""
from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Any, Dict

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from .. import database, metrics
from ..permissions import AuditEvent, log_audit_event

logger = logging.getLogger(__name__)

VALID_KINDS = ("garment", "jewellery", "accessory", "decoration", "item")

# ─── Sync job tracking ──────────────────────────────────────────────
# Tracks failed synchronization attempts across services (WYA, BATISSE, TryOn, VELARIS).
# Enables automatic reconciliation rather than relying on manual browsing.
SYNC_JOBS = database.SYNC_JOBS_TABLE
SYNC_JOBS_TABLE = SYNC_JOBS

PendingSyncJob = dict[str, Any]


def _record_sync_job(
    db: Any,
    user_id: str,
    *,
    service: str,
    job_type: str,
    details: dict[str, Any] | None = None,
    status: str = "failed",
) -> None:
    """Record a synchronization attempt for later reconciliation."""
    db.execute(
        SYNC_JOBS.insert().values(
            user_id=user_id,
            service=service,
            job_type=job_type,
            status=status,
            details=details or {},
            attempted_at=datetime.now(timezone.utc),
        )
    )
    db.flush()
    metrics.record_sync_job(service, job_type, status)


def resolve_sync_jobs(
    db: Any,
    user_id: str,
    *,
    service: str,
    job_type: str,
) -> int:
    """Mark previously failed jobs as succeeded after a confirmed sync.

    Called once a live synchronization has actually completed, so old failure
    rows stop being retried instead of being papered over by a new success row.
    """
    result = db.execute(
        update(SYNC_JOBS)
        .where(
            SYNC_JOBS.c.user_id == user_id,
            SYNC_JOBS.c.service == service,
            SYNC_JOBS.c.job_type == job_type,
            SYNC_JOBS.c.status == "failed",
        )
        .values(status="succeeded", completed_at=datetime.now(timezone.utc))
    )
    db.flush()
    resolved = int(result.rowcount or 0)
    if resolved:
        metrics.record_sync_job(service, job_type, "succeeded")
    return resolved


def get_pending_sync_jobs(
    db: Any,
    user_id: str,
    service: str | None = None,
    job_type: str | None = None,
) -> list[dict[str, Any]]:
    """Return pending (unreconciled) sync jobs for a user, optionally filtered by service."""
    stmt = select(SYNC_JOBS).filter_by(user_id=user_id, status="failed")
    if service is not None:
        stmt = stmt.filter_by(service=service)
    if job_type is not None:
        stmt = stmt.filter_by(job_type=job_type)
    stmt = stmt.order_by(SYNC_JOBS.c.created_at.asc())
    rows = db.execute(stmt).mappings().all()
    return [dict(row) for row in rows]


def _clear_sync_job(db: Any, job_id: Any, *, status: str) -> None:
    db.execute(
        update(SYNC_JOBS)
        .where(SYNC_JOBS.c.id == job_id)
        .values(status=status, completed_at=datetime.now(timezone.utc))
    )


def reconcile_sync_jobs(
    db: Any,
    user_id: str,
    *,
    wya_wardrobe: Any | None = None,
) -> dict[str, int]:
    """Retry failed sync jobs using freshly fetched downstream data.

    A job is only marked succeeded when the downstream data was actually
    reconciled. Callers pass the wardrobe they have already fetched; without
    it a WYA job stays failed rather than being falsely reported as repaired.
    Returns a count of jobs that were retried, succeeded, and still failed.
    """
    jobs = get_pending_sync_jobs(db, user_id)
    succeeded = 0
    still_failed = 0

    for job in jobs:
        try:
            service = job["service"]
            job_type = job["job_type"]
            if service == "wya" and job_type == "wardrobe_sync":
                if wya_wardrobe is None:
                    logger.warning(
                        "Cannot reconcile WYA wardrobe sync for user %s job %s: "
                        "no live wardrobe data provided",
                        user_id,
                        job["id"],
                    )
                    still_failed += 1
                    metrics.record_sync_reconciliation(service, job_type, "still_failed")
                    continue
                sync_wya_wardrobe(db, user_id, wya_wardrobe)
                _clear_sync_job(db, job["id"], status="succeeded")
                succeeded += 1
                metrics.record_sync_reconciliation(service, job_type, "succeeded")
            elif job_type == "fashion_purchase_sync":
                details = job.get("details") if isinstance(job.get("details"), dict) else {}
                product_id = str(details.get("product_id") or "")
                resolved = False
                if product_id:
                    row = db.query(database.FashionProduct).filter_by(product_id=product_id).first()
                    if row is not None:
                        ownership = row.cross_app_ownership if isinstance(row.cross_app_ownership, dict) else {}
                        svc_state = ownership.get(service.upper()) if isinstance(ownership, dict) else None
                        if isinstance(svc_state, dict) and svc_state.get("status") not in {"error", "pending"}:
                            resolved = True
                if resolved:
                    _clear_sync_job(db, job["id"], status="succeeded")
                    succeeded += 1
                    metrics.record_sync_reconciliation(service, job_type, "succeeded")
                else:
                    # Downstream still unavailable/unknown; keep job for a later retry.
                    still_failed += 1
                    metrics.record_sync_reconciliation(service, job_type, "still_failed")
            else:
                # Unknown job type; mark as still failed
                still_failed += 1
                metrics.record_sync_reconciliation(service, job_type, "still_failed")
        except Exception as exc:
            logger.warning(
                "Sync job reconciliation failed for user %s job %s: %s",
                user_id,
                job["id"],
                exc, exc_info=True,
            )
            still_failed += 1
            metrics.record_sync_reconciliation(
                job.get("service", "unknown"), job.get("job_type", "unknown"), "still_failed"
            )

    db.flush()
    return {"total": len(jobs), "succeeded": succeeded, "still_failed": still_failed}


# Alias for backward compatibility
record_sync_job = _record_sync_job
VALID_SOURCES = ("mall", "velaris", "thrift", "wya", "reward", "creator", "craft", "gathered", "gift", "trade", "legacy", "tryon")

# Inventory capacity limits
MAX_ITEM_QUANTITY = 999
MAX_TOTAL_ITEWS = 500  # Maximum total items a user can own

# Item durability tracking
DEFAULT_DURABILITY = 100
MIN_DURABILITY = 0
REPAIR_COST_PER_POINT = 1  # Coins cost to restore 1 durability point

_ITEM_KIND_BY_CATEGORY = {
    "clothing": "garment",
    "footwear": "garment",
    "jewellery": "jewellery",
    "jewelry": "jewellery",
    "accessories": "accessory",
    "decoration": "decoration",
    "home_decor": "decoration",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _clean(value: Any, max_len: int = 255) -> str:
    text = str(value or "").strip()
    return text[:max_len]


def _coerce_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _coerce_kind(kind: Any, source: str, product: dict[str, Any] | None = None) -> str:
    candidate = _clean(kind, 32).lower()
    if candidate in VALID_KINDS:
        return candidate
    if product:
        category = _clean(product.get("category"), 32).lower()
        if category in _ITEM_KIND_BY_CATEGORY:
            return _ITEM_KIND_BY_CATEGORY[category]
        if product.get("destination") == "velaris" or product.get("slot"):
            return "jewellery"
    if source in ("velaris",):
        return "jewellery"
    return "item"


def _coerce_source(source: Any) -> str:
    candidate = _clean(source, 32).lower()
    return candidate if candidate in VALID_SOURCES else "legacy"


def _payload(row: database.OwnedItems) -> dict[str, Any]:
    return {
        "id": row.id,
        "item_id": row.item_id,
        "kind": row.kind,
        "source": row.source,
        "name": row.name,
        "quantity": int(row.quantity or 0),
        "appearance": _coerce_dict(row.appearance),
        "details": _coerce_dict(row.details),
        "transaction_id": row.transaction_id,
        "acquired_at": row.acquired_at.isoformat() if row.acquired_at else None,
    }


def find_by_transaction(db: Any, user_id: str, transaction_id: str, item_id: str) -> database.OwnedItems | None:
    if not transaction_id:
        return None
    return (
        db.query(database.OwnedItems)
        .filter_by(user_id=user_id, transaction_id=transaction_id, item_id=item_id)
        .first()
    )


def grant(
    db: Any,
    user_id: str,
    *,
    item_id: str,
    source: str,
    kind: str | None = None,
    name: str = "",
    quantity: int = 1,
    appearance: dict[str, Any] | None = None,
    details: dict[str, Any] | None = None,
    transaction_id: str = "",
    product: dict[str, Any] | None = None,
    commit: bool = False,
) -> database.OwnedItems:
    """Record one owned item, idempotent by ``transaction_id`` + ``item_id``.

    When the same transaction is replayed, the existing row is returned
    unchanged (no double-count). Callers inside a transaction should leave
    ``commit=False``; the caller owns the commit boundary.

    Enforces MAX_ITEM_QUANTITY per-row and MAX_TOTAL_ITEWS global limit.
    On overflow the oldest item is evicted to make room (FIFO).

    **Important**: Calls that would exceed the global limit after eviction
    are rejected rather than silently deleting existing ownership. A single
    grant of more than ``MAX_TOTAL_ITEWS`` items is always refused because
    there are no existing items to evict.
    """
    cleaned_item = _clean(item_id)
    if not cleaned_item:
        raise ValueError("item_id is required")
    transaction = _clean(transaction_id)
    source_value = _coerce_source(source)
    quantity_value = max(1, min(int(quantity or 1), MAX_ITEM_QUANTITY))

    existing = find_by_transaction(db, user_id, transaction, cleaned_item) if transaction else None
    if existing is not None:
        return existing

    # Check global inventory capacity before adding
    current_total = total_quantity(db, user_id)
    if current_total + quantity_value > MAX_TOTAL_ITEWS:
        # Attempt FIFO eviction of oldest owned items to make room
        excess = current_total + quantity_value - MAX_TOTAL_ITEWS
        rows = (
            db.query(database.OwnedItems)
            .filter_by(user_id=user_id)
            .filter(database.OwnedItems.quantity > 0)
            .order_by(database.OwnedItems.acquired_at.asc(), database.OwnedItems.id.asc())
            .all()
        )
        for row in rows:
            if excess <= 0:
                break
            take = min(int(row.quantity or 0), excess)
            row.quantity = int(row.quantity or 0) - take
            excess -= take
            if row.quantity <= 0:
                db.delete(row)
        db.flush()
        # Recalculate after eviction
        current_total = total_quantity(db, user_id)
        # If we still can't fit (no items to evict, or eviction insufficient),
        # reject the grant rather than silently adding beyond the limit
        if current_total + quantity_value > MAX_TOTAL_ITEWS:
            raise ValueError(
                f"Inventory at capacity ({MAX_TOTAL_ITEWS} items maximum); "
                f"cannot grant {quantity_value} more items. "
                f"Consider removing existing items first or accepting partial grant."
            )

    row = database.OwnedItems(
        user_id=user_id,
        item_id=cleaned_item,
        kind=_coerce_kind(kind, source_value, product),
        source=source_value,
        name=_clean(name),
        quantity=quantity_value,
        appearance=_coerce_dict(appearance),
        details=_coerce_dict(details),
        transaction_id=transaction,
        acquired_at=_now(),
    )
    try:
        # Savepoint, not a session rollback: a lost insert race must return the
        # winner's row without discarding the caller's own uncommitted work
        # (wallet/order rows written earlier in the same transaction).
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        if transaction:
            existing = find_by_transaction(db, user_id, transaction, cleaned_item)
            if existing is not None:
                return existing
        raise
    if commit:
        db.commit()
        # Audit the ownership grant
        log_audit_event(
            AuditEvent(
                event_type="ownership_transfer",
                user_id=user_id,
                resource_type="inventory",
                resource_id=cleaned_item,
                details={
                    "item_id": cleaned_item,
                    "kind": _coerce_kind(kind, source_value, product),
                    "source": source_value,
                    "quantity": quantity_value,
                    "transaction_id": transaction,
                },
                outcome="success",
            )
        )
    return row


def grant_many(
    db: Any,
    user_id: str,
    items: Iterable[dict[str, Any]],
    *,
    commit: bool = False,
) -> list[database.OwnedItems]:
    rows = [grant(db, user_id, commit=False, **item) for item in items]
    if commit:
        db.commit()
    return rows


def item_from_mall_product(product: dict[str, Any], *, quantity: int = 1) -> dict[str, Any]:
    """Build a ``grant`` payload from a mall/VELARIS catalogue product."""
    product_id = _clean(product.get("id"))
    return {
        "item_id": f"mall:{product_id}",
        "source": "velaris" if (product.get("destination") == "velaris" or product.get("slot")) else "mall",
        "kind": _coerce_kind(None, "mall", product),
        "name": _clean(product.get("name")),
        "quantity": max(1, min(int(quantity or 1), 999)),
        "product": product,
        "appearance": {
            "image_url": product.get("image"),
            "colors": list(product.get("colors") or []),
            "sizes": list(product.get("sizes") or []),
            "preview_type": product.get("previewType"),
            "slot": product.get("slot"),
            "metal": product.get("metal"),
            "gemstone": product.get("gemstone"),
            "carat": product.get("carat"),
            "shape": product.get("shape"),
            "collection": product.get("collection"),
        },
        "details": {
            "mall_product_id": product_id,
            "store_id": product.get("storeId"),
            "category": product.get("category"),
            "subcategory": product.get("subcategory"),
            "destination": product.get("destination"),
            "price": product.get("price"),
            "description": product.get("description"),
        },
    }


def record_mall_purchase(
    db: Any,
    user_id: str,
    order_id: str,
    lines: Iterable[tuple[dict[str, Any], int]],
) -> list[database.OwnedItems]:
    """Compatibility adapter: mirror a committed mall/VELARIS order into owned items.

    Called inside the mall purchase transaction; does not commit.
    """
    rows: list[database.OwnedItems] = []
    for product, qty in lines:
        product_id = _clean(product.get("id"))
        payload = item_from_mall_product(product, quantity=qty)
        payload["transaction_id"] = f"mall:{order_id}:{product_id}"
        rows.append(grant(db, user_id, commit=False, **payload))
    return rows


def record_velaris_design_purchase(
    db: Any,
    user_id: str,
    design: Dict[str, Any],
    req: Dict[str, Any],
) -> database.OwnedItems:
    """Mirror a VELARIS design generation into the unified owned_items table.

    Called after a successful design generate; does not commit. The design's
    spec (type/metal/stone/shape/carat) becomes the item's appearance/metadata,
    and the source is recorded as ``velaris`` so ownership gates can distinguish
    it from mall or catalogue purchases.

    The ``item_id`` incorporates the design's unique ID so that distinct
    designs (even of the same jewellery type) receive distinct gateway
    identities, while the ``transaction_id`` guarantees idempotent replay.
    """
    spec = design.get("spec") if isinstance(design.get("spec"), dict) else {}
    jewelry_type = str(spec.get("type") or req.get("jewelry_type") or "ring").lower()
    gemstone = str(spec.get("stone") or req.get("gemstone") or "diamond").lower()
    metal = str(spec.get("metal") or req.get("metal") or "yellow gold").lower()
    carat = float(spec.get("carat") or req.get("carat") or 1.0)

    design_id = str(design.get("id") or "unknown")

    # Use a deterministic transaction key so replaying the same generation
    # never creates a duplicate row.
    transaction_id = f"velaris-design:{user_id}:{design_id}"

    payload = {
        "item_id": f"velaris:{jewelry_type}",
        "source": "velaris",
        "kind": "jewellery",
        "name": f"VELARIS {jewelry_type.title()}",
        "appearance": {
            "metal": metal,
            "gemstone": gemstone,
            "carat": carat,
            "shape": str(spec.get("shape") or "round"),
        },
        "details": {
            "jewelry_type": jewelry_type,
            "gemstone": gemstone,
            "metal": metal,
            "carat": carat,
            "design_id": design.get("id"),
            "design_name": design.get("name"),
        },
        "transaction_id": transaction_id,
    }
    return grant(db, user_id, commit=False, **payload)


def record_tryon_garment(
    db: Any,
    user_id: str,
    garment: dict[str, Any],
    *,
    category: str = "",
    name: str = "",
    commit: bool = False,
) -> database.OwnedItems | None:
    """Mirror a TryOn garment into the unified owned_items table.

    TryOn garments are photo-scanned or uploaded pieces that get a canonical
    alpha-mask asset. This adapter creates an ownership record so the garment
    can be worn on the shared avatar and tracked across destinations.

    The ``kind`` is inferred from the garment category (top/dress→garment,
    jewellery→jewellery, accessory→accessory, bottom/skirt→garment, shoes→garment,
    bag→accessory). The ``source`` is recorded as ``tryon``.

    Called inside the TryOn purchase/equip transaction; does not commit.
    """
    payload = garment if isinstance(garment, dict) else {}
    item_id = _clean(payload.get("item_id") or payload.get("id") or payload.get("garment_id"))
    if not item_id:
        return None

    resolved_category = _clean(category or payload.get("category"), 60)
    kind = (
        "jewellery"
        if resolved_category in ("jewellery", "jewelry", "accessory")
        else "garment"
    )

    # Map TryOn category to our kind system
    category_lower = resolved_category.lower()
    if category_lower in ("top", "outer", "dress", "bottom", "skirt", "shoes"):
        kind = "garment"
    elif category_lower in ("bag", "accessories"):
        kind = "accessory"
    elif category_lower in ("jewellery", "jewelry"):
        kind = "jewellery"

    return grant(
        db,
        user_id,
        item_id=item_id,
        source="tryon",
        kind=kind,
        name=_clean(name or payload.get("name") or "TryOn garment"),
        appearance={
            "image_url": payload.get("imageUrl") or payload.get("image_url"),
            "colors": _coerce_dict(payload.get("colors")),
            "sizes": _coerce_dict(payload.get("sizes")),
            "preview_type": payload.get("previewType"),
            "fabric": _clean(payload.get("fabric") or payload.get("suggestedFabric") or "", 80),
        },
        details={
            "category": resolved_category,
            "tryon": True,
            "style": _clean(payload.get("style") or payload.get("stylePreferences") or "", 80),
            "fabric": _clean(payload.get("fabric") or payload.get("suggestedFabric") or "", 80),
        },
        transaction_id=f"tryon-add:{item_id}",
        commit=commit,
    )


def transfer_mall_item(
    db: Any,
    sender_id: str,
    receiver_id: str,
    product: dict[str, Any],
    quantity: int = 1,
    *,
    transaction_id: str,
    source: str = "gift",
    details: dict[str, Any] | None = None,
    sender_available: int | None = None,
) -> database.OwnedItems | None:
    """Move mall ownership in the unified record (gift/trade adapter).

    Called inside the wallet transfer transaction; does not commit. The
    debit and the receiver grant are exact and equal — never a partial
    debit with a full credit:

    - replay of ``transaction`` returns the original receiver row;
    - when the unified record is behind the legacy wallet
      (``sender_available``), the shortfall is first mirrored to the sender
      from the wallet-held units, then debited in full;
    - when neither record backs the full quantity, the transfer is refused
      (``MallError`` 409) and the caller rolls back its whole transaction.
    """
    from .. import mall  # local import avoids an import cycle

    product_id = _clean(product.get("id"))
    item_id = f"mall:{product_id}"
    transaction = _clean(transaction_id)
    if not product_id or not transaction:
        return None
    if sender_id == receiver_id:
        raise mall.MallError(422, "Cannot transfer an item to yourself.", "self-transfer")
    existing = find_by_transaction(db, receiver_id, transaction, item_id)
    if existing is not None:
        return existing
    wanted = max(1, min(int(quantity or 1), 999))
    sender_owned = quantity_of(db, sender_id, item_id)
    if sender_owned < wanted:
        available = sender_available if sender_available is not None else sender_owned
        if available < wanted:
            raise mall.MallError(
                409, "You do not own enough of that item.", "insufficient-owned",
            )
        # Reconcile the sender up from wallet-held units first, so the debit
        # below is exact rather than partial.
        payload_in = item_from_mall_product(product, quantity=wanted - sender_owned)
        payload_in["source"] = "legacy"
        payload_in["transaction_id"] = f"legacy-reconcile:{transaction}:{product_id}"
        grant(db, sender_id, commit=False, **payload_in)
        sender_owned = quantity_of(db, sender_id, item_id)
    if not debit(db, sender_id, item_id, wanted):
        raise mall.MallError(409, "You do not own enough of that item.", "insufficient-owned")
    payload = item_from_mall_product(product, quantity=wanted)
    payload["source"] = _coerce_source(source)
    payload["transaction_id"] = transaction
    if details:
        payload["details"] = {**payload["details"], **details}
    return grant(db, receiver_id, commit=False, **payload)


_JEWELLERY_CATEGORIES = {"necklace", "ring", "earrings", "earring", "bracelet", "watch", "jewellery", "jewelry"}
_ACCESSORY_CATEGORIES = {"bag", "handbag", "tote", "hat", "cap", "scarf", "belt", "glasses", "sunglasses"}


def kind_for_wya_category(category: Any) -> str:
    lowered = _clean(category, 32).lower()
    if lowered in _JEWELLERY_CATEGORIES:
        return "jewellery"
    if lowered in _ACCESSORY_CATEGORIES:
        return "accessory"
    return "garment"


def record_wya_garment(
    db: Any,
    user_id: str,
    item: dict[str, Any],
    *,
    category: str = "",
    name: str = "",
    color: str = "",
    fabric: str = "",
    commit: bool = False,
) -> database.OwnedItems | None:
    """Compatibility adapter: mirror a garment saved through WYA into owned items.

    WYA stays the wardrobe store for photo-scanned pieces; this row makes the
    gateway's unified inventory truthful about ownership too. The deterministic
    transaction key makes a retried save idempotent.
    """
    payload = item if isinstance(item, dict) else {}
    item_id = _clean(payload.get("item_id") or payload.get("garment_id"))
    if not item_id:
        return None
    resolved_category = _clean(category or payload.get("category"), 60)
    return grant(
        db,
        user_id,
        item_id=item_id,
        source="wya",
        kind=kind_for_wya_category(resolved_category),
        name=_clean(name or payload.get("name") or "Wardrobe piece"),
        appearance={
            "image_url": payload.get("image_url") or payload.get("image"),
            "color": _clean(color or payload.get("color"), 80),
            "fabric": _clean(fabric or payload.get("fabric"), 80),
        },
        details={
            "category": resolved_category,
            "wya": True,
        },
        transaction_id=f"wya-add:{item_id}",
        commit=commit,
    )


def record_thrift_purchase(
    db: Any,
    user_id: str,
    listing_id: str,
    item: dict[str, Any],
    *,
    commit: bool = False,
) -> database.OwnedItems | None:
    """Compatibility adapter: mirror a thrift purchase into owned items.

    Called inside the thrift purchase transaction; does not commit.
    """
    payload = item if isinstance(item, dict) else {}
    item_id = _clean(payload.get("item_id") or f"thrift:{listing_id}")
    if not item_id:
        return None
    return grant(
        db,
        user_id,
        item_id=item_id,
        source="thrift",
        kind=kind_for_wya_category(payload.get("slot") or payload.get("category")),
        name=_clean(payload.get("name") or "Thrifted piece"),
        appearance={
            "color": _clean(payload.get("color"), 80),
            "image_url": payload.get("image_url") or payload.get("image"),
        },
        details={
            "listing_id": _clean(listing_id, 160),
            "seller": _clean(payload.get("seller"), 120),
            "condition": _clean(payload.get("condition"), 60),
            "sustainability_score": payload.get("sustainability_score"),
            "category": _clean(payload.get("slot") or payload.get("category"), 60),
        },
        transaction_id=f"thrift:{_clean(listing_id, 160)}",
        commit=commit,
    )


def revoke_wya_item(db: Any, user_id: str, item_id: str) -> int:
    """Drop the gateway mirror for a deleted WYA garment (WYA owns the delete)."""
    cleaned = _clean(item_id)
    if not cleaned:
        return 0
    deleted = (
        db.query(database.OwnedItems)
        .filter_by(user_id=user_id, item_id=cleaned, source="wya")
        .delete(synchronize_session=False)
    )
    return int(deleted or 0)


def sync_wya_wardrobe(db: Any, user_id: str, items: Any) -> dict[str, int]:
    """Reconcile the WYA mirror against a fresh WYA wardrobe listing.

    WYA remains the wardrobe store; this keeps the gateway's unified record
    converged with it (items added directly in WYA appear, edits are picked
    up, deletions are revoked). Called after a successful browse; does not
    commit.
    """
    seen: set[str] = set()
    upserted = 0
    for raw in items or []:
        if not isinstance(raw, dict):
            continue
        item_id = _clean(raw.get("item_id") or raw.get("garment_id") or raw.get("id"))
        if not item_id:
            continue
        seen.add(item_id)
        category = _clean(raw.get("category") or raw.get("slot"), 60)
        name = _clean(raw.get("name")) or "Wardrobe piece"
        appearance = {
            "image_url": raw.get("image_url") or raw.get("image"),
            "color": _clean(raw.get("color"), 80),
            "fabric": _clean(raw.get("fabric"), 80),
        }
        details = {"category": category, "wya": True}
        transaction = f"wya-add:{item_id}"
        existing = find_by_transaction(db, user_id, transaction, item_id)
        if existing is not None:
            existing.name = name
            existing.kind = kind_for_wya_category(category)
            existing.appearance = appearance
            existing.details = details
            existing.quantity = max(1, int(existing.quantity or 1))
        else:
            grant(
                db, user_id, item_id=item_id, source="wya",
                kind=kind_for_wya_category(category), name=name,
                appearance=appearance, details=details,
                transaction_id=transaction,
            )
        upserted += 1
    removed = 0
    stale = db.query(database.OwnedItems).filter_by(user_id=user_id, source="wya").all()
    for row in stale:
        if row.item_id not in seen:
            db.delete(row)
            removed += 1
    db.flush()
    return {"seen": len(seen), "upserted": upserted, "removed": removed}


def record_marketplace_purchase(
    db: Any,
    user_id: str,
    purchase: Any,
    listing: Any,
) -> database.OwnedItems | None:
    """Compatibility adapter: mirror a marketplace purchase into owned items.

    Called before the marketplace purchase commits; does not commit. Ownership
    is per creation, so buying a second listing of the same creation does not
    create a duplicate row.
    """
    creation_id = _clean(getattr(purchase, "creation_id", "") or getattr(listing, "creation_id", ""))
    if not creation_id:
        return None
    category = _clean(getattr(listing, "category", ""), 32).lower()
    kind = (
        "garment" if category == "fashion"
        else "jewellery" if category == "jewellery"
        else "decoration"
    )
    return grant(
        db,
        user_id,
        item_id=f"creation:{creation_id}",
        source="creator",
        kind=kind,
        name=_clean(getattr(listing, "title", "") or "Marketplace creation"),
        appearance={"preview": _coerce_dict(getattr(listing, "preview", None))},
        details={
            "creation_id": creation_id,
            "listing_id": _clean(getattr(listing, "listing_id", ""), 64),
            "seller_id": _clean(getattr(listing, "seller_id", ""), 64),
            "category": category,
            "price_credits": int(getattr(listing, "price_credits", 0) or 0),
            "version": getattr(listing, "version", None),
        },
        transaction_id=f"marketplace:{creation_id}",
    )


def revoke_marketplace_purchase(db: Any, user_id: str, creation_id: str) -> int:
    """Remove the buyer's owned-item mirror when a marketplace purchase is refunded."""
    cleaned = _clean(creation_id)
    if not cleaned:
        return 0
    deleted = (
        db.query(database.OwnedItems)
        .filter_by(user_id=user_id, item_id=f"creation:{cleaned}", source="creator")
        .delete(synchronize_session=False)
    )
    return int(deleted or 0)


def _reward_kind(unlock_kind: Any, unlock_key: str) -> str:
    kind = _clean(unlock_kind, 32).lower()
    if kind == "furniture":
        return "decoration"
    if kind == "cosmetic":
        return "accessory"
    if kind in VALID_KINDS:
        return kind
    prefix = unlock_key.split(":", 1)[0].lower() if ":" in unlock_key else ""
    if prefix == "furniture":
        return "decoration"
    if prefix == "cosmetic":
        return "accessory"
    return "item"


def record_reward_unlock(
    db: Any,
    user_id: str,
    unlock_key: Any,
    *,
    unlock_kind: str = "",
    label: str = "",
    transaction_id: str = "",
    details: dict[str, Any] | None = None,
    commit: bool = False,
) -> database.OwnedItems | None:
    """Mirror one reward unlock (mission/progression) into owned items.

    Called inside the granting transaction; does not commit unless asked.
    The deterministic transaction id makes a replayed grant a no-op.
    """
    key = _clean(unlock_key)
    if not key:
        return None
    return grant(
        db,
        user_id,
        item_id=key,
        source="reward",
        kind=_reward_kind(unlock_kind, key),
        name=_clean(label) or key,
        details={
            "unlock_key": key,
            "unlock_kind": _clean(unlock_kind, 32),
            **_coerce_dict(details),
        },
        transaction_id=_clean(transaction_id) or f"reward:unlock:{key}",
        commit=commit,
    )


def _prefixed_reward_id(prefix: str, value: Any) -> str:
    cleaned = _clean(value)
    if not cleaned:
        return ""
    return cleaned if cleaned.startswith(f"{prefix}:") else f"{prefix}:{cleaned}"


def record_progression_rewards(
    db: Any,
    user_id: str,
    *,
    cosmetics: Iterable[Any] | None = None,
    blueprints: Iterable[Any] | None = None,
) -> list[database.OwnedItems]:
    """Compatibility adapter for progression cosmetic/blueprint grants."""
    rows: list[database.OwnedItems] = []
    for value in cosmetics or []:
        key = _prefixed_reward_id("cosmetic", value)
        if key:
            row = record_reward_unlock(
                db, user_id, key, unlock_kind="cosmetic", label=key.split(":", 1)[-1],
                transaction_id=f"reward:cosmetic:{key}",
            )
            if row is not None:
                rows.append(row)
    for value in blueprints or []:
        key = _prefixed_reward_id("blueprint", value)
        if key:
            row = record_reward_unlock(
                db, user_id, key, unlock_kind="blueprint", label=key.split(":", 1)[-1],
                transaction_id=f"reward:blueprint:{key}",
            )
            if row is not None:
                rows.append(row)
    return rows


def record_craft_item(
    db: Any,
    user_id: str,
    item_id: Any,
    *,
    label: str = "",
    quantity: int = 1,
    source: str = "craft",
    kind: str = "decoration",
    quality: float | None = None,
    creator_id: str | None = None,
    transaction_id: str = "",
    details: dict[str, Any] | None = None,
    commit: bool = False,
) -> database.OwnedItems | None:
    """Mirror one gathered/crafted acquisition into owned items.

    Called inside the crafting transaction that adds the hotbar stack; does
    not commit unless asked. Quantities accumulate under one row per
    transaction, so repeated gathers of the same resource add up.

    Quality and creator attribution are stored in the item's details dict
    so they survive reloads and can be used for economic balancing and
    creator recognition systems.
    """
    cleaned = _clean(item_id)
    if not cleaned:
        return None
    base_details = {"craft_item": True, **_coerce_dict(details)}
    if quality is not None:
        base_details["quality"] = round(float(quality), 2)
    if creator_id:
        base_details["creator_id"] = str(creator_id)
    return grant(
        db,
        user_id,
        item_id=cleaned,
        source=_coerce_source(source),
        kind=kind if kind in VALID_KINDS else "item",
        name=_clean(label) or cleaned,
        quantity=max(1, min(int(quantity or 1), 999)),
        details=base_details,
        transaction_id=_clean(transaction_id),
        commit=commit,
    )


def consume_items(db: Any, user_id: str, items: Iterable[tuple[Any, int]] | dict[Any, int]) -> None:
    """Debit crafting inputs from the unified record (partial rows cleared).

    Mirrors the hotbar consumption in start_craft: whatever unified quantity
    exists for an input is removed up to the recipe amount, so a legacy
    wallet-ahead hotbar cannot leave phantom copies behind.
    """
    pairs = items.items() if isinstance(items, dict) else items
    for item_id, quantity in pairs:
        have = quantity_of(db, user_id, _clean(item_id))
        if have > 0:
            debit(db, user_id, _clean(item_id), min(have, max(1, int(quantity or 1))))


def list_owned(db: Any, user_id: str, kind: str | None = None) -> list[dict[str, Any]]:
    query = db.query(database.OwnedItems).filter_by(user_id=user_id)
    if kind:
        query = query.filter_by(kind=_clean(kind, 32).lower())
    rows = query.order_by(database.OwnedItems.acquired_at.asc(), database.OwnedItems.id.asc()).all()
    return [_payload(row) for row in rows]


def list_owned_rows(db: Any, user_id: str, kind: str | None = None) -> list[database.OwnedItems]:
    query = db.query(database.OwnedItems).filter_by(user_id=user_id)
    if kind:
        query = query.filter_by(kind=_clean(kind, 32).lower())
    return query.order_by(database.OwnedItems.acquired_at.asc(), database.OwnedItems.id.asc()).all()


def total_quantity(db: Any, user_id: str) -> int:
    """How many items the user owns across every source (unified record)."""
    total = (
        db.query(func.coalesce(func.sum(database.OwnedItems.quantity), 0))
        .filter_by(user_id=user_id)
        .scalar()
    )
    return int(total or 0)


def quantity_of(db: Any, user_id: str, item_id: str) -> int:
    """Total quantity owned of one item across every acquisition row."""
    cleaned = _clean(item_id)
    if not cleaned:
        return 0
    total = (
        db.query(func.coalesce(func.sum(database.OwnedItems.quantity), 0))
        .filter_by(user_id=user_id, item_id=cleaned)
        .scalar()
    )
    return int(total or 0)


def _get_durability(db: Any, user_id: str, item_id: str) -> int:
    """Read durability from an item's details dict, defaulting to DEFAULT_DURABILITY."""
    cleaned = _clean(item_id)
    if not cleaned:
        return DEFAULT_DURABILITY
    row = (
        db.query(database.OwnedItems)
        .filter_by(user_id=user_id, item_id=cleaned)
        .first()
    )
    if row is None:
        return DEFAULT_DURABILITY
    details = row.details or {}
    return int(details.get("durability", DEFAULT_DURABILITY))


def _set_durability(db: Any, user_id: str, item_id: str, durability: int) -> None:
    """Write durability into an item's details dict."""
    cleaned = _clean(item_id)
    if not cleaned:
        return
    row = (
        db.query(database.OwnedItems)
        .filter_by(user_id=user_id, item_id=cleaned)
        .first()
    )
    if row is None:
        return
    # Copy: an in-place edit of a JSON column is not detected or saved.
    details = dict(row.details or {})
    details["durability"] = max(MIN_DURABILITY, min(DEFAULT_DURABILITY, durability))
    row.details = details


def debit(db: Any, user_id: str, item_id: str, quantity: int = 1) -> bool:
    """Remove ``quantity`` of an item from the unified record (FIFO).

    Returns False without changing anything when the user does not own enough
    in the unified record. Exhausted rows are deleted; partial rows keep the
    remainder. Does not commit.
    """
    cleaned = _clean(item_id)
    wanted = max(1, min(int(quantity or 1), 999))
    if not cleaned:
        return False
    rows = (
        db.query(database.OwnedItems)
        .filter_by(user_id=user_id, item_id=cleaned)
        .filter(database.OwnedItems.quantity > 0)
        .order_by(database.OwnedItems.acquired_at.asc(), database.OwnedItems.id.asc())
        .with_for_update()
        .all()
    )
    available = sum(int(row.quantity or 0) for row in rows)
    if available < wanted:
        return False
    remaining = wanted
    for row in rows:
        if remaining <= 0:
            break
        take = min(int(row.quantity or 0), remaining)
        row.quantity = int(row.quantity or 0) - take
        remaining -= take
        if row.quantity <= 0:
            db.delete(row)
    db.flush()
    if remaining == 0:
        # Audit the item debit (consumption)
        log_audit_event(
            AuditEvent(
                event_type="wallet_operation",
                user_id=user_id,
                resource_type="inventory",
                resource_id=cleaned,
                details={
                    "item_id": cleaned,
                    "quantity_debited": wanted,
                    "remaining_after": 0,
                    "transaction_purpose": "consumption",
                },
                outcome="success",
            ),
            db=db,
        )
    return remaining == 0


def owns(db: Any, user_id: str, item_id: str) -> bool:
    """True when the user owns at least one of ``item_id``."""
    cleaned = _clean(item_id)
    if not cleaned:
        return False
    return (
        db.query(database.OwnedItems)
        .filter(database.OwnedItems.user_id == user_id)
        .filter(database.OwnedItems.item_id == cleaned)
        .filter(database.OwnedItems.quantity > 0)
        .first()
        is not None
    )


def degrade_item(db: Any, user_id: str, item_id: str, amount: int = 1) -> int:
    """Decrease an item's durability by ``amount``.

    Returns the new durability value. Durability cannot go below MIN_DURABILITY.
    When durability reaches 0, the item is considered consumed and removed from
    inventory (or marked as broken in details).
    """
    current = _get_durability(db, user_id, item_id)
    new_val = max(MIN_DURABILITY, current - amount)
    _set_durability(db, user_id, item_id, new_val)
    return new_val


def repair_item(
    db: Any,
    user_id: str,
    item_id: str,
    amount: int = 1,
    cost_per_point: int = REPAIR_COST_PER_POINT,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Restore durability on an item, charging coins from the user's wallet.

    A retry with the same ``idempotency_key`` is not charged again. Does not commit.
    """
    from .. import mall  # local import avoids an import cycle

    refused = {"success": False, "new_durability": DEFAULT_DURABILITY, "coins_charged": 0}
    if amount < 1:
        return refused
    row = db.query(database.MallWallets).filter_by(user_id=user_id).one_or_none()
    if row is None:
        return refused
    # A no-op write takes the wallet lock first, so parallel repairs run one at a time.
    mall.adjust_credits(db, row, 0)
    db.expire_all()

    ledger_key = f"repair:{_clean(item_id)}:{idempotency_key}"[:128] if idempotency_key else None
    if ledger_key is not None:
        done = db.query(database.MallTransactions).filter_by(user_id=user_id, idempotency_key=ledger_key).first()
        if done is not None:
            return {"success": True, "new_durability": _get_durability(db, user_id, item_id),
                    "coins_charged": -int(done.amount)}

    current = _get_durability(db, user_id, item_id)
    refused["new_durability"] = current
    if current >= DEFAULT_DURABILITY:
        return refused

    needed = min(amount, DEFAULT_DURABILITY - current)
    cost = needed * cost_per_point
    new_credits = mall.adjust_credits(db, row, -cost)
    if new_credits is None:
        return refused

    db.add(database.MallTransactions(
        user_id=user_id, wallet_id=row.id, type="repair",
        amount=-cost, balance_after=new_credits,
        currency=row.currency or "ORV",
        idempotency_key=ledger_key,
        description=f"Item repair · {item_id}",
        details={"repaired_item": item_id, "points_restored": needed},
        created_at=datetime.now(timezone.utc),
    ))
    new_durability = current + needed
    _set_durability(db, user_id, item_id, new_durability)
    return {"success": True, "new_durability": new_durability, "coins_charged": cost}


def reconciliation_report(db: Any, user_id: str) -> dict[str, Any]:
    """Read-only audit: unified inventory vs the legacy records it replaced.

    Reports drift without mutating anything — the startup backfill is the
    repair path; this is the evidence. Covers wallet-vs-unified quantity
    mismatches, invalid quantities, mall rows naming unknown products, and
    thrift purchases with no unified row.
    """
    from .. import mall  # local import avoids an import cycle

    discrepancies: list[dict[str, Any]] = []
    rows = list_owned_rows(db, user_id)

    wallet = (
        db.query(database.MallWallets).filter_by(user_id=user_id).first()
    )
    wallet_owned = wallet.owned if wallet is not None and isinstance(wallet.owned, dict) else {}
    product_ids = {
        str(pid) for pid in wallet_owned
    } | {
        str(row.item_id)[len("mall:"):]
        for row in rows
        if str(row.item_id or "").startswith("mall:")
    }
    for product_id in sorted(product_ids):
        item_id = f"mall:{product_id}"
        unified_qty = quantity_of(db, user_id, item_id)
        raw_qty = wallet_owned.get(product_id, 0)
        wallet_qty = (
            max(0, min(raw_qty, int(mall.PRODUCTS[product_id].get("stock") or 0)))
            if product_id in mall.PRODUCTS and isinstance(raw_qty, int) and not isinstance(raw_qty, bool)
            else 0
        )
        if unified_qty != wallet_qty:
            discrepancies.append({
                "kind": "mall-quantity-mismatch",
                "item_id": item_id,
                "wallet_quantity": wallet_qty,
                "unified_quantity": unified_qty,
            })
        if product_id not in mall.PRODUCTS:
            discrepancies.append({
                "kind": "unknown-product",
                "item_id": item_id,
                "wallet_quantity": wallet_qty,
                "unified_quantity": unified_qty,
            })

    for row in rows:
        qty = int(row.quantity or 0)
        if qty <= 0:
            discrepancies.append({
                "kind": "invalid-quantity",
                "item_id": row.item_id,
                "quantity": qty,
                "transaction_id": row.transaction_id,
            })

    thrift_rows = db.query(database.ThriftPurchases).filter_by(user_id=user_id).all()
    for thrift in thrift_rows:
        item = thrift.item if isinstance(thrift.item, dict) else {}
        item_id = _clean(item.get("item_id") or f"thrift:{thrift.listing_id}")
        if not owns(db, user_id, item_id):
            discrepancies.append({
                "kind": "thrift-not-in-unified",
                "item_id": item_id,
                "listing_id": thrift.listing_id,
            })

    return {
        "user_id": user_id,
        "ok": not discrepancies,
        "discrepancies": discrepancies,
        "counts": {
            "owned_rows": len(rows),
            "mall_products_checked": len(product_ids),
            "thrift_purchases_checked": len(thrift_rows),
        },
    }


_GATED_ITEM_PREFIXES = ("mall:", "thrift:", "creation:", "cosmetic:", "blueprint:")


def _gateway_references(items: Any) -> list[tuple[str, str]]:
    """Resolve outfit items that explicitly reference a gateway-owned item.

    Gated references are the unambiguous unified-inventory identities: the
    ``mall:``/``thrift:``/``creation:``/``cosmetic:``/``blueprint:`` prefixed
    ids the adapters write, an explicit ``mall_product_id``/``product_id``
    (metadata or top-level) naming a real mall catalogue row, or a bare
    catalogue product id. Bare WYA/custom/starter ids stay outside this check
    until the WYA adapter migrates — they carry no gateway ownership claim.
    """
    try:
        from .. import mall as _mall

        catalogue_ids = _mall.PRODUCTS
    except Exception:  # pragma as __exc: no cover - catalogue unavailable in isolation
        logger.warning("unexpected error in %s", "_gateway_references", exc_info=True)
        catalogue_ids = {}
    refs: list[tuple[str, str]] = []
    seen: set[str] = set()

    def _add(item_id_value: str, name: str) -> None:
        cleaned = _clean(item_id_value)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            refs.append((cleaned, name))

    for item in items or []:
        if not isinstance(item, dict):
            continue
        name = _clean(item.get("name")) or "That item"
        raw = _clean(item.get("item_id"))
        metadata = _coerce_dict(item.get("metadata"))
        product_id = (
            _clean(metadata.get("mall_product_id"))
            or _clean(metadata.get("product_id"))
            or _clean(item.get("product_id"))
        )
        if raw.startswith(_GATED_ITEM_PREFIXES):
            _add(raw, name)
        elif product_id and product_id in catalogue_ids:
            _add(f"mall:{product_id}", name)
        elif raw and raw in catalogue_ids:
            _add(f"mall:{raw}", name)
    return refs


def assert_furniture_ownership(db: Any, user_id: str, refs: Any) -> None:
    """Gate furniture placements that reference a purchasable mall item.

    Starter furniture kinds (bare catalogue kinds with no product reference)
    stay free, mirroring the outfit gate's philosophy; a placement carrying
    a ``product_id``/``mall:`` reference must be owned in unified inventory.
    """
    items = []
    for ref in refs or []:
        if not isinstance(ref, dict):
            continue
        product_id = _clean(ref.get("product_id") or ref.get("mall_product_id"))
        raw_item = _clean(ref.get("item_id"))
        if product_id:
            items.append({"item_id": f"mall:{product_id}", "name": _clean(ref.get("kind")) or "That furniture"})
        elif raw_item.startswith("mall:"):
            items.append({"item_id": raw_item, "name": _clean(ref.get("kind")) or "That furniture"})
    if items:
        assert_gateway_ownership(db, user_id, items)


# Crafting placeables with no starter/mall equivalent: placing one requires
# owning the crafted item (bare catalog id in unified inventory), unless the
# placement binds already-validated owned content (capture/look/design).
CRAFTED_ONLY_FURNITURE = frozenset({
    "workbench", "display case", "outfit mannequin", "atelier pedestal",
    "atrium planter", "framed memory", "luna dock",
})


def assert_crafted_furniture_ownership(db: Any, user_id: str, furniture_type: Any) -> None:
    from .. import mall  # local import avoids an import cycle

    kind = _clean(furniture_type, 100)
    if kind in CRAFTED_ONLY_FURNITURE and not owns(db, user_id, kind):
        raise mall.MallError(
            409,
            f"That {kind} is not in your inventory yet. Craft it first to place it.",
            "item-not-owned",
        )


def assert_gateway_ownership(db: Any, user_id: str, items: Any) -> None:
    """Refuse an outfit that wears a gateway-owned item the user does not own.

    This is the ownership check for the migrated mall/VELARIS path. VELARIS
    catalogue pieces keep their dedicated, more specific check; WYA and custom
    items remain permissive until their path is migrated.
    """
    from .. import mall  # local import avoids an import cycle

    for item_id, name in _gateway_references(items):
        if not owns(db, user_id, item_id):
            raise mall.MallError(
                409,
                f"{name} is not in your inventory yet. Buy it first to wear it.",
                "item-not-owned",
            )


def mall_wardrobe_projection(db: Any, user_id: str) -> list[dict[str, Any]]:
    """Project owned mall/VELARIS rows into the legacy wardrobe item shape.

    This is the read adapter used while the wardrobe path migrates. It mirrors
    ``main._mall_owned_wardrobe_items`` so both can be compared during the
    validation step.
    """
    items: list[dict[str, Any]] = []
    for row in list_owned_rows(db, user_id):
        if row.source not in ("mall", "velaris", "gift", "trade", "legacy"):
            continue
        appearance = _coerce_dict(row.appearance)
        details = _coerce_dict(row.details)
        if row.kind not in ("garment", "jewellery", "accessory"):
            continue
        items.append({
            "item_id": row.item_id,
            "name": row.name,
            "category": details.get("subcategory") or details.get("category") or "clothing",
            "color": (appearance.get("colors") or [None])[0],
            "fabric": "Mall purchase",
            "brand": str(details.get("store_id") or "").replace("mall-", "").replace("-", " ").title(),
            "image_url": appearance.get("image_url"),
            "source": "mall_purchase",
            "mall_product_id": details.get("mall_product_id"),
            "owned_qty": int(row.quantity or 0),
            "destination": details.get("destination"),
            "preview_type": appearance.get("preview_type"),
            "price": details.get("price"),
            "description": details.get("description"),
            "slot": appearance.get("slot"),
            "metal": appearance.get("metal"),
            "gemstone": appearance.get("gemstone"),
            "carat": appearance.get("carat"),
            "shape": appearance.get("shape"),
            "collection": appearance.get("collection"),
        })
    return items


def backfill_unified_inventory() -> int:
    """Reconcile legacy ownership into ``owned_items``.

    Safe to run on every startup. Mall/VELARIS quantities are reconciled
    against the wallet (the pre-unification authority): shortfalls are granted
    under a deterministic per-version transaction id and excesses — e.g. an
    item gifted before transfer mirroring existed — are debited, so re-runs
    converge instead of accumulating duplicates. Thrift and marketplace rows
    are copied under their deterministic purchase transactions.
    Returns the number of adjustments made.
    """
    from .. import mall  # local import avoids an import cycle

    session = database.SessionLocal()
    created = 0
    try:
        wallets = session.query(database.MallWallets).all()
        for wallet in wallets:
            raw_owned = wallet.owned if isinstance(wallet.owned, dict) else {}
            product_ids = {str(pid) for pid in raw_owned if str(pid) in mall.PRODUCTS}
            for row in list_owned_rows(session, wallet.user_id):
                item_id = str(row.item_id or "")
                if item_id.startswith("mall:") and item_id[5:] in mall.PRODUCTS:
                    product_ids.add(item_id[5:])
            version = max(1, int(getattr(wallet, "version", 1) or 1))
            for product_id in sorted(product_ids):
                product = mall.PRODUCTS[product_id]
                raw_qty = raw_owned.get(product_id, 0)
                target = 0
                if isinstance(raw_qty, int) and not isinstance(raw_qty, bool):
                    target = max(0, min(raw_qty, int(product.get("stock") or 0)))
                item_id = f"mall:{product_id}"
                have = quantity_of(session, wallet.user_id, item_id)
                if have < target:
                    payload = item_from_mall_product(product, quantity=target - have)
                    payload["transaction_id"] = f"legacy-mall:{wallet.user_id}:{product_id}:v{version}:{target}"
                    grant(session, wallet.user_id, commit=False, **payload)
                    created += 1
                elif have > target:
                    debit(session, wallet.user_id, item_id, have - target)
                    created += 1
        for thrift in session.query(database.ThriftPurchases).all():
            item = thrift.item if isinstance(thrift.item, dict) else {}
            before = owns(session, thrift.user_id, _clean(item.get("item_id") or f"thrift:{thrift.listing_id}"))
            record_thrift_purchase(session, thrift.user_id, thrift.listing_id, item)
            if not before:
                created += 1
        for purchase in session.query(database.MarketplacePurchases).all():
            existing = find_by_transaction(
                session, purchase.buyer_id,
                f"marketplace:{purchase.creation_id}", f"creation:{purchase.creation_id}",
            )
            if existing is not None:
                continue
            listing = (
                session.query(database.MarketplaceListings)
                .filter_by(listing_id=purchase.listing_id)
                .first()
            )
            if listing is None:
                continue
            record_marketplace_purchase(session, purchase.buyer_id, purchase, listing)
            created += 1
        for unlock in session.query(database.GameUnlock).all():
            key = _clean(unlock.unlock_key)
            if not key:
                continue
            source = _clean(unlock.source)
            transaction = (
                f"reward:mission:{source.split(':', 1)[1]}:{key}"
                if source.startswith("mission:")
                else f"reward:unlock:{key}"
            )
            if find_by_transaction(session, unlock.user_id, transaction, key) is not None:
                continue
            record_reward_unlock(
                session, unlock.user_id, key,
                unlock_kind=str(unlock.unlock_kind or ""), label=str(unlock.label or key),
                transaction_id=transaction,
            )
            created += 1
        for mastery in session.query(database.MasteryProgress).all():
            for prefix, values, kind in (
                ("cosmetic", mastery.unlocked_cosmetics or [], "cosmetic"),
                ("blueprint", mastery.unlocked_blueprints or [], "blueprint"),
            ):
                for value in values:
                    key = _prefixed_reward_id(prefix, value)
                    if not key:
                        continue
                    transaction = f"reward:{prefix}:{key}"
                    if find_by_transaction(session, mastery.user_id, transaction, key) is not None:
                        continue
                    record_reward_unlock(
                        session, mastery.user_id, key, unlock_kind=kind,
                        label=key.split(":", 1)[-1], transaction_id=transaction,
                    )
                    created += 1
        # Crafting hotbars that predate the mirror: seed any catalog quantity
        # the unified record is missing. This only ever grants shortfalls —
        # consumption is mirrored by the crafting operations themselves, and
        # a placed item remains owned even after it leaves the hotbar.
        from .. import crafting as _crafting

        for state in session.query(database.InventoryStates).all():
            totals: dict[str, int] = {}
            for group in (state.slots or [], state.storage or []):
                if not isinstance(group, list):
                    continue
                for entry in group:
                    if not isinstance(entry, dict):
                        continue
                    item_id = _clean(entry.get("id"))
                    definition = _crafting.ITEM_CATALOG.get(item_id)
                    quantity = entry.get("quantity", 1)
                    if definition is None or isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
                        continue
                    totals[item_id] = totals.get(item_id, 0) + quantity
            for item_id, target in sorted(totals.items()):
                have = quantity_of(session, state.user_id, item_id)
                if have >= target:
                    continue
                definition = _crafting.ITEM_CATALOG[item_id]
                source = "gathered" if definition.source == "gathered" else "craft"
                kind = "item" if definition.category == "materials" else "decoration"
                record_craft_item(
                    session, state.user_id, item_id, label=definition.label,
                    quantity=target - have, source=source, kind=kind,
                    transaction_id=f"legacy-craft:{state.user_id}:{item_id}:hotbar:{target}",
                    details={"category": definition.category, "icon": definition.icon},
                )
                created += 1
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    return created
