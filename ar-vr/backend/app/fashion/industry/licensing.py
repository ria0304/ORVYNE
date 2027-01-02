"""Design licensing: who may use a design, for what, and at what royalty.

A design's owner (the player who saved it) grants a bounded licence to another
account. Licences are additive records: revoking one never deletes history,
and an exclusive licence blocks any other active licence for the same design.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ... import database
from ..common import FashionSystemError, bounded_int, clean_text, enum_value, utcnow
from .support import _iso, _new_id

LICENCE_SCOPES = ("personal", "commercial", "exclusive")


def _licence_payload(row: database.FashionDesignLicence) -> Dict[str, Any]:
    return {
        "licence_id": row.licence_id, "design_id": row.design_id,
        "licensor_id": row.licensor_id, "licensee_id": row.licensee_id,
        "scope": row.scope, "royalty_percent": int(row.royalty_percent or 0),
        "terms": dict(row.terms or {}), "status": row.status,
        "created_at": _iso(row.created_at),
    }


def _design_row(db: Session, design_id: str) -> database.FashionDesign:
    row = db.query(database.FashionDesign).filter_by(design_id=clean_text(design_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Design not found")
    return row


def grant_design_licence(
    db: Session,
    user_id: str,
    design_id: str,
    licensee_id: str,
    *,
    scope: Any = "personal",
    royalty_percent: Any = 0,
    terms: Any = None,
) -> Dict[str, Any]:
    design = _design_row(db, design_id)
    if design.user_id != user_id:
        raise FashionSystemError(403, "Only the design's owner can license it.")
    licensee = clean_text(licensee_id, 64)
    if not licensee or licensee == user_id:
        raise FashionSystemError(422, "Choose another player as the licensee.")
    if db.query(database.Account).filter_by(id=licensee).first() is None:
        raise FashionSystemError(404, "That player does not exist.")
    scope_value = enum_value(scope, LICENCE_SCOPES, "scope", "personal")
    royalty = bounded_int(royalty_percent, 0, 0, 50)
    active = db.query(database.FashionDesignLicence).filter_by(design_id=design.design_id, status="active").all()
    if any(row.licensee_id == licensee and row.scope == scope_value for row in active):
        raise FashionSystemError(409, "That licence already exists.")
    if scope_value == "exclusive" and active:
        raise FashionSystemError(409, "An exclusive licence cannot be granted while others are active.")
    if any(row.scope == "exclusive" for row in active):
        raise FashionSystemError(409, "This design already has an exclusive licence.")
    document = terms if isinstance(terms, dict) else {}
    row = database.FashionDesignLicence(
        licence_id=_new_id("lic"),
        design_id=design.design_id,
        licensor_id=user_id,
        licensee_id=licensee,
        scope=scope_value,
        royalty_percent=royalty,
        terms={
            "attribution_required": bool(document.get("attribution_required", True)),
            "resale_allowed": bool(document.get("resale_allowed", False)),
            "territories": [clean_text(entry, 40) for entry in (document.get("territories") or [])][:20]
            if isinstance(document.get("territories"), list) else [],
            "note": clean_text(document.get("note"), 300),
        },
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _licence_payload(row)


def list_design_licences(db: Session, user_id: str, design_id: Optional[str] = None) -> List[Dict[str, Any]]:
    q = db.query(database.FashionDesignLicence).filter(
        (database.FashionDesignLicence.licensor_id == user_id)
        | (database.FashionDesignLicence.licensee_id == user_id)
    )
    if design_id:
        q = q.filter_by(design_id=clean_text(design_id, 64))
    rows = q.order_by(database.FashionDesignLicence.created_at.desc()).limit(200).all()
    return [_licence_payload(row) for row in rows]


def revoke_design_licence(db: Session, user_id: str, licence_id: str) -> Dict[str, Any]:
    row = db.query(database.FashionDesignLicence).filter_by(licence_id=clean_text(licence_id, 64)).first()
    if row is None:
        raise FashionSystemError(404, "Licence not found")
    if row.licensor_id != user_id:
        raise FashionSystemError(403, "Only the licensor can revoke this licence.")
    if row.status != "active":
        raise FashionSystemError(409, "That licence is already revoked.")
    row.status = "revoked"
    row.terms = {**(row.terms or {}), "revoked_at": _iso(utcnow())}
    db.commit()
    db.refresh(row)
    return _licence_payload(row)
