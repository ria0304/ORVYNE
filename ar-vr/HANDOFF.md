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
  **not** in `game.css`, which is 596 lines and already over the ~500-line
  budget — splitting it is outstanding debt, see below).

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

## Verification (actually run this session)

| Check | Command | Result |
|---|---|---|
| Frontend unit tests | `npm test` (in `ar-vr/frontend`) | **VERIFIED** — 91 files / 712 tests pass (was 86 / 685 at takeover) |
| TypeScript | `npm run typecheck` | **VERIFIED** — clean |
| Production build | `npm run build` | **VERIFIED** — exits 0 (three.js chunk-size warning only) |
| Backend game slice | `PYTHONPATH=backend python3 -m pytest -q tests/test_game_slice.py` (in `ar-vr`) | **VERIFIED** — 5 passed (includes clothing purchase charge-once + WYA-down no-charge) |
| Browser slice | `npx playwright test tests/e2e/game-slice-lane.spec.ts` (gateway already on :8001) | **VERIFIED (headless)** — passed twice, ~7s each; screenshot `/tmp/opencode/orvyne-lane-smoke.png` shows Lane, HUD clock, NPC in distance, Luna |
| Runtime fps | fps readout in headless Chromium (ANGLE) | **PARTIALLY VERIFIED** — 49–60 fps headless; **NOT TESTED** on a real GPU, so no 60 fps claim |
| Night / rain visuals | — | **NOT TESTED** in a browser (clock math + emissive formula unit-tested; reaching night in-browser takes ~100s real time) |
| NPC talk in browser | — | **NOT TESTED** (unit-tested layer + code path; browser spec does not walk to an NPC) |
| Sound audibility | — | **NOT TESTED** (headless has no audio device; calls are gesture-triggered and mute-guarded) |
| Mobile/touch, reduced motion, gamepad | — | **NOT TESTED** this session |
| Downstream services (WYA/TryOn/…) live | — | **NOT TESTED**; slice needs gateway only, failures surface as in-game errors |

At takeover (before changes): build **VERIFIED then too** (contrary to the
brief — see discrepancy note), unit tests 86 files / 685 passed, backend
slice 5 passed.

## File-size audit

All `src/game/**`, new world modules and `lane.css` are under 500 lines
(largest: `OrvyneGame.tsx` 389, `scene.ts` 312, `WorldCanvas.tsx` 307).
Pre-existing violation unchanged: `src/styles/game.css` 596 lines.
Also pre-existing and untouched: `src/lib/city.ts` 801, `src/lib/npcs.ts`
1005, `src/lib/avatar.ts` 583.

## What's next (in order)

1. **Pack 2 — real avatar and art:** rigged animated CC0 characters and
   buildings with a licence list — record every file in `ASSETS.md` *before*
   shipping it; the current buildings/figures are procedural stand-ins and
   the screenshot shows it. Drive-by known cosmetic issues: street reads
   very dark in the morning (buildings shadow it), Luna's eye is invisible
   from behind (by design — she faces travel direction).
2. **Pack 3 — missions:** data-driven 10 missions / 4 seasons / 5 characters
   with friendship + outfit memory. Backend `MISSIONS` in
   `backend/app/game.py` still has only `lane-welcome`; extend additively,
   keep reward keys `game:<mission>:<kind>`.
3. **Packs 4–10** as listed in the brief, one at a time, stopping after each.
4. **Debt:** split `styles/game.css` (596) under 500; consider splitting
   `city.ts`/`npcs.ts` per redesign §5.2 before reusing more of them; add a
   browser assertion for NPC talk + a night-time screenshot (e.g. expose a
   debug clock-seek for tests); run one real-GPU fps session before claiming
   the 60 fps target.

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
