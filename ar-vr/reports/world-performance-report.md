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
| GPU utilisation | report only | **not measurable** in this environment (renderer exposes no GPU timer) |

## Not validated (honest limitations)

1. **Repeated-transition leaks**: disposal is unit-tested, but GPU memory across many enter/leave cycles was not profiled. A loop test is the next step.
2. **Multiplayer conditions**: no measurement with several remote avatars, companions and pets in one scene.
3. **Whole-world budget**: the home world has a streaming policy but no recorded FPS/memory budget under a heavy furniture/NPC load.
4. **GPU usage**: no GPU timer is exposed; only CPU frame time and renderer counters are available.
5. **Texture/geometry budgets**: procedural assets are small, but no texture-resolution audit was performed.

## Verification commands

```bash
cd ar-vr/frontend
PLAYWRIGHT_CHANNEL=chrome npx playwright test tests/e2e/venue-performance.spec.ts --workers=1
npx vitest run src/lib/performance.test.ts src/lib/worldStreaming.test.ts
```
