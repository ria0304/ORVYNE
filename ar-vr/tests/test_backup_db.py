from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import backup_db


def test_sqlite_backup_verify_and_restore(tmp_path):
    src = tmp_path / "source.db"
    with sqlite3.connect(src) as conn:
        conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute("INSERT INTO items (name) VALUES ('lamp')")
        conn.commit()

    out_dir = tmp_path / "backups"
    info = backup_db.backup_sqlite(src, out_dir)
    assert info["ok"] is True
    assert info["integrity"] == "ok"
    assert info["table_count"] == 1

    restored = tmp_path / "restored.db"
    res = backup_db.restore_sqlite(Path(str(info["backup_path"])), restored)
    assert res["ok"] is True
    with sqlite3.connect(restored) as conn:
        rows = conn.execute("SELECT name FROM items").fetchall()
    assert rows == [("lamp",)]


class _Completed:
    def __init__(self, stdout: str = ""):
        self.stdout = stdout


def test_postgres_verify_reads_the_dump_toc(tmp_path, monkeypatch):
    dump = tmp_path / "orvyne.dump"
    dump.write_bytes(b"custom-format dump")
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return _Completed(stdout=";\n; Archive created\n1; 1259 16389 TABLE public users postgres\n2; 2604 16390 DEFAULT public users id\n")

    monkeypatch.setattr(backup_db.subprocess, "run", fake_run)
    info = backup_db.verify_postgres(dump)
    assert info["integrity"] == "ok"
    assert info["toc_entries"] == 2
    assert calls[0][1:] == ["--list", str(dump)]


def test_postgres_restore_uses_pg_restore_and_hides_credentials(tmp_path, monkeypatch):
    dump = tmp_path / "orvyne.dump"
    dump.write_bytes(b"custom-format dump")
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return _Completed(stdout="1; 1259 16389 TABLE public users postgres\n")

    monkeypatch.setattr(backup_db.subprocess, "run", fake_run)
    result = backup_db.restore_postgres(dump, "postgresql+psycopg2://user:secret@db:5432/orvyne")
    restore_call = calls[-1]
    assert "--no-owner" in restore_call
    assert "--dbname=postgresql://user:secret@db:5432/orvyne" in restore_call
    assert restore_call[-1] == str(dump)
    assert result["restored_to"] == "orvyne"
    assert "secret" not in repr(result)


def test_checksum_sidecar_mismatch_is_rejected(tmp_path):
    backup = tmp_path / "broken.db"
    backup.write_bytes(b"not the original bytes")
    backup.with_suffix(".db.sha256").write_text("deadbeef  broken.db\n", encoding="utf-8")
    try:
        backup_db._check_sidecar(backup)
    except RuntimeError as exc:
        assert "Checksum mismatch" in str(exc)
    else:
        raise AssertionError("expected a checksum mismatch")


def test_archive_wal_copies_only_completed_segments_with_checksums(tmp_path):
    wal_dir = tmp_path / "pg_wal"
    wal_dir.mkdir()
    segment = wal_dir / "000000010000000000000001"
    segment.write_bytes(b"wal-segment-1")
    history = wal_dir / "00000002.history"
    history.write_text("1\t0/1000000\tno recovery target specified\n", encoding="utf-8")
    (wal_dir / "000000010000000000000002.partial").write_bytes(b"incomplete")
    (wal_dir / "notes.txt").write_text("ignore", encoding="utf-8")

    archive = tmp_path / "wal_archive"
    result = backup_db.archive_wal(wal_dir, archive)

    assert result["ok"] is True
    assert result["archived"] == 2
    assert (archive / segment.name).read_bytes() == b"wal-segment-1"
    assert (archive / history.name).is_file()
    assert not (archive / "000000010000000000000002.partial").exists()
    sidecar = archive / (segment.name + ".sha256")
    assert sidecar.is_file()
    backup_db._check_sidecar(archive / segment.name)


def test_prune_wal_archive_keeps_newest_segments(tmp_path):
    archive = tmp_path / "wal_archive"
    archive.mkdir()
    for index in range(4):
        segment = archive / f"00000001000000000000000{index}"
        segment.write_bytes(f"wal-{index}".encode())
        segment.with_suffix(segment.suffix + ".sha256").write_text(
            f"{backup_db._sha256(segment)}  {segment.name}\n", encoding="utf-8"
        )
    result = backup_db.prune_wal_archive(archive, keep=2)
    assert result["removed"] == 2
    assert result["kept"] == 2


def test_upload_backup_to_local_directory_copies_sidecar(tmp_path):
    backup = tmp_path / "orvyne.db"
    backup.write_bytes(b"sqlite-backup")
    backup.with_suffix(".db.sha256").write_text(
        f"{backup_db._sha256(backup)}  {backup.name}\n", encoding="utf-8"
    )
    remote_dir = tmp_path / "offhost"
    result = backup_db.upload_backup(backup, str(remote_dir))
    assert result["ok"] is True
    assert (remote_dir / "orvyne.db").read_bytes() == b"sqlite-backup"
    assert (remote_dir / "orvyne.db.sha256").is_file()


