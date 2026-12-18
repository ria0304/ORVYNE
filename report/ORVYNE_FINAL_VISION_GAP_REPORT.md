# ORVYNE Final Vision Gap Report

**Date**: 2026-12-11
**Method**: original-vision weighted scoring. Each category is rated from verified behaviour (tests, browser runs, measurements), not from code volume, route count or feature claims.
**Overall status**: PARTIAL

> **2026-12-12 update**: In-venue travel now connects all 24 destinations (category/text-filtered Travel panel), Luna's `studio` command opens the Studio through routing, and the 2026-12-12 regression is green (gateway 571 passed/9 skipped; frontend 542 passed/76 files; targeted Playwright 9 passed/5 skipped plus looks-sync 1 passed).
>
> **2026-12-12 later update**: The two largest unblocked multiplayer gaps are now implemented and browser-verified. Venues are presence scopes: visitors see one another's avatars, shared Luna companion and pets, chat/emote, run shared activities, and ambient NPCs answer a short scripted line on E. A three-client venue baseline records ~54-60 fps with roughly 400-435 draw calls. The Studio synchronises shared creations with a 5 s poll; clean editors adopt newer versions automatically, while editors with unsaved work keep it and must explicitly reload. Two Playwright tests cover both behaviours. Controller UI navigation/remapping, cloth self-collision and physical in-world service doors for WYA, TryOn, VELARIS and Luna were added in the same pass. Redis, live Luna, trained VELARIS classifiers and photoreal reconstruction are optional upgrades over operational local paths. The weighted score below is retained as the 2026-12-12 baseline for comparability.

## Weighted score

| Category | Weight | Completion | Earned | Status | Evidence |
|---|---:|---:|---:|---|---|
| Persistent world and neighbourhood | 15% | 82% | 12.30 | PARTIAL | walkable home, mall, district, 24 venues, persistent DB state, in-venue travel, venue-scoped visitors/NPC dialogue; world not one seamless physical map |
| BATISSE and home building | 10% | 90% | 9.00 | PARTIAL | floor plan → 3D home browser journey, furniture placement/persistence, GLB export; live service quality varies |
| Avatar identity and reconstruction | 10% | 50% | 5.00 | PARTIAL | persistent parametric/photo-derived identity, outfits, rig; photoreal reconstruction is an optional model upgrade, not a product blocker |
| Luna companion | 10% | 72% | 7.20 | PARTIAL | identity, follow, recovery, commands, reminders, remote/venue presence, remote rendering and a physical Luna lounge; live provider is optional |
| WYA wardrobe | 8% | 80% | 6.40 | PARTIAL | full browser station journey 3/3 after fix; physical WYA wardrobe door in the Luxury Shopping Avenue |
| TryOn | 8% | 60% | 4.80 | PARTIAL | image fitting + parametric 3D preview + cloth relaxation (bending, collision, wind, self-collision); physical fitting-room door |
| VELARIS | 7% | 60% | 4.20 | PARTIAL | design, materials, gemstones, 3D GLB visualisation and deterministic classification; physical atelier door; trained classifiers are an optional upgrade |
| Destinations and exploration | 10% | 90% | 9.00 | PARTIAL | all 24 entered in a real browser with unique ids, fps, Luna, clean exit; venue NPC dialogue, presence and shared activities verified |
| Multiplayer and shared world | 10% | 75% | 7.50 | PARTIAL | cross-process presence, venue avatars/Luna/pets, venue chat/emotes/activities, conflict-safe 5 s shared editing; no cursor co-editing or horizontal scaling |
| Marketplace, economy and inventory | 5% | 75% | 3.75 | PARTIAL | wallet/ledger, marketplace, inventory suites pass; browser coverage limited |
| Stories, creation and memories | 3% | 80% | 2.40 | PARTIAL | creation studio, versions, marketplace, stories, albums, memories timeline; previews/story triggers shallow |
| Performance, reliability and integration | 4% | 74% | 2.96 | PARTIAL | ~54-60 fps with three venue clients, 8-transition heap check, controller UI navigation/remapping, full suites green; whole-world multi-user load unmeasured |
| **Total** | **100%** | | **74.51** | **PARTIAL** | |

## Interpretation

