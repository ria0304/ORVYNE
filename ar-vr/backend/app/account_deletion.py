"""Complete account erasure for ORVYNE.

One authenticated user can permanently delete their ORVYNE account. The
deletion removes their avatar photographs and derived 3D assets first, then
every row in the coordination database that either belongs to them or points
at them as the owner/participant. Rows belonging to other users in shared
tables (for example a friendship with the deleted user) are removed only when
they reference the deleted user; the other user's own records stay intact.

This operates on the single coordination database; each downstream project
keeps its own database and is not modified here.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Iterable, Set

from sqlalchemy import or_, select

from .avatar import store as avatar_store
from ..app import database

# Never include credentials or downstream bearer tokens in a data export.
EXPORT_EXCLUDED_COLUMNS: Set[str] = {"password_hash", "token"}

# Column names that identify a user in coordination tables. Tables that use
# `id` as the primary key (accounts, users) are handled explicitly.
USER_REFERENCE_COLUMNS: Set[str] = {
    "user_id",
    "owner_id",
    "creator_id",
    "seller_id",
    "buyer_id",
    "sender_id",
    "receiver_id",
    "borrower_id",
    "reviewer_id",
    "inspector_id",
    "reporter_id",
    "target_user_id",
    "blocker_id",
    "blocked_id",
    "muter_id",
    "muted_id",
    "user_a_id",
    "user_b_id",
    "host_user_id",
    "visitor_user_id",
    "invitee_user_id",
    "guest_user_id",
    "owner_user_id",
    "driver_user_id",
    "giver_id",
}

# Tables keyed directly by the account/user id in their `id` column.
PRIMARY_KEY_TABLES = ("accounts", "users")


def _reference_columns(table: Any) -> Iterable[str]:
    return [column.name for column in table.columns if column.name in USER_REFERENCE_COLUMNS]


def delete_account(db: Any, user_id: str) -> Dict[str, Any]:
    """Permanently delete ``user_id`` and all personal rows keyed to them.

    Avatar photographs/GLBs are removed from disk and storage first; if that
    fails the whole operation is aborted so the account is never left in a
    half-deleted state. Returns a small non-sensitive summary.
    """
    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("user_id is required")

    avatar_result = avatar_store.delete_all_for_user(db, user_id)

    removed = 0
    tables_cleared = 0
    try:
        for table in database.Base.metadata.sorted_tables:
            if table.name in PRIMARY_KEY_TABLES:
                condition = table.c.id == user_id
            else:
                columns = _reference_columns(table)
                if not columns:
                    continue
                condition = or_(*[table.c[name] == user_id for name in columns])
            result = db.execute(table.delete().where(condition))
            deleted = int(result.rowcount or 0)
            if deleted:
                removed += deleted
                tables_cleared += 1
        db.commit()
    except Exception:
        db.rollback()
        raise

    return {
        "deleted": True,
        "assets_removed": int(avatar_result.get("assets_removed", 0)),
        "rows_removed": removed,
        "tables_cleared": tables_cleared,
    }


def export_account(db: Any, user_id: str) -> Dict[str, Any]:
    """Return a portable JSON snapshot of everything the gateway stores for a user.

    Credentials (password hashes, downstream tokens) are stripped. Rows in
    shared tables that merely reference the user are included so the player
    can see their social and economic footprints.
    """
    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("user_id is required")

    tables: Dict[str, Any] = {}
    for table in database.Base.metadata.sorted_tables:
        if table.name in PRIMARY_KEY_TABLES:
            condition = table.c.id == user_id
        else:
            columns = _reference_columns(table)
            if not columns:
                continue
            condition = or_(*[table.c[name] == user_id for name in columns])
        rows = db.execute(select(table).where(condition)).mappings().all()
        if not rows:
            continue
        tables[table.name] = [
            {key: value for key, value in dict(row).items() if key not in EXPORT_EXCLUDED_COLUMNS}
            for row in rows
        ]
    return {
        "user_id": user_id,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "format": "orvyne-account-export-v1",
        "tables": tables,
    }
