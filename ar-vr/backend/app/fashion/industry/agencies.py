"""Modelling agencies: applications, casting rosters and agency reputation.

An agency is owned by one player. Models apply with a portfolio, the owner
approves or declines, and an approved model joins the roster. Roster size and
agency count are bounded so the system stays legible.
"""
from __future__ import annotations

from typing import Any, Dict, List

from sqlalchemy.orm import Session

from ... import database
from ..common import FashionSystemError, bounded_int, clean_text, utcnow
from .support import _iso, _new_id

MAX_AGENCIES_PER_OWNER = 2
MAX_ROSTER = 50
MAX_APPLICATIONS_PER_MODEL = 5


def _agency_payload(row: database.FashionAgency) -> Dict[str, Any]:
    return {
        "agency_id": row.agency_id, "owner_id": row.owner_id, "name": row.name,
        "reputation": int(row.reputation or 0), "commission": int(row.commission or 15),
        "roster": list(row.roster or []), "status": row.status,
        "models": len(row.roster or []), "created_at": _iso(row.created_at),
    }


def _agency_row(db: Session, agency_id: str) -> database.FashionAgency:
    row = db.query(database.FashionAgency).filter_by(agency_id=clean_text(agency_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Agency not found")
    return row


def _application_payload(row: database.FashionAgencyApplication) -> Dict[str, Any]:
    return {
        "application_id": row.id, "agency_id": row.agency_id, "model_id": row.model_id,
        "status": row.status, "portfolio": dict(row.portfolio or {}),
        "created_at": _iso(row.created_at),
    }


def open_agency(db: Session, user_id: str, *, name: Any, commission: Any = 15) -> Dict[str, Any]:
    owned = db.query(database.FashionAgency).filter_by(owner_id=user_id, status="open").count()
    if owned >= MAX_AGENCIES_PER_OWNER:
        raise FashionSystemError(409, f"You can run at most {MAX_AGENCIES_PER_OWNER} agencies.")
    row = database.FashionAgency(
        agency_id=_new_id("agn"),
        owner_id=user_id,
        name=clean_text(name, 80) or "Untitled agency",
        commission=bounded_int(commission, 15, 0, 40),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _agency_payload(row)


def list_agencies(db: Session, query: str = "", limit: int = 20) -> List[Dict[str, Any]]:
    rows = (
        db.query(database.FashionAgency)
        .filter_by(status="open")
        .order_by(database.FashionAgency.reputation.desc())
        .limit(max(1, min(limit, 100)))
        .all()
    )
    needle = clean_text(query, 80).lower()
    if needle:
        rows = [row for row in rows if needle in row.name.lower()]
    return [_agency_payload(row) for row in rows]


def agency_profile(db: Session, agency_id: str) -> Dict[str, Any]:
    row = _agency_row(db, agency_id)
    applications = (
        db.query(database.FashionAgencyApplication)
        .filter_by(agency_id=row.agency_id)
        .order_by(database.FashionAgencyApplication.created_at.desc())
        .limit(100)
        .all()
    )
    return {
        **_agency_payload(row),
        "applications": [_application_payload(entry) for entry in applications],
        "pending": sum(1 for entry in applications if entry.status == "pending"),
        "sections": ["about", "roster", "applications", "bookings"],
    }


def apply_to_agency(
    db: Session,
    user_id: str,
    agency_id: str,
    *,
    portfolio: Any = None,
) -> Dict[str, Any]:
    agency = _agency_row(db, agency_id)
    if agency.owner_id == user_id:
        raise FashionSystemError(422, "You cannot apply to your own agency.")
    if agency.status != "open":
        raise FashionSystemError(409, "That agency is closed.")
    if len(agency.roster or []) >= MAX_ROSTER:
        raise FashionSystemError(409, "That agency's roster is full.")
    active = db.query(database.FashionAgencyApplication).filter_by(model_id=user_id).all()
    if len(active) >= MAX_APPLICATIONS_PER_MODEL:
        raise FashionSystemError(409, "You already have too many agency applications.")
    existing = db.query(database.FashionAgencyApplication).filter_by(
        agency_id=agency.agency_id, model_id=user_id,
    ).first()
    if existing is not None:
        raise FashionSystemError(409, "You already applied to that agency.")
    document = portfolio if isinstance(portfolio, dict) else {}
    row = database.FashionAgencyApplication(
        agency_id=agency.agency_id,
        model_id=user_id,
        portfolio={
            "looks": [clean_text(entry, 80) for entry in (document.get("looks") or [])][:20]
            if isinstance(document.get("looks"), list) else [],
            "note": clean_text(document.get("note"), 300),
            "experience": clean_text(document.get("experience"), 120),
        },
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _application_payload(row)


def review_agency_application(
    db: Session,
    user_id: str,
    agency_id: str,
    application_id: Any,
    *,
    approve: bool = True,
) -> Dict[str, Any]:
    agency = _agency_row(db, agency_id)
    if agency.owner_id != user_id:
        raise FashionSystemError(403, "Only the agency's owner can review applications.")
    row = db.query(database.FashionAgencyApplication).filter_by(
        id=bounded_int(application_id, 0, 0, 2_000_000_000), agency_id=agency.agency_id,
    ).first()
    if row is None:
        raise FashionSystemError(404, "Application not found")
    if row.status != "pending":
        raise FashionSystemError(409, "That application was already reviewed.")
    if approve:
        roster = list(agency.roster or [])
        if row.model_id in roster:
            raise FashionSystemError(409, "That model is already on the roster.")
        if len(roster) >= MAX_ROSTER:
            raise FashionSystemError(409, "That agency's roster is full.")
        roster.append(row.model_id)
        agency.roster = roster
        agency.reputation = int(agency.reputation or 0) + 2
        row.status = "approved"
    else:
        row.status = "declined"
    db.commit()
    db.refresh(row)
    return _application_payload(row)


def agency_booking(
    db: Session,
    user_id: str,
    agency_id: str,
    model_id: str,
    *,
    title: Any,
    fee: Any = 0,
) -> Dict[str, Any]:
    """Book a rostered model through the agency (records the booking)."""
    agency = _agency_row(db, agency_id)
    if agency.owner_id != user_id:
        raise FashionSystemError(403, "Only the agency's owner can book its models.")
    model = clean_text(model_id, 64)
    if model not in set(agency.roster or []):
        raise FashionSystemError(404, "That model is not on this agency's roster.")
    booking: Dict[str, Any] = {
        "booking_id": _new_id("bkg"), "model_id": model,
        "title": clean_text(title, 120) or "Agency booking",
        "fee": bounded_int(fee, 0, 0, 1_000_000),
        "commission": int(agency.commission or 15),
        "at": _iso(utcnow()),
    }
    details = db.query(database.FashionCareer).filter_by(user_id=model, role="model").first()
    if details is not None:
        details.income = int(details.income or 0) + booking["fee"]
    agency.reputation = int(agency.reputation or 0) + 1
    db.commit()
    return {"agency": _agency_payload(agency), "booking": booking}
