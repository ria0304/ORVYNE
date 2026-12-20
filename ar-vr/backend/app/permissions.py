"""Resource-level permission checking for ORVYNE subsystems.

Provides a unified backend permission check that covers:
  - Inventory and wardrobe
  - Player-created assets
  - Homes and private interiors
  - Marketplace listings
  - Wallet and transactions
  - NPC interactions
  - Social relationships
  - Multiplayer sessions
  - Luna tool execution

Never rely on frontend visibility or user-supplied IDs as proof of ownership.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Set

from sqlalchemy.orm import Session

from .models.accounts import Permission

logger = logging.getLogger(__name__)


# ── Role hierarchy ────────────────────────────────────────────────────────

# owner > collaborator > visitor; administrator overrides all resource checks;
# public_viewer allows view-only without explicit grant
ROLE_CAN_MODIFY: set[str] = {"owner", "collaborator", "administrator"}
ROLE_CAN_ADMIN: set[str] = {"administrator"}
ROLE_CAN_VIEW: set[str] = {"owner", "collaborator", "visitor", "public_viewer"}

# Resources where administrator override is NOT implicit. Sensitive financial,
# ownership and permission changes require an explicit administrator grant
# from the caller (allowed_roles must contain "administrator").
SENSITIVE_RESOURCE_TYPES: frozenset[str] = frozenset({
    "wallet", "financial", "ownership_transfer", "permission", "account",
})

# System-wide sensitive operations require an explicit administrator role in
# allowed_roles as well as an active admin grant.
SENSITIVE_ACTIONS: frozenset[str] = frozenset({
    "transfer_ownership", "manage_permissions", "manage_collaborators",
    "financial_operation", "delete_account",
})


# ── Core permission check ───────────────────────────────────────────────────

def _load_granted_permissions(db: Session, user_id: str) -> Dict[str, Set[str]]:
    """Load all active (non-revoked) permissions for a user, indexed by resource_type+resource_id.

    Returns: {resource_type: {resource_id, ...}, ...}
    """
    perms: Dict[str, Set[str]] = {}
    rows = db.query(Permission).filter(
        Permission.grantee_user_id == user_id,
        Permission.revoked_at.is_(None),
    ).all()
    for p in rows:
        perms.setdefault(p.resource_type, set()).add(p.resource_id)
    return perms


def check_resource_permission(
    db: Session,
    user_id: str,
    resource_type: str,
    resource_id: str,
    *,
    allowed_roles: Set[str] | None = None,
) -> bool:
    """Check whether *user_id* has at least one of *allowed_roles* for the given resource.

    If *allowed_roles* is None, defaults to checking for any role that can view
    the resource (owner, collaborator, visitor, public_viewer).

    Returns True if permitted, False otherwise.
    """
    if allowed_roles is None:
        allowed_roles = ROLE_CAN_VIEW

    # Administrator override: a non-revoked administrator grant grants the
    # documented operational override for ordinary resource checks. It does
    # NOT bypass authentication or account status — those are enforced by
    # get_current_user before this is called. Sensitive operations (wallet,
    # financial, ownership transfer and permission management) are exempt
    # from the blanket override: the caller must explicitly include the
    # "administrator" role for those.
    if user_is_admin(db, user_id):
        if resource_type not in SENSITIVE_RESOURCE_TYPES:
            return True
        # Sensitive resources still honour an admin, but only when the caller
        # explicitly grants the administrator role for the operation.
        if "administrator" in allowed_roles:
            return True

    # public_viewer means anyone can view without an explicit grant
    if "public_viewer" in allowed_roles:
        # Check if there's a revoked public_viewer permission or if the resource
        # has an unrevoked public_viewer grant
        has_public = db.query(Permission).filter(
            Permission.resource_type == resource_type,
            Permission.resource_id == resource_id,
            Permission.role == "public_viewer",
            Permission.revoked_at.is_(None),
        ).first()
        if has_public:
            return True

    # Check explicit grants for this user
    granted = _load_granted_permissions(db, user_id)
    resource_perms = granted.get(resource_type, set())

    # owner always has full access
    if "owner" in resource_perms or _user_is_owner(db, user_id, resource_type, resource_id):
        return True

    # Check if any allowed role is granted for this resource to this user
    for role in allowed_roles:
        # Look for an active grant of this role
        grant = db.query(Permission).filter(
            Permission.grantee_user_id == user_id,
            Permission.resource_type == resource_type,
            Permission.resource_id == resource_id,
            Permission.role == role,
            Permission.revoked_at.is_(None),
        ).first()
        if grant is not None:
            return True

    # Also check if the user is the resource owner via other means (e.g., account-owned items)
    if _resource_belongs_to_user(db, resource_type, resource_id, user_id):
        # If the resource belongs to the user and they have at least visitor role implicitly
        if "visitor" in allowed_roles or "owner" in allowed_roles:
            return True

    return False


def _user_is_owner(db: Session, user_id: str, resource_type: str, resource_id: str) -> bool:
    """Check if the user is the owner of a resource (bypasses permission grid for efficiency)."""
    # Special cases: if the resource is an owned item, check ownership directly
    if resource_type == "inventory":
        from .services.inventory_service import owns
        return owns(db, user_id, resource_id)
    # A player's home, avatar and wardrobe are keyed by their own user id:
    # the owner needs no explicit permission grant to enter them.
    if resource_type in ("home", "avatar", "wardrobe"):
        return resource_id == user_id
    # Add more resource-type ownership checks as needed
    return False


def _resource_belongs_to_user(db: Session, resource_type: str, resource_id: str, user_id: str) -> bool:
    """Check if a resource belongs to a user (for implicit permission)."""
    if resource_type == "inventory":
        from .services.inventory_service import owns
        return owns(db, user_id, resource_id)
    return False


# ── Convenience checks ──────────────────────────────────────────────────────

def user_is_owner(db: Session, user_id: str, resource_type: str, resource_id: str) -> bool:
    """True when user owns or has owner-level permission for the resource."""
    return check_resource_permission(db, user_id, resource_type, resource_id, allowed_roles={"owner"})


def user_is_collaborator(db: Session, user_id: str, resource_type: str, resource_id: str) -> bool:
    """True when user is a collaborator on the resource."""
    return check_resource_permission(db, user_id, resource_type, resource_id, allowed_roles={"collaborator", "owner"})


def user_is_visitor(db: Session, user_id: str, resource_type: str, resource_id: str) -> bool:
    """True when user has visitor or higher permission for the resource."""
    return check_resource_permission(db, user_id, resource_type, resource_id, allowed_roles={"visitor", "collaborator", "owner"})


def user_is_admin(db: Session, user_id: str) -> bool:
    """True when user has administrator role (system-wide)."""
    # Administrator has resource-independent operational privileges
    grant = db.query(Permission).filter(
        Permission.grantee_user_id == user_id,
        Permission.role == "administrator",
        Permission.revoked_at.is_(None),
    ).first()
    return grant is not None


# ── Subsystem-specific permission helpers ────────────────────────────────────

def user_can_access_inventory(db: Session, user_id: str, item_id: str) -> bool:
    """Check if user can access a specific inventory item."""
    from .services.inventory_service import owns
    if owns(db, user_id, item_id):
        return True
    return check_resource_permission(db, user_id, "inventory", item_id, allowed_roles={"visitor", "collaborator", "owner"})


def user_can_modify_wardrobe(db: Session, user_id: str, item_id: str) -> bool:
    """Check if user can modify a wardrobe item."""
    return check_resource_permission(db, user_id, "wardrobe", item_id, allowed_roles={"collaborator", "owner"})


def user_can_access_home(db: Session, user_id: str, home_id: str) -> bool:
    """Check if user can access a specific home/interior."""
    return check_resource_permission(db, user_id, "home", home_id, allowed_roles={"visitor", "collaborator", "owner", "public_viewer"})


def user_can_modify_home(db: Session, user_id: str, home_id: str) -> bool:
    """Check if user can modify a home/interior."""
    return check_resource_permission(db, user_id, "home", home_id, allowed_roles={"collaborator", "owner"})


def user_can_view_marketplace_listing(db: Session, user_id: str, listing_id: str) -> bool:
    """Check if user can view a marketplace listing."""
    return check_resource_permission(db, user_id, "marketplace_listing", listing_id, allowed_roles={"public_viewer", "visitor", "collaborator", "owner"})


def user_can_purchase_marketplace(listing_id: str, buyer_id: str) -> bool:
    """Check if buyer can purchase a marketplace listing (public viewer + wallet check)."""
    from ..app import database as db_mod
    db = db_mod.get_db_session()
    try:
        result = check_resource_permission(db, buyer_id, "marketplace_listing", listing_id, allowed_roles={"public_viewer"})
        return result
    finally:
        db_mod.close_db_session()


def user_can_wallet_operation(db: Session, user_id: str, operation: str) -> bool:
    """Check if user can perform a wallet operation."""
    return check_resource_permission(db, user_id, "wallet", operation, allowed_roles={"owner", "administrator"})


def user_can_interact_npc(db: Session, user_id: str, npc_id: str, interaction_type: str) -> bool:
    """Check if user can interact with an NPC."""
    return check_resource_permission(db, user_id, "npc", npc_id, allowed_roles={"visitor", "collaborator", "owner"})


def user_can_social_action(db: Session, user_id: str, target_user_id: str, action: str) -> bool:
    """Check if user can perform a social action on another user."""
    # Social actions include friend requests, gifting, trading, etc.
    # Check for friendship, blocking, muting first
    from .models.accounts import Friendship, UserBlock, UserMute
    
    # If blocked, no social actions allowed
    block = db.query(UserBlock).filter(
        (UserBlock.blocker_id == user_id) & (UserBlock.blocked_id == target_user_id)
    ).first() or db.query(UserBlock).filter(
        (UserBlock.blocker_id == target_user_id) & (UserBlock.blocked_id == user_id)
    ).first()
    if block is not None:
        return False
    
    # If muted for chat scope, restrict chat actions
    mute = db.query(UserMute).filter(
        (UserMute.muter_id == user_id) & (UserMute.muted_id == target_user_id) & (UserMute.scope == "chat")
    ).first()
    if mute is not None and action in ("chat", "message"):
        return False
    
    # Friend request specific checks
    if action == "friend_request":
        # Can't send request if already friends
        existing = db.query(Friendship).filter(
            ((Friendship.user_a_id == user_id) & (Friendship.user_b_id == target_user_id)) |
            ((Friendship.user_a_id == target_user_id) & (Friendship.user_b_id == user_id))
        ).first()
        if existing is not None:
            return False
    
    return True


def user_can_execute_luna_tool(db: Session, user_id: str, tool_name: str) -> bool:
    """Check if user can execute a Luna tool."""
    return check_resource_permission(db, user_id, "luna_tool", tool_name, allowed_roles={"owner", "collaborator"})


# ── Session management helpers ──────────────────────────────────────────────

def user_has_active_session(db: Session, user_id: str, session_id: str) -> bool:
    """Check if a specific session ID is still active for the user.

    The persistent ``UserSession`` table is the single authoritative source.
    """
    from .session_manager import session_is_valid

    return session_is_valid(db, session_id, user_id)


def revoke_user_session(db: Session, user_id: str, session_id: str) -> None:
    """Revoke a specific user session (delegate to authoritative session store)."""
    from .session_manager import revoke_session

    revoke_session(db, user_id, session_id)


# ── Audit logging ───────────────────────────────────────────────────────────

class AuditEvent:
    """Represents a security-relevant event that should be logged."""

    EVENT_TYPES = {
        "ownership_transfer": "ownership_transfer",
        "wallet_operation": "wallet_operation",
        "permission_change": "permission_change",
        "admin_action": "admin_action",
        "login": "login",
        "logout": "logout",
        "token_refresh": "token_refresh",
        "session_revocation": "session_revocation",
        "suspicious_activity": "suspicious_activity",
        "file_upload": "file_upload",
        "asset_distribution": "asset_distribution",
        "cross_service_reconciliation": "cross_service_reconciliation",
        "job_execution": "job_execution",
        "migration": "migration",
        "rollback": "rollback",
        "account_recovery_requested": "account_recovery_requested",
        "account_recovery_completed": "account_recovery_completed",
        "account_password_changed": "account_password_changed",
    }

    # Events that must be durably persisted (security + financial + recovery).
    PERSISTED_EVENTS = frozenset({
        "login", "logout", "token_refresh", "session_revocation",
        "ownership_transfer", "wallet_operation", "permission_change",
        "admin_action", "suspicious_activity", "cross_service_reconciliation",
        "migration", "rollback", "account_recovery_requested", "account_recovery_completed",
        "account_password_changed",
    })
    # Keys never written to the audit store.
    SENSITIVE_KEYS = frozenset({
        "password", "password_hash", "token", "access_token", "refresh_token",
        "secret", "api_key", "authorization", "cookie",
    })

    def __init__(
        self,
        event_type: str,
        user_id: str,
        resource_type: str | None = None,
        resource_id: str | None = None,
        details: dict[str, Any] | None = None,
        outcome: str = "success",
        ip_address: str | None = None,
        user_agent: str | None = None,
        correlation_id: str | None = None,
    ):
        if event_type not in self.EVENT_TYPES.values():
            raise ValueError(f"Unknown event type: {event_type}")
        self.event_type = event_type
        self.user_id = user_id
        self.resource_type = resource_type
        self.resource_id = resource_id
        self.details = self._sanitize(details or {})
        self.outcome = outcome
        self.ip_address = ip_address
        self.user_agent = user_agent
        self.correlation_id = correlation_id or uuid.uuid4().hex
        self.timestamp = datetime.now(timezone.utc)

    @classmethod
    def _sanitize(cls, details: dict[str, Any]) -> dict[str, Any]:
        """Strip sensitive values before any persistence or logging."""
        clean: dict[str, Any] = {}
        for key, value in details.items():
            if str(key).lower() in cls.SENSITIVE_KEYS:
                clean[key] = "[REDACTED]"
            else:
                clean[key] = value
        return clean

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_type": self.event_type,
            "user_id": self.user_id,
            "resource_type": self.resource_type,
            "resource_id": self.resource_id,
            "details": self.details,
            "outcome": self.outcome,
            "timestamp": self.timestamp.isoformat(),
            "ip_address": self.ip_address,
            "user_agent": self.user_agent,
            "correlation_id": self.correlation_id,
        }


def log_audit_event(event: AuditEvent, *, db: Session | None = None) -> None:
    """Record a security-relevant event to the audit log.

    Critical security/financial/recovery events are persisted to the
    append-only ``audit_log`` table (no update/delete path exists). Other
    events are emitted to structured logs.

    Pass ``db`` when the caller already has an open transaction: on SQLite a
    single writer holds the database lock, so a second connection would wait
    (up to the busy timeout) on the caller's own lock. Joining the caller's
    transaction keeps the audit row atomic with the operation it describes.
    Without ``db`` the event is persisted on its own session so a caller's
    transaction cannot roll it back. Failures are logged but never surface to
    break an otherwise successful operation.
    """
    from ..app import metrics

    log_level = logging.INFO if event.outcome == "success" else logging.WARNING
    logger.log(
        log_level,
        "Audit: %s user=%s resource=%s/%s outcome=%s correlation=%s details=%s",
        event.event_type,
        event.user_id,
        event.resource_type or "N/A",
        event.resource_id or "N/A",
        event.outcome,
        event.correlation_id,
        event.details,
    )
    metrics.record_audit_event(event.event_type, event.outcome)

    if event.event_type in AuditEvent.PERSISTED_EVENTS:
        _persist_audit_event(event, db=db)


def _audit_row(event: AuditEvent) -> Any:
    from ..app import database

    return database.AuditLog(
        event_type=event.event_type,
        user_id=event.user_id,
        resource_type=event.resource_type,
        resource_id=event.resource_id,
        details=event.details,
        outcome=event.outcome,
        ip_address=event.ip_address,
        user_agent=event.user_agent,
        correlation_id=event.correlation_id,
    )


def _persist_audit_event(event: AuditEvent, *, db: Session | None = None) -> bool:
    """Persist an audit event to the durable append-only store."""
    try:
        from ..app import database

        if db is not None:
            # Join the caller's transaction (see log_audit_event docstring).
            db.add(_audit_row(event))
            db.flush()
            return True
        own = database.get_db_session()
        try:
            own.add(_audit_row(event))
            own.commit()
            return True
        finally:
            own.close()
    except Exception:
        logger.warning("Failed to persist audit event %s", event.event_type, exc_info=True)
        return False


# Export the now-needed datetime

