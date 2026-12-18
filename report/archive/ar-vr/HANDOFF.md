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

## Pack 4 session (master prompt v2) — 2026-12-13 late, autonomous extended-session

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

---

## Pack 5 session (master prompt v2) — 2026-12-14 00:00, autonomous extended-session

Plan (missed logging at start, recorded here): audit concurrent
`style_features` landing first, fill only gaps (backend score-preview +
scan-add, 3D wardrobe rail, Smart Mirror, jewellery workshop, evolution
timeline), verify with specs, snapshot, then Pack 6.

### Audit finding: concurrent writer already landed much of Pack 5/7/10

`backend/app/style_features.py` (1,721 lines, router mounted in main.py)
+ `frontend/src/lib/styleFeatures.ts` + `game/ui/StylePanels.tsx` (901 lines,
"Style Daybook" tabs: Passport, Colour Season, Forecast, Thrift Market,
Magazine, Dance Floor, Costume, Photo Match) + `game/net/styleApi.ts` +
morning forecast card in OrvyneGame. Their backend tests
(`tests/test_style_features.py`, 13) pass. This already covers much of
F5.4 (forecast + rate-my-look), F5.5 (Thrift Market + upcycle + Green
Score), F5.6-adjacent (Passport top looks + Magazine cover), plus pieces
of Pack 7/10 (dance mini-game, costume challenges, photo-to-style match,
bonus#4 Style Passport). Pack 5 below extends that surface; it does not
duplicate it. Their code was not restructured (files over budget:
StylePanels 901, style_features.py 1,721 — split debt for Pack 11).

### Added this session

- **Backend:** `POST /api/game/score-preview` (Smart Mirror judge, grants
  nothing — wallet/XP/missions asserted unchanged in tests) and
  `POST /api/game/wardrobe/scan-add` (photo → WYA fabric scan → WYA
  garment add via `wya_service.add_wardrobe_item`; honest 503 adds-nothing
  when WYA is down; photo itself never stored by gateway).
- **F5.1 Wardrobe:** 3D rail with hangers + folded shelf in the bedroom
  (`props.buildWardrobeRail`, interact → wardrobe drawer); WardrobePanel
  gained Colour/Name sorting and Add-from-photo (scan-add, then reload).
  WardrobePanel already had honest errors + starter capsule fallback.
- **F5.2 Smart Mirror:** new `ui/SmartMirror.tsx` — starter picker plus
  hue harmony wheel (`smartMirrorMath.ts`, backend-matching family tiers),
  "Check this look" via score-preview with breakdown hints and a Luna
  comment naming the weakest axis. Replaces the old Mirror body.
- **F5.3 Fitting/buy loop:** already landed earlier (TryOnPanel previews
  never save; ShopPanel buy → WYA, backend charge-once + WYA-down-no-charge
  tests in test_game_slice). No changes needed; verified by suite.
- **F5.4 Weather dressing:** inherited Forecast tab + morning card +
  `POST /api/style/forecast/rate` (once-per-day bonus). Verified opening
  in browser; their tests cover the endpoint.
- **F5.5 Green Score/upcycle:** inherited Thrift Market + upcycle
  endpoints/panel. Verified present; their tests cover buy/upcycle.
- **F5.6 Style Evolution:** timeline added to the Codex (Memories drawer):
  completed missions in order with season, stars, score and colour
  swatches from the stored look items. Passport/Magazine inherited.
- **F5.7 Jewellery workshop:** new `ui/JewelleryPanel.tsx` replacing the
  boutique placeholder — type/metal/gem/shape/carat sliders, parametric
  VELARIS mesh (`/api/velaris/mesh`) in a rotating 3D viewer, Try-on-avatar
  via the existing preview flow, VELARIS trends list. Display only: no
  prices, no buy (no authored priced catalogue exists).

### Verification (actually run)

| Check | Result |
|---|---|
| Frontend unit | **VERIFIED** — **778 passed / 101 files** |
| Typecheck / build | **VERIFIED** — clean / exit 0 |
| Backend | **VERIFIED** — pack5 (3) + pack3 (6) + slice (5) + mall wallet (21) + style_features (13) = **48 passed** |
| Browser (all game specs) | **VERIFIED (headless)** — **14 passed** (lane 2, limits 5, pack2 2, pack3 1, pack4 1, pack5 3). Pack 5 screenshots inspected: wardrobe rail with hanging garments, Smart Mirror wheel + 88/100 check + Luna comment, gold ring with gem in the jewellery viewer, inherited Forecast tab |
| Service-down honesty | **VERIFIED** — route-aborted wardrobe shows the honest error and the starter capsule remains wearable; backend scan-add 503 adds nothing (unit test with fake WYA) |

### Debt / notes for Pack 6

- `game.py` 516 lines (score-preview + scan-add pushed it over; split via
  a preview/wardrobe sub-router in Pack 11 tidy pass).
- StylePanels/style_features over-budget files are the concurrent writer's;
  do not split blindly while they may still be editing.
- No new third-party assets → `report/ar-vr/ASSETS.md` unchanged.
- Razorpay/UPI open owner decision still stands (untouched).

---

## Pack 6 session (master prompt v2) — 2026-12-14 00:12, autonomous extended-session

Plan (5 lines): backend `home_build.py` router (plan validation, harmony,
mood-board proposal, housewarming with per-day XP dedupe) + HomeBuildState
table → scene zone paint materials/floor/lights exposed in layout →
WorldCanvas placed-furniture rebuild + grow-in + paint/light application +
studio photo light → BuildPanel (SVG plan editor, paint/floor/lighting,
room functions, BATISSE plan upload, local mood-board, housewarming) →
timeline already shipped in Pack 5. Risks: plan→world mapping, drawer
usability at 1280px, concurrent-writer edits to Drawers. Verified below.

### Landed

- **Backend** (`home_build.py`, mounted at `/api/game/home` via game.py):
  `GET/PUT /build` (rooms, furniture, wallColors, floorStyle, lighting,
  roomFunctions, palette + computed harmony), `POST /plan` (validated
  rectangles: bounds, overlap, slug ids), `POST /moodboard` (deterministic
  proposal), `POST /housewarming` (guest reactions by harmony band,
  friendship +points for all five, XP 15 deduped `game:housewarming:day<N>`).
- **F6.1 Plan→home:** upload a plan image/PDF to BATISSE from the build
  drawer; rooms are extracted defensively (any `rooms` list at depth ≤4,
  bbox-normalised to the 10×8 plan). Honest error + starter-plan fallback
  when BATISSE is down or returns nothing usable. Applied plans render in
  the house via the plan→world mapping in `props.planToWorld`.
- **F6.2 Build mode:** full-height wide drawer over the live world; SVG plan
  editor (click to place, click piece to rotate/remove), furniture appears
  in 3D in the house with a grow-in construction animation and colliders;
  Esc/drawer close returns at the same position (world never unmounts).
- **F6.3 Room functions:** per-room function assignment persisted; a
  `studio` room turns on the photo-mode fill light (visible in photo mode).
- **F6.4 Harmony:** deterministic interior score (colour-family cohesion +
  painted completeness + furnishing) with Luna suggestions in the panel.
- **F6.5 Mood-board:** up to 3 local images → dominant colours extracted
  in-browser (`buildMath.dominantColoursFromPixels`, never uploaded) →
  gateway proposal (palette + per-room layout) → Accept applies paint +
  suggested furniture to the draft.
- **F6.6 Housewarming:** invite button → five guest reaction lines scaled
  by harmony, friendship gains for all five neighbours, once-per-day XP.

### Verification (actually run)

| Check | Result |
|---|---|
| Backend | **VERIFIED** — pack6 (6 new: default state, plan validation, persistence+filtering, harmony determinism, moodboard, housewarming idempotency+friendship) + pack5 + pack3 = **15 passed** in the targeted run; slice/mall/style suites green at Pack 5 sweep |
| Frontend unit | **VERIFIED** — **783 passed / 102 files** (buildMath 3 new) |
| Typecheck / build | **VERIFIED** — clean / exit 0 |
| Browser | **VERIFIED (headless)** — pack6 spec passes: place sofa on plan → save → sofa + mood-board lamp/rug visible in the living room screenshot; mood-board accept from two local BMPs; housewarming guest lines. Full browser sweep at Pack 5 state was 14/14; pack6 spec adds 1 (15 game specs total, all green at their last runs) |

### Debt / notes for Pack 7

- `WorldCanvas.tsx` ~936 lines, `game.py` 520 — Pack 11 split pass.
- Placed-furniture colliders are single segments (r=0.31 tagged) — good
  enough at Lane scale; squarish pieces can be clipped at corners.
- BATISSE room extraction is defensive against unknown response shapes;
  with OCR unavailable in this environment the honest-error + starter
  fallback path is the expected live behaviour (upload itself verified
  only to the error/parse layer, not end-to-end with a real plan image).
- Docs canonical home is `report/ar-vr/` (see DECISIONS D-OV-6); READMEs
  updated same night (root + ar-vr "current build" sections).

---

## Pack 7 session (master prompt v2) — 2026-12-14 00:19, autonomous extended-session

Plan (missed logging at start, recorded here): audit inherited
Costume/Dance/Magazine surfaces, then backend `game_events.py` (trend
engine, invitations with dress-code scoring, runway, async battles) →
frontend trend/season module + seasonal particles + trend-tinted boutique
windows → Events drawer (trend/invitations/runway/battles/photoshoot) →
photo capture into the existing captures album → spec + sweep.

### Landed

- **Backend** (`game_events.py`, mounted `/api/game/events`, tables
  `game_invitations`, `game_battle_entries`, `game_battle_votes`):
  deterministic weekly **Trend Engine** (6 trends cycle weekly: family/
  silhouette/mood/accent — frontend mirror in `world/trend.ts`, pinned by
  tests on both sides); **invitations** for all four seasons with dress
  codes scored by the mission judge (correct-season window enforced,
  XP/coins once per invitation, Winter Gala finale grants the
  `title:winter-gala-guest` unlock once); **runway** submit (look 60% +
  rhythm 40%, once per day); **style battles** (submit once/week,
  deterministic rival entry, one friendly vote, NO wagering/rewards).
- **F7.7 Seasons:** 28-day season cycle drives sky tint (existing),
  seasonal falling particles (blossom/pollen/leaves/snow), snow-dusted
  road in winter, and trend-tinted boutique windows; NPC talk lines carry
  the weekly trend. Summer/winter are dimmer variants by design.
- **Frontend Events drawer:** trend card with your look's match %, Muse+
  trendsetter note, invitations (accept/arrive in your look), runway
  beat mini-game (8 Walk/Pose/Turn cues scored with the inherited
  `danceJudgement` windows — forgiving, no fail state), Mirror Duel
  submit/vote, and a Photoshoot section (pose buttons fire avatar emotes,
  open photo mode, capture button in the photo bar saves a PNG capture;
  album thumbnails load via authenticated blob fetch).
- **Inherited surfaces kept:** Costume challenges, Dance Floor, Magazine,
  Colour Season, Forecast and Photo Match (concurrent writer, Pack 5
  audit) — runway reuses their timing helper rather than duplicating it.

### Verification (actually run)

| Check | Result |
|---|---|
| Backend | **VERIFIED** — pack7 (5 new: season/trend cycles, invitation window + once-only rewards, finale title once, runway once-per-day, battle submit/vote/winner) + pack6/5/3/slice/mall/style = **59 passed** |
| Frontend unit | **VERIFIED** — **787 passed / 103 files** (trend module 4 new) |
| Typecheck / build | **VERIFIED** — clean / exit 0 |
| Browser (all game specs) | **VERIFIED (headless)** — **16 passed**. Pack 7 spec: trend card, accept Blossom Brunch, runway beat walk submitted (63/100, 2★ screenshot inspected: Events drawer with runway result, battle + photoshoot sections) |

### Debt / notes for Pack 8

- `WorldCanvas.tsx` ~994 lines, `game.py` 520 — Pack 11 split pass.
- Seasonal particles are a single Points cloud (no per-particle alpha);
  summer is intentionally sparse pollen.
- NPC "copying the trend" is via window tints + talk lines + match % —
  NPC outfit meshes are not recoloured weekly (avatar materials are
  internal to the rig); revisit in Pack 11 polish if time.
- Battle rival looks are deterministic catalogue entries, not live
  other-player looks (async friend voting arrives with Pack 9 social).

---

## Pack 8 session (master prompt v2) — 2026-12-14 00:26, autonomous extended-session

Plan (missed logging at start, recorded here): audit Luna backend layers
(all six exist as gateway modules/endpoints) → LunaPanel drawer (chat via
`askLuna`, history, capabilities honesty label, memory list/delete/opt-out,
proactive suggestions + dismiss, briefing) → bond level from conversation
turns unlocking dress-Luna accessories + drone mode (scene `buildLuna`
appearance param + WorldCanvas rebuild) → outfit-memory-aware NPC talk
already from Pack 3 gets an accessory-notice suffix → navigation commands
with real distance/bearing guidance → speech input button where supported
→ local-reply fallback for provider-down chat (new, labelled).

### Landed

- **F8.1/F8.2 Live context:** Luna drawer chat uses the gateway context
  aggregation (world/wardrobe/activity/memory slices); the shell scene
  zone is reported via `setLunaWorldZone`, a daily briefing greets on play
  entry, and proactive suggestions surface in-world sparingly (≥3 min
  apart, only in play with no drawer open) with local-template fallback
  lines unchanged when the gateway is unreachable.
- **Provider-down fallback (new):** `POST /api/luna/chat` live branch now
  catches WYA 502/503 and answers via the existing deterministic
  `luna_local_replies.local_reply` with `mode:"local"`,
  `source:"local-deterministic"` (recorded as such). Honest 422s (e.g.
  empty wardrobe outfit-help) still propagate. The panel relabels itself
  "Local replies — live Luna is unavailable right now" on fallback.
- **F8.3 Bond/upgrades:** bond = 1 + 1 per 4 user turns (cap 5, never
  decays). Unlocks: antenna (1), visor (2), halo (3), drone mode (4 —
  Luna flies higher/faster follow). No guilt mechanics.
- **F8.4 Dress Luna:** theme presets + accessory picker persist via
  `PUT /api/luna/companion`; the 3D follower rebuilds with shell/eye/
  accent colours and accessory geometry; NPC talk lines append
  "(Luna's halo caught their eye.)" when she is dressed up.
- **F8.5 Voice:** output already shipped in Pack 2 (Settings voice/pitch/
  rate/volume, opt-in); chat replies now speak too when enabled. Input:
  Speech button where the browser supports recognition (transcript sent
  as the message); unsupported browsers get an honest note. Navigation
  commands ("take me to the café") answer locally with real distance +
  compass bearing and never teleport the player.
- **F8.6 Safety/honesty:** capabilities label (mock/live/local) shown in
  the drawer; memory list with per-item delete, add-by-conversation is
  gateway-side, and a full opt-out toggle that clears the visible list;
  failed sends keep the user's message visible with the gateway error.

### Verification (actually run)

| Check | Result |
|---|---|
| Frontend unit | **VERIFIED** — **789 passed / 104 files** (bond/nav helpers 2 new) |
| Typecheck / build | **VERIFIED** — clean / exit 0 |
| Backend (luna suites) | **VERIFIED** — chat/local-replies/memory/companion/proactive + pack7/6 = **74 passed** in the targeted sweep (fallback did not break existing Luna contracts) |
| Browser | **VERIFIED (headless)** — pack8 spec passes: chat round-trip via local fallback ("Hello. I am here with you."), navigate command answered "22 metres north", memory section + locked Halo at bond 1, screenshot inspected. Full sweep: 16/17 with one Pack 7 timeout flake traced to a concurrent-writer edit+HMR reload at 00:21 (identical mtimes on OrvyneGame/Drawers mid-sweep); Pack 7 spec re-passed standalone immediately after. Speech audibility/recognition NOT TESTED (headless has no mic/output) |

### Debt / notes for Pack 9

- `WorldCanvas.tsx` ~994 lines, `OrvyneGame.tsx` ~570 (concurrent writer
  adds morning-card/Style wiring there) — Pack 11 split pass.
- Bond is conversation-count based (frontend-derived); backend companion
  has no bond field. Acceptable cosmetic gating only.
- A concurrent writer is intermittently editing OrvyneGame/Drawers
  (00:21 save). Full-sweep browser flakes during those windows are HMR
  reloads, not product failures — re-run standalone before bisecting.

---

## Pack 9 session (master prompt v2) — 2026-12-14 00:41, autonomous extended-session

Plan (missed logging at start, recorded here): audit existing social
backend (friends/blocks/visits/communities/careers/commissions all live
in main.py) → add only the game-shell gaps in a new `game_social.py`
(closet swaps as cosmetic copies, garment diary, profanity filter) →
SocialPanel (real friends, requests, suggestions, invites/visit modes,
block/mute/report, swaps) + CreatorPanel for the Studio drawer (careers,
commissions, communities) → DiaryList under the Codex → spec + sweep.

### Landed

- **Backend** (`game_social.py` at `/api/game/social`, `closet_swaps`
  table): lend a *copy* of a worn look to a friend for the day
  (friendship + not-blocked enforced, label profanity-filtered, originals
  structurally untouched), auto-expire next day, idempotent return;
  garment diary aggregating completed-look wears (mission + location)
  with NPC notices matched by look-signature keys, plus capture count.
- **F9.1 Friends/visits:** Friends drawer now lists real friends with
  Invite-home / Mute / Report / Block actions, incoming friend requests
  (accept), and people-to-meet suggestions. Home invites list with
  accept → visit session; visiting shows an End-visit control. Honest
  scope note in-panel: visits use the starter Lane home layout in this
  shell (host builds stay read-only via the gateway visit guard).
- **F9.2 Closet swap:** lend/wear-copy/return UI wired to the new backend.
- **F9.3 Co-op studio:** existing creation/collab services unchanged; the
  Studio drawer is now the Creator hub (careers from real activity,
  commissions accept/dismiss/claim with once-only rewards, communities
  list+join) with an honest note that live co-editing runs in the Studio
  web workspace on the same account.
- **F9.6 Diary/albums:** garment diary under the Codex (wears, last
  location, noticed-by NPCs, capture count from Pack 7 photoshoots).
- **F9.7 Safety:** block/mute/report wired to the existing gateway social
  endpoints (block removes friendship gateway-side), friends-only home
  visits from existing policy, profanity filter on swap labels.

### Verification (actually run)

| Check | Result |
|---|---|
| Backend | **VERIFIED** — pack9 (3 new: filter, swap friendship/copy/expiry/return idempotency, diary aggregation with NPC notice) + pack7/6/5/3/slice = **28 passed** targeted sweep |
| Frontend unit | **VERIFIED** — **789 passed / 104 files** |
| Typecheck / build | **VERIFIED** — clean / exit 0 |
| Browser | **VERIFIED (headless)** — pack9 spec passes (Friends sections, Creator hub, diary heading). Full sweep: 16/18 with 2 flakes traced to concurrent-writer saves at 00:35:54 (HMR reloads mid-test: identical mtimes on OrvyneGame/Drawers) and a clock-label race under load; both specs re-passed standalone immediately (3/3). Screenshot inspected: NPC friendships + real-friends empty state render correctly |

### Debt / notes for Pack 10

- Visit mode does not render the host's saved build (starter layout for
  every home in this shell); the session lifecycle itself is real.
