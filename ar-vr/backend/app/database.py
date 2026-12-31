"""ar-vr Integration Layer — Shared database setup (hub).

SQLite for development; PostgreSQL configurable via DATABASE_URL env var.
Each project (BATISSE, WYA, TryOn, VELARIS) retains its own independent
database. This module creates coordination tables for the integration layer
only — user profiles, room assignments, saved outfits, and saved designs.

All personal data (room geometries, wardrobe images, GLB models) remains
in each project's own database. This module only stores coordination metadata.

Implementation is split by domain: engine/Base live in `db_base`, ORM models
live in `models_*.py` modules (re-exported here so `database.<Model>` keeps
working everywhere), and schema migrations/backfills stay below.

Versioned migration support:
  - `alembic_version` table tracks applied migration heads
  - `migration_history` table records every migration run (success/failure)
  - Backup verification before schema changes
  - Rollback procedures with data integrity checks
  - Schema compatibility validation
"""
from __future__ import annotations

import gzip
import json
import os
import threading
import time
import uuid
from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import JSON, Column, DateTime, Integer, String, Table, func, inspect, select, text  # type: ignore[assignment]
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from .db_base import Base, BaseModelMixin, SessionLocal, engine, logger  # noqa: F401
from .models.accounts import MigrationHistory

# ─── Sync job tracking ──────────────────────────────────────────────
# Tracks failed synchronization attempts across services (WYA, BATISSE, TryOn, VELARIS).
# Enables automatic reconciliation rather than relying on manual browsing.
SYNC_JOBS_TABLE = Table(
    "sync_jobs",
    Base.metadata,
    Column("id", Integer, primary_key=True, index=True),
    Column("user_id", String(120), index=True, nullable=False),
    Column("service", String(32), index=True, nullable=False),  # "wya" | "velaris" | "tryon" | "batisse"
    Column("job_type", String(32), nullable=False),  # "wardrobe_sync" | "purchase_mirror" | "equip_state" | "other"
    Column("status", String(16), default="failed", nullable=False),  # "pending" | "failed" | "succeeded"
    Column("details", JSON, nullable=True),
    Column("created_at", DateTime(timezone=True), default=func.now()),
    Column("attempted_at", DateTime(timezone=True), nullable=True),
    Column("completed_at", DateTime(timezone=True), nullable=True),
)


# ─── Versioned migration support ─────────────────────────────────────────────
# Tracks applied Alembic migrations and provides rollback/validation support.

MIGRATION_VERSION_TABLE = Table(
    "alembic_version",
    Base.metadata,
    Column("version_num", String(128), primary_key=True, index=True),
)



# ─── Distributed job delivery ──────────────────────────────────────────────
# Durable job table: every job has a unique ID, status, retry count,
# execution deadline, error info, and idempotency key.
# Restarting the gateway does not lose work because jobs are persisted.

# Unique index on idempotency_key: NULL allowed (partial index on SQLite).
# This is the authoritative, DB-level guarantee against duplicate work.
from sqlalchemy import Index as _Index

JOBS_TABLE = Table(
    "jobs",
    Base.metadata,
    Column("id", Integer, primary_key=True, index=True),
    Column("job_id", String(128), unique=True, index=True, nullable=False),  # caller-generated UUID
    Column("status", String(16), default="pending", nullable=False),  # pending|running|succeeded|failed|dead_letter|cancelled
    Column("retry_count", Integer, default=0, nullable=False),
    Column("max_retries", Integer, default=3, nullable=False),
    Column("execution_deadline", DateTime(timezone=True), nullable=True),
    Column("error_info", JSON, nullable=True),
    Column("idempotency_key", String(128), nullable=True, index=True),  # for deduplication
    Column("completed_at", DateTime(timezone=True), nullable=True),
    Column("result_data", JSON, nullable=True),
    Column("created_at", DateTime(timezone=True), default=func.now(), nullable=False),
    Column("updated_at", DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False),
    # Durable worker execution fields
    Column("job_type", String(64), nullable=True, index=True),  # handler dispatch key
    Column("payload", JSON, nullable=True),  # handler arguments
    Column("worker_id", String(128), nullable=True, index=True),  # claiming worker identity
    Column("lease_expires_at", DateTime(timezone=True), nullable=True),  # worker lease
    Column("next_retry_at", DateTime(timezone=True), nullable=True),  # exponential backoff schedule
    Column("claim_generation", Integer, nullable=False, default=0, server_default=text("0")),  # stale-worker guard
    _Index(
        "ux_jobs_idempotency_key",
        "idempotency_key",
        unique=True,
        sqlite_where=text("idempotency_key IS NOT NULL"),
    ),
)


def get_migration_version(db: Session) -> Optional[str]:
    """Get the current Alembic migration version from the version table."""
    row = db.query(MIGRATION_VERSION_TABLE).order_by(MIGRATION_VERSION_TABLE.c.version_num.desc()).first()
    if row:
        return row.version_num
    return None


def submit_job(
    db: Session,
    *,
    job_id: str,
    idempotency_key: str | None = None,
    max_retries: int = 3,
    execution_deadline_days: int | None = None,
) -> dict[str, Any]:
    """Submit a new job for durable background processing.

    The job starts in "pending" status. The caller can then:
    1. Mark it as "running" when work begins
    2. Update status to "succeeded" or "failed" when done
    3. On restart, pending jobs are automatically picked up

    Returns the job record dict.
    """
    deadline = None
    if execution_deadline_days is not None:
        from datetime import timedelta
        deadline = datetime.now(timezone.utc) + timedelta(days=execution_deadline_days)

    job = JOBS_TABLE.insert().values(
        job_id=job_id,
        status="pending",
        retry_count=0,
        max_retries=max_retries,
        execution_deadline=deadline,
        idempotency_key=idempotency_key,
        created_at=datetime.now(timezone.utc),
    ).returning(
        JOBS_TABLE.c.id,
        JOBS_TABLE.c.job_id,
        JOBS_TABLE.c.status,
        JOBS_TABLE.c.retry_count,
        JOBS_TABLE.c.created_at,
    )

    row = db.execute(job).mappings().first()
    db.commit()
    return dict(row) if row else {}


