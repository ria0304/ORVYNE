# ORVYNE — Level 0: Save File (Baseline)

**Date**: 2026-12-13
**XP earned**: 4 / 4 (all Level 0 items VERIFIED)
**Baseline machine**: Dell Inspiron 15 3530 — Intel Core i7-1355U (10 cores), Intel Iris Xe iGPU, 15.5 GB RAM, Ubuntu 26.04.
**Browser baseline**: headless Chrome via Playwright 1.65.1 (`PLAYWRIGHT_CHANNEL=chrome`). GPU acceleration was not confirmed in this headless container — treat fps/draw numbers as the software-GL floor, not a real-GPU claim. A real-GPU re-measure is required before Level 1 boss XP can be claimed.

---

## 1. One command starts every service — VERIFIED

Command: `python3 scripts/dev_services.py start --all` (from `ar-vr/`)

Result — all 6 services healthy:

| Service | Port | Status |
|---|---:|---|
| gateway | 8001 | healthy (HTTP 200 /api/health) |
| BATISSE | 9001 | healthy (HTTP 200) |
| frontend (Vite dev) | 5173 | healthy (HTML) |
| WYA | 9002 | healthy (HTTP 200) |
| TryOn | 9003 | healthy (HTTP 200) |
| VELARIS | 9004 | healthy (HTTP 200) |

Evidence: `ar-vr/scripts/dev_services.py` (`start --all`, `--wait`), `ar-vr/.dev-runtime/pids.json`, live `status` probe. Pre-existing processes for WYA/TryOn/VELARIS/BATISSE were detected as already healthy and reused; gateway was (re)started.

## 2. Run all tests — real numbers — VERIFIED

| Suite | Result | Duration |
|---|---|---|
| Gateway pytest (`PYTHONPATH=backend python3 -m pytest -q`) | **601 passed, 9 skipped** | ~61 s |
| Frontend Vitest (`npm test`) | **686 passed, 87 files** | ~5 s |
| TypeScript `tsc --noEmit` | **passed** | — |
| Production build (`npm run build`) | **passed** (chunk-size warning only) | ~327 ms |

Playwright E2E (live services, real browser):

| Spec | Result | Key numbers |
|---|---|---|
| `world-city-performance.spec.ts` | passed | 29 samples / 12 s; mean **41.5 fps**, min 16.3 fps, max p95 86.6 ms, max **1,167 draw calls**, heap growth +15 MB |
| `world-multiplayer-performance.spec.ts` | passed | 3 concurrent clients; ~16.7 fps mean; 1,151–1,335 draw calls; 121–160 MB heap; 0 MB heap growth |
| `venue-presence.spec.ts` | passed | 2 real accounts, shared avatars/Luna/pets, chat, activity join |
| `looks-sync.spec.ts` | passed | saved look worn from TryOn persists on shared avatar |

Evidence: `ar-vr/tests/` (601/9), `ar-vr/frontend/src/**/*.test.ts` (686/87), `ar-vr/frontend/tests/e2e/`.

## 3. Baseline screenshot, fps, draw calls — VERIFIED

- Screenshot: `report/baseline-home.png` (full-page, authenticated ORVYNE world view at `http://127.0.0.1:5173/`, captured via Playwright after registration + token restore, 753 KB).
- fps/draw calls: see suite table above. Street/world baseline on this machine (headless): **~17–41 fps**, **1,151–1,167 draw calls** — the Level 1 boss (60 fps, <300 draws on the street) is **NOT met** at this baseline.

## 4. Pre-checks from the vision brief — VERIFIED against code / live service

| Claim | Check | Result |
|---|---|---|
| No shipped character/building/vehicle/texture/audio assets in `ar-vr/frontend` | `frontend/public` and `frontend/src/assets` do not exist | VERIFIED |
| `BatissePage.tsx` ≈ 4,800 lines | `wc -l`: 4,839 | VERIFIED |
| Four BATISSE room-editing routes return 501 | Live curl against gateway:8001 with bearer token | VERIFIED — all 4 return HTTP 501 (routes at `ar-vr/backend/app/main.py:1164-1181`) |
| Interiors not physically attached to street buildings | README "Known limitations" + `cityNetwork.ts`/`venues3d.ts` architecture | VERIFIED (documented gap, not yet merged) |
| Live WYA/TryOn/VELARIS/Luna mostly stub-verified | `test_downstream_contracts.py` stubs; health endpoints report `degraded`/deferred ML models | VERIFIED as stub-only |
| Full-world multiplayer on real GPU unmeasured | Baseline above is headless software-GL floor | VERIFIED as unmeasured |

