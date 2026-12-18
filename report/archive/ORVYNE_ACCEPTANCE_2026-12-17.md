# ORVYNE Acceptance Report — Phases 2–7

**Date**: 2026-12-17 (overnight pass)
**Tree**: `da48ebc` plus this pass's local fixes (listed at the end)
**Environment**: local workspace, Python 3.14.4, Node 22, Chromium via Playwright (software WebGL, no audio device, no gamepad, no WebXR, no physical devices, no Redis broker)

This report re-ran the suites and the phase-relevant Playwright journeys on a clean tree and classifies each bucket as requested: verified, implemented-but-not-verified-end-to-end, partial, blocked by external dependencies, or optional enhancement.

## Clean runs in this pass

| Suite | Result |
|---|---|
| Gateway backend `pytest` | **825 passed, 9 skipped, 0 failed** (153.9 s) |
| Frontend `vitest` | **1059 passed in 136 files** |
| Frontend `tsc --noEmit` + production build | **passed** |
| BATISSE backend `pytest` | **49 passed, 1 skipped** |
| BATISSE frontend `vitest` | **8 passed in 3 files** |
| Targeted Playwright (serial, isolated gateway :8011, own Vite port) | see below |

Targeted Playwright, run serially on the isolated harness:

- `game-destinations`, `game-venue-presence`, `multiplayer` (5 tests): **7/7 passed** (1.1 min). Both specs that were red in the 16 Dec snapshot are green on a clean tree.
- `creator-lifecycle`, `multiplayer-reconnect`: **passed**.
- `vehicle.spec.ts`: **2/2 passed** after the fix below.
- `lane-doorway-transition.spec.ts`: **2/2 passed** after the fix below.
- `complete-player-journey.spec.ts`: **passed** (34.8 s) after the fix below.
- Batch A (home/looks, 9 specs): 23 passed; the only failure was `sandbox-building`, which targets the removed legacy `/batisse` page.
- Batch B (NPC/social/continuity, 15 specs): 38 passed, 5 failed. Petra was fixed; the other 4 were legacy-shell specs (retired below).
- Batch C (creator/progression/polish, 34 specs): 44 passed, 15 failed, 7 skipped, 51 did not run. Classification below.

## Fixes made in this pass

1. **`traffic.ts`**: ambient traffic cars were also named `player-car`, so the E2E debug hook `getObjectByName('player-car')` returned a traffic car instead of the cruiser. They are now `traffic-car:<index>`. This made `vehicle.spec.ts`'s reload/restore step deterministic (2/2 green; the project's own notes already recorded it as flaky under load).
2. **`complete-player-journey.spec.ts`**:
   - the drive-distance assertion used a fixed 1100 ms window (0.75 m < 0.8 m at low fps); it now polls until the car has moved 0.8 m, capped at 8 s;
   - the Mara conversation now stands beside her current rig position, 2.3 m from her on the side away from the parked cruiser. This exposed a design quirk: **when an NPC and the cruiser are both in range, the car prompt outranks NPC talk**, so a fixed spot is inherently racy. The journey is now green end-to-end (home, mirror, shop, fitting, jewellery, Luna, mission, Mara, drive/park, destination).
3. **`lane-doorway-transition.spec.ts`**: the clock seek used `10 * 3600 - START_ELAPSED_SECONDS`; `__orySeekLane` sets absolute elapsed seconds on a 10 s-per-hour clock, so that value wrapped exactly 150 game-days back to 08:24 and Petra walked home, not to the boutique. Now `10 * 10 - START_ELAPSED_SECONDS` (hour 10, matching `game-slice-lane`). 2/2 green.
4. **`playwright.config.ts`**: retired from default runs (kept on disk) the specs that drive the removed legacy `/batisse` viewer shell: `sandbox-building`, `npc-navigation`, `world-objects`, `shared-activity-ui`, `world-exploration`, `interaction-systems`, `vr-button`, `world-controls`, `world-gallery`, `same-body` (the last also failed on the baseline for a missing `data-avatar-body`). Each is documented in the config; they need a rework against the game shell before they can count as coverage.

## Phase-by-phase classification