def get_pending_jobs(
    db: Session,
    *,
    max_age_hours: int | None = None,
    status: str | None = "pending",
) -> list[dict[str, Any]]:
    """Get pending jobs, optionally filtered by age.

    Jobs older than max_age_hours (without being picked up) are returned
    first so they can be re-queued or their deadlines checked.
    """
    stmt = select(JOBS_TABLE).filter_by(status=status)
    if max_age_hours is not None:
        from datetime import timedelta
        cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
        stmt = stmt.filter(JOBS_TABLE.c.execution_deadline < cutoff)
    stmt = stmt.order_by(JOBS_TABLE.c.created_at.asc())
    rows = db.execute(stmt).mappings().all()
    return [dict(row) for row in rows]


def update_job_status(
    db: Session,
    *,
    job_id: str,
    status: str,
    error_info: dict[str, Any] | None = None,
    result_data: dict[str, Any] | None = None,
) -> bool:
    """Update a job's status.

    Returns True if the row was updated, False if job not found.
    """
    now = datetime.now(timezone.utc)
    update_vals: dict[str, Any] = {
        "status": status,
        "updated_at": now,
    }
    if error_info is not None:
        update_vals["error_info"] = error_info
    if result_data is not None:
        update_vals["result_data"] = result_data
    if status in ("succeeded", "failed", "cancelled"):
        update_vals["completed_at"] = now

    result = db.execute(
        JOBS_TABLE.update()
        .where(JOBS_TABLE.c.job_id == job_id)
        .values(**update_vals)
    )
    db.commit()
    return (result.rowcount or 0) > 0  # type: ignore[attr-defined]


def get_job(
    db: Session,
    job_id: str,
) -> Optional[dict[str, Any]]:
    """Get a job by its job_id."""
    row = db.execute(
        select(JOBS_TABLE).filter_by(job_id=job_id)
    ).mappings().first()
    if row:
        return dict(row)
    return None


def mark_job_running(db: Session, job_id: str) -> bool:
    """Mark a job as running (called when worker picks it up).

    Uses a compare-and-swap pattern: only transition from "pending" to "running".
    Returns True if the job was found and successfully marked running.
    Returns False if the job is not in pending status (already running, succeeded, etc.).
    """
    now = datetime.now(timezone.utc)
    result = db.execute(
        JOBS_TABLE.update()
        .where(
            (JOBS_TABLE.c.job_id == job_id) &
            (JOBS_TABLE.c.status == "pending")
        )
        .values(status="running", updated_at=now)
    )
    db.commit()
    return (result.rowcount or 0) > 0  # type: ignore[attr-defined]


def check_job_deadlines(db: Session) -> list[dict[str, Any]]:
    """Check for jobs that have exceeded their execution deadline.

    Returns a list of job_ids that need attention (retry or failure).
    """
    now = datetime.now(timezone.utc)
    stmt = select(JOBS_TABLE).filter(
        JOBS_TABLE.c.status == "running",
        JOBS_TABLE.c.execution_deadline < now,
    )
    rows = db.execute(stmt).mappings().all()
    return [dict(row) for row in rows]


# Export job table for use by services
JOBS = JOBS_TABLE


def record_migration(
    db: Session,
    *,
    version_num: str,
    migration_name: str,
    status: str,
    error_message: str | None = None,
    backup_created: bool = False,
    backup_path: str | None = None,
    duration_seconds: int | None = None,
) -> MigrationHistory:
    """Record a migration run in the history table."""

    history = MigrationHistory(
        version_num=version_num,
        migration_name=migration_name,
        started_at=datetime.now(timezone.utc),
        completed_at=datetime.now(timezone.utc) if status != "running" else None,
        duration_seconds=duration_seconds,
        status=status,
        error_message=error_message,
        backup_created=backup_created,
        backup_path=backup_path,
    )
    db.add(history)
    db.flush()
    return history


def validate_schema_compatibility(db: Session, target_version: str) -> dict[str, Any]:
    """Validate that the database schema is compatible with the target migration version.

    Checks:
    - Required tables exist
    - Required columns exist
    - No conflicting column changes
    - Data integrity status

    Returns a dict with 'compatible' boolean and 'issues' list.
    """
    from sqlalchemy import inspect as sa_inspect

    issues: list[str] = []
    compatible = True

    inspector = sa_inspect(engine)

    # Check that all required tables exist
    required_tables = _get_migration_table_requirements(target_version)
    for table_name in required_tables:
        if not inspector.has_table(table_name):
            issues.append(f"Missing required table: {table_name}")
            compatible = False

    # Check column requirements
    if compatible:
        for table_name, column_checks in _get_migration_column_requirements(target_version).items():
            if inspector.has_table(table_name):
                existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
                for col_name, required in column_checks.items():
                    if required and col_name not in existing_cols:
                        issues.append(f"Missing required column {col_name} on table {table_name}")
                        compatible = False

    # Check data integrity: no orphaned references
    if compatible:
        integrity_issues = _check_data_integrity(inspector, target_version)
        issues.extend(integrity_issues)
        if integrity_issues:
            compatible = False

    return {
        "compatible": compatible,
        "issues": issues,
    }


def _get_migration_table_requirements(version: str) -> list[str]:
    """Get the list of required tables for a migration version.

    The base schema that every ORVYNE gateway relies on. These must exist
    for the application to function after a migration.
    """
    return [
        "accounts",
        "downstream_links",
        "sync_jobs",
        "jobs",
        "permissions",
        "migration_history",
    ]


def _get_migration_column_requirements(version: str) -> dict[str, dict[str, bool]]:
    """Get the required columns for core tables.

    Maps table -> {column: required}. Every column listed must be present
    for the schema to be considered compatible with this gateway version.
    """
    return {
        "accounts": {
            "id": True,
            "email": True,
            "password_hash": True,
            "is_active": True,
            "token_version": True,
            "username": True,
        },
        "downstream_links": {
            "user_id": True,
            "service": True,
        },
        "jobs": {
            "job_id": True,
            "status": True,
            "idempotency_key": True,
        },
        "permissions": {
            "grantee_user_id": True,
            "resource_type": True,
            "resource_id": True,
            "role": True,
        },
    }


