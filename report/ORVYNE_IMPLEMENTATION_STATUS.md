# ORVYNE Implementation Status

**Environment**: local workspace, Python 3.14.4, Node 22.22.1, gateway `:8001`, frontend `:5173` (dev) / `:4173` (preview), BATISSE `:9001`, WYA `:9002`, TryOn `:9003`, VELARIS `:9004`.
**Repository**: local monorepo. No remote services, deployments or GitHub operations are verified from this workspace.
**Last recorded verification**: 2026-12-23.

## Current status

| Area | State | Evidence |
|---|---|---|
| Gateway API | Green | Last full run: **1565 passed, 9 skipped** (1574 total) in 310.57s; current collection: 1586 tests |
| Frontend unit tests | Green | Vitest: **1199 passed in 151 files** |
| Frontend types + build | Green | `tsc --noEmit` passed; `npm run build` passed (chunk size warnings) |
| Python lint + types | Green | `ruff check ..` clean repo-wide; `mypy` clean (267 source files) |
| OpenAPI contract | Green | `scripts/export_openapi.py` produced **708 paths / 797 ops**; contract file regenerated |
| Creation likes | Green | New `POST /api/creations/{creation_id}/like`, idempotent per user, self-like rejected (400), unauthorized access (403); tests in `tests/test_creation_studio.py` (16 passed) |
| Gateway liveness/readiness probes | Green | New `/livez` and `/readyz` routes (database-only readiness); OpenAPI updated (708 paths / 797 ops) |
| Destination-local clock | Green | Destination registry supplies timezone offsets; local time shifts per destination instead of always using the global clock; `tests/test_game_clock.py` 5 passed |
| World history dedupe | Green | Retry-safe `world_state_history.dedupe_key` (migration `0023_world_history_dedupe`); `tests/test_world_history.py` 11 passed |
| Snapshot recovery | Green | `GET /api/world/recovery` + `POST /api/world/recovery/restore` replay valid snapshots and history with CAS restore; now also recovers the active world event, not just environment fields; corrupt snapshots skipped/pruned; `tests/test_world_history.py` (17) + `test_world_history_routes.py` (5) = 22 passed |
| Continuous history maintenance | Green | Daily game-day job runs retention, version closing, corrupt-snapshot pruning and snapshot retention; tick loop submits it idempotently; `tests/test_world_history.py` + `test_world_tick_loop.py` 24 passed |
| Multi-week world recovery drill | Green | 14-day anchored evolution writes/queues history, snapshots, corrupts the live row and restores the exact environment through replay; `tests/test_world_history.py` 21 passed, simulation/route regressions 23 passed |
| Multiplayer lease failover | Green | Heartbeats/state renew gateway leases; orphaned instance leases are recovered by CAS on enter/startup; party members prefer the same public instance; `tests/test_multiplayer_instances.py` 23 passed |
| NPC population sweep | Green | Bounded multi-batch daily tick pages through due NPCs with leases, heap ranking and time caps; `tests/test_npc_runtime.py` 32 passed |
| NPC society in background tick | Green | Daily hook now advances career, money, family, study, home and NPC-owned businesses under the population lease; `tests/test_npc_runtime.py` 33 passed, NPC society/life suites 117 passed |
| NPC relationship milestones | Green | Durable kind transitions (friend/close friend/rival/enemy) recorded once per change, capped and exposed in the social network; `tests/test_npc_life.py` 62 passed |
| NPC business patronage | Green | Players spend ORV at NPC-owned businesses; credits move to the NPC mall wallet, business reputation/patronage and owner relationship update, idempotent replay; `tests/test_npc_life_routes.py` 18 passed |
| NPC business shopping loop | Green | Funded NPC business owners buy stock from player boutiques in the daily sweep, lease-guarded once per day, with owner/partner payouts and business stock/history updates; `tests/test_npc_player_economy.py` + NPC/fashion regression suites 74 passed |
| NPC emergent partnerships | Green | Mutually warm NPC business owners are paired into formal partnerships during the daily sweep under dual leases; `tests/test_npc_society.py` + NPC player-economy/runtime suites 91 passed |
| NPC business directory UI | Green (unit/type/lint) | Shop drawer lists NPC businesses with reputation, stock, wallet and patronage totals and supports 1–500 ORV patronage via typed gateway methods; `tests/test_npc_life_routes.py` 19 passed, `npcBusiness.test.ts` 2 passed, `tsc --noEmit` passed |
| Persistent NPC bond UI | Green (unit/type/lint) | Friends panel reads server bonds/milestones and writes real NPC interactions via `/api/npc-life/social-bonds`; `tests/test_npc_life_routes.py` 20 passed, `npcBonds.test.ts` 2 passed, 38 targeted frontend tests passed, `tsc --noEmit` passed |
| Home co-building presence | Green | Live cursor/selection co-editing for a home build (`/api/game/home/build/collab/*`), host/collaborator permission checks; `tests/test_home_collab.py` 4 passed |
| Social reputation | Green | New `/api/social/reputation` endpoints (leaderboard, me, by user); leaderboard uses bounded grouped queries; tiers expose economic perks; `tests/test_reputation.py` 5 passed |
| Reputation economy perks | Green | Boutique wholesale catalogue gates premium SKUs by reputation tier and applies tier wholesale discounts; `tests/test_fashion_industry.py` 21 passed |
| Relationship progression | Green | Durable player-to-player tiers and breakdown (`/api/social/relationships/me`, `/{user_id}`), surfaced on friends/public profiles and in the Friends drawer; `tests/test_relationships.py` 3 passed |
| Shared rides seat board | Green (unit/type/lint) | Friends-drawer shared vehicle seat UI wired to `GET /api/vehicles` + session actions; `sharedRides.test.ts` 5 passed; two-account E2E spec added (not run locally) |
| Fashion industry stock escrow | Green | Boutique stock now escrows owned units before stocking and removes zero-qty rows on sale; `tests/test_fashion_industry.py` 22 passed |
| Shared boutique ownership | Green | Owner-managed partners with revenue shares, partner operating permissions and per-sale wallet splits (`POST/DELETE /api/fashion/boutiques/{id}/partners`, migration `0025_boutique_partners`); boutique suites 50 passed + migration heads 2 passed |
| Economy health audit | Green | Admin `GET /api/economy/health` reports money supply, concentration, ledger flows, marketplace/boutique volume, wash-transfer pairs, price outliers and alerts; economic-event dedupe is now keyed by natural tokens/details; `tests/test_economy_health.py` 3 passed |
| Luna business awareness | Green | `GET /api/fashion/boutiques/mine` plus read-only `get_reputation` and `get_my_businesses` Luna tools; chat routes reputation/business questions; targeted Luna + fashion API suites 42 passed, Luna tool/chat suites 26 passed |
| Luna NPC economy tools | Green | Read-only `get_npc_businesses` plus confirmation-required `patronize_npc_business`, with chat routing for directory and support requests; `place_furniture` schema matches its handler; targeted Luna suites 43 passed |
| Luna vehicle tools | Green | Read-only `get_vehicle` exposes personal cruiser + shared fleet state; confirmed `set_vehicle_seat` enters/leaves a shared vehicle; `tests/test_luna_world_actions.py` 15 passed |
| Boutique business UI | Green (unit/type/lint) | Shop drawer lists owned/partnered boutiques; owners add/remove partner shares and order wholesale stock; operators edit pricing/hours and hire staff with roster display; `fashionApi`/gateway methods typed; `boutiqueBusiness.test.ts` 5 passed, `npcBusiness.test.ts` 2 passed, runtime tests 34 passed, `tsc --noEmit` passed |
| Community events and levels | Green | Community progress (XP/level/tier from members, posts, events) plus owner/moderator event creation and member join/leave/cancel with capacity and visibility rules; migration `0026_community_event_owner`; `tests/test_communities.py` 20 passed + migration heads 2 passed |
| Community events UI | Green (unit/type/lint) | Creator panel shows community level/XP and creates/joins/leaves/cancels events via typed gateway methods; `tsc --noEmit` passed, targeted Vitest 39 passed |
| Body measurements UI | Green (unit/type/lint) | Avatar creator accepts validated tape measurements; fitting drawer loads/saves the shared body profile, applies presets, edits bust/waist/hip and can push them onto the shared 3D avatar spec; saved measurements feed `/api/tryon/fit` unless overridden; `bodyMeasurements.test.ts` 5 passed, `tsc --noEmit` passed |
| Avatar creator undo/redo | Green (unit/type/lint) | Bounded 30-step undo/redo across every creator edit with redo-branch invalidation; `avatarHistory.test.ts` 3 passed, 8 targeted frontend tests passed, `tsc --noEmit` passed |
| Avatar face detail | Green (unit/type/lint) | Cheek/jaw tone swatches and jaw-definition toggle in the creator; backend canonicalises and preserves optional cheek/jaw fields; cheek/jaw meshes default to the chosen skin tone; `test_avatar_generation.py` 18 passed, 30 avatar frontend tests passed, `tsc --noEmit` passed |
| Standing home access | Green | Host-managed visitor/collaborator/moderator grants survive sessions and drive home access, build editing and co-build presence; revocable by host or guest (`/api/social/home-grants`, migration `0027_home_access_grants`); `tests/test_home_visit_access.py` 16 passed + home/migration suites 12 passed |
| Subproject suites | Partially green | WYA 76, BATISSE backend 49 (+1 skipped), BATISSE frontend 11, Luna Stylist 12, shared 7, TryOn 130; VELARIS blocked at the live-ML test (16 passed before the suite stopped) |
| Luna / AI regressions | Green | Luna/AI subset: 217 passed; Luna/NPC subset: 30 passed |
| Targeted E2E | Previously recorded | Smoke suite: 10 passed; `sso-home` 9, `account-recovery` 2, `account-security` 1, `creator-lifecycle` 1, `complete-player-journey` 1, `careers` 1, `home-visit` 1 (not rerun in this verification) |
| Full E2E suite | Partially verified | Playwright full suite: **112 passed, 21 failed, 6 skipped, 7 did not run** (48.8m); TryOn/VELARIS were not started for this run |
| Redis presence transport | Unverified locally | Database outbox is the verified transport; the Redis adapter is selected only while its broker answers a ping, and a working broker is wrapped in a fallback that degrades to the database on outage and recovers afterwards |
| Mobile / physical devices | Not tested | No device-lab or phone runs recorded |
| Performance budgets | Specified, not proven | Budget specs exist, but no mid-range-hardware frame-rate, draw-call or asset-size baseline is recorded |
| Migration chain | Green | Full Alembic upgrade from an empty database succeeds and creates the expected world/fashion/community/home/NPC tables; `tests/test_migration_heads.py` 3 passed |
| Container build validation | CI job added | Compose config validated locally; CI builds gateway and frontend images from the `ar-vr` context (no publishing) |
| Production recovery drill | CI job extended | `validate_production.py` now expires an instance lease and asserts gateway B takes ownership after gateway A crashes |
| Deployment / CD | Not implemented | No image publishing or staged deploy exists |

