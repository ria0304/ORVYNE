# ORVYNE Changelog

Historical dated status entries, newest first, preserved from `ORVYNE_IMPLEMENTATION_STATUS.md`. Counts, commit hashes and failure notes are snapshots from their date, not current claims. Paths named in older entries may refer to files that have since been retired. See `ORVYNE_IMPLEMENTATION_STATUS.md` for the current state.

---

## 2026-12-23 (avatar face detail + skin-tone fix)

### What changed
- **Cheek and jaw controls** - the creator now exposes cheek/jaw tint swatches and a jaw-definition toggle, stored in the optional face-detail fields.
- **Skin-tone fix** - cheek and jaw meshes now default to the avatar's chosen skin colour instead of a fixed pale tone, so darker skin tones render correctly.
- **Server persistence** - `canonical_manual_spec` now canonicalises optional `cheek_color`, `jaw_definition` and `jaw_color`, preserves them across later saves, and ignores invalid values.

### Verification
- `PYTHONPATH=ar-vr/backend python -m pytest ar-vr/tests/test_avatar_generation.py -q` -> 18 passed.
- `npx vitest run src/lib/avatar.test.ts src/lib/avatarModel.test.ts` -> 30 passed.
- `npx tsc --noEmit` passed; ESLint no errors.

---

## 2026-12-23 (avatar creator undo/redo)

### What changed
- **Undo/redo for every creator edit** - sliders, presets, face changes, tape measurements, photo-flow applies and palette picks share one bounded 30-step history.
- **Redo branch invalidation** - making a new edit after undoing drops the stale redo path.
- **Pure history core** - `lib/avatarHistory.ts` handles record/undo/redo with Vitest coverage instead of embedding the stack in the component.

### Verification
- `npx vitest run src/lib/avatarHistory.test.ts src/lib/bodyMeasurements.test.ts` -> 8 passed.
- `npx tsc --noEmit` passed.
- `npx eslint` on changed files clean.

---

## 2026-12-23 (tape measurements in the avatar creator)

### What changed
- **Measurements while creating** - the avatar creator now has optional bust/waist/hip/shoulder/inseam inputs. Valid values fold into the same height/build/shoulder/leg controls as the sliders; blanks are ignored and out-of-range values are rejected with a clear message.
- **Saved colours are respected** - a manual avatar now seeds its palette from the saved primary/secondary colours instead of ignoring them.
- **Shared validation** - `TAPE_ZONES` and `tapeMeasurementPatch` live in `lib/bodyMeasurements.ts` with Vitest coverage.

### Verification
- `npx vitest run src/lib/bodyMeasurements.test.ts` -> 5 passed.
- `npx tsc --noEmit` passed.
- `npx eslint` on the changed files clean.

---

## 2026-12-23 (measurements applied to the 3D avatar)

### What changed
- **One body, two views** - the Body Measurements panel can apply saved tape measurements to the shared 3D avatar instead of leaving them only in fit reports.
- **Approximate mapping** - `bodySpecPatchFromMeasurements` converts height/bust/waist/hip/shoulder/inseam into the existing height/build/shoulder/leg controls, clamped to the avatar's supported ranges.
- **Persisted spec** - applying saves the resulting `AvatarModelSpec` through the identity gateway and dispatches the live avatar update.

### Verification
- `npx vitest run src/lib/bodyMeasurements.test.ts src/game/runtime/gameRuntime.test.ts` -> 38 passed.
- `npx tsc --noEmit` passed.
- ESLint reports only one pre-existing hook warning in `WardrobePanel`.

---

## 2026-12-23 (multi-week world evolution drill)

### What changed
- **Injectable simulation clock** - `WorldSimulation` accepts an explicit `now` for deterministic drills while production still uses the real clock.
- **14-day evolution drill** - a test advances two weeks of game time, runs every queued world-history job, snapshots the environment, deliberately corrupts the live world row, then restores from snapshot+history and asserts the exact weather/season/time and a consistent recovery report.

### Verification
- `python -m pytest ar-vr/tests/test_world_history.py -q` -> 21 passed.
- `python -m pytest ar-vr/tests/test_world_simulation.py ar-vr/tests/test_world_tick_loop.py ar-vr/tests/test_world_history_routes.py -q` -> 23 passed.

---

## 2026-12-23 (Luna vehicle tools)

### What changed
- **Fleet awareness** - read-only `get_vehicle` returns the personal cruiser state and shared vehicle sessions with driver, occupants, seats and parking state.
- **Confirmed seat changes** - `set_vehicle_seat` enters or exits a shared vehicle only after confirmation; the server still decides the seat and promotes the next driver on exit.
- **Chat routing** - shared-ride / "who is driving" questions resolve to the read-only tool.

### Verification
- `python -m pytest ar-vr/tests/test_luna_world_actions.py -q` -> 15 passed.
- `ruff check` on changed backend and test files clean.

---

## 2026-12-23 (Luna NPC business chat routing)

### What changed
- **Directory questions** - "what businesses are open?" and similar requests route to the read-only `get_npc_businesses` tool.
- **Support requests** - "support Juno's shop with 50 ORV" parses the known NPC and amount (1-500, default 25) and stages `patronize_npc_business`, which still requires confirmation before credits move.

### Verification
- `python -m pytest ar-vr/tests/test_luna_world_actions.py -q` -> 14 passed.
- `python -m pytest ar-vr/tests/test_luna_chat_actions.py ar-vr/tests/test_luna_tools.py -q` -> 29 passed.
- `ruff check` on the changed module and test file clean.

---

## 2026-12-23 (production gateway-recovery drill)

### What changed
- **Crash recovery is exercised against production transports** - `scripts/validate_production.py` now expires the gateway lease on a live world instance and asserts a second gateway recovers ownership through `recover_orphaned_instances`.
- Runs inside the existing PostgreSQL + Redis `production-validation` CI job next to migration, history CAS, scheduler, multi-process allocation and presence checks.

### Verification
- `ruff check ar-vr/scripts/validate_production.py` clean.
- The drill itself runs in CI against PostgreSQL/Redis (not re-run locally in this environment).

---

## 2026-12-23 (party instance co-location)

### What changed
- **Parties arrive together** - when a player enters a public destination, instance allocation now prefers the instance already holding another member of their active party, provided it has capacity.
- **Safe fallback** - the preference only applies to public instances without an owner; if the preferred instance is full or gone, normal least-populated allocation continues.
- **Event trail** - joining through party preference records a `party_joined` instance event.

### Verification
- `python -m pytest ar-vr/tests/test_multiplayer_instances.py -q` -> 23 passed.
- `ruff check` on the changed module and test file clean.

---

## 2026-12-23 (persistent NPC bond UI)

### What changed
- **Real bonds replace device-local counters** - the Friends panel loads the player's relationship tier, trust/affection, interaction count and milestones for the Lane roster from `GET /api/npc-life/social-bonds`, a bounded bulk read of persisted NPC state.
- **Hang out is a real interaction** - the button calls the NPC interaction endpoint, which records the player relationship, memory and emotions; the panel then refreshes the bond display.
- **Typed client surface** - `npcLifeApi`/`GameGateway` expose `loadNpcSocialBonds` and `npcLifeInteract`; `lib/npcBonds.ts` owns heart/tier/milestone presentation.

### Verification
- `python -m pytest ar-vr/tests/test_npc_life_routes.py -q` -> 20 passed.
- `npx tsc --noEmit` passed.
- `npx vitest run src/lib/npcBonds.test.ts src/lib/npcBusiness.test.ts src/game/runtime/gameRuntime.test.ts` -> 38 passed.
- ESLint reports only one pre-existing hook warning in `WardrobePanel`.

---

## 2026-12-23 (continuous world-history maintenance)

### What changed
- **Daily retention job** - the world tick loop now submits `world_history_maintenance` once per game day with a game-day idempotency key, alongside the NPC and world sweeps.
- **Same safe reconciliation** - the handler runs the existing startup pass: prune history past retention, close unresolved version rows, delete corrupt snapshots and enforce per-key snapshot retention.
- **No startup-only drift** - a gateway that stays up for weeks keeps its durable history bounded instead of waiting for a restart.

### Verification
- `python -m pytest ar-vr/tests/test_world_history.py ar-vr/tests/test_world_tick_loop.py -q` -> 24 passed.
- `ruff check` on changed backend and test files clean.

---

## 2026-12-23 (container build validation)

### What changed
- **CI image builds** - a new `container-build` job validates `docker compose config -q` and builds both `ar-vr/backend/Dockerfile` and `ar-vr/frontend/Dockerfile` from the real `ar-vr` build context. Images are built, not published.
- **Compose check** - the required `POSTGRES_PASSWORD` and 32+ character `INTEGRATION_JWT_SECRET` are supplied as CI-only values so compose validation cannot silently skip interpolation errors.

### Verification
- `POSTGRES_PASSWORD=... INTEGRATION_JWT_SECRET=... docker compose config -q` passed locally in `ar-vr/`.
- Full image builds were not run locally (no BuildKit/`--check` in this environment); the CI job performs them.

---

## 2026-12-23 (Luna NPC economy tools)

### What changed
- **NPC business awareness** - Luna has a read-only `get_npc_businesses` tool over the NPC business directory (owner, kind, reputation, stock, wallet and patronage totals).
- **Confirmed patronage** - `patronize_npc_business` is confirmation-required: Luna stages the ORV amount, and nothing moves until the player supplies the single-use confirmation token.
- **Furniture schema fix** - `place_furniture` accepted single-item `id`, `product_id` and `item_id` in its handler but not its closed input schema; the schema now declares them so valid placements are no longer rejected as unknown input.

### Verification
- `python -m pytest ar-vr/tests/test_luna_world_actions.py ar-vr/tests/test_luna_tools.py -q` -> 36 passed.
- `ruff check` on changed backend and test files clean.

---

## 2026-12-23 (boutique pricing and staff UI)

### What changed
- **Pricing and hours** - boutique owners and partners can set the price multiplier (0.5x-3x) and opening/closing hours from the business panel.
- **Staff roster** - the panel lists employees and can hire an assistant, stylist, manager, tailor or security member at a chosen daily salary.
- **Typed client surface** - `fashionApi`/`GameGateway` expose `setBoutiquePricing` and `hireBoutiqueStaff`; `lib/boutiqueBusiness.ts` validates the multiplier.

### Verification
- `npx tsc --noEmit` passed.
- `npx vitest run src/lib/boutiqueBusiness.test.ts src/lib/npcBusiness.test.ts src/game/runtime/gameRuntime.test.ts` -> 41 passed.
- `npx eslint` on changed files clean apart from one pre-existing hook warning in `WardrobePanel`.

---

## 2026-12-23 (NPC business directory UI)

### What changed
- **Directory endpoint** - `GET /api/npc-life/businesses` lists NPC-owned businesses (owner, kind, reputation, stock, shop ORV wallet, patronage totals, patron count) with text filtering and a bounded scan.
- **Shop drawer panel** - players browse NPC businesses and support one with 1-500 ORV. Patronage is idempotent, updates the business/relationship server-side, and the list refreshes after each contribution.
- **Typed client surface** - `npcLifeApi` and `GameGateway` expose `npcBusinesses`/`patronizeNpcBusiness`; `lib/npcBusiness.ts` validates amounts and formats the summary.

### Verification
- `python -m pytest ar-vr/tests/test_npc_life_routes.py -q` -> 19 passed.
- `npx tsc --noEmit` passed.
- `npx vitest run src/lib/npcBusiness.test.ts src/lib/boutiqueBusiness.test.ts src/game/runtime/gameRuntime.test.ts` -> 40 passed.
- `ruff check` on changed backend and test files clean; ESLint has only one pre-existing hook warning in `WardrobePanel`.

---

## 2026-12-23 (emergent NPC business partnerships)

### What changed
- **Relationships become business structure** - after the population sweep, NPC business owners with mutual trust/affection at or above the threshold are paired into formal partnerships, persisted in both business records.
- **Lease-guarded pair changes** - both NPCs must be leased by the acting gateway; existing partners and one-sided relationships are skipped. Each pairing commits separately and failures are isolated.
- **Bounded** - `ORVYNE_NPC_PARTNERSHIP_LIMIT` (default 2) caps new partnerships per sweep.

### Verification
- `python -m pytest ar-vr/tests/test_npc_society.py ar-vr/tests/test_npc_player_economy.py ar-vr/tests/test_npc_runtime.py -q` -> 91 passed.
- `ruff check` on changed backend and test files clean.

---

## 2026-12-23 (NPC business shopping loop)

### What changed
- **NPC demand for player boutiques** - after the daily population tick, funded NPC business owners buy one in-stock piece from a player boutique, paying from the ORV wallet players filled through patronage. No credits are minted.
- **Bounded and lease-guarded** - `ORVYNE_NPC_SHOPPING_LIMIT` (default 5) caps purchases per sweep; each NPC shops at most once per game day and only while holding its simulation lease.
- **Shared-ownership aware** - the purchase uses the same owner/partner payout split as player sales, records a boutique sale, and updates the NPC business's stock, ORV spend and history.
- **Atomic settlement** - `boutiques.npc_purchase` validates affordability and receiver limits before moving credits, and callers commit wallet, boutique and NPC state together.

### Verification
- `python -m pytest ar-vr/tests/test_npc_runtime.py ar-vr/tests/test_npc_player_economy.py ar-vr/tests/test_npc_life_routes.py ar-vr/tests/test_fashion_industry.py -q` -> 74 passed.
- `ruff check` on changed backend and test files clean.

---

## 2026-12-23 (boutique wholesale UI)

### What changed
- **Wholesale in the business panel** - owned boutiques now show the live supply catalogue (cost and tier gate per SKU), a quantity field and recent supply orders. Ordering delivers stock and reports the paid total and reputation discount.
- **Typed client surface** - `fashionApi`/`GameGateway` expose `loadSupplyCatalogue`, `placeSupplyOrder` and `loadSupplyOrders`; `lib/boutiqueBusiness.ts` validates 1-50 unit quantities.

### Verification
- `npx tsc --noEmit` passed.
- `npx vitest run src/lib/boutiqueBusiness.test.ts` -> 4 passed.
- `npx eslint` on changed files clean apart from one pre-existing hook warning in `WardrobePanel`.

---

## 2026-12-23 (NPC business patronage)

### What changed
- **Player ORV enters NPC businesses** - `POST /api/npc-life/{npc_id}/business/patronize` transfers 1-500 credits from the player to the NPC owner's durable mall wallet. No credits are minted; the NPC wallet is created at zero rather than with the usual 300-credit allocation.
- **Business and relationship effects** - the NPC business records ORV revenue, cumulative patronage and higher reputation; the owner gains a positive relationship event and a memory naming the patron.
- **Replay-safe** - a client idempotency key (or the game day by default) scopes the ledger key, so retries replay the original transfer without double-charging or double-counting business revenue.

### Verification
- `python -m pytest ar-vr/tests/test_npc_life_routes.py -q` -> 18 passed.
- `ruff check` on the new module, route and test file clean.
- OpenAPI regenerated: 699 paths / 785 operations.

---

## 2026-12-23 (migration chain application test)

### What changed
- **Migrations are executed, not just resolved** - `tests/test_migration_heads.py` now upgrades a fresh temporary SQLite database to `head` through Alembic and inspects the result. It asserts tables from the persistent world, fashion supply, community events, home-access grants and NPC life state are present.
- This complements the single-head test and the PostgreSQL `production-validation` CI job by catching a broken revision locally before deployment.

### Verification
- `python -m pytest ar-vr/tests/test_migration_heads.py -q` -> 3 passed.

---

## 2026-12-23 (NPC relationship milestones)

### What changed
- **Durable milestones** - each NPC relationship now stores kind transitions (`friend`, `close_friend`, `rival`, `enemy`) with the day and triggering event, capped at 20 entries. The raw event history stays bounded separately.
- **No duplicates** - a milestone is written only when the derived kind actually changes; repeated events at the same kind do not append.
- **Decay included** - neglected relationships that drift back to a colder kind record a "drifted with time" milestone.
- **Read surface** - the relationship network includes the latest three milestones per person, and `relationships.relationship_milestones(state, other_id)` returns the full list.