def _check_data_integrity(inspector, target_version: str) -> list[str]:
    """Check essential data integrity for the target migration version.

    Returns a list of integrity issues found, or empty list if all good.
    Checks:
    - No duplicate account emails/usernames (would break unique indexes)
    - No orphaned downstream links (referencing unknown users)
    - Duplicate job ids (would break job delivery)
    """
    issues: list[str] = []
    try:
        with engine.connect() as conn:
            # Duplicate accounts - these break unique indexes and auth lookups.
            if inspector.has_table("accounts"):
                try:
                    row = conn.execute(text(
                        "SELECT COUNT(*) FROM (SELECT email FROM accounts "
                        "GROUP BY email HAVING COUNT(*) > 1)"
                    )).scalar()
                    if row and int(row) > 0:
                        issues.append(f"Found {row} duplicate account email group(s)")
                    row = conn.execute(text(
                        "SELECT COUNT(*) FROM (SELECT username FROM accounts "
                        "GROUP BY username HAVING COUNT(*) > 1)"
                    )).scalar()
                    if row and int(row) > 0:
                        issues.append(f"Found {row} duplicate account username group(s)")
                except SQLAlchemyError:
                    logger.warning("account integrity check skipped", exc_info=True)

            # Orphaned downstream links.
            if inspector.has_table("downstream_links") and inspector.has_table("accounts"):
                try:
                    row = conn.execute(text(
                        "SELECT COUNT(*) FROM downstream_links d "
                        "LEFT JOIN accounts a ON a.id = d.user_id WHERE a.id IS NULL"
                    )).scalar()
                    if row and int(row) > 0:
                        issues.append(f"Found {row} orphaned downstream link(s)")
                except SQLAlchemyError:
                    logger.warning("downstream link integrity check skipped", exc_info=True)

            # Duplicate job ids break durable delivery.
            if inspector.has_table("jobs"):
                try:
                    row = conn.execute(text(
                        "SELECT COUNT(*) FROM (SELECT job_id FROM jobs "
                        "GROUP BY job_id HAVING COUNT(*) > 1)"
                    )).scalar()
                    if row and int(row) > 0:
                        issues.append(f"Found {row} duplicate job id group(s)")
                except SQLAlchemyError:
                    logger.warning("job integrity check skipped", exc_info=True)
    except Exception:
        logger.warning("data integrity check failed", exc_info=True)
    return issues


def _cli_database_url() -> str:
    """Database URL without a SQLAlchemy driver suffix and with password visible for tools."""
    url = engine.url.render_as_string(hide_password=False)
    for prefix in ("postgresql+psycopg2://", "postgresql+psycopg://", "postgresql+asyncpg://"):
        if url.startswith(prefix):
            return "postgresql://" + url[len(prefix):]
    return url


def _safe_db_error(stderr: str) -> str:
    """Strip credentials from a database CLI error before logging."""
    text_value = (stderr or "").strip()[:400]
    try:
        password = engine.url.password
    except Exception:
        password = None
    if password:
        text_value = text_value.replace(str(password), "***")
    return text_value


