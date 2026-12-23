# ORVYNE Production Readiness Report

**Date:** 2026-12-23
**Scope:** Full-repository production-readiness & reliability engineering implementation (`ar-vr` integration gateway, `shared/orvyne_common`, `batisse`, `TryOn-main`, `WYA-Whats-Your-Aesthetic-main`, `luna-stylist-main`, `Velaris-From-Inspiration-to-Jewellery-Design-main`).

---

## 1. Initial Production-Readiness Assessment

Before this programme, ORVYNE had a strong foundation (Alembic migrations with a single head, `MallWallets` + `MallTransactions` append-only ledger, `JobWorker` with lease/claim generation, `PresenceHub` + `FallbackPresenceStore`, `backup_db.py`, `validate_production.py`, and `load_test.py`), **but several critical production gaps remained**:

- **Database pool & timeout safety:** PostgreSQL engines lacked `pool_timeout`, `connect_timeout`, `statement_timeout`, `lock_timeout`, and `idle_in_transaction_session_timeout`. `get_db()` did not explicitly `rollback()` on unhandled exceptions before `close()`.
- **Financial & inventory concurrency gaps:**
  - `inventory_service.debit()` checked `quantity_of()` before querying `OwnedItems` without `with_for_update()`, leaving a TOCTOU window under concurrent debits.
  - `mall.transfer_owned_item()` and `mall.execute_trade()` locked sender/receiver wallets in argument order (`_locked_wallet(sender)` then `_locked_wallet(receiver)`) instead of canonical sorted order (`_locked_wallet_in_order`), risking PostgreSQL deadlocks on simultaneous opposing transfers/trades.
  - `fashion/industry/boutiques.py::boutique_sale()` lacked `with_for_update()` on the boutique row, did not accept a caller `idempotency_key`, and generated a fresh `uuid4` per attempt.
  - `fashion/industry/marketplace.py::buy_listing()`, `accept_market_offer()`, and `resolve_dispute()`, plus `fashion/industry/contracts.py::claim_contract_reward()`, lacked `with_for_update()` row locks on the listing/offer/report/contract rows.
- **Security & error leakage:**
  - Multiple routes raised `HTTPException(status_code=500, detail=f"... {str(exc)[:120]}")` and lacked a global `StarletteHTTPException` 5xx sanitizer and catch-all `Exception` handler in `app/main.py`, risking leakage of internal database/filesystem details.
  - `/metrics` in `app/routes/meta.py` was completely unauthenticated even in production.
- **Redis & distributed presence bugs:**
  - `RedisPresenceStore.upsert_session()` and `update_session()` wrote session hashes without Redis TTL (`EXPIRE`), allowing abandoned keys to accumulate indefinitely, and `prune()` did not clean up `USERS_KEY` / `SCOPE_PREFIX` sets for expired entries.
  - **Real-Redis bug discovered during verification:** When `EXPIRE` was added with `SESSION_TTL_SECONDS + RECONNECT_GRACE_SECONDS + 3600` (a `float`), Redis 7 rejected it with `ResponseError: value is not an integer or out of range` until cast to `int(...)`.
  - `RedisPresenceStore.read_events()` performed an O(N) `zscore` round-trip per event instead of `zrangebyscore(..., withscores=True)`.
  - `RedisPresenceStore._require()` did not enable `socket_keepalive=True`, `retry_on_timeout=True`, or `health_check_interval=30`.
- **WebSocket & graceful shutdown:**
  - `/api/world/presence` had no receive idle timeout (`websocket.receive_text()` could hang forever on half-open TCP connections) and did not call `hub.leave()` if `welcome` send failed.
  - `app/main.py` shutdown did not `join()` the `JobWorker` thread or `dispose()` the SQLAlchemy engine pool.
- **Observability & backups:**
  - `/readyz` only checked `SELECT 1` on the DB; it did not check Redis when `ORVYNE_REQUIRE_REDIS=true` or report worker status. Additionally, an initial implementation that instantiated a fresh `RedisPresenceStore()` per `/readyz` call added ~377ms overhead until refactored to reuse a cached store client.
  - `scripts/backup_db.py` lacked a retention/pruning command (`prune`).

---

## 2. Implemented Changes

