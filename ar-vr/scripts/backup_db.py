#!/usr/bin/env python3
"""Backup, verify, and restore ORVYNE coordination databases (SQLite or PostgreSQL)."""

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


def _postgres_url(database_url: str) -> str:
    return database_url.replace("postgresql+psycopg2://", "postgresql://", 1)


def backup_postgres(database_url: str, dest_dir: Path) -> dict[str, object]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = dest_dir / f"orvyne-pg-{stamp}.dump"
    clean_url = _postgres_url(database_url)
    # Fixed argv built locally, no shell: the database URL is an operator-supplied config value.
    subprocess.run(  # noqa: S603
        [shutil.which("pg_dump") or "pg_dump", "--format=custom", f"--file={target}", clean_url],
        check=True,
    )
    checksum = _sha256(target)
    (target.with_suffix(".dump.sha256")).write_text(f"{checksum}  {target.name}\n", encoding="utf-8")
    verified = verify_postgres(target)
    return {"ok": True, "kind": "postgres", "backup_path": str(target), "sha256": checksum, **verified}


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


def restore_postgres(backup_file: Path, target_url: str) -> dict[str, object]:
    verify_postgres(backup_file)
    clean_url = _postgres_url(target_url)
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


def main() -> int:
    parser = argparse.ArgumentParser(description="ORVYNE coordination DB backup & restore")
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

    args = parser.parse_args()
    if args.command == "backup":
        sqlite_path = _sqlite_path_from_url(args.database_url)
        result = backup_sqlite(sqlite_path, Path(args.out_dir)) if sqlite_path else backup_postgres(args.database_url, Path(args.out_dir))
    elif args.command == "verify":
        backup_file = Path(args.backup_file)
        result = verify_postgres(backup_file) if backup_file.suffix == ".dump" else verify_sqlite(backup_file)
    elif args.command == "prune":
        result = prune_backups(Path(args.dir), keep_latest=args.keep_latest, max_age_days=args.max_age_days)
    else:
        backup_file = Path(args.backup_file)
        if backup_file.suffix == ".dump":
            result = restore_postgres(backup_file, args.target)
        else:
            result = restore_sqlite(backup_file, Path(args.target))

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