### Phase 2 — BATISSE / home
- **Verified**: home generation, furniture placement/persistence, room editing, save/load, home visits in the shell (`home-visit`, `avatar-home-journey`, Home Build step of the full journey), BATISSE backend 49 tests, BATISSE frontend 8 tests.
- **Implemented but not verified end-to-end**: the retired `sandbox-building` 2D floor-plan editing flow (legacy page gone).
- **Optional enhancements**: richer 2D plan editing, snapping, undo/redo, lighting/material controls, furniture collision.

### Phase 3 — Living world / NPCs
- **Verified**: Lane NPC schedules, venue inhabitants, Luna following through doorways (`lane-doorway-transition`), NPC talk (`complete-player-journey`), destination streaming (`game-destinations`), venue presence (`game-venue-presence`).
- **Partially verified**: crowd behaviour and NPC-to-NPC reactions are covered by unit tests and pack specs that are partly red (see Phase 7 list).
- **Fixed**: the Petra doorway test was a wrong clock seek, not a nav bug.
- **Optional enhancements**: more routines, events, varied activities.

### Phase 4 / 4.5 — Social world, multiplayer, continuity
- **Verified**: friends/home visit/roles/revocation (`multiplayer` 5/5), reconnect (`multiplayer-reconnect`), venue presence, street↔venue continuity with exact return position (`game-destinations`), cross-worker presence via the database store.
- **Blocked by external dependencies**: real multi-device testing, Redis-broker-backed distributed presence (no broker here; DB store is the verified transport).
- **Optional enhancements**: interpolation polish, concurrent-edit conflict UI.

### Phase 5 — Looks / appearance
- **Verified**: saved looks, wear-look persistence, shared appearance state (`looks-sync`, `book-saved-look`, `avatar-outfit`, `wardrobe-hangers`, `mall-wallet`, `velaris-boutique` all green in Batch A; 1059 unit tests).
- **Implemented but not verified end-to-end**: multiplayer appearance sync under live sessions, complex accessory combinations.
- **Optional enhancements**: previews, visual consistency.

