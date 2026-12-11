# ORVYNE Architecture Audit

**Date:** 2026-12-11 · **Scope:** local repository at `main` (`15cef25`) · **Method:** source inspection plus executed test suites. No remote operations.

This document is the evidence base for the redesign. It records what exists, what it is worth, and what blocks a persistent-world architecture. It deliberately does not repeat the product vision; that lives in `ORVYNE_TARGET_ARCHITECTURE.md`.

## 1. Measured baseline

| Check | Command | Result |
|---|---|---|
| Gateway pytest | `cd ar-vr && PYTHONPATH=backend python3 -m pytest -q` | **562 passed, 9 skipped** (91.9 s) |
| Frontend unit (spot) | `npx vitest run src/lib/worldDestinations.test.ts` | 6 passed |
| Frontend unit (reported) | `npm test` per `ar-vr/reports/ORVYNE_IMPLEMENTATION_STATUS.md` | 444 passed in 60 files |
| TypeScript | `npm run typecheck` | passes |
| Production build | `npm run build` | passes |

The suite is healthy. The architecture problem is not correctness; it is **shape**.

## 2. What the repository actually is

Six independently developed projects in one tree:

| Component | Size / shape | Own storage | Auth |
|---|---|---|---|
| `ar-vr/backend` gateway | FastAPI, `main.py` 7,055 lines, 266 route decorators, 78 tables in one `database.py` (1,893 lines) | `arvr_integration.db` (SQLite) / Postgres | ORVYNE JWT (HS256, token version) |
| `ar-vr/frontend` | React 19 + Three.js; `BatissePage.tsx` 4,197 lines, `ThreeViewer.tsx` 1,777 lines, 120 lib modules | none (localStorage for settings/journey) | Bearer token |
| `batisse` | FastAPI floor-plan pipeline + React editor | own SQLite | service token only |
| `WYA` | FastAPI wardrobe + Luna LLM router | own SQLite | own project auth |
| `TryOn` | FastAPI fitting + procedural garment | own SQLite | guest id / PIN |
| `VELARIS` | FastAPI jewellery design/CAD | own SQLite | public routes |
| `luna-stylist-main` | small FastAPI BFF + React chat | none | own |

Everything the user sees flows through the gateway, which adapts to four downstream HTTP services. Downstream databases are never merged, by design.

## 3. Where the current architecture is genuinely good

Do not discard these:

1. **One authenticated user boundary.** The gateway is the only trust boundary; the browser never talks to downstream services directly.
2. **Coordination state is already user-scoped and persistent.** Navigation, furniture, inventory, looks, world state, avatar, NPC state, wallet/ledger, social graph, visits, progression, Luna memory all live in one schema with additive migrations (`database._apply_additive_migrations`).
3. **Server-authoritative economy.** `mall.py` performs purchases, transfers and trades in locked transactions with idempotency and an append-only ledger.
4. **Presence already has a distributed design.** The in-process hub owns sockets; `presence_store.py` provides a DB-backed session/outbox layer (Redis adapter exists but is unverified). Home scopes are access-checked, not just trusted.
5. **A real destination catalogue with real interiors.** 26 destinations in `worldDestinations.ts`; every destination has a matching interior blueprint in `venues3d.ts` (verified by set difference), and `VenueExplorer` renders them with collision, interactions and streaming.
6. **Streaming and LOD policy exist as pure, tested functions** (`worldStreaming.ts`), used by real renderers.
7. **AI readiness is honest.** `model_readiness.py` never claims `READY` without a real inference, and adapters never fabricate predictions.
8. **Progression already has a five-pillar model** with per-event XP rules (`progression_service.EVENT_XP_RULES`), thresholds, titles and cosmetics.

## 4. Structural problems

### 4.1 The frontend is a dashboard shell with a world page inside it
`App.tsx` is a `react-router` dock with routes `/`, `/studio`, `/avatar`, `/wardrobe`, `/tryon`, `/jewellery`, `/luna`. The world is one route (`BatissePage`, which also renders the home). Wardrobe, TryOn, VELARIS and Luna are separate pages, not places in the world. The user's mental model is "open an app", not "be somewhere".

### 4.2 One page is the runtime
`BatissePage.tsx` (4,197 lines) owns scene state, player, collision, furniture, HUD, stations, mall, presence, Luna, pets, social, crafting, memories and the whole UI. `ThreeViewer.tsx` (1,777 lines) is the renderer *and* much of the simulation loop. There is no runtime abstraction with subsystem boundaries; there is one big component and a pile of helper modules. `useHUD.ts` is a good instinct (one owner for UI state) but only covers UI.

