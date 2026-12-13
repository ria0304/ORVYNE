# ORVYNE handoff

**Session:** takeover from previous agent. Read `ORVYNE_GAME_REDESIGN.md` first.
**This session did Pack 1 only** ("A living Lane") and stopped there, per
"one pack at a time, stop after each". Packs 2–10 are untouched.
Rules honoured: local files only, nothing published/sent online, WYA is the
only wardrobe, TryOn fitting-only, VELARIS jewellery-only (no boutique until
an authored priced catalogue exists), reward keys stay
`game:<mission>:<kind>` (never stars), no dashboards/loot boxes/energy
timers/real money, everything works with downstream services down (the
browser test ran against the gateway alone).

## Important discrepancy found at takeover

The brief said "`main.tsx` still renders old `App.tsx`, `App.tsx` imports 11
missing files, `main.tsx` imports missing `styles/global.css`, frontend
cannot build." **That was no longer true when inspected** (evidence:
`src/App.tsx` was a 1-line re-export of `OrvyneGame`, the imported CSS files
existed, `npm run build` passed at 43 modules before any change). The
brief described an earlier snapshot. I still removed the indirection so the
entry point matches the brief literally (see below).

Also observed: **an auto-commit watcher is running in this environment.**
HEAD advances every ~10–30s with the generic message "Complete ORVYNE
feature expansion and implementation", committing whatever is dirty —
including mid-edit partial states. That is why the tree is clean and why
`git log` moved during the session. Do not be surprised; do not fight it.

## What was done this session

### Entry point (was already building; cleaned up)

- `src/main.tsx` now imports `OrvyneGame` directly instead of via `App`.
- `src/App.tsx` shim deleted (only `main.tsx` referenced it — verified by grep).
- `./styles/lane.css` added to the entry imports (Pack 1 styles live there,
  **not** in `game.css`. Follow-up session: `game.css` was split under 500
  lines (drawer block → `drawers.css`, wardrobe/shop/briefing/friends tail
  → `fashion.css`); see "Follow-up" below).

### Pack 1 — a living Lane

Reused tested logic before writing new code: `createEnvironment`
(day/night sky, sun/moon, rain), `createAvatar` (rigged animated figures),
`expressionForHour` (Luna moods), `playChime` (sound), `stepPlayer`,
colliders.

1. **Day/night + weather** — new pure module
   `src/game/world/laneClock.ts`: 240s world day, arrival 08:24,
   deterministic per-day weather (~60% clear / 25% cloudy / 15% rain) and
   wind, `daylightFor`. `WorldCanvas` drives `createEnvironment().update`
   every frame, syncs fog colour, and reports the clock to React (HUD
   shows `☀ 08:33 · clear · Day 1`). Season fixed to spring for now
   (seasons belong to Pack 3 missions).
2. **Neighbourhood** — new `src/game/world/neighbourhood.ts`: 4 lots per
   side flanking the Lane (fronts at |x| = 8.7 with colliders), parapets,
   cornices, doors/steps, window grids, shopfronts/awnings, a Lane café
   (east, z = −12) with sign and awning, trees, Theo's planters, benches.
   ~45% of windows share one emissive material whose intensity
   `WorldCanvas` raises at night. Procedural only — no third-party files.
3. **NPCs with schedules** — new pure `src/game/world/npcSchedule.ts`
   (5 neighbours: Ines, Mara, Theo, Jun, Suki; complete 0–24h schedules,
   places, hour-banded lines) + `src/game/world/laneNpcs.ts` (3D layer:
   each neighbour is a `createAvatar` rig walked at 1.35 m/s to their
   scheduled place, idle/walk animation, `nearest()` for talk range).
   Talking works: HUD prompt `E · Talk to <name>` / E key shows their
   line in Luna's speech area. Friendship levels and outfit memory are
   Pack 3, deliberately not stubbed here.
4. **Luna follower** — offset now rotates with player yaw (stays at the
   right-rear shoulder instead of a fixed compass corner), body shrunk,
   faces travel direction, eye dims to "sleepy" at night via
   `expressionForHour`. (Visually verified in the browser screenshot.)
5. **Sound** — existing `playChime` wired to interact / look-confirm /
   mission-complete, plus a persisted Settings toggle
   (`localStorage ory-sound-on`). Synthesised WebAudio only.
6. **Street lamps** — every second lamp lost its real `PointLight`
   (emissive head remains) to cut the Lane's light count. The static
   sun/hemi in `scene.ts` was removed; `createEnvironment` owns lighting.
7. **Avatar facing bug (drive-by fix, evidence-based)** — the parametric
   face sits at local +Z and player forward is (−sin yaw, −cos yaw), so
   `WorldCanvas` now sets `rotation.y = yaw + Math.PI`. Screenshot
   confirms we see the back of the head walking away. NOT visually
   re-verified for other avatar types.
8. **Assets** — `ar-vr/ASSETS.md` licence list created: everything is
   procedural project code, fonts SIL OFL (pre-existing), proposed CC0
   sources listed as *not yet used* (Pack 2 must check each pack's licence
   file before adding any file).

### Tests added (there were none under `src/game/`)

- `laneClock.test.ts` (9), `npcSchedule.test.ts` (8), `mission.test.ts` (4),
  `laneNpcs.test.ts` (4), `neighbourhood.test.ts` (2) — 27 new tests.
