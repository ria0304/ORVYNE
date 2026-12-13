# ORVYNE — Vision Completion Pass (2026-12-13)

Source-verified audit + implementation slice. Local checkout only; nothing pushed.

## Implementation map (audit findings)

**Already working (verified in source):** single WebGL renderer/canvas shared by city and
hosted venues (`VenueExplorer` renders into the city's renderer with the city `ThreeViewer`
paused; venue lives as a world-space cell at offset `(0,0,-3000)` in the host scene);
shared `WorldSessionStore` preserves street position/yaw, cruiser (incl. riding), avatar and
companion identity across transitions and reloads; 24 catalogue destinations each with a real
3D interior, collision, interactives persisted via `/api/world/objects`, venue-scoped presence
(avatar/Luna/pets/chat/activities/object-state); city street network with entrance pads and
A* routing (`cityNetwork.ts`); Luna follow/stay/closer/navigate/interact/briefing/reminders via
one controller that rolls back on backend failure; parametric/photo-derived avatar shared across
home/street/venues/TryOn/WYA/VELARIS; Book of Fate chapters written only by real journey events.

**Disconnected/dead code found:**
1. Shop-staff simulation (`resolveShopBehaviour`, task badges/arms in `npcs.ts`) could never run:
   the backend NPC catalogue carried no `shop_role`/`shop_hours`, the frontend presence mapping
   dropped them, and `isShopStaff` missed the actual catalogue roles (`shop_keeper`,
   `shop_assistant`, `barista` — underscore forms). Closed-shop check also always failed.
2. Venue Luna was a fresh local actor per venue: entry ignored the street follow/stay state,
   in-venue stay/follow was never reported to the shared Luna controller/backend (forgotten on
   exit), and presence published Luna as always `following`.
3. A reload inside a venue resumed the destination but respawned at the entrance — the exact
   in-room spot was not persisted.
4. Venue inhabitants were the same three patrolling visitors in every destination, regardless
   of category or world-clock hour; no staff posts anywhere indoors.
5. The garment wear log (count + last-worn, shown in the wardrobe) lived only in browser
   `localStorage` on one device.

## What was implemented this pass

### 1. Shop NPCs wired end-to-end (Priority B)
- `ar-vr/backend/app/main.py`: NPC catalogue gains `shop_role`/`shop_hours` for Juno
  (shopkeeper, 09–20), Sora (shop_assistant, 09–21), Noor (barista, 07–19) and Theo (shopper,
  09–21); `GET /api/npcs` reports them (`null` for residential inhabitants).
- `ar-vr/frontend/src/lib/npcs.ts`: `isShopStaff` normalises role strings (underscores/spaces)
  and recognises `shop_keeper`/`shop_assistant`/`barista`; badge colours for the new roles;
  `ShopHours` is now the plain `{opens, closes}` shape the gateway sends; when a shop task
  changes, the inhabitant's served dialogue becomes the task line.
- `ar-vr/frontend/src/pages/BatissePage.tsx`: `WorldNpc` carries the shop fields; a presence
  gets `shop_assignment` only while actually posted to a street boutique or a commercial
  catalogue venue (the existing per-NPC destination picker), so staff work shops when posted
  and follow their residential schedule at home.
- Reused: existing `resolveShopBehaviour` task cycle (serve → restock → break → idle on the
  world clock), task badge colours, wave/restock arm animation, dialogue history.
- Tests: backend `test_shop_roles_and_hours_are_reported_for_shop_npcs`; frontend catalogue-role
  `isShopStaff` cases.

### 2. Luna continuity across the doorway (Priority C)
- `VenueExplorer` accepts `lunaFollowing` (initial shared state) and reports every in-venue
  `stay`/`follow`/`come closer` through `onLunaFollowingChange`; presence companion mode now
  reflects the real mode instead of a hardcoded `following`.
- Threaded `BatissePage → WorldDestinationLayer → VenueExplorer`; the host applies changes via
  the existing `useLunaController.setFollowing`, which persists through the backend and rolls
  back on failure — the venue panel therefore cannot claim a change that did not persist.
- `worldSession.saveIdentity` already recorded follow state at street entry; now venue changes
  flow back so exit restores the state the player actually left Luna in.

### 3. In-venue position persistence (Priorities A/G)
- `worldSession.ts`: additive `venue` snapshot `{destinationId, position, yaw}` (validated on
  restore; cleared on exit/travel/fresh entry) + `saveVenuePosition` + `resumeVenuePosition`.
- `VenueExplorer` reports its venue-local `{x, z, yaw}` once a second and on unmount, and
  resumes at that spot (no entry dolly) when `initialPosition` matches; otherwise spawn as before.
- `BatissePage` supplies the resumed spot and ignores late reports from the previous venue
  after travelling. A reload now returns to the exact place inside the room, not just the room.

### 4. Venue inhabitants by destination (Priority B, interiors)
- New pure module `ar-vr/frontend/src/lib/venueNpcs.ts` (+ tests): commercial venues staff a
  stationed shopkeeper + cashier with a browsing shopper; cultural venues station a guide;
  residential/recreational keep residents/visitors. Staffing follows the world clock
  (09:00–21:00): outside hours staff hold their post, stop waving customers in, and their lines
  say the venue is closed. Same three names/avatars as before — no new scene cost.
- `VenueExplorer` executes the plan from the destination catalogue category + the hosted
  `timeOfDay` (standalone Studio visits use their default daytime).

### 5. Server-side wear log (Priorities E/G)
- New additive table `garment_wears` (`database.py`, per-user unique item, count, last worn);
  `GET/POST /api/identity/wear` in `main.py` (delta recording, visit-context guard matching the
  outfit endpoints, per-user isolation).
