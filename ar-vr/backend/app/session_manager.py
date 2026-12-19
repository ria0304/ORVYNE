"""Persistent authentication session management for ORVYNE.

Provides durable sessions with:
  - Unique session IDs bound to a real database row
  - Access-token identity (jti) binding
  - Refresh-token rotation with reuse detection
  - Individual and global revocation
  - Expiry, last-activity tracking and cleanup
  - Device metadata for multi-device management

The database row is always authoritative. Callers must never trust a
user-supplied session ID or ownership claim.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from .models_accounts import UserSession

logger = logging.getLogger(__name__)

ACCESS_TOKEN_TTL_SECONDS = int(__import__("os").getenv("ORVYNE_TOKEN_TTL_SECONDS", str(12 * 3600)))
REFRESH_TOKEN_TTL_SECONDS = int(__import__("os").getenv("ORVYNE_REFRESH_TOKEN_TTL_SECONDS", str(30 * 24 * 3600)))
REPLAY_WINDOW_SECONDS = 5  # window in which refresh reuse is treated as theft


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: Optional[datetime]) -> Optional[datetime]:
    """Normalize a datetime to UTC-aware (SQLite returns naive datetimes)."""
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _hash_token(token: str) -> str:
    """Hash a token for storage. Raw tokens are never persisted."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _new_session_id() -> str:
    return secrets.token_urlsafe(32)