- `tests/e2e/game-slice-lane.spec.ts` — browser smoke: register → title →
  avatar → arrive → play; asserts canvas mounts, HUD clock appears, fps
  readout leaves its placeholder, no page JS errors.

## Follow-up session: limitation fixes (this session)

At the user's request, the remaining Pack 1 browser-test limitations were
fixed without starting Pack 2:

- **Dev-only clock seek:** `WorldCanvas` installs
  `window.__orySeekLane(seconds)` only when `import.meta.env.DEV` (never in
  production builds; deleted on unmount). Seconds are loop elapsed,
  interpreted by the pure `laneClock.clockState`.
- **Night/rain + NPC talk now covered in a real browser:** second test in
  `tests/e2e/game-slice-lane.spec.ts` seeks to 10:00, teleports the player
  (pre-existing `__oryPlayer` hook) beside Mara at the café, asserts the
  `E · Talk to Mara` prompt, presses E, asserts her speech line; then seeks
  the first rainy day's 21:00 and asserts the HUD shows `☾ 21:xx · rain ·
  Day N`. Screenshots inspected:
  `/tmp/opencode/orvyne-lane-night.png` (dark Lane, glowing café
  shopfront, Mara + player + Luna, prompt + speech) and
  `/tmp/opencode/orvyne-lane-npc-talk.png`. Rain particles themselves are
  faint in a still frame; weather state is asserted via HUD + the
  unit-tested environment module.
- **`game.css` split (was 596 lines):** drawer/panel block →
  `src/styles/drawers.css` (110, imported **before** `game.css` so its
  responsive overrides still win — documented in the file header);
  wardrobe/shop/briefing/friends tail (appended by concurrent fashion work
  after the first split) → `src/styles/fashion.css` (142, imported after
  `game.css`). `game.css` is now 491 lines. **Concurrent-work warning:**
  another agent is actively adding Pack 4/5 panels (`FashionPanels`,
  wardrobe/shop drawer wiring, a "First Impression" mission modal) and
  re-grew `game.css` once already; append panel styles to `fashion.css`,
  not `game.css`.
- **`main.tsx` CSS imports:** concurrent edits had dropped the `lane.css`
  import (Pack 1 clock/toggle styles); restored. Current order:
  tokens → drawers → game → fashion → lane.
- At that point still **NOT TESTED**: sound audibility, real-GPU 60 fps,
  mobile touch / reduced motion / gamepad, live downstream services.
  All attacked in the second follow-up below.

## Second follow-up session: the remaining NOT TESTED items

At the user's request, each previously NOT TESTED item was attacked
directly. New spec: `tests/e2e/game-slice-limits.spec.ts` (4 tests).
Honest per-item outcomes (details also in the table below):

- **GPU/fps — renderer VERIFIED real; 60 fps met in one measurement,
  load-dependent.** Live `WEBGL_debug_renderer_info` string:
  `ANGLE (Intel, Mesa Intel(R) Iris(R) Xe Graphics (RPL-U), OpenGL ES 3.2)`
  — a real Intel GPU via Mesa/ANGLE, not SwiftShader. Measured rAF fps
  varied with machine load: 6–15 fps while load average was ~6 (concurrent
  agent + services), then **60 fps measured + 60 fps HUD readout** in the
  final sweep at idle spawn view. So: real-GPU execution VERIFIED; the
  60 fps target was met in that measurement but is **not guaranteed**
  under load or busier scenes — do not quote "60 fps" without the load
  caveat. (Earlier sessions' 49–60 HUD readouts were this same ANGLE/Intel
  path, unknowingly.)
- **Sound — synthesis VERIFIED, audibility NOT TESTED.** The spec spies on
  `AudioContext.createOscillator` from before page load; a real E-key
  mirror interaction scheduled triangle oscillators at exactly
  587.33 + 783.99 Hz (the `interact` chime). That proves notes are
  generated and scheduled in-browser. Whether a human hears them clearly
  needs ears + a real output device — still not tested, permanently.
- **Touch + reduced motion — VERIFIED emulated.** Mobile context
  (390×844, hasTouch): phone bottom bar shows; holding the on-screen
  forward button moves the player (>0.5 m asserted; gamepad run showed
  3.67 m for comparison). `reducedMotion:'reduce'`: `matchMedia` matches
  and the interact prompt's computed `animationDuration` collapses to
  ≤1 ms (`1e-06s` serialized). Real physical-device touch NOT TESTED.
- **Gamepad — wired + VERIFIED synthetic; physical pad NOT TESTED.**
  The game shell previously had *no* gamepad path (`lib/gamepadUi` is
  menu-focus only). `WorldCanvas` now merges keyboard + touch + gamepad
  every frame using the tested `lib/input` helpers
  (`currentGamepadState`, `gamepadFirstPersonIntent`,
  `gamepadButtonPressed`): left stick move (0.25 deadzone), right stick
  look, bottom button = interact (same routing as E), right trigger =
  sprint. Touch-held state moved to a set so the three sources merge
  cleanly. Synthetic-pad browser test: stick up 0.9 s → z 9 → 5.33,
  right stick changes yaw, button 0 opens the mirror drawer. Settings
  controls list now documents gamepad.
- **Downstream services — VERIFIED LIVE through the gateway** (all were
  already running on 9001–9004; gateway :8001):
  `GET /api/wardrobe` → 200 `source:"wya+mall"` (WYA);
  `GET /api/tryon/status` → 200 `ready:true` with its honest
  parametric-fitting note (TryOn);
  `GET /api/jewellery/designs` → 200 trend content (VELARIS — trends,
  still not a priced catalogue);
  `GET /api/batisse/geometry` → 404 "No BATISSE home yet" (BATISSE
  reachable; its `/api/health` is ok but tesseract/OCR unavailable);
  `GET /api/luna/history` → 200 via gateway/WYA Luna. Standalone
  luna-stylist (`luna-stylist-main/server`) starts on demand
  (`uvicorn main:app --port 9010`, `/health` ok) but is **not** in the
  default stack and the gateway has no URL for it — game Luna works via
  the gateway path above. (Started it only to probe; killed after.)
- Test maintenance note: `neighbourhood.test.ts` was updated for
  concurrent work that added tree/planter/bench colliders (18 total;
  test now filters to the 8 lot fronts).

## Pack 2 session: real avatar and art (procedural pass)

**Scope decision, stated plainly:** Pack 2 asks for rigged, animated CC0
characters/buildings. This workspace works on local files only and no CC0
pack was supplied, so **no CC0 asset files were added** — that criterion
is BLOCKED pending the user supplying a pack or approving downloads.
What shipped instead is the maximal procedural equivalent, verified
below: structured buildings (no longer plain boxes), dressed rigged
NPCs of varied forms, clustered-canopy trees, painted signs. The licence
path for a future CC0 adoption is recorded in `ASSETS.md` (check the
pack's licence file, add a row, run characters through the existing
`lib/avatarRig` verification).

Changes (mine):
- `neighbourhood.ts` generic lots: stone plinths flush with the collider
  line, hip roofs (scaled 4-sided cones, slate/tile) or flat parapet
  caps, chimneys, trim-framed window panes, bay windows with panes/cap/
  own collider on ~45% of lots. **Coordination note:** concurrent work
  restructured this file in the same session (walk-in `buildCafe` /
  `buildBoutique` for two lots, bench seats, boutique result) — the
  generic-lot code now guards `!isCafe && !isBoutique`, and their café
  builder (emissive canvas sign "CAFÉ MARA", glass frontage, interior)
  superseded my first café-sign version. Merged state verified by
  typecheck + tests + screenshot, not by assumption.
- Trees: `makeTree` — tapered cylinder trunks, 4-blob clustered
  canopies in three greens, planter bases (replaces box-trunk spheres).
- NPCs dressed + varied forms (`npcSchedule.ts` data →
  `laneNpcs.ts`): Ines human/dress+bag, Mara human/smock, Theo **elf**
  with scarf, Jun human/run kit, Suki **cat** with skirt. All through
  the existing tested `createAvatar` rig (walk/idle/blink animation).
- Fixed a concurrent crash: their `signTexture` in `neighbourhood.ts`
  called `document` unguarded, breaking node unit tests via
  `buildBoutique`; added a 1px-texture fallback for non-DOM envs.
- Typecheck episode: concurrent driving/seat WIP briefly left 7 type
  errors (`layout.cafe/car`, `driving`, `carToggle` prop). I minimally
  completed the wiring mirroring their seat-toggle pattern (interface
  fields scene.ts already returned, `carToggle` prop/ref/effect,
  `driving` flag), then the concurrent agent landed their full
  café/boutique/car/seat implementation. **Driving behaviour itself is
  their work and was NOT verified by me** beyond: typecheck clean,
  build green, car visible parked in the street screenshot.
- `ASSETS.md`: Pack 2 rows (structured buildings, trees, canvas signs,
  dressed rigs) + CC0 adoption path.

Verification for Pack 2 specifically:
- Unit: new tests — NPC rig-form/outfit validity + form variety,
  cone-roof geometry presence (count 1–8), dressed-rig outfit meshes
  > 0 for every walker. Suites pass (see table).
- Browser: new `pack2 street view` test in `game-slice-limits.spec.ts`
  (dev clock-seek to 10:00, teleport mid-Lane facing the café).
  Screenshot `/tmp/opencode/orvyne-pack2-street.png` inspected: tile
  hip roof (left), flat parapet + framed windows (right), CAFÉ MARA
  sign and awning, clustered tree, dressed NPCs, Mara inside the café.
  Bay windows are in code + colliders but not clearly framed in the
  shot — geometry-verified only via construction, **not** visual.
- Full sweep below (714 unit tests, typecheck 0 errors, build green,
  backend slice 5 passed, browser 7/7).

**File-size warning:** `neighbourhood.ts` (565), `WorldCanvas.tsx` (546)
and `scene.ts` (508) are over the ~500 budget due to concurrent
boutique/café/driving growth merged this session. Natural splits when
their owners settle: `buildCafe`/`buildBoutique` → own module; car/seat
logic out of `WorldCanvas`.

**COORDINATION WARNING for the next agent:** a concurrent agent is
actively implementing later packs in the same tree (wardrobe/shop
panels + backend mall work ≈ Pack 4/5, café/boutique ≈ Pack 5/6,
driving/seats ≈ Pack 6, a "First Impression" mission modal ≈ Pack 3
surface). Before starting Pack 3, audit what has actually landed
(`OrvyneGame.tsx`, `FashionPanels.tsx`, backend `mall.py`/`main.py`)
to avoid duplicating or clobbering it. The auto-commit watcher commits
all of it under one generic message; `git log` will not tell you whose
work is whose — file contents and tests will.

## Verification (actually run this session)

| Check | Command | Result |
|---|---|---|
| Frontend unit tests | `npm test` (in `ar-vr/frontend`) | **VERIFIED** — 91 files / 714 tests pass (86 / 685 at takeover; +27 Pack 1, +2 Pack 2) |
| Pack 2 art | street-view e2e + screenshot; unit geometry/outfit tests | **VERIFIED (procedural)** — hip/flat roofs, framed windows, café sign, clustered trees, dressed varied rigs render. Bay windows geometry-only (not framed in shot). **CC0 asset files BLOCKED** — none added under local-only rule; adoption path in `ASSETS.md` |
| TypeScript | `npm run typecheck` | **VERIFIED** — clean |
| Production build | `npm run build` | **VERIFIED** — exits 0 (three.js chunk-size warning only) |
| Backend game slice | `PYTHONPATH=backend python3 -m pytest -q tests/test_game_slice.py` (in `ar-vr`) | **VERIFIED** — 5 passed (includes clothing purchase charge-once + WYA-down no-charge) |
| Browser slice | `npx playwright test tests/e2e/game-slice-lane.spec.ts` (gateway already on :8001) | **VERIFIED (headless)** — 2 tests pass (smoke + NPC-talk/night-seek); screenshots in `/tmp/opencode/orvyne-lane-*.png` inspected |
| Runtime fps / GPU | `game-slice-limits.spec.ts` gpu test: UNMASKED_RENDERER + 5s rAF count | **VERIFIED real-GPU renderer** (`ANGLE (Intel, Mesa Intel Iris Xe, OpenGL ES 3.2)`); fps **PARTIALLY VERIFIED** — 60 measured in final sweep at idle view, 6–15 under load average ~6 earlier same session. 60 fps target met in that measurement, load-dependent, no blanket claim |
| Night / rain visuals | e2e test 2 via dev-only `__orySeekLane` | **VERIFIED (headless)** — HUD asserts `☾ 21:xx · rain · Day N`; night screenshot shows dark Lane + lit shopfront/windows. Rain particles faint in stills (state asserted, pixels not) |
| NPC talk in browser | e2e test 2 (prompt → E key → speech) | **VERIFIED (headless)** — `E · Talk to Mara` prompt appears, pressing E shows Mara's line in the speech bubble. Player placement uses the `__oryPlayer` test hook, not walked locomotion (walking covered by the W-key smoke + unit tests) |
| Sound | oscillator spy in `game-slice-limits.spec.ts` | **VERIFIED (synthesis scheduled)** — real E interaction started triangle oscillators at 587.33/783.99 Hz. **Audibility NOT TESTED** (no ears/output device to judge by) |
| Touch / reduced motion | mobile-context test in `game-slice-limits.spec.ts` | **VERIFIED (emulated)** — bottom bar + touch-hold movement; reduced-motion CSS collapses durations to ≤1 ms. Real-device touch NOT TESTED |
| Gamepad | synthetic-pad test in `game-slice-limits.spec.ts` (wired via tested `lib/input`) | **VERIFIED (synthetic)** — move/look/button-interact all drive the player. Physical gamepad NOT TESTED (none available) |
| Downstream services live | gateway probes with a real registered account + per-service `/health` | **VERIFIED LIVE** — WYA wardrobe 200, TryOn status ready, VELARIS designs 200 (trends), BATISSE reachable (geometry 404 honest: no plan yet; OCR unavailable), gateway Luna history 200. Standalone luna-stylist starts on :9010 on demand but is not in the default stack |

At takeover (before changes): build **VERIFIED then too** (contrary to the
brief — see discrepancy note), unit tests 86 files / 685 passed, backend
slice 5 passed.

## File-size audit

CSS is under budget (`game.css` 491, `drawers.css` 110, `fashion.css` 142,
`lane.css` 29, `tokens.css` 113 — re-check, concurrent work re-grew
`game.css` once already). Game TS mostly under 500, **except** concurrent
growth this session: `neighbourhood.ts` 565, `WorldCanvas.tsx` 546,
`scene.ts` 508 (boutique/café/driving/seat features; split candidates
noted in the Pack 2 section). Also pre-existing: `src/lib/city.ts` 801,
`src/lib/npcs.ts` 1005, `src/lib/avatar.ts` 583.

## What's next (in order)

1. **Pack 2 — done procedurally** (see Pack 2 section above). Remaining
   Pack 2 criterion: real CC0 files — blocked on the user supplying a pack
   or approving downloads; then record licences in `ASSETS.md` and verify
   rigs via `lib/avatarRig`. Known cosmetic issues: street reads dark in
   the morning (buildings shadow it), Luna's eye invisible from behind
   (by design), bay windows not yet screenshot-framed.
2. **Pack 3 — missions:** FIRST audit the concurrent agent's landed work
   (mission modal, boutique/café/driving equivalents of Packs 5–6) to see
   what's already built, then data-driven 10 missions / 4 seasons / 5 characters
   with friendship + outfit memory. Backend `MISSIONS` in
   `backend/app/game.py` still has only `lane-welcome`; extend additively,
   keep reward keys `game:<mission>:<kind>`.
3. **Packs 4–10** as listed in the brief, one at a time, stopping after each.
4. **Debt:** consider splitting `city.ts`/`npcs.ts` per redesign §5.2 before
   reusing more of them; keep `game.css` under 500 (append panel styles to
   `fashion.css`). Done in follow-ups: NPC-talk + night browser coverage
   via the dev-only clock seek; the `game.css` split; real-GPU renderer +
   fps measurement (60 fps idle at spawn on Intel Iris Xe, load-dependent —
   re-measure before quoting); live downstream probes; gamepad wiring.

## How to run

```bash
# backend (from ar-vr/)
PYTHONPATH=backend python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8001
# frontend (from ar-vr/frontend/)
npm run dev            # or: npm run build && npm run preview
npm test               # unit tests (vitest, src/)
npx playwright test tests/e2e/game-slice-lane.spec.ts   # needs backend on :8001
```

Project ends this session **building** (`npm run build` exits 0).

---

## Pack 2 session (master prompt v2) — 2026-12-13 evening

This session executed the master prompt's Pack 2 ("Real Art & Cinematic
Look") procedurally, after a Step 0 audit. Owner decisions: **D1 = A**
(procedural now; real CC0 files later as a separate Pack 2b once supplied),
**D3** = height/build preview-only (no backend change), **D4** = photo scan
deferred. **D2 deviation (owner-approved mid-session):** a known parallel
agent was actively implementing driving in `WorldCanvas.tsx`; the owner
chose "let driving finish" over removing it, so the driving stub removal
was superseded — the parallel driving work (car model, `stepVehicle`, chase
camera, carToggle wiring) is **kept** and builds green. That parallel
session has since stopped ("continue now only u are working"). The watcher
still auto-commits locally every ~10–30s (commits Pack 2 work in pieces);
the Pack 2 agent ran no git commit/push/pull/fetch, no `gh`, nothing under
`.github/`.

### Step 2.0 baseline (before feature work)

Typecheck clean, frontend tests green, `npm run build` exit 0, backend
`tests/test_game_slice.py` 5 passed. The broken build found at audit
(7 errors: half-finished `driving`/`carToggle`/`layout.car` references)
was resolved by the parallel driving implementation landing, verified by
the owner decision above — not by deletion.

### What Pack 2 added

- **F2.1 Art bible:** `report/ar-vr/ART_DIRECTION.md` (one page) + `src/game/art/palette.ts`
  (3D token mirror of `tokens.css`, guarded by `palette.test.ts`).
- **F2.2 Character life:** `lib/avatar.ts` — neck-pivot head look-at (clamped
  ±35°/±20°, smoothed), one-shot wave emote, idle breathing bob; preview-only
  height/build scale from creator sliders (device-local `localStorage`,
  clamped in `characterLife.ts`). Pure helpers + tests in
  `src/game/world/characterLife.ts`. NPCs look at the player within 3 m and
  wave when talked to (`laneNpcs.ts`, player look-at in `WorldCanvas`).
  No external character files (Pack 2b).
- **F2.3 Street depth:** new `src/game/world/props.ts` — café tables,
  planters, bins, bicycle, canvas poster boards, window display, background
  skyline ring with instanced lit windows. `scene.ts` street/lamp block moved
  into it (**scene.ts 508 → 483 lines**).
- **F2.4 Lighting:** exposure now follows daylight (`exposureForDaylight`
  in `quality.ts`, replaces fixed 1.5 — mornings lifted); rain wets the road
  (roughness/colour), raises puddle opacity, tightens fog (smoothed).
  Snow/seasons deferred (Pack 3/7). No HDRI files (procedural; Pack 2b).
- **F2.5 Quality tiers:** `src/game/world/quality.ts` (Low/Medium/High/Auto,
  reduced-motion drops grain) + `rendererPipeline.ts` (EffectComposer
  bloom/grade built on the tested `lib/realism` governor; sustained slow
  frames step pixel-ratio down then effects off; direct-render fallback on
  any composer failure). Settings → Graphics select, persisted
  (`ory-quality-tier`), effective tier reported back into the UI/Luna line.
- **F2.6 Living screens:** `WorldCanvas` now mounts for **every** screen with
  a `mode` prop — title = dusk Lane wide shot with avatar+Luna staged on the
  porch pavement, avatar = slowly rotating close-up inside the home, arrive =
  doorway framing. Title/avatar overlays are translucent (`lane.css`
  overrides). Avatar creator has live type/skin/accent preview, height/build
  sliders, starter-look chips. Loading overlay with rotating style tips
  (`LoadingPanel` in `AuthScreens.tsx`, used by Gate + shell hydration;
  honest indeterminate bar, no fake %). Login/Gate extracted to
  `screens/AuthScreens.tsx`; arrival/briefing cards to `Screens.tsx`;
  `outfitToLook` to `state/mission.ts` — **OrvyneGame.tsx 536 → 495 lines**.
- **Luna voice (owner request this session):** `src/game/luna/lunaVoice.ts` —
  opt-in (default OFF) spoken lines via the browser's own device voices,
  player-selectable voice/pitch/rate/volume in Settings, persisted
  device-locally (`ory-luna-voice-settings`), test button, sanitised text,
  never queued. Text bubble always remains primary. Audibility NOT TESTED
  (headless has no output device; controls verified present in-browser).

### Verification (actually run this session)

| Check | Result |
|---|---|
| Frontend unit tests | **VERIFIED** — 96 files / **742 passed** (was 714; +28 Pack 2: palette 3, characterLife 8, quality 8, lunaVoice 5, props 4) |
| TypeScript / build | **VERIFIED** — typecheck clean, `npm run build` exit 0 (chunk-size warning only) |
| Backend | **VERIFIED** — `tests/test_game_slice.py` + `tests/test_mall_wallet.py`: **26 passed**. Pack 2 changed no backend code. |
| Browser: lane + limits + pack2 specs | **VERIFIED (headless)** — 2 + 5 + 2 tests pass. GPU: `ANGLE (Intel, Mesa Intel Iris Xe)` real GPU; rAF measured **58 fps** (limits spec 5s), HUD readout 59–60. Tier measures: **fpsLow=60, fpsHigh=60** (3s rAF each). Load caveat: machine load was ~10 at session start and fps in the earlier Pack 1 session read 6–15 under load — quote 58–60 only with "idle-ish load, spawn view" attached. |
| Screenshots (inspected) | `/tmp/opencode/orvyne-pack2-{title,avatar,arrive,dawn,noon,dusk,rain-night,high-rain}.png` — dawn/noon/dusk/rain each read intentionally; title = dusk Lane with skyline/lamps/café; avatar = live turning avatar in starter look. Rain particles/puddles are subtle in stills (state asserted via HUD/unit tests). |
| Luna voice | **PARTIAL** — settings logic unit-tested; Settings controls verified present in headless Chrome and toggling throws nothing. Actual audibility NOT TESTED (no ears/output device). |
| Sound / gamepad / touch / reduced motion | **VERIFIED as before** (limits spec re-run green: osc scheduling, synthetic pad, emulated touch, reduced-motion CSS collapse). Physical devices + human audibility still NOT TESTED. |

### File-size debt after Pack 2 (honest)

Under 500: `OrvyneGame.tsx` 495, `scene.ts` 483, all new modules ≤345.
Still over (pre-existing/concurrent growth, not split this session to avoid
churn in the parallel session's files): `WorldCanvas.tsx` **641** (driving +
Pack 2 cameras/pipeline wiring — split candidate: input/camera extraction),
`neighbourhood.ts` 565, `FashionPanels.tsx` 533. Legacy `lib/` untouched.

### OPEN OWNER DECISION — Razorpay/UPI point packs (do not touch until decided)

`ORVYNE_GAME_REDESIGN.md` §11b + `backend/app/mall.py` contain a real-money
Razorpay point-pack flow (₹99/₹299/₹999, signature-verified credits). The
master prompt Rule 6 says **no real-money purchases**, so this conflicts
with the current brief. The Pack 2 session did not touch it. Note: during
this session the parallel session modified `mall.py`/`main.py`/`schemas.py`
and deleted `tests/test_points_packs.py` (uncommitted at last check) — audit
that diff before deciding. Owner to decide: keep (amend Rule 6), disable
behind `checkout_enabled: false` permanently, or remove.

### Next

Pack 3 (missions F3.1–F3.5) per the master prompt — first audit what the
parallel session already landed (driving, boutique/café, mission modal
work) so Pack 3 builds on it instead of duplicating. Pack 2b (real CC0
characters/HDRI/props) awaits owner-supplied files + licence rows in
`ASSETS.md` before anything ships.

---

## Pack 3 session (master prompt v2) — 2026-12-13 late

Executed per owner instruction to run to completion without checkpoint
waits. Parallel session had stopped; its driving/boutique/café/mission-modal
work was audited first and built upon (driving kept per Pack 2 decision).

### Backend (additive; no existing tables altered)

- **F3.1 Mission engine:** new `backend/app/game_missions.py` — 10 missions
  across Spring/Summer/Autumn/Winter in a prerequisite chain, each with
  giver, location, dress code, theme_tags, unlock and (finale only) rank
  gate. Adding mission #11 is a dict entry. `game.py` imports it and keeps
  the uniform reward formula; reward keys remain `game:<mission>:<kind>`
  (never stars) — unit-tested for mission 2 as well as mission 1.
- **F3.3 Scoring:** moved to `backend/app/game_scoring.py`. `score_outfit`
  generalised: theme match against per-mission colour tags (hex classifier:
  warm/cool/neutral/pale/bright/dark), colour-family harmony, occasion fit,
  and originality **against the player's own completed-look history**
  (exact repeat caps originality at 35, ≥80% item overlap caps at 60).
  Rating carries `source: "local-deterministic"` (never claims WYA).
  Body type is never read. First-mission scores unchanged (Warm Lane = 88,
  3 stars; existing slice tests green).
- **Gates:** accept enforces prerequisite completion + Reputation rank
  (409 with a plain-language reason, also surfaced as `locked_reason` in
  the state payload so the UI can explain locks before the click).
- **F3.2 Friendship:** new `npc_friendships` table + `npc_friendship.py`.
  `POST /api/game/npcs/{id}/talk` composes the reply with the existing
  deterministic `npc_dialogue.build_npc_reply` (scheduled line + persona +
  familiarity) and prepends an outfit-memory sentence: repeat look
  recognised by signature ("you wore that here on day N", no bonus),
  favourite-colour item called out (+2), new combination welcomed (+1).
  Level 0–5 from points (thresholds 1/4/10/20/35). State payload carries
  `npcs[]` with level/points/talks/last looks seen. Frontend falls back to
  the scheduled line with an honest toast if the gateway is unreachable.
- **F3.4 Ranks/Style Level:** backend already had thresholds + payload;
  added `level_base_xp` so the sidebar XP bar computes the current level
  segment correctly (was xp/next, wrong above level 1).
- **F3.5 Achievements/Codex:** `game_achievement_unlocks` table +
  `game_achievements.py` — **44 achievements** (Missions 8, Wardrobe 8,
  Places 4, People 10, Moments 14) evaluated server-side on every state
  load from durable records (completed looks + submitted weather/time
  context, captures, saved outfits, wallet, friendships, rank),
  idempotent inserts. No timers, no guilt mechanics.
- Complete endpoint now stores compact look items + presentation context
  (weather/hour/day/location) inside the score JSON — that is what makes
  rain-ready/night-owl/golden-hour/originality achievements honest.

### Frontend

- `state/mission.ts`: generalised `objectiveFor` (locked/completed/next
  chapter), `MISSION_LOCATIONS`, `locationIdNear`, `activeMissionFor`,
  `breakdownHints` (score → "+ colour harmony" / "− occasion mismatch — tip").
- `OrvyneGame`: active mission is server-driven (no more hardcoded
  `lane-welcome`); distance/objective follow the active mission's location;
  submit sends real location + weather/time context; talk goes through the
  gateway endpoint with scheduled-line fallback; café/boutique interacts
  open the challenge drawer when the accepted mission is staged there.
- **Rating reveal (F3.3):** Challenge drawer now shows animated popping
  stars (staggered, gold, reduced-motion-safe), 0–100 total, per-axis
  breakdown tiles with learning hints, rewards, and the judge/source line;
  the world camera pushes in (`reveal` mode in WorldCanvas) while stars land.
- **Missions drawer:** all 10 chapters grouped by season with locked
  reasons, accept/present actions. **Memories drawer = Codex** (44
  achievements by category, collected count + dates). **Friends drawer**
  gains a Friendships list (level pips, conversations, last look seen).
- Handlers extracted to `state/useLookFlow.ts` (OrvyneGame 533 → 425 lines).

### Verification (actually run)

| Check | Result |
|---|---|
| Backend | **VERIFIED** — `test_game_pack3.py` (6 new: data/chain, prereq+reward keys, rank gate isolated via DB-seeded chain, scoring originality/theme, NPC memory replies differ + repeat, achievements idempotent) + slice + mall wallet = **32 passed** |
| Frontend unit | **VERIFIED** — **747 passed / 96 files** (mission helpers +5) |
| Typecheck / build | **VERIFIED** — clean, build exit 0 |
| Browser (lane+limits+pack2+pack3) | **VERIFIED (headless)** — **10 passed**. Pack 3 spec: full loop mirror→submit→3-star reveal with breakdown→Café Colours accept→Mara talk (favourite-colour line fired live: "the Camel knit in rich jewel colour…")→Codex "7 of 44 collected" after one mission + one talk. Screenshots `/tmp/opencode/orvyne-pack3-{reveal,codex}.png` inspected |
| fps | **PARTIAL / load-dependent** — this run: GPU spec measured 10 fps rAF / HUD 8 under 2-worker parallel load; Pack 2 tier measures Low=31 / High=25 in the same run. Earlier idle-ish runs this session: 58–60 fps (Intel Iris Xe, real GPU). Never quote a single number without load |

Outfit-memory difference proof (backend test): same NPC, same day —
Warm look → reply A; jewel look → different reply (kind favourite/new);
Warm look again → kind `repeat`, "again" in reply, 0 bonus, seen_looks
stays at 2 entries.

### Debt / notes for Pack 4

- `WorldCanvas.tsx` 646 lines (driving + cinematic modes) — split candidate
  (camera/input extraction) before Pack 4 camera work grows it further.
  `neighbourhood.ts` 565, `FashionPanels.tsx` 533 unchanged this pack.
- Frontend `harmony.ts` is room-harmony only; outfit colour harmony lives
  in backend `game_scoring` (documented there). WYA outfit-score remains
  the upgrade path (`source` field labels whichever judge actually ran).
- Friendship points have no daily cap by design (no timers/guilt); repeat
  talks still earn +1 base familiarity via `build_npc_reply` — farming 35
  talks to max a level is possible but harmless (cosmetic only).
- No new asset files in Pack 3 → `ASSETS.md` unchanged this pack.
- Razorpay/UPI open owner decision from the Pack 2 section still stands.

---

## Pack 4 session (master prompt v2) — 2026-12-13 late, autonomous overnight

Plan (5 lines): pure cameraRig.ts (smoothing/speed-FOV/FP/photo math +
tests) → WorldCanvas wiring (lerped follow, V first-person with bob, P photo
free-cam with wall clamp + lens FOV, cinematic cut-ins already from Pack 2/3
reveal) → avatar emotes twirl/pose/dance + wind hair/cloth + footstep dust →
generative WebAudio engine (calm/upbeat/dreamy moods, rain+café ambience,
surface footsteps, per-bus Settings sliders, positional talk chime) →
reward juice (count-up wallet, coin arc, edge glow, gamepad rumble) → browser
spec. Risks: Hud pointer-events, photo-in-wall framing, concurrent writer
HMR flakiness (see below). Verified per step below.

### Landed

- **F4.1 Camera:** `world/cameraRig.ts` pure helpers; follow pose extracted
  from WorldCanvas (wall-segment clamp preserved), exponential smoothing on
  position+look, speed FOV (58 walk → 65 sprint → 71 driving), first-person
  (V, eye-height + stride bob, avatar hidden), photo mode (P/button: drag
  orbit, WASD/Space/C pan, wheel zoom, lens FOV slider in HUD, wall-clamped,
  movement/interact gated while framing). Cinematic cut-ins: title/avatar/
  arrive/reveal modes from Packs 2–3 retained.
- **F4.2 Animation:** avatar emotes `twirl` (0.9s spin), `pose` (1.8s held
  attitude + head tilt), `dance` (4s bounce/sway), plus existing wave/sit;
  radial emote wheel in Hud (✦ button, Wave/Twirl/Pose/Dance/Sit);
  wind response (hair sway + cloth flutter via existing cloth solver);
  footstep dust Points pool tinted by surface (`world/footsteps.ts`:
  wood/asphalt/pavement) with per-footfall callback into the audio engine.
- **F4.3 Audio:** new `lib/audioEngine.ts` — generative pad music with mood
  scheduler (calm Lane / upbeat shop drawer / dreamy night / event chords),
  bass + pluck melody, filtered-noise ambience (air bed, rain layer by
  weather, café chatter blips), surface footsteps, SFX bus chimes with
  stereo pan (NPC talk replies are positional via `spatialPan/Gain` from
  lib/audio). Settings → Sound gains Music/Ambience/SFX toggles+sliders,
  persisted `ory-audio-buses` (migrates Pack 1 `ory-sound-on`). Unlocks on
  first gesture. `playChime` call sites now route through the engine.
- **F4.4 UI motion:** drawer slide-in already existed; wallet coins count
  up/down toward the server total (reduced-motion: snap), XP bar segment
  math fixed in Pack 3, mission reward fires a coin arc into the wallet
  chip + screen-edge gold glow; discovery glow also fires when the Codex
  count grows. Stars already pop (Pack 3).
- **F4.5 Haptics:** `lib/haptics.ts` dual-rumble (tap/reward/levelup patterns,
  silent no-op without actuator) fired on fresh mission rewards and Codex
  discoveries; unit tests with stubbed gamepads.

### Verification (actually run)

| Check | Result |
|---|---|
| Frontend unit | **VERIFIED** — **775 passed / 100 files** (+cameraRig 8, haptics 3, audioEngine 6, avatar emotes 4, footsteps via rig tests) |
| Typecheck / build | **VERIFIED** — clean / exit 0 |
| Backend | **VERIFIED** — pack3+slice+mall wallet **32 passed** (no backend changes this pack) |
| Browser (lane+limits+pack2+pack3+pack4) | **VERIFIED (headless)** — **11 passed** after fixes below. Pack 4 spec: input latency **18 ms** keydown→motion (logged), emote wheel twirl screenshot inspected, photo bar + lens + wall-clamped framing screenshot inspected, FP hint toggle, audio buses persisted with oscillators scheduled (11 oscillators after unlock; audibility NOT TESTED) |
| fps | **PARTIAL / load-dependent** — Pack 4 run idle-ish: HUD 50–56 fps in screenshots; limits GPU spec this sweep measured 10 fps rAF under 2-worker parallel load. Real GPU: Intel Iris Xe (ANGLE). Quote with load only |

### Bugs found by the Pack 4 spec (fixed, not papered over)

1. Emote/photo buttons sat under `.ory-hud { pointer-events: none }` —
   clicks fell through to the canvas (real users affected too). Fixed with
   `pointer-events: auto` on the new controls.
2. Photo camera started inside a partition wall → wall-clamped via
   `segmentHitT`, verified by re-screenshot.
3. Existing limits touch test: the parallel session's morning-forecast card
   overlaps the briefing "Explore first" button on mobile widths. Test
   helper now dismisses the forecast card first (assertions unchanged);
   a UX overlap worth a look by that feature's owner.

### Concurrent-writer note (important for Pack 5)

A second writer was active 23:24–23:28 landing `style_features`
(`backend/app/style_features.py` + `frontend/src/lib/styleFeatures.ts`,
Passport/Colour Season/Forecast/Thrift Market/Magazine/Dance Floor/
Costume Challenges/Photo-to-Style Match), main.py integration, a
Style Passport sidebar entry and the morning forecast card in
OrvyneGame. Pack 4 did not touch those files except the test-helper
dismissal above. **Pack 5 must audit that landed work first** (it overlaps
F5.4 weather dressing, F5.6 style evolution, F10.9 photo mode ideas) and
extend rather than duplicate. Its backend test file
(`tests/test_style_features.py`) was not run by this session.

### Debt

- `WorldCanvas.tsx` ~820 lines after Pack 4 (driving + cinematic + photo +
  dust). Split candidate for Pack 11: extract input handling and dust.
- Docs canonical location is now `report/ar-vr/` (all non-README .md moved
  there at owner's instruction; READMEs updated same night). Code comments
  still say `ar-vr/HANDOFF.md` in places — cosmetic staleness.