- `wearTracking.ts`: `mergeWearLogs` (max count — synced wears never double-count; latest
  last-worn wins) and `wearSyncDelta` (offline wears to post up), `normalizeWearLog`.
- `BatissePage`: loads server log, merges with the device cache, posts outstanding deltas;
  each equip also posts `count_delta: 1` fire-and-forget (local cache remains the offline record).
- Tests: backend round-trip/isolation/validation; frontend merge + delta cases.

No new dependencies, no migrations of existing tables (one additive table via `create_all`),
no visual-identity changes. The pre-existing uncommitted avatar-smile test/`waveArm` reset found
at audit time were left as-is and pass.

## Vision completion matrix

| Vision area | Status | Evidence / notes |
|---|---|---|
| One continuous world (shared renderer/scene) | Mostly complete | One canvas/renderer/scene graph; venue is a world-space cell, not physically attached to its street building; transition is fade + dolly at the doorway |
| Home → street → destination movement | Mostly complete | Walk-to-entrance entry, exact street/vehicle restore, now exact in-room resume; no walk-through geometry between street and interior |
| Living neighbourhood NPCs | Mostly complete | World-clock schedules, doorway-aware paths, greetings, shop staff now wired (street + commercial venues); venue staff are stationed, not yet counter-anchored to specific props; no LLM dialogue |
| Luna as one companion | Mostly complete | Same persisted companion everywhere; follow/stay now continuous across doorways; local actions honest about failure; live chat quality unverified (needs provider key) |
| Avatar identity continuity | Mostly complete | One saved parametric/photo-derived avatar + outfit everywhere; greeting/smiling expression work present; photoreal reconstruction blocked on trained model/GPU |
| WYA wardrobe integration | Mostly complete | Garments on 3D hangers, looks sync, wear history now server-persistent; sustainability is WYA-reported, not computed here |
| TryOn fitting | Partial | Image + parametric 3D fitting with cloth solver (bending/anisotropy/collision/inertia); not photoreal cloth; live quality depends on TryOn service |
| VELARIS jewellery | Partial | Design + GLB mesh + display work locally; trained gemstone/type classifiers blocked on checkpoints/data (honest readiness reporting, no fake scores) |
| Social / multiplayer | Mostly complete | Presence (city/mall/venue scopes), friends, visits, chat/emotes, shared activities/objects, communities; horizontal scaling via optional Redis unverified |
| Book of Fate / stories / quests | Mostly complete | Chapters/objectives advance only from real journey/venue/activity events server-validated |
| Creator / Studio / marketplace | Mostly complete | Real-time co-editing over presence, versioned saves with merge, virtual-credit marketplace with moderation |
| Persistence (player/world) | Mostly complete | Gateway DB for identity, outfit, wear log (new), world/NPC state, sessions; venue-local spot now persisted; localStorage remains only as offline cache/session mirror |

## Remaining work (ranked)

1. **Physically attach interiors to street buildings** (walk-through doorway instead of
   fade/dolly cell at −3000). Largest remaining continuity gap; needs venue shells aligned to
   city building footprints and one player controller across the threshold.
2. **Venue staff anchored to props** (shopkeeper behind counter, cashier at till) rather than
   post points on a patrol rectangle; street-shop interiors likewise.
3. **Live-provider verification** for Luna chat and VELARIS generation with real keys/weights;
   trained VELARIS classifiers and photoreal avatar reconstruction (external models/GPU).
4. **Full-world multiplayer movement sync** beyond venue/city scopes and a measured
   multi-client performance budget for the whole city (venue/3-client baselines exist).
5. **Navmesh-grade Luna/NPC pathfinding** in cluttered home layouts (current doorway graph +
   furniture detours + steering/recovery).

## Verification (actually performed)

- Backend: `PYTHONPATH=backend python3 -m pytest -q` → **594 passed, 9 skipped** (skips are the
  pre-existing optional live-downstream/Redis tests). Targeted NPC + outfit/wear files: 21 passed.
- Frontend: `npx tsc --noEmit` clean; `npm test` → **669 passed in 87 files**;
  `npm run build` passed.
- Browser (real gateway on :8001 I started, Chrome via Playwright): `venue-studio.spec.ts`
  **2 passed**; `venue-coverage.spec.ts` (all 24 interiors enter/exit) **1 passed**.
- Not performed: manual multiplayer with real accounts against live WYA/TryOn/VELARIS
  generation, hardware gamepad, or long-session performance profiling. Luna/VELARIS live-provider
  paths remain unverified here, as before.

## Final assessment

1. **One continuous world?** Operationally yes for rendering/session (one renderer, scene graph,
   session), not yet spatially — interiors are cells entered at a doorway moment, not attached geometry.
2. **Natural movement home → city → destinations?** Yes: walk to an entrance, fade/dolly in,
   exact position/vehicle/avatar/Luna preserved in both directions, and now exact in-room spot on reload.
3. **NPCs genuinely active?** Street NPCs run world-clock schedules with pathing, greetings and
   now real shop duties when posted; venue inhabitants are role-staffed by category and hours.
4. **Luna integrated?** Yes as one persisted companion; follow/stay/closer/interact work locally in
   venues and persist back to the shared controller; chat answers use the venue zone context.
5. **Avatar identity consistent?** Yes — one saved avatar/outfit rendered in every context.
6. **WYA/TryOn/VELARIS connected?** Through the gateway and in-world service doors; wear history is
   now durable server-side. Depth of TryOn/VELARIS generation still depends on their own services/models.
7. **Player state persistent?** Identity, outfit, wear, world, NPC relationships, sessions and now
   in-venue position are in the coordination DB (or validated session mirror); browser storage is cache.
8. **Before the vision is complete:** attached walk-through interiors, prop-anchored staff,
   live AI/model verification, and whole-world multiplayer/perf hardening (ranked above).