### Verification
- `python -m pytest ar-vr/tests/test_npc_life.py -q` -> 62 passed.
- `ruff check` on the changed module and test file clean.

---

## 2026-12-23 (community events UI)

### What changed
- **Progress and events in the panel** - the creator/community detail now shows community level, tier, XP, next threshold and member/post/event counts.
- **Event controls** - owners/moderators create events with title, kind, start time and optional capacity; members join or leave; moderators cancel. Every action refreshes the detail from the gateway.
- **Typed client surface** - `socialApi`/`GameGateway` expose `getCommunityProgress`, `listCommunityEvents`, `createCommunityEvent`, `joinCommunityEvent`, `leaveCommunityEvent` and `cancelCommunityEvent`.

### Verification
- `npx tsc --noEmit` passed.
- `npx vitest run src/lib/communities.test.ts src/game/runtime/gameRuntime.test.ts` -> 39 passed.
- `npx eslint` on changed files reports only three pre-existing hook-dependency warnings in `CreatorPanel`.

---

## 2026-12-23 (saved body measurements feed fit reports)

### What changed
- **One body for fitting** - `POST /api/tryon/fit` now reads the player's saved `FashionBodyProfile` bust/waist/hip when the request has no explicit measurements. The body-measurements panel therefore changes the fit report the fitting room shows.
- **Explicit request wins** - measurements sent on the request (top-level or under `avatar.body`) still take precedence, so previews and tests can judge a hypothetical body.

### Verification
- `python -m pytest ar-vr/tests/test_fashion_ecosystem.py -q` -> 22 passed.
- `ruff check` on the changed route and test file clean.

---

## 2026-12-23 (standing home-access grants)

### What changed
- **Durable shared-property permissions** - new `home_access_grants` table (migration `0027_home_access_grants`) lets a host grant a neighbour `visitor`, `collaborator` or `moderator` access that survives restarts and does not need a fresh invite.
- **API** - `GET /api/social/home-grants` (given/received), `POST /api/social/home-grants` (host grants or updates), `DELETE /api/social/home-grants/{id}` (host or guest revokes). Grants notify the other side and respect blocks.
- **Integration** - standing grants feed the shared visit context (strongest of grant/session role), home starter access, home-build read/write permissions, furniture permissions and live co-building presence. Explicit grants outrank policy defaults; blocks still deny access.

### Verification
- `python -m pytest ar-vr/tests/test_home_visit_access.py -q` -> 16 passed.
- `python -m pytest ar-vr/tests/test_home_collab.py ar-vr/tests/test_home_build_visits.py ar-vr/tests/test_migration_heads.py -q` -> 12 passed.
- `ruff check` on changed backend, migration and test files clean.
- OpenAPI regenerated: 694 paths / 779 operations.

---

## 2026-12-23 (NPC society in the background sweep)

### What changed
- **Daily society hook** - `run_npc_tick` now passes `npc_society.society_day` into leased simulation. Background NPCs advance career shifts, wages and living costs, savings/debt, study, family, home upkeep, local market conditions and NPC-owned business operations, not just needs, goals and habits.
- **Idempotent per day** - society settlement keeps its existing `last_society_day` guard, so a retried or overlapping tick does not double-pay wages or expenses.

### Verification
- `python -m pytest ar-vr/tests/test_npc_runtime.py -q` -> 33 passed.
- `python -m pytest ar-vr/tests/test_npc_society.py ar-vr/tests/test_npc_life.py -q` -> 117 passed.
- `ruff check` on changed backend and test files clean.

---

## 2026-12-23 (body measurements UI)

### What changed
- **Measurements panel** - the fitting drawer now shows the shared body profile (shape, avatar type, preset, version and every derived measurement) and lets players edit bust, waist and hip in centimetres.
- **Presets and persistence** - backend body presets can be applied in one tap; edits save through `PUT /api/fashion/body`, so fitting, styling and other body-aware systems read the same profile.
- **Typed client surface** - `fashionApi`/`GameGateway` expose `loadBodyProfile`, `updateBodyProfile` and `loadBodyPresets`; `lib/bodyMeasurements.ts` validates 40-220 cm inputs and builds sparse patches.

### Verification
- `npx vitest run src/lib/bodyMeasurements.test.ts` -> 3 passed.
- `npx tsc --noEmit` passed.
- `npx eslint` on changed files clean apart from one pre-existing hook warning in `WardrobePanel`.

---

## 2026-12-23 (community events and levels)

### What changed
- **Community progression** - `GET /api/communities/{id}/progress` derives XP and a level/tier from active members, wall posts and hosted events, returning the next threshold. No client-supplied XP is trusted.
- **Community events** - owners/moderators can create events (`POST /api/communities/{id}/events`), members can list, join and leave them, and moderators can cancel. Events carry kind, start/end times, location, capacity and participant records; visibility, membership, capacity and time windows are enforced server-side.
- **Persistent link** - `community_events` gains an indexed `community_id` (migration `0026_community_event_owner`) so events are scoped to one community instead of relying on metadata scans.

### Verification
- `python -m pytest ar-vr/tests/test_communities.py ar-vr/tests/test_migration_heads.py -q` -> 22 passed.
- `ruff check` on changed backend, migration and test files clean.
- OpenAPI regenerated: 692 paths / 776 operations.

---

## 2026-12-23 (boutique business UI)

### What changed
- **My Boutiques panel** - the Shop drawer now renders a business panel from `GET /api/fashion/boutiques/mine`: owned and partnered boutiques with role, effective revenue share, stock units, revenue, reputation, status and tier perks.
- **Partner controls** - owners can add/update a partner by user id and share (1-90%) or remove one inline; partners see their share but cannot edit the roster. Share inputs reuse backend validation and refresh the panel after each change.
- **Typed client surface** - `fashionApi` and `GameGateway` expose `loadMyBoutiques`, `addBoutiquePartner` and `removeBoutiquePartner`; pure share maths lives in `lib/boutiqueBusiness.ts`.

### Verification
- `npx vitest run src/lib/boutiqueBusiness.test.ts` -> 3 passed.
- `npx vitest run src/game/runtime/gameRuntime.test.ts` -> 34 passed.
- `npx tsc --noEmit` passed.
- `npx eslint` on changed files clean apart from one pre-existing hook warning in `WardrobePanel`.

---

## 2026-12-23 (Luna business awareness)

### What changed
- **My boutiques API** - authenticated `GET /api/fashion/boutiques/mine` returns every boutique the player owns or partners in, with `role`, effective `share_percent` (owner gets the remainder), stock/sales payloads and the player's reputation tier/perks.
- **Luna tools** - read-only `get_reputation` (score, tier progression, full breakdown, perks, leaderboard rank) and `get_my_businesses` (owned/partnered shops plus reputation summary) are registered in the controlled tool registry.
- **Chat routing** - clear reputation and "my business/boutique" requests resolve to those tools, so Luna answers from real gateway state instead of narrating.

### Verification
- `python -m pytest ar-vr/tests/test_luna_world_actions.py ar-vr/tests/test_fashion_system_api.py -q` -> 42 passed.
- `python -m pytest ar-vr/tests/test_luna_tools.py ar-vr/tests/test_luna_chat_actions.py -q` -> 26 passed.
- `ruff check` on changed backend and test files clean.
- OpenAPI regenerated: 687 paths / 770 operations.

---

## 2026-12-23 (economy health and event-ledger dedupe)

### What changed
- **Economy health audit** - new `app/economy_health.py` and admin `GET /api/economy/health?window_days=...`: money supply, wallet count, top-holder share, Gini, ledger flows by type, economic-event totals, marketplace volume/commission, boutique sales/partner payouts/supply spend, wash-transfer pairs, large transfers, listing-price outliers and severity-tagged alerts.
- **Exploit signals** - repeated sender/receiver transfer pairs (wash-trading signal), active listings above 3x the median price for the same item reference, wallet concentration and 50k+ transfers are surfaced rather than silently ignored.
- **Economic-event dedupe fix** - `mall.record_economic_event` now takes a natural `dedupe_key` (order id, transfer idempotency key, trade id, daily/weekly reward key) and otherwise hashes the event details. Previously two same-amount events (for example transfers to different people) could collapse into one ledger row.

### Verification
- `python -m pytest ar-vr/tests/test_economy.py ar-vr/tests/test_economy_health.py -q` -> 19 passed.
- `python -m pytest ar-vr/tests/test_mall_wallet.py -q` -> 21 passed.
- `ruff check` on changed backend and test files clean.
- OpenAPI regenerated: 686 paths / 769 operations.

---

## 2026-12-23 (shared boutique ownership)

### What changed
- **Partner revenue shares** - owners can add up to five boutique partners (`POST /api/fashion/boutiques/{id}/partners`) with integer shares capped at 90% in total, and remove them (`DELETE /api/fashion/boutiques/{id}/partners/{partner_id}`). Partner records live on the boutique (`partners` JSON, migration `0025_boutique_partners`).
- **Split settlement** - every boutique sale now pays the owner and partners in one transaction. Partner amounts round down by share, the owner receives the remainder, and each receiver gets a distinct ledger idempotency key. Payouts are stored on the sale for reporting (`partner_payouts` in the boutique report).
- **Partner operations** - partners can stock pieces, set pricing/hours, hire staff and view supply orders; partner management, transfer, close, upgrade and wholesale ordering remain owner-only. Partners cannot buy from their own boutique.
- **Transfer safety** - transferring a boutique clears the recipient from the partner list so the new owner cannot receive a duplicate share.

### Verification
- `python -m pytest ar-vr/tests/test_fashion_industry.py ar-vr/tests/test_fashion_system_api.py ar-vr/tests/test_migration_heads.py -q` -> 52 passed.
- `ruff check` on changed backend, migration and test files clean.
- OpenAPI regenerated: 685 paths / 768 operations.

---

## 2026-12-23 (reputation perks and leaderboard scaling)

### What changed
- **Leaderboard scaling** - `app/reputation.py` now aggregates friendships, communities/posts, creations/likes, marketplace and boutique sales, activities and hosted visits with grouped SQL queries, then computes all leaderboard rows in memory. The number of queries is bounded (covered by a test asserting <=20 SELECTs across 25 accounts) instead of running the full per-user breakdown per account.
- **Tier perks** - `reputation_for` returns `perks` (`wholesale_discount_percent`, `premium_supply_access`, `export_market_access`) derived from the player's tier. Wholesale discounts are 0/0/5/10/15/20% for Newcomer/Neighbour/Connector/Patron/Luminary/Icon.
- **Premium wholesale SKUs** - boutique supply catalogue adds `atelier-coat` (requires Connector) and `runway-gown` (requires Patron). `place_supply_order` enforces the tier requirement and charges the discounted total, returning `list_cost`, `discount_percent` and `reputation_tier`.
- **Coverage** - `tests/test_reputation.py` adds query-budget/score-parity and perk tests; `tests/test_fashion_industry.py` covers tier gating and discounted supply orders.

### Verification
- `python -m pytest ar-vr/tests/test_reputation.py ar-vr/tests/test_fashion_industry.py -q` -> 26 passed.
- `ruff check` on changed backend and test files clean.

---

## 2026-12-23 (world-history retry safety and production validation)

### What changed
- **Retry-safe world history** - `world_history_write` history rows now carry a content `dedupe_key` (unique) and the CAS version bump commits in the same transaction. A worker retry after a committed job (crash before acknowledgement) returns `deduped: true` rather than duplicating history or bumping `world_state_version` twice. Migration `0023_world_history_dedupe` adds the column/index.
- **Production validation in CI** - new `production-validation` workflow job runs `scripts/validate_production.py` against PostgreSQL 16 and Redis 7 (migrations, Redis presence, multi-process instance allocation), then starts the gateway and runs the new load smoke against `/api/health`, `/livez` and `/readyz`.
- **Load smoke tooling** - `ar-vr/scripts/load_test.py` is dependency-free, reports status counts plus p50/p95/p99 latency and throughput, and enforces error-rate/p95 thresholds. Covered by `ar-vr/tests/test_load_test.py`.
- **Observability docs** - `report/OPERATIONS.md` lists the new gauges (`orvyne_job_queue_pending`, `orvyne_presence_outbox_backlog`, `orvyne_presence_dead_letter_events`), probes and load-smoke usage.
- **World history API** - authenticated `GET /api/world/history` (optional `change_type`/`limit`), `GET /api/world/offline-summary` and `GET /api/world/snapshots/{state_key}` expose the durable history, offline digest and latest checksummed snapshot, scoped to the signed-in user. Covered by `ar-vr/tests/test_world_history_routes.py`.
- **Luna world actions** - new `get_destinations`, `travel_to` and `interact_with_object` tools and chat routing. Travel validates against the destination registry, records the destination session + visit + journey stages, and object interactions use the same locked state machine as the world API (including history outbox). Covered by `ar-vr/tests/test_luna_world_actions.py`.
- **Live home co-building presence** - host and invited `collaborator` guests join a shared home-builder session, exchange cursor/selection heartbeats, list active editors and leave; access is tied to the active home-visit session and revoked sessions are refused. Backed by `/api/game/home/build/collab/*` and covered by `ar-vr/tests/test_home_collab.py`.
- **Boutique wholesale supply chain** - wholesale catalogue and supply orders for player boutiques (`fashion_supply_orders`, migration 0024), wallet-settled at cost, with supplier provenance, suggested pricing and supply spend in profit reports. Stocking now escrows owned inventory at shelf time and partial restock/sale counts persist reliably.
- **Relationship progression** - durable player-to-player tiers (`New face` → `Kindred`) derived from friendships, shared activities, accepted home visits, gifts, closet swaps and completed trades. New `/api/social/relationships/me` and `/api/social/relationships/{user_id}` endpoints, relationship summaries on friend/public profile payloads, and tier progress in the Friends drawer. Covered by `tests/test_relationships.py`.
- **Shared-rides seat board** - the Friends drawer lists shared vehicles from `/api/vehicles`, lets residents start or join one, renders driver/passenger/open seat slots, steps out, and polls server-authoritative handover after the driver leaves. Covered by `sharedRides.test.ts` and the two-account Playwright spec `shared-rides-ui.spec.ts`.
- **Player reputation** - deterministic cross-system reputation score with tier progression and transparent breakdown, surfaced through `/api/social/reputation/me`, `/leaderboard` and `/{user_id}` as well as social profile responses. Leaderboards respect blocks/discovery opt-out.
- **Snapshot replay and restore** - `GET /api/world/recovery` audits snapshot checksums, replays post-snapshot environment history and reports whether the reconstruction matches the current world row; `POST /api/world/recovery/restore` restores from the newest valid snapshot (skipping corrupt ones) using a CAS version bump. Startup reconciliation removes corrupt snapshots. Covered by `ar-vr/tests/test_world_history.py` and `test_world_history_routes.py`.
- **Multiplayer instance failover** - multiplayer heartbeats and state updates renew the instance's gateway lease, and a new gateway can recover orphaned instances whose owner lease expired after a crash (`recover_orphaned_instances`, CAS claim, `lease_recovered` event). Entering a destination also reclaims orphaned instances, and discovery exposes lease expiry. Covered by `ar-vr/tests/test_multiplayer_instances.py`.
- **NPC population sweep** - the daily background tick now processes the due population in bounded batches (paged stalest-first queries, bounded heap ranking, time/batch caps), reuses loaded states, and reports batches/elapsed/remaining due so populations larger than one scan window still advance. Covered by `ar-vr/tests/test_npc_runtime.py`.

---

## 2026-12-20 (presence selection and recovery)

Verification this pass: gateway pytest **958 passed, 9 skipped** (full suite, includes the eight scenarios); `test_presence_distributed.py` **13 passed, 1 skipped**; frontend `tsc --noEmit` **passed**; frontend Vitest **1168 passed in 147 files**; `ruff check` on changed files clean; `mypy` clean on changed files. Playwright was not run in this pass.

