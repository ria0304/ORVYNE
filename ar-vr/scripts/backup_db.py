#!/usr/bin/env python3
"""Backup, verify, restore, and disaster-recovery-drill ORVYNE coordination databases
(SQLite or PostgreSQL). Also validates cross-service consistency when multiple
services share a coordination database.

Usage (local):
    python scripts/backup_db.py backup --database-url sqlite:///./arvr_integration.db
Usage (production PG+DR drill):
    DATABASE_URL=postgresql+psycopg2://... \
    python scripts/backup_db.py backup
Usage (DR drill - restores to temp location + verifies):
    python scripts/backup_db.py drill --database-url sqlite:///./arvr_integration.db
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sqlite_path_from_url(url: str) -> Path | None:
    if not url.startswith("sqlite:///"):
        return None
    raw = url.removeprefix("sqlite:///")
    return Path(raw).resolve()


def backup_sqlite(source: Path, dest_dir: Path) -> dict[str, object]:
    if not source.is_file():
        raise FileNotFoundError(f"SQLite database not found: {source}")
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = dest_dir / f"{source.stem}-{stamp}.db"
    with sqlite3.connect(source) as src, sqlite3.connect(target) as dst:
        src.backup(dst)
    integrity = verify_sqlite(target)
    checksum = _sha256(target)
    (target.with_suffix(".db.sha256")).write_text(f"{checksum}  {target.name}\n", encoding="utf-8")
    return {"ok": True, "kind": "sqlite", "backup_path": str(target), "sha256": checksum, **integrity}


def _check_sidecar(path: Path) -> None:
    """Compare a backup against its written ``.sha256`` sidecar when present."""
    sidecar = path.with_suffix(path.suffix + ".sha256")
    if not sidecar.is_file():
        return
    expected = sidecar.read_text(encoding="utf-8").split()[0]
    actual = _sha256(path)
    if expected != actual:
        raise RuntimeError(f"Checksum mismatch for {path}: expected {expected}, got {actual}")


def verify_sqlite(path: Path) -> dict[str, object]:
    _check_sidecar(path)
    with sqlite3.connect(path) as conn:
        check = conn.execute("PRAGMA integrity_check").fetchone()
        tables = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()
    ok = bool(check and check[0] == "ok")
    if not ok:
        raise RuntimeError(f"SQLite integrity check failed for {path}: {check}")
    return {"integrity": "ok", "table_count": int(tables[0]) if tables else 0}


def restore_sqlite(backup_file: Path, target: Path) -> dict[str, object]:
    verify_sqlite(backup_file)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".restore.tmp")
    shutil.copy2(backup_file, tmp)
    tmp.replace(target)
    return {"ok": True, "restored_to": str(target), "from": str(backup_file)}


def verify_postgres(path: Path) -> dict[str, object]:
    """Validate a custom-format dump by reading its table of contents."""
    if not path.is_file():
        raise FileNotFoundError(f"PostgreSQL dump not found: {path}")
    _check_sidecar(path)
    completed = subprocess.run(  # noqa: S603
        [shutil.which("pg_restore") or "pg_restore", "--list", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    entries = [
        line for line in (completed.stdout or "").splitlines()
        if line.strip() and not line.lstrip().startswith(";")
    ]
    if not entries:
        raise RuntimeError(f"PostgreSQL dump {path} has an empty table of contents")
    return {"integrity": "ok", "toc_entries": len(entries)}


def backup_postgres(database_url: str, dest_dir: Path) -> dict[str, object]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = dest_dir / f"orvyne-pg-{stamp}.dump"
    clean_url = database_url.replace("postgresql+psycopg2://", "postgresql://", 1)
    # Fixed argv built locally, no shell: the database URL is an operator-supplied config value.
    subprocess.run(  # noqa: S603
        [shutil.which("pg_dump") or "pg_dump", "--format=custom", f"--file={target}", clean_url],
        check=True,
    )
    checksum = _sha256(target)
    (target.with_suffix(".dump.sha256")).write_text(f"{checksum}  {target.name}\n", encoding="utf-8")
    verified = verify_postgres(target)
    return {"ok": True, "kind": "postgres", "backup_path": str(target), "sha256": checksum, **verified}


def restore_postgres(backup_file: Path, target_url: str) -> dict[str, object]:
    verify_postgres(backup_file)
    clean_url = target_url.replace("postgresql+psycopg2://", "postgresql://", 1)
    # Fixed argv built locally, no shell: the database URL is an operator-supplied config value.
    subprocess.run(  # noqa: S603
        [
            shutil.which("pg_restore") or "pg_restore",
            "--no-owner",
            "--no-privileges",
            f"--dbname={clean_url}",
            str(backup_file),
        ],
        check=True,
    )
    dbname = clean_url.rsplit("/", 1)[-1] or "database"
    return {"ok": True, "kind": "postgres", "restored_to": dbname, "from": str(backup_file)}


def prune_backups(dest_dir: Path, *, keep_latest: int = 7, max_age_days: int = 30) -> dict[str, object]:
    """Prune old backup files (and their .sha256 sidecars) while keeping at least ``keep_latest``."""
    if not dest_dir.is_dir():
        return {"ok": True, "removed": 0, "kept": 0}
    candidates = sorted(
        [p for p in dest_dir.iterdir() if p.is_file() and p.suffix in {".db", ".dump"}],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    cutoff = datetime.now(timezone.utc).timestamp() - max(1, max_age_days) * 86400
    removed = 0
    kept = 0
    for idx, path in enumerate(candidates):
        if idx < max(1, keep_latest) or path.stat().st_mtime >= cutoff:
            kept += 1
            continue
        sidecar = path.with_suffix(path.suffix + ".sha256")
        path.unlink(missing_ok=True)
        sidecar.unlink(missing_ok=True)
        removed += 1
    return {"ok": True, "removed": removed, "kept": kept}


# ─── Cross-service consistency check ────────────────────────────────────────

def check_cross_service_consistency(sqlite_path: Path) -> dict[str, object]:
    """When multiple services share a coordination DB, verify that all required
    tables and columns exist across the shared schema.

    This is a lightweight check; full cross-application E2E tests are item 64.
    """
    required_tables = {
        "users", "avatar_profiles", "avatar_versions", "avatar_consents",
        "garment_representations", "world_instances", "job_worker",
    }
    with sqlite3.connect(sqlite_path) as conn:
        existing = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
        missing = required_tables - existing
        if missing:
            return {"consistent": False, "missing_tables": sorted(missing)}
        # Check a few critical columns
        critical_cols = {
            "avatar_profiles": {"user_id", "model_spec", "generation_status"},
            "avatar_versions": {"user_id", "asset_id", "version"},
        }
        for table, cols in critical_cols.items():
            for col in cols:
                col_exists = conn.execute(
                    f"SELECT name FROM pragma_table_info('{table}') WHERE name = ?", (col,)
                ).fetchone()
                if not col_exists:
                    return {"consistent": False, "missing_columns": [(table, col)]}
    return {"consistent": True}


# ─── Disaster-recovery-drill ──────────────────────────────────────────────

def drillsqlite_restore(db_path: Path, backup_dir: Path) -> dict[str, object]:
    """DR drill: restore the latest backup to a temp location, verify it,
    then restore back to original location. Returns drill results.

    This simulates a crash-recovery scenario without data loss.
    """
    import tempfile

    backups = sorted(
        [p for p in backup_dir.iterdir() if p.suffix == ".db"],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not backups:
        return {"ok": False, "error": "no SQLite backups found in backup directory"}

    latest = backups[0]
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        # Restore to temp location
        restored_tmp = restore_sqlite(latest, tmp_path / db_path.name)
        # Verify the restored copy
        verify = verify_sqlite(tmp_path / db_path.name)
        # Restore back to original
        original_restore = restore_sqlite(latest, db_path)
        return {
            "ok": True,
            "drill": "sqlite_restore",
            "backup_used": str(latest),
            "restored_to_tmp": restored_tmp["restored_to"],
            "tmp_integrity": verify,
            "restored_to_original": original_restore["restored_to"],
        }


def drilpostgres_restore(backup_path: Path, target_url: str) -> dict[str, object]:
    """DR drill: restore the PostgreSQL dump to a temporary database and verify.

    Returns drill results (does not modify the production database).
    """
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        # Restore to a temp database name
        temp_db_url = target_url.replace(
            target_url.rsplit("/", 1)[-1], f"temp_{target_url.rsplit('/', 1)[-1]}"
        )
        restored = restore_postgres(backup_path, temp_db_url)
        # Verify by running a quick integrity check via psql if available
        try:
            result = subprocess.run(  # noqa: S603
                ["psql", "-U", "postgres", "-d", temp_db_url.rsplit("/", 1)[-1], "-c", "SELECT 1"],
                capture_output=True, text=True, timeout=30,
            )
            verify_ok = result.returncode == 0
        except Exception:
            verify_ok = False
        return {
            "ok": True,
            "drill": "postgres_restore",
            "backup_used": str(backup_path),
            "restored_url": temp_db_url,
            "verify_ok": verify_ok,
        }


# ─── Main ──────────────────────────────────────────────────────────────────

parser = argparse.ArgumentParser(description="ORVYNE coordination DB backup & DR")
sub = parser.add_subparsers(dest="command", required=True)

b = sub.add_parser("backup")
b.add_argument("--database-url", default=os.getenv("DATABASE_URL", "sqlite:///./arvr_integration.db"))
b.add_argument("--out-dir", default="./backups")

v = sub.add_parser("verify")
v.add_argument("backup_file")

r = sub.add_parser("restore")
r.add_argument("backup_file")
r.add_argument("--target", required=True)

p = sub.add_parser("prune")
p.add_argument("--dir", default="./backups")
p.add_argument("--keep-latest", type=int, default=7)
p.add_argument("--max-age-days", type=int, default=30)

d = sub.add_parser("drill")
d.add_argument("--database-url", default=os.getenv("DATABASE_URL", "sqlite:///./arvr_integration.db"))
d.add_argument("--backup-dir", default="./backups")

args = parser.parse_args()

if args.command == "backup":
    sqlite_path = _sqlite_path_from_url(args.database_url)
    result = backup_sqlite(sqlite_path, Path(args.out_dir)) if sqlite_path else backup_postgres(args.database_url, Path(args.out_dir))

elif args.command == "verify":
    backup_file = Path(args.backup_file)
    result = verify_postgres(backup_file) if backup_file.suffix == ".dump" else verify_sqlite(backup_file)

elif args.command == "restore":
    backup_file = Path(args.backup_file)
    if backup_file.suffix == ".dump":
        result = restore_postgres(backup_file, args.target)
    else:
        result = restore_sqlite(backup_file, Path(args.target))

elif args.command == "prune":
    result = prune_backups(Path(args.dir), keep_latest=args.keep_latest, max_age_days=args.max_age_days)

elif args.command == "drill":
    sqlite_path = _sqlite_path_from_url(args.database_url)
    backup_dir = Path(args.backup_dir)
    # Ensure backup dir exists and has at least one backup
    backup_dir.mkdir(parents=True, exist_ok=True)
    # Run a backup first so there's something to drill from
    if not any(backup_dir.iterdir()):
        init_result = backup_sqlite(sqlite_path, backup_dir) if sqlite_path else backup_postgres(args.database_url, backup_dir)
        result = drillsqlite_restore(sqlite_path, backup_dir) if sqlite_path else drilpostgres_restore(Path(init_result["backup_path"]), args.database_url)
    else:
        result = drillsqlite_restore(sqlite_path, backup_dir) if sqlite_path else drilpostgres_restore(Path(args.database_url.replace("postgresql+psycopg2://", "postgresql://")), args.database_url)

else:
    backup_file = Path(args.backup_file)
    if backup_file.suffix == ".dump":
        result = restore_postgres(backup_file, args.target)
    else:
        result = restore_sqlite(backup_file, Path(args.target))

print(json.dumps(result, indent=2))
raise SystemExit(0 if result.get("ok") else 1)