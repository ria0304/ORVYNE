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

```mermaid
flowchart TB
    subgraph Shell["App.tsx - dashboard shell (react-router dock)"]
        R1["/ → BatissePage (the world + home)"]
        R2["/studio → StudioPage (explore, editor, market, stories, albums)"]
        R3["/avatar → AvatarStudio"]
        R4["/wardrobe → WyaPage"]
        R5["/tryon → TryOnPage"]
        R6["/jewellery → VelarisPage"]
        R7["/luna → LunaPage"]
    end
    subgraph World["BatissePage (4,197 lines) - de-facto runtime"]
        TV["ThreeViewer (1,777 lines)<br/>city + district + mall + home render loop"]
        HUD["useHUD + WorldHud<br/>panels, stations, inventory"]
        SYS["stations (wardrobe, fitting room,<br/>display case, workbench)"]
        SOC["social, presence, pets, crafting,<br/>memories, Luna HUD/companion"]
    end
    R1 --> World
```

Key frontend facts:

- `App.tsx` (321 lines): auth gate, dock navigation, avatar/outfit lifting, routes.
- `BatissePage.tsx` (4,197 lines): the world. Owns scene, player, collision, furniture, HUD, mall, presence, stations, Luna, pets, social.
- `ThreeViewer.tsx` (1,777 lines): renders home geometry, the city (`city.ts`), the district (`district.ts`) and the mall; also runs the frame loop.
- ~120 pure modules under `lib/` with colocated tests (444 tests in 60 files per the status report).
- Data-driven pieces that work well: `worldDestinations.ts` (26 destinations), `venues3d.ts` (26 interiors + shared asset factory), `interactions.ts` (13 object kinds), `roomFunctions.ts` (12 room functions), `worldStreaming.ts` (LOD/frustum/LRU).

## 3. Gateway structure

```mermaid
flowchart LR
    subgraph Gateway["FastAPI gateway (main.py 7,055 lines, 266 route decorators)"]
        AUTH["auth.py - ORVYNE JWT"]
        DOM["domain modules imported by main.py"]
        ADAPTERS["services/ - batisse, wya, tryon, velaris, garment_geometry, health, http_client"]
        PRES["presence.py hub + presence_store.py"]
        PROG["progression_service.py"]
    end
    DOM --> ADAPTERS
    DOM --> PROG
    Gateway --> DB[("database.py - 78 tables")]
```

- `main.py` imports 30+ modules and declares most endpoints inline.
- `auth.py` owns `/api/auth/*` (4 router routes: register, login, me, logout).
- Persistence: one `database.py` with 78 `__tablename__`s, SQLAlchemy declarative, additive migrations applied at startup (`_apply_additive_migrations`, `init_db`).
- Alembic exists (`0001_coordination_baseline`, `0002_luna_proactive_state`) but the runtime migration path is the additive one.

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

- `presence.py`: single-process WebSocket hub, server-validated and clamped payloads, public scope `mall` and private `home:<host>` (access-checked against visit sessions / policy / blocks).
- `presence_store.py`: cross-process sessions + append-only event outbox in the coordination DB (verified by cross-process tests); Redis adapter exists but is unverified without a broker.
- Shared activities (`dance_circle`, `fountain_photo`, `high_five`, `outfit_swaps`, `decorating_together`, `co_shopping`) are server-owned with membership and proximity checks, persisted as `ActivityEvents`.
- Not present: shared object ownership/versioning, interest management, reconnection reconciliation, venue-scoped presence, authoritative movement validation beyond clamping.

## 7. AI surface

- Readiness: `model_readiness.py` (statuses `NOT_CONFIGURED` … `READY`, never claiming READY without inference).
- Adapters: `ml_adapters.py` (structured results, no fabricated predictions).
- Luna: gateway orchestration + WYA as live text provider (`LUNA_CHAT_MODE=live|mock`), explicit fallbacks.
- Downstream ML (VELARIS classifiers, CatVTON) is checkpoint-blocked; deterministic fallbacks ship.

## 8. Testing reality

- Gateway: 562 pytest tests, 9 skipped; WebSocket tests run against real uvicorn (`tests/ws_support.py`).
- Frontend: 444 vitest tests in 60 files; typecheck and production build pass.
- Playwright: 100+ E2E specs exist under `ar-vr/frontend/tests/e2e`; full suite is not consistently green (see `ORVYNE_ACCEPTANCE_REPORT.md`).
- CI (`.github/workflows/ci.yml`): backend pytest, frontend checks, compose validation, docker smoke, Playwright job.
- Downstream project suites are not run by root CI.

## 9. Honest summary

The system is a well-tested **integration platform**: one auth boundary, one coordination database, four adapted domain services, and a large but working 3D client. It is not yet a **persistent world runtime**: there is no runtime abstraction, no destination lifecycle, no unified activity/event contract, no server-owned world session, and the "game progression" is split between a server mastery system and a browser-local journey. The redesign in the other documents addresses exactly those gaps while keeping the working platform intact.
