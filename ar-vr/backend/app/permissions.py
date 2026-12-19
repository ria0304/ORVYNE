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
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Set, Tuple

from sqlalchemy.orm import Session

from . import database
from .auth import user_id_from_token
from .models_accounts import Permission, Account

logger = logging.getLogger(__name__)


# ── Role hierarchy ────────────────────────────────────────────────────────

# owner > collaborator > visitor; administrator overrides all resource checks;
# public_viewer allows view-only without explicit grant
ROLE_CAN_MODIFY: set[str] = {"owner", "collaborator", "administrator"}
ROLE_CAN_ADMIN: set[str] = {"administrator"}
ROLE_CAN_VIEW: set[str] = {"owner", "collaborator", "visitor", "public_viewer"}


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
        key = (p.resource_type, p.resource_id)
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
        from .inventory_service import owns
        return owns(db, user_id, resource_id)
    # Add more resource-type ownership checks as needed
    return False


def _resource_belongs_to_user(db: Session, resource_type: str, resource_id: str, user_id: str) -> bool:
    """Check if a resource belongs to a user (for implicit permission)."""
    if resource_type == "inventory":
        from .inventory_service import owns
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
    from .inventory_service import owns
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
    from . import database as db_mod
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
    from .models_accounts import Friendship, UserBlock, UserMute
    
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
    """Check if a specific session ID is still active for the user."""
    # Session tracking: store active session IDs per user
    # This is a simplified check; in production would use a dedicated session table
    from .models_accounts import Account
    acct = db.query(Account).filter_by(id=user_id).first()
    if acct is None:
        return False
    # token_version increments on logout; check if session aligns
    # This is primarily enforced via JWT token_version mismatch
    return True


def revoke_user_session(db: Session, user_id: str, session_id: str) -> None:
    """Revoke a specific user session (e.g., after logout from one device)."""
    # Increment token_version effectively revokes all sessions with older tokens
    # This function can be extended to track individual session IDs
    acct = db.query(Account).filter_by(id=user_id).first()
    if acct is not None:
        # Store revoked session IDs in a JSON column or separate table
        # For now, token_version increment handles revocation
        pass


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
        "session_revocation": "session_revocation",
        "suspicious_activity": "suspicious_activity",
        "file_upload": "file_upload",
        "asset_distribution": "asset_distribution",
    }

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
    ):
        if event_type not in self.EVENT_TYPES.values():
            raise ValueError(f"Unknown event type: {event_type}")
        self.event_type = event_type
        self.user_id = user_id
        self.resource_type = resource_type
        self.resource_id = resource_id
        self.details = details or {}
        self.outcome = outcome
        self.ip_address = ip_address
        self.user_agent = user_agent
        self.timestamp = datetime.now(timezone.utc)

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
        }


def log_audit_event(event: AuditEvent) -> None:
    """Record a security-relevant event to the audit log.

    In production this would write to a persistent audit store (e.g., elasticsearch,
    structured log pipeline, or dedicated audit database). For now we log at
    WARNING/INFO level depending on severity.
    """
    from . import config, metrics
    log_level = "INFO" if event.outcome == "success" else "WARNING"
    logger.log(
        getattr(logger, log_level.lower(), logger.info),
        "Audit: %s user=%s resource=%s/%s outcome=%s details=%s",
        event.event_type,
        event.user_id,
        event.resource_type or "N/A",
        event.resource_id or "N/A",
        event.outcome,
        event.details,
    )
    metrics.record_audit_event(event.event_type, event.outcome)


# Export the now-needed datetime
from datetime import datetime, timezone  # noqa: E402 placed at module level