The durable history behind this table lives in [`CHANGELOG.md`](./CHANGELOG.md) (dated entries, newest first).

## Vision vs. verified reality

The product intent is one continuous personal world, not a SaaS dashboard or a menu of service panels (see [`THE_VISION.md`](../THE_VISION.md)). The implementation has the world shell, gateway and service adapters in place, but "it runs" is not the same as "it is a game". Before that claim is fair, the following gates are open:

1. **Performance on mid-range hardware** — frame-rate budgets, draw calls, GPU/CPU cost and asset sizes measured on a representative phone and laptop, with regressions tracked.
2. **Mobile testing** — touch controls, small-screen layout, orientation, and thermal/battery behaviour on real devices.
3. **Entry-path stability** — verified for the smoke suite (destinations, multiplayer, presence and home-visit journeys all reach the world and pass); a full-suite nightly verdict is still the long-term arbiter.
4. **Full-suite confidence** — CI now runs a smoke suite on pull requests and the full E2E suite nightly; the nightly has not yet been observed green locally.

Feature work is secondary to those gates until they are green.

## Known gaps

- UI register → title can still be slow while services are cold (the smoke suite passes on a warm harness; the full suite remains the arbiter).
- Redis presence is exercised only where a broker is available (CI); local runs use the database outbox. Selection now requires a ping, and a broker outage after selection falls back to the database (`FallbackPresenceStore`) and recovers on the next successful probe; the Redis adapter's own contract test still needs a real broker.
- Downstream WYA/TryOn/VELARIS flows require those services to be running; unavailable services are reported honestly rather than faked.
- Sign-in has per-IP rate limits and per-account lockout (5 failures in 15 minutes locks that account for 15 minutes). Signed-in password change revokes every other session. Settings lists devices and sessions, marks the current device, and can sign out one device or all other devices.
- Account recovery is implemented end to end (single-use expiring tokens, session revocation, audit events) and tested with a fake mail transport. Real email delivery needs `SMTP_HOST`/`SMTP_FROM` (and credentials) configured; without them the endpoint honestly answers 503. Real SMTP delivery was not verified here.
- Multiplayer is partial: presence, social state and shared editing work; full movement sync between every scene is incomplete.
- Avatar generation is parametric/photo-derived, not photogrammetry; VELARIS trained classifiers and live model providers are optional upgrades.
- VELARIS is not fully verified locally: its suite stops at `test_ml_health_flags`, which requires live ML models.
- The eight cross-phase scenarios are automated against the gateway HTTP/DB layer (`ar-vr/tests/test_eight_scenarios.py`); full-browser equivalents are covered piecewise by targeted Playwright specs, not as one eight-scenario browser run.

## Related reports

- [`ORVYNE_CURRENT_ARCHITECTURE.md`](./ORVYNE_CURRENT_ARCHITECTURE.md) — how the gateway, services and frontend fit together.
- [`CHANGELOG.md`](./CHANGELOG.md) — dated historical entries with counts and commit hashes.
