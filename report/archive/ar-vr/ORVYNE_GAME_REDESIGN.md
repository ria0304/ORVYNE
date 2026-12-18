# ORVYNE — Game Redesign Document (Phase 1)

**Status:** approved with changes. First playable slice implementation in progress.
**Baseline commit:** `01c6fed` (`main` worktree clean at audit time).
**Date:** 2026-12-13.
**Source of truth:** Part B of the redesign prompt, narrowed only by A0 and the seven approved changes below.

## Approved changes

1. Work only on local files. Do not send or publish anything online.
2. The frontend is rewritten in place under `ar-vr/frontend/`. Before deletion, the folder (without `node_modules`) is copied outside the project; the backup path is reported to the user.
3. Reward idempotency keys are one per **user + mission + reward kind**. Keys never include stars. Replaying a mission pays nothing extra; this is tested.
4. WYA is the only wardrobe and outfit store. TryOn fits and previews only; its garment and outfit storage endpoints are removed.
5. Mall clothing purchase is a real flow: try on, buy, the item appears in the player's WYA wardrobe, and the player is charged exactly once. It is backend-only in the slice; no shop UI is added yet.
6. VELARIS has **no real priced catalogue** today (`/api/trends` is trend content, not shop inventory), so the jewellery boutique stays out until an authored priced catalogue exists.
7. Only endpoints required by the first slice (plus the explicitly requested mall clothing purchase) are built now. Later systems add their own endpoints.
8. Slice: title → avatar → arrive home → pick a look at the mirror → walk to the neighbour → stars, coins, XP, unlock → reload.
9. Assets: all slice assets are procedural (no third-party files). Future CC0 proposals are recorded in §8.0 with licences.
10. Side bar on desktop keeps the full game menu: **Missions, Map, Wardrobe, Fitting Room, Jewellery, Home Build, Shop & Inventory, Friends, Stories, Memories, Studio, Luna, Settings**. On phones show five main items — **Missions, Map, Wardrobe, Shop, Phone** — and put the rest under **More**. Fitting rooms and the jewellery boutique are places the player walks to; their side-bar entries open a route/waypoint, not a service page.

---

## 0. Status of this phase

| Item | Status | Evidence |
|---|---|---|
| Codebase inspection | **VERIFIED** | Routes, adapters, frontend modules and tests inspected directly |
| Current backend test baseline | **VERIFIED** | `602 passed, 9 skipped` via `PYTHONPATH=backend python3 -m pytest -q` |
| Current frontend unit baseline | **VERIFIED** | `687 passed` in `87` files via `npm test` |
| Current TypeScript baseline | **VERIFIED** | `npm run typecheck` exits cleanly |
| Target game shell | **NOT TESTED** | Not implemented yet; this document is the gate |
| First playable slice | **NOT TESTED** | Blocked on approval and implementation |
| Per-service endpoint plan | **VERIFIED (design)** | Exact client/gateway/upstream calls listed in §4 |
| Live-service health, 60 fps GPU run | **BLOCKED** | Needs running services and a real GPU session |

No stubs count as verified. A down service will produce an in-game failure message, never a fabricated success.

---

## 1. What ORVYNE is being changed into

ORVYNE becomes a **single persistent fashion-lifestyle game**:

- One always-mounted renderer, one scene, one game loop, one input system.
- Title screen → avatar creation → arrival at your home → play.
- Core loop: **mission → travel → style / build / shop → get rated → earn coins and XP → unlock → next mission**.
- The 3D world is the product. Menus are slim overlays and drawers, never separate web pages.
- No dashboards, SaaS forms, login-per-service, or embedded service frontends.
- Non-violent, no energy timers, no loot boxes, no real-money purchases, no body shaming.

The client keeps a local game store for responsiveness, but the gateway is authoritative for XP, coins, inventory, ownership and mission completion. Every grant is idempotent and happens once.

---

## 2. Current system audit

### 2.1 Frontend (`ar-vr/frontend`)

- React 19 + Vite + Three.js, `BrowserRouter`, route pages plus workspaces.
- ~51,000 lines under `src/`; principal offenders:
  - `pages/BatissePage.tsx` 4,873 lines
  - `components/ThreeViewer.tsx` 1,909 lines
  - `components/VenueExplorer.tsx` 1,703 lines
  - `hooks/WorldHud.tsx` 1,143 lines
  - `pages/StudioPage.tsx` 1,034 lines
  - `lib/npcs.ts` 1,005 lines
  - `lib/venues3d.ts` 1,333 lines
  - `lib/city.ts` 801 lines
  - `styles/global.css` 2,693 lines
- Current `App.tsx` is an app shell: floating dock, routes (`/`, `/studio`, `/avatar`, `/wardrobe`, `/tryon`, `/jewellery`, `/luna`, `/batisse`), page-level layout, account cluster.
- There is real logic worth keeping: movement/collision, cloth approximation, garment fit, avatar rig, city generation, world session continuity, presence, gamepad input, captures, audio, economy helpers.
- There are 87 pure-logic test files. Many of them can survive a UI rewrite.

### 2.2 Gateway (`ar-vr/backend`)

- FastAPI app with a large `main.py` (7,565 lines) plus `auth.py`, `world_sessions.py`.
- SQLite coordination DB (`arvr_integration.db`) with ~39+ tables.
- Existing useful domains: auth, avatar identity, outfit/wear, WYA wardrobe, TryOn, VELARIS, BATISSE, Luna, NPCs, world sessions, world objects, destinations, mall wallet/ledger, inventory, furniture, stories, albums, memories, social, marketplace, studio/crafting.
- Service adapters in `backend/app/services/`:
  - `wya_service.py`
  - `tryon_service.py`
  - `velaris_service.py`
  - `batisse_service.py`
  - `http_client.py`, `health.py`
