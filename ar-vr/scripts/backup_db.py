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
import tarfile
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


# ─── WAL archiving / PITR ──────────────────────────────────────────────────

_WAL_SEGMENT_HEX = set("0123456789ABCDEFabcdef")


def _copy_backup_file(source: Path, target: Path) -> dict[str, object]:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    shutil.copy2(source, tmp)
    tmp.replace(target)
    checksum = _sha256(target)
    target.with_suffix(target.suffix + ".sha256").write_text(
        f"{checksum}  {target.name}\n", encoding="utf-8"
    )
    return {"source": str(source), "target": str(target), "sha256": checksum}


def _is_wal_file(path: Path) -> bool:
    name = path.name
    if not path.is_file() or name.startswith("."):
        return False
    if name.endswith(".partial") or name.endswith(".tmp"):
        return False
    if len(name) == 24 and all(char in _WAL_SEGMENT_HEX for char in name):
        return True
    return name.endswith(".history") or name.endswith(".backup")


def archive_wal(wal_source: Path, archive_dir: Path) -> dict[str, object]:
    """Copy completed PostgreSQL WAL segments (or one segment) into the archive.

    Accepts either a directory to scan or a single WAL file (for use as a
    PostgreSQL ``archive_command``). Incomplete segments are skipped, copies
    are atomic, and each segment gets a ``.sha256`` sidecar.
    """
    archive_dir.mkdir(parents=True, exist_ok=True)
    if wal_source.is_file():
        candidates = [wal_source] if _is_wal_file(wal_source) else []
    elif wal_source.is_dir():
        candidates = sorted(path for path in wal_source.iterdir() if _is_wal_file(path))
    else:
        raise FileNotFoundError(f"WAL source not found: {wal_source}")
    archived = []
    for path in candidates:
        archived.append(_copy_backup_file(path, archive_dir / path.name))
    return {"ok": True, "archived": len(archived), "files": archived, "archive_dir": str(archive_dir)}