---

## 5. Traceability table — every vision bullet → code, test, status

Statuses: **VERIFIED** (test + real browser/service run), **PARTIALLY VERIFIED** (code exists + unit tests, browser/live proof incomplete), **NOT TESTED** (no evidence yet), **BLOCKED** (external dependency required), **FAILED** (proven not to work).

### Level 1 — Engine

| Vision bullet | Code | Test | Status |
|---|---|---|---|
| Split `BatissePage.tsx` into modules, no behaviour change | `ar-vr/frontend/src/pages/BatissePage.tsx` (4,839 lines, single file) | none | NOT TESTED |
| Fixed-step loop | `lib/city.ts`, `lib/cityNetwork.ts`, `lib/worldRuntime.ts` | `cityNetwork.test.ts`, `worldRuntime.test.ts` | PARTIALLY VERIFIED |
| Lazy loading | `App.tsx` lazy imports (Batisse/AvatarStudio/Studio); `lib/worldStreaming.ts` | `worldStreaming.test.ts` | PARTIALLY VERIFIED |
| Instancing | `ThreeViewer.tsx`, `venues3d.ts` | `venues3d.test.ts` | PARTIALLY VERIFIED |
| LOD | `lib/performance.ts`, `lib/district.ts`, venue streaming policy | `performance.test.ts`, `district.test.ts` | PARTIALLY VERIFIED |
| Boss: 60 fps, <300 draw calls on street | measured above | `world-city-performance.spec.ts` | NOT VERIFIED (41.5 fps mean / 1,167 draws headless) |

### Level 2 — Look and identity

| Vision bullet | Code | Test | Status |
|---|---|---|---|
| Palette: obsidian/charcoal, champagne gold, ivory; jade WYA, amber TryOn, amethyst VELARIS, rose Luna | `lib/brand.ts`, `src/styles/tokens.css` | `brand.test.ts` | PARTIALLY VERIFIED |
| Fonts: Fraunces + Inter with offline fallbacks | `index.html` (Google Fonts preconnect), `tokens.css` font stacks | none (declared only) | PARTIALLY VERIFIED |
| Licensed GLB assets + source/licence manifest | `backend/app/assets/` (empty except runtime capture); frontend has no assets dir | none | NOT TESTED |
| PBR, lighting, soft shadows, animation | `ThreeViewer.tsx`, `lib/venues3d.ts`, `lib/clothSimulation.ts` | `venues3d.test.ts`, `clothSimulation.test.ts` | PARTIALLY VERIFIED |
| One visual language: full-bleed 3D, floating glass nav, consistent transitions | `App.tsx` dock, `pages/*`, `src/components/ui.tsx` | UI unit tests | PARTIALLY VERIFIED |
| One avatar from a photo, rigged, customisable, identical everywhere | `lib/avatar*.ts`, `lib/avatarRig.ts`, `AvatarStudio.tsx`, `BatissePage.tsx` | `avatar*.test.ts`, `avatarRig.test.ts` | PARTIALLY VERIFIED |

### Level 3 — World and movement