def test_upload_backup_to_s3_uses_cli_and_preserves_checksum(tmp_path, monkeypatch):
    backup = tmp_path / "database.dump"
    backup.write_bytes(b"PGDMP")
    backup.with_suffix(".dump.sha256").write_text("abc  database.dump\n", encoding="utf-8")
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return _Completed(stdout="upload: ok")

    monkeypatch.setattr(backup_db.subprocess, "run", fake_run)
    monkeypatch.setattr(backup_db.shutil, "which", lambda name: f"/usr/bin/{name}")
    result = backup_db.upload_backup(backup, "s3://bucket/prefix")
    assert result["ok"] is True
    assert calls == [
        ["/usr/bin/aws", "s3", "cp", str(backup), "s3://bucket/prefix/database.dump"],
        ["/usr/bin/aws", "s3", "cp", str(backup.with_suffix(".dump.sha256")), "s3://bucket/prefix/database.dump.sha256"],
    ]


def test_basebackup_postgres_verifies_tar_archives(tmp_path, monkeypatch):
    import tarfile

    out_dir = tmp_path / "backups"
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        target = Path(argv[argv.index("-D") + 1])
        src = tmp_path / "base.txt"
        src.write_text("data", encoding="utf-8")
        with tarfile.open(target / "base.tar.gz", "w:gz") as handle:
            handle.add(src, arcname="PG_VERSION")
        with tarfile.open(target / "pg_wal.tar.gz", "w:gz") as handle:
            handle.add(src, arcname="000000010000000000000001")
        return _Completed()

    monkeypatch.setattr(backup_db.subprocess, "run", fake_run)
    result = backup_db.basebackup_postgres("postgresql+psycopg2://user:secret@db:5432/orvyne", out_dir)
    assert result["ok"] is True
    assert {item["name"] for item in result["files"]} == {"base.tar.gz", "pg_wal.tar.gz"}
    for item in result["files"]:
        archive = Path(result["backup_path"]) / item["name"]
        assert archive.with_suffix(archive.suffix + ".sha256").is_file()
    assert "--wal-method=stream" in calls[0]
    assert calls[0][-1] == "postgresql://user:secret@db:5432/orvyne"


def test_restore_basebackup_pitr_extracts_and_configures_recovery(tmp_path):
    import tarfile

    backup_dir = tmp_path / "base"
    backup_dir.mkdir()
    payload = tmp_path / "PG_VERSION"
    payload.write_text("16\n", encoding="utf-8")
    with tarfile.open(backup_dir / "base.tar.gz", "w:gz") as handle:
        handle.add(payload, arcname="PG_VERSION")
    with tarfile.open(backup_dir / "pg_wal.tar.gz", "w:gz") as handle:
        handle.add(payload, arcname="000000010000000000000001")
    for archive in (backup_dir / "base.tar.gz", backup_dir / "pg_wal.tar.gz"):
        archive.with_suffix(archive.suffix + ".sha256").write_text(
            f"{backup_db._sha256(archive)}  {archive.name}\n", encoding="utf-8"
        )
    wal_archive = tmp_path / "wal_archive"
    wal_archive.mkdir()
    target = tmp_path / "restored_data"

    result = backup_db.restore_basebackup_pitr(
        backup_dir, target, wal_archive, recovery_target_time="2026-12-30 12:00:00+00",
    )

    assert result["ok"] is True
    assert (target / "PG_VERSION").read_text(encoding="utf-8") == "16\n"
    assert (target / "pg_wal" / "000000010000000000000001").is_file()
    assert (target / "recovery.signal").is_file()
    auto_conf = (target / "postgresql.auto.conf").read_text(encoding="utf-8")
    assert "restore_command" in auto_conf
    assert str(wal_archive.resolve()) in auto_conf
    assert "recovery_target_time = '2026-12-30 12:00:00+00'" in auto_conf


def test_restore_basebackup_pitr_rejects_non_empty_target(tmp_path):
    backup_dir = tmp_path / "base"
    backup_dir.mkdir()
    wal_archive = tmp_path / "wal_archive"
    wal_archive.mkdir()
    target = tmp_path / "live_data"
    target.mkdir()
    (target / "keep").write_text("x", encoding="utf-8")
    try:
        backup_db.restore_basebackup_pitr(backup_dir, target, wal_archive)
    except RuntimeError as exc:
        assert "not empty" in str(exc)
    else:
        raise AssertionError("expected non-empty target rejection")


def test_cli_is_import_safe_and_restore_can_download_remote(tmp_path):
    assert hasattr(backup_db, "run_cli")
    sqlite_backup = tmp_path / "source.db"
    with sqlite3.connect(sqlite_backup) as conn:
        conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY)")
        conn.commit()
    remote_dir = tmp_path / "remote"
    backup_db.upload_backup(sqlite_backup, str(remote_dir))
    restored = tmp_path / "restored.db"
    staging = tmp_path / "staging" / "source.db"
    result = backup_db.run_cli([
        "restore", str(staging),
        "--target", str(restored),
        "--source-url", str(remote_dir / "source.db"),
    ])
    assert result["ok"] is True
    assert staging.is_file()
    assert restored.is_file()