def _backup_checksum(path: str) -> tuple[str, int]:
    import hashlib

    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def restore_postgres_backup(backup_path: str) -> dict[str, Any]:
    """Restore a verified custom-format PostgreSQL dump into the configured DB."""
    import os
    import shutil
    import subprocess

    if not backup_path or not os.path.exists(backup_path):
        raise FileNotFoundError("PostgreSQL backup not found")
    if not verify_backup(backup_path, set()):
        raise RuntimeError("PostgreSQL backup verification failed")
    pg_restore = shutil.which("pg_restore") or "pg_restore"
    clean_url = _cli_database_url()
    completed = subprocess.run(
        [
            pg_restore,
            "--clean",
            "--if-exists",
            "--no-owner",
            "--no-privileges",
            f"--dbname={clean_url}",
            str(backup_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"pg_restore failed: {_safe_db_error(completed.stderr or '')}")
    return {"kind": "postgres", "restored": True, "from": str(backup_path)}


def restore_backup(backup_path: str, *, target_path: str | None = None) -> dict[str, Any]:
    """Restore a SQLite or PostgreSQL backup created by ``create_backup``.

    PostgreSQL restores into the currently configured database. SQLite restores
    to ``target_path`` (defaulting to the live SQLite file) after verifying.
    """
    import gzip
    import os
    import shutil

    if not backup_path or not os.path.exists(backup_path):
        raise FileNotFoundError("Backup not found")
    if backup_path.endswith(".dump"):
        return restore_postgres_backup(backup_path)
    if not verify_backup(backup_path, set()):
        raise RuntimeError("Backup verification failed")
    destination = target_path or str(engine.url).replace("sqlite:///", "")
    if not destination:
        raise ValueError("No SQLite restore target configured")
    os.makedirs(os.path.dirname(os.path.abspath(destination)), exist_ok=True)
    tmp = destination + ".restore.tmp"
    if backup_path.endswith(".gz"):
        with gzip.open(backup_path, "rb") as src, open(tmp, "wb") as dst:
            shutil.copyfileobj(src, dst)
    else:
        shutil.copy2(backup_path, tmp)
    os.replace(tmp, destination)
    return {"kind": "sqlite", "restored": True, "restored_to": destination, "from": str(backup_path)}


def create_backup(db: Session, backup_dir: str | None = None) -> Optional[dict[str, Any]]:
    """Create a verified backup before schema-altering operations.

    SQLite: uses the online backup API, writes a compressed copy and verifies
    integrity in an isolated connection. PostgreSQL: runs ``pg_dump`` in custom
    format, writes a checksum sidecar and verifies the archive with
    ``pg_restore --list`` before reporting success. Returns None (never fakes
    success) if the engine tool is unavailable or verification fails.
    """
    import hashlib
    import os
    import shutil
    import sqlite3
    import subprocess

    try:
        if backup_dir is None:
            # Include pid + random suffix so concurrent gateway processes never
            # share (and overwrite) another process's backup directory.
            backup_dir = f"./migrations/backups/{int(time.time())}-{os.getpid()}-{uuid.uuid4().hex[:8]}"
        os.makedirs(backup_dir, exist_ok=True)

        db_path = str(engine.url)
        if db_path.startswith("sqlite"):
            actual_path = db_path.replace("sqlite:///", "")
            if not os.path.exists(actual_path):
                return None
            backup_abs = os.path.join(backup_dir, "database.sqlite")
            # Use SQLite's online backup API for a consistent snapshot even
            # while another process is writing to the source database.
            try:
                src = sqlite3.connect(actual_path)
                try:
                    dest = sqlite3.connect(backup_abs)
                    try:
                        src.backup(dest)
                    finally:
                        dest.close()
                finally:
                    src.close()
            except Exception:
                # Fall back to a file copy if the online backup API is unavailable.
                logger.warning("SQLite online backup failed; falling back to file copy", exc_info=True)
                shutil.copy2(actual_path, backup_abs)

            # Isolated integrity verification of the backup copy.
            check = sqlite3.connect(backup_abs)
            try:
                row = check.execute("PRAGMA integrity_check").fetchone()
                integrity_ok = bool(row and str(row[0]).lower() == "ok")
            finally:
                check.close()
            if not integrity_ok:
                raise RuntimeError("SQLite backup integrity_check failed")

            compressed_path = os.path.join(backup_dir, "database_backup.sqlite.gz")
            with open(backup_abs, "rb") as f_in:
                raw = f_in.read()
            with gzip.open(compressed_path, "wb") as f_out:
                f_out.write(raw)
            digest = hashlib.sha256(raw).hexdigest()
            return {
                "path": compressed_path,
                "raw_path": backup_abs,
                "kind": "sqlite",
                "sha256": digest,
                "size": len(raw),
                "verified": True,
            }

        if engine.dialect.name == "postgresql":
            dump_path = os.path.join(backup_dir, "database.dump")
            pg_dump = shutil.which("pg_dump") or "pg_dump"
            clean_url = _cli_database_url()
            completed = subprocess.run(
                [pg_dump, "--format=custom", f"--file={dump_path}", clean_url],
                capture_output=True,
                text=True,
                check=False,
                timeout=float(os.getenv("PG_BACKUP_TIMEOUT_SECONDS", "3600")),
            )
            if completed.returncode != 0:
                raise RuntimeError(f"pg_dump failed: {_safe_db_error(completed.stderr or '')}")
            if not os.path.exists(dump_path):
                raise RuntimeError("pg_dump did not create a dump file")
            digest, size = _backup_checksum(dump_path)
            with open(dump_path + ".sha256", "w", encoding="utf-8") as sidecar:
                sidecar.write(f"{digest}  {os.path.basename(dump_path)}\n")
            verified = verify_backup(dump_path, set())
            if not verified:
                raise RuntimeError("PostgreSQL backup verification failed")
            return {
                "path": dump_path,
                "raw_path": dump_path,
                "kind": "postgres",
                "sha256": digest,
                "size": size,
                "verified": True,
            }

        # Unknown engine: do not claim a backup exists.
        logger.warning(
            "Automatic DB backup is not implemented for %s; configure an external backup",
            engine.dialect.name,
        )
        return None
    except Exception as e:
        logger.warning("Database backup failed: %s", e, exc_info=True)
        return None


def _prune_backups(keep: int = 10, backup_root: str = "./migrations/backups") -> int:
    """Keep only the newest ``keep`` pre-migration backups; return removed count."""
    import shutil

    try:
        if not os.path.isdir(backup_root):
            return 0
        entries = [
            os.path.join(backup_root, name)
            for name in os.listdir(backup_root)
            if os.path.isdir(os.path.join(backup_root, name))
        ]
        entries.sort(key=lambda path: os.path.getmtime(path), reverse=True)
        removed = 0
        for path in entries[max(0, keep):]:
            shutil.rmtree(path, ignore_errors=True)
            removed += 1
        return removed
    except Exception:  # pruning is best-effort
        logger.warning("Backup pruning skipped", exc_info=True)
        return 0


def verify_backup(backup_path: str, required_tables: set[str] | None = None) -> bool:
    """Verify that a database backup is valid.

    For SQLite backups this performs a real integrity check in an isolated
    temp DB (never the live DB) and confirms required tables exist.
    """
    import os
    import sqlite3
    import tempfile

    if not backup_path or not os.path.exists(backup_path):
        return False
    try:
        if backup_path.endswith(".gz"):
            with gzip.open(backup_path, "rb") as f:
                data = f.read()
        else:
            with open(backup_path, "rb") as f:
                data = f.read()
        if not data:
            return False

        # PostgreSQL custom-format archive: verify checksum and read the TOC.
        if data[:5] == b"PGDMP" or backup_path.endswith(".dump"):
            sidecar_path = backup_path + ".sha256"
            if os.path.exists(sidecar_path):
                with open(sidecar_path, "r", encoding="utf-8") as handle:
                    expected = (handle.read().split() or [""])[0]
                if expected:
                    import hashlib
                    actual = hashlib.sha256(data).hexdigest()
                    if actual != expected:
                        return False
            import shutil
            import subprocess
            pg_restore = shutil.which("pg_restore") or "pg_restore"
            completed = subprocess.run(
                [pg_restore, "--list", backup_path],
                capture_output=True,
                text=True,
                check=False,
            )
            if completed.returncode != 0:
                return False
            entries = [
                line for line in (completed.stdout or "").splitlines()
                if line.strip() and not line.lstrip().startswith(";")
            ]
            if not entries:
                return False
            required = set() if required_tables is None else set(required_tables)
            if required:
                toc_text = "\n".join(entries)
                for table in required:
                    if f" {table} " not in toc_text and not toc_text.rstrip().endswith(f" {table}"):
                        return False
            return True

        # SQLite: integrity_check in an isolated temp file.
        if data[:16] == b"SQLite format 3\x00":
            with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=True) as tmp:
                tmp.write(data)
                tmp.flush()
                conn = sqlite3.connect(tmp.name)
                try:
                    row = conn.execute("PRAGMA integrity_check").fetchone()
                    if not row or str(row[0]).lower() != "ok":
                        return False
                    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                    # Every table the caller expects must be present; by default
                    # the account anchor is enough (a pre-migration backup may
                    # legitimately predate tables that migrations will add).
                    required = {"accounts"} if required_tables is None else required_tables
                    return required.issubset(tables)
                finally:
                    conn.close()

        # JSON export (legacy) — parseable is the minimum.
        try:
            parsed = json.loads(data)
            return isinstance(parsed, (dict, list))
        except (json.JSONDecodeError, ValueError):
            return False
    except Exception as e:  # noqa: BLE001
        logger.warning("Backup verification failed: %s", e)
        return False


def recover_from_interrupted_migration(db: Session, backup: bool = True) -> dict[str, Any]:
    """Attempt recovery from an interrupted migration.

    If a migration failed partway through:
    1. Check if a backup exists
    2. If backup exists and migration was incomplete, restore from backup
    3. Mark the migration as failed in history
    4. Return recovery status

    Returns a dict with recovery information.
    """
    from .models.accounts import MigrationHistory

    result: dict[str, Any] = {
        "recovered": False,
        "restored_from_backup": False,
        "backup_verified": False,
        "migration_reset": False,
        "issues": [],
    }

    # Check for recent failed migrations
    recent_failed = db.query(MigrationHistory).filter(
        MigrationHistory.status == "failed",
        MigrationHistory.started_at > datetime.now(timezone.utc) - timedelta(hours=24),  # type: ignore[arg-type]
    ).order_by(MigrationHistory.started_at.desc()).limit(5).all()

    if not recent_failed:
        result["issues"].append("No recent failed migrations found")
        return result

    # If backup requested and available
    if backup:
        for failure in recent_failed:
            if failure.backup_created and failure.backup_path:
                if verify_backup(failure.backup_path):
                    result["backup_verified"] = True
                    # Attempt restoration from backup
                    try:
                        import gzip
                        backup_data = gzip.open(failure.backup_path, "rb").read() if failure.backup_path.endswith(
                            ".gz") else open(failure.backup_path, "rb").read()
                        # For SQLite, copy the backup file over the current database
                        if str(engine.url).startswith("sqlite"):
                            actual_current = str(engine.url).replace("sqlite:///", "")
                            backup_abs = actual_current + ".backup_tmp"
                            with open(backup_abs, "wb") as f:
                                f.write(backup_data)
                            # Remove the current database and rename the backup
                            current_abs = actual_current
                            import os
                            if os.path.exists(current_abs):
                                os.remove(current_abs)
                            os.rename(backup_abs, current_abs)
                            result["restored_from_backup"] = True
                            result["issues"].append(
                                f"Restored from backup for failed migration {failure.migration_name}"
                            )
                        else:
                            restore_report = restore_postgres_backup(failure.backup_path)
                            result["restored_from_backup"] = bool(restore_report.get("restored"))
                            result["issues"].append(
                                f"Restored PostgreSQL backup for failed migration {failure.migration_name}"
                            )
                    except Exception as restore_e:  # noqa: BLE001 - best-effort fallback must not abort the request
                        result["issues"].append(
                            f"Backup verified but restoration failed: {str(restore_e)[:200]}"
                        )
                else:
                    result["issues"].append(f"Backup {failure.backup_path} verification failed")

    # Only mark migrations as rolled_back when we actually restored from a
    # verified backup (or when no backup-based restoration was required and the
    # operator explicitly chose to reset state). Never claim rollback otherwise.
    if result.get("restored_from_backup"):
        now = datetime.now(timezone.utc)
        for failure in recent_failed:
            failure.completed_at = now
            failure.status = "rolled_back"
            result["migration_reset"] = True
        db.commit()
        result["recovered"] = True
        result["issues"].append("Failed migrations marked rolled_back after verified backup restore.")
    else:
        # Leave migration history truthful: failures remain failed/unresolved.
        db.commit()
        result["recovered"] = False
        if not result["issues"]:
            result["issues"].append("No verified backup restoration performed; migration state left unchanged.")

    return result


# ─── Engine helpers ──────────────────────────────────────────────────────────
from .models.accounts import *  # noqa: F403
from .models.city_development import *  # noqa: F403
from .models.civilization import *  # noqa: F403
from .models.companion import *  # noqa: F403
from .models.core import *  # noqa: F403
from .models.creation import *  # noqa: F403
from .models.echoes import *  # noqa: F403
from .models.fashion import *  # noqa: F403
from .models.fashion_professional import *  # noqa: F403
from .models.fashion_system import *  # noqa: F403
from .models.game import *  # noqa: F403
from .models.inventory import *  # noqa: F403
from .models.journey import *  # noqa: F403
from .models.living_world import *  # noqa: F403
from .models.luna_state import *  # noqa: F403
from .models.multiplayer import *  # noqa: F403
from .models.navigation import *  # noqa: F403
from .models.npc_communities import *  # noqa: F403  # type: ignore[assignment]
from .models.npc_depth import *  # noqa: F403
from .models.npc_families import *  # noqa: F403
from .models.npc_life import *  # noqa: F403
from .models.npc_spatial import *  # noqa: F403
from .models.npc_society_sim import *  # noqa: F403
from .models.parties import *  # noqa: F403
from .models.player_progression import *  # noqa: F403
from .models.presence import *  # noqa: F403
from .models.social import *  # noqa: F403
from .models.society_layer import *  # noqa: F403
from .models.style import *  # noqa: F403
from .models.world import *  # noqa: F403
from .models.world_history import *  # noqa: F403
from .models.world_objects import *  # noqa: F403

# ── Engine helpers ────────────────────────────────────────────────────────────

_schema_ready = False
_schema_lock = threading.Lock()


_ADDITIVE_COLUMNS = {
    "story_progress": {
        "fate_chapters": "JSON DEFAULT '{}' NOT NULL",
    },
    "jobs": {
        "job_type": "VARCHAR(64)",
        "payload": "JSON",
        "worker_id": "VARCHAR(128)",
        "lease_expires_at": "TIMESTAMP",
        "next_retry_at": "TIMESTAMP",
        "claim_generation": "INTEGER DEFAULT 0 NOT NULL",
    },
    "mall_wallets": {
        "currency": "VARCHAR(16) DEFAULT 'ORV' NOT NULL",
        "version": "INTEGER DEFAULT 0 NOT NULL",
    },
    "world_states": {
        "current_district": "VARCHAR(64)",
        "current_landmark": "VARCHAR(64)",
        "building_states": "JSON DEFAULT '{}' NOT NULL",
        "interacted_objects": "JSON DEFAULT '{}' NOT NULL",
        "unlocked_locations": "JSON DEFAULT '{}' NOT NULL",
        "time_of_day": "FLOAT DEFAULT 0.35 NOT NULL",
        "season": "VARCHAR(16) DEFAULT 'spring' NOT NULL",
        "wind": "FLOAT DEFAULT 0.25 NOT NULL",
        "door_states": "TEXT DEFAULT '{}' NOT NULL",
        "window_states": "TEXT DEFAULT '{}' NOT NULL",
        "vehicle_state": "JSON DEFAULT '{}' NOT NULL",
        "npc_destinations": "JSON DEFAULT '{}' NOT NULL",
        "venue_npc_state": "JSON DEFAULT '{}' NOT NULL",
        "game_clock_anchor_at": "TIMESTAMP",
        "event_hints": "JSON DEFAULT '[]' NOT NULL",
        "sim_last_at": "TIMESTAMP",
        "active_event": "JSON DEFAULT '{}' NOT NULL",
        "world_state_version": "INTEGER DEFAULT 0 NOT NULL",
        "world_state_snapshot": "VARCHAR(128) DEFAULT 'incremental' NOT NULL",
        "world_state_last_snapshot_at": "TIMESTAMP",
        "last_event_claimed_at": "TIMESTAMP",
        "total_events_participated": "INTEGER DEFAULT 0 NOT NULL",
        "event_attendance_quality": "VARCHAR(16)",
        "total_player_contributions": "INTEGER DEFAULT 0 NOT NULL",
        "last_contribution_at": "TIMESTAMP",
        "world_timeline_offset": "INTEGER DEFAULT 0 NOT NULL",
        "historical_snapshot_hash": "VARCHAR(64)",
        "environmental_quality": "VARCHAR(32) DEFAULT 'good' NOT NULL",
        "last_environmental_update": "TIMESTAMP",
        "world_economy_version": "INTEGER DEFAULT 0 NOT NULL",
        "last_economy_update": "TIMESTAMP",
        "admin_notes": "TEXT",
        "last_admin_action": "TIMESTAMP",
    },
    "user_sessions": {
        "previous_refresh_token_hash": "VARCHAR(128)",
    },
    "accounts": {
        "username": "VARCHAR(64) DEFAULT '' NOT NULL",
        "is_active": "BOOLEAN DEFAULT TRUE NOT NULL",
        "token_version": "INTEGER DEFAULT 0 NOT NULL",
        "session_ids": "JSON",
        "failed_login_attempts": "INTEGER DEFAULT 0 NOT NULL",
        "last_failed_login_at": "TIMESTAMP",
        "locked_until": "TIMESTAMP",
    },
    "npc_friendships": {
        "memories": "TEXT DEFAULT '[]' NOT NULL",
    },
    "npc_states": {
        "dialogue_history": "TEXT DEFAULT '[]' NOT NULL",
        "familiarity": "INTEGER DEFAULT 0 NOT NULL",
        "affinity": "INTEGER DEFAULT 0 NOT NULL",
        "topics": "TEXT DEFAULT '[]' NOT NULL",
    },
    "avatar_profiles": {
        "full_body_image": "TEXT",
        "model_spec": "TEXT",
        "generation_status": "VARCHAR(32) DEFAULT 'none' NOT NULL",
        "model_format": "VARCHAR(32) DEFAULT 'parametric-v1' NOT NULL",
        "generated_at": "TIMESTAMP",
    },
    "commissions": {
        "steps": "TEXT DEFAULT '[]' NOT NULL",
        "current_step": "INTEGER DEFAULT 0 NOT NULL",
    },
    "luna_proactive_suggestions": {
        "delivered_epoch": "FLOAT DEFAULT 0 NOT NULL",
    },
    "garment_representations": {
        "environmental_impact": "JSON",
        "times_worn": "INTEGER DEFAULT 0 NOT NULL",
        "last_worn_at": "TIMESTAMP",
        "material_impact": "JSON",
        "end_of_life_guidance": "JSON",
    },
    "vehicle_sessions": {
        "occupants": "JSON DEFAULT '[]' NOT NULL",
        "status": "VARCHAR(16) DEFAULT 'parked' NOT NULL",
    },
    "integration_metadata": {
        "material_overrides": "JSON",
        "batisse_project_ids": "JSON DEFAULT '[]' NOT NULL",
        "active_batisse_project_id": "INTEGER",
    },
    "luna_companions": {
        "share_in_presence": "BOOLEAN DEFAULT TRUE NOT NULL",
    },
    "creations": {
        "venue_id": "VARCHAR(80)",
    },
    "world_activity_completions": {
        "shared_with": "INTEGER DEFAULT 0 NOT NULL",
    },
    "trade_offers": {
        "expires_at": "TIMESTAMP",
    },
    "home_build_states": {
        "room_lighting": "JSON DEFAULT '{}'",
        "revision": "INTEGER DEFAULT 1 NOT NULL",
        "crdt_meta": "JSON",
    },
    "home_visit_invites": {
        "role": "VARCHAR(32) DEFAULT 'visitor' NOT NULL",
    },
    "home_visit_sessions": {
        "role": "VARCHAR(32) DEFAULT 'visitor' NOT NULL",
        "expires_at": "TIMESTAMP",
    },
    "presence_activities": {
        "version": "INTEGER DEFAULT 1 NOT NULL",
    },
}


def _column_definition(table: str, name: str, definition: str) -> str:
    if table == "world_states" and name in ("door_states", "window_states", "npc_destinations", "venue_npc_state", "event_hints") and engine.dialect.name == "postgresql":
        return "JSON DEFAULT '" + ("{}" if name != "event_hints" else "[]") + "'::json NOT NULL"
    if table == "world_states" and name in ("building_states", "interacted_objects", "unlocked_locations") and engine.dialect.name == "postgresql":
        return "JSON DEFAULT '{}'::json NOT NULL"
    if table == "story_progress" and name == "fate_chapters" and engine.dialect.name == "postgresql":
        return "JSON DEFAULT '{}'::json NOT NULL"
    if table == "integration_metadata" and name == "batisse_project_ids" and engine.dialect.name == "postgresql":
        return "JSON DEFAULT '[]'::json NOT NULL"
    if table == "npc_friendships" and name == "memories" and engine.dialect.name == "postgresql":
        return "JSON DEFAULT '[]'::json NOT NULL"
    if table == "npc_states" and name == "dialogue_history" and engine.dialect.name == "postgresql":
        return "JSON DEFAULT '[]'::json NOT NULL"
    if table == "npc_states" and name == "topics" and engine.dialect.name == "postgresql":
        return "JSON DEFAULT '[]'::json NOT NULL"
    if table == "commissions" and name == "steps" and engine.dialect.name == "postgresql":
        return "JSON DEFAULT '[]'::json NOT NULL"
    return definition


def _apply_additive_migrations() -> None:
    inspector = inspect(engine)
    for table, columns in _ADDITIVE_COLUMNS.items():
        if not inspector.has_table(table):
            continue
        existing = {column["name"] for column in inspector.get_columns(table)}
        for name, definition in columns.items():
            if name in existing:
                continue
            resolved = _column_definition(table, name, definition)
            try:
                with engine.begin() as connection:
                    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {resolved}"))
            except OperationalError:
                # Another gateway instance may have added it concurrently.
                fresh = {column["name"] for column in inspect(engine).get_columns(table)}
                if name not in fresh:
                    raise
            inspector = inspect(engine)
            existing.add(name)


def _ensure_unique_indexes() -> None:
    inspector = inspect(engine)
    for table in Base.metadata.sorted_tables:
        if not inspector.has_table(table.name):
            continue
        for index in table.indexes:
            if not index.unique:
                continue
            try:
                index.create(bind=engine, checkfirst=True)
            except Exception as exc:
                logger.warning(
                    "Could not create unique index %s; existing duplicate rows were preserved: %s",
                    index.name,
                    type(exc).__name__, exc_info=True,
                )


def _ensure_job_idempotency_index() -> None:
    """Create the unique idempotency index on existing databases.

    Older databases lack the unique constraint. If duplicate keys already
    exist, creating the index would fail; in that case we log clearly and keep
    only the (non-unique) lookup index so startup still succeeds. Fresh
    databases already have the constraint from the table definition.
    """
    inspector = inspect(engine)
    if not inspector.has_table("jobs"):
        return
    try:
        # Detect pre-existing duplicates that would block the unique index.
        with engine.connect() as conn:
            dup = conn.execute(text(
                "SELECT COUNT(*) FROM (SELECT idempotency_key FROM jobs "
                "WHERE idempotency_key IS NOT NULL "
                "GROUP BY idempotency_key HAVING COUNT(*) > 1)"
            )).scalar()
        if dup and int(dup) > 0:
            logger.warning(
                "Cannot enforce unique job idempotency: %d duplicate key(s) exist; "
                "manual cleanup required", dup,
            )
            return
        index = next(
            (ix for ix in JOBS_TABLE.indexes if ix.name == "ux_jobs_idempotency_key"),
            None,
        )
        if index is not None:
            index.create(bind=engine, checkfirst=True)
    except Exception:
        logger.warning("Failed to create job idempotency index", exc_info=True)


def _ensure_luna_confirmation_indexes() -> None:
    """Add the non-unique expiry index to confirmation tables created earlier."""
    inspector = inspect(engine)
    if not inspector.has_table("luna_confirmations"):
        return
    table = Base.metadata.tables["luna_confirmations"]
    for index in table.indexes:
        if index.name == "ix_luna_confirmation_expires_at":
            index.create(bind=engine, checkfirst=True)


def backfill_luna_proactive_state() -> None:
    """Seed ``luna_proactive_state`` from legacy delivery history (idempotent).

    Databases created before the state table existed keep their cooldowns and
    dismissals: the latest delivered epoch and any dismissal per (user,
    category) are copied for pairs that have no state row yet.
    """
    inspector = inspect(engine)
    if not (inspector.has_table("luna_proactive_state") and inspector.has_table("luna_proactive_suggestions")):
        return
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO luna_proactive_state (user_id, category, last_delivered_epoch, dismissed_at) "
            "SELECT s.user_id, s.category, COALESCE(MAX(s.delivered_epoch), 0), MAX(s.dismissed_at) "
            "FROM luna_proactive_suggestions s "
            "WHERE NOT EXISTS (SELECT 1 FROM luna_proactive_state t "
            "WHERE t.user_id = s.user_id AND t.category = s.category) "
            "GROUP BY s.user_id, s.category"
        ))