### Phase 6 — Creator ecosystem / progression
- **Verified**: creator lifecycle (`creator-lifecycle` passed), creation collections and discovery unit/API tests, marketplace ownership mirrored in the unified inventory (backend suite), economy/progression backend tests.
- **Implemented but not verified end-to-end**: `crafting` E2E is red at the "Ready to collect" step (job may outlast the spec's 20 s expect; cause not isolated); `gamification` E2E is stale (expects the removed KeyO World overview dialog).
- **Optional enhancements**: creator profiles, moderation workflows, richer stories.

### Phase 7 — Polish / performance / reliability
- **Verified**: full unit suites green, typecheck and build green, performance-budget specs green in Batch C, controller/input unit coverage.
- **Implemented but not verified end-to-end** (Batch C red specs, individually re-run and consistently failing):
  - `game-bonus` — intro-card copy changed ("Style is how you move" no longer exists); spec needs updating.
  - `game-pack3`, `game-pack5`, `game-pack7` — mirror-drawer interactions; `game-pack5` asserts the stale `.ory-mirror-wheel-meta` "colour harmony" surface; the others need owner triage.
  - `world-24-destinations` — after the full 24-destination tour the spec expected a null place but got `cultural-festivals`; needs owner triage (could be a real destination-state bug).
  - `crafting` — see Phase 6.
- **Blocked by the environment**: `game-pack4` latency (1901 ms vs a 600 ms budget under software WebGL), sound-oscillator and gamepad checks in `game-slice-limits`, VR checks (retired legacy spec; no WebXR), physical-device and real-GPU benchmarks, Redis broker checks, long-session memory checks.
- **Optional enhancements**: the car-vs-NPC interaction priority quirk noted above; further file splitting; accessibility/audio polish.

## Phase verdicts

| Phase | Verdict |
|---|---|
| 2 BATISSE | Largely done; editing UX and legacy 2D flow remain |
| 3 Living world | Largely done; Petra doorway now verified |
| 4 Social | Largely done; real-device and Redis verification blocked externally |
| 4.5 Continuity | Done for the tested journeys |
| 5 Looks | Done for the verified flows |
| 6 Creator | Largely done; crafting E2E and collaboration need triage |
| 7 Polish | Not signed off; remaining red specs listed above |

No Phase 8 was created, and no new feature work was started: the acceptance is not fully signed off yet, per the agreed condition. The next milestone is closing the Phase 7 red specs (`crafting`, `game-pack3/5/7`, `world-24-destinations`, stale copy in `game-bonus`, stale `gamification`) and the rework of the retired legacy-shell specs.

## New feature after the acceptance pass: undo/redo in Home Build

Implemented `undo`/`redo` for the home-build draft (`BuildPanel.tsx`):

- **`src/lib/buildHistory.ts`** (new, pure): bounded `past`/`future` stacks (`BUILD_HISTORY_LIMIT = 50`), `recordStep` (clears redo on a new edit), `undoStep`, `redoStep`. Covered by **5 new unit tests** in `buildHistory.test.ts`.
- **BuildPanel wiring**: every discrete draft edit (place, move-commit, rotate, scale, delete, room add/resize/move/delete, paint, floor, lighting, room function, plan upload, starter-plan restore, mood-board accept) is one undoable step; a whole furniture drag is a single step; redo is cleared by a new edit; history resets when the saved build replaces the draft. Toolbar `Undo`/`Redo` buttons (disabled at the ends and in read-only visits) plus `Ctrl/Cmd+Z`, `Shift+Ctrl/Cmd+Z` and `Ctrl+Y` shortcuts that ignore text fields.
- **Verified**: `tsc --noEmit` and production build pass; frontend suite **1064 passed in 137 files** (+5); the complete-player-journey E2E now also places a piece, undoes it, redoes it and saves, and passes (36.7 s).

## Second new feature: edit recovery for Home Build

- **`src/game/ui/buildDraft.ts`** (new): the draft shape moved here with `toDraft`, a structural `isDraft` guard, and localStorage persistence (`ory-build-draft-v1`, versioned, 24 h TTL, quota/private-mode safe). Covered by **6 unit tests** (`buildDraft.test.ts`): round-trip, TTL expiry, malformed JSON, wrong version, wrong shape, clear/no-storage.
- **BuildPanel wiring**: an unsaved draft is mirrored on every edit and restored when the drawer reopens (with a "Discard them" action); storage is cleared on save or when the draft matches the last saved build. The saved-build ref is used as the baseline because live previews also flow through the `build` prop.
- **Verified**: `tsc` + production build pass; frontend suite **1071 passed in 138 files**; the complete-player-journey E2E now closes and reopens the drawer and asserts the restored-edits banner before saving (39.4 s, green).

### Doorway editing note
`POST /api/batisse/rooms/connect` exists, but it edits BATISSE's plan geometry (openings), not the gateway `HomeBuildStateData` that generates the ORVYNE home the player walks through. Exposing it in the Home Build drawer would not change the player's house, so it was not wired up; a player-visible doorway feature would need openings added to the gateway home model first.

## Final pass verdict (later 17 Dec 2026 session)

**Overall: PARTIAL** — every locally runnable suite and targeted journey is green; only hardware/external-service checks remain blocked.

| Area | Status |
|---|---|
| Locally runnable acceptance (unit, build, targeted E2E) | COMPLETE |
| Legacy-shell E2E rewrite | PARTIAL — retired specs documented with current-coverage mapping; not rewritten |
| WebXR/VR, gamepad, audio, real-GPU performance | BLOCKED |
| Redis-backed presence, multi-device multiplayer, long-session memory | BLOCKED |

### File changes in this pass

Product code:
- `ar-vr/frontend/src/game/OrvyneGame.tsx` — crafting starts from the live player position, not the throttled ref.
- `ar-vr/frontend/src/game/world/WorldCanvas.tsx` — explicit interactions (mirror/venue/station) outrank echo inspection; `lunaAutonomyPort` accepts `null`.
- `ar-vr/frontend/src/game/world/systems/InteractionSystem.ts` — NPC talk outranks car/seat prompts unless driving/seated; pure `prioritizeNpcOverProps` helper.
- `ar-vr/frontend/src/game/world/systems/WorldStreaming.ts` — E-door glides now record the continuity transition and snap followers at completion.
- `ar-vr/frontend/src/game/ui/BuildPanel.tsx` — recovery drafts scoped per account/home; visited or read-only homes never load or write them.
- `ar-vr/frontend/src/game/ui/buildDraft.ts` — scoped storage keys (`ory-build-draft-v1:<account>:<home>`); legacy global drafts are ignored.

Tests:
- `ar-vr/frontend/src/game/world/systems/systems.test.ts` — interaction-priority unit/regression coverage.
- `ar-vr/frontend/src/game/ui/buildDraft.test.ts` — 8 tests including account/home isolation and legacy-key rejection.
- `ar-vr/frontend/tests/e2e/world-24-destinations.spec.ts` — real exit-door flow, last venue return spot, correct null transition poll.
- `ar-vr/frontend/tests/e2e/gamification.spec.ts` — rewritten for the current shell (Style Daybook Passport, Home Build room functions/harmony, housewarming XP, reload persistence).
- `ar-vr/frontend/tests/e2e/game-bonus.spec.ts` — current intro-card copy and button sequence.
- `ar-vr/frontend/tests/e2e/game-pack7.spec.ts` — runway Walk loop hardened against a run ending mid-loop.
- `ar-vr/frontend/tests/e2e/complete-player-journey.spec.ts` — car-prompt step circles the cruiser because NPC talk now outranks the car by design.
- `report/ORVYNE_ACCEPTANCE_2026-12-17.md` — this final section.

### Bugs fixed

1. Crafting sent the stale throttled player position, so the gateway rejected starts with `409 Move closer to the resource or station first`.
2. Echo inspection stole E from an explicit mirror/venue/station interaction at the same spot.
3. HUD and E disagreed when an NPC and the car/chair were both in range; NPC talk now wins unless the player is driving or seated.
4. Guided door entry/exit did not record a continuity transition and could report followers lost; the transition is now recorded after snapping followers.
5. Home Build recovery drafts were global across accounts and could appear inside another player's visited home.
6. `WorldCanvas` declared `lunaAutonomyPort` as non-null while defaulting it to `null`, breaking the production typecheck.
7. `world-24-destinations` teleported to a point still inside the room, expected the first venue's return spot after leaving the last, and used `?? undefined` in its null poll.

### Exact test results

| Suite | Result |
|---|---|
| Frontend `vitest run src` | **1107 passed** in 141 files |
| Frontend `tsc --noEmit && vite build` | **passed** |
| Gateway `PYTHONPATH=backend python -m pytest -q tests` | **836 passed, 9 skipped** in 112.33 s |
| BATISSE backend `pytest` | **49 passed, 1 skipped** in 1.93 s |
| BATISSE frontend `vitest run` | **9 passed** in 3 files |

Targeted Playwright on isolated gateway/Vite ports (serial): **15 passed**:
- `game-bonus` — 1 passed.
- `gamification` — 1 passed (58.9 s).
- `world-24-destinations` — 1 passed (1.3 min).
- `game-pack3`, `game-pack5` (3), `game-pack7` — 5 passed (2.7 min).
- `lane-doorway-transition` — 2 passed (1.2 min).
- `complete-player-journey`, `crafting` (2), `game-destinations`, `home-visit` — 5 passed (3.2 min).

### Failures and caveats

- No failure remains on the final clean tree.
- Transient failures were observed while another session was editing the same working tree (Vite transform/import errors, a duplicate declaration, and a missing runtime provider). Each affected spec was rerun after the tree settled and passed.
- Bare `pytest` from `ar-vr/` hits a duplicate `test_world_vehicle_shared.py` basename under `frontend/tests/`; running the documented suite as `pytest tests` avoids it (836 passed, 9 skipped).

### Environment-blocked / unverified

**BLOCKED** by this environment: immersive WebXR/VR headset checks, physical gamepad and audio-device checks, real-GPU performance budgets (software WebGL), Redis-broker presence, real multi-device multiplayer, and long-session memory profiling.

**PARTIAL**: the retired legacy `/batisse` viewer specs (`doors`, `sandbox-building`, `npc-navigation`, `world-objects`, `shared-activity-ui`, `world-exploration`, `interaction-systems`, `vr-button`, `world-controls`, `world-gallery`, `same-body`) remain unrewritten. They are excluded in `playwright.config.ts` with rationale; their current-shell equivalents are covered by `world-24-destinations`, `game-destinations`, `home-visit`, `lane-doorway-transition`, `complete-player-journey`, `shared-activity`, `collision`, `game-slice-limits`, `avatar-outfit` and the pack specs. `vr-button` cannot be rewritten here because the environment has no WebXR device.