- Existing progression is five-pillar Lifestyle Mastery with idempotent `ProgressionEvent` and XP thresholds. It does **not** yet model the game's five reputation ranks, mission loop, stars, coin rewards, or weekly trends.
- It does have a server-authoritative credit wallet and append-only ledger (`MallWallets`, `MallOrders`, `MallTransactions`), which the game economy should reuse.
- Honest failures already exist via downstream error helpers; the redesign keeps that rule.

### 2.3 Downstream services

| Directory | Current shape | What ORVYNE will actually use |
|---|---|---|
| WYA | FastAPI wardrobe/AI + large standalone React views | Wardrobe records, fabric scan, outfits, scoring, wear history, 3D garment representations |
| TryOn | FastAPI garment upload/try-on/outfits + standalone React app | 3D garment mesh generation and fitting/preview metadata; image preview only as a fallback |
| VELARIS | FastAPI design/AI/render/PDF/CAD + standalone React app | Trends collection, saved designs, 3D jewellery mesh, classification/similarity and advisor as optional |
| BATISSE | FastAPI floor-plan processing/geometry/furniture + separate frontend | Plan upload, room geometry, scale, room functions, GLB export, furniture assets/instances |
| Luna | FastAPI chat/intent/smart-reply + standalone chat UI | Companion chat/intent provider; gateway owns memory, context, reminders, state and navigation |

### 2.4 Current behavioural problems to fix

1. Navigation is page-based; the 3D world unmounts or competes with routed pages.
2. Each workspace behaves like a separate app inside the shell.
3. HUD is a large multi-purpose panel stack, not a game HUD.
4. No mission loop, reputation ranks, stars, daily rhythm, event invitations or season finale.
5. Progression is five separate craft pillars rather than one Style Level with visible next unlocks.
6. Visual language is inconsistent because global CSS and page-specific layouts grew together.
7. Service failures are handled, but the UX sometimes presents service workspaces as the destination rather than an activity in the world.

---

## 3. Target client architecture

### 3.1 One game client

```
src/
  main.tsx                      # boot only
  game/
    OrvyneGame.tsx              # mounts renderer, game loop, input, UI shell
    app/
      screens/                  # Title, AvatarCreation, Arrival, Playing, Settings
      state/                    # one typed client store
      events/                   # typed event bus
      routing/                  # in-game screen/state transitions, not URL pages
    world/
      renderer.ts               # one WebGLRenderer / canvas
      scene.ts                  # one scene graph
      environment.ts            # weather, seasons, time, district ambience
      city.ts                   # split into city/blocks, roads, walkers, traffic
      destinations.ts           # 24 destinations, entrances, interiors
      streaming.ts              # load/unload around player
    player/                     # movement, collision, camera, input
    vehicles/                   # driving, autopilot, vehicle HUD data
    npcs/                       # schedules, dialogue, relationships, copying trends
    luna/                       # follower, speech bubble, context, nav
    missions/                   # mission definitions, progress machine, scoring
    progression/                # Style Level, XP, reputation, unlocks
    economy/                    # wallet, purchases, rewards, ledger client
    ui/
      SideBar.tsx
      Hud.tsx                   # minimap, objective, interact prompt, Luna speech
      Drawer.tsx
      FullScreenMode.tsx        # fitting/building/editing; 3D remains central
      TitleScreen.tsx
      AvatarCreation.tsx
    persistence/                # server sync, local cache, resume, migrations
    net/                        # API client, event transport, presence
    services/                   # gateway adapters only; no service UI
  lib/                          # small tested UI-free logic modules
```

Rules:

- No source file over ~500 lines; split by responsibility, not by artifact.
- Rendering, physics, world state, missions, economy and UI communicate only through typed events and the store.
- The game loop owns time; React owns UI projection of store state.
- The world never unmounts during play. The title and avatar screens are overlays/scenes in the same renderer.

### 3.2 Client store (single)

| Slice | Owns |
|---|---|
| `session` | signed-in user, auth status, restore state |
| `screens` | title / avatar / arrival / playing / settings |
| `avatar` | identity, proportions, worn outfit, preview outfit |
| `player` | position, yaw, pitch, movement, vehicle, home/room |
| `world` | active destination, weather, season, time, discovered places |
| `missions` | active mission, objective, step, target, rating, reward state |
| `progression` | style level, XP, reputation rank, unlocks |
| `economy` | coins, owned items, inventory summary |
| `social` | friends, invitations, notifications |
| `ui` | sidebar collapsed/expanded, open drawer, active full-screen mode, badges |

Persistence: hydrate from the gateway on Continue; optimistic local updates for movement/UI only. Economy, XP, ownership and mission completion wait for the server's authoritative response.

### 3.3 Typed events (examples)

```
player.moved
world.destination.entered
world.destination.exited
interaction.requested
interaction.completed
mission.accepted
mission.objective.reached
mission.rated
mission.reward.granted
wardrobe.item.added
outfit.worn
fit.previewed
build.saved
purchase.completed
luna.spoke
luna.navigate
service.unavailable
```

Every event carries a source, user id, destination id, timestamp and idempotency key where a reward can be triggered.

---

## 4. Per-service contracts (A0)