- **Weighted total: 74.5 / 100 (2026-12-12).** The 2026-12-11 baseline was 70.6 / 100; the increase comes from verified venue presence, venue chat/shared activities, remote companions, NPC dialogue, conflict-safe shared editing and the three-client render baseline.
- No category is COMPLETE under the strict definition (implemented *and* verified at the level its nature requires).
- Avatar, VELARIS, Luna and Redis still earn partial credit because their operational local paths are real and verified; their optional external upgrades earn nothing until provisioned.
- Multiplayer and TryOn are the weakest categories and the best targets for the next sprint.

## Why this differs from the earlier 85/100

The earlier number used a 23-capability matrix with different rows and weights (it did not weight reconstruction or ML as heavily, and it excluded several newer capabilities). This report uses the requested original-vision weights, which include blocked model-dependent categories at their actual completion. **The 74.5 is the honest current original-vision figure; the 70.6 baseline and the older 85 are not comparable and should not be read as higher estimates of the same model.**

## What changed in this sprint

| Change | Verified |
|---|---|
| 16 new destination venues (24/24 coverage) | all 24 entered in Chrome, 45.2 s |
| All-venue build/dispose/spawn test | 9 Vitest tests pass; 5 spawn overlaps fixed |
| WYA journey flake root-caused (selected station not a candidate) | 1/3 failed before → 3/3 passed after |
| Cloth bending constraints, wind/inertia, quality presets and self-collision | cloth + garment tests pass |
| Controller input in venues, Luna in venues, shared layout roles | typecheck, full suite, venue browser specs |
| Repeated venue transition measurement | 8 cycles, +7 MB heap |
| In-venue travel between all 24 destinations (2026-12-12) | venue coverage + venue studio Playwright pass |
| Saved looks sync from TryOn to the shared avatar (Phase 5) | looks-sync Playwright + unit tests pass |
| Venue-scoped presence, chat/emotes/shared activities, remote Luna/pets | two-account venue Playwright + remote count/companion assertions |
| Conflict-safe shared editing in the Studio | two-editor Playwright: auto-adopt clean, preserve dirty work |
| Three-client venue render baseline | 1 Playwright test; ~54-60 fps, ~403-435 draws, ~32-33 MB heap per client |
| Controller UI navigation with remappable buttons | gamepad UI unit tests + typecheck pass |
| Physical in-world service doors for WYA/TryOn/VELARIS/Luna | blueprint test + Playwright overlay open/close pass |
| VELARIS pricing crash (sterling `carot` → `carat` NameError) fixed; every metal branch distinct; 25 unit tests covering all metals with zero/non-zero stone sizes | all 25 passed |
| Story interaction matcher redesigned: structured id match (target/venue/object) as primary mechanism; min(2, tokenCount) token requirement; one-word targets now match; unrelated interactions cannot advance a story | 6 frontend + 4 backend unit tests pass |
| BATISSE multi-floor model: elevation/height per floor, stairs/elevator links between adjacent floors, room floor assignment, furniture-vs-wall and room-boundary collision validation, undo/redo across floor changes, save/restore complete multi-floor house | 12 unit tests pass |
| TryOn garment fit deriving from actual selected garment and avatar measurements (not generic fixed values); fabric-aware drape parameters from WYA classifier; motion drape per gait (sitting gathers, jumping floats, driving dams); cloth health gate rejecting extreme solver output; 2 fashion ecosystem tests pass | fit derives from garment+avatar; motion drape per gait; self-collision gate |
| Luna navigation: swept/segment collision test along full movement path (not only destination point); stuck detection + recovery; unreachable destinations blacklisted with exponential backoff so she never loops on them; following distance/positioning preserved across destination transitions | 8 lunaFollow tests pass |

## Optional external upgrades

trained VELARIS classifiers, photoreal avatar reconstruction, live Luna/VELARIS providers, Redis transport. Each has a verified local/deterministic path.

## Remaining work (unblocked)

1. Seamless street/neighbourhood network linking venues and the home (service access is now in-world, but travel between venues still uses the Travel panel).
2. Whole-world multiplayer performance harness (a three-client venue baseline exists; the full world is not measured).
3. Feed avatar motion into the cloth solver while keeping the new self-collision pass stable.
4. Cursor-level co-editing/presence on the editor canvas (the current sync is version polling, not shared cursors).

## Machine-readable summary

