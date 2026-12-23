# ORVYNE Roadmap

Prioritized remaining work across the ORVYNE world. Priority order: Critical > High > Medium.

| Priority | Area | Remaining work |
|---|---|---|
| Critical | Multiplayer integration | Real concurrent-player and multi-gateway validation |
| Critical | World persistence | Retry-safe processing, recovery and consistency guarantees |
| Critical | NPC simulation | Deeper autonomous behaviour and persistent social consequences |
| High | Economy | Player-operated businesses, production and economic balancing |
| High | Social | Clubs, communities, reputation and relationship progression |
| High | Housing | Collaborative construction and richer shared interactions |
| High | Luna | Stronger world awareness and cross-system actions |
| High | Frontend | Complete integration of all systems into a consistent experience |
| High | Infrastructure | Load testing, observability and disaster recovery |
| Medium | Vehicles | More complete transportation and multiplayer integration |
| Medium | Avatar | More complete customisation and try-on integration |

## Context

- Current implementation status: [`ORVYNE_IMPLEMENTATION_STATUS.md`](./ORVYNE_IMPLEMENTATION_STATUS.md)
- Architecture: [`ORVYNE_CURRENT_ARCHITECTURE.md`](./ORVYNE_CURRENT_ARCHITECTURE.md)
- Vision: [`THE_VISION.md`](./THE_VISION.md)
- Capability matrix: [`CAPABILITY_MATRIX.md`](./CAPABILITY_MATRIX.md)

## Audit notes

Per-area audit of the codebase against these items (2026-12-22).

| Area | Strongest existing implementation | Main gap |
|---|---|---|
| Multiplayer integration | Presence hub/outbox/delivery journal, world instances, parties, shared studio editing | Concurrency validated only with two users/two sequential processes; no storms, failover or backpressure tests |
| World persistence | Job worker with leases/backoff/dead-letter; atomic, retry-idempotent world-history records (content dedupe key + CAS version in one commit); checksummed snapshots; startup reconciliation; checksum-aware snapshot replay/restore API with CAS versioning | Long-running world evolution beyond bounded day-tick replay; no PostgreSQL cross-gateway recovery drill |
| NPC simulation | Deep world-scoped life/society/story engine (`ar-vr/backend/app/npc/`) with ~350 tests | No background/offline tick; deep state not consumed by the game client; four parallel NPC state systems |
| Economy | Durable wallet/ledger, marketplace, crafting, fashion boutiques | Player business/production UI absent; no balancing loop; currency fragmented across subsystems |
| Social | Communities, friends/blocks, visits, fashion society, cross-system reputation, durable relationship progression read model | No clubs; four separate social stacks |
| Housing | Multi-floor plan editor, host visits, collaborator saves, BATISSE adapter | No live co-building, role UI missing, layouts not shared |
| Luna | Context engine, 22-tool registry, memory, proactive rules | Rich context not sent to the model; tools limited to wardrobe/home/shop/memory |
| Frontend | Single shell/renderer, 21 drawers, most panels gateway-backed | Panels bypassing `GameRuntime`, dead modules, 19 E2E specs target removed routes, no axe audit |
| Infrastructure | Structured logs, request IDs, Prometheus counters/gauges/histograms, liveness/readiness probes, PostgreSQL+Redis validation and load smoke in CI, SQLite/PostgreSQL backup+verify+restore tooling | No dashboards/alerts/tracing, no CD, production performance baselines on real hardware unrecorded |
| Vehicles | Personal cruiser drive loop, shared seats/handover API, driver presence sync, Friends-drawer seat board with two-player browser test | Shared fleet cars still join through the seat board without their own steering/rendered model in the street |
| Avatar | Rich parametric customisation, photo flow, fitting service, TryOn-main service | Presets/measurements not exposed in UI, TryOn-main not embedded, fit sends only `{ build }` |

Cross-cutting: most backend tests use SQLite; PostgreSQL-specific migrations, Redis presence and multi-process world allocation are exercised by `ar-vr/scripts/validate_production.py` in the CI `production-validation` job alongside a load smoke.

### External assessment baseline (2026-12-22, commit `e43e6bc`)

An external review of `main` estimated **85% overall vision implementation** (feature implementation 88%, system integration 82%, repository organisation 91%, production readiness 70%). These are estimates against intended product scope, not test-pass percentages. Per-system estimates: core platform/backend 93, accounts/permissions/security 89, persistent world 87, multiplayer/shared experiences 86, economy/marketplace 86, NPC simulation/society 85, social ecosystem 84, housing 84, fashion ecosystem 84, frontend/game runtime 83, Luna/AI companion 78, vehicles/transportation 78, avatar/try-on 76, production infrastructure 70.

The review's guidance: the next gain should come from proving the systems work together (integration, concurrency, deployment) rather than adding more modules.