| Vision bullet | Code | Test | Status |
|---|---|---|---|
| Persistent assigned home on ORVYNE Lane | `backend/app/database.py` (home/player_state), `lib/residential.ts` | `test_world_personalisation.py`, `test_home_visit_access.py` | PARTIALLY VERIFIED |
| Walk / run / jump / crouch / interact / drive | `lib/player.ts`, `lib/drive.ts`, `lib/interactions.ts`, `lib/collision.ts` | `player.test.ts`, `drive.test.ts`, `interactions.test.ts`, `collision.spec.ts` | PARTIALLY VERIFIED |
| No camera clipping / getting stuck | `lib/collision.ts`, `usePlayerControls.ts` | `collision.spec.ts`, `world-controls.spec.ts` | PARTIALLY VERIFIED |
| One connected city: approach → enter → explore → leave | `lib/cityNetwork.ts`, `lib/portal.ts`, `lib/venues3d.ts`, `VenueExplorer.tsx` | `cityNetwork.test.ts`, `portal.test.ts`, `venue-coverage.spec.ts` | PARTIALLY VERIFIED |
| 24 distinct destinations with entrances/interiors/activities/NPCs/saved state | `lib/worldDestinations.ts`, `lib/destinationActivities.ts`, `lib/npcs.ts`, `lib/venues3d.ts` | `worldDestinations.test.ts`, `destinationActivities.test.ts`, `npcs.test.ts`, `venue-coverage.spec.ts` | VERIFIED (all 24 entered in browser per 2026-12-12 reports) |
| Position, home, possessions, world state survive sessions | `backend/app/database.py`, `/api/navigation/state`, cruiser state endpoint | `test_world_sessions.py`, `test_world_vehicle_state.py` | PARTIALLY VERIFIED |

### Level 4 — BATISSE home

| Vision bullet | Code | Test | Status |
|---|---|---|---|
| Floor plan → navigable 3D rooms | `batisse/backend/`, gateway `/api/batisse/*` adapters | `batisse/` tests, gateway batisse tests | PARTIALLY VERIFIED |
| Add/remove/move/rotate/resize furniture; walls, floors, materials, layout | `lib/furniture.ts`, `BatissePage.tsx`, `lib/surfaces.ts` | `furniture.test.ts`, `surfaces.test.ts` | PARTIALLY VERIFIED |
| Four 501 routes implemented | `ar-vr/backend/app/main.py:1164-1181` (currently raise 501) | live curl against :8001 | VERIFIED (all 4 return 501 = unimplemented, to be built in Level 4) |
| Visits follow owner permissions | `test_home_visit_access.py`, `lib/presence.ts` | `test_home_visit_access.py`, `presence.test.ts` | PARTIALLY VERIFIED |
| Collaborative editing | `lib/collab.ts`, `creation_collab.py`, `EditorViewport.tsx` | `collab.test.ts`, `test_creation_collab.py`, `studio-collab-sync.spec.ts` | PARTIALLY VERIFIED |

### Level 5 — Fashion

| Vision bullet | Code | Test | Status |
|---|---|---|---|
| WYA: wardrobe, categories, outfits, wear, recommendations, wear tracking, sustainability | `components/WardrobeWorkspace.tsx`, `lib/wardrobe3d.ts`, `lib/wearTracking.ts`, WYA adapter | `wardrobe-hangers.spec.ts`, `wearTracking.test.ts`, WYA tests | PARTIALLY VERIFIED (stubs dominate per brief) |
| TryOn: single/layered garments, fit, compare, save to WYA, moving cloth | `components/TryOnWorkspace.tsx`, `lib/tryOnFitting.ts`, `lib/garmentFit.ts`, `lib/clothSimulation.ts` | `tryOnFitting.test.ts`, `garmentFit.test.ts`, `clothSimulation.test.ts` | PARTIALLY VERIFIED |
| VELARIS: browse, inspect 3D, customise, gemstone/material info, classification, similarity, wear | `components/VelarisWorkspace.tsx`, VELARIS adapter | `test_velaris_mesh.py` | PARTIALLY VERIFIED |
| Boss: one complete look (clothes + jewellery) live on avatar at home, street, for a friend | `lib/looks.ts`, shared identity API | `looks-sync.spec.ts` (home + shared avatar verified) | PARTIALLY VERIFIED (friend/street-not-separately not browser-verified) |

### Level 6 — Galleria economy

| Vision bullet | Code | Test | Status |
|---|---|---|---|
| Shops, browse, buy; wallet, balance, history, ownership, inventory, marketplace | `lib/mall.ts`, `lib/mallApi.ts`, `lib/inventory.ts`, `MallShop.tsx` | `test_mall_wallet.py`, `inventory.test.ts`, `mall-wallet.spec.ts` | PARTIALLY VERIFIED |
| Creator listings, attribution, permissions, earnings | `lib/commissions.ts`, `commission_service.py` | `commissions.test.ts` | PARTIALLY VERIFIED |
| Boss: no double spend / duplicate item under repeated or concurrent purchases | — | none | NOT TESTED |