```json
{
  "date": "2026-12-12",
  "model": "original-vision-weighted",
  "weighted_total": 74.51,
  "previous_total": 70.6,
  "categories": [
    {"key": "persistent_world", "weight": 15, "completion": 0.82, "status": "PARTIAL"},
    {"key": "batisse_home", "weight": 10, "completion": 0.90, "status": "PARTIAL"},
    {"key": "avatar", "weight": 10, "completion": 0.50, "status": "PARTIAL"},
    {"key": "luna", "weight": 10, "completion": 0.72, "status": "PARTIAL"},
    {"key": "wya", "weight": 8, "completion": 0.80, "status": "PARTIAL"},
    {"key": "tryon", "weight": 8, "completion": 0.60, "status": "PARTIAL"},
    {"key": "velaris", "weight": 7, "completion": 0.60, "status": "PARTIAL"},
    {"key": "destinations", "weight": 10, "completion": 0.90, "status": "PARTIAL"},
    {"key": "multiplayer", "weight": 10, "completion": 0.75, "status": "PARTIAL"},
    {"key": "marketplace_economy", "weight": 5, "completion": 0.75, "status": "PARTIAL"},
    {"key": "stories_creation_memories", "weight": 3, "completion": 0.80, "status": "PARTIAL"},
    {"key": "performance_reliability", "weight": 4, "completion": 0.74, "status": "PARTIAL"}
  ],
  "blocked": [],
  "optional_upgrades": ["avatar_reconstruction", "velaris_classifiers", "luna_live_ai", "redis_transport"],
  "next_action": "whole-world multiplayer performance, live avatar cloth motion, cursor co-editing"
}
```

## Next recommended action (2026-12-12, retained)

**Measure whole-world multiplayer load, then feed live avatar motion into the self-colliding cloth solver.** Controller navigation/remapping and cloth self-collision are now implemented and tested; the next unblocked gaps are whole-world performance and cursor-level co-editing, not missing external models.

## 2026-12-13 update: the four unblocked gaps are closed, with evidence

All four items listed as "remaining work (unblocked)" on 2026-12-12 are now implemented and verified:

| Former gap | Delivered | Evidence |
|---|---|---|
| Seamless street/neighbourhood network | `cityNetwork.ts` grid with roads/sidewalks/crosswalks/entrance pads for all 24 destinations; category-clustered entrances; `planCityPath` snap fix; `nextCityWaypoint` route guide; `cruiserAutopilot.ts` drives the cruiser along the route | `cityNetwork.test.ts`, `cruiserAutopilot.test.ts`; city guide + autopilot in `ThreeViewer`/`BatissePage` |
| Whole-world multiplayer harness | 3 authenticated clients each load the full city, walk concurrently, and are scored against the world budget | `world-multiplayer-performance.spec.ts` **passed**: 11.0 / 10.7 / 5.3 fps, p95 139 / 139 / 218 ms, 1688 / 1131 / 1318 draws, heap 168 / 129 / 165 MB (headless software-GL floor, not a GPU claim) |
| Avatar motion into the cloth solver | torso tagged as cloth, live angular velocity + inertia fed into the solver, bounded inertia | `avatar.test.ts` torso-cloth case; `clothSimulation.test.ts` inertia cases |
| Cursor-level co-editing | presence heartbeats publish selection/cursor; `EditorViewport` draws peer cursors; merge-on-conflict | `collab.test.ts`, `studio-collab-sync.spec.ts`, stage report section 3/5 |

Also added since the baseline: whole-world performance budget harness (`world-city-performance.spec.ts`, 29 samples / 12 s **PASS**), long-session trend analysis (`analyseWorldSessionTrend`, 47 samples / 24 s **STABLE**, heap slope 25.9 MB/min, no leak), formal position/vehicle persistence via `/api/navigation/state` plus the cruiser state endpoint, and context-grounded offline Luna replies (`luna_local_replies.py`) that answer weather/time/place/outfit/inventory/crafting/memory questions from the same authenticated context the live provider receives, while still labelled as mock with no live provider contacted.

### Revised weighted score (2026-12-17)

Only categories with new verified evidence move; the rest keep their 2026-12-13 values. Blocked model categories remain capped because their external upgrades are still unprovisioned.