All client calls go through the gateway. The game never iframes, embeds or links to a service frontend.

### 4.1 WYA — your own wardrobe (home)

**In-game job:** add clothes, classify fabric, hang/shelve garments, create outfits, wear them.
**Client consumes:** wardrobe drawer at home, walk-in wardrobe interaction, mirror outfit mode.
**Leave out:** WYA dashboard, login, trips, weather, quiz, matcher, visa/trip views, its own React UI.

| Game action | Gateway endpoint | Status | Upstream call |
|---|---|---|---|
| Load wardrobe | `GET /api/wardrobe` | existing | WYA `GET /api/wardrobe` |
| Add a garment | `POST /api/wardrobe/items` | **new** | WYA `POST /api/wardrobe` (multipart) |
| Remove a garment | `DELETE /api/wardrobe/items/{item_id}` | **new** | WYA `DELETE /api/wardrobe/{item_id}` |
| Classify garment photo | `POST /api/wardrobe/fabric-scan` | existing | WYA `POST /api/ai/fabric-scan` |
| List outfits | `GET /api/wardrobe/outfits` | **new** | WYA `GET /api/outfits` |
| Save outfit | `POST /api/wardrobe/outfits` | **new** | WYA `POST /api/outfits` |
| Delete outfit | `DELETE /api/wardrobe/outfits/{outfit_id}` | **new** | WYA `DELETE /api/outfits/{outfit_id}` |
| Mark outfit worn | `POST /api/wardrobe/outfits/{outfit_id}/worn` | **new** | WYA `POST /api/outfits/{outfit_id}/worn` |
| Recommendations | `POST /api/wardrobe/outfit-recommendations` | existing | WYA `POST /api/ai/curate-outfits` |
| Score an outfit | `POST /api/wardrobe/outfit-score` | existing | WYA `POST /api/ai/outfit-score` |
| Wear on avatar | `GET/PUT/DELETE /api/identity/outfit` | existing | gateway identity tables |
| Record wear | `GET/POST /api/identity/wear` | existing | gateway wear tables |
| 3D garments for hangers | `GET /api/wardrobe/3d`, `POST /api/wardrobe/3d/sync`, `GET /api/wardrobe/3d/{item_id}/model` | existing | WYA records + gateway GLB cache |

**WYA files inspected / used server-side:** `routers/wardrobe_router.py`, `routers/outfit_router.py`, `routers/ai_router.py`, `services/fabric_classifier.py`, `services/color_matcher.py`, `services/outfit_generator.py`, `data/color_harmony.json`.
**UI to copy:** none directly. The game reuses only gateway contracts and UI-free colour/harmony math where needed.

### 4.2 TryOn — fitting room (mall)

**In-game job:** fit and preview only. TryOn does not own garments, outfits or wardrobe records.
**Client consumes:** physical fitting room with curtain and three-way mirror; full-screen fitting mode with the 3D scene still central.
**Leave out:** its own wardrobe, garment storage, outfit storage, login, outfit builder, photobooth, quests, its React UI.

| Game action | Gateway endpoint | Status | Upstream call |
|---|---|---|---|
| Pipeline status | `GET /api/tryon/status` | existing | TryOn `GET /api/tryon/status` |
| Fit / preview | `POST /api/tryon/generate` | existing | TryOn `POST /api/tryon`; upload is ephemeral fitting input only |
| Save the final look | `POST /api/integrate/save-look` | existing | gateway look record |
| Wear final look | `PUT /api/identity/outfit` | existing | gateway identity tables |

**Removed from the design:** TryOn garment listing/upload, TryOn outfit save/list/delete, and `/api/tryon/garment-3d/{garment_id}`. The wardrobe is WYA; the worn outfit is gateway identity state; a fitted preview is ephemeral.
**TryOn files inspected / used server-side:** `backend/routers/tryon.py`, `routers/uploads.py`, `routers/users.py`, `backend/main.py`.
**Honest limitation:** image try-on is a stand-in body. The game labels previews as image-based approximations.

### 4.3 VELARIS — jewellery boutique

**In-game job:** eventually browse a priced boutique, inspect in 3D, try on the avatar, buy. **Not in the first slice.**
**Client consumes:** a walkable boutique with rotating glass display; inspect mode.
**Leave out:** sketch-to-design studio, blueprints, PDFs, presentation boards, CAD, realistic/beauty render, its React UI.

**Catalogue finding (2026-12-13):** VELARIS has no real priced catalogue. `backend/trends.py` serves trend/style content from `GET /api/trends`; it has no product IDs, prices or stock. There is no purchase endpoint in VELARIS. The boutique therefore cannot honestly sell anything yet. Do **not** treat `/api/trends` as shop inventory.

| Game action | Gateway endpoint | Status | Upstream call |
|---|---|---|---|
| Trend content (not shop inventory) | `GET /api/jewellery/designs` | existing | VELARIS `GET /api/trends` |
| Saved designs | `GET /api/jewellery/saved-designs` | existing | gateway design saves |
| Inspect in 3D | `POST /api/velaris/mesh` | existing | gateway parametric GLB (no remote required) |
| Try on avatar | `PUT /api/identity/outfit` | existing | gateway identity tables |
| Priced catalogue + buy | none | **BLOCKED** | Needs an authored catalogue with product IDs, prices and stock, then gateway wallet/ledger |

