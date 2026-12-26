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