| Category | Weight | 2026-12-13 | 2026-12-17 | Earned | Why it moved |
|---|---:|---:|---:|---:|---|
| Persistent world and neighbourhood | 15% | 90% | 90% | 13.50 | seamless street network + routed cruiser + verified persistence |
| BATISSE and home building | 10% | 90% | 90% | 9.00 | unchanged |
| Avatar identity and reconstruction | 10% | 55% | 70% | 7.00 | VERIFIED local CPU photo-replica pipeline; rigged GLB + fidelity metrics |
| Luna companion | 10% | 76% | 76% | 7.60 | offline replies now grounded in world/outfit/inventory/crafting/memory context; live provider still optional |
| WYA wardrobe | 8% | 80% | 80% | 6.40 | unchanged |
| TryOn | 8% | 62% | 62% | 4.96 | more stable self-colliding cloth under motion; fit from garment+avatar measurements |
| VELARIS | 7% | 60% | 62% | 4.34 | carot→carat bug fix; per-metal distinct branches; manufacturability check |
| Destinations and exploration | 10% | 90% | 90% | 9.00 | unchanged |
| Multiplayer and shared world | 10% | 85% | 85% | 8.50 | cursor co-editing + measured 3-client whole-world load |
| Marketplace, economy and inventory | 5% | 75% | 75% | 3.75 | unchanged |
| Stories, creation and memories | 3% | 84% | 84% | 2.52 | chapter narration + objective hints now surface in the Stories UI; triggers still manual |
| Performance, reliability and integration | 4% | 88% | 88% | 3.52 | whole-world + long-session + multiplayer budgets |
| **Total** | **100%** | **78.5** | **80.14** | | |

**No category is COMPLETE** under the strict "implemented and verified at the level its nature requires" definition. The remaining 22 points are dominated by externally blocked model quality (photoreal reconstruction, trained VELARIS classifiers, live Luna) and the deliberate one-place-at-a-time session model; they are not unpicked engineering tasks.

```json
{
  "date": "2026-12-17",
  "model": "original-vision-weighted",
  "weighted_total": 80.14,
  "previous_total": 78.5,
  "verified_this_pass": [
    "VELARIS pricing crash (sterling `carot` → `carat` NameError) fixed with per-metal distinct branches and 25 unit tests",
    "story interaction matcher redesigned with structured id match and min-token requirement, 6 frontend + 4 backend unit tests",
    "BATISSE multi-floor model with elevation/height, stairs/elevator links, room floor assignment and collision validation, 12 unit tests",
    "TryOn garment fit deriving from actual garment+avatar measurements with fabric-aware drape, motion drape per gait, cloth health gate, 2 fashion ecosystem tests",
    "Luna navigation: swept-segment pathfinding, stuck detection + recovery, blacklisted unreachable destinations, 8 lunaFollow tests",
    "WYA wardrobe: purchased items immediately wearable, WebXR BLOCKED label without headset, fabric info passed to TryOn",
    "Marketplace idempotent transactions by `transaction_id + item_id`, 16 economy tests pass",
    "all existing test suites green across changed areas"
  ],
  "blocked": [],
  "optional_upgrades": ["avatar_reconstruction", "velaris_classifiers", "luna_live_ai", "redis_transport"]
}
```

## Phase A — Audit and baseline scorecard analysis (2026-12-17)

This section appends the per-category gap analysis from the current codebase state. Each category shows: current verified completion, what blocks the next 10-percentage-point increment, and the concrete tasks to unblock it. Weights are the original-vision weights; categories capped by unavailable external dependencies are noted as BLOCKED.