**VELARIS files inspected / used server-side:** `backend/trends.py`, `backend/design.py`, `backend/storage.py`, `backend/classify.py`, `backend/similar.py`, `backend/advisor.py`, `main.py`.
**Explicitly excluded:** `sketch_processor.py`, `pdf_generator.py`, `presentation.py`, `cad/`, `render/`, `beauty/`, `ml_training/`, `src/`.

### 4.4 BATISSE — design your house (home)

**In-game job:** floor plan to 3D, rooms, walls, floors, furniture.
**Client consumes:** physical home interior; Home Build full-screen mode invoked from the side bar/home, with the 3D scene central and one key to return.
**Leave out:** BATISSE's own frontend, its unrelated UI screens.
**Do not:** upload the plan from a web form. Upload from the in-game build mode or title/arrival flow.

| Game action | Gateway endpoint | Status | Upstream call |
|---|---|---|---|
| Upload floor plan | `POST /api/batisse/upload` | existing | BATISSE `POST /api/projects`, `POST /api/projects/{id}/uploads`, `POST /api/projects/{id}/process` |
| Get home geometry | `GET /api/batisse/geometry` | existing | BATISSE `GET /api/projects/{id}/geometry` |
| Starter home fallback | `GET /api/home/starter` | existing | gateway deterministic |
| Set plan scale | `POST /api/batisse/scale-reference`, `POST /api/batisse/scale-from-longest-wall` | existing | BATISSE scale endpoints |
| Assign room function | `POST /api/batisse/rooms/{room_id}/function` | existing | gateway room assignment |
| Export GLB | `POST /api/batisse/export-glb` | existing | BATISSE `POST /api/projects/{id}/geometry/export-glb` |
| Structural edit | `POST /api/batisse/rooms`, `DELETE /api/batisse/rooms/{id}`, `PUT /api/batisse/rooms/{id}/dimensions`, `POST /api/batisse/rooms/connect` | currently 501 | **to implement** over BATISSE `PUT /api/projects/{id}/geometry` |
| Furniture save/restore/delete | `POST /api/furniture/save`, `GET /api/furniture/restore`, `POST /api/furniture/delete` | existing | gateway furniture state |
| Furniture assets/instances | `GET/POST /api/furniture/assets`, `POST /api/furniture/instances`, `PATCH/DELETE /api/furniture/instances/{id}` | **new** | BATISSE furniture routers |
| World/home state | `GET/PUT /api/world/state` | existing | gateway |
| Room harmony | `GET /api/world/harmony` | existing | gateway |

**BATISSE files inspected / used server-side:** `backend/app/main.py`, `routers/projects.py`, `routers/uploads.py`, `routers/processing.py`, `routers/geometry.py`, `routers/furniture.py`, `geometry/builder.py`, `processing/*`.
**Never use:** `batisse/frontend/`.

### 4.5 Luna — companion (follows everywhere)

**In-game job:** tiny follower robot, chat, help and navigation.
**Client consumes:** follower model in the world, speech bubble, companion drawer, navigation waypoints.
**Leave out:** the standalone chat app UI.
**Luna is not the side bar:** opening the Luna drawer does not replace the world.

| Game action | Gateway endpoint | Status | Upstream call |
|---|---|---|---|
| Chat | `POST /api/luna/chat` | existing | WYA Luna router; add optional luna-stylist provider |
| History | `GET /api/luna/history` | existing | gateway |
| Companion state | `GET/PUT /api/luna/companion` | existing | gateway |
| Follow / expression | `GET /api/luna/state/get_state`, `POST /api/luna/state/toggle_following`, `POST /api/luna/state/set_expression` | existing | gateway |
| Memory | `GET/POST/PUT/DELETE /api/luna/memory*`, `GET/PUT /api/luna/memory/opt-out` | existing | gateway |
| Proactive help | `GET /api/luna/proactive`, `POST /api/luna/proactive/dismiss/{category}`, `GET/PUT /api/luna/proactive/config` | existing | gateway |
| Reminders | `GET/POST /api/luna/reminders`, `POST /api/luna/reminders/{id}/complete`, `DELETE /api/luna/reminders/{id}` | existing | gateway |
| Daily briefing | `GET /api/luna/briefing` | existing | gateway |
| Tools | `GET /api/luna/tools`, `POST /api/luna/tools/{name}/execute` | existing | gateway |
| Navigate home | `POST /api/luna/come_home` | existing | gateway navigation |
| luna-stylist provider | `POST /api/luna/chat` | **new adapter** | luna-stylist `POST /chat` |

**Luna files inspected / used server-side:** `server/main.py`, `server/intent.py`, `server/smart_reply.py`; gateway `luna_context.py`, `luna_intent.py`, `luna_memory.py`, `luna_proactive.py`, `luna_tools.py`, `luna_service.py`.
**Client logic to keep:** `lib/lunaFollow.ts`, `lib/luna.ts`, `lib/lunaCommands.ts`, `lib/lunaChat.ts`, `lib/lunaBriefing.ts`, `lib/lunaReminders.ts`.
**Never use:** `luna-stylist-main/src/`.

---

## 5. Logic to keep, split or rewrite

### 5.1 Keep (UI-free, tested)