def backfill_mall_ledgers() -> None:
    """Give wallets created before the ledger an explicit opening balance.

    Historical purchase lines cannot be reconstructed, so the current stored
    balance is recorded as a migration opening entry. This preserves existing
    credits, stock and owned items without inventing fake purchases.
    """
    inspector = inspect(engine)
    if not (inspector.has_table("mall_wallets") and inspector.has_table("mall_transactions")):
        return
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO mall_transactions "
            "(user_id, wallet_id, type, amount, balance_after, currency, description, created_at) "
            "SELECT w.user_id, w.id, 'migration_opening_balance', w.credits, w.credits, "
            "COALESCE(w.currency, 'ORV'), 'Opening balance migrated from existing wallet', CURRENT_TIMESTAMP "
            "FROM mall_wallets w "
            "WHERE NOT EXISTS (SELECT 1 FROM mall_transactions t WHERE t.user_id = w.user_id)"
        ))


def redact_email_usernames() -> None:
    """Replace any public username that is exactly the account email.

    Historically registration copied the email into the public ``username``
    field, which is returned by the public profile API. This one-time, idempotent
    update gives those accounts a neutral handle. The email itself stays in the
    private ``email`` column and login still uses it.
    """
    inspector = inspect(engine)
    if not inspector.has_table("accounts"):
        return
    try:
        with engine.begin() as connection:
            connection.execute(text(
                "UPDATE accounts SET username = 'user_' || id "
                "WHERE username = email AND username IS NOT NULL AND username != ''"
            ))
    except Exception:  # a uniqueness edge case must never stop startup
        logger.warning("email-username redaction skipped", exc_info=True)