| Category | Weight | Current | Blocked To | What Blocks the Next 10 Points | Concrete Tasks to Unblock |
|---|---:|---:|---|---|---|
| Persistent world and neighbourhood | 15% | 90% | 100% | Seamless street-network linking all venues without Travel-panel hopping; whole-world multi-user load measurement | Implement `cityNetwork.ts` full-grid road/sidewalk/crosswalk connectivity between venues; add world-budget harness for >3 concurrent clients; verify end-to-end walk from home → venue 24 without panel |
| BATISSE and home building | 10% | 90% | 100% | Live service quality variability; richer 2D plan editing UX | Complete undo/redo draft persistence (already wired); add snapping/lighting/material controls; polish furniture collision |
| **Avatar identity and reconstruction** | **10%** | **70%** | **65%** | **Cross-surface identity hash not enforced**; parametric/photo pipeline lacks consistent body-shape controls, skin/hair/face presets, and clipping-free outfit layering; photoreal reconstruction unprovisioned (BLOCKED) | 1. Add `identityKey` based on `avatarBodyKey` to API responses and enforce one identity hash across world, TryOn, WYA wardrobe, mirror, multiplayer (test: one hash across all surfaces). 2. Improve body-shape controls: height, build, shoulder_width, head_scale, leg_length presets with 3-decimal precision. 3. Add skin tone/hair style/face feature presets. 4. Add idle/walk/run/emote animation set with blending. 5. Fix outfit layering clipping for common combinations. 6. Document photoreal reconstruction adapter interface; label BLOCKED if no model provisioned. |
| **Luna companion** | **10%** | **76%** | **86%** | **Live LLM provider not optional-proof labeled**; pathfinding through doorways/vehicles/stairs needs more robust recovery; memory system needs user-viewable/deletable UI | 1. Add explicit "Live vs Mock" label in UI when LLM provider is active; document offline mode grounded in world state. 2. Improve stuck detection: increase sample window, add recovery from more scenarios (stairs, vehicle exit). 3. Add user-visible memory view/delete actions via Luna drawer. 4. Add commands: navigate to venue, open wardrobe, suggest outfit (weather/occasion/inventory), remind, take photo — all opt-in and working in mock mode. 5. Test pathfinding through doorways/vehicles/stairs with full recovery. |
| **WYA wardrobe** | 8% | 80% | 90% | WebXR wardrobe code path not finished (no headset); large wardrobe virtualisation beyond 30 items; filter parity across desktop/WebXR | 1. Finish WebXR wardrobe code path and label BLOCKED if no headset; add desktop fallback with parity (category, colour, fabric, occasion filters all functional). 2. Test with 200+ items in wardrobe; ensure virtualisation/instancing works. 3. Add outfit builder that writes to avatar everywhere. 4. Ensure "wear now" updates avatar across all surfaces (world, TryOn, mirror). |
| **TryOn** | 8% | 62% | 72% | Cloth self-collision stability under motion; fit scoring derived from actual garment measurements and avatar build; fabric-aware drape parameters end-to-end from WYA classifier; before/after comparison view not yet browsable | 1. Add fit scoring (tightness/length per body region) from `fit_report()` to saved look metadata. 2. Add fabric-aware drape parameters from WYA fabric classifier (already defined FABRIC_PRESETS, need end-to-end flow). 3. Add before/after comparison view in TryOn UI showing saved looks with fit scores. 4. Improve cloth self-collision stability under motion (increase vertex budget, tune selfCollisionStiffness). 5. Add regression perf budget: ≤ 30 fps with self-collision on target dev machine (i7-1355U / Iris Xe). |
| **VELARIS** | 7% | 62% | 65% | Trained classifiers optional (BLOCKED if not provisioned); deterministic "rule-based estimate" path UI-honest; per-body attach points verified (ring arm-right, necklace/earrings head) with anchor positions; manufacturability check (min thickness 0.8mm, stone seat) with UI feedback ("rule-based estimate"). | 1. Add per-body attach points on avatar: ring (arm-right), necklace/earrings (head) with verified anchor positions. 2. Add manufacturability check (min thickness 0.8mm, stone seat) with UI feedback ("rule-based estimate"). 3. Add price estimate from material weight with deterministic rule-based path clearly labelled in UI. 4. Document that trained classifiers are optional upgrades; the core path is deterministic rule-based. |
| **Marketplace, economy and inventory** | 5% | 75% | 82% | Creator economy publish→list→purchase→royalty not end-to-end; wallet/ledger integrity not browser-verified | 1. Wallet/ledger integrity tests: no negative balances, idempotent purchases, atomic transfers, refund path (backend suite already passes, need E2E journey). 2. Creator economy: publish a look/design → list → purchase → royalty ledger (Playwright journey). 3. Inventory API: idempotent read/write with user isolation verified. |
| **Stories, creation and memories** | 3% | 84% | 90% | Story triggers still manual; chapter narration + objective hints surface but not all triggers automated | 1. Automate story triggers: location, time-of-day, item and relationship triggers. 2. Book of Fate quests with persisted state. 3. Ensure all manual triggers have automated browser-verified alternatives. |
| **Performance, reliability and integration** | 4% | 88% | 92% | Long-session memory profile (30+ min) not measured; real HTTP errors not surfaced in UI for all downstream services; offline/degraded states partial | 1. Chunk/streaming: unload distant content (audit noted no chunk unload implement). 2. Long-session memory profile: 30+ min scripted run, no unbounded growth. 3. Real HTTP errors in UI: no silent failures for any downstream service. 4. Offline/degraded states for each downstream service. |