| Area | Files |
|---|---|
| Movement / physics | `lib/player.ts`, `lib/collision.ts`, `lib/input.ts`, `lib/picking.ts`, `lib/portal.ts` |
| Vehicles | `lib/drive.ts`, `lib/cruiserAutopilot.ts`, `lib/vehicleModel.ts`, `lib/vehicleHud.ts` |
| World continuity | `world/worldRuntime.ts`, `world/worldEvents.ts`, `world/worldSession.ts`, `world/destinationRegistry.ts`, `world/destinationSession.ts`, `world/activityBridge.ts`, `world/worldStreaming.ts`, `world/worldPerformance.ts` |
| World content | `lib/worldDestinations.ts`, `lib/worldNavigation.ts`, `lib/district.ts`, `lib/cityNetwork.ts`, `lib/environment.ts`, `lib/realism.ts`, `lib/surfaces.ts` |
| Avatar / fitting | `lib/avatar.ts`, `lib/avatarModel.ts`, `lib/avatarRig.ts`, `lib/avatarProfile.ts`, `lib/avatarOutfit.ts`, `lib/garmentFit.ts`, `lib/clothSimulation.ts`, `lib/tryOnFitting.ts`, `lib/tryOnCompare.ts` |
| Fashion logic | `lib/harmony.ts`, `lib/wearTracking.ts`, `lib/looks.ts`, `lib/inventory.ts`, `lib/mall.ts`, `lib/mallCatalog.ts` |
| Social / media | `lib/presence.ts`, `lib/social.ts`, `lib/captures.ts`, `lib/memories.ts`, `lib/bookOfFate.ts` |
| Audio / comfort | `lib/audio.ts`, `lib/engineAudio.ts`, `lib/xrComfort.ts`, `lib/gamepadUi.ts` |

### 5.2 Split before reuse (over 500 lines)

- `lib/city.ts` 801 → `city/roads.ts`, `city/blocks.ts`, `city/walkers.ts`, `city/traffic.ts`, `city/props.ts`.
- `lib/npcs.ts` 1,005 → `npcs/schedules.ts`, `npcs/dialogue.ts`, `npcs/relationship.ts`, `npcs/presence.ts`.
- `lib/venues3d.ts` 1,333 → `world/venues/geometry.ts`, `venues/shops.ts`, `venues/activities.ts`, `venues/ambience.ts`.
- `lib/wardrobe3d.ts` 555 → `wardrobe/hangers.ts`, `wardrobe/shelves.ts`, `wardrobe/mirror.ts`.
- `lib/mall.ts` 584 → `mall/stores.ts`, `mall/navigation.ts`, `mall/services.ts`.

### 5.3 Rewrite or retire

- `src/App.tsx`, all `src/pages/*`, all panel/workspace `src/components/*`, `hooks/WorldHud.tsx`, `components/ThreeViewer.tsx`, `components/VenueExplorer.tsx`, `styles/global.css`, route-level CSS.
- Keep the ORVYNE visual tokens (obsidian/charcoal, champagne gold/ivory; jade WYA, amber TryOn, amethyst VELARIS, rose Luna; Fraunces + Inter with offline fallback) but rebuild the shell around them.
- Rewrite UI tests. Keep pure logic tests. Add tests for the new store, mission machine, reward idempotency and sidebar/HUD behaviour.

---

## 6. Data model and authority

### 6.1 Reuse existing tables where they already fit

| Need | Existing table |
|---|---|
| Identity | `users`, `UserProfile`, `AvatarProfiles`, `AvatarEquippedItems` |
| XP / levels | `MasteryProgress`, `ProgressionEvent` |
| Coins / purchases / ownership | `MallWallets`, `MallOrders`, `MallOrderLines`, `MallTransactions` |
| Wardrobe / wear | WYA downstream + `GarmentRepresentations`, `GarmentWears` |
| World state | `WorldStates`, `UserVehicleSessions`, `InventoryStates` |
| Home / furniture | BATISSE geometry + `FurnitureSaves`, `RoomSaves` |
| Looks / photos / albums | `OutfitSaves`, `Captures`, `DesignCollections` |
| Social / events | friendships, invites, notifications, `ActivityEvents` |
| Stories / memories | story state + `memory_favourites` |
| NPCs | `NpcStates` |

### 6.2 Additive game tables

| Table | Purpose | Key constraints |
|---|---|---|
| `mission_definitions` | authored missions, steps, theme, location, dress code, unlock rank | `mission_id` PK, version |
| `mission_progress` | per-user mission state, current step, stars, completed_at | unique `(user_id, mission_id)` |
| `mission_rewards` | reward grant audit | unique `(user_id, mission_id, reward_kind)` |
| `style_scores` | theme / colour harmony / occasion / originality / stars, source | FK to look or outfit snapshot |
| `reputation` | rank points 0–5, season, last change | unique `user_id` |
| `unlocks` | owned streets, invitations, furniture, cosmetics, titles | unique `(user_id, unlock_kind, unlock_key)` |
| `invitations` | envelope events with dress code, date, venue, status | unique `(user_id, invitation_id)` |
| `event_results` | runway/shoot/party/finale scores and rewards | unique `(user_id, event_id)` |
| `trends` | weekly colour/silhouette/mood, start/end | week unique |
| `memory_threads` | garment diary: place, wearer, noticed-by, photo refs | per garment + wear |
| `season_state` | current season, chapter, finale progress | unique `user_id` |

### 6.3 Authority rules

- **XP and coins:** granted by the gateway only. Every reward has one key per **user + mission + reward kind**, never including stars: `game:lane-welcome:coins`, `game:lane-welcome:xp`, `game:lane-welcome:unlock`. Replays return the original result, never double-credit.
- **Mission completion:** the gateway validates the objective and stores stars/rating. If WYA scoring is down, the gateway may use a documented deterministic judge and returns `source: "local-deterministic"`; it never claims a WYA score it did not receive.
- **Inventory / ownership:** server-owned records. Adding/removing/wearing reconciles on load and after each mutation.
- **World position:** local-first for latency; server snapshots at destination transitions, room changes and periodic checkpoints.
- **Service failure:** typed `service.unavailable` event → in-game message with retry/alternative. No fake success, no silent empty state.