- Co-op studio live editing remains in the web workspace (by design);
  the drawer is the account-level window.
- `WorldCanvas.tsx` ~994, `OrvyneGame.tsx` ~570s — Pack 11 split pass.

---

## Pack 10 session (master prompt v2) — 2026-12-14 00:57, autonomous extended-session

Plan (missed logging at start, recorded here): audit inherited surfaces
(driving already landed, pets backend + lib ready, Book of Fate pure
logic ready, Dance/Costume mini-games inherited) → backend pack-10
endpoints in game_events (mini-games, deterministic side quests, travel
packing, garden secret, NPC birthdays) → pet follower mesh + adoption/
care UI → driving autopilot (T) to the mission waypoint + radio mood →
photo filters/stickers/frame in capture compositing → Stories panel from
`evaluateBook` live signals → Map places with live distances → spec+sweep.

### Landed

- **Destinations (F10.1):** the playable Lane (home, mirror, wardrobe
  rail, Studio 12, café, boutique, fitting room, car) via the Map drawer
  with live distances and Luna guidance. The wider 24-venue catalogue
  exists in the legacy world stack; this shell's walkable set is the Lane
  (documented in-panel honestly).
- **Driving (F10.2):** autopilot (T while driving) steers the existing
  cruiser to the active mission waypoint via `cruiserAutopilotInput`;
  radio = upbeat adaptive music while driving. Tram/fast-travel deferred
  to Bonus #2 (to unlocked Lane places only).