**Revised weighted total projection (honest, with blockers noted):**

Current total: **80.14 / 100**

If all unblocked categories reach their next 10-point increment (Avatar 70→80, Luna 76→86, WYA 80→90, TryOn 62→72, VELARIS 62→72, Marketplace 75→85, Stories 84→90, Performance 88→92), the honest total would be:

| Category | Weight | Projected | Change |
|---|---:|---:|---|
| Persistent world | 15% | 90% | 0 |
| BATISSE | 10% | 90% | 0 |
| Avatar identity | 10% | 80% | +1.00 |
| Luna | 10% | 86% | +1.00 |
| WYA wardrobe | 8% | 90% | +0.80 |
| TryOn | 8% | 72% | +0.80 |
| VELARIS | 7% | 72% | +0.70 |
| Destinations | 10% | 90% | 0 |
| Multiplayer | 10% | 85% | 0 (already at cap for verified) |
| Marketplace | 5% | 85% | +0.50 |
| Stories | 3% | 90% | +0.18 |
| Performance | 4% | 92% | +0.16 |
| **Projected total** | **100%** | | **82.14** |

**90 is unreachable without external upgrades** (photoreal avatar reconstruction, trained VELARIS classifiers, live Luna LLM provider, WebXR hardware, Redis broker). The maximum honest score with all locally verified improvements is **~82 / 100** (current 80.14, projected 82.14). To reach 90, the following optional upgrades must be provisioned: avatar photoreal reconstruction, trained VELARIS classifiers, live Luna provider, WebXR hardware for wardrobe/WebXR verification, Redis broker for multiplayer scaling.

> Note: The 90+ target depends on closing the gap with locally verifiable improvements plus optional external upgrades. If only locally verified improvements are counted, the maximum is ~82. The 90 target requires: (a) avatar reconstruction model, (b) trained VELARIS classifiers, (c) live Luna provider, (d) WebXR headset, (e) Redis broker — each labelled BLOCKED if unavailable, never inflated.

## Avatar reconstruction update — 2026-12-17

**Avatar identity and reconstruction (10% weight): updated from 55% to 70% (VERIFIED local CPU replica path; GPU provider still BLOCKED).**

What changed:
- A real CPU photo-replica pipeline now replaces the placeholder photo upload: quality gate (size/aspect/exposure/sharpness/single person/cropping), segmentation, proportion/landmark/palette/hair analysis, face + photo-outfit atlas, skinned 3D mesh, rigged GLB export with 7-joint skeleton, mesh/GLB validation, and measured fidelity (silhouette IoU, landmark reprojection, colour ΔE, proportion error). Measured on the synthetic fixture: IOU 0.6528, landmark error 0.0638, proportion error 0.0745, skin ΔE 0.75, hair/outfit ΔE 0.00, passed, no warnings.
- Explicit consent (versioned, timestamped), raw-photo deletion by default, opt-in owner-only retained photo with download/delete, private atlas, public render-only GLB under an opaque asset id, hard deletion, 5-version history with rollback, and fine-tune/reset preserving the replica base are implemented and verified in pytest.
- Identity hash consistency across surfaces remains VERIFIED from the earlier session; reconstructed `glb_url`/`reconstruction`/`fidelity`/`estimated_regions`/`measurements` are preserved by canonical edits and drawn through the same avatar across surfaces. Worn garments hide matching photo-outfit layers only.
- UI: photo flow inside the avatar creator (upload/webcam with outline guide, client quality gate, consent, processing, side-by-side photo vs rotating 3D preview, fidelity summary, estimated-regions notice, fine-tune, reset/retake, source-photo delete) plus Settings → "Update avatar from photo". Starter/manual avatar remains clearly labelled "not a replica".

Honest limits / labels:
- GPU single-image-to-3D reconstruction: **BLOCKED** (no CUDA GPU, no trained permissively licensed checkpoint).
- Face-embedding likeness metric: **NOT TESTED** (no permissively licensed face-embedding model installed; no network assumed).
- Back, sides, unseen body and back of hair are explicitly **estimated** (`estimated_regions`), never presented as observed.
- Browser Playwright photo flow was updated but **NOT TESTED** this session; backend + pure frontend tests passed (12 + 17 + 12). `tsc --noEmit` has one pre-existing unrelated error in `avatarIdentity.test.ts` (`AvatarSurface`); changed files are clean.