### 4.3 The gateway is a single 7k-line module
`main.py` imports 30+ domain modules and declares 266 endpoints. Responsibilities are separated as *modules* (e.g. `mall.py`, `presence.py`) but composed as one flat router. There is no service registry, no world session concept, and no single event bus: events exist in pieces (`presence` outbox, `ActivityEvents`, `ProgressionEvent`, `emit_world_event`) with no common contract.

### 4.4 Two parallel notions of "destination"
- `worldDestinations.ts` + `VenueExplorer` + `/api/world/destinations/visits` — the actual explorable venues.
- `DistrictVenue` (`district.ts`) + street/mall venues inside the main 3D scene.

They overlap conceptually but have different ids, lifecycles and persistence. A destination can be a 3D interior in one system and a street shopfront in another with no shared identity.

### 4.4b Gameplay progression is split across three stores
- Server: `progression_service` (MasteryProgress, ProgressionEvent, commissions, titles).
- Server: `ActivityEvents` (activity history).
- Client: `journey.ts` (Home → Style → Shop → Discover → Drive → Belong), stored only in localStorage, per device.

A user's "journey" does not exist to the server, and server progression does not know about world activities. They cannot see each other, so no quest or achievement can span them.

### 4.5 Multiplayer is a presence side-channel
`presence.py` shares coarse position, facing, room, avatar palette, companion cosmetics, chat, emotes and small cooperative activities. It is **not** a world simulation: the server does not own objects, there is no interest management beyond scope names, no shared editing, and public scopes are limited to `"mall"`. Venue interiors and home interiors are not presence scopes at all (only `home:<host>` for visits). This is a reasonable *presence* layer, but it is not the world state bus the product needs.

### 4.6 No common activity/event contract
An action such as "complete a festival story in a venue" touches: venue interact → `world_objects` state → `story_service` advance → `progression_service` XP → `ActivityEvents` history → possibly a commission. Each hop is an ad-hoc call site in `main.py`. There is no single `WorldEvent` envelope, no subscription model, and no way to add a new activity without editing the gateway.

### 4.7 Destination lifecycle is implicit
A venue's lifecycle is scattered: open in `StudioPage` state → `visitDestination` API call → `VenueExplorer` mount → object interactions → unmount. There is no explicit `discover → load → initialize → enter → interact → persist → exit → unload` contract, so every new destination re-implements the parts it needs.

### 4.5b Default presence scope is wrong for a world
`BatissePage` connects presence with scope `'mall'` whenever the user is anywhere in the main world (`presenceEnabled = mallLevel !== null || visitingHostId`). A user walking their neighbourhood is advertised to the mall scope. This is a symptom of the missing destination concept.

### 4.8 Downstream services are capabilities, not world systems
WYA, TryOn, VELARIS and BATISSE are reached through HTTP adapters from gateway endpoints, then rendered as *station modals* or *separate pages*. They do not participate in a common world context (which venue, which activity, which player), but the data they need (outfit on avatar, garment on avatar body, jewellery on display case) is exactly world state.

## 5. Duplicated responsibilities

| Responsibility | Implementations |
|---|---|
| Avatar appearance | Gateway `avatar_profiles`, frontend `avatar.ts`/`avatarModel.ts`/`avatarIdentity.ts`, TryOn garment fitting, `AvatarStudio` page |
| Luna | Gateway `luna_*.py` (10 modules), WYA `luna_router.py`, `luna-stylist-main` BFF+UI |
| Destination | `worldDestinations.ts`/`VenueExplorer` vs `district.ts` venues |
| Progression | `progression_service`, `ActivityEvents`, client `journey.ts` |
| Presence | `presence.py` hub + `presence_store.py` + frontend `usePresence`/`presence.ts` |
| Wardrobe | WYA service, gateway adapter, `WardrobeWorkspace`, `wardrobe3d.ts` |

## 6. Missing abstractions

- **World runtime**: a place owning active scene, player, entities, interaction and event dispatch.
- **Destination descriptor + lifecycle**: data-driven scene definition with a uniform session contract.
- **World event envelope**: one typed event for all activities.
- **World session / instance**: what a player is "in", with authority and membership.
- **Activity definition**: declarative list of world activities that map to events and rewards.
- **Server-side journey/quest state** spanning world activities.
- **AI capability registry used by the world** (the readiness module exists but is not the world's interface).

## 7. Risk register (summary)

| Risk | Severity | Mitigation direction |
|---|---|---|
| Rewriting `BatissePage` destructively | High | Strangler: extract runtime, keep page as host |
| Splitting the gateway database | High | Keep one coordination DB; add tables additively |
| Presence scope change breaking tests | Medium | Default scope must remain compatible during migration |
| Multiplayer authority overreach | High | Server authoritative for persistent state; client prediction only for local movement |
| MMO-scale claims without load testing | High | Document measured capacity only |

Full detail is in `ORVYNE_MIGRATION_ROADMAP.md` and `ORVYNE_ARCHITECTURE_ACCEPTANCE.md`.