def create_session(
    db: Session,
    user_id: str,
    *,
    token_version: int,
    device_info: Optional[Dict[str, Any]] = None,
    ttl_seconds: int = REFRESH_TOKEN_TTL_SECONDS,
) -> UserSession:
    """Create a new persistent session for a user."""
    session = UserSession(
        session_id=_new_session_id(),
        user_id=user_id,
        token_version=int(token_version),
        created_at=_now(),
        expires_at=_now() + timedelta(seconds=ttl_seconds),
        last_activity_at=_now(),
        status="active",
        device_info=device_info or {},
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    _record_session_event(user_id, "session_created", session.session_id, "success")
    return session


def bind_access_token(db: Session, session_id: str, access_jti: str) -> bool:
    """Bind an access-token jti to a session. Returns True on success."""
    row = db.query(UserSession).filter_by(session_id=session_id, status="active").first()
    if row is None:
        return False
    row.access_jti = access_jti
    row.last_activity_at = _now()
    db.commit()
    return True


def bind_refresh_token(db: Session, session_id: str, refresh_token: str) -> bool:
    """Store the hash of the current refresh token for a session."""
    row = db.query(UserSession).filter_by(session_id=session_id, status="active").first()
    if row is None:
        return False
    row.refresh_token_hash = _hash_token(refresh_token)
    row.last_activity_at = _now()
    db.commit()
    return True


def get_active_session(db: Session, session_id: str) -> Optional[UserSession]:
    """Return an active, non-expired session, or None."""
    row = db.query(UserSession).filter_by(session_id=session_id, status="active").first()
    if row is None:
        return None
    expires = _as_utc(row.expires_at)
    if expires is not None and expires <= _now():
        # Lazily mark expired sessions so they never authenticate.
        row.status = "expired"
        db.commit()
        return None
    return row


def session_is_valid(db: Session, session_id: str, user_id: str) -> bool:
    """Verify a session belongs to a user and is active (server-side)."""
    row = get_active_session(db, session_id)
    return row is not None and row.user_id == user_id


def touch_session(db: Session, session_id: str) -> bool:
    """Update last activity. Returns True if session was active."""
    row = get_active_session(db, session_id)
    if row is None:
        return False
    row.last_activity_at = _now()
    db.commit()
    return True


def rotate_refresh_token(
    db: Session,
    session_id: str,
    presented_refresh_token: str,
    new_refresh_token: str,
) -> str:
    """Rotate a refresh token with reuse detection.

    Returns "ok" on success, "invalid" if the token doesn't match, and
    "reuse_detected" if a previously-rotated token is reused (which revokes
    the whole session immediately).

    Uses a compare-and-swap on the stored token hash so simultaneous refresh
    requests cannot both succeed.
    """
    row = get_active_session(db, session_id)
    if row is None or not row.refresh_token_hash:
        return "invalid"

    presented_hash = _hash_token(presented_refresh_token)
    if not hmac.compare_digest(presented_hash, row.refresh_token_hash):
        # Hash mismatch on an active session that has a refresh token means
        # either a stale/old token was reused or an attacker is replaying.
        # Treat as reuse: revoke session for safety.
        row.status = "revoked"
        row.revoked_at = _now()
        db.commit()
        _record_session_event(row.user_id, "refresh_reuse_detected", session_id, "warning")
        return "reuse_detected"

    # CAS: update hash only if still equal to presented hash.
    result = db.query(UserSession).filter(
        UserSession.session_id == session_id,
        UserSession.status == "active",
        UserSession.refresh_token_hash == row.refresh_token_hash,
    ).update(
        {
            "refresh_token_hash": _hash_token(new_refresh_token),
            "last_activity_at": _now(),
        },
        synchronize_session=False,
    )
    db.commit()
    if result != 1:
        # Another request rotated first; this is a concurrent reuse.
        row = db.query(UserSession).filter_by(session_id=session_id).first()
        if row is not None:
            row.status = "revoked"
            row.revoked_at = _now()
            db.commit()
            _record_session_event(row.user_id, "refresh_reuse_detected", session_id, "warning")
        return "reuse_detected"
    return "ok"


def revoke_session(db: Session, user_id: str, session_id: str) -> bool:
    """Revoke a single session. Returns True if a session was revoked."""
    row = db.query(UserSession).filter_by(session_id=session_id, user_id=user_id).first()
    if row is None:
        return False
    if row.status != "revoked":
        row.status = "revoked"
        row.revoked_at = _now()
        db.commit()
        _record_session_event(user_id, "session_revoked", session_id, "success")
    return True


def revoke_all_sessions(db: Session, user_id: str) -> int:
    """Revoke all active sessions for a user. Returns the count revoked."""
    rows = db.query(UserSession).filter_by(user_id=user_id, status="active").all()
    now = _now()
    for row in rows:
        row.status = "revoked"
        row.revoked_at = now
    if rows:
        db.commit()
    _record_session_event(user_id, "all_sessions_revoked", None, "success", count=len(rows))
    return len(rows)


def cleanup_expired_sessions(db: Session, older_than_days: int = 7) -> int:
    """Delete expired/revoked sessions older than a retention window."""
    cutoff = _now() - timedelta(days=older_than_days)
    # Use SQL-level comparison so SQLite/Postgres handle their own datetime types.
    count = db.query(UserSession).filter(
        UserSession.status.in_(["expired", "revoked"]),
        UserSession.revoked_at.isnot(None),
        UserSession.revoked_at < cutoff,
    ).delete(synchronize_session=False)
    if count:
        db.commit()
    return count


def list_user_sessions(db: Session, user_id: str) -> list[Dict[str, Any]]:
    """List a user's sessions with metadata (no tokens)."""
    rows = db.query(UserSession).filter_by(user_id=user_id).order_by(UserSession.created_at.desc()).all()
    return [
        {
            "session_id": row.session_id,
            "status": row.status,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "expires_at": row.expires_at.isoformat() if row.expires_at else None,
            "last_activity_at": row.last_activity_at.isoformat() if row.last_activity_at else None,
            "device_info": row.device_info,
        }
        for row in rows
    ]


def session_belongs_to_user(db: Session, session_id: str, user_id: str) -> bool:
    """Server-side ownership verification for a session."""
    row = db.query(UserSession).filter_by(session_id=session_id).first()
    return row is not None and row.user_id == user_id


def _record_session_event(
    user_id: str,
    event_type: str,
    session_id: Optional[str],
    outcome: str,
    **extra: Any,
) -> None:
    try:
        from .permissions import AuditEvent, log_audit_event

        details: Dict[str, Any] = {}
        if session_id:
            details["session_id"] = session_id
        details.update(extra)
        log_audit_event(
            AuditEvent(
                event_type="session_revocation" if "session" in event_type or "refresh" in event_type else "login",
                user_id=user_id,
                resource_type="session",
                resource_id=session_id,
                details=details,
                outcome=outcome,
            )
        )
    except Exception:
        logger.warning("session audit event failed for %s/%s", user_id, event_type, exc_info=True)


__all__ = [
    "REFRESH_TOKEN_TTL_SECONDS",
    "bind_access_token",
    "bind_refresh_token",
    "cleanup_expired_sessions",
    "create_session",
    "get_active_session",
    "list_user_sessions",
    "revoke_all_sessions",
    "revoke_session",
    "rotate_refresh_token",
    "session_belongs_to_user",
    "session_is_valid",
    "touch_session",
]