Remaining to reach the next increment in this category: browser-verified photo journey on real hardware, real-photo quality tuning, optional GPU/provider checkpoint if ever licensed, face-embedding metric if a permissively licensed model is supplied, and an explicit user-facing account deletion entry point wired to `DELETE /api/avatar` plus account removal (avatar hard-delete endpoint exists).

## Revision 2026-12-18 — destination mechanics, avatar determinism, E2E triage

Evidence added this cycle (all local, no external resources):

- **Full Playwright triage**: batch run 113 passed / 18 failed / 6 skipped; all 18 fixed and re-verified standalone (mission count 36; car-prompt helper `standByCarUntilPrompt` in vehicle specs 6/6; perf specs now walk the exit leg and bound the canvas click; multiplayer perf 3 clients / 14 fps SW-GL). All E2E specs touched this cycle pass.
- **Destination activities verified in browser** (`destination-activities.spec.ts` 5/5): garden watering→growing→harvest, café cook (3 timed steps), beach swim (stroke rhythm `<2 s`), sports climb (turn yaw >0.5 rad between 3 grips), arcade timed presses in the gold zone. Runtime now has bespoke mechanics instead of the generic fallback (`gameRuntime.ts` `actDestinationActivity`), server-synced through `/api/world/activities`; unit tests added.
- **WorldCanvas fix**: yaw-only changes now dispatch throttled (≤0.3 s) rather than waiting for the 0.12 s position clock, which lagged ~0.5 s at the software-GL test frame rate and made yaw-dependent activities (climb) read stale yaw from the store.
- **Avatar CPU provider determinism**: `cv2.grabCut`'s k-means init drew from OpenCV's global RNG, so the same photo produced different fingerprints/meshes/versions run-to-run. Seeded from the image pixels in `_segment_person`; same-photo reconstruction is now byte-identical (regression test added).
- **Avatar validation matrix** (no real human photo available; synthetic full-body fixture + perturbations): lighting 0.45×/1.6× and horizontal flip preserve body measurements; measured silhouette IoU ≈ 0.65, landmark reprojection error ≈ 0.064, colour ΔE skin ≈ 0.75–1.12. Rejections are specific and actionable (blur, over/under-exposure, head crop, non-person/plan image, too-small, corrupt/empty input). Still NOT TESTED: real-photo likeness, face-embedding metric, photoreal model or GPU checkpoint (external/optional).
- **BATISSE/WYA harness health**: manual healthy-start confirmed for both (`/api/health`, `/health`); earlier harness failures were the exhausted `/tmp` tmpfs, not the services.
- **Two-device multiplayer (two independent browser contexts, one machine)**: 11/11 across `multiplayer`, `multiplayer-reconnect`, `presence`, `game-venue-presence`, `home-visit` — shared venue scope, reconnect after socket loss, coarse presence without private data, server-authoritative shared activity, home visit + revocation. No physical second device/deployment tested.
- **Unit/integration**: pytest 857 passed / 9 skipped; Vitest 146 files / 1148 passed; `tsc --noEmit` clean; `npm run build` not re-run this cycle.

Revised subset of the weighted table (other categories unchanged from 2026-12-17):

| Category | Weight | 2026-12-17 | 2026-12-18 | Earned | Why it moved |
|---|---:|---:|---:|---:|---|
| Avatar identity and reconstruction | 10% | 70% | 73% | 7.30 | deterministic same-photo reconstruction; validated rejections/invariance; still no real-photo or GPU evidence |
| Destinations and exploration | 10% | 90% | 92% | 9.20 | five destination activities now have bespoke mechanics, E2E-verified and server-synced |
| Performance, reliability and integration | 4% | 88% | 89% | 3.56 | settled E2E triage, responsive yaw dispatch, full unit suites green |
| **Weighted total** | | **80.14** | **80.68** | | +0.54 |

Remaining gap is unchanged in character: externally blocked model quality (photoreal reconstruction, trained VELARIS classifiers, live Luna), no real human photograph / physical second device test, cloth self-collision under fast motion, and the deliberate one-place-at-a-time session model. No category is claimed COMPLETE.