### What changed
- **Redis selection requires a live broker** — `create_presence_store()` now selects Redis only when the package is installed, `REDIS_URL` is set and the broker answers a ping; otherwise it logs a warning and uses `DatabasePresenceStore`. Redis connections have bounded connect/socket timeouts (`REDIS_CONNECT_TIMEOUT_SECONDS`, default 1 s).
- **Outage fallback and recovery** — new `FallbackPresenceStore`: a selected Redis transport is wrapped so transport failures (connection refused, timeout, `PresenceStoreUnavailable`, missing methods such as instance health/takeover) route to the database store while a `retry_interval` probe marks it degraded, and the broker is used again after the probe succeeds. Request errors such as an oversized payload still raise instead of switching stores.
- **Correct failover takeover** — `force_rebalance_sessions(source, target, now)` now moves sessions from the unhealthy instance to the healthy caller and reports the true previous/new instance; `PresenceBridge.pump` passes the hub's own instance as the target. Previously it filtered on the target id and rewrote it to itself, so no session actually moved.
- **Status** — `/api/presence/status` now reports `selected` (`redis` or `database`).
- **Tests** — `test_store_selection_skips_unreachable_redis_broker`, `test_force_rebalance_moves_sessions_from_dead_instance_to_healthy_target`, `test_fallback_store_degrades_to_database_and_recovers` in `ar-vr/tests/test_presence_distributed.py`.

### Remaining gaps after this entry (honest)
- Redis contract test still skips here: no broker runs in this workspace. No gateway, downstream service (WYA/TryOn/VELARIS/BATISSE), SMTP server, AI provider key or Playwright browser run was available this pass.

## 2026-12-20 (later) — Device sessions in Settings and two crashing rate-limited routes

Verification this pass: gateway targeted tests **25 passed** (`test_account_security.py`, `test_account_recovery.py`, `test_economy.py`), including a new session-list/revoke test; frontend `tsc --noEmit` + production build **passed**; `eslint` on changed files **0 errors**; `ruff check` on changed files clean. Full suites were green before this pass (954 passed, 9 skipped; Vitest 1168 passed).

### What changed
- **Devices & sessions in Settings** — Settings now lists the account's sessions (device label from the user agent, status, last activity), marks "This device", and offers per-device "Sign out" plus "Sign out other devices". Uses the existing `/api/auth/sessions` and `/api/auth/sessions/revoke` endpoints through new gateway handlers in `OrvyneGame.tsx`.
- **Sessions API** — `GET /api/auth/sessions` now marks which row is the caller's session (`current`), and reports a past-expiry active row as `expired` without waiting for the next request to touch it. `list_user_sessions` takes an optional `current_session_id`.
- **Fixed real crashes in rate-limited routes** — slowapi's header injection raised `parameter response must be an instance of starlette.responses.Response` on three rate-limited sync routes that returned a dict without a `response: Response` parameter: `GET /api/auth/sessions`, `POST /api/auth/sessions/revoke` and `POST /api/social/report`. These endpoints returned 500 whenever called; all three now take `response: Response`.
- **Tests** — added `test_session_list_marks_current_and_revokes_another_device` to `ar-vr/tests/test_account_security.py` (current marker, no token leakage, revoke another device, cross-user refusal).

## 2026-12-20 — Account security pack and live listing edits

Re-verification: gateway pytest **952 passed, 9 skipped**; legacy P1 suite **24 passed**; frontend Vitest **1168 passed in 147 files**; `tsc --noEmit` + production build **passed**; `ruff check` clean; `mypy` clean (159 modules). Playwright this pass: `sso-home` **9 passed**, new `account-security` **1 passed**, `creator-lifecycle` **1 passed**, `account-recovery` **2 passed** (previous pass).

### What changed
- **Per-account sign-in lockout** — five failed sign-ins in 15 minutes lock that account for 15 minutes. A locked account gets 429 with `Retry-After`, even with the right password. A good sign-in clears the window. Other accounts are unaffected. Added additive columns on `accounts` (`failed_login_attempts`, `last_failed_login_at`, `locked_until`) with an automatic in-place migration. Failed and locked attempts write audit events.
- **Signed-in password change** — new `POST /api/auth/password` checks the current password, refuses short or unchanged passwords, revokes every other device session while keeping the current one, clears unused recovery tokens, and writes an `account_password_changed` audit event. Settings now has a Change password form. Fixed a SQLite write-lock stall found by the browser test: the session-revoked audit event ran before the commit when only one session existed.
- **Marketplace listing edits** — new `PATCH /api/marketplace/listings/{listing_id}` (seller-only, active or pending listings only, validated title/description/category/price) and `GET /api/marketplace/my-listings`. Listing payloads now include a `mine` flag. Creator Panel has a "My listings" section with price update and delist, so sellers can change terms without leaving the game.
- **Tests** — `ar-vr/tests/test_account_security.py` (4 tests), `ar-vr/tests/test_marketplace_listing_updates.py` (2 tests), `ar-vr/frontend/tests/e2e/account-security.spec.ts` (1 browser journey: change password in Settings, old password refused, new password signs in).

### Remaining gaps after this entry (honest)
- External blockers unchanged: real SMTP delivery, live WYA/TryOn/VELARIS services, Redis presence broker, AI provider keys, physical/mobile devices and performance hardware measurements.
- No per-device session list or "sign out this device" control in the Settings UI yet; the session list/revoke API exists.

## 2026-12-19 (late) — Cross-phase acceptance, marketplace refunds and account recovery

Re-verification: gateway pytest **946 passed, 9 skipped**; legacy P1 suite **24 passed**; frontend Vitest **1168 passed in 147 files**; `tsc --noEmit` + production build **passed**; `ruff check` clean; `mypy` clean (159 modules). Playwright this pass: `sso-home` **9 passed**, new `account-recovery` **2 passed**, `creator-lifecycle` **1 passed**, `complete-player-journey` **1 passed**, `careers` **1 passed**, `home-visit` **1 passed**.

### What changed
- **Eight cross-phase scenarios automated** — `ar-vr/tests/test_eight_scenarios.py` drives the real gateway over HTTP and the real WebSocket server: living world + offline progression, full fashion purchase-to-appearance flow, NPC relationship/memory persistence and privacy, multiplayer home visit with disconnect/reconnect, creator lifecycle, Luna confirmation + execution, durable job failure/retry/crash recovery + ledger reconciliation, and returning-player state reload.
- **Marketplace refunds and disputes (Phase 6.6 / Scenario 5)** — new `marketplace_refunds` table, `POST /api/marketplace/purchases/{id}/refund`, `GET /api/marketplace/refunds`, admin `POST /api/marketplace/refunds/{id}/resolve`. Approval returns credits through the ledger (idempotent transfer), revokes the buyer's inventory record and creation access, decrements the listing count, and keeps dispute history. Fixed a real bug found by the tests: repurchasing after a refund reused the old ledger idempotency key and granted the creation for free; purchase keys now include the refund cycle. Creator Panel exposes refund request + request status.
- **Account recovery (Phase 1.1)** — `POST /api/auth/recover/request` and `/recover/confirm` with hashed single-use expiring tokens, generic non-enumerating responses, atomic consume, full session revocation + token-version bump, audit events, and honest 503 when SMTP is not configured. Login screen has the forgot-password and reset-code forms.
- **Presence interest radius** — raised from 120 m to 200 m so a full destination stays visible while distant updates are still dropped; fixes `test_shared_activity_requires_proximity`.
- **E2E helper repaired** — `openSignedIn` still wrote the retired localStorage token, so specs using it stalled at the login gate. It now seeds the gateway's httpOnly session cookie; this made `creator-lifecycle`, `complete-player-journey` and `careers` pass again.
- **Type/lint cleanup** — fixed mypy errors in `world_simulation.set_luna_state`, unused import/noqa in `npc_autonomy`, and import ordering in `test_world_simulation`.

### Remaining gaps after this entry (honest)
- Real SMTP delivery for account recovery requires provider credentials; only the fake-transport path was verified.
- Live WYA/TryOn/VELARIS services were not running here; those flows were verified through durable fallbacks and local deterministic endpoints, not live services.
- Performance on mid-range hardware, mobile devices, Redis presence and the full Playwright suite remain open as listed in the status report.

## 2026-12-19 (evening) — Repo-wide repair sweep: gateway, frontend and subprojects green

Re-verification this pass: gateway pytest **907 passed, 9 skipped**; frontend Vitest **1168 passed in 147 files**; `tsc --noEmit` + production build **passed**; targeted Playwright smoke (destinations, multiplayer, presence, home-visit) **10 passed**; repo-wide `ruff check .` and gateway `mypy` clean; subproject suites: WYA 76, VELARIS 53, TryOn 130, Luna Stylist 12, BATISSE backend 49 (+1 skipped), BATISSE frontend 11, shared 7.

### What changed
- **Gateway startup restored**: fixed syntax-broken reconciliation modules, restored missing model imports (`Account`), removed a duplicate `migration_history` table registration that broke fresh `create_all`, and added missing additive-migration columns (`world_states.event_hints`, `accounts.session_ids`).
- **Real logic bugs fixed**: duplicated mission definitions (now 42 unique missions with unique unlock keys), double-inserted trade ledger rows, NPC autonomy tick (roster seeding, schedule payload unpacking, goal progress), presence replay protection dropping legitimate back-to-back messages and chat/emote not being delivered locally, home-presence permission flow, unready AI adapters returning mock predictions, audit logging crash, world-simulation state persistence, and ~30 latent undefined-name bugs.
- **Audit persistence no longer deadlocks**: audit rows now join the caller's open transaction instead of opening a second connection against the single SQLite writer, removing a ~10 s stall from every wallet/crafting operation (crafting suite 59 s → 4 s).
- **Frontend**: removed a duplicated `audioEngine` module and restored its public API, fixed `city.ts` duplicate constants and undefined `blocks`, corrected the SSAO pass construction, animation state machine gaps (`turnRate`, exhaustive idle pose) and avatar-face normalisation.
- **TryOn frontend**: fixed canonical-mesh prop wiring and cloth-physics vector math; declared the missing `vitest` dev dependency for its mesh test.

### Remaining gaps after this entry (honest)
- Full Playwright suite not run in this pass (smoke suite only); mobile/performance gates remain open as listed in the status report.
- Redis presence transport verified only where a broker is available; local runs use the database outbox.

## 2026-12-16 (morning, newest-9) — Harness spawns BATISSE+WYA; UI register→title stalls (destinations joins venue-presence)