### 6.4 Style judging and progression

- Judging inputs: theme match, colour harmony, occasion fit, originality; body type is never an input.
- Re-wearing is rewarded when the combination is new.
- Stars: 1–3 for a look; rewards scale with stars but do not punish a low score.
- Style Level: one visible level with XP bar. Five reputation ranks: **Newcomer → Regular → Tastemaker → Muse → Icon**. Ranks gate streets, invitations and furniture.
- Existing five-pillar mastery can remain as a hidden/internal breakdown, but the player-facing system is Style Level + reputation.

---

## 7. UI wireframes

### 7.1 Side bar (desktop full, phone five + More)

```
DESKTOP (collapsed 56px / expanded ≈280px)        PHONE bottom bar
┌────┐  ┌──────────────────────────────┐          ┌──────────────────────────────────┐
│ ◉  │  │ ◉  Mira            Lv 4      │          │ ▣    ◈    ⌂    ▦    ▤    ⋯       │
│ L4 │  │    Tastemaker                │          │ Missions Map Wardrobe Shop Phone More│
│ ▓  │  │ ▓▓▓▓▓▓▓░░░  1,240 / 1,800 XP │          └──────────────────────────────────┘
│ ⛁  │  │ ⛁ 1,850 ORV                  │          More contains Fitting Room, Jewellery,
├────┤  ├──────────────────────────────┤          Home Build, Friends, Stories, Memories,
│ ▣  │  │ ▣ Missions                   │          Studio, Luna, Settings.
│ ◈  │  │ ◈ Map                        │
│ ⌂  │  │ ⌂ Wardrobe                   │
│ ✦  │  │ ✦ Fitting Room               │
│ ◇  │  │ ◇ Jewellery                  │
│ ▤  │  │ ▤ Home Build                 │
│ ▦  │  │ ▦ Shop & Inventory           │
│ ♡  │  │ ♡ Friends                    │
│ ✦  │  │ ✦ Stories                    │
│ ▧  │  │ ▧ Memories                   │
│ ⌘  │  │ ⌘ Studio                     │
│ ❋  │  │ ❋ Luna                       │
│ ⚙  │  │ ⚙ Settings                   │
└────┘  └──────────────────────────────┘
```

- Desktop keeps the full menu. The sidebar is collapsed to icons by default and expands on hover or `Tab`/`L`.
- Phone shows the five main items (Missions, Map, Wardrobe, Shop, Phone) plus **More** for the rest. The bar is a bottom bar.
- Drawer opens to the right of the bar, max about one third of the screen, over the world. The world keeps rendering and the player keeps their position.
- Fitting, building and editing can enter a full-screen mode, but the 3D scene stays central; `Esc` / `Back` returns with position preserved.
- Fitting Room and Jewellery entries set a waypoint to the physical shop/fitting-room door; they do not open a hidden service page.
- Physical locations offer **Set waypoint**. Opening a section never teleports the player; missions require actually going there.
- Badges: new missions, messages, unlocks. Each app uses its accent colour.
- Input: mouse, keyboard, touch, gamepad. Selected item stays highlighted; no service-specific chrome.

### 7.2 HUD

```
┌──────────────────────────────────────────────────────────────────────┐
│                                                                      │
│  [side bar]                    CURRENT OBJECTIVE                     │
│                                Meet Ines at the café · 120 m         │
│                                                                      │
│                                                   ┌────────────────┐ │
│                                                   │   MINIMAP      │ │
│                                                   │  ▲ player      │ │
│                                                   │  ◉ waypoint    │ │
│                                                   └────────────────┘ │
│                                                                      │
│                                                                      │
│   Luna: "The café is two streets over. Wear something warm."         │
│                                                                      │
│                          [E] Talk to Ines                            │
└──────────────────────────────────────────────────────────────────────┘
```

HUD contains only:
1. side bar,
2. minimap,
3. current objective,
4. interact prompt,
5. Luna speech.

No permanent inventory grid, no stats dashboards, no quest log wall, no service panels.

### 7.3 Screen flow

```
Title (New Game / Continue / Settings)
   └─ New Game → Avatar Creation → Arrival at Home (Luna greets)
   └─ Continue → restore avatar, home, world position, active mission → Play
Play ↔ Drawer / Full-screen mode (world stays mounted)
   └─ Mission → Travel → Style/Build/Shop → Rated → Coins+XP → Unlock → Next
Night → drive home → save day photo to album → resume next day
```

---

## 8. Migration work order

### 8.0 Assets and licences (before the slice)

The slice uses **only procedural geometry and the existing ORVYNE code**, so there are no third-party asset files to ship, download or attribute. This keeps the first slice fully offline and unencumbered.

| Slice need | Choice | Licence | Notes |
|---|---|---|---|
| Avatar body | existing `lib/avatar.ts` parametric rig | project code | no external mesh |
| Avatar clothing | generated mesh pieces from outfit categories | project code | approximation, labelled |
| House, street, shopfront | Three.js primitives generated at runtime | project code | no texture files |
| Luna follower | generated sphere/ring/eye geometry | project code | no external mesh |
| UI icons | text glyphs / CSS shapes | project code | no icon pack |
| Fonts | existing Fraunces + Inter fallbacks | SIL OFL (existing dependency) | not CC0, already in the project |
| Audio | WebAudio-generated cues only, or silent | project code | no sampled audio |