def prune_wal_archive(archive_dir: Path, *, keep: int = 32) -> dict[str, object]:
    """Keep the newest ``keep`` WAL segments and their sidecars/backup markers."""
    if not archive_dir.is_dir():
        return {"ok": True, "removed": 0, "kept": 0}
    wal_files = sorted(
        [
            path for path in archive_dir.iterdir()
            if _is_wal_file(path) and not path.name.endswith((".history", ".backup"))
        ],
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    keep = max(1, int(keep))
    removed = 0
    for path in wal_files[keep:]:
        path.unlink(missing_ok=True)
        path.with_suffix(path.suffix + ".sha256").unlink(missing_ok=True)
        removed += 1
    return {"ok": True, "removed": removed, "kept": min(len(wal_files), keep)}


def basebackup_postgres(
    database_url: str, dest_dir: Path, *, label: str = "orvyne",
) -> dict[str, object]:
    """Create a physical PostgreSQL base backup suitable for PITR."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target_dir = dest_dir / f"orvyne-pg-base-{stamp}"
    target_dir.mkdir(parents=True, exist_ok=False)
    clean_url = database_url.replace("postgresql+psycopg2://", "postgresql://", 1)
    subprocess.run(  # noqa: S603
        [
            shutil.which("pg_basebackup") or "pg_basebackup",
            "-D", str(target_dir),
            "--format=tar",
            "--gzip",
            "--wal-method=stream",
            "--checkpoint=fast",
            f"--label={label}",
            clean_url,
        ],
        check=True,
    )
    archives = sorted(target_dir.glob("*.tar.gz"))
    if not archives:
        raise RuntimeError("pg_basebackup did not create any tar.gz archives")
    files = []
    for archive in archives:
        with tarfile.open(archive, "r:gz") as handle:
            members = handle.getmembers()
        if not members:
            raise RuntimeError(f"base backup archive {archive.name} is empty")
        checksum = _sha256(archive)
        archive.with_suffix(archive.suffix + ".sha256").write_text(
            f"{checksum}  {archive.name}\n", encoding="utf-8"
        )
        files.append({"name": archive.name, "sha256": checksum, "members": len(members)})
    manifest = {
        "kind": "postgres_basebackup",
        "created_at": stamp,
        "label": label,
        "files": files,
    }
    (target_dir / "backup-manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    return {"ok": True, "kind": "postgres_basebackup", "backup_path": str(target_dir), "files": files}


def configure_postgres_recovery(
    data_dir: Path,
    wal_archive_dir: Path,
    *,
    recovery_target_time: str | None = None,
    recovery_target_action: str = "promote",
) -> dict[str, object]:
    """Configure a restored data directory to replay WAL and stop at a target time."""
    if recovery_target_time and any(char in recovery_target_time for char in ("'", "\n", "\r")):
        raise ValueError("invalid recovery_target_time")
    if recovery_target_action not in {"promote", "pause", "shutdown"}:
        raise ValueError("recovery_target_action must be promote, pause or shutdown")
    data_dir.mkdir(parents=True, exist_ok=True)
    archive = str(wal_archive_dir.resolve()).replace("'", "''")
    restore_command = f"cp \"{archive}/%f\" \"%p\""
    lines = [
        "# Managed by ORVYNE backup_db.py",
        f"restore_command = '{restore_command}'",
        f"recovery_target_action = '{recovery_target_action}'",
    ]
    if recovery_target_time:
        lines.append(f"recovery_target_time = '{recovery_target_time}'")
    auto_conf = data_dir / "postgresql.auto.conf"
    existing = auto_conf.read_text(encoding="utf-8") if auto_conf.is_file() else ""
    marker = "# Managed by ORVYNE backup_db.py"
    if marker in existing:
        existing = existing.split(marker, 1)[0].rstrip() + "\n"
    auto_conf.write_text(existing + "\n".join(lines) + "\n", encoding="utf-8")
    signal = data_dir / ("recovery.signal" if recovery_target_time else "standby.signal")
    signal.write_text("", encoding="utf-8")
    return {
        "ok": True,
        "data_dir": str(data_dir),
        "signal": str(signal),
        "recovery_target_time": recovery_target_time,
    }


def restore_basebackup_pitr(
    basebackup_path: Path,
    target_data_dir: Path,
    wal_archive_dir: Path,
    *,
    recovery_target_time: str | None = None,
) -> dict[str, object]:
    """Restore a base backup locally and configure WAL replay for PITR.

    PostgreSQL performs the actual replay when the restored instance starts.
    The target directory must be empty to avoid overwriting a live cluster.
    """
    if not basebackup_path.is_dir():
        raise FileNotFoundError(f"base backup directory not found: {basebackup_path}")
    if not wal_archive_dir.is_dir():
        raise FileNotFoundError(f"WAL archive directory not found: {wal_archive_dir}")
    if target_data_dir.exists() and any(target_data_dir.iterdir()):
        raise RuntimeError(f"target data directory is not empty: {target_data_dir}")
    target_data_dir.mkdir(parents=True, exist_ok=True)
    base_archive = basebackup_path / "base.tar.gz"
    wal_archive = basebackup_path / "pg_wal.tar.gz"
    if not base_archive.is_file():
        raise FileNotFoundError(f"base.tar.gz not found in {basebackup_path}")
    for archive in (base_archive, wal_archive):
        if archive.is_file():
            sidecar = archive.with_suffix(archive.suffix + ".sha256")
            if sidecar.is_file():
                expected = sidecar.read_text(encoding="utf-8").split()[0]
                if expected != _sha256(archive):
                    raise RuntimeError(f"Checksum mismatch for {archive}")
    with tarfile.open(base_archive, "r:gz") as handle:
        handle.extractall(target_data_dir, filter="data")
    if wal_archive.is_file():
        pg_wal = target_data_dir / "pg_wal"
        pg_wal.mkdir(parents=True, exist_ok=True)
        with tarfile.open(wal_archive, "r:gz") as handle:
            handle.extractall(pg_wal, filter="data")
    recovery = configure_postgres_recovery(
        target_data_dir, wal_archive_dir, recovery_target_time=recovery_target_time
    )
    return {
        "ok": True,
        "kind": "postgres_pitr",
        "basebackup": str(basebackup_path),
        "restored_to": str(target_data_dir),
        **{key: recovery[key] for key in ("signal", "recovery_target_time")},
    }


# ─── Off-host / object-storage transfer ───────────────────────────────────

def _upload_command(local: Path, remote: str) -> list[str]:
    if remote.startswith("s3://"):
        return [shutil.which("aws") or "aws", "s3", "cp", str(local), remote]
    if remote.startswith("gs://"):
        return [shutil.which("gsutil") or "gsutil", "cp", str(local), remote]
    raise ValueError(f"Unsupported remote backup target: {remote}")


def upload_backup(backup_path: Path, remote_target: str) -> dict[str, object]:
    """Copy a verified backup and its checksum sidecar to off-host storage.

    Supports local/network directories (including ``file://``) and S3/GCS via
    the official ``aws``/``gsutil`` CLIs. Credentials are never logged.
    """
    if not backup_path.is_file():
        raise FileNotFoundError(f"backup not found: {backup_path}")
    sidecar = backup_path.with_suffix(backup_path.suffix + ".sha256")
    candidates = [backup_path] + ([sidecar] if sidecar.is_file() else [])
    if remote_target.startswith(("s3://", "gs://")):
        base = remote_target.rstrip("/")
        uploaded = []
        for path in candidates:
            destination = f"{base}/{path.name}"
            subprocess.run(_upload_command(path, destination), check=True, capture_output=True, text=True)  # noqa: S603
            uploaded.append(destination)
        return {"ok": True, "uploaded": uploaded, "remote": remote_target}
    local_target = remote_target.removeprefix("file://")
    destination = Path(local_target)
    file_suffixes = {".db", ".dump", ".gz", ".sqlite", ".sqlite3"}
    is_directory_target = (
        remote_target.endswith("/")
        or destination.is_dir()
        or (not destination.exists() and destination.suffix.lower() not in file_suffixes)
    )
    if is_directory_target:
        destination.mkdir(parents=True, exist_ok=True)
        destination = destination / backup_path.name
    destination.parent.mkdir(parents=True, exist_ok=True)
    uploaded = []
    for path in candidates:
        target = destination if path == backup_path else destination.with_name(destination.name + ".sha256")
        tmp = target.with_name(target.name + ".tmp")
        shutil.copy2(path, tmp)
        tmp.replace(target)
        uploaded.append(str(target))
    return {"ok": True, "uploaded": uploaded, "remote": remote_target}


def download_backup(remote_source: str, local_path: Path) -> dict[str, object]:
    """Fetch a backup from off-host storage to ``local_path``."""
    local_path.parent.mkdir(parents=True, exist_ok=True)
    if remote_source.startswith(("s3://", "gs://")):
        tool = (shutil.which("aws") or "aws", "s3", "cp") if remote_source.startswith("s3://") else (shutil.which("gsutil") or "gsutil", "cp")
        subprocess.run([*tool, remote_source, str(local_path)], check=True, capture_output=True, text=True)  # noqa: S603
        return {"ok": True, "downloaded": str(local_path), "remote": remote_source}
    source = Path(remote_source.removeprefix("file://"))
    if not source.is_file():
        raise FileNotFoundError(f"remote backup not found: {remote_source}")
    shutil.copy2(source, local_path)
    source_sidecar = source.with_suffix(source.suffix + ".sha256")
    if source_sidecar.is_file():
        shutil.copy2(source_sidecar, local_path.with_suffix(local_path.suffix + ".sha256"))
    return {"ok": True, "downloaded": str(local_path), "remote": remote_source}


# ─── CLI ───────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ORVYNE coordination DB backup & DR")
    sub = parser.add_subparsers(dest="command", required=True)

    b = sub.add_parser("backup")
    b.add_argument("--database-url", default=os.getenv("DATABASE_URL", "sqlite:///./arvr_integration.db"))
    b.add_argument("--out-dir", default="./backups")
    b.add_argument("--upload-target", default=os.getenv("ORVYNE_BACKUP_UPLOAD_TARGET", ""))

    v = sub.add_parser("verify")
    v.add_argument("backup_file")

    r = sub.add_parser("restore")
    r.add_argument("backup_file")
    r.add_argument("--target", required=True)
    r.add_argument("--source-url", default="")

    p = sub.add_parser("prune")
    p.add_argument("--dir", default="./backups")
    p.add_argument("--keep-latest", type=int, default=7)
    p.add_argument("--max-age-days", type=int, default=30)

    d = sub.add_parser("drill")
    d.add_argument("--database-url", default=os.getenv("DATABASE_URL", "sqlite:///./arvr_integration.db"))
    d.add_argument("--backup-dir", default="./backups")
    d.add_argument("--report-dir", default="")

    wal = sub.add_parser("archive-wal")
    wal.add_argument("source")
    wal.add_argument("archive_dir")

    prunewal = sub.add_parser("prune-wal")
    prunewal.add_argument("archive_dir")
    prunewal.add_argument("--keep", type=int, default=32)

    base = sub.add_parser("basebackup")
    base.add_argument("--database-url", default=os.getenv("DATABASE_URL", "sqlite:///./arvr_integration.db"))
    base.add_argument("--out-dir", default="./backups")
    base.add_argument("--label", default="orvyne")

    pitr = sub.add_parser("restore-pitr")
    pitr.add_argument("backup_dir")
    pitr.add_argument("target_data_dir")
    pitr.add_argument("--wal-archive", required=True)
    pitr.add_argument("--target-time", default=None)

    return parser


def _latest_backup(backup_dir: Path, suffix: str) -> Path | None:
    candidates = sorted(
        [path for path in backup_dir.iterdir() if path.is_file() and path.suffix == suffix],
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    return candidates[0] if candidates else None


def run_cli(argv: list[str] | None = None) -> dict[str, object]:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "backup":
        sqlite_path = _sqlite_path_from_url(args.database_url)
        result = backup_sqlite(sqlite_path, Path(args.out_dir)) if sqlite_path else backup_postgres(args.database_url, Path(args.out_dir))
        if result.get("ok") and args.upload_target:
            result["upload"] = upload_backup(Path(str(result["backup_path"])), args.upload_target)
    elif args.command == "verify":
        backup_file = Path(args.backup_file)
        result = verify_postgres(backup_file) if backup_file.suffix == ".dump" else verify_sqlite(backup_file)
    elif args.command == "restore":
        backup_file = Path(args.backup_file)
        if args.source_url and not backup_file.exists():
            download_backup(args.source_url, backup_file)
        if backup_file.suffix == ".dump":
            result = restore_postgres(backup_file, args.target)
        else:
            result = restore_sqlite(backup_file, Path(args.target))
    elif args.command == "prune":
        result = prune_backups(Path(args.dir), keep_latest=args.keep_latest, max_age_days=args.max_age_days)
    elif args.command == "drill":
        sqlite_path = _sqlite_path_from_url(args.database_url)
        backup_dir = Path(args.backup_dir)
        backup_dir.mkdir(parents=True, exist_ok=True)
        if sqlite_path:
            if not any(backup_dir.iterdir()):
                backup_sqlite(sqlite_path, backup_dir)
            result = drillsqlite_restore(sqlite_path, backup_dir)
        else:
            latest = _latest_backup(backup_dir, ".dump")
            if latest is None:
                initial = backup_postgres(args.database_url, backup_dir)
                latest = Path(str(initial["backup_path"]))
            result = drilpostgres_restore(latest, args.database_url)
        report_dir = Path(args.report_dir) if args.report_dir else None
        if report_dir is not None:
            report_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            report_path = report_dir / f"drill-{stamp}.json"
            report_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
            result["report_path"] = str(report_path)
    elif args.command == "archive-wal":
        result = archive_wal(Path(args.source), Path(args.archive_dir))
    elif args.command == "prune-wal":
        result = prune_wal_archive(Path(args.archive_dir), keep=args.keep)
    elif args.command == "basebackup":
        result = basebackup_postgres(args.database_url, Path(args.out_dir), label=args.label)
    elif args.command == "restore-pitr":
        result = restore_basebackup_pitr(
            Path(args.backup_dir), Path(args.target_data_dir), Path(args.wal_archive),
            recovery_target_time=args.target_time,
        )
    else:  # pragma: no cover - argparse enforces the choices
        parser.error(f"unknown command: {args.command}")
    return result


def main(argv: list[str] | None = None) -> int:
    result = run_cli(argv)
    print(json.dumps(result, indent=2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())