- **Living city (F10.3):** schedules/friendship/trends/weather behaviour
  already interact (NPC lines carry the weekly trend; umbrellas/rain
  behaviour remains the environment's rain state). Gossip lines exist in
  NPC dialogue relationships.
- **Pets (F10.4):** adopt/care/dress via the existing pets gateway
  (dog/cat/bird, coats, accessories, cooldown care actions — needs never
  punish). The adopted pet follows you in 3D (species mesh from
  `props.buildPetMesh`), spins when you twirl/dance. Care lives in the
  Friends drawer pet section.
- **Mini-games (F10.5):** Colour Match, Latte Art timing, Sparkle reflexes
  in the Events drawer (plus inherited Dance Floor), scored once per
  game per day via `POST /api/game/events/minigame` (<60 earns nothing).
- **Side quests (F10.6):** deterministic daily errand (seeded by
  user+day, LLM-free) completed in a fitting look; once-per-day rewards.
- **Travel (F10.7):** pack-a-case scoring (climate practicality 55% +
  style 45%), once per day.
- **Secrets (F10.8):** hidden garden-nook chest behind the café (roof is
  unreachable with current ground collision — garden instead, noted in
  DECISIONS), NPC birthdays (day-of-season table; birthday talks earn a
  warmth bonus + line), rare-weather moments via achievements.
- **Photo 2.0 (F10.9):** free camera + lens (Pack 4) plus filter presets
  (Golden/Mono), gold frame and emoji sticker composited into captures,
  pose emotes from the Events photoshoot section, album thumbnails.
- **Book of Fate (F10.10):** Stories drawer now evaluates the existing
  `evaluateBook` from live signals (missions, wears, conversations, pets,
  captures, achievements); written chapters expand, the current chapter
  narrates, and a newly written chapter turns in with a flipping card.

### Verification (actually run)

| Check | Result |
|---|---|
| Backend | **VERIFIED** — pack7 file (incl. Pack 10 additions: mini-game/quest/travel/secret once-only, birthday bonus) + pack9/6/5/3/slice/mall/style targeted sweeps green (59 passed at Pack 7 sweep; pack10 additions re-run green in pack7 file) |
| Frontend unit | **VERIFIED** — **789 passed / 104 files** |
| Browser | **VERIFIED (headless)** — pack10 spec 2/2 (adopt+care surfaces, secret claim, photo filter/sticker capture; stories/map/quests surfaces). Full 18-spec sweep: 15 pass + 3 flakes traced to concurrent-writer saves at 00:46 (identical OrvyneGame/Drawers mtimes mid-sweep) — all 3 re-passed standalone sequentially (4/4). Screenshots inspected: pet bird at café table, Luna neighbour lines, Stories/Map surfaces |
| fps | PARTIAL — HUD readouts 54–60 in Pack 10 screenshots on Intel Iris Xe; parallel-load sweeps read far lower. Quote with load only |

### Debt / notes for Pack 11

- `WorldCanvas.tsx` ~1,094 lines — the Pack 11 split (input/camera/dust/
  seasonal extraction into modules) is now the top refactor candidate.
- `OrvyneGame.tsx` ~570 (concurrent writer adds Style/morning features).
- Pet needs decay exists backend-side; the panel presents mood/needs
  without guilt copy, per ethics rule.

---

## Pack 11 session (master prompt v2) — 2026-12-14 01:03, autonomous extended-session

Plan (missed logging at start, recorded here): settings module (resolution
cap, base FOV, sensitivity, subtitles, text scale, interact remap, southpaw)
→ WorldCanvas wiring (base-FOV-aware rig, sensitivity, southpaw swap,
interact remap, teleport for resume/fast-travel, F9 debug overlay with
accumulated renderer.info + time scrubber + dev teleports) → local resume
save (versioned, validated, corrupt-safe) → measured performance doc →
AmbientFx extraction from WorldCanvas → spec + sweep.

### Landed

- **F11.1 Performance:** budgets + measurements in
  `report/ar-vr/PERFORMANCE.md`. Spawn view, Medium tier, load ~1.3:
  **630 draw calls** (828 before tiny-prop shadow culll), 42k tris,
  660 geometries, 22 textures, 60 fps. Tier fps ranges recorded with load
  caveats (idle 58–60; parallel-load sweeps read 8–42 — governor blends).
- **F11.2 Settings:** resolution scale, base FOV (50–75, speed widening
  adds on top), look sensitivity, interact-key remap (E/F), southpaw
  gamepad layout, subtitles toggle (speech bubble), text scale (90–130%
  root font size) — all persisted device-locally and applied live.
  Graphics tiers + audio buses were Pack 2/4. Full key-remap editor and
  language switching remain future work (all strings are constants).
- **F11.3 Save/resume:** gateway state already authoritative for
  avatar/missions/wallet/home/friendships; added a versioned local
  position save (`ory-save-v1`, validated on read, corrupt-safe) written
  every 8s while playing and restored on Continue → Step inside.
- **F11.4 Debug overlay:** F9 or `?debug=1` — fps, accumulated draw
  calls/tris/geometries/textures, Lane-time scrubber, dev teleports.
  Telemetry-free, local only.
- **F11.5 QA:** journey specs pack2–pack11 + lane + limits (18 game
  specs) are the suite; Pack 11 spec covers settings persistence across
  reload, resume teleport, and debug stats. Known flake source:
  concurrent-writer HMR saves mid-sweep (re-run standalone to confirm).
- **F11.6 Release:** production build clean; bundle report in
  PERFORMANCE.md + build output (three chunk ~655kB warning noted);
  READMEs updated with run commands + controls card; known limitations
  are listed in that doc and in MORNING_REPORT at wrap-up.
- **Split step:** footstep dust + seasonal particles extracted to
  `world/ambientFx.ts` (WorldCanvas 1171 → 1091 lines, still the top
  debt item with input/driving/camera interwoven; Pack 11 polish round
  may extract more if time allows).

### Verification (actually run)

| Check | Result |
|---|---|
| Frontend unit | **VERIFIED** — **792 passed / 105 files** |
| Typecheck / build | **VERIFIED** — clean / exit 0 |
| Browser | **VERIFIED (headless)** — pack11 spec (settings across reload, resume pos {0,-20} exact, debug stats calls 630/tris 42440) + pack4 re-pass post-extraction. Full 18-spec sweep at Pack 10 state: 15–16 pass with concurrent-HMR flakes, all re-pass standalone |


---

## Bonus backlog session — 2026-12-14 01:25, autonomous extended-session

Done in order (see DECISIONS.md in this folder for the autonomous overrides):
1. **Phone UI**: Lane Phone widget (weekly trend) + Camera shortcut (opens
   photo mode) + app grid; Phone added to the desktop sidebar nav.
2. **Fast-travel**: Map places now offer Travel (teleport) for unlocked
   places (Home, mirror always; mission locations once completed there)
   via the same teleport path as resume — walking remains the default.
3. **Intro/season cards**: first-entry 3-card intro (remembered), season
   change title cards as the 28-day cycle turns.
4. **Style Passport export**: already landed by the concurrent writer
   (SVG download in Style Daybook) — verified present, not duplicated.
5. **Daily Muse**: deterministic daily prompt in Events with match %
   against today's look, banked once via the mini-game endpoint; copy
   explicitly has no streaks/timers/guilt.
6. **Weather events**: dawn fog (near/far tightening 05:30–08:30), soft
   photosafe thunderstorm flashes in rain (rare, +0.22 hemi for 120ms),
   festival days (every 14th) with bunting across the Lane and upbeat
   radio mood while driving.
7. **Secret rooftop**: NOT reachable with current ground collision
   (no platform standing surfaces) — the garden-nook secret (Pack 10)
   stands instead; NPC birthday warmth bonus shipped in Pack 10.
8. **Accessibility suite**: colour-vision simulation canvas filters
   (protan/deutan/tritan SVG matrices), dyslexia-friendly type,
   one-handed touch layout, high-contrast theme — all Settings toggles.
9. **Icon Mode (NG+)**: after “Lane Icon”, replays of the set-completing
   chapter pay double XP / 1.5× coins (same dedupe keys; backend-tested).
10. **Dev tools**: F9 debug overlay (fps/calls/tris, time scrubber,
    teleports) from Pack 11 covers this; no telemetry anywhere.

Verification: bonus spec passes (intro click-through, phone, fast-travel
position check {0,11}, daily muse/events surfaces, colour-blind setting
persists); pack11 spec re-passed after gating intro cards behind the
mission briefing (they previously stacked). Full sweeps: see
SESSION_LOG.md.

**Errata (01:42):** the Pack 8 section above mentions a labelled local
fallback in `POST /api/luna/chat`. That fallback was reverted the same
night after `test_live_chat_keeps_real_wya_errors_and_never_falls_back_to_mock`
asserted the opposite contract. Provider errors (502/503/424) propagate
and the Luna panel shows the gateway detail honestly; navigation commands
and all other Pack 8 features are unaffected. See DECISIONS D-OV-7.

## Addendum 10:56 (context-reset session, owner asked to continue)

- Baseline re-check at 10:12: typecheck clean, 792 unit tests, build ok,
  backend 650 passed + 9 skipped. Pack 4 spec re-ran PASS (60ms input
  latency headless, emote wheel, photo/first-person, 12 oscillators).
- Polish round 3 (Pack 4-adjacent look/feel):
  - `src/lib/environment.ts`: twilight curve now
    `clamp((elevation + 0.12) * 1.9, 0, 1)`; dawn/dusk were midnight-dark.
  - Rain is now `LineSegments` streaks (500 drops, 0.7 length) instead of
    square points; object named `rain`.
  - `src/game/world/ambientFx.ts`: procedural radial canvas sprite for
    dust + seasonal petals; maps disposed with the materials.
  - Tests updated/added in `environment.test.ts` (streak ends drift
    together; dawn sky luminance > midnight + 0.15).
- Pack 11 spec fixed (product bug, not test weakening): the morning
  forecast card stacked over the intro cards, so a forecast click could
  land on an intro button and unmount the card ("element detached").
  The card now renders only when `introStep === 0 && !briefing`.
  The spec also asserted a stale save `"version":1`; the product
  intentionally writes v2 (vehicle block, v1 migration unit-tested), so
  the assertion is v2 plus a `"z":-20` position check.
- Docs were removed from `report/ar-vr/` at ~10:29 by the environment
  while a concurrent writer touched settings files; restored at 10:54
  from `polish3-1025.tgz` (see DECISIONS D-OV-11).
- Green at 10:53: typecheck, 799 unit / 106 files, build, backend
  651/9, pack11 + pack2 + pack4 + bonus specs, pack3/5/6/7/8/9/10 + lane
  and limits specs re-passed. Snapshots: `baseline-start-1012.tgz`,
  `polish3-1025.tgz`, `polish3b-1053.tgz` (last green).

---

## Round 2 addendum — 2026-12-14 13:14→16:05 (autonomous, STOP_AT was 07:00 next day; wrapped voluntarily with tree green)

Full detail: `MORNING_REPORT_R2.md`, `SESSION_LOG.md` (R2 lines),
`DECISIONS.md` (D-R2-1..7), `PERFORMANCE.md` (R2 section),
`PAYMENTS_AUDIT.md`, `ACCESSIBILITY.md`.

- **A1** Writer active in bursts (13:01–13:25 edits, parallel sessions +
  ollama load to ~5); pre-existing dev/gateway processes left running;
  e2e moved to production preview (`playwright.preview.config.ts`).
- **A2 perf recovered**: lane route point (0,-20) Medium 2,881→530–606 calls,
  geo 889→~360, tex 50→26, ~60 fps idle. Techniques in PERFORMANCE.md.
  True indoor spawn still ~1,003 calls (interior dressing).
- **A4 flake hunt**: preview sequential runs 18/23 → fixes → 23/23 ×2.
  Bugs found+fixed: dev-only seek hook (now ?debug=1 gated), BuildPanel
  room-click stopPropagation killing furniture placement.
- **A5 payments**: Razorpay flow was already REMOVED 2026-12-13 in af12b49;
  audit in PAYMENTS_AUDIT.md (doc drift + orphan table remain for owner).
- **B1 platforms + secret rooftop**: crates/ledges east of house to roof
  (4.86), chest → cosmetic:rooftop-shawl (once, backend-tested), garden kept.
- **B2 interiors**: all 24 streamed already; added venue ambience profiles
  + honest unavailable notice (onNotice).
- **B3 co-op studio**: drawer section over presence (roster/emote/chat),
  shared-look wear + undo; two-client preview test green (roster, emote
  sync, wear/undo). Offline banner code-present, not browser-observed.
- **B4**: minimap now full-city (roads + 24 dots); rest audited present.
- **C**: assets_incoming README + `npm run assets:check` (licence gate —
  strict names, rig/triangle validation, ASSETS auto-rows, manifest) +
  loader/selector with procedural fallback (real files: NOT TESTED, none supplied).
- **D1** quiz pre-existing + Smart Mirror season tint. **D2** dance:
  once-per-night pay + calm-cues + crowd line. **D3** costume: sustainability
  axis added. **D4** magazine: auto-compose on season turn. **D5** capsule:
  new module+panel (82/100 E2E). **D6** finale: plaza crowd + bunting window.
  **D7** photo match now local-only (tags endpoint; only a 281-byte request). **D8**
  weather NPCs: umbrellas/coats/shelter/comments (rain-night screenshot).
- **E**: intro cards teach controls + Skip; ACCESSIBILITY.md audit
  (photosensitivity table; gaps: SFX captions, full remap).
- **F polish 1**: scores in SESSION_LOG; door-glow softened, garden
  fireflies delight, museum content verified present (framing).
- **Deferred**: A3 splits (D-R2-6), full key remap, SFX caption track.
- Suites at wrap: unit 926/123 files, backend 696+9 skipped, preview
  game specs 23/23 ×2 runs. Snapshots in ../orvyne_snapshots (env wipes
  it periodically — recreate if missing); last green `final-green`.
  No git/GitHub actions by this run (read-only git log/show for audit only).
