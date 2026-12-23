"""Designer briefs, bookings and contract workflow."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ... import database, mall
from ..common import CAREER_ROLES, FashionSystemError, bounded_int, clean_text, enum_value, utcnow
from .support import _day, _iso, _new_id


def _contract_payload(row: database.FashionContract) -> Dict[str, Any]:
    return {
        "contract_id": row.contract_id, "role": row.role,
        "counterpart_kind": row.counterpart_kind, "counterpart_id": row.counterpart_id,
        "kind": row.kind, "title": row.title, "brief": dict(row.brief or {}),
        "budget": int(row.budget or 0), "deadline_day": int(row.deadline_day or 0),
        "status": row.status, "revisions": int(row.revisions or 0),
        "feedback": list(row.feedback or []), "deliverable": dict(row.deliverable or {}),
        "rating": int(row.rating or 0),
        "created_at": _iso(row.created_at), "updated_at": _iso(row.updated_at),
    }


def _contract_row(db: Session, user_id: str, contract_id: str) -> database.FashionContract:
    row = db.query(database.FashionContract).filter_by(user_id=user_id, contract_id=contract_id).first()
    if row is None:
        raise FashionSystemError(404, "Contract not found")
    return row


def offer_contract(
    db: Session,
    user_id: str,
    *,
    role: Any = "designer",
    counterpart_kind: Any = "brand",
    counterpart_id: Any = "",
    kind: Any = "commission",
    title: Any = "",
    brief: Any = None,
    budget: Any = 0,
    deadline_day: Any = 0,
) -> Dict[str, Any]:
    role_value = enum_value(role, CAREER_ROLES, "role", "designer")
    brief_data = brief if isinstance(brief, dict) else {}
    row = database.FashionContract(
        contract_id=_new_id("ctr"),
        user_id=user_id,
        role=role_value,
        counterpart_kind=clean_text(counterpart_kind, 16) or "brand",
        counterpart_id=clean_text(counterpart_id, 80),
        kind=clean_text(kind, 24) or "commission",
        title=clean_text(title, 120) or "Fashion brief",
        brief=brief_data,
        budget=bounded_int(budget, 0, 0, 1_000_000),
        deadline_day=_day(deadline_day),
        status="offered",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _contract_payload(row)


def list_contracts(
    db: Session,
    user_id: str,
    *,
    role: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 20,
) -> List[Dict[str, Any]]:
    q = db.query(database.FashionContract).filter_by(user_id=user_id)
    if role:
        q = q.filter_by(role=enum_value(role, CAREER_ROLES, "role", "designer"))
    if status:
        q = q.filter_by(status=clean_text(status, 16))
    rows = q.order_by(database.FashionContract.created_at.desc()).limit(max(1, min(limit, 100))).all()
    return [_contract_payload(row) for row in rows]


def accept_contract(db: Session, user_id: str, contract_id: str) -> Dict[str, Any]:
    row = _contract_row(db, user_id, contract_id)
    if row.status != "offered":
        raise FashionSystemError(409, "That contract is not waiting for acceptance.")
    row.status = "active"
    db.commit()
    db.refresh(row)
    return _contract_payload(row)


def submit_contract(
    db: Session,
    user_id: str,
    contract_id: str,
    *,
    deliverable: Any = None,
    day: Any = 0,
) -> Dict[str, Any]:
    row = _contract_row(db, user_id, contract_id)
    if row.status not in ("active", "revision"):
        raise FashionSystemError(409, "That contract is not active.")
    today = _day(day)
    late = today > int(row.deadline_day or 0) and int(row.deadline_day or 0) > 0
    payload = deliverable if isinstance(deliverable, dict) else {"note": clean_text(deliverable, 300)}
    payload["submitted_day"] = today
    payload["late"] = late
    row.deliverable = payload
    row.status = "submitted"
    db.commit()
    db.refresh(row)
    return _contract_payload(row)


def review_contract(
    db: Session,
    user_id: str,
    contract_id: str,
    *,
    approve: bool = True,
    feedback: Any = "",
    rating: Any = 0,
) -> Dict[str, Any]:
    row = _contract_row(db, user_id, contract_id)
    if row.status != "submitted":
        raise FashionSystemError(409, "Nothing has been submitted for review.")
    feedback_list = list(row.feedback or [])
    feedback_list.append({"at": _iso(utcnow()), "text": clean_text(feedback, 300), "approved": bool(approve)})
    row.feedback = feedback_list[-20:]
    if approve:
        row.status = "approved"
        row.rating = bounded_int(rating, 3, 0, 5)
    else:
        row.revisions = int(row.revisions or 0) + 1
        row.status = "revision" if row.revisions < 3 else "declined"
    db.commit()
    db.refresh(row)
    return _contract_payload(row)


def claim_contract_reward(db: Session, user_id: str, contract_id: str) -> Dict[str, Any]:
    from .careers import _career_row
    mall.get_wallet(db, user_id)
    mall._begin_write_transaction(db)
    row = (
        db.query(database.FashionContract)
        .filter_by(contract_id=clean_text(contract_id, 64), user_id=user_id)
        .with_for_update()
        .first()
    )
    if row is None:
        db.rollback()
        raise FashionSystemError(404, "Contract not found.")
    if row.status != "approved":
        db.rollback()
        raise FashionSystemError(409, "Only approved contracts pay out.")
    if (row.deliverable or {}).get("paid"):
        db.rollback()
        raise FashionSystemError(409, "That contract has already been paid.")
    penalty = 0
    if (row.deliverable or {}).get("late"):
        penalty = min(int(row.budget or 0), 10 * max(0, int(row.deliverable.get("submitted_day", 0)) - int(row.deadline_day or 0)))
    payout = max(0, int(row.budget or 0) - penalty)
    if payout > 0:
        try:
            mall.apply_credit_delta(
                db, user_id, amount=payout, kind="fashion_contract_income",
                description=f"Fashion contract: {row.title}",
                idempotency_key=f"fashion-contract:{row.contract_id}",
                commit=False,
            )
        except mall.MallError as exc:
            db.rollback()
            raise FashionSystemError(exc.status_code, exc.detail) from exc
    deliverable = dict(row.deliverable or {})
    deliverable["paid"] = True
    deliverable["payout"] = payout
    row.deliverable = deliverable
    career = _career_row(db, user_id, row.role)
    career.income = int(career.income or 0) + payout
    if row.rating:
        career.reputation = int(career.reputation or 0) + row.rating
    db.commit()
    db.refresh(row)
    return {"contract": _contract_payload(row), "paid": payout, "penalty": penalty}