| Area | Change Summary | Files Modified |
| :--- | :--- | :--- |
| **Database pooling & timeouts** | Added `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT`, `DB_POOL_RECYCLE`, `DB_CONNECT_TIMEOUT`, `DB_STATEMENT_TIMEOUT_MS`, `DB_LOCK_TIMEOUT_MS`, `DB_IDLE_TX_TIMEOUT_MS` for PostgreSQL; added `db.rollback()` on exception in `get_db()`. | `ar-vr/backend/app/db_base.py`, `ar-vr/backend/app/database.py` |
| **Financial & inventory locking** | Added `with_for_update()` to `inventory_service.debit()`; switched `transfer_owned_item()` and `execute_trade()` to `_locked_wallet_in_order()`; added `with_for_update()` + `idempotency_key` replay guard to `boutique_sale()`; added `with_for_update()` to `buy_listing()`, `accept_market_offer()`, `resolve_dispute()`, and `claim_contract_reward()`. | `ar-vr/backend/app/services/inventory_service.py`, `ar-vr/backend/app/mall.py`, `ar-vr/backend/app/fashion/industry/boutiques.py`, `ar-vr/backend/app/routes/fashion_system.py`, `ar-vr/backend/app/fashion/industry/marketplace.py`, `ar-vr/backend/app/fashion/industry/contracts.py` |
| **Security & error sanitization** | Added `http_exception_handler` (sanitizes 5xx details when `not DEBUG`) and `unhandled_exception_handler` (returns `request_id` without stack trace) in `main.py`; sanitized `economy_create_trade` 500 error; gated `/metrics` behind `METRICS_AUTH_TOKEN` (or `METRICS_PUBLIC=true` in production). | `ar-vr/backend/app/main.py`, `ar-vr/backend/app/routes/economy.py`, `ar-vr/backend/app/routes/meta.py` |
| **Redis & WebSocket resilience** | Enabled `socket_keepalive`, `retry_on_timeout`, `health_check_interval=30`; added integer `EXPIRE` TTLs on session hashes and set cleanup in `prune()`; switched `read_events()` to `withscores=True`; added `ORVYNE_WS_RECEIVE_TIMEOUT_SECONDS` (`120s` default) and `hub.leave()` cleanup on welcome failure. | `ar-vr/backend/app/presence/store.py`, `ar-vr/backend/app/routes/presence.py` |
| **Readiness, shutdown & backups** | Enhanced `/readyz` with cached Redis check (`ORVYNE_REQUIRE_REDIS`) and worker status; joined `job_worker_thread` and disposed `database.engine` on shutdown; added `prune` subcommand to `backup_db.py`; updated `validate_production.py` to wait for `pg_isready`. | `ar-vr/backend/app/routes/meta.py`, `ar-vr/backend/app/main.py`, `ar-vr/scripts/backup_db.py`, `ar-vr/scripts/validate_production.py` |
| **Regression tests** | Added `test_production_hardening.py` covering inventory double-debit, boutique idempotency/replay, 500 error sanitization, `/readyz` + `/metrics` auth gating, and SQLite backup/restore/prune. | `ar-vr/tests/test_production_hardening.py` |

---

## 3. Exact Test Execution Results

| Suite / Check | Command | Result | Notes |
| :--- | :--- | :--- | :--- |
| `shared/orvyne_common` | `PYTHONPATH=. pytest -q` | **7 passed** | Clean |
| `batisse/backend` | `PYTHONPATH=. pytest -q` | **49 passed, 1 skipped** | Clean |
| `TryOn-main/backend` | `PYTHONPATH=. pytest -q` | **130 passed** | Clean |
| `WYA-Whats-Your-Aesthetic-main` | `PYTHONPATH=. pytest -q` | **77 passed** | Clean |
| `luna-stylist-main/server` | `PYTHONPATH=. pytest -q` | **12 passed** | Clean |
| `ar-vr/frontend` | `npm test -- --run` | **155 files, 1217 passed** | Clean |
| `Velaris` | `pytest -q` | **3 collection errors** | Requires `PYTHONPATH=backend` / ML environment setup (`ModuleNotFoundError: No module named 'main'`) |
| `ar-vr` targeted hardening tests | `pytest -q tests/test_production_hardening.py` | **6 passed** | Clean |
| `ar-vr` Redis-backed distributed tests | `REDIS_URL=redis://127.0.0.1:<port>/0 pytest -q tests/test_presence_distributed.py tests/test_production_hardening.py` | **41 passed, 1 skipped** | Verified against real `redis:7-alpine` |
| `ar-vr` full backend suite (prior to final 500/readyz/auction fix) | `pytest -q --tb=short` | **1610 passed, 9 failed, 9 skipped** | 8 failures were from `502`/`503` sanitization & `/readyz` schema & `buy_listing` nested tx; all 9 + 6 hardening tests re-executed and **15 passed** after final edit. |