Re-verification this pass: gateway pytest **789 passed, 9 skipped**; frontend Vitest **1005 passed in 131 files**; `tsc --noEmit` + production build **passed**. Targeted Playwright via the isolated harness (alternate port 8011): first combined run (targeted 7 + four new specs) mass-failed 10/12 on `ERR_CONNECTION_REFUSED` to the shared Vite dev server (mid-restart churn — environmental, superseded trials not counted); clean-tree re-run of the targeted 7: **5 passed, 2 failed** — `game-destinations` and `game-venue-presence` both stall at UI create-account→title (`Connecting…` disabled button never resolves within the specs' 20 s expect; page snapshot shows the filled form), while API-based multiplayer passes 5/5 against the same harness gateway. The four new specs (complete-player-journey, creator-lifecycle, multiplayer-reconnect, vehicle) have **no clean-tree verdict yet** (only the environmental mass-fail run).

### What changed (`5bc8974`, `eb4e0af`, `75ec00d`)
- **Harness spawns the full local stack**: global-setup now also spawns isolated BATISSE and WYA (throwaway DBs; WYA gets test-only `JWT_SECRET` + rate-limit-off switches, gateway gets `ORVYNE_ADMIN_EMAILS`), reuses healthy instances without killing them, and fails non-fatally per service. CI's playwright job was slimmed to match (only needed services; reuse-gateway mode) and docker build contexts corrected to `./ar-vr/…`; compose config validation now also checks the redis profile.
- **New E2E journeys** (landed this round, verdict pending clean re-run): complete-player-journey (home→style→shop→fitting→jewellery→drive→destination), creator-lifecycle (create→co-edit→publish→approve→discover→visit), multiplayer-reconnect, expanded vehicle spec; sso-home and mall-wallet specs reworked onto shared helpers; a temporary `playwright.local.tmp.config.ts` was committed alongside.
- **Presence follow-ups**: vehicle state now survives `reducePresence` merges (frontend), server `_clamp_vehicle` landed, shared-close publishes `leave` immediately; BATISSE room-delete prunes orphaned openings (previous entry). Diag specs (`zz-diag-*`, plus a deleted `zz-diag-walk`) remain in tree and still evade the `_diag-` ignore pattern.

### Remaining gaps after this entry (honest)
- **UI register→title stall (destinations + venue-presence)** on the isolated harness: API registration healthy, browser submit hangs past 20 s. Working hypothesis (unverified): gateway→WYA linking latency against the freshly spawned WYA (cold import + link calls) exceeds the UI expect; parallel session has diag specs aimed at exactly this path. Fixes to try on their side: raise spec expects, async/short-circuit linking in e2e mode, or pre-warm WYA in setup.
- New journey/creator/reconnect/vehicle specs need a clean-tree run for a verdict.
- Full Playwright suite not run; physical-device checks remain open.
- Counts are a dated snapshot at `75ec00d` + uncommitted presence/spec edits — re-run once settled.

## 2026-12-16 (morning, newest-8) — Venue NPCs onto shared nav grid; venue-presence churn-sensitive

Brief round: gateway pytest **789 passed, 9 skipped** and frontend Vitest **1005 passed in 131 files** with `tsc` + build green (HEAD `e436060` + uncommitted edits). Targeted Playwright **6 passed, 1 failed**: `game-venue-presence` stalled at UI register→title for the second client (`New Game` invisible after 20 s) with uncommitted `Hud.tsx`/`WorldCanvas.tsx`/`venueLife.ts`/`playwright.config.ts` edits in tree (Vite hot-reload under test); destinations + multiplayer pass. Combined with last round (clean-tree pass at `c782f0c`), the pattern is consistent: **green on a quiet tree, red when edits land mid-run** — no new functional break identified; re-verify on a settled tree/CI.

### What changed (`e436060` + uncommitted)
- **Venue NPCs on the shared grid** (uncommitted): `venueLife.ts` deleted its private occupancy grid (~90 lines) in favour of `lib/navGrid.planGridPath` — Lane neighbours, venue inhabitants and Luna now literally share one pathfinder, as the README describes.
- **Lane batch places**: `lanePlaceTargets(hour, dayIndex)` computes every neighbour's current place in one pass.
- **CreatorPanel expansion** (+35) and presence leave immediacy (uncommitted): shared-close now publishes the `leave` event immediately so other workers learn at once instead of at prune time; CI workflow and gateway helpers also have uncommitted edits in flight.

### Remaining gaps after this entry (honest)
- Venue-presence verdict is settled-tree-only (see header); a quiet-tree or CI re-run is the arbiter.
- Uncommitted edits in `venueLife.ts`, `presence.py`, `gateway_helpers.py`, `ci.yml`, `global-setup.ts` at verification — counts predate their landing.
- Full Playwright suite not run (targeted only); physical-device checks remain open.

## 2026-12-16 (morning, newest) — Subprotocol auth migration lands; venue-presence green on settled tree, red under mid-run churn

Re-verification this pass: gateway pytest **789 passed, 9 skipped**; frontend Vitest **1005 passed in 131 files**; `tsc --noEmit` + production build **passed** (unit suites at HEAD `87a2f02`). Targeted Playwright (alternate harness port 8011, isolated gateway): combined run **6 passed, 1 failed** — `game-venue-presence` stalled again at UI register→title while commits `94ae9c6` (harness) landed mid-run and the frontend hot-reloaded under the test; immediate single-spec re-run on the settled tree at `c782f0c` **passed (1.0m)**. Verdict: venue-presence is functionally green; its failures this round correlate with commits landing during the run (Vite HMR + harness edits), not with a consistent break — run targeted Playwright on a quiet tree (CI does).

### What changed (`0676729`…`c782f0c`)
- **Presence auth migration completed**: JWT moved from WS URL query to `Sec-WebSocket-Protocol` (gateway echoes it on accept) across both frontend callers; stale unit assertion corrected (`0dc5a59`, file re-run 20/20; full frontend suite green again this pass at 1005).
- **BATISSE room-delete prune**: deleting a room now removes openings that sat inside it (point-in-polygon) instead of letting the builder snap them onto unrelated walls; response reports `pruned_openings`.
- **Harness hardening continues**: `global-setup`/`global-teardown` revised again (`94ae9c6`), CI compose validation now also checks the redis profile (`docker compose --profile redis config -q`), and several specs migrated to shared helpers (mall-wallet/book-of-fate/luna-chat rewrites).
- **Changelog hygiene note**: a runtime capture PNG sits committed under `backend/app/assets/captures/` (flagged last entry; still present).

### Remaining gaps after this entry (honest)
- Venue-presence: green on settled tree, red when churned mid-run (2 fails vs 3 passes across the last three rounds). Don't chase it during active editing; judge it on quiet-tree/CI runs.
- Full frontend suite green this pass, but `laneNpcs.ts` had uncommitted edits in tree at verification — counts are a snapshot.
- Full Playwright suite not run (targeted only); physical-device checks remain open.

## 2026-12-16 (morning) — Luna local commands; presence subprotocol-auth migration, venue-presence red again under repair

Verification this pass on a fast-moving tree (HEAD `dee33f7` → `0dc5a59` → `4e8ad3b` during the runs): gateway pytest **788 passed, 9 skipped** (unchanged); frontend Vitest **1004 passed, 1 failed in 131 files** at run time — the failure was the stale `presence.test.ts` URL assertion (expected `?token=…`, implementation now carries the JWT as a WebSocket subprotocol), fixed in `0dc5a59` minutes later (file re-run 20/20; full suite not re-run after the fix); `tsc` + build **passed**. Targeted Playwright **6 passed, 1 failed**: `game-venue-presence.spec.ts` failed twice — attempt 1 stall at UI register→title ("New Game" invisible), attempt 2 (after `0dc5a59`, settled-ish tree) progressed past registration and stalled at the arrival card ("Step inside" invisible). Destinations + multiplayer (5) pass throughout. The parallel session is actively committing presence/auth fixes (commits every few minutes at verification); this spec is **under active repair**, not yet re-verified green.

### What changed (`7d5b76a`, `617d27d`, `0676729`, `3766a03`, `0dc5a59`)
- **Luna local companion commands**: follow/stay/closer/come_home/studio/help/status answered locally in `LunaPanel` with no provider call (status reports bond level; come_home/studio reuse guidance navigation).
- **Presence auth transport migration**: the JWT moved from the WebSocket URL query (`?token=`) to the `Sec-WebSocket-Protocol` value (`presenceWebSocketProtocols`, echoed by the gateway on accept) in both socket callers (game `usePresence`, CreatorPanel studio socket); the URL builder now sets scope only. Gateway-side handling landed with follow-up `main.py` changes (`0dc5a59`, plus uncommitted `presence.py`/`test_presence.py` edits at verification). The stale unit assertion was corrected in `0dc5a59`.
- **Spec strengthening**: `presence.spec.ts` now asserts server-resolved avatar shape (`type`, colour ints, `appearance_version` string) on seeded payloads; `game-pack3.spec.ts` extended.
- **Hygiene note**: a runtime capture PNG (447 KB) was committed under `backend/app/assets/captures/…` — flagged for the parallel session to consider gitignoring runtime captures.

### Remaining gaps after this entry (honest)
- **Venue-presence red again** (post-throttle-fix): registration→title now passes, arrival→world entry stalls; presence/auth tree in flux (commits at 10:14/10:19/10:20 + uncommitted edits). Re-run targeted Playwright once their edits settle before quoting any green.
- Full frontend suite not re-run after the `0dc5a59` test fix (file-level re-run only: 20/20).
- Full Playwright suite not run (targeted 7 only); physical-device checks remain open.
- Counts are a dated snapshot mid-migration — expect movement.

## 2026-12-15 (night, newest-7) — Agents/Luna/Memories drawers, social API client, E2E helper migration; venue-presence stable green

Re-verification this pass at HEAD `dee33f7`: gateway pytest **788 passed, 9 skipped** (backend untouched this round); frontend Vitest **1005 passed in 131 files**; `tsc --noEmit` + production build **passed**; targeted Playwright **7/7 passed** (second consecutive harness run; venue-presence 51 s) on the alternate harness port 8011 with clean teardown. An uncommitted `presence.spec.ts` E2E edit was in the tree (not counted).

### What changed (`dee33f7`, frontend-only)
- **New drawers**: AgentsPanel (five coordinated agents — fashion, architecture, jewellery, world, organiser — with server-assembled authorised briefs; unavailable data shown as unavailable, never invented), LunaPanel (companion drawer wiring), MemoriesTimeline (unified memories surface), plus expanded CreatorPanel. Wired through `Drawers.tsx`/`SideBar`.
- **Social API client** (`net/socialApi.ts`): friends list/requests/send/accept/suggestions, block/mute/report, home invites — consumed via `gameGateway` (+30) and `homeApi` updates.
- **E2E entry migration**: shared `tests/e2e/helpers.ts` (`openSignedIn` seeds the token in localStorage; `enterWorld` handles Continue-vs-New-Game → avatar creator or arrival card) replaces the pre-redesign wizard entry across ~12 specs (agents, avatar-outfit, careers, communities, crafting, creation-collections, gamification, inventory-ecosystem, luna-reminders, memories, pets, world-exploration); `global-setup`/`global-teardown` expanded. Frontend suite grew 130 → 131 files / 1002 → 1005 tests.

### Remaining gaps after this entry (honest)
- Venue-presence green twice via the new harness; still young — re-run after the parallel session's in-flight E2E edits settle.
- `zz-diag-*` specs still evade the `_diag-` ignore pattern and run in full-suite invocations (untracked `zz-dbg.spec.ts` also present earlier).
- Full Playwright suite not run (targeted 7 only); physical-device checks remain open.
- Counts are a dated snapshot at `dee33f7` + the uncommitted spec edit — re-run once settled.

## 2026-12-15 (night, newest-6) — Venue-presence E2E fixed (Chromium throttling + isolated gateway harness)

Full targeted re-verification this pass at HEAD `952c19c`: gateway pytest **788 passed, 9 skipped**; frontend Vitest **1002 passed in 130 files**; `tsc --noEmit` + production build **passed**; targeted Playwright **7/7 passed** (`game-destinations` 1, `game-venue-presence` 1, `multiplayer` 5) in 60 s via the new harness on an alternate port (the parallel session's dev gateway held 8001; `ORVYNE_E2E_GATEWAY_PORT=8011` + `VITE_API_URL` steered the isolated instance, which the teardown cleaned up). Uncommitted parallel UI edits (`OrvyneGame.tsx`, `Screens.tsx`, `Drawers.tsx`, `SideBar.tsx`, new `AgentsPanel.tsx`) were in the tree during the run without breaking it.

### Root cause + fix (parallel session)
- **Chromium background throttling**: with two browser contexts, the backgrounded client's timers/renderers stall, so Bob's UI registration never reached the title screen within 20 s (the previous rounds' login-form stall; API registration was always healthy). The Playwright launch args now disable background timer/renderer throttling (`--disable-background-timer-throttling`, `--disable-backgrounding-occluded-windows`, `--disable-renderer-backgrounding`) in both configs.
- **Isolated gateway per run**: `global-setup.ts` spawns a gateway on a throwaway SQLite DB (PID-keyed state file; live-parent gateways are left alone, only provably orphaned ones reaped; `ORVYNE_E2E_REUSE_GATEWAY=1` attaches to a running gateway instead), with `global-teardown.ts` cleanup. Dev-DB pollution can no longer affect browser tests. Config publishes `E2E_GATEWAY` from the chosen port so workers and specs agree.
- **Diagnostics that led here**: `zz-diag-register/title/bob/two.spec.ts` specs (dump errors/console/requests/storage) — note they still evade the `_diag-` ignore pattern (named `zz-diag-*`) and will run in full-suite invocations until renamed/ignored/removed; an untracked `zz-dbg.spec.ts` was also present at verification.
- **Compose Redis profile**: `docker-compose.yml` gained an opt-in `redis` profile service with `REDIS_URL` passthrough (plus the client dependency); CI already provisions Redis — local broker verification via compose profile remains the developer path, a green CI run is still the proof.

### Remaining gaps after this entry (honest)
- Venue-presence is green again (1 run via the new harness); treat as fixed-but-young — re-run after the parallel session's in-flight UI edits settle.
- Diag specs (`zz-diag-*`) pollute full-suite runs (assertion-free, ~25 s each) until cleaned up; flagged here so nobody mistakes them for coverage.
- Full Playwright suite not run (targeted 7 only); physical-device checks remain open.
- Counts are a dated snapshot at `952c19c` + uncommitted UI edits — re-run once settled.

## 2026-12-15 (night, newest-5) — Facade sharing/disposal, CI Redis service; venue-presence failure persists ×5

Unit re-verification this pass at HEAD `a8be79e`: gateway pytest **787 passed, 9 skipped**; frontend Vitest **1002 passed in 130 files**; `tsc --noEmit` + production build **passed**. Targeted Playwright **6 passed, 1 failed**: `game-venue-presence.spec.ts` failed its **fifth** attempt, third consecutive on a settled tree, at the identical step (UI create-account → "New Game" button invisible after 20 s, login form stuck). The parallel session added `tests/e2e/zz-diag-register.spec.ts` (dumps page errors/console/request failures/localStorage 25 s after UI register; note it is **not** matched by the config's `_diag-*.spec.ts` ignore pattern, so full-suite runs will execute it — assertion-free, ~25 s) and is actively debugging; no fix had landed by this pass's Playwright attempt (`88e128d` committed mid-run touched presence/CI only). Backend registration and single-client entry remain proven working by the passing specs.

### What changed (`3f9951e`, `a8be79e`, `88e128d`)
- **Facade hygiene + dynamic permanence** (`3f9951e`): shared facade builder with preserved shared geometries/materials and proper disposal (incl. freeing the sign's canvas texture when the plain LOD material is active); `WorldStreaming` now treats dynamic creator facades as permanent street geometry (colliders always union, distance LOD + sign-texture swap like catalogue facades).
- **CI Redis verification path** (`88e128d`): the `backend-tests` job provisions a real `redis:7-alpine` service with `REDIS_URL`, so the Redis presence/activity contract and two-process suites run against a broker in CI. Locally still unverified (no broker/package here) — claim "verified" only after a green CI run.
- **Repo hygiene** (`88e128d`): committed SQLite `-wal`/`-shm` sidecars deleted from git (main `.db` file remains tracked).

### Remaining gaps after this entry (honest)
- **Venue-presence E2E red ×5** at the UI register→title step (API registration proven; diagnostics spec in tree). Next step is theirs: read the diag spec's console/request dump, fix, re-run targeted spec, then a fresh-DB full targeted pass.
- `zz-diag-register.spec.ts` evades the `_diag-` ignore pattern and will run in full-suite invocations until renamed/ignored/removed — flagging so its 25 s + log noise isn't mistaken for coverage.
- Counts are a dated snapshot at `a8be79e` (`88e128d` landed mid-Playwright); re-run once settled.

## 2026-12-15 (night, newest-4) — Creation discovery/moderation, shared-vehicle sessions; venue-presence failure characterised

Re-verification this pass at HEAD `2806892`: gateway pytest **787 passed, 9 skipped**; frontend Vitest **1002 passed in 130 files**; `tsc --noEmit` + production build **passed**. Targeted Playwright **6 passed, 1 failed**: `game-venue-presence.spec.ts` failed its **fourth** attempt — same settled-tree stage as attempt 3 (UI create-account → "New Game" button never visible within 20 s, login form stuck with the filled email). Cross-checks narrow the fault: the multiplayer spec registers through `POST /api/auth/register` directly (201, ~2 s per test) and passes, and the destinations spec's UI entry passes — so the break is in the venue-presence spec's **UI registration→title transition** (frontend submit/session-restore handling), not backend registration or presence itself. Hypotheses (unverified): a recent frontend gateway/session change broke the post-register navigation, or downstream-linking latency in the browser flow exceeds the 20 s expect (API path is fast, which argues against pure latency). A fresh-DB re-run is still recommended to exclude dev-DB state (~11 rounds of accumulated E2E users; duplicate-username index warning at startup).

### What changed since the previous entry (`44b8e6d`, `e10ba4a`, `6a84263`, `018a665`)
- **Creation discovery + moderation**: `creation_studio` gained stats/discover/publish/moderate services; routes `GET /api/creations/discover` (approved-only, with creator stats), `POST …/publish` (validated submission), `…/report` (moderation queue), `…/moderate` (admin approve/reject); `creatorApi` + `CreatorPanel` surface them. Covered by new `test_creation_discovery.py` (+163).
- **Authoritative shared-vehicle sessions**: new `vehicle_sessions.py` — `personal-cruiser` stays a per-user instance while every other vehicle is a shared world object with server-decided seats (first entrant drives, passengers to capacity 4 with `409` when full, driver-only movement `403`, promotion on driver leave, stale occupancy repaired on read). Covered by new `test_world_vehicle_shared.py` (+149).
- **Distributed presence suite landed**: `test_presence_distributed.py` (two hubs, one DB, manually pumped bridges; Redis contract still skipped without a broker/package — the Redis adapter remains unverified by design).
- Repo hygiene: `fix_and_push.sh` (git fsck/gc repair + push helper) committed at the root by the parallel session; not executed by this docs pass.

### Remaining gaps after this entry (honest)
- **Venue-presence E2E red ×4** (UI register→title stall; API registration proven working) — parallel session to diagnose (frontend session/gateway wiring first, fresh DB second); do not quote Playwright as green until both clients pass end-to-end.
- Vehicle-session and creation-discovery code landed during the failing Playwright attempts; their unit suites are green (787) but no live/browser exercise happened this pass beyond the targeted specs.
- Full Playwright suite not run (targeted only); physical-device checks remain open.
- Counts are a dated snapshot at `2806892` (db-only `bef70d4` right after) — re-run once settled.

## 2026-12-15 (night, newest) — Shared nav grid, Luna routes, vehicle clamp; venue-presence E2E failure flagged

Verification this pass: gateway pytest **778 passed, 9 skipped** and frontend Vitest **1002 passed in 130 files** (new `navGrid.test.ts`; previous rounds' failures cleared) with `tsc` + production build green, at HEAD `d47bb7d`. **Targeted Playwright: 6 passed, 1 failed** — `game-venue-presence.spec.ts` failed three attempts while the tree moved under it (commits `e10ba4a`/`6a84263`/`018a665` landed mid-run, frontend hot-reloading): (1) 300 s timeout stuck on the title screen, (2) Museum-door step: Luna speech "Welcome to ORVYNE Museum" never appeared, (3) on a settled tree (`018a665`, HEAD unchanged through the run): login form stuck, "New Game" button invisible after 20 s. `game-destinations` (Museum door walk-through, single client) and all 5 `multiplayer` specs passed in the combined run. This is recorded as a **current known failure** in the two-client venue-presence path (auth/session entry into the world is the third attempt's stage); dev-DB state pollution (~10 rounds of E2E users in one SQLite, duplicate-username index warning at gateway startup) is a possible contributor and a fresh-DB re-run is recommended before diagnosing further. New since the previous entry: `test_presence_distributed.py` now exists in the tree (two hubs sharing one DB, bridges pumped manually; Redis contract test still skipped without a broker) — correcting the previous entry's "absent" note.

### What changed (`de60e68`, `6abd6e3`, `d47bb7d`, post-verification `e10ba4a`/`6a84263`/`018a665`)
- **Shared navigation grid** (`lib/navGrid.ts`, +323 with tests): pure rasterise-colliders → A\* → leg-smoothing module (plan-space, caller-filtered vertical gating) now used by Lane neighbours, venue NPCs and Luna alike; `laneNpcs.ts` slimmed by extracting its detour code (grid A\* was added inline last round).
- **Luna route following**: `planLunaPath` + waypoint skipping in `lunaFollow.ts` — a live route keeps Luna walking toward a distant owner instead of teleport-recovering; only lost/no-route states recover on range. Tests assert every leg clears blockers by Luna's radius (`segmentBlocker`).
- **Vehicle clamp committed**: server `_clamp_vehicle` + `sanitize_vehicle` speed-clamp tests (`test_shared_cruiser_pose_is_sanitized_and_speed_clamped`); collaborator `can_edit` on visit builds committed (`home_build`, `homeApi`).
- **Post-verification landings** (during/after the Playwright attempts, untested by this pass's suites): creation-studio expansion (`e10ba4a`, +169), presence/`models_world` tweaks (`6a84263`), and `vehicle_sessions.py` (+235, `018a665`) — vehicle session persistence whose interaction with the venue-presence failure is uninvestigated.

### Remaining gaps after this entry (honest)
- **Venue-presence E2E is red** (3 attempts, details above) — needs the parallel session's diagnosis + a clean re-run, ideally on a fresh database; do not quote Playwright as 7/7 until it is.
- Redis presence transport remains unverified (contract test skips without broker/package); the new distributed test covers the DB store only.
- Full Playwright suite not run (targeted specs only, one of which is failing); physical-device checks remain open.
- Counts are a dated snapshot at `d47bb7d` for unit suites; commits kept landing (`018a665` at last check) — re-run once settled.

## 2026-12-15 (night) — DB-authoritative presence store, shared cruiser presence, A* detours

Full re-verification this pass at HEAD `a8069c5` plus uncommitted presence edits (`6abd6e3` + untracked `navGrid.ts` landed right after): gateway pytest **777 passed, 9 skipped**; frontend Vitest **991 passed in 129 files**; `tsc --noEmit` + production build **passed**; targeted Playwright **7 passed** against a local gateway + dev server. Six commits (`a434ba6`…`a8069c5`, 21:14–22:06) since the previous entry.

### What changed
- **DB-authoritative presence store** (`a434ba6`, `61eb569`): new `presence_store.py` (`PresenceStore` interface + `DatabasePresenceStore`) and `models_presence.py` tables (`presence_sessions`, `presence_activities`, `presence_events`). Sessions carry instance id, heartbeat (45 s TTL) and a 120 s reconnect grace so a network blip does not reset position/room; activities write through on every transition (`_persist_activity`) and can be reloaded (`_load_activity`) by a restarted worker; events fan out via the append-only outbox with pruning. The **Redis adapter is implemented behind the same interface but unverified** — the module itself warns no broker/package exists in this workspace and the referenced `test_presence_distributed.py` is **absent from the tree** (checked), so Redis must not be reported as working; the database store is the verified transport.
- **Shared cruiser presence** (`03b5764`, `a8069c5`): while driving, clients publish their cruiser pose (`usePresence` vehicle input, `presence.ts`/`sanitize_vehicle` server-side; an uncommitted `_clamp_vehicle` was in the tree at verification) and remote players render a synced car rig (`remotePlayers.attachVehicle`). New `remotePlayers.test.ts` + `presence.test.ts` coverage.
- **Grid A\* NPC detours** (`4c4241f`): Lane neighbours try a grid A\* path around colliders first, ring waypoint as fallback (an untracked `navGrid.ts` extraction was in flight at verification).
- **Revoke-all home visits** (`4c4241f`): `POST /api/social/home-visits/revoke-all` ends every active visit to a home (host or moderator), closing sockets cross-worker.
- **Visit build capability** (uncommitted at verification): `home_build.get_build` exposes `can_edit` for collaborator sessions (`read_only = not can_edit`) instead of blanket read-only.

### Remaining gaps after this entry (honest)
- Redis presence transport unverified and its named integration test missing from the tree; multi-process behaviour is verified only via the database store + `test_presence_multiprocess.py` from the previous batch.
- Server-side vehicle clamping (`_clamp_vehicle`) and the `navGrid.ts` extraction were uncommitted at verification — counts above predate their landing.
- Full Playwright suite and live multi-process/broker checks not run this pass (targeted specs only); physical-device checks remain open.
- Counts are a dated snapshot at `a8069c5` (+uncommitted edits); the parallel session may still commit — re-run once settled.

## 2026-12-15 (evening) — Server game clock, BATISSE room editing, dynamic creation sites, venue persistence (11-commit batch)

Full re-verification this pass at HEAD `21bf4de` (a presence-store commit `a434ba6` + uncommitted `presence.py`/`presence_store.py` edits landed right after): gateway pytest **774 passed, 9 skipped**; frontend Vitest **989 passed in 129 files — all green, previous pass's `laneNpcs` failure fixed**; `tsc --noEmit` + production build **passed**; targeted Playwright **7 passed** against a local gateway + dev server. Eleven commits (`918b44c`…`21bf4de`, 18:47–21:08) since the previous entry; grouped here by theme.

### What changed
- **Server-anchored game clock** (`game_clock.py`, `918b44c`/`9d72926`): the Lane day (240 s/day from 08:24 on day 0) is derived server-side — anchored at registration, first credential login, or explicit `POST /api/game/clock` (reward endpoints never auto-anchor); `resolve_day` honours the derived day once anchored so invented client `day_index` values can no longer farm per-day rewards, while unanchored legacy users keep their body day. New `test_game_clock.py` (+128) covers anchoring/derivation.
- **All 16 personas now keep Lane schedules** (`918b44c`): `LANE_NPCS` grew 10 → 16 (the former venue/home cast gained full schedules, outfits, bond notes and lines), so the README's "10 scheduled + 6 venue-only" split is retired everywhere. Lane walkers additionally gained segment-collision detours (`laneNpcs.ts`: point/segment distance + `findDetour`) so neighbours route around blockers instead of clipping.
- **BATISSE room editing** (`9fcd868`): gateway endpoints to add/remove/resize rooms and open doorways on the linked plan (load → mutate → `put_geometry` back through BATISSE's rebuild/validation, centroid/polygon helpers), with `BatisseService.put_geometry`.
- **Dynamic creation sites** (`0e810ab`, `cc7b7a7`): published user creations register physical street sites (`dynamicDestinationId`, `registerDynamicSite`/`makeDynamicSite` on North Avenue slots) so residents' places exist in the world alongside the 24 catalogue destinations; `CreatorPanel` gained the publish/manage surface.
- **Venue inhabitant persistence** (`0e810ab`, `cc7b7a7`): venue agents keep position/target/greeted/memories (bounded) across cell dispose/re-stream via a persisted map, snapshotted to the server (`GET /api/world/state` `venue_npc_state`) and hydrated on return; `inhabitantPositions()` exposes them for systems/debug. `WorldStreaming`/`VehicleController`/`WorldCanvas` updated around it (128/61/28 lines).
- **Supporting passes** (`e31ac07`, `b8bddc1`, `9d72926`, `0b367d1`): mission presentation + fashion panels/gameRuntime wiring, style-colour and auth touches, home-build/inventory/presence refinements. New/expanded suites: `test_game_clock.py`, `test_home_visit_access.py` (+89), `test_presence_multiprocess.py` (+34), `test_sso_and_gateway.py` (+82 net).

### Remaining gaps after this entry (honest)
- Counts are a dated snapshot at `21bf4de`; `a434ba6` (presence store models) plus uncommitted `presence.py` edits landed immediately after — re-run once settled before quoting 774/989 as current.
- Dynamic creation sites use a fixed slot ring (six North Avenue slots, hash-assigned); collisions beyond six live creations reuse slots — slot-contention behaviour is untested at scale.
- Server clock only binds once anchored, and anchoring never happens implicitly on reward paths — a legacy account that never logs in via credentials/registration/clock POST keeps trusting its body `day_index` by design.
- Full Playwright suite and live downstream (BATISSE room-edit round-trip, SSO) generation not exercised live this pass (targeted specs + unit suites only); physical-device checks remain open.

## 2026-12-15 (afternoon, newest-3) — Cross-worker presence, home-visit roles + expiry, wear mirroring

Verification this pass on a heavily moving tree (HEAD `845f222` + uncommitted parallel edits in `npcSchedule.ts`/`home_build.py`/`luna_tools.py`/`main.py`/`database.py`/`game.py`/`models_world.py`/`inventory_service.py` at run time): gateway pytest **766 passed, 9 skipped**; frontend Vitest **983 passed, 1 failed in 129 files** — `laneNpcs.test.ts` "comments on the player coat once, then cools down" reproduced on a targeted re-run (12 passed, 1 failed in that file) inside the parallel session's active schedule edits; `tsc --noEmit` + production build **passed**; targeted Playwright **7 passed** against a local gateway + dev server. The frontend failure is the parallel session's to finish; gateway/Playwright are green.

### What changed (`5aa3099`, `9fe546f`, `845f222`)
- **Cross-worker presence fan-out**: chat/emote/activity lifecycle events now `publish_event` to the outbox after local broadcast; other workers mirror remote players **and activities** (`_remote_activities`) so `activities_in_scope` is complete everywhere. Remote activities are joinable cross-worker under the same scope/proximity (`ACTIVITY_JOIN_RADIUS`)/capacity rules (lobby→active at minimum participants; host leave ends the mirror; dropping below minimum returns active→lobby), and starts dedupe against mirrors. Remote chat/emote delivery passes a gateway-installed block/mute `delivery_filter`.
- **Home-visit roles + expiry**: invites/sessions carry `role` (`visitor`|`collaborator`, additive columns); `VisitContext.can_edit` gates furniture writes — collaborators edit the host's home (rows + harmony recomputed under the host id, delete parity landed in `845f222`), plain visitors get `403`. Sessions expire 4h after acceptance (lazily marked `expired` on lookup). Revocation now also publishes a cross-worker `force_close`.
- **Wear mirroring**: `POST /api/wardrobe/items/{id}/wear` best-effort increments the gateway `GarmentWears` log so shell wears count toward ORVYNE-side history (`test_wya_wear_mirrors_into_gateway_wear_log`, landed in `845f222`).

### Remaining gaps after this entry (honest)
- One reproduced frontend failure (`laneNpcs` coat-cooldown) in the parallel session's in-flight `npcSchedule` rewrite; do not treat the frontend suite as green until it settles and the file is re-run.
- Cross-worker activity mirroring is event-snapshot based (owner's full payload replaces the mirror); concurrent joins from two workers converge via the owner's authoritative copy, but no conflict UI exists if payloads race.
- Full Playwright suite and live downstream generation not run this pass (targeted specs only); physical-device checks remain open.
- Counts are a dated snapshot around `845f222` on a moving tree — re-run once settled.

## 2026-12-15 (afternoon, latest-2) — Exact transfers, reconciliation audit, trade expiry, appearance versioning

Full re-verification this pass at HEAD `09f4c41`: gateway pytest **765 passed, 9 skipped**; frontend Vitest **983 passed in 129 files** (backend-only round); `tsc --noEmit` + production build **passed**; targeted Playwright **7 passed** against a local gateway + dev server.

### What changed (`c3df8f3`, `b5bdaf3`, tests `09f4c41`)
- **Authority contract restated**: `owned_items` is now documented in-code as the single answer to ownership; the wallet `owned` map is explicitly a legacy compatibility shadow (catalogue/stock still live in mall; WYA/thrift/creator data mirrored in).
- **Exact-or-refused transfers**: `transfer_mall_item` reconciles the sender up from wallet-held units (`legacy-reconcile:{txn}:{product}`, source `legacy`) when the mirror lags, then debits exactly `wanted` against an equal receiver grant — never a partial debit with a full credit. If neither record backs the quantity it raises `409 insufficient-owned` and `mall` rolls back the whole wallet transaction. Self-transfers refused (`422 self-transfer`) at both layers. Covered by `test_transfer_partial_unified_quantity_never_mints`, `test_transfer_reconciles_sender_from_wallet_before_exact_debit`, `test_transfer_to_self_is_refused`.
- **Read-only reconciliation audit**: `reconciliation_report()` + `GET /api/inventory/reconciliation` report wallet-vs-unified quantity mismatches (stock-capped), unknown products, non-positive quantities, and thrift purchases missing from the unified record, with checked-counts; startup backfill remains the only repair path. Covered by `test_reconciliation_report_flags_drift_and_unknown_products`.
- **Trade expiry**: `TradeOffer.expires_at` (additive migration) set 7 days out at creation, exposed in trade listings; `execute_trade` marks overdue offers `expired` and refuses with `409 trade-expired`. Covered by `test_expired_trade_cannot_be_accepted`.
- **Appearance content version**: every resolved spec carries `version` (sha256[:16] over avatar + rendered item fields incl. `owned`) that changes iff the rendered appearance changes; presence carries it as `appearanceVersion` and `sanitize_avatar` preserves `appearance_version`, so clients can cache/invalidate by content instead of timestamps. Covered by `test_appearance_version_changes_with_equipment`.

### Remaining gaps after this entry (honest)
- Reconciliation is per-user on demand + startup repair; there is no background sweep or alerting when the report shows drift (a failed startup backfill is logged and retried next start, surfaced only via this endpoint).
- Union reads (previous entry) can still transiently show wallet+unified divergence until reconciliation runs; exact transfers now refuse rather than paper over it.
- Full Playwright suite and live downstream generation not run this pass (targeted specs only); physical-device checks remain open.
- Counts are a dated snapshot at `09f4c41`; the parallel session may still commit — re-run once settled.

## 2026-12-15 (afternoon, newest) — XP anti-farming dedupe, journey vocabulary bridge

Full re-verification this pass at HEAD `f14e03b`: gateway pytest **759 passed, 9 skipped**; frontend Vitest **983 passed in 129 files**; `tsc --noEmit` + production build **passed**; targeted Playwright **7 passed** against a local gateway + dev server.

### What changed (`9dfc08b`, `adc65b5`, `f14e03b`)
- **Material-derived XP dedupe**: new `_activity_dedupe(kind, material)` (sha256, 24 hex chars) now keys every reward-bearing `_record_activity` call — outfit score/scan/save (slot+item pairs), wardrobe sync (sorted ids), TryOn/VELARIS generation (design id or parameter hash), Luna chat (date+message), furniture/space saves (entity ids), captures (PNG hash). Retries/replays/no-op re-saves award once forever in `progression_events`; genuinely new material still earns. Covered by `test_outfit_put_replay_does_not_farm_xp`.
- **Birthday/npc farming closed**: the +3 birthday friendship bonus now rides the once-per-day XP grant (`xp_awarded > 0`), and NPC conversation XP is once per NPC per day while friendship/familiarity still progress on every talk. Covered by `test_birthday_quest_replay_does_not_refarm_friendship`.
- **Journey vocabulary bridge**: `world_sessions.STAGE_FOR_EVENT` now also resolves the frontend ActivityBridge's `progressionEvent` names (`batisse_home_built`/`room_discovered`/`furniture_placed` → home; `wardrobe_synced`/`look_saved`/`tryon_generated` → style; `destination_visited` → home/discover with context rules; `velaris_design_generated`/`space_saved` → discover; `npc_conversation`/`shared_activity_completed`/`luna_chat` → belong) — previously bridge-driven progress silently never matched a stage. `batisse_home_built` is the one bridge kind whose XP is emitted at the journey endpoint (deduped by the bridge's `source_event`); all others are already recorded by their endpoints, so nothing double-awards. Frontend intents now carry `destinationKind` end-to-end (`ProgressionIntent` → `worldGateway` → `destination_kind`). Covered by three new `test_world_sessions.py` tests.

### Remaining gaps after this entry (honest)
- Dedupe is exact-material: varying a Luna message or re-scanning a tweaked photo is a "new" action and earns again — the gate stops replay farming, not determined grinding with novel inputs.
- NPC daily XP cap is calendar-day based in UTC with no per-day reset job needed (keys embed the date), but time-zone edges are untested.
- Full Playwright suite and live downstream generation not run this pass (targeted specs only); physical-device checks remain open.
- Counts are a dated snapshot at `f14e03b`; the parallel session may still commit — re-run once settled.

## 2026-12-15 (late afternoon, latest) — Server-resolved presence avatars

Full re-verification this pass at HEAD `c538276`: gateway pytest **754 passed, 9 skipped** (includes the previous pass's tests-only `12632a8` additions); frontend Vitest **983 passed in 129 files**; `tsc --noEmit` + production build **passed**; targeted Playwright **7 passed** (presence-affecting change, so the multiplayer/venue specs were re-run against a local gateway + dev server).

### What changed (`c538276`)
- **Presence never trusts the client avatar**: `appearance_service.presence_avatar()` projects the canonical spec into the presence wire shape (client-mirroring kind mapping, hex→int colours with defaults, fabric/ease passthrough) and `PresenceHub.set_avatar()` attaches it server-side (sanitized, persisted to the session record).
- **Unowned gateway items hidden remotely**: pieces whose ownership resolves `gateway`/`owned: false` are dropped from the remote rig projection, matching the outfit-save gate.
- **Reconnect-safe**: the server avatar is resolved at connect (overriding any resumed client-asserted session avatar), stamped on join/welcome payloads, and recomputed only when the client's avatar payload signature changes (outfit/profile save) — not on bare movement updates. Resolution failure logs a warning and falls back to the sanitized client payload rather than breaking the session (same pattern as server-enriched pets/Luna).
- Covered by `test_presence.py` (+66 lines) and `test_unified_inventory.py` (+29 lines); frontend unchanged (983 tests, green).

### Remaining gaps after this entry (honest)
- The sanitized-client fallback on resolver failure means a broken resolver would silently downgrade to client-asserted avatars (logged, but worth an alert if it ever fires repeatedly).
- Full Playwright suite and live downstream generation not run this pass (targeted presence/multiplayer specs only); physical-device checks remain open.
- Counts are a dated snapshot at `c538276`; the parallel session may still commit — re-run once settled.

## 2026-12-15 (late afternoon) — Reward/craft/gathered adapters, WYA browse-sync + scan compensation, expanded gate, gift idempotency

Full re-verification this pass at HEAD `ef84139` (tests-only `12632a8` landed right after the gateway run; implementation still landing in parallel): gateway pytest **745 passed, 9 skipped**; frontend Vitest **983 passed in 129 files**; `tsc --noEmit` + production build **passed**; targeted Playwright **7 passed** (`game-destinations.spec.ts` 1, `game-venue-presence.spec.ts` 1, `multiplayer.spec.ts` 5). This completes the adapter matrix: every `VALID_SOURCES` entry except the `legacy` backfill namespace now has a mirror writer.

### What changed (`74fdc01`, `134c670`, `6b7fc16`, `ef84139`)
- **Reward adapter**: `record_reward_unlock()` (source `reward`; `cosmetic:`/`blueprint:`/title identities) + `record_progression_rewards()` hooked into `progression_service.grant_rewards`/`award_xp` XP-threshold cosmetics, mission/invitation titles and garden/rooftop secret cosmetics; startup backfill back-copies reward + craft history.
- **Craft/gather adapters**: `record_craft_item()` (sources `craft`/`gathered`) with FIFO `consume_items()` debiting recipe inputs, wired into gather/start/complete paths in `crafting_service`.
- **Gift/trade landed + idempotent gifts**: transfer call sites committed (`mall.transfer_owned_item`, `execute_trade`); economy gifts derive `gift_id` from the client's idempotency key (`sha256(user:key)`) so retries return the same receipt with no duplicate transfer/notification.
- **WYA mirror convergence**: `sync_wya_wardrobe()` runs best-effort after every successful browse (upserts edits/additions, revokes deletions); Luna `outfit_upload` now mirrors too.
- **Scan compensation (no silent divergence)**: if recording ownership fails after WYA saved a scan (REST scan-add, Luna upload), the WYA garment is deleted and the caller gets an honest `503`/error result; mall-clothing purchases stay best-effort-logged (the paid purchase and its idempotency link row still commit).
- **Expanded ownership gate**: gated identities widened to `mall:`/`thrift:`/`creation:`/`cosmetic:`/`blueprint:` prefixes plus real catalogue product ids (metadata, top-level, or bare); the same `assert_gateway_ownership` now guards outfit PUT, saved looks, and Luna `wear_outfit`. Bare WYA/custom ids remain permissive by design.
- **Grant savepoint fix**: inserts run under `db.begin_nested()` — a lost insert race returns the winner's row without rolling back the caller's in-flight transaction (wallet/order rows included).
- **Appearance resolver widened**: prefixed identities plus bare mirrored ids (e.g. WYA scans) resolve as `gateway`-owned; truly external items stay `external`/`owned: null`.

### Remaining gaps after this entry (honest)
- Ownership enforcement is identity-based: a bare id that was never mirrored (custom/starter) is still allowed, so "no gateway claim" ≠ "verified owned" for those.
- WYA browse-sync is best-effort (logged on failure); the mirror converges on the next successful browse, not instantly.
- Full Playwright suite and live downstream generation not run this pass (targeted specs only); physical-device checks remain open.
- Counts are a dated snapshot at `ef84139` (+tests-only `12632a8`); the parallel session was still committing — re-run once settled.

## 2026-12-15 (afternoon, latest) — Marketplace/gift/trade mirroring, reconciling backfill, union reads

Full re-verification this pass on the current tree (HEAD `8f5c5c6` + uncommitted gift/trade wiring; implementation still landing in parallel): gateway pytest **734 passed, 9 skipped**; frontend Vitest **983 passed in 129 files** (previous pass's 1 failure + TS error fixed by the parallel session); `tsc --noEmit` + production build **passed**; targeted Playwright **7 passed** (`game-destinations.spec.ts` 1, `game-venue-presence.spec.ts` 1, `multiplayer.spec.ts` 5) against a local gateway (:8001) + dev server. This entry supersedes the previous entry's frontend in-flight caveat.

### What changed (`2cc7717`, `99428bf`, `8f5c5c6` + working tree)
- **Marketplace mirroring**: `record_marketplace_purchase()` (source `creator`, item `creation:{creation_id}`, txn `marketplace:{creation_id}`, kind by listing category) inside `creation_studio.purchase_listing`; second listing of the same creation does not duplicate the row.
- **Reconciling startup backfill**: mall quantities now converge on the wallet (grant shortfalls under `legacy-mall:{user}:{product}:v{version}:{target}` ids, debit excesses FIFO, stock-capped targets) instead of copy-once; thrift and marketplace history copied under their deterministic purchase transactions. Returns adjustments made.
- **Quantity primitives**: `total_quantity()`, `quantity_of()`, FIFO `debit()` (partial rows keep remainder, exhausted rows deleted, no-op `False` when short). Achievements `owned_count` and the game-state wallet `owned_count` now take `max(wallet, unified)`.
- **Union reads (never hide ownership)**: `_mall_owned_wardrobe_items` merges unified projection + wallet rows deduped by `item_id`; VELARIS `owned_product_ids()` unions unified + wallet; projection sources widened to `mall/velaris/gift/trade/legacy`. Wardrobe browse survives a WYA outage: gateway-held mall/thrift items still list with `wya_available: false` (a not-linked `424` still surfaces honestly).
- **Gift/trade transfer adapter**: `transfer_mall_item()` debits sender FIFO and grants receiver under a deterministic transaction id (`transfer` source added to `VALID_SOURCES`); production call sites in `mall.transfer_owned_item` / `execute_trade` and the economy gift endpoint (`gift:{gift_id}`) were **uncommitted in the working tree at verification** — treat gift/trade mirroring as in-flight until they land.
- **Frontend**: shop owned-badges prefer the unified inventory slice once loaded (`FashionPanels`); `ActivityBridge` dedupes progression by `idempotencyKey` (replayed event ids no longer double-count); appearance test mocks typed as `Promise<AppearanceSpec>` (clears the previous TS2322).

### Remaining gaps after this entry (honest)
- Gift/trade mirroring call sites uncommitted at verification; `reward`/`craft` sources still have no adapters. WYA/custom items remain ownership-permissive on outfit save by design.
- Union reads can briefly double-list quantity if wallet and unified disagree mid-migration; reconciliation converges them at startup, but concurrent multi-process writes before mirroring existed are covered only by that convergence.
- Full Playwright suite and live downstream generation were not run in this pass (targeted specs only); physical-device checks remain open.
- Tree was still moving at verification (working-tree changes in `game.py`, `progression_service.py`, tests) — re-run suites once settled; counts above are a dated snapshot, not a freeze.

## 2026-12-15 (afternoon, later) — Ownership enforcement, canonical appearance, WYA/thrift mirroring, event idempotency

Implementation still landing in parallel during this docs pass (HEAD `5e025d5` 13:46 → `5a192f7` 13:49, plus an uncommitted `test_fashion_ecosystem.py` edit). Verified on the current tree: gateway pytest **729 passed, 9 skipped**; frontend Vitest **981 passed, 1 failed in 129 files**; `tsc --noEmit` **1 error** — both frontend issues are in the parallel session's newest appearance wiring (`gameRuntime.test.ts` mock typing, TS2322 `never[]`); production build + targeted Playwright (7/7) from the previous pass this afternoon were **not** re-run. This entry supersedes the previous entry's "thrift/WYA still legacy" gap for writes (reads still legacy where noted).

### What changed (`2851a31` → `5a192f7`)
- **Outfit ownership enforcement** (`bbbe963`): `inventory_service.owns()` + `assert_gateway_ownership()` refuse an outfit save referencing an unowned `mall:` item (`409 item-not-owned`), wired into the identity outfit PUT alongside the existing VELARIS catalogue check. Only unambiguous gateway ids are gated; WYA-owned and custom/starter ids stay permissive.
- **Canonical appearance resolver** (`48e13b7`, frontend wiring `5a192f7`): new `appearance_service.resolve_appearance()` + `GET /api/identity/appearance` — one read-only render spec (avatar profile + equipped rows, slot→attachment map incl. head/joint-aware jewellery slots, per-item `ownership`/`owned` flags: gateway true/false, external `None`). New `appearanceApi.ts` client wired through `gameGateway`/`gameRuntime`. Resolver never invents ownership.
- **WYA + thrift mirroring** (`5e025d5`): `record_wya_garment()` (source `wya`, txn `wya-add:{item_id}`, kind via `kind_for_wya_category`) hooked best-effort into the WYA scan-add path (failures logged, save still succeeds); `revoke_wya_item()` on wardrobe delete; `record_thrift_purchase()` (txn/item `thrift:{listing_id}`) inside the thrift buy transaction. `VALID_SOURCES` gained `wya`. VELARIS `owned_product_ids()` went unified-first (`mall:` rows) with wallet fallback.
- **Frontend inventory slice** (`2851a31`): `loadOwnedInventoryOnce()` after mall/VELARIS buys, `inventory.loadOwned/owns` service, and `gameState` selectors (`selectOwnedItemIds`, `selectOwnsItem`, `selectOwnedQuantity`, `selectOwnedItemsOfKind`) driven by the unified record.
- **World event idempotency** (`451e40c`, tests `16d4430`): `WorldEventBus` accepts `idempotencyKey`, delivers each key at most once (bounded 2048-key seen-set), duplicate emits return the event undelivered — safe for reconnect/retry replays.

### Remaining gaps after this entry (honest)
- Frontend is mid-flight: 1 Vitest failure + 1 TS error in the parallel session's appearance test mock; gateway suite is fully green. Re-run once it settles — do not treat the frontend counts as final.
- Reward/craft/creator/gift ownership sources are defined (`VALID_SOURCES`) but have no mirror adapters yet; WYA wardrobe reads still come from WYA itself (only writes/deletes mirror), and WYA/custom outfit items remain ownership-permissive by design.
- Appearance resolver is read-only server-side; frontend consumption landed the same afternoon (`5a192f7`) and is exactly where the in-flight typing error sits.
- Full Playwright suite, production build, live downstream generation and physical-device checks were not re-run in this pass.

## 2026-12-15 (afternoon) — Backend split, unified inventory, venue/home cast (post-doc commits)

Verified in this workspace during this docs pass (implementation continuing in parallel; HEAD advanced `c655b89` → `16e5250` while writing — counts re-checked after the latest commits): gateway pytest **725 passed, 9 skipped**; frontend Vitest **980 passed in 129 files**; `tsc --noEmit` + production build **passed**; Playwright targeted specs **7 passed** (`game-destinations.spec.ts` 1, `game-venue-presence.spec.ts` 1, `multiplayer.spec.ts` 5) against a local gateway (:8001) + the config's dev server. The full Playwright suite and live downstream generation were not re-run in this pass. This entry records the commits that landed after the previous entry was written (2026-12-15 11:40 → 13:09) plus the inventory read-path switch (committed as `43f5d55` mid-pass); the root `README.md` was updated in the same pass (its edits were swept into `16e5250`).

### What changed
- **Backend split** (`50e4246`): `database.py` (2,123 lines removed → 302-line compatibility shim) split into `db_base.py` + 13 `models_*.py` modules (accounts, companion, core, creation, game, inventory, journey, luna_state, presence, social, style, world, world_objects); eight route groups extracted from `main.py` into `routes_*.py` (communities, creations, marketplace, memories, pets, photo_albums, stories, world_objects) plus `gateway_helpers.py`. `main.py` is now ~7.1k lines — the remaining routes still mount from there. Structural only; the full gateway suite is green.
- **Unified inventory** (`4baf3b2`, `c655b89`, read-path switch `43f5d55`): new `inventory_service.py` (314 lines) + `OwnedItems` model (`models_inventory.py`). Mall/VELARIS purchases mirror into `owned_items` inside the purchase transaction (idempotent by `transaction_id` + `item_id`, replay-safe); the legacy wallet ownership stays written for compatibility. `backfill_unified_inventory()` runs at startup with deterministic `legacy-mall:{user}:{product}:v1` ids (re-run-safe, returns rows created). `_mall_owned_wardrobe_items` now serves `mall_wardrobe_projection` (unified) first and falls back to the legacy wallet only until a wallet has been mirrored; the projection's `source` label is unified to `mall_purchase`. Covered by `tests/test_unified_inventory.py` (idempotent grant, purchase mirroring, replay-safety, unified-first read with legacy fallback, backfill idempotence).
- **Venue/home NPC cast** (`21a6849`): six personas added (lumi, orin, mia, sora, noor, juno) → 16 total in the one `PERSONAS`/friendship table; Theo's interests and relationships extended. `VenueLifeLayer.nearest()` plus `WorldCanvas`/interaction wiring make venue staff talkable through the same conversation path as Lane neighbours, so familiarity, outfit memory and relationship notes continue across the door. Covered by `test_npc_city.py` (venue cast talkable, one friendship across locations, full-cast payload).
- **Game runtime/gateway sync** (`d66edae`, `21a6849`): `gameGateway`/`gameRuntime` gained the sync used by the co-edit/live surfaces; `InteractionSystem`/`WorldStreaming`/`systems.test.ts` updated accordingly; `venueLife.test.ts` extended.

### Counts corrected in the root README (were stale)
- Achievements/Codex: **54** in 6 families (Moments 14, People 10, Style 10, Missions 8, Wardrobe 8, Places 4) — README previously said 44. (`game_achievements.py`'s module docstring still says 44/four families; the code list is authoritative.)
- Missions: **12** (`game_missions.MISSIONS`) — README previously said 10.
- Lane neighbours: **10 scheduled** (`npcSchedule.ts`), **16 personas** in total — README previously said 5.

### Remaining gaps after this entry (honest)
- `main.py` remains ~7.1k lines with many routes not yet extracted; the split is structural, not a completed modularisation.
- Unified inventory is authoritative for mall/VELARIS reads only; thrift/reward/craft/WYA paths still read legacy records until migrated and validated the same way. The legacy-wallet fallback in the wardrobe read path is intentional and removable once backfill coverage is proven.
- The 6 venue/home personas are talkable with durable friendship but have no Lane schedule or street presence; only the 10 Lane neighbours walk the street.
- Full Playwright suite, live WYA/TryOn/VELARIS generation, and physical-device checks were not re-run in this pass.

## 2026-12-15 - Continuous city, shared venues, live co-editing, fashion + product-loop completion (Priorities 2/4/5/6)

Verified in this workspace (production preview :4173 + gateway :8001): gateway pytest **717 passed, 9 skipped**; frontend Vitest **972 passed in 129 files**; `tsc --noEmit` + production build **passed**; Playwright `game-destinations.spec.ts` **1 passed** (E glide in → walk out → walk in through both door gaps), `game-venue-presence.spec.ts` **1 passed** (two clients, venue scope isolation + movement), `multiplayer.spec.ts` **5 passed**. Note: parallel sessions were concurrently refactoring the shell/runtime/systems during this pass; the work below was landed surgically around theirs and absorbed into `game/world/systems/WorldStreaming.ts` et al. — re-run the full suites after any further parallel commits.

### Priority 2 — continuous city (street hidden/teleport-fade removed)
- **Avenues re-laid out** (`destinations.ts`, `district.ts`, `props.ts`, `minimap.ts`): East/West Avenues moved x=±24 → **±48**, North Avenue z=-52 → **-84**, `CITY_BOUNDS` widened to ±62/−96. Every interior lot (lobby 4.4 m + depth ≤26 m) now fits between its facade and the next street/building; a new unit test proves **no permanent district/Lane/street-props collider crosses any of the 24 room interiors**. Museum entrance moved z=-12 → -16.5 to clear the boutique trial-room partition. North-ave backdrop infill and connector hedges that intersected lots were removed; skyline/street-base/minimap roads moved with the grid.
- **Walk-through transitions** (`systems/WorldStreaming.ts`, extracted during the parallel WorldCanvas split): the nearest interior builds in place on approach (18 m prefetch, 30 m dispose with hysteresis), colliders/bounds **union** with the street's, and the player crosses facade→lobby→venue gaps with position/yaw/pitch/camera untouched — **city geometry stays rendered** (no `cityRoot` hiding, no fade, no spawn snap). Zone flips (presence scope/HUD `onPlace`) when the front-wall plane is crossed (`isInsideVenueRoom`). E at a door glides the centre line at walking pace. Map-travel/resume keep their explicit teleport. Vehicle-only door blockers stop the car driving through doorways; parking/driving state survives as before.
- **NPCs/Luna cross physically**: `VenueLifeLayer` wanderers now walk doorway → lobby centre → pavement point and back (previously they vanished for 3 s at the threshold); stationed staff still hold posts. Luna/pet follow through the same gaps by continuous lerp (no follower snap on walk-throughs; snaps remain only on teleports).

### Priority 4 — multiplayer completion
- **Remote companions render in the game shell**: `lib/presence` companion colours now survive normalisation, `usePresence` publishes the player's real Luna appearance (shell/eye/accent/accessory) instead of a hardcoded antenna, and `RemotePlayerLayer` draws each peer's Luna (at their shoulder, mode-aware) plus their first pet — in city, home and venue scopes alike. Server-side `share_in_presence` gating unchanged.
- **Persistent shared venue objects**: `world_objects` gained opt-in **shared rows** (`shared:<location>` owner, never for `home`): transitions serialise under the shared lock, `GET /api/world/objects?location_id=…` merges shared rows over legacy per-user rows (late joiners load the room's current state), and the row `version` (= interaction_count) rides presence broadcasts so peers apply changes **in version order**. Venue requests now send `shared: true`.
- **Real-time co-editing in the game**: CreatorPanel's new **Co-edit live** session connects to `studio:<creation>` (role-checked at handshake), streams cursor/selection/live transforms (peer drags never touch your selected object), and saves through versioned documents with a three-way **merge on 409** (conflicts reported, local kept). Backend: scene objects may carry stable `id`s (validated unique in `validate_scene`), and `merge_scene` keys legacy objects by asset+occurrence so two sofas no longer collapse into one merge key.

### Priority 5 — fashion pillars
- **TryOn**: live yaw/turntable rate now feeds cloth inertia (`motion.turnRate` → tangential solver channel in `lib/avatar.ts`; WorldCanvas/PlayerController pass play yaw-rate and creator turntable rate), so spinning in the fitting room moves the cloth. Fit-report ease/fabric already flow preview → worn outfit.
- **VELARIS**: mesh generation now **persists the design save** (deterministic id from parameters; `GET /api/jewellery/saved-designs` lists them), the workshop lists "my designs" with **Wear this design** (regenerates the mesh, wears with design metadata), and the current workshop piece gained a Wear button. Catalogue pricing/ownership/equip were already server-authoritative and remain so; generated GLB data-URIs still cannot persist as outfit `asset_url` (gateway rejects inline data by design — the saved design parameters + parametric fitted piece carry over).
- **BATISSE**: furniture **scale** end-to-end (type, gateway clamp 0.5–2 persisted, 2D Bigger/Smaller + scaled plan rects, 3D mesh/collider/grow-in, creator-import mapping); **drag-to-move** furniture on the 2D plan (room assignment follows the drop); **live 2D→3D preview** while editing (new `home.previewChanged` event — renders without firing progression or persisting; closing without Save restores the saved build). Room resize/move, per-zone paint, floors and BATISSE upload already existed; uploaded plans still do not rebuild the fixed 3D house walls (rooms drive furniture/paint/zones only).

### Priority 6 — product loop
- **Destination visits**: entering a venue through the world session now also banks the destination visit (`world_objects.record_destination_visit`) and emits commission `venue_visited` progress — the District Atelier Tour step now names the real `jewellery-district` door (legacy `velaris-atelier` ids alias both ways), so walking/driving there and stepping in completes the loop step. The Book of Fate wider-world chapter counts these server visits.
- **Missions**: presenting a look now requires standing at the mission stage (UI gate with distance in Challenge + runtime guard; gateway already validates `location_id` and pays idempotent server-side rewards once).
- **Albums/photos**: captures inside a venue are titled/located by that venue (destination id + name), not "Lane".
- Wallet→inventory (mall/VELARIS purchases), WYA wardrobe projection, mission rewards, stories (Book of Fate signals) and Creator Studio → home placement were already wired and tested; the gaps above were the disconnected ones found.

### Remaining gaps after this entry (honest)
- Only the nearest interior is built; inactive lots behind neighbouring facades are empty yards (walkable, undressed). Full multi-venue simultaneous rendering would need the sparse-lot dressing pass.
- Luna/pet followers lerp through doorways (they can clip a frame edge if the player hugs the wall); no navmesh pathing.
- Shared-object versioning covers venue lights/climate/doors; home-object state stays per-user by design. Presence transport is still the DB outbox (Redis optional/unverified).
- Co-editing transforms are nudge-stepped in the drawer (the full gizmo editor remains the Studio surface); saved-layout sharing and live co-editing are now both real but distinct, as documented.
- VELARIS generated meshes render in-session; persistent wearing uses saved parameters + fitted parametric piece (data-URI outfits are rejected by design).
- Physical gamepad/touch/audio verification and live downstream generation quality remain untestable in this headless environment.

## 2026-12-14 - Physical venue lots (interiors at their real doors)

| Check | Result |
|---|---|
| Frontend Vitest (full) | **873 passed in 118 files** |
| TypeScript `tsc --noEmit` / production build | **passed** |

### What changed

- **Interiors no longer stream into a far grid (x≥400).** Every destination now stands physically behind its own facade (`venuePlacement`/`localToWorld`/`worldToLocal`/`venueWorldBounds` in `game/world/destinations.ts`): the venue is rotated so its entrance gap faces the street, its front wall lands exactly at the back of the lobby, and colliders/seats/interactive positions/NPC loops are rotated to match. The lobby back wall and its colliders are removed so the venue shell itself closes the lobby; the dark portal panel hides the moment the room is active.
- **Street isolation while inside.** All exterior geometry (Lane/avenues/district/props/home) now lives under one `cityRoot` group (`scene.ts`); entering a venue hides that root (plus lane NPCs and traffic), so neighbouring buildings that would overlap a deep lot never clip through the room. Remote avatars in the same venue scope stay visible. Exit restores visibility, portals and the exact street return spot.
- **Player state preserved.** The doorway fade still conceals the short inward step (lobby trigger just inside the threshold → venue spawn a few metres in), so position/yaw/pitch, avatar, Luna, pet, the parked car and the clock survive exactly as before. Saved far-cell resumes are detected and fall back to the threshold spawn instead of stranding the player outside the room.
- **Tests.** `destinations.test.ts` now proves every interior's entrance faces its street, its front wall sits `LOBBY_DEPTH` behind the front line, its spawn is inside its physical bounds, and coordinates round-trip under rotation.

### Remaining gaps after this entry

- Only the active room is rendered, so neighbouring venues' latent lots may overlap on paper; that overlap is invisible because street geometry is hidden inside and interiors are disposed on exit. A full city re-layout with deeper lots remains future work.
- Venue-interactive sharing is live within one gateway instance/outbox transport, not yet a durable shared world edit (each user keeps their own persisted state).
- `laneNpcs.test.ts` simulations are slow under the concurrent per-frame skirt cloth; cloth LOD gating helps runtime tiers but sim tests without a player still run full-detail cloth.

---
## 2026-12-14 - World continuity follow-up (venue presence + persistent interactions)

| Check | Result |
|---|---|
| Frontend Vitest (full) | **866 passed in 117 files** |
| Targeted (venueObjects, worldObjectsApi, usePresence) | **15 passed** |
| TypeScript `tsc --noEmit` / production build | **passed** |

### What changed

- **Venue-scoped presence in the game shell.** While a player is inside a streamed destination the presence socket now uses `venue:<destinationId>` instead of the whole-city `city` scope (home visits keep `home:<host>`). Players only see/chat/emote/share activities with people in the same venue, remote avatars are no longer broadcast across unrelated cells, and the presence `room` label follows the real place. Reconnect resumption is still keyed by scope.
- **Persistent venue interactive state.** Venue lights, climate controls and doors now round-trip through the gateway's existing per-user `/api/world/objects` state machine instead of living only in the streamed cell's memory. Opening a venue loads that user's saved state for the destination; toggling an object applies the same transition locally, persists it, and reconciles with the gateway's authoritative state. Offline/in-flight failures keep the optimistic local state, so the world stays playable and nothing is faked.
- **Shared venue interactions.** A persisted environment toggle also broadcasts an `object` presence message to everyone in the same venue scope, and peers apply each nonce once. Two visitors in the same room now see the same lights/climate/door state without a second protocol. New pure helpers (`game/world/venueObjects.ts`) and gateway client (`game/net/worldObjectsApi.ts`) are unit-tested.

### Remaining gaps after this entry

- Interior cells are streamed behind facades, not one physically merged city block (doorway fade hides the swap; the geometry merge is still future work).
- Venue-interactive sharing is live within one gateway instance/outbox transport, not yet a durable shared world edit (each user keeps their own persisted state).
- `laneNpcs.test.ts` simulations are slow (120 s+) under the concurrent per-frame skirt cloth; cloth LOD gating helps runtime tiers but sim tests without a player still run full-detail cloth.

## 2026-12-14 - Priority 1 persistent world + Priority 2 shared avatar (game shell)

| Check | Result |
|---|---|
| Frontend Vitest (full) | **847 passed, 2 failed** — the 2 failures are `laneNpcs.test.ts` timeouts from the concurrent Priority 3/5 per-frame skirt-cloth cost (passes at a 150 s timeout; not caused by this work — cloth is now LOD-gated for reduced/culled rigs) |
| Targeted frontend (settings, destinations, district, avatar*, garmentFit) | **passed** |
| TypeScript `tsc --noEmit` / production build | **passed** |
| Backend avatar generation + outfit + presence | **41 passed** (incl. new canonical face tests) |
| Playwright `game-destinations.spec.ts` | **1 passed** — Lane door prompt → E into the Museum cell → walk-out to the exact return spot → lobby walk-in re-entry, zero page errors |

### What changed on 2026-12-14

- **24 destinations in the game shell on continuous streets** (`game/world/destinations.ts` pure site/cell layout + `district.ts`): East/West Avenues + North Avenue + Lane connectors extend the walkable/drivable city (bounds rect, perimeter colliders everywhere, avenue lamps, Studio Green plaza). Every destination fronts a lot with a signed facade, collided door gap and lobby; the Museum re-fronts the west Lane lot.
- **Streamed interiors**: crossing a lobby (or E at the door, or Map → Visit) builds only that venue (`lib/venues3d` blueprint) into its far cell (x≥400 grid), swaps colliders/bounds to the cell, and snaps Luna/pet along; facades distance-LOD by tier, NPC rigs by the existing LOD, cloth relaxation gated to full-detail rigs. Walking out of the shell entrance gap (or E on its door) returns to the exact street spot; the car stays parked where it was (portal entry on foot parks it first). Venue interactives work in place: benches/furniture are sittable, lights/climate/doors toggle session state, service doors open WYA/TryOn/VELARIS/Luna drawers over the live world, and two ambient venue NPCs stroll/greet inside. Resume saves now carry `place` (destination + exact cell spot/pitch + street return) alongside vehicle, seat, camera and clock.
- **Shared avatar finished**: canonical `face` section (brows, nose scale, mouth, eye colour, blush) in the frontend normaliser and backend `canonical_manual_spec` (presence re-canonicalisation carries it automatically); the creator now edits the whole saved spec (skin really recolours skin, hair style/colour, height/build/shoulders/head/legs, face, optional photo-derived body) and persists it through `/api/identity/avatar` + `/api/avatar/model`, retiring the device-local preview scale for spec-carrying bodies. Headgear/face/hair scale with `head_scale`; garments attach to joints (head jewellery to the head pivot, trouser thighs to legs, top sleeves, hand-hung bag); GLB garments and generated VELARIS jewellery are bounding-box fitted; image/asset URLs flow wardrobe/shop/jewellery → Look → saved outfit → 3D world and presence.

### Remaining gaps after this entry

- Interior cells are streamed behind facades, not one physically merged city block (doorway fade hides the swap; the geometry merge is still future work).
- ~~Venue interactive state (lights/climate/doors) is session-resident~~ — resolved in the 2026-12-14 world-continuity follow-up above (gateway-persisted per user and shared to venue peers).
- `laneNpcs.test.ts` simulations are slow (120 s+) under the concurrent per-frame skirt cloth; cloth LOD gating helps runtime tiers but sim tests without a player still run full-detail cloth.

## 2026-12-12 - current verified state (supersedes the Phase 7 table below)

| Check | Result |
|---|---|
| Gateway pytest, full suite | **571 passed, 9 skipped** (99.3 s) |
| Frontend Vitest | **542 passed in 76 files** |
| TypeScript `tsc --noEmit` | **passed** |
| Production build | **passed** |
| Targeted Playwright - wardrobe hangers, venue coverage, venue studio | **9 passed, 5 skipped** |
| Playwright - saved look sync from TryOn | **1 passed** |
| Playwright - venue-scoped presence and remote companions | **1 passed** |
| Playwright - two-editor studio sync and conflict preservation | **1 passed** |
| Playwright - three-visitor venue render baseline | **1 passed** (~54-60 fps; ~403-435 draws; ~32-33 MB heap per client) |
| Playwright - in-world service doors | **1 passed** (WYA and TryOn open over the world and return without losing context) |

### What changed on 2026-12-12

- **In-venue travel**: every destination venue now offers a Travel panel with category and text filters, so users can move between all 24 destinations without returning to the Studio catalogue (`VenueExplorer.tsx`, `worldDestinations.ts`).
- **Luna Studio command**: `studio` / `go to studio` now opens the World Creation Studio through routing instead of reporting that pathfinding is not implemented; it refuses during a home visit (`useLunaController.ts`, `BatissePage.tsx`).
- **Build warning removed**: the ineffective dynamic `social.ts` import was replaced with the static import already present through `SocialPanel`, eliminating the chunk warning.
- **Wardrobe hangers verified in a browser**: all WYA garments render on hangers or shelves, follow assigned rooms, survive reloads, and complete looks save/restore.
- **Venue coverage verified**: all 24 catalogue destinations load real explorable venues with clean exits.
- **Venue-scoped presence**: visitors in the same public venue see one another's coarse position, ordered avatars, a shared Luna companion and shared pets, and can chat, emote and run shared activities inside the venue. The browser test opens two real accounts in the same venue, asserts remote avatars/companions, exchanges chat and completes an activity join.
- **Multiplayer render baseline**: a three-client venue test verifies two remote avatars per client and records live stats (~54-60 fps; ~403-435 draws; ~32-33 MB heap per client in this workspace).
- **Ambient NPC dialogue**: venue NPCs still patrol with collision avoidance, and pressing E near one now opens a short, scripted, venue-specific dialogue line. No model or memory is claimed.
- **Shared editing sync**: the Studio polls the creation being edited. A clean editor adopts a newer version automatically; an editor with unsaved work keeps it and shows a "newer shared version" notice with an explicit, lossy-by-choice reload. A two-editor Playwright test proves both paths and that a collaborator's save never silently discards local edits.
- **Controller UI navigation**: non-world routes now support D-pad/left-stick focus movement, A activation and B focus exit, with a persisted remapping dialog in the account cluster (`gamepadUi.ts`, `useGamepadUiNavigation.ts`, `ControllerSettings.tsx`).
- **Cloth self-collision**: the position-based cloth solver now has a deterministic spatial-hash pass that separates non-adjacent vertices while excluding structural/bending neighbours; the torso drape enables it. Unit tests cover separation, neighbour exclusion and determinism (`clothSimulation.ts`, `clothSimulation.test.ts`, `garmentFit.ts`).
- **In‑world service doors:** WYA House and Luna Lounge now sit on ORVYNE Lane. Pressing E opens the service overlay over the home world and returns to the same street position, preserving avatar and outfit.
- **In-world services**: the Luxury Shopping Avenue, Jewellery District and Wellness Centre now contain physical service doors for WYA, TryOn, VELARIS and Luna. Interacting opens the real service in a modal over the still-mounted venue, so the avatar, outfit and world context survive; closing returns to the same place. Standalone routes remain available as optional tools (`worldServices.ts`, `WorldServiceOverlay.tsx`, `venues3d.ts`, `VenueExplorer.tsx`).

## 2026-12-14 - Priorities 4-7 session (home visits, living city, creator loop, splits)

Verified in this workspace after the session: gateway pytest **679 passed, 9 skipped**; frontend Vitest **844 passed in 114 files**; `tsc --noEmit` passed; production build passed. (The tree also carries a concurrent writer's in-progress destination-streaming work in `WorldCanvas.tsx`; it typechecks and tests green alongside this session's changes.)

### Priority 4 — home ownership and social visits (done in the game shell)

- **Host home now actually loads for visitors.** `GET /api/game/home/build?host_user_id=…` (`home_build.visit_allowed`) returns the host's rooms, furniture, wall paint, floor style and lighting exactly as saved, gated by active visit session / host policy (friends/public/invite/private), with blocks overriding every policy. The game shell swaps the displayed build on visit (teleporting the visitor inside), keeps the visitor's own build untouched underneath, restores it on exit, and makes Home Build fully read-only while visiting. A failed load (revoked/expired) is reported as an error — the old code showed the visitor their *own* home while claiming it was the host's.
- **Paint/floor save bug fixed:** the frontend sent camelCase (`wallColors`, `floorStyle`, `roomFunctions`) but the backend only accepted snake_case, silently dropping paint/floor/function saves. Both spellings are now accepted; the client sends canonical snake_case.
- **Multiplayer movement/presence in the game shell** (previously unused there): one authenticated presence socket per screen — `city` scope on the Lane, `home:<host>` while visiting (server re-validates admission per message and closes revoked sockets, which ends the visit cleanly). Remote visitors render as rigged avatars with their outfits, walk-cycle interpolation, chat, emotes and server-owned shared activities (dance circle, outfit swaps, …) in the Friends drawer ("Neighbours here now"). New: `game/state/usePresence.ts`, `game/world/remotePlayers.ts`.

### Priority 5 — a genuinely more alive Lane

- Cast grew 5 → 10: Petra (boutique shopkeeper), Omar (market vendor/delivery), Bea (jewellery apprentice/shopper), Otto (night watch), Rhea (Studio 12 tutor), each with outfits, hourly lines, schedules, backend personas (friendship points, outfit memory, relationship mentions in dialogue), and friendship web notes.
- **Weekend routines:** neighbours with a weekend table follow it on Lane days 5–6 of each 7-day cycle (market day, Saturday boutique rail, open-studio class…).
- **Door-aware pedestrian steering** (`waypointFor`): neighbours enter/exit the boutique and café through their doorways instead of walking through shopfront walls.
- **Relationship lines:** when a bonded neighbour stands nearby, the talk prompt carries their bond note (e.g. Ines on Mara's doorstep coffee).
- **Ambient traffic:** two delivery cars loop the Lane (`world/traffic.ts`) and brake for the player stepping in front; they never brake for someone behind.

### Priority 6 — creator and progression ecosystem

- **Studio drawer is now a real creation loop:** create creations, publish to the marketplace (labelled pending moderation until approved — search only shows active listings), discover/buy residents' work with ORV, and **place owned creations into your actual game home** (server-recorded ownership; scene furniture assets map onto home pieces with colour/yaw, unmappable assets skipped honestly and counted).
- **Progression connected:** furniture placed via Home Build/imports now counts toward the Interior Designer career (`careers.count_requirement` includes the game home build tally).
- **Missions:** two new chain missions (Petra's *Brave Rail*, Omar's *Market Morning*) — 12 total, chain verified linear to the *Lane Icon* finale. Daily quests gained six destination templates referencing real Studio-catalogue venue ids (Luxury Shopping Avenue, Jewellery District, ORVYNE Museum, Botanical Gardens, Furniture Market, Wellness Centre) gifted by the new cast; birthday quests now cover all ten personas.
- Not done here: entering those 24 destination interiors from the game shell is the concurrent Priority-1 streaming work in `WorldCanvas.tsx` (present in tree, verified green, not authored in this session); the gizmo co-editor with live cursors remains in the Studio web workspace by design.

### Priority 7 — polish and splits

- `WorldCanvas.tsx` extractions this session: `remotePlayers.ts`, `traffic.ts`, `homeAppearance.ts` (paint/floor/lighting application), `waypointBeacon.ts` — each with unit tests. The remaining monolith is the main effect (now entangled with the concurrent destination-streaming work); splitting it further should happen inside that workstream, not against it.
- `applyTier` per-frame cost was audited — already identity-guarded; no change needed.
- **Not done (honest gaps):** no licensed authored asset replacements were produced (all visuals remain the procedural, dependency-free set documented in `report/ar-vr/ASSETS.md`); no real-device pass (physical gamepads, microphones/speech recognition, weak-GPU profiling) was possible in this environment — existing unit/E2E coverage for input paths stands, device verification remains open.

### Phase 5 - Looks sync (2026-12-12)

- Added `lib/looks.ts` helpers for saved-look outfit/preview/garment extraction and try-on payload construction, with unit tests.
- TryOn now lists saved looks, can save the current garment + worn outfit as a look, and can wear a saved look. Wearing one persists the outfit through the shared identity API, so the home, street, mall, TryOn and avatar studio all use the same look.
- The home studio already restored saved looks; both entry points now share the same saved-look data and avatar state.
- Browser coverage: `tests/e2e/looks-sync.spec.ts` saves a look, wears it from TryOn, and verifies `/api/identity/outfit` persisted both slots.

### Remaining current gaps

- Shared editing is near-real-time (5 s polling) and conflict-safe, but not cursor-level co-editing; movement sync is still venue/mall-scoped rather than one seamless city map.
- WYA/TryOn/VELARIS/Luna now open through physical venues, but the world is not yet one continuous street network; travel between venues still uses the Travel panel.
- Whole-world (not venue-only) multi-user performance measurement and live-avatar cloth motion remain unblocked follow-ups.
- Trained VELARIS classifiers, photoreal avatar reconstruction, live Luna/VELARIS providers and the Redis adapter are optional upgrades; deterministic/local paths and the database outbox are operational and verified.

---

## Phase 7 (2026-12-11) - historical verified state

| Check | Result |
|---|---|
| Gateway pytest, **full suite including both WebSocket files** | **562 passed, 9 skipped** (65.6 s) |
| Frontend Vitest | **444 passed in 60 files** |
| TypeScript `tsc --noEmit` | **passed** |
| Production build | **passed** |
| Playwright Studio (incl. live editor viewport and 3D venue) | **3 passed** |
| Playwright world controls | **14 passed** |
| Playwright world objects + presence | **4 passed** |
| Playwright WYA wardrobe journey (with deterministic slow inventory load) | **passed repeatedly** |

There is no longer a Starlette WebSocket deadlock to exclude: `test_presence.py` and
`test_home_visit_access.py` use the real-uvicorn support in `tests/ws_support.py`.

### What Phase 7 added
- A real Three.js viewport inside the world editor (picking, move/rotate/scale gizmos, snapping via
  the editor core, multi-selection deltas, preview, undo/redo integration).
- Real enterable 3D interiors for every destination in the catalogue, wired from the Explore tab,
  with collision, touch controls, persisted interactive state and an exit.
- The Phase 6 streaming policy applied to actual renderers (frustum culling, distance LOD, bounded
  proxy-geometry cache, shadow/animation LOD) with measured FPS/draw-call instrumentation.
- Root-cause fixes for the WYA browser journey (initial inventory response race and ambiguous
  nearest-station prompt) plus a monotonic inventory-revision guard with unit tests.

### Remaining gaps after Phase 7
- Venues now include ambient NPC inhabitants with collision-aware patrol routes and opt-in
  location-specific procedural ambience; per-venue scripted crowds and positional audio sources
  are still a product enhancement.
- Collaborative live editing sessions in the viewport are not implemented (saved-version
  collaboration still works through the existing creation APIs).
- Remote Luna/pet companion state is sanitised by the gateway and synchronised into remote avatar
  entries in the main world; a dedicated browser test for two users seeing each other's companions
  has not been run.
- Story landmarks now fire inside 3D venues: entering a matching destination advances `explore`
  objectives and using a matching interactive advances `interact` objectives, with the gateway
  still validating that it is the player's current objective. Chapter scripting beyond that is
  unchanged.
- Redis is an optional transport and is unverified without a broker; the database outbox is the verified default.
- VELARIS classification and avatar reconstruction have operational deterministic/parametric
  fallbacks plus optional external upgrades. See `ORVYNE_DEPENDENCY_READINESS.md`.
- Touch (on-screen joystick) and gamepad are supported in the main world through
  `usePlayerControls`, and the venue explorer adds full first-person gamepad intent. Controller UI
  navigation/remapping is now implemented on non-world routes.

---

## Historical baseline (Phase 6, 2026-12-11)

The table below is the Phase 6 record kept for comparison. It was not re-executed for this entry.

| Check | Result |
|---|---|
| Gateway pytest (full, no exclusions) | **561 passed, 9 skipped, 0 failed** (90.5 s) |
| Frontend Vitest | **406 passed in 57 files** |
| TypeScript `tsc --noEmit` | **passed** |
| Production build | **passed** (360 ms) |
| Playwright Studio journey (`studio.spec.ts`) | **1 passed** |
| Playwright in-world objects (`world-objects.spec.ts`) | **1 passed** |
| Playwright world-controls regression (`world-controls.spec.ts`) | **14 passed** |
| Playwright venue + editor integration (`venue-studio.spec.ts`) | **2 passed** |
| Playwright venue/editor performance (`venue-performance.spec.ts`) | **1 passed** (60 fps; 1227 ms venue open) |
| Playwright WYA station journey, repeated | **3 passed** |

Commands:

```bash
cd ar-vr && PYTHONPATH=backend python3 -m pytest -q
cd ar-vr/frontend && npm test && npx tsc --noEmit && npm run build
cd ar-vr/frontend && PLAYWRIGHT_CHANNEL=chrome npx playwright test --workers=2
```

## Not re-run in this session

- The full Playwright suite (targeted specs only).
- The complete WYA wardrobe journey beyond the stabilised station test.
- FPS/memory profiling of the whole world (venue and editor were measured).
- Live WYA/TryOn/VELARIS generation beyond health checks; the AI experience live model path was not exercised.
- Manual multi-process presence verification beyond the automated cross-process tests.

## Cumulative product capabilities

- **Identity & home**: ORVYNE accounts with JWT isolation, BATISSE floor plans to walkable homes, furniture, collections, captures, mall wallet/ledger, vehicles, day/night/weather/seasons.
- **Companions**: one persistent, customisable Luna per user (follow, avoidance, recovery, summon, in-world speech); up to two persistent pets with needs, care and 3D behaviour; Luna reminders and a cross-system daily briefing.
- **Intelligence**: Luna chat with explicit mock/live modes, memory with opt-out, proactive suggestions, living NPCs with personas and per-user relationship memory, and coordinated fashion/architecture/jewellery/world/organisation agents.
- **Society**: friends, invitations, permissioned home visits with revocation, presence, chat/emotes, mall activities, and persistent communities with roles, privacy, moderation and a shared wall.
- **Progression**: five mastery pillars plus six career tracks and skills driven by real activity, with idempotent in-world credit and XP rewards.
- **Continuity**: unified ORVYNE Memories timeline across six source systems with filters, pagination and bounded favourites.
- **Phase 6 venue & studio layer**: three real explorable 3D venues (museum gallery, wellness lounge, furniture atelier) entered from the destination catalogue with first-person movement, collision, touch controls, interactive objects and measured performance; a Three.js World Creation Studio with translate/rotate/scale gizmos, snapping, click and marquee selection, hierarchy, inspector, undo/redo, venue-bound layout persistence with per-user isolation.
- **Phase 6 creation & experience layer**: persistent interactive world objects; 23-destination discovery catalogue; user-generated environment/building/object documents with immutable versions, collaborators, grouping and an editor core; virtual-credit marketplace with moderation, wishlists, ratings, reviews, ownership records, blocking and content reports; four optional replayable stories with achievements; private/friends/public photo albums over existing captures; honest AI experience generation boundary.

## Known gaps and limitations

1. **3D venue coverage** is complete: all 24 catalogue destinations have real explorable interiors with collision, interactives, ambient NPCs and in-venue travel.
2. **Editor depth**: world-space gizmo only (no local-space toggle or transform reset); real-time co-editing now exists (live cursors/selection/transforms, merge-on-conflict) but the in-game drawer path is nudge-stepped — the full gizmo editor remains the Studio surface. See the 2026-12-15 entry above.
3. **Photorealistic avatars** are an optional upgrade over the operational parametric/photo-derived avatar; no trained reconstruction model is bundled.
4. **Distributed presence**: automated cross-process tests pass (including a test that starts two real gateway processes), but manual verification is still outstanding and `PresenceHub` remains single-process without a broker for horizontal scale.
5. **Remote Luna and pet companions** are verified in mall and venue presence (server-sanitised cosmetics only); cross-venue position continuity is not carried.
7. **WYA wardrobe browser journey**: the flaky `interaction-systems.spec.ts:578` journey remains tracked until repeatable browser-test success is demonstrated.
8. **WebSocket pytest lifecycle**: the earlier deadlock in `test_presence.py` and `test_home_visit_access.py` was traced to a closed Session being reused in the presence handler (pooled-connection leak) and fixed. Both suites now pass repeatedly and run inside the full suite. A Starlette TestClient limitation remains for nested connections, but it no longer reproduces here.
9. **Downstream live services** are required for WYA/TryOn/VELARIS generation; the gateway reports `degraded` rather than faking results.
10. **TryOn** is image-based + parametric 3D fitting, not cloth simulation. **VELARIS** uses deterministic fallbacks when trained models are absent.
11. **Multiplayer** is partial: mall/venue presence, venue chat/emotes/activities, friends/visits, shared activities, venue-scoped remote avatars/Luna/pets and conflict-safe shared editing exist; in-game co-editing transforms are nudge-stepped (full gizmo co-editing is Studio-only), home movement sync is partial, and horizontal presence scaling still relies on the DB outbox (Redis optional/unverified). See the 2026-12-15 entry above.
12. **Phase 6 remaining layers**: resolved in Phase 7. The catalogue is bound to 24 real 3D venues, the editor has a Three.js viewport, stories fire 3D triggers, and streaming/LOD policy is wired into the renderer. Marketplace previews remain metadata.
13. **AI experience generation** live path is unverified; in mock mode it correctly returns an explicit 503 blocker.
14. **Communities** have one wall (no threads) and no community-level report queue; the global moderation queue handles reports. Invitations from the UI are friend-only.
15. **Careers** have two templates per track and small rewards; reputation tiers now unlock premium wholesale SKUs and wholesale discounts for player boutiques, but career-specific rewards remain small.
16. **Luna briefing** is on demand (no push) and has no events section because events are not built.
17. **NPC dialogue** is persona-composed, not LLM-generated; NPC-to-NPC relationships are static notes.
18. **Agents** are deterministic read-only advisers; live model orchestration is unverified.
19. **Companions/pets** are owner-only in 3D; pet needs decay on read; reminders are announced only while the tab is open.
20. **Performance** has venue FPS/draw-call instrumentation, renderer LOD/streaming policy and a three-client venue baseline, but no whole-world FPS/memory budget and no large-scale multiplayer load measurement.
21. **Luna follow** is collider-aware steering with recovery, not full navmesh pathfinding.
22. **Cross-platform**: responsive desktop/mobile-browser layout exists, but touch gestures and controller support are not implemented.
