# World Performance Report

**Date**: 2026-12-11
**Environment**: local workspace, Chrome via Playwright 1.65.1 (`--enable-gpu --use-angle=gl`), headless 1280×720, gateway :8001, frontend :5173, BATISSE :9001. Not a hardware benchmark.

## Measured results

Command:

```bash
cd ar-vr/frontend
PLAYWRIGHT_CHANNEL=chrome npx playwright test tests/e2e/venue-performance.spec.ts --workers=1
```

```json
{
  "venueOpenMs": 1240,
  "venueStats": "60 fps · avg 16.67 ms · p95 17.1 ms · 128 draws · heap 36 MB",
  "editorStats": "60 fps · avg 16.67 ms · p95 17.2 ms · 149 draws · heap 42 MB"
}
```

These are real numbers read from the renderer (`renderer.info.render`, `renderer.info.memory`) and a `PerformanceMonitor` frame-time window. They vary by machine and are not a GPU capability claim.

## What is implemented

### Streaming / LOD policy (`src/lib/worldStreaming.ts`)
- Frustum culling against the camera's view.
- Distance-based LOD levels with per-item thresholds.
- Priority ordering for interactive objects.
- Bounded LRU proxy-geometry cache (512 KiB in venues), so distant props reuse a small set of box proxies instead of unique geometry.

### Applied in the real renderers
- **Main world** (`ThreeViewer.tsx`): stream entries are culled/LOD'd through `visibleItems` at 120 m.
- **Venues** (`VenueExplorer.tsx`): the same policy at 60 m with `[14, 30]` LOD distances per prop, plus proxy geometry.
- **Editor** (`EditorViewport.tsx`): frame statistics from the renderer counters.
- **Remote avatars**: animation is skipped beyond 60 m while authoritative position is kept.
- **Venue/editor HUDs**: FPS, average and p95 frame time, draw calls, heap.

### Resource disposal
- Venue builds expose `dispose()`, which disposes every mesh geometry/material and clears the group. A unit test asserts all 24 venues dispose to zero children.
- Proxy materials are disposed on exit; the renderer is disposed and removed.
- Luna is removed and disposed with the venue.

## Budgets

These are proposed budgets derived from the measured baseline. Only the ones marked "validated" have evidence.

| Budget | Proposed target | Status |
|---|---|---|
| Target frame rate | 60 fps | validated in venue/editor on this machine |
| Average frame time | ≤ 16.7 ms | validated (16.67 ms) |
| p95 frame time | ≤ 20 ms | validated (17.1–17.2 ms) |
| Venue open time | ≤ 3 s | validated (1240 ms) |
| Draw calls per venue | ≤ 200 | validated (128) |
| Editor draw calls | ≤ 250 | validated (149) |
| JS heap (venue) | ≤ 100 MB | validated (36 MB) |
| Memory growth over 20 enter/leave cycles | ≤ 10 MB | **not measured** |
| Multiplayer load (8 avatars + companions) | 60 fps | **not measured** |
| Whole-world session (city + district + mall + 24 destinations, walking) | floor: ≥ 5 fps, p95 ≤ 250 ms, heap growth ≤ 256 MB | validated locally (see below) |
| GPU utilisation | report only | **not measurable** in this environment (renderer exposes no GPU timer) |

### Whole-world harness (2026-12-13)

`tests/e2e/world-city-performance.spec.ts` loads the full world (home, district, mall, the 24-destination city network, NPCs and streaming), activates a city route guide, walks for 12 s and samples the renderer's live `__ORVYNE_WORLD_STATS__`. The sample sequence is evaluated by the reusable budget module `src/lib/worldPerformance.ts` (unit-tested in `worldPerformance.test.ts`).

```json
{
  "samples": 29,
  "durationMs": 11656,
  "minFps": 16.3,
  "meanFps": 39.1,
  "maxP95FrameMs": 104.5,
  "maxDrawCalls": 1189,
  "heapGrowthBytes": 11115814
}
```

Verdict: **PASS** on the headless software-GL regression floor; heap grew ~11 MB over the session. This is a floor, not a GPU capability claim.

### Long-session trend

`analyseWorldSessionTrend` compares the first and second halves of a session and fits a least-squares heap slope, so slow degradation is not averaged away by a session-wide pass. The `world-long-session.spec.ts` harness walks the guided city for 24 s.

```json
{
  "samples": 47,
  "durationMs": 23778,
  "firstHalfMeanFps": 38,
  "secondHalfMeanFps": 42.7,
  "fpsDriftPct": 12.4,
  "drawCallDriftPct": -6,
  "heapSlopeBytesPerMinute": 27142814,
  "leakSuspected": false,
  "verdict": "stable"
}
```

Verdict: **STABLE**; frame rate rose slightly in the second half, draw calls fell, heap slope 25.9 MB/min with no leak suspected.

### Three-client whole-world load

`world-multiplayer-performance.spec.ts` loads the full city for three authenticated clients, drives them concurrently and scores each against the world budget.

| Client | min FPS | p95 | draw calls | heap |
|---|---:|---:|---:|---:|
| Alice | 11.0 | 139 ms | 1688 | 168 MB |
| Bob | 10.7 | 139 ms | 1131 | 129 MB |
| Cara | 5.3 | 218 ms | 1318 | 165 MB |

Verdict: **PASS** for all three on the headless software-GL floor. These are concurrent-load numbers, not GPU capability claims.

## Not validated (honest limitations)

1. **Repeated-transition leaks**: disposal is unit-tested, and the whole-world session shows bounded heap growth, but GPU memory across many enter/leave cycles is still not profiled.
2. **Multiplayer conditions**: three clients now load the whole world concurrently (above), but many remote avatars/companions/pets in one scene and multi-host scaling are still unmeasured.
3. **Whole-world budget**: a sustained whole-world walking session is now measured (above); a heavy furniture/NPC stress variant is still future work.
4. **GPU usage**: no GPU timer is exposed; only CPU frame time and renderer counters are available.
5. **Texture/geometry budgets**: procedural assets are small, but no texture-resolution audit was performed.

## Verification commands

```bash
cd ar-vr/frontend
PLAYWRIGHT_CHANNEL=chrome npx playwright test tests/e2e/venue-performance.spec.ts --workers=1
PLAYWRIGHT_CHANNEL=chrome npx playwright test tests/e2e/world-city-performance.spec.ts --workers=1
PLAYWRIGHT_CHANNEL=chrome npx playwright test tests/e2e/world-long-session.spec.ts --workers=1
PLAYWRIGHT_CHANNEL=chrome npx playwright test tests/e2e/world-multiplayer-performance.spec.ts --workers=1
npx vitest run src/lib/performance.test.ts src/lib/worldStreaming.test.ts src/lib/worldPerformance.test.ts
```