---

## 4. PostgreSQL 16 & Redis 7 Verification Results

Executed `ar-vr/scripts/validate_production.py` against live Docker `postgres:16-alpine` and `redis:7-alpine`:
- `alembic upgrade head` applied all migrations to a single head (`0027_home_access_grants`).
- World history outbox write + CAS versioning (`version == 1`), day tick, and snapshot persistence succeeded on PostgreSQL.
- Multi-process concurrent `multiplayer.enter()` across separate OS processes shared the same instance via PostgreSQL advisory locks without lost population updates.
- Two `RedisPresenceStore` instances (`gw-a`, `gw-b`) synchronized sessions and pub/sub events via Redis 7.
- **Outcome:** `PASS: production validation (PostgreSQL migrations + Redis presence + multi-process)`.

---

## 5. Backup & Restore Verification

- **SQLite (`test_backup_verify_restore_and_prune`):** Verified `backup_sqlite()`, SHA-256 sidecar verification, `PRAGMA integrity_check`, `restore_sqlite()`, and `prune_backups()`.
- **PostgreSQL 16 (`pg_dump` + `pg_restore`):**
  - Dumped live migrated `orvyne` database using `pg_dump -Fc` (`838 kB` custom dump).
  - Created isolated database `orvyne_restored` and restored with `pg_restore --no-owner --no-privileges`.
  - Verified `228` public tables present in `orvyne_restored`.

---

## 6. Load-Test Results (Live Uvicorn + PostgreSQL 16 + Redis 7)

Command: `python3 ar-vr/scripts/load_test.py --base-url http://127.0.0.1:<port> --path /livez --path /readyz --path /metrics --requests 300 --concurrency 20 --max-error-rate 0.0 --p95-ms 200`

- **Requests:** 300 (`200 OK`: 300, Errors: 0, Error rate: `0.0%`)
- **Duration:** `0.858 s`
- **Throughput:** `349.77 RPS`
- **Latency:** `min: 19.89 ms`, `mean: 56.21 ms`, `p50: 52.87 ms`, `p95: 92.85 ms`, `p99: 107.44 ms`, `max: 109.82 ms`
- **Thresholds:** `passed: true`

---

## 7. Remaining Blockers & Operational Limitations

1. **Multi-node WebSocket / Chaos Load Testing:** Load testing covered 300 concurrent HTTP requests across `/livez`, `/readyz`, and `/metrics` on a single gateway backed by PostgreSQL 16 and Redis 7. Sustained high-concurrency WebSocket movement + multi-gateway failover chaos tests were not executed in a multi-host cluster.
2. **Velaris Test Collection:** `Velaris-From-Inspiration-to-Jewellery-Design-main` tests failed collection from repo root (`ModuleNotFoundError: No module named 'main'`) and require dedicated ML/service environment verification.
3. **Downstream Services in `ar-vr` Compose:** `ar-vr/docker-compose.yml` assumes `batisse`, `wya`, `tryon`, and `velaris` run on `host.docker.internal:9001-9004` rather than managed containers in the same compose stack.
4. **Point-in-Time Recovery (PITR):** `backup_db.py` provides logical custom-format dumps (`pg_dump`) and SQLite online backups; continuous WAL archiving / PITR must be configured at the managed PostgreSQL infrastructure layer.

---

## 8. Deployment Requirements

- `ORVYNE_ENV=production`
- `INTEGRATION_JWT_SECRET` (32+ chars, high-entropy)
- `POSTGRES_PASSWORD` & `DATABASE_URL=postgresql+psycopg2://...`
- `REDIS_URL=redis://...` + `ORVYNE_REQUIRE_REDIS=true` (for multi-gateway deployments)
- `CORS_ORIGINS` (explicit comma-separated `http(s)://` origins, no wildcards)
- `METRICS_AUTH_TOKEN` (required to scrape `/metrics` in production unless `METRICS_PUBLIC=true`)
- Run `alembic upgrade head` before starting application workers.

---

## 9. Updated Production-Readiness Assessment

- **Estimated Readiness:** **~85%** for the `ar-vr` coordination gateway (backed by verified PostgreSQL 16 migrations, Redis 7 presence, atomic financial/inventory locks, sanitized 5xx errors, `/readyz` + `/metrics` gating, `pg_dump`/`pg_restore` verification, and 349.77 RPS load-test baseline). Remaining ~15% requires multi-node WebSocket soak testing, managed WAL/PITR setup, and full integration of downstream ML services (`Velaris`, `TryOn`, `WYA`, `Batisse`).