### Level 7 — Life

| Vision bullet | Code | Test | Status |
|---|---|---|---|
| NPCs with schedules in a living environment | `lib/npcs.ts`, `lib/worldInhabitants.ts`, `npc_dialogue.py` | `npcs.test.ts`, `venueNpcs.test.ts`, `test_npc_intelligence.py` | PARTIALLY VERIFIED |
| Luna: follows, waits, navigates, speaks, context, opt-in deletable memory, mock vs live labelled | `lib/luna*.ts`, `components/LunaCompanion.tsx`, `luna_memory.py`, `luna_local_replies.py` | `luna.test.ts`, `lunaFollow.test.ts`, `test_luna_memory.py`, `test_luna_local_replies.py` | PARTIALLY VERIFIED (live provider optional/unverified) |
| Stories/quests; Book of Fate persists | `lib/bookOfFate.ts`, `story_service.py`, `components/BookOfFate.tsx` | `bookOfFate.test.ts`, `test_stories.py` | PARTIALLY VERIFIED |
| Albums/memories: owner, privacy, sharing | `lib/memories.ts`, `album_service.py`, `components/MemoriesPanel.tsx` | `memories.test.ts`, `test_albums.py` | PARTIALLY VERIFIED |

### Level 8 — Together and create

| Vision bullet | Code | Test | Status |
|---|---|---|---|
| Synced movement, presence, friends, invites, visits, permissions, chat, shared activities | `lib/presence.ts`, `lib/social.ts`, `presence_store.py`, `SocialPanel.tsx` | `presence.test.ts`, `test_presence.py`, `presence.spec.ts` | PARTIALLY VERIFIED |
| Studio: create, edit, place, save, reopen, publish; creations in live world | `StudioPage.tsx`, `EditorViewport.tsx`, `lib/studio.ts`, `creation_studio.py` | `editor.test.ts`, `creation-collections.spec.ts`, `studio.spec.ts` | PARTIALLY VERIFIED |
| Boss: two real accounts on two machines; no private-data leak | — | none | NOT TESTED (single-machine only) |

### Level 9 — Final boss

| Vision bullet | Code | Test | Status |
|---|---|---|---|
| New-player journey: avatar → home → explore → drive → NPCs/Luna → decorate → wardrobe → try-on → jewellery → shop → friend visit → quest → memory → publish → return intact | E2E journey specs (`orvyne-journeys.spec.ts`, `avatar-home-journey.spec.ts`, ...) | partial coverage | PARTIALLY VERIFIED |
| 5 first-time testers, unassisted; fix top issues | — | none | NOT TESTED |
| 30-minute soak, no crash/leak; public build + demo video | `world-long-session.spec.ts` (trend stable, 25.9 MB/min slope flagged in reports) | `world-long-session.spec.ts` | PARTIALLY VERIFIED (soak not re-run this session; no demo video) |

---

## 6. BLOCKED items and what I need

No Level 0 item is BLOCKED.

To continue (Levels 1–9), I need:
1. **A real-GPU machine** (or GPU passthrough) — this box is headless software-GL (~17–41 fps, ~1,167 draws); the Level 1 boss (60 fps / <300 draws) cannot be honestly claimed here.
2. **Live downstream credentials/keys** — WYA/TryOn/VELARIS/Luna live API keys or model weights so Level 5/7 claims move beyond stubs (brief: they are currently stub-verified only).
3. **Licensed GLB character/building/vehicle assets + textures/audio** with a source/licence manifest — none shipped in `ar-vr/frontend` today (Level 2).
4. **Testers (5, first-time, unassisted)** for Level 9.
5. **ORVYNE Lane / home assignment data model** confirmation before building Level 3 persistent homes.

Plan: clear Levels 0–3 before adding features. Level 0 is complete (4/4 XP). Next: plan Level 1 (BatissePage module split, engine loop, instancing/LOD, then the 60 fps / <300 draws boss measurement).
