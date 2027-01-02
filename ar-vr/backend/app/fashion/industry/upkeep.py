"""Recurring player business costs: daily boutique rent and staff payroll.

Player-owned boutiques declare a daily ``rent_due`` and hired staff carry a
daily ``salary``; design studios carry staff salaries too. Without a scheduler
those costs were only displayed, never charged. The world heartbeat submits
one upkeep job per game day (idempotent by game day) and this module charges
each cost through the append-only wallet ledger with a per-business, per-day
idempotency key. A wallet can never go negative: an unaffordable charge is
skipped, recorded once as an ``upkeep_shortfall`` economic event, and the job
still completes so the next day can try again.
"""
from __future__ import annotations

from typing import Any, Dict, List

from sqlalchemy.orm import Session

from ... import database, job_worker, mall

FASHION_UPKEEP_JOB = "fashion_business_upkeep"


def _charge(
    db: Session,
    owner_id: str,
    amount: int,
    *,
    kind: str,
    description: str,
    key: str,
    business_id: str,
) -> str:
    """Charge one daily cost. Returns paid|replayed|shortfall."""
    if amount <= 0:
        return "none"
    try:
        result = mall.apply_credit_delta(
            db,
            owner_id,
            amount=-int(amount),
            kind=kind,
            description=description[:255],
            idempotency_key=key,
            details={"business_id": business_id, "cost_kind": kind},
        )
    except mall.MallError as exc:
        if exc.status_code == 409 and getattr(exc, "reason", "") == "insufficient-credits":
            db.rollback()
            mall.record_economic_event(
                db,
                owner_id,
                event_type="upkeep_shortfall",
                amount=-int(amount),
                description=description[:255],
                details={"business_id": business_id, "cost_kind": kind},
                dedupe_key=key,
            )
            db.commit()
            return "shortfall"
        raise
    return "replayed" if result.get("replayed") else "paid"


def _staff_rows(employees: Any) -> List[Dict[str, Any]]:
    if not isinstance(employees, list):
        return []
    return [entry for entry in employees if isinstance(entry, dict)]


def run_business_upkeep(db: Session, day_index: int) -> Dict[str, Any]:
    """Charge one game day of rent and payroll for every player business.

    Idempotent per business/staff member/day: re-running the job (or a retry
    after a partial run) never charges the same daily cost twice.
    """
    day = max(0, int(day_index))
    counts = {
        "rent_paid": 0, "rent_shortfall": 0, "rent_replayed": 0,
        "payroll_paid": 0, "payroll_shortfall": 0, "payroll_replayed": 0,
    }

    boutiques = (
        db.query(database.FashionBoutique)
        .filter(database.FashionBoutique.status == "open")
        .order_by(database.FashionBoutique.boutique_id.asc())
        .all()
    )
    boutique_rows = [
        (
            str(row.owner_id or ""),
            str(row.boutique_id or ""),
            str(row.name or "Boutique"),
            max(0, int(row.rent_due or 0)),
            _staff_rows(row.employees),
        )
        for row in boutiques
    ]
    for owner_id, boutique_id, name, rent, employees in boutique_rows:
        if not owner_id or not boutique_id:
            continue
        outcome = _charge(
            db, owner_id, rent,
            kind="boutique_rent",
            description=f"Daily rent for {name}",
            key=f"boutique-rent:{boutique_id}:{day}",
            business_id=boutique_id,
        )
        if outcome in ("paid", "replayed", "shortfall"):
            counts[f"rent_{outcome}"] += 1
        for employee in employees:
            salary = max(0, int(employee.get("salary") or 0))
            if salary <= 0:
                continue
            employee_id = str(employee.get("employee_id") or employee.get("name") or "staff")
            outcome = _charge(
                db, owner_id, salary,
                kind="staff_payroll",
                description=f"Staff pay at {name}: {employee.get('name') or 'Assistant'}",
                key=f"boutique-payroll:{boutique_id}:{employee_id}:{day}",
                business_id=boutique_id,
            )
            if outcome in ("paid", "replayed", "shortfall"):
                counts[f"payroll_{outcome}"] += 1

    studios = db.query(database.FashionStudio).order_by(database.FashionStudio.user_id.asc()).all()
    studio_rows = [
        (str(studio.user_id or ""), _staff_rows(studio.employees))
        for studio in studios
    ]
    for owner_id, employees in studio_rows:
        if not owner_id:
            continue
        for employee in employees:
            salary = max(0, int(employee.get("salary") or 0))
            if salary <= 0:
                continue
            employee_id = str(employee.get("employee_id") or employee.get("name") or "staff")
            outcome = _charge(
                db, owner_id, salary,
                kind="staff_payroll",
                description=f"Studio staff pay: {employee.get('name') or 'Studio assistant'}",
                key=f"studio-payroll:{owner_id}:{employee_id}:{day}",
                business_id=f"studio:{owner_id}",
            )
            if outcome in ("paid", "replayed", "shortfall"):
                counts[f"payroll_{outcome}"] += 1

    return {
        "day": day,
        "boutiques_checked": len(boutique_rows),
        "studios_checked": len(studio_rows),
        **counts,
    }


@job_worker.register_handler(FASHION_UPKEEP_JOB)
def handle_fashion_business_upkeep(db: Session, payload: Dict[str, Any]) -> Dict[str, Any]:
    raw_day = (payload or {}).get("day")
    if raw_day is None:
        from ...npc import runtime as npc_runtime

        raw_day = int(npc_runtime.world_game_time(db))
    return run_business_upkeep(db, int(raw_day))


__all__ = ["FASHION_UPKEEP_JOB", "handle_fashion_business_upkeep", "run_business_upkeep"]