If the slice later needs richer assets, proposed CC0 sources are: **Quaternius** modular characters and nature packs (CC0), **Kenney** furniture/UI/audio kits (CC0), **Poly Haven** HDRIs and textures (CC0), and **ambientCG** materials (CC0). No asset will be downloaded or added without checking the specific pack licence file and recording it here.

### Step 0 — baseline protection (before any deletion)

- Confirm clean baseline commit `01c6fed`.
- **Ask the user to commit current code before deletion**; do not auto-commit.
- Snapshot test results and keep them as the regression baseline.

### Step 1 — gateway game contract (additive, behind the existing app)

1. Add game tables and migrations from §6.2.
2. Add the new gateway endpoints listed in §4:
   - WYA add/remove garment, include/delete/wear outfit.
   - TryOn garments/fit/outfits.
   - VELARIS purchase.
   - BATISSE structural edit + furniture assets/instances.
   - luna-stylist provider adapter.
3. Reuse the wallet/ledger and `ProgressionEvent` idempotency; add mission reward dedupe.
4. Write backend tests for:
   - reward granted exactly once,
   - service down returns a typed failure and no reward,
   - mission completion persisted across reload,
   - ownership and wear sync,
   - BATISSE geometry structural edits.
5. Run the full backend suite. Keep all existing tests passing.

### Step 2 — new game shell (switch the frontend entry point)

1. Create `src/game/` with renderer, scene, loop, input and store.
2. Mount `OrvyneGame` from `main.tsx`; remove `BrowserRouter` from the entry path.
3. Build title screen, avatar creation, arrival and settings inside the same renderer.
4. Build the side bar, HUD, drawer and full-screen mode primitives.
5. Keep old files temporarily, unreferenced, until the slice passes; then delete pages/panels/old CSS/style imports.

### Step 3 — first playable slice (stop for review)

Script:
1. Arrive at your home with a suitcase and Luna.
2. Luna gives a mission: visit a neighbour for a style challenge.
3. Walk (or drive) to the neighbour's home/café. Mission requires actual travel.
4. Open the fitting drawer / outfit mode, choose a look, confirm.
5. Server rates theme, colour harmony, occasion, originality; 1–3 stars.
6. Gateway grants coins + XP once; one visible unlock (e.g. a garment or furniture piece).
7. Reload: avatar, outfit, home, coins, XP, stars, unlock and mission state are still there.
8. Service-down drill: stop a downstream service and confirm the in-game message and no fake reward.

### Step 4 — remaining systems, one at a time

Order:
1. WYA wardrobe at home (hangers, shelves, mirror, outfits, wear).
2. TryOn fitting room (fit/compare/save).
3. VELARIS boutique (browse/inspect/try/buy).
4. BATISSE home build (plan/rooms/furniture).
5. Galleria shop + inventory.
6. Luna companion + navigation polish.
7. NPC schedules, friendship levels, memories of what you wore.
8. Invitations, runway, magazine shoot, house party, Fashion Week finale.
9. Friends, visits, presence, shared activities.
10. Stories / Book of Fate, memories/albums, Studio.
11. Signature ideas in the order from §10.

Each system ships with its own tests and a VERIFIED / PARTIAL / BLOCKED report. Stub-only never counts as VERIFIED.

### Step 5 — deletion and cleanup

After the slice and each migration checkpoint:

- Delete old pages, panels, workspace layouts, old shell CSS and unused hooks.
- Keep only reviewed UI-free logic and its tests.
- Ensure no file over ~500 lines.
- Remove dead routes and any service frontend references.
- Run backend tests, frontend unit tests, typecheck, production build, targeted Playwright and a real-GPU performance run.

---

## 9. Test and performance plan

| Layer | Test type | Gate |
|---|---|---|
| Gateway | pytest | all existing tests plus game contract tests pass |
| Missions / economy | unit + integration | reward exactly once; replay-safe; service-down no reward |
| Client store / events | vitest | hydration, reconciliation, failure paths |
| UI shell | vitest + Playwright | sidebar, HUD, drawer, keyboard/gamepad/touch, no page navigation |
| Playable slice | Playwright | full journey including reload persistence |
| Performance | real GPU, production build | 60 fps target in the home, street and one venue; record hardware |
| Accessibility | axe / manual | focus order, focus trap in drawers, visible prompt, reduced motion |

No performance claim is VERIFIED without a recorded real-GPU run.

---

## 10. Signature ideas (after the first slice passes review)

Build in this order, as add-ons, without breaking the core loop:

1. **Memory Threads** — garments keep a diary of wears, notices and photos; re-worn favourites earn an embroidered mark.
2. **Trend Wheel** — weekly colour/silhouette/mood changes shop windows and NPC outfits; follow for coins, start your own for reputation.
3. **Start a Trend** — original looks are copied by NPCs and credited to the player.
4. **Mirror Duel** — timed styling battle with the rival or a friend; same theme and budget; community vote.
5. **Luna's Lookbook** — Luna collects the player's best days into a seasonal magazine.
6. **Mood Rooms** — link an outfit to a room; lighting and music at home match it.
7. **Atelier Window** — rent a Lane shop window and style a mannequin with owned pieces.
8. **Swap Saturday** — weekly friend lending/swapping with history and automatic return.
9. **Secret Invitations** — hidden cards unlock midnight rooftop shows.
10. **Time Capsule** — seal a look and note until a later season.

