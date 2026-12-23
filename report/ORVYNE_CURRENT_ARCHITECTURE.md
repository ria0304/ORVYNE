# ORVYNE Current Architecture

**As-built, 2026-12-11** · Repository `main` (`15cef25`) · Evidence: source + executed test suite.

This is the "before" picture. It describes what runs today, with measured facts rather than intentions.

## 1. System context

```mermaid
flowchart LR
    U([User in browser]) --> FE["ar-vr/frontend<br/>React 19 + Three.js + Vite"]
    FE -->|"HTTPS Bearer JWT"| GW["ar-vr/backend gateway<br/>FastAPI :8001"]
    FE -->|"WebSocket /api/world/presence"| GW
    GW -->|"HTTP adapters"| B["BATISSE :9001"]
    GW -->|"HTTP adapters"| W["WYA :9002"]
    GW -->|"HTTP adapters"| T["TryOn :9003"]
    GW -->|"HTTP adapters"| V["VELARIS :9004"]
    GW --> DB[("Coordination DB<br/>SQLite dev / Postgres prod<br/>78 tables")]
    B --> BDB[("BATISSE DB")]
    W --> WDB[("WYA DB")]
    T --> TDB[("TryOn DB")]
    V --> VDB[("VELARIS DB")]
```

- The browser only talks to the gateway.
- Each downstream project keeps its own storage.
- `luna-stylist-main` is a standalone Luna client + BFF that the gateway does not require.

## 2. Frontend structure

_Refreshed 2026-12-23 (the rest of this document is the 2026-12-11 snapshot). The multi-route dashboard described in the original version no longer exists._

```mermaid
flowchart TB
    subgraph Shell["main.tsx → OrvyneGame.tsx - one shell, one scene"]
        WC["WorldCanvas<br/>mounted once for every screen"]
        UI["Screens · HUD · drawers · panels"]
        RT["GameRuntime<br/>game state · gateway client · actions"]
    end
    RT --> NET["game/net + lib clients<br/>typed gateway calls"]
    RT --> WR["world/worldRuntime.ts<br/>via worldRuntimeBridge.ts"]
    UI --> RT
    WC --> WR
    NET --> GW["Gateway :8001"]
```

Key frontend facts:

- `main.tsx` mounts only `OrvyneGame`; there is no react-router dock any more. `game/OrvyneGame.tsx` is the shell that wires screens, HUD, drawers, presence and the permanently mounted `WorldCanvas`.
- `game/runtime/` (`gameRuntime.ts`, `gameGateway.ts`, `gameState.ts`, `useGameRuntime.tsx`) is the single coordination point for feature state; panels should go through it rather than calling the API directly.
- `game/world/worldRuntimeBridge.ts` connects the React runtime to the headless world in `world/worldRuntime.ts`; rendering lives under `game/world/` (`WorldCanvas`, systems, NPC simulation, remote players, vehicles).
- UI is organised as `game/screens/`, `game/ui/` (`Drawers.tsx` renders every drawer id, `SideBar.tsx` the navigation) plus domain folders (`game/avatar/`, `game/luna/`, `game/net/`), with pure logic under `lib/` and colocated Vitest files.
- Data-driven pieces that work well: `worldDestinations.ts` (26 destinations), `venues3d.ts` (26 interiors + shared asset factory), `interactions.ts` (13 object kinds), `roomFunctions.ts` (12 room functions), `worldStreaming.ts` (LOD/frustum/LRU).

## 3. Gateway structure

_Refreshed 2026-12-23 (the rest of this document is the 2026-12-11 snapshot)._

```mermaid
flowchart LR
    subgraph Gateway["FastAPI gateway (main.py 570 lines + routes/ 50 files)"]
        AUTH["auth.py - ORVYNE JWT"]
        ROUTES["routes/ - one router per API area"]
        DOM["domain packages<br/>world · npc · luna · fashion · presence · home"]
        ADAPTERS["services/ - batisse, wya, tryon, velaris, ..."]
        WORKER["job_worker - durable outbox jobs"]
    end
    ROUTES --> DOM
    DOM --> ADAPTERS
    Gateway --> DB[("coordination DB<br/>194 tables across models/")]
    WORKER --> DB
```

- `main.py` is now a slim application factory (lifespan, middleware, router registration); endpoint groups live under `routes/` (50 modules) and domain logic in packages such as `world/`, `npc/`, `luna/`, `fashion/`, `presence/` and `home/`.
- `auth.py` owns `/api/auth/*`; `/api/health`, `/livez`, `/readyz` and `/metrics` live in `routes/meta.py`.
- Persistence: the coordination database is modelled under `models/` (194 tables). Production uses the Alembic chain (`ar-vr/backend/alembic/versions`, through `0027`); development and tests keep `create_all` plus additive in-place migrations.

## 4. Domain modules in the gateway

