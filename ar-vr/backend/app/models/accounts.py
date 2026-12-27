"""Account/social-graph persistence models (split from database.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)

from ..db_base import Base, Column

# ── Single sign-on: ORVYNE accounts and downstream links ──────────────────────

class Account(Base):
    """The one ORVYNE login. `id` is the JWT `sub` used everywhere in the gateway.

    Only a salted password hash is stored. Downstream projects keep their own
    user databases; see DownstreamLink for how an account maps onto them.
    """

    __tablename__ = "accounts"

    id = Column(String(64), primary_key=True)  # uuid4 hex
    email = Column(String(255), nullable=False, unique=True, index=True)
    full_name = Column(String(255), nullable=False, default="")
    username = Column(String(64), nullable=False, unique=True, index=True, default="")
    password_hash = Column(String(512), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_login_at = Column(DateTime(timezone=True), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    token_version = Column(Integer, nullable=False, default=0, server_default=text("0"))
    # Session tracking for multi-device management
    # Each session gets a unique session_id; revoking a session_id invalidates
    # that specific device/session without affecting others
    session_ids = Column(JSON, nullable=True, default=dict)
    # Per-account sign-in protection against distributed guessing (IP limits
    # alone do not stop an attacker spread across many addresses).
    failed_login_attempts = Column(Integer, nullable=False, default=0, server_default=text("0"))
    last_failed_login_at = Column(DateTime(timezone=True), nullable=True)
    locked_until = Column(DateTime(timezone=True), nullable=True)


class PasswordResetToken(Base):
    """A single-use, expiring account-recovery token (only its hash is stored)."""

    __tablename__ = "password_reset_tokens"

    id = Column(Integer, primary_key=True, index=True)
    account_id = Column(String(64), nullable=False, index=True)
    token_hash = Column(String(64), nullable=False, unique=True, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class DownstreamLink(Base):
    """Maps an ORVYNE account to its account inside one downstream project.

    wya    -> `token` holds the user's WYA JWT (obtained at ORVYNE sign-in).
    tryon  -> `external_user_id` holds the TryOn guest user id (sent as X-User-Id).
    """

    __tablename__ = "downstream_links"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    service = Column(String(32), nullable=False)
    external_user_id = Column(String(255), nullable=True)
    token = Column(Text, nullable=True)
    token_expires_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (Index("ux_downstream_user_service", "user_id", "service", unique=True),)


class UserProfile(Base):
    __tablename__ = "user_profiles"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, unique=True, index=True)
    display_name = Column(String(80), nullable=False, default="")
    bio = Column(Text, nullable=False, default="")
    status = Column(String(160), nullable=False, default="")
    profile_photo_url = Column(Text, nullable=True)
    is_online_visible = Column(Boolean, nullable=False, default=True)
    allow_friend_requests = Column(Boolean, nullable=False, default=True)
    allow_invites = Column(Boolean, nullable=False, default=True)
    show_in_discovery = Column(Boolean, nullable=False, default=True)
    home_visit_policy = Column(String(32), nullable=False, default="friends")  # private|friends|invite|public
    interests = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class WardrobePermission(Base):
    __tablename__ = "wardrobe_permissions"

    id = Column(Integer, primary_key=True, index=True)
    owner_user_id = Column(String(64), nullable=False, index=True)
    guest_user_id = Column(String(64), nullable=False, index=True)
    can_read = Column(Boolean, nullable=False, default=True)
    can_modify = Column(Boolean, nullable=False, default=False)
    granted_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ux_wardrobe_permission_pair", "owner_user_id", "guest_user_id", unique=True),
        Index("ix_wardrobe_permission_guest", "guest_user_id"),
    )


class FriendRequest(Base):
    __tablename__ = "friend_requests"

    id = Column(Integer, primary_key=True, index=True)
    sender_id = Column(String(64), nullable=False, index=True)
    receiver_id = Column(String(64), nullable=False, index=True)
    status = Column(String(32), nullable=False, default="pending")  # pending|accepted|declined|cancelled
    message = Column(String(240), nullable=False, default="")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_friend_request_pair", "sender_id", "receiver_id", unique=True),
        Index("ix_friend_request_receiver_status", "receiver_id", "status"),
        Index("ix_friend_request_sender_status", "sender_id", "status"),
    )


class Friendship(Base):
    __tablename__ = "friendships"

    id = Column(Integer, primary_key=True, index=True)
    user_a_id = Column(String(64), nullable=False, index=True)
    user_b_id = Column(String(64), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_friendship_pair", "user_a_id", "user_b_id", unique=True),
    )


def set_friends(db: Any, a: str, b: str) -> None:
    ua, ub = (a, b) if a < b else (b, a)
    db.merge(Friendship(user_a_id=ua, user_b_id=ub))


class UserBlock(Base):
    __tablename__ = "user_blocks"

    id = Column(Integer, primary_key=True, index=True)
    blocker_id = Column(String(64), nullable=False, index=True)
    blocked_id = Column(String(64), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ux_user_block_pair", "blocker_id", "blocked_id", unique=True),
    )


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    kind = Column(String(64), nullable=False)
    title = Column(String(160), nullable=False)
    body = Column(Text, nullable=False, default="")
    payload = Column(JSON, nullable=False, default=dict)
    read_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_notification_user_read", "user_id", "read_at"),
    )

class UserMute(Base):
    __tablename__ = "user_mutes"

    id = Column(Integer, primary_key=True, index=True)
    muter_id = Column(String(64), nullable=False, index=True)
    muted_id = Column(String(64), nullable=False, index=True)
    scope = Column(String(32), nullable=False, default="all")  # all|chat
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ux_user_mute_pair", "muter_id", "muted_id", "scope", unique=True),)


class UserReport(Base):
    __tablename__ = "user_reports"

    id = Column(Integer, primary_key=True, index=True)
    report_id = Column(String(64), nullable=False, unique=True, index=True)
    reporter_id = Column(String(64), nullable=False, index=True)
    target_user_id = Column(String(64), nullable=False, index=True)
    category = Column(String(64), nullable=False, default="other")
    reason = Column(Text, nullable=False, default="")
    context = Column(JSON, nullable=False, default=dict)
    status = Column(String(32), nullable=False, default="open")  # open|reviewing|resolved|dismissed
    resolution_note = Column(Text, nullable=False, default="")
    resolved_by = Column(String(64), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_user_report_status_created", "status", "created_at"),
        Index("ix_user_report_target_status", "target_user_id", "status"),
    )


class Permission(Base):
    """Resource-level permission assignment.

    Grants a role (owner|collaborator|visitor|public_viewer|administrator)
    to a user (grantee) over a resource identified by resource_type + resource_id.
    The grantee is always the account.id holder; granular per-resource checks are
    performed by evaluating the role + resource scope.

    Roles:
      owner          - Full control, can transfer/administrate
      collaborator   - Can read and modify within scope
      visitor        - Read-only access
      public_viewer  - Anyone can view (no explicit grant needed)
      administrator  - System-wide operational privileges
    """

    __tablename__ = "permissions"

    id = Column(Integer, primary_key=True, index=True)
    resource_type = Column(String(32), nullable=False, index=True)  # e.g. "inventory", "wardrobe", "home", "marketplace", "wallet", "npc", "social", "multisession", "luna_tool"
    resource_id = Column(String(120), nullable=False, index=True)  # the specific resource identifier
    grantee_user_id = Column(String(64), nullable=False, index=True)  # the account that holds this permission
    role = Column(String(32), nullable=False, default="visitor")  # owner|collaborator|visitor|public_viewer|administrator
    granted_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ux_permission_resource_grantee", "resource_type", "resource_id", "grantee_user_id", unique=True),
        Index("ix_permission_grantee", "grantee_user_id"),
        Index("ix_permission_resource", "resource_type", "resource_id"),
    )


class MigrationHistory(Base):
    __tablename__ = "migration_history"
    __table_args__ = {"extend_existing": True}

    id = Column(Integer, primary_key=True, index=True)
    version_num = Column(String(128), index=True, nullable=False)
    migration_name = Column(String(128), nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    duration_seconds = Column(Integer, nullable=True)
    status = Column(String(16), nullable=False)  # "success" | "failed" | "rolled_back"
    error_message = Column(Text, nullable=True)
    backup_created = Column(Boolean, default=False, nullable=False)
    backup_path = Column(String(512), nullable=True)


class GiftTransfer(Base):
    __tablename__ = "gift_transfers"

    id = Column(Integer, primary_key=True, index=True)
    gift_id = Column(String(64), nullable=False, unique=True, index=True)
    sender_id = Column(String(64), nullable=False, index=True)
    receiver_id = Column(String(64), nullable=False, index=True)
    kind = Column(String(32), nullable=False)  # credits|item
    amount = Column(Integer, nullable=False, default=0)
    product_id = Column(String(120), nullable=True)
    note = Column(String(240), nullable=False, default="")
    status = Column(String(32), nullable=False, default="completed")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class TradeOffer(Base):
    __tablename__ = "trade_offers"

    id = Column(Integer, primary_key=True, index=True)
    trade_id = Column(String(64), nullable=False, unique=True, index=True)
    sender_id = Column(String(64), nullable=False, index=True)
    receiver_id = Column(String(64), nullable=False, index=True)
    offer_credits = Column(Integer, nullable=False, default=0)
    offer_items = Column(JSON, nullable=False, default=list)
    request_credits = Column(Integer, nullable=False, default=0)
    request_items = Column(JSON, nullable=False, default=list)
    note = Column(String(240), nullable=False, default="")
    status = Column(String(32), nullable=False, default="pending")  # pending|accepted|declined|cancelled|expired
    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_trade_receiver_status", "receiver_id", "status"),
        Index("ix_trade_sender_status", "sender_id", "status"),
    )


class HomeVisitInvite(Base):
    __tablename__ = "home_visit_invites"

    id = Column(Integer, primary_key=True, index=True)
    invite_id = Column(String(64), nullable=False, unique=True, index=True)
    host_user_id = Column(String(64), nullable=False, index=True)
    invitee_user_id = Column(String(64), nullable=False, index=True)
    status = Column(String(32), nullable=False, default="pending")  # pending|accepted|declined|cancelled|expired|revoked
    role = Column(String(32), nullable=False, default="visitor")  # visitor|collaborator
    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_home_visit_invite_invitee_status", "invitee_user_id", "status"),
        Index("ix_home_visit_invite_host_status", "host_user_id", "status"),
    )


class HomeVisitSession(Base):
    __tablename__ = "home_visit_sessions"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(64), nullable=False, unique=True, index=True)
    invite_id = Column(String(64), nullable=True, index=True)
    host_user_id = Column(String(64), nullable=False, index=True)
    visitor_user_id = Column(String(64), nullable=False, index=True)
    status = Column(String(32), nullable=False, default="active")  # active|ended|revoked|expired
    role = Column(String(32), nullable=False, default="visitor")  # visitor|collaborator
    expires_at = Column(DateTime(timezone=True), nullable=True)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_home_visit_session_host_status", "host_user_id", "status"),
        Index("ix_home_visit_session_visitor_status", "visitor_user_id", "status"),
    )


class HomeAccessGrant(Base):
    """Standing permission for one player to enter (or help build) another's home.

    Invites create short-lived visit sessions; a grant is durable until the host
    or guest revokes it and lets collaborators return without a new invite.
    """

    __tablename__ = "home_access_grants"

    id = Column(Integer, primary_key=True, index=True)
    grant_id = Column(String(64), nullable=False, unique=True, index=True)
    host_user_id = Column(String(64), nullable=False, index=True)
    guest_user_id = Column(String(64), nullable=False, index=True)
    role = Column(String(16), nullable=False, default="visitor")  # visitor|collaborator|moderator
    status = Column(String(16), nullable=False, default="active")  # active|revoked
    note = Column(String(240), nullable=False, default="")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("host_user_id", "guest_user_id", name="ux_home_access_host_guest"),
        Index("ix_home_access_guest_status", "guest_user_id", "status"),
    )


class UserSession(Base):
    """Persistent authentication session (one row per device/login session).

    Supports individual and global revocation, refresh-token rotation with
    reuse detection, last-activity tracking, and safe multi-device management.
    Never trust user-supplied session identity; the DB row is authoritative.
    """

    __tablename__ = "user_sessions"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(128), nullable=False, unique=True, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    # Access token identity (jti) bound to this session.
    access_jti = Column(String(128), nullable=True, index=True)
    # Hash of the current refresh token. The raw token is never stored.
    refresh_token_hash = Column(String(128), nullable=True, index=True)
    # Previous token hash — reused tokens indicate theft and revoke the session.
    previous_refresh_token_hash = Column(String(128), nullable=True)
    # Token version at issuance; must match the account's token_version.
    token_version = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    last_activity_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    # active|revoked|expired
    status = Column(String(16), nullable=False, default="active", index=True)
    device_info = Column(JSON, nullable=True)

    __table_args__ = (
        Index("ix_user_session_user_status", "user_id", "status"),
    )


class AuditLog(Base):
    """Append-only persistent audit record for security/financial events.

    Records are protected against unauthorized modification: the gateway only
    ever INSERTs rows; there is no update/delete path in application code.
    Sensitive credentials and tokens are never stored (details are sanitized).
    """

    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True, index=True)
    event_type = Column(String(64), nullable=False, index=True)
    user_id = Column(String(64), nullable=True, index=True)
    resource_type = Column(String(64), nullable=True)
    resource_id = Column(String(128), nullable=True)
    details = Column(JSON, nullable=True)
    outcome = Column(String(16), nullable=False, default="success")
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(300), nullable=True)
    correlation_id = Column(String(64), nullable=True, index=True)
    timestamp = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_audit_event_type_outcome", "event_type", "outcome"),
        Index("ix_audit_user_timestamp", "user_id", "timestamp"),
    )
