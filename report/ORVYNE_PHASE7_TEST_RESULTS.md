# ORVYNE Phase 7 Test Results

**Date**: 2026-12-11 · **Environment**: local workspace, Python 3.14.4, Node 22.22.1,
Chrome + Playwright 1.65.1, gateway `127.0.0.1:8001`, frontend `127.0.0.1:5173`, BATISSE `127.0.0.1:9001`.

These results were executed in this workspace during Phase 7. They replace nothing historically:
earlier report numbers (e.g. 524 backend tests, 406 Vitest tests) were a different point in time and
are kept in the older reports unchanged.

## 1. Backend - full gateway suite (all WebSocket files included)

```bash
cd ar-vr && PYTHONPATH=backend python3 -m pytest -q
```

**562 passed, 9 skipped, 7 warnings in 65.58 s** (exit 0).

Notably, `tests/test_presence.py` and `tests/test_home_visit_access.py` were NOT excluded: at HEAD
they use the real-uvicorn helpers in `tests/ws_support.py`, so the historical Starlette `TestClient`
nested-connection deadlock no longer applies. Run alone they produce **18 passed** in 4.86 s.

Distributed presence coverage inside the suite includes `test_presence_distributed.py` and
`test_presence_multiprocess.py` (database-backed sessions/outbox, two real gateway processes).
The Redis adapter test is skipped because no Redis package/server is available.

## 2. Frontend - unit/component tests

```bash
cd ar-vr/frontend && npm test
```

**444 passed (444) in 60 files.**

## 3. TypeScript

```bash
cd ar-vr/frontend && npx tsc --noEmit
```

**0 errors.**

## 4. Production build

```bash
cd ar-vr/frontend && npm run build
```

**Built successfully** in 380 ms. Only the pre-existing chunk-size / dynamic-import warnings remain.

## 5. Browser tests (Playwright + Chrome)

```bash
cd ar-vr/frontend && PLAYWRIGHT_CHANNEL=chrome npx playwright test <files> --workers=1
```

| Spec | Result | Notes |
|---|---|---|
| `studio.spec.ts` | **3 passed** (9.4 s) | Includes two new Phase 7 tests: the editor renders a live Three.js viewport with gizmo mode switching, and a catalogue destination opens its real 3D venue with a measured FPS HUD, movement, interaction key and exit. |
| `world-controls.spec.ts` | **14 passed** (42.9 s) | Includes furniture save/delete failure paths and full-inventory removal refusal. |
| `world-objects.spec.ts` + `presence.spec.ts` | **4 passed** (30.3 s) | In-world persistent object state and neighbourhood presence. |
| `interaction-systems.spec.ts` - WYA wardrobe journey | **2/2 passed** repeated, and passed again in the final targeted run | Runs with a deterministic 2.5 s delayed initial inventory response to reproduce the race. |

## 6. WYA flaky journey - evidence and root cause

Before the fix the same test failed at different steps: hotbar title never changed (placed furniture
was a lamp while the wardrobe slot was silently restored), and the station prompt stayed on another
object while walking. Two independent races were identified:

1. The initial inventory GET could resolve after a hotbar edit and overwrite it. Fixed with a
   render-time inventory revision guard (`nextInventoryRevision` / `shouldApplyServerInventory`),
   disabled catalogue edits until the inventory has loaded, and slot restoration on failed saves.
2. The station prompt used only nearest distance, while the test walked blindly forward. A
   just-placed station is now selected and ranked first in both the prompt and the E-key interaction.

Unit coverage: `src/lib/inventory.test.ts` (revision monotonicity and stale-response rejection).

No sleep was added to hide a failure, no assertion was removed, no test was skipped, and retries are
not used to mask the result. The 2.5 s delayed route is a deterministic reproduction of slow network
loading, not a wait-for-luck workaround.

## 7. Performance measurements

The venue HUD reports real renderer values from `PerformanceMonitor` and `renderer.info`:
FPS, average/p95 frame time, draw calls, triangles, geometries, textures and heap where the browser
exposes it. A browser assertion requires the HUD to show a real `fps` value before proceeding.
Formal FPS/memory budgets for each scene class (empty, residential, busy shopping, many NPCs,
transitions, long sessions) are not yet established; the pre-existing `performance.spec.ts` remains
the coarse regression floor.

## 8. Not run in this session

- The full Playwright suite (targeted specs listed above were run instead).
- Multi-user multiplayer browser spec and mobile-viewport specs.
- Live WYA/TryOn/VELARIS generation against downstream services.
- Manual multi-process presence verification beyond the automated cross-process tests.

## 9. Test rules observed

No assertions were removed, no tests skipped, no sleeps inserted to mask failures, and mocked
services are not reported as proof of live integration. Single-process tests are not reported as
proof of distributed operation.