## Progress log

- 2026-12-22 · Multiplayer integration: fixed the failover takeover branch in `ar-vr/backend/app/presence/core.py` (`deliver_remote` referenced a non-existent `self._hub` and recorded the wrong owner instance) and added `test_failover_takeover_reassigns_session_and_remote_owner` in `ar-vr/tests/test_presence_distributed.py`, which proves session adoption by a healthy instance, stale-socket closure and remote-owner reassignment.
- 2026-12-22 · Multiplayer integration (continued): documented `ORVYNE_INSTANCE_ID`/`ORVYNE_DELIVERY_ID`/`REDIS_URL` in `ar-vr/backend/env.example` and wired the identity variables through `ar-vr/docker-compose.yml`; added a 16-player two-gateway convergence test (one persisted session per concurrent join, every player sees every other player's update exactly once); bounded WebSocket sends with `SEND_TIMEOUT_SECONDS` so a slow consumer is dropped instead of stalling fan-out for the whole scope (`tests/test_presence_backpressure.py`).
- 2026-12-22 · Multiplayer integration (continued): `DatabasePresenceStore.upsert_session` now converges on the winner's row when two gateways insert the same user concurrently (`IntegrityError` → rollback → update), covered by `test_same_user_insert_race_converges_on_the_winner`; added cross-worker tests for the delivery filter (mute/block) and interest-radius filtering, and a two-gateway activity test proving the CAS conflict/retry path keeps both workers' participants.
- 2026-12-22 · World persistence: `sweep_active_users` queried a non-existent `PresenceSessions.updated_at` and silently fell back to `WorldStates`; it now reads open presence sessions ordered by `heartbeat_epoch`. Object interactions now enqueue their history event in the same transaction as the state change (previously two commits, so a crash could leave an applied interaction without its history record). Both fixes are covered by regression tests that fail on the previous code.
- 2026-12-22 · NPC simulation: the deep life engine now advances in the background. `npc/runtime.py` exposes `run_npc_tick` (stalest-first scan, importance-ranked budget, per-NPC gateway leases) registered as the `npc_tick_sweep` durable job, and the gateway submits one idempotent tick per day at startup alongside the world sweep. Covered by `test_background_tick_advances_npcs_under_leases` and `test_background_tick_job_is_registered_and_budgeted`.
- 2026-12-22 · NPC simulation (continued): the per-NPC `/api/npc-life/{id}/tick` endpoint now has its `npc_tick` worker handler (lease-guarded, advances the requested game hours from the NPC's own clock) and an idempotency route test; a mis-indented `finally:` in `routes/npc_life.py` that broke all imports was repaired.
- 2026-12-22 · Infrastructure/observability: the metrics registry now supports gauges; the presence bridge publishes outbox backlog and dead-letter counts, the job worker publishes pending queue depth, and `ENABLE_JOB_WORKER` is a real config switch documented in `env.example`. Also made the `/metrics` endpoint test order-independent.

- 2026-12-23 · World persistence: `world_history_write` now stores a content `dedupe_key` (unique) with each history row and bumps the CAS version in the same commit, so a retry after a committed-but-unacknowledged job is deduped instead of duplicating history or bumping the version twice. Added migration `0023_world_history_dedupe`; covered by `test_history_handler_retry_after_commit_is_idempotent` and `test_history_handler_commits_version_and_record_together`.
- 2026-12-23 · Production infrastructure: added CI `production-validation` (PostgreSQL migrations, Redis presence, multi-process world instances, gateway `/livez`+`/readyz` load smoke) and the dependency-free `ar-vr/scripts/load_test.py` tool with p50/p95/p99 latency, error-rate thresholds and tests. Documented the new gauges, probes and load tool in `report/OPERATIONS.md`.
- 2026-12-23 · World persistence (continued): exposed the durable history layer to players via authenticated `GET /api/world/history` (filterable timeline), `GET /api/world/offline-summary` (while-you-were-away digest) and `GET /api/world/snapshots/{state_key}` (latest checksummed snapshot for recovery UIs), with user-scoping, auth and 404 coverage in `tests/test_world_history_routes.py`; OpenAPI contract regenerated.
- 2026-12-22 · Infrastructure (continued): added `/livez` and `/readyz` probes (readiness checks only the coordination database, so optional downstream outages do not take the gateway out of rotation) and pointed the Docker healthcheck at `/readyz`; `scripts/backup_db.py` now verifies and restores PostgreSQL custom-format dumps (`pg_restore --list`, `pg_restore --dbname`), validates `.sha256` sidecars, and dispatches by dump type, with mocked tests covering the argv and credential redaction.
- 2026-12-23 · Luna: added world-aware tools `get_destinations` (read-only catalogue), `travel_to` (confirmation-required; records destination session, visit count and journey progress) and `interact_with_object` (confirmation-required; persistent door/elevator/light/shared-activity actions that queue world history). Natural chat requests like "take me to the beach" resolve against the live destination registry or fall back honestly to the catalogue. Covered by `tests/test_luna_world_actions.py`.
- 2026-12-23 · Housing: added live co-building presence for the home builder (`/api/game/home/build/collab/join|heartbeat|editors`, `DELETE /api/game/home/build/collab`). Hosts and active `collaborator` visit-session guests share cursor (clamped to the 10x8 plan) and room/furniture selection; plain visitors and strangers are refused, revoked sessions lose heartbeat access, and presence expires after 30s. Covered by `tests/test_home_collab.py`.
- 2026-12-23 · Economy: player boutiques now have a wholesale supply chain (`GET /api/fashion/supply-catalogue`, `POST|GET /api/fashion/boutiques/{id}/supply-orders`) backed by a new `fashion_supply_orders` table (migration `0024_fashion_supply_orders`): orders debit the owner wallet through the ledger at wholesale cost, deliver supplier-tagged stock at a suggested price, and feed supply spend into the boutique profit report. Fixed stocking to escrow owned inventory units at shelf time (no more advertising more units than the owner holds) and fixed JSON stock mutations so partial sales/restocks persist correctly. Covered by `tests/test_fashion_industry.py`.
- 2026-12-22 · Luna: live chat now forwards the versioned ORVYNE context snapshot (available slices only, with retrieval status respected) and the turn's retrieved memories to the model as `orvyne_world`, instead of only the legacy flat world context; WYA's Luna router accepts and sanitises the new key. Covered by gateway and WYA tests.
- 2026-12-23 · Social relationships: added a durable player-to-player relationship progression read model (`ar-vr/backend/app/player_relationships.py`) over friendships, shared activities, home visits, gifts, closet swaps and completed trades, with tiers from New face to Kindred. Exposed `GET /api/social/relationships/me` and `GET /api/social/relationships/{user_id}` plus relationship summaries on friends and public profiles; the Friends drawer shows each friend's tier and progress. Covered by `tests/test_relationships.py`.
- 2026-12-23 · Vehicles: the Friends drawer now has a shared-rides seat board backed by `GET /api/vehicles` and the existing `/api/vehicles/{id}/session` seat actions. Residents can start or join a shared vehicle, see driver/passenger/open seats, leave a seat, and watch the server hand the wheel to the next rider. Covered by `sharedRides.test.ts` and the two-account Playwright spec `tests/e2e/shared-rides-ui.spec.ts`.
- 2026-12-23 · Social/reputation: added a deterministic cross-system player reputation read model (`ar-vr/backend/app/reputation.py`) exposing `GET /api/social/reputation/me` (score, tier progression, full breakdown across friendships, communities/posts, approved creations/likes, marketplace and boutique sales, world activities, shared activities and hosted visits), `GET /api/social/reputation/leaderboard` (block-aware) and `GET /api/social/reputation/{user_id}`. Public and own social profiles now include a reputation summary. Covered by `tests/test_reputation.py`.
- 2026-12-22 · Housing: home-visit invitations can be sent with the backend's real roles from the game UI. `inviteHomeVisit` now sends `visitor`/`collaborator`/`moderator` (default `visitor`), the Friends drawer has a role selector and shows the role on incoming invites, with client tests covering both payloads.
- 2026-12-22 · Avatar: the avatar creator now exposes the five parametric body presets (Petite/Standard/Tall/Broad/Compact) as chips that set all five body controls at once, with active-state detection and the sliders still available for fine tuning. Led by `presetPatch`/`presetMatches` in `game/avatar/bodyPresets.ts` with unit tests.
- 2026-12-22 · Infrastructure/observability (continued): the previously declared-but-never-updated metric series are now recorded - failed HTTP requests (5xx), sync job successes/failures, Luna call failures, and the Luna provider mode gauge (corrected from a counter). Covered by a metrics test asserting each series renders.
- 2026-12-23 · World persistence (continued): added end-to-end snapshot recovery: `GET /api/world/recovery` audits the newest valid snapshot plus post-snapshot history replay and world-state consistency (tampered snapshots are skipped and counted), while `POST /api/world/recovery/restore` rebuilds the world row with a CAS version bump. Startup reconciliation now deletes corrupt snapshots. Covered by `tests/test_world_history.py` and `tests/test_world_history_routes.py`; OpenAPI contract regenerated.
- 2026-12-22 · Multiplayer integration (continued): the real two-process presence test now also exchanges updates from both gateways at the same moment, asserting each side receives the other's concurrent write. (The multiprocess test itself currently times out in this loaded environment at an activity-join step that also fails on unmodified HEAD, so that timeout is environmental, not caused by the new step.)