def _production_schema_present() -> bool:
    """True when the Alembic-managed schema already exists in this database."""
    from sqlalchemy import inspect

    try:
        tables = set(inspect(engine).get_table_names())
    except Exception:
        logger.warning("unexpected error in %s", "_production_schema_present", exc_info=True)
        return False
    return {"accounts", "alembic_version"} <= tables


def init_db() -> None:
    """Initialize the database.

    Production uses Alembic migrations only (`alembic upgrade head` runs
    before the app starts); the gateway never creates or alters schema there.
    Development and tests keep create_all plus the additive in-place
    migrations so a fresh SQLite file just works.

    Migration safety features:
    - Validates schema compatibility before proceeding
    - Creates backup if migration would alter schema
    - Records migration in history table
    - Checks data integrity after schema changes
    """
    global _schema_ready
    with _schema_lock:
        if _schema_ready:
            return
        from . import config

        production = config.ORVYNE_ENV == "production"
        if production:
            if not _production_schema_present():
                raise RuntimeError(
                    "Database schema is missing: run `alembic upgrade head` before starting the gateway in production."
                )
            # In production, verify migration compatibility and record the version
            from .db_base import SessionLocal as _ProdSessionLocal
            db = _ProdSessionLocal()
            try:
                version = get_migration_version(db)
                compat = validate_schema_compatibility(db, version or "base")
                if not compat["compatible"]:
                    issues = "; ".join(compat["issues"])
                    logger.warning(
                        "Schema compatibility check failed in production: %s", issues
                    )
                    # Do not start if schema is incompatible
                    raise RuntimeError(
                        f"Database schema incompatible with applied migrations: {issues}"
                    )
                # Record current version
                if version:
                    record_migration(
                        db,
                        version_num=version,
                        migration_name="production_startup",
                        status="success",
                        duration_seconds=0,
                    )
            finally:
                db.close()
        else:
            # Create backup BEFORE any schema-altering operations. If a backup is
            # possible for this DB engine, it must be verified before we mutate.
            # Tests disable this (ORVYNE_DISABLE_DB_BACKUP=1): init_db runs per
            # test session and backups would otherwise fill the disk. Old
            # backups are pruned so long-lived dev databases stay bounded.
            backup_meta: Optional[dict[str, Any]] = None
            backup_verified = False
            backup_enabled = os.getenv("ORVYNE_DISABLE_DB_BACKUP", "").strip().lower() not in ("1", "true", "yes")
            try:
                backup_session = SessionLocal()
                try:
                    backup_meta = create_backup(backup_session) if backup_enabled else None
                finally:
                    backup_session.close()
                if backup_enabled:
                    _prune_backups()
                if backup_meta:
                    # Verify the snapshot's own integrity only: concurrent
                    # gateway processes may be creating/altering tables while
                    # this backup is taken, so comparing against the live
                    # table set would race. The snapshot is a valid pre-
                    # migration point-in-time copy.
                    backup_verified = bool(backup_meta.get("verified")) and verify_backup(
                        str(backup_meta.get("path")), set()
                    )
                    if not backup_verified:
                        raise RuntimeError("Pre-migration backup verification failed")
            except RuntimeError:
                raise
            except Exception:
                # Backup is best-effort for engines without local file backup support
                # (e.g. PostgreSQL requires external pg_dump); never fake success.
                logger.warning("Pre-migration backup unavailable/failed during init_db", exc_info=True)

            # Development: create_all with retries for concurrent access
            for attempt in range(5):
                try:
                    Base.metadata.create_all(bind=engine)
                    break
                except OperationalError:
                    if attempt == 4:
                        raise
                    time.sleep(0.2 * (attempt + 1))

            # Apply additive migrations (add missing columns, idempotent)
            _apply_additive_migrations()

            # Ensure unique indexes
            _ensure_unique_indexes()

            # Enforce DB-level job idempotency on existing databases
            _ensure_job_idempotency_index()

            # Ensure Luna confirmation indexes
            _ensure_luna_confirmation_indexes()

            # Validate schema compatibility + data integrity after migrations.
            db = SessionLocal()
            try:
                version = get_migration_version(db) or "init"
                compat = validate_schema_compatibility(db, version)
                db_inspector = inspect(engine)
                integrity_issues = _check_data_integrity(db_inspector, version)
                if not compat["compatible"]:
                    logger.warning("Schema compatibility warning after init_db: %s", "; ".join(compat["issues"]))
                if integrity_issues:
                    logger.warning("Data integrity issues after init_db: %s", "; ".join(integrity_issues))
                record_migration(
                    db,
                    version_num=version,
                    migration_name="init_db_schema",
                    status="success" if compat["compatible"] and not integrity_issues else "warning",
                    error_message="; ".join((compat.get("issues") or []) + integrity_issues) or None,
                    backup_created=bool(backup_meta),
                    backup_path=(backup_meta or {}).get("path") if backup_meta else None,
                    duration_seconds=0,
                )
                db.commit()
            except Exception:
                db.rollback()
                logger.warning("Post-migration validation/recording failed", exc_info=True)
            finally:
                db.close()

            backfill_mall_ledgers()
            backfill_luna_proactive_state()
            _backfill_unified_inventory()
            redact_email_usernames()

        # Record initialization as a migration-like event
        db = SessionLocal()
        try:
            from .models.accounts import MigrationHistory
            existing = (
                db.query(MigrationHistory)
                .filter_by(migration_name="init_db")
                .first()
            )
            if not existing:
                db.add(
                    MigrationHistory(
                        version_num="init",
                        migration_name="init_db",
                        started_at=datetime.now(timezone.utc),
                        completed_at=datetime.now(timezone.utc),
                        duration_seconds=0,
                        status="success",
                        backup_created=False,
                        backup_path=None,
                    )
                )
                db.commit()
        except Exception:
            logger.warning("Failed to record init_db in migration history", exc_info=True)
        finally:
            db.close()

        _schema_ready = True


