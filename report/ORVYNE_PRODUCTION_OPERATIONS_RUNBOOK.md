# ORVYNE Production Operations Runbook

## 1. Deployment & Startup Sequence

1. **Validate environment variables** before starting containers:
   - `ORVYNE_ENV=production`
   - `INTEGRATION_JWT_SECRET` (>= 32 random characters)
   - `DATABASE_URL=postgresql+psycopg2://orvyne:<password>@<host>:5432/orvyne`
   - `REDIS_URL=redis://<host>:6379/0` and `ORVYNE_REQUIRE_REDIS=true`
   - `CORS_ORIGINS=https://app.orvyne.example`
   - `METRICS_AUTH_TOKEN=<secret>`
   - Unique `ORVYNE_INSTANCE_ID` and `ORVYNE_DELIVERY_ID` per gateway replica.
2. **Apply database migrations** (single Alembic head):
   ```bash
   cd ar-vr/backend && alembic upgrade head
   ```
3. **Start services** (`ar-vr/docker-compose.yml` with `--profile redis` if using compose Redis):
   ```bash
   docker compose --profile redis up -d
   ```
4. **Verify readiness**:
   - `GET /livez` -> `200 {"status": "ok"}`
   - `GET /readyz` -> `200 {"status": "ok", "database": "ok", "redis": "ok", "worker": "running"}`
   - `GET /api/health` -> Inspects coordination DB and downstream services (`batisse`, `wya`, `tryon`, `velaris`).

---

## 2. Health Monitoring & Metrics

- **Liveness (`/livez`):** Process is up. Restart container if failing.
- **Readiness (`/readyz`):** Returns `503` if PostgreSQL is unreachable or if `ORVYNE_REQUIRE_REDIS=true` and Redis is unreachable. Load balancers must remove unready instances from rotation.
- **Metrics (`/metrics`):** Prometheus format. Pass `Authorization: Bearer $METRICS_AUTH_TOKEN` (or `X-Metrics-Token`).
- **Key DB pool & timeout env vars:**
  - `DB_POOL_SIZE` (default `10`), `DB_MAX_OVERFLOW` (default `20`), `DB_POOL_TIMEOUT` (default `10`s)
  - `DB_STATEMENT_TIMEOUT_MS` (default `15000`), `DB_LOCK_TIMEOUT_MS` (default `5000`), `DB_IDLE_TX_TIMEOUT_MS` (default `30000`)

---

## 3. Backup, Verification, Retention & Restore

### Automated Backup
```bash
python3 ar-vr/scripts/backup_db.py backup --database-url "$DATABASE_URL" --out-dir /var/backups/orvyne
```
Produces a timestamped `.dump` (PostgreSQL custom format) or `.db` (SQLite online backup) plus a `.sha256` sidecar and verifies integrity immediately.

### Verify Existing Backup
```bash
python3 ar-vr/scripts/backup_db.py verify /var/backups/orvyne/orvyne-pg-YYYYMMDDTHHMMSSZ.dump
```

### Prune Old Backups
```bash
python3 ar-vr/scripts/backup_db.py prune --dir /var/backups/orvyne --keep-latest 7 --max-age-days 30
```

### Restore to Isolated / Target Database
```bash
createdb -U orvyne orvyne_restored
python3 ar-vr/scripts/backup_db.py restore /var/backups/orvyne/orvyne-pg-YYYYMMDDTHHMMSSZ.dump \
  --target "postgresql://orvyne:<password>@<host>:5432/orvyne_restored"
```
**Post-restore checks:**
- Verify table count and `alembic_version` row.
- Run `GET /readyz` and spot-check `mall_wallets` / `mall_transactions` balances.

---

## 4. Incident Response & Recovery

- **Redis Outage:**
  - If `ORVYNE_REQUIRE_REDIS=false`, `FallbackPresenceStore` degrades to `DatabasePresenceStore` automatically and recovers when Redis returns.
  - If `ORVYNE_REQUIRE_REDIS=true`, `/readyz` returns `503` until Redis is restored.
- **Database Lock / Pool Exhaustion:**
  - `DB_LOCK_TIMEOUT_MS=5000` and `DB_STATEMENT_TIMEOUT_MS=15000` prevent indefinite query pileups; check PostgreSQL `pg_stat_activity` for long-running queries.
- **Stuck Background Jobs / Dead Letters:**
  - Expired job leases are automatically reclaimed by `recover_expired_jobs()`.
  - Inspect `jobs` table where `status IN ('failed', 'dead_letter')` and replay via `job_worker.retry_dead_letter(db, job_id)`.
- **Deployment Rollback:**
  1. Drain traffic via `/readyz` or stop new gateway containers.
  2. Roll back container image to the previous release tag.
  3. Only run `alembic downgrade -1` if the migration is backward-incompatible and verified safe; otherwise prefer forward-fix migrations.
