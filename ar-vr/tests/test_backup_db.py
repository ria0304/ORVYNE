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