| Module | Role |
|---|---|
| `auth.py` | Accounts, JWT, downstream link/login |
| `mall.py` | Wallet, ledger, purchases, transfers, trades (server-authoritative) |
| `presence.py` / `presence_store.py` | Real-time neighbourhood presence + distributed outbox |
| `progression_service.py` | Five-pillar mastery, XP rules, titles, cosmetics, commissions hook |
| `world_objects.py` | Kind-based interactive objects + destination visits |
| `creation_studio.py` | Creations, versions, collaborators, marketplace, stories, albums, creator profiles |
| `story_service.py` / `album_service.py` | Story progression, photo albums |
| `luna_*.py` (10 modules) | Luna chat, context, intent, memory, tools, proactive, reminders, briefing, companion |
| `crafting_service.py`, `commission_service.py`, `communities.py`, `careers.py`, `harmony_service.py`, `pet_service.py`, `npc_dialogue.py`, `memory_service.py`, `avatar_generation.py`, `avatar_reconstruction.py`, `home_generation.py`, `home_glb_export.py` | World capabilities |
| `model_readiness.py`, `ml_adapters.py`, `experience_ai.py` | AI capability readiness and adapters |

## 5. Data model groups (78 tables)

| Group | Example tables |
|---|---|
| Identity | `accounts`, `users`, `user_profiles`, `avatar_profiles`, `avatar_equipped_items`, `downstream_links` |
| Home & world | `house_assignments`, `room_saves`, `furniture_saves`, `world_states`, `player_state`, `interactive_object_states`, `world_destination_visits`, `npc_states` |
| Inventory & economy | `inventory_states`, `mall_wallets`, `mall_orders`, `mall_order_lines`, `mall_transactions`, `gift_transfers`, `trade_offers` |
| Social | `friend_requests`, `friendships`, `user_blocks`, `user_mutes`, `notifications`, `user_reports`, `home_visit_invites`, `home_visit_sessions` |
| Progression | `mastery_progress`, `progression_events`, `activity_events`, `commissions`, `crafting_*`, `resource_*` |
| Luna & AI | `luna_state`, `luna_companions`, `luna_messages`, `luna_memory`, `luna_proactive_*`, `luna_reminders`, `luna_confirmations` |
| Creation & content | `creations`, `creation_versions`, `creation_collaborators`, `marketplace_listings`, `marketplace_reviews`, `marketplace_wishlists`, `marketplace_purchases`, `creator_profiles`, `story_progress`, `photo_albums`, `photo_album_items` |
| Real-time | `presence_sessions`, `presence_events` |

## 6. Multiplayer as it exists

_Refreshed 2026-12-23 (the rest of this document is the 2026-12-11 snapshot)._

- `presence/` package (hub, store, activity, sanitize, constants): WebSocket presence with server-validated payloads, speed/vehicle clamps, interest-radius filtering for movement updates, venue-scoped and home scopes, reconnect resume, party targeting and remote-player mirrors.
- `presence/store.py`: shared sessions, an append-only event outbox and a per-consumer delivery journal (ack/retry/dead-letter); Redis is an optional session transport wrapped in a database fallback, and the database outbox stays authoritative.
- Multi-gateway upkeep: heartbeats, unhealthy-instance detection, session takeover with lease rebalancing, id-reuse guards on resume, and a bounded send timeout that drops unresponsive consumers instead of stalling fan-out.
- Shared activities are server-owned with membership/proximity checks and CAS-versioned state; exactly one worker wins completion. Parties, coordinated travel, lease-owned world instances and real-time collaborative studio/home editing sit on the same session layer.
- Validated by two-process tests (presence, chat, activities, connection replacement), in-process two-hub tests (CAS, delivery journal, failover), and multi-player convergence tests; full movement sync between every scene remains incomplete.

## 7. AI surface

- Readiness: `model_readiness.py` (statuses `NOT_CONFIGURED` … `READY`, never claiming READY without inference).
- Adapters: `ml_adapters.py` (structured results, no fabricated predictions).
- Luna: gateway orchestration + WYA as live text provider (`LUNA_CHAT_MODE=live|mock`), explicit fallbacks.
- Downstream ML (VELARIS classifiers) is checkpoint-blocked; deterministic fallbacks ship.

## 8. Testing reality

_Refreshed 2026-12-23. Current counts and known failures live in `ORVYNE_IMPLEMENTATION_STATUS.md`; volatile numbers are not repeated here._

- Gateway pytest is green file-by-file across every test module; WebSocket tests run against real uvicorn processes and the presence suite includes two-process scenarios.
- Frontend unit tests, typecheck and the production build pass; Playwright specs exist for the whole shell and the full suite is only partially green.
- Root CI (`.github/workflows/ci.yml`) runs backend tests with coverage, a PostgreSQL production-validation job, subproject suites, frontend checks, lint, dependency audit, compose validation and a Docker stack smoke.

## 9. Honest summary

_Refreshed 2026-12-23._

The system is now a working **persistent world runtime** on a well-tested integration platform: one auth boundary, one coordination database, adapted domain services, a single-shell 3D client with one runtime, server-owned world sessions and presence, and durable outbox/job processing with recovery. The 2026-12-11 gaps named here (no runtime abstraction, no destination lifecycle, no unified activity/event contract, no server-owned world session) have since been addressed.

What is still open is proof rather than structure: performance budgets on mid-range hardware and phones, real-device mobile testing, a consistently green full E2E suite, Redis presence verified outside CI, and deployment/CD. Multiplayer also still lacks full movement sync between every scene.