def _backfill_unified_inventory() -> None:
    """Copy legacy mall ownership into the unified inventory (idempotent)."""
    from .services import inventory_service

    try:
        inventory_service.backfill_unified_inventory()
    except Exception:
        # A backfill failure must not stop the gateway from starting; it is
        # retried on the next startup and surfaced by the reconciliation
        # report until it succeeds.
        logger.warning("unified inventory backfill skipped", exc_info=True)


def get_db_session() -> Session:
    """Get a new database session for the integration layer.

    Guarantees the schema exists even when the FastAPI lifespan has not run
    (e.g. TestClient used without a context manager, scripts, workers).
    """
    if not _schema_ready:
        init_db()
    return SessionLocal()


def get_db() -> Generator[Session, None, None]:
    """Dependency injector that yields a DB session and ensures cleanup."""
    db = get_db_session()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def close_db_session() -> None:
    """Close the current DB session if one is open.

    Companion to get_db_session(); callers who bypass the fastapi Depends
    pattern can use this to ensure cleanup.
    """
    pass  # SessionLocal is lightweight; no global pool to drain


def get_engine() -> Any:
    """Return the SQLAlchemy engine (for advanced usage)."""
    return engine


# ─── Fashion product coordination ───────────────────────────────────────
def db_exists_product(product_id: str) -> bool:
    """Check if a shared fashion product exists in the coordination database."""
    db = get_db_session()
    try:
        exists = db.query(FashionProduct).filter(
            FashionProduct.product_id == product_id
        ).first() is not None
        return exists
    finally:
        db.close()


def db_add_product(product: FashionProduct) -> None:
    """Add a new fashion product to the coordination database."""
    db = get_db_session()
    try:
        db.add(product)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def db_get_product(product_id: str) -> Optional[FashionProduct]:
    """Get a fashion product by product_id, or None if not found."""
    db = get_db_session()
    try:
        return db.query(FashionProduct).filter(
            FashionProduct.product_id == product_id
        ).first()
    finally:
        db.close()


def db_session() -> Any:
    """Get a new DB session for coordination operations."""
    from sqlalchemy.orm import Session
    from .db_base import SessionLocal
    return SessionLocal()


def close_db_session() -> None:
    """Close the current coordination DB session."""
    pass  # SessionLocal scoped session handling is managed per-call