Privacy rule for all of them: never sell, lend or publish a user's real uploaded clothes or photos without explicit opt-in. Everything must work without a live AI model.

---

## 11. Risks, honest limits and open questions

1. **Avatar fidelity.** The current avatar is parametric/photo-derived, not photoreal. The game will use it as the one persistent avatar. Photoreal reconstruction, rigging quality and clothing deformation are separate upgrades and may need model weights or licensed assets.
2. **Cloth simulation.** Existing cloth logic is an approximation, not a physically accurate garment simulator. The UI will label fit fidelity honestly.
3. **TryOn and VELARIS AI.** Live generation depends on downstream services and keys. Local deterministic paths must be clearly labelled.
4. **BATISSE structural editing.** Gateway routes currently return 501 for room create/delete/dimensions/connect. The plan is to proxy them to BATISSE geometry; this is backend work, not just frontend.
5. **Multiplayer.** Presence and social APIs exist, but full movement sync and whole-world scale are incomplete. The slice does not depend on multiplayer.
6. **Performance.** 24 explorable destinations plus cloth/fashion visuals need streaming and LOD. A real-GPU 60 fps run is required before claiming the target.
7. **Assets/audio.** Ambient music per district, fabric sounds and premium furniture need licensed assets. Ask the user for assets/keys rather than inventing them.
8. **Data migration.** Existing users have avatar, wardrobe links, world state, wallet, looks and captures. Additive migrations must preserve them. No destructive table rewrite.
9. **Scope discipline.** WYA, TryOn, VELARIS, BATISSE and Luna are used only for the jobs in §4. Their standalone dashboards/studios remain out of the game.

---

## 11b. Implemented addendum — house, points economy, UPI packs, embodied interactions (2026-12-13)

> **Correction (2026-12-15, owner decision D-R3-PAY): the Razorpay/UPI
> point-pack flow described below was REMOVED wholesale on 2026-12-13
> (local commit `af12b49`) and must not be re-enabled without a new
> explicit owner decision amending the no-real-money rule. The text
> below is kept as history only. Current state: virtual ORV wallet only;
> no real-money code, routes (404), env vars, or UI remain — see
> `PAYMENTS_AUDIT.md`. The orphaned `point_purchase_orders` table in the
> dev DB is inert and left untouched.**

**Full house, not one room.** The home is now a walkable ground floor (x −5..5, z 2..20): entrance hall and living room with the dressing mirror (front), bedroom with bed/nightstand/wardrobe (back west), kitchen/dining with counters, fridge, table and pendant lights (back east), and a bathroom with tub, vanity and toilet (far back east). Porch, facade/side windows, roof slab and chimney complete the exterior. Doorway gaps and partition colliders keep every room reachable on foot; nothing tall blocks a doorway.

**Points economy.** Every new wallet opens with **10,000 ORV** (`INITIAL_CREDITS` in `backend/app/mall.py`; existing users keep their balances). Tasks keep paying on top — Studio 12 pays 120 coins + 55 XP — and the shop spends from the same wallet.

**UPI point packs (Razorpay, server-side).** Packs: Starter ₹99 → 1,000 pts, Popular ₹299 → 3,500 pts, Best value ₹999 → 15,000 pts (`POINT_PACKS`). Flow: `POST /api/mall/points/order` creates a Razorpay order and stores a `point_purchase_orders` row; points are credited **only** after HMAC-SHA256 signature verification (`POST /api/mall/points/verify`) or a verified `payment.captured` webhook (`POST /api/mall/points/webhook`), exactly once per order (ledger idempotency key `points:<order_id>`, kind `points_purchase`). Without `RAZORPAY_KEY_ID`/`RAZORPAY_KEY_SECRET`/`RAZORPAY_WEBHOOK_SECRET` the API returns `checkout_enabled: false` (503 on order creation) and the shop UI disables buying with an honest explanation — **no fake charges or fake credits**. To go live: create a Razorpay merchant account, set the three env vars (see `backend/env.example`), and point the webhook at `/api/mall/points/webhook`.

**Embodied interactions.** Every solid furniture piece has a collider — you crash into sofas, counters, beds and tubs instead of walking through them. Walking head-on into something solid triggers bump feedback (Luna reacts: "Oof — mind the furniture."). Sofas, armchair, dining chairs, bed edge and the two Lane benches are sittable: `E` sits (avatar sitting pose), any movement key stands. The third-person camera now clamps against wall segments so it stops parking inside partitions indoors, and swings to a front-side view while seated.

**Verification (2026-12-13).** Frontend: typecheck clean, 712 unit tests, production build OK. Backend: wallet/game/points suites pass (32 tests incl. new `tests/test_points_packs.py`: disabled-without-keys, unknown pack, verified credit + replay, webhook credit + replay, cross-user claim rejected). Browser: new account starts at 10,000 ORV; house tour reaches bedroom/kitchen/bathroom; sofa sit/stand works; bump line fires; full mission loop still completes (★★★, +120) and persists after reload; zero console errors.

---

## 12. Approval gate

This document stops the work order at **A5 step 1**.

Before implementation begins, I need:

1. **Approval of this redesign** (or specific changes).
2. **Confirmation that the current code is committed** so deletion can be reversed. The worktree is currently clean at `01c6fed`; I will not auto-commit.
3. Any decisions on the open questions above, especially avatar fidelity, live-service keys, and which signature ideas remain in scope after the slice.

On approval I will start with the additive gateway contract and the new game shell, then build the first playable slice and stop for review.
