"""Production-readiness regression tests for Stage A, B, and C hardening."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient

from app import database, mall
from app.fashion import industry
from app.fashion.common import FashionSystemError
from app.main import app
from app.services import inventory_service
from fashion_support import grant_item, make_account, seed_wallet


def test_inventory_debit_cannot_double_spend(db_session):
    db = db_session
    make_account(db, "u1")
    grant_item(db, "u1", "mall:jacket", category="top", quantity=1)
    assert inventory_service.debit(db, "u1", "mall:jacket", 1) is True
    assert inventory_service.debit(db, "u1", "mall:jacket", 1) is False
    assert inventory_service.quantity_of(db, "u1", "mall:jacket") == 0


def test_boutique_sale_idempotency_and_stock_guard(db_session):
    db = db_session
    make_account(db, "owner")
    make_account(db, "buyer")
    grant_item(db, "owner", "mall:silk-dress", category="top", quantity=1)
    seed_wallet(db, "buyer", 500)
    seed_wallet(db, "owner", 100)

    btq = industry.open_boutique(db, "owner", name="Atelier", kind="luxury", destination_id="luxury-shopping-avenue")
    industry.stock_boutique(db, "owner", btq["boutique_id"], item_id="mall:silk-dress", name="Silk Dress", price=100)

    buyer_before = mall.get_wallet(db, "buyer")["credits"]
    owner_before = mall.get_wallet(db, "owner")["credits"]
    first = industry.boutique_sale(
        db, "buyer", btq["boutique_id"], "mall:silk-dress", qty=1, idempotency_key="sale-key-1"
    )
    assert first.get("replayed") is not True
    assert mall.get_wallet(db, "buyer")["credits"] == buyer_before - 100
    assert mall.get_wallet(db, "owner")["credits"] == owner_before + 100

    # Retrying with the same idempotency key when item is now out of stock or already sold
    # must not double-charge.
    with pytest.raises(FashionSystemError):
        industry.boutique_sale(
            db, "buyer", btq["boutique_id"], "mall:silk-dress", qty=1, idempotency_key="sale-key-1"
        )
    assert mall.get_wallet(db, "buyer")["credits"] == buyer_before - 100


def test_boutique_sale_idempotency_replays_when_stock_remains(db_session):
    db = db_session
    make_account(db, "owner2")
    make_account(db, "buyer2")
    seed_wallet(db, "owner2", 1000)
    seed_wallet(db, "buyer2", 1000)

    btq = industry.open_boutique(db, "owner2", name="Atelier 2", kind="luxury", destination_id="luxury-shopping-avenue")
    industry.place_supply_order(db, "owner2", btq["boutique_id"], sku="silk-top", qty=2)

    first = industry.boutique_sale(
        db, "buyer2", btq["boutique_id"], "supply:silk-top", qty=1, idempotency_key="idem-1"
    )
    paid = first["paid"]
    credits_after_first = mall.get_wallet(db, "buyer2")["credits"]

    replay = industry.boutique_sale(
        db, "buyer2", btq["boutique_id"], "supply:silk-top", qty=1, idempotency_key="idem-1"
    )
    assert replay.get("replayed") is True
    assert replay["paid"] == paid
    assert mall.get_wallet(db, "buyer2")["credits"] == credits_after_first


def test_500_errors_do_not_leak_internal_details():
    test_router = APIRouter()

    @test_router.get("/__test_boom_http")
    def _boom_http():
        from fastapi import HTTPException
        raise HTTPException(status_code=500, detail="DB password=secret failed")

    @test_router.get("/__test_boom_exc")
    def _boom_exc():
        raise RuntimeError("sensitive internal stack detail")

    app.include_router(test_router)
    client = TestClient(app, raise_server_exceptions=False)

    r1 = client.get("/__test_boom_http")
    assert r1.status_code == 500
    assert r1.json()["detail"] == "Internal server error"
    assert "secret" not in r1.text
    assert r1.json().get("request_id")

    r2 = client.get("/__test_boom_exc")
    assert r2.status_code == 500
    assert r2.json()["detail"] == "Internal server error"
    assert "sensitive" not in r2.text
    assert r2.json().get("request_id")


def test_metrics_auth_gating_and_readyz(monkeypatch):
    client = TestClient(app)

    # /readyz reports database and dependency states
    ready = client.get("/readyz")
    assert ready.status_code == 200
    body = ready.json()
    assert body["database"] == "ok"
    assert "redis" in body
    assert "worker" in body

    # /metrics gated when METRICS_AUTH_TOKEN is configured
    monkeypatch.setenv("METRICS_AUTH_TOKEN", "top-secret-metrics-token")
    unauth = client.get("/metrics")
    assert unauth.status_code == 401
    auth = client.get("/metrics", headers={"Authorization": "Bearer top-secret-metrics-token"})
    assert auth.status_code == 200
    assert "orvyne_" in auth.text or "http_" in auth.text or len(auth.text) > 0


def test_backup_verify_restore_and_prune(tmp_path: Path):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import backup_db

    src_db = tmp_path / "source.db"
    import sqlite3
    with sqlite3.connect(src_db) as conn:
        conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, val TEXT)")
        conn.execute("INSERT INTO t (val) VALUES ('ok')")
        conn.commit()

    out_dir = tmp_path / "backups"
    res = backup_db.backup_sqlite(src_db, out_dir)
    assert res["ok"] is True
    assert res["integrity"] == "ok"

    backup_file = Path(res["backup_path"])
    restored = tmp_path / "restored.db"
    r_res = backup_db.restore_sqlite(backup_file, restored)
    assert r_res["ok"] is True
    with sqlite3.connect(restored) as conn:
        row = conn.execute("SELECT val FROM t WHERE id = 1").fetchone()
        assert row == ("ok",)

    # Create an old backup and verify prune keeps latest
    old_db = out_dir / "old-20200101T000000Z.db"
    old_db.write_bytes(backup_file.read_bytes())
    os.utime(old_db, (1577836800, 1577836800))
    p_res = backup_db.prune_backups(out_dir, keep_latest=1, max_age_days=30)
    assert p_res["removed"] == 1
    assert p_res["kept"] == 1
    assert not old_db.exists()
    assert backup_file.exists()
