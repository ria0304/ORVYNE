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
| World persistence | Job worker with leases/backoff/dead-letter; world-history outbox with CAS versioning and snapshots | At-least-once handler execution side effects, outbox atomicity, snapshot replay, no Postgres migration coverage in CI |
| NPC simulation | Deep world-scoped life/society/story engine (`ar-vr/backend/app/npc/`) with ~350 tests | No background/offline tick; deep state not consumed by the game client; four parallel NPC state systems |
| Economy | Durable wallet/ledger, marketplace, crafting, fashion boutiques | Player business/production UI absent; no balancing loop; currency fragmented across subsystems |
| Social | Communities, friends/blocks, visits, fashion society | No clubs, no player reputation, binary friend relationships, four separate social stacks |
| Housing | Multi-floor plan editor, host visits, collaborator saves, BATISSE adapter | No live co-building, role UI missing, layouts not shared |
| Luna | Context engine, 22-tool registry, memory, proactive rules | Rich context not sent to the model; tools limited to wardrobe/home/shop/memory |
| Frontend | Single shell/renderer, 21 drawers, most panels gateway-backed | Panels bypassing `GameRuntime`, dead modules, 19 E2E specs target removed routes, no axe audit |
| Infrastructure | Structured logs, request IDs, Prometheus text metrics, durable outbox recovery | No load tooling/baselines, no dashboards/alerts/tracing, Postgres backup/restore unverified, no CD, no Playwright in CI |
| Vehicles | Personal cruiser drive loop, shared seats/handover API, driver presence sync | No passenger/seat UI, only the car model is rendered, no two-player car browser test |
| Avatar | Rich parametric customisation, photo flow, fitting service, TryOn-main service | Presets/measurements not exposed in UI, TryOn-main not embedded, fit sends only `{ build }` |

Cross-cutting: automated backend runs use SQLite; PostgreSQL-specific behaviour is only exercised by the manual `ar-vr/scripts/validate_production.py`, which CI never runs.

### External assessment baseline (2026-12-22, commit `e43e6bc`)

An external review of `main` estimated **85% overall vision implementation** (feature implementation 88%, system integration 82%, repository organisation 91%, production readiness 70%). These are estimates against intended product scope, not test-pass percentages. Per-system estimates: core platform/backend 93, accounts/permissions/security 89, persistent world 87, multiplayer/shared experiences 86, economy/marketplace 86, NPC simulation/society 85, social ecosystem 84, housing 84, fashion ecosystem 84, frontend/game runtime 83, Luna/AI companion 78, vehicles/transportation 78, avatar/try-on 76, production infrastructure 70.

The review's guidance: the next gain should come from proving the systems work together (integration, concurrency, deployment) rather than adding more modules.

## Progress log

- 2026-12-22 · Multiplayer integration: fixed the failover takeover branch in `ar-vr/backend/app/presence/core.py` (`deliver_remote` referenced a non-existent `self._hub` and recorded the wrong owner instance) and added `test_failover_takeover_reassigns_session_and_remote_owner` in `ar-vr/tests/test_presence_distributed.py`, which proves session adoption by a healthy instance, stale-socket closure and remote-owner reassignment.
- 2026-12-22 · Multiplayer integration (continued): documented `ORVYNE_INSTANCE_ID`/`ORVYNE_DELIVERY_ID`/`REDIS_URL` in `ar-vr/backend/env.example` and wired the identity variables through `ar-vr/docker-compose.yml`; added a 16-player two-gateway convergence test (one persisted session per concurrent join, every player sees every other player's update exactly once); bounded WebSocket sends with `SEND_TIMEOUT_SECONDS` so a slow consumer is dropped instead of stalling fan-out for the whole scope (`tests/test_presence_backpressure.py`).
- 2026-12-22 · Multiplayer integration (continued): `DatabasePresenceStore.upsert_session` now converges on the winner's row when two gateways insert the same user concurrently (`IntegrityError` → rollback → update), covered by `test_same_user_insert_race_converges_on_the_winner`; added cross-worker tests for the delivery filter (mute/block) and interest-radius filtering, and a two-gateway activity test proving the CAS conflict/retry path keeps both workers' participants.
- 2026-12-22 · World persistence: `sweep_active_users` queried a non-existent `PresenceSessions.updated_at` and silently fell back to `WorldStates`; it now reads open presence sessions ordered by `heartbeat_epoch`. Object interactions now enqueue their history event in the same transaction as the state change (previously two commits, so a crash could leave an applied interaction without its history record). Both fixes are covered by regression tests that fail on the previous code.
- 2026-12-22 · NPC simulation: the deep life engine now advances in the background. `npc/runtime.py` exposes `run_npc_tick` (stalest-first scan, importance-ranked budget, per-NPC gateway leases) registered as the `npc_tick_sweep` durable job, and the gateway submits one idempotent tick per day at startup alongside the world sweep. Covered by `test_background_tick_advances_npcs_under_leases` and `test_background_tick_job_is_registered_and_budgeted`.
