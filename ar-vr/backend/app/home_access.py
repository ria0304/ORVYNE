"""Standing home-access grants (shared property management).

Visit invites are short-lived sessions. A grant is a durable host-to-guest
permission (visitor, collaborator or moderator) that survives restarts until
either side revokes it, so trusted neighbours can return or keep helping with
a home build without a fresh invite.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from . import database

ROLES = ("visitor", "collaborator", "moderator")
ROLE_RANK = {role: index for index, role in enumerate(ROLES, start=1)}
MAX_NOTE = 240


class HomeAccessError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _clean(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _iso(value: Any) -> Optional[str]:
    return value.isoformat() if value is not None else None


def _payload(row: database.HomeAccessGrant) -> Dict[str, Any]:
    return {
        "grant_id": row.grant_id,
        "host_user_id": row.host_user_id,
        "guest_user_id": row.guest_user_id,
        "role": row.role,
        "status": row.status,
        "note": row.note or "",
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def _blocked(db: Session, first: str, second: str) -> bool:
    return db.query(database.UserBlock).filter(
        ((database.UserBlock.blocker_id == first) & (database.UserBlock.blocked_id == second))
        | ((database.UserBlock.blocker_id == second) & (database.UserBlock.blocked_id == first))
    ).first() is not None


def active_grant(db: Session, host_user_id: str, guest_user_id: str) -> Optional[database.HomeAccessGrant]:
    host = _clean(host_user_id, 64)
    guest = _clean(guest_user_id, 64)
    if not host or not guest or host == guest:
        return None
    return db.query(database.HomeAccessGrant).filter_by(
        host_user_id=host, guest_user_id=guest, status="active",
    ).first()


def grant_role(db: Session, host_user_id: str, guest_user_id: str) -> Optional[str]:
    row = active_grant(db, host_user_id, guest_user_id)
    return str(row.role) if row is not None else None


def effective_role(
    db: Session,
    host_user_id: str,
    guest_user_id: str,
    session_role: Optional[str] = None,
) -> Optional[str]:
    """Strongest role from a standing grant and/or an active visit session."""
    roles = [str(session_role or ""), str(grant_role(db, host_user_id, guest_user_id) or "")]
    best = max(roles, key=lambda role: ROLE_RANK.get(role, 0))
    return best or None


def visit_granted(db: Session, host_user_id: str, guest_user_id: str) -> bool:
    return active_grant(db, host_user_id, guest_user_id) is not None


def can_edit(db: Session, host_user_id: str, guest_user_id: str, session_role: Optional[str] = None) -> bool:
    return effective_role(db, host_user_id, guest_user_id, session_role) == "collaborator"


def list_grants(db: Session, user_id: str) -> Dict[str, List[Dict[str, Any]]]:
    given = db.query(database.HomeAccessGrant).filter_by(host_user_id=user_id).order_by(database.HomeAccessGrant.id.desc()).all()
    received = db.query(database.HomeAccessGrant).filter_by(guest_user_id=user_id).order_by(database.HomeAccessGrant.id.desc()).all()
    return {"given": [_payload(row) for row in given], "received": [_payload(row) for row in received]}


def grant_access(
    db: Session,
    host_user_id: str,
    guest_user_id: str,
    *,
    role: Any = "visitor",
    note: Any = "",
    commit: bool = True,
) -> Dict[str, Any]:
    guest = _clean(guest_user_id, 64)
    if not guest or guest == host_user_id:
        raise HomeAccessError(422, "Choose another player to grant home access.")
    if db.query(database.Account).filter_by(id=guest, is_active=True).first() is None:
        raise HomeAccessError(404, "That player does not exist.")
    if _blocked(db, host_user_id, guest):
        raise HomeAccessError(403, "You cannot grant access while either side has a block.")
    role_value = _clean(role, 16).lower()
    if role_value not in ROLES:
        raise HomeAccessError(422, f"role must be one of: {', '.join(ROLES)}")
    row = db.query(database.HomeAccessGrant).filter_by(
        host_user_id=host_user_id, guest_user_id=guest,
    ).first()
    if row is None:
        row = database.HomeAccessGrant(
            grant_id=f"hag_{uuid.uuid4().hex[:16]}",
            host_user_id=host_user_id,
            guest_user_id=guest,
        )
        db.add(row)
    row.role = role_value
    row.status = "active"
    row.note = _clean(note, MAX_NOTE)
    row.updated_at = datetime.now(timezone.utc)
    if commit:
        db.commit()
        db.refresh(row)
    else:
        db.flush()
    return _payload(row)


def revoke_access(
    db: Session,
    actor_user_id: str,
    grant_id: str,
    *,
    commit: bool = True,
) -> Dict[str, Any]:
    row = db.query(database.HomeAccessGrant).filter_by(grant_id=_clean(grant_id, 64)).first()
    if row is None:
        raise HomeAccessError(404, "Home access grant not found.")
    if actor_user_id not in (row.host_user_id, row.guest_user_id):
        raise HomeAccessError(403, "Only the host or guest can revoke this grant.")
    if row.status != "revoked":
        row.status = "revoked"
        row.updated_at = datetime.now(timezone.utc)
    if commit:
        db.commit()
        db.refresh(row)
    else:
        db.flush()
    return _payload(row)


__all__ = [
    "ROLES", "HomeAccessError", "active_grant", "can_edit", "effective_role",
    "grant_access", "grant_role", "list_grants", "revoke_access", "visit_granted",
]
