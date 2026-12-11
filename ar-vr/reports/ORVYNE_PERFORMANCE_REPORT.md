# ORVYNE Performance Report

**Date**: 2026-12-11
**Status**: PARTIAL (venue/editor measured; whole-world multiplayer load not measured)
**Environment**: local workspace, Chrome + Playwright 1.65.1 with `--enable-gpu --use-angle=gl`, headless 1280×720, gateway :8001, frontend :5173, BATISSE :9001. Numbers are machine-specific.

## Measured results

### Venue and editor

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

### Repeated venue transitions (resource lifecycle)

```bash
PLAYWRIGHT_CHANNEL=chrome npx playwright test tests/e2e/venue-resource-lifecycle.spec.ts --workers=1
```

```json
{ "cycles": 8, "heapsMb": [36, 39, 43, 37, 35, 43, 48, 43], "growthMb": 7 }
```

Eight enter/leave cycles grew the JS heap by 7 MB net, with non-monotonic values indicating garbage collection is reclaiming venue scenes. No accumulating per-transition leak was observed. This is JS heap only; GPU memory is not exposed.

### All-destination traversal
24 venues entered sequentially in **45.2 s** total (~1.9 s per venue including scene build, HUD sample and exit).

## Metrics not measured

| Metric | Reason |
|---|---|
| Initial application load | not instrumented separately in this session |
| Network latency | localhost only; not meaningful |
| WebSocket stability under load | not load-tested |
| Multiplayer FPS with many entities | no multiplayer load harness |
| GPU utilisation / GPU memory | no GPU timer exposed to the renderer |
| Prolonged-session memory (minutes/hours) | only 8 transitions measured |
| Minimum FPS | HUD reports average and p95, not min |

## Implemented performance mechanisms

- Frustum culling + distance LOD + priority ordering (`worldStreaming.ts`), applied in the main world (120 m) and venues (60 m, LOD 14/30 m).
- LRU proxy-geometry cache (512 KiB in venues) to bound unique distant geometry.
- Animation LOD for remote avatars beyond 60 m.
- Full geometry/material disposal for venues; Luna and proxy materials disposed; renderer disposed.
- Frame-time instrumentation (FPS, avg, p95, max, draw calls, triangles, geometries, textures, heap) in venue and editor.

## Proposed budgets (only the marked ones are validated)

| Budget | Target | Status |
|---|---|---|
| Frame rate | 60 fps | validated (venue/editor) |
| Average frame time | ≤ 16.7 ms | validated (16.67) |
| p95 frame time | ≤ 20 ms | validated (17.1–17.2) |
| Venue open | ≤ 3 s | validated (1.24 s) |
| Venue draw calls | ≤ 200 | validated (128) |
| Editor draw calls | ≤ 250 | validated (149) |
| Heap after 8 transitions | + ≤ 24 MB | validated (+7) |
| Multiplayer 60 fps | 8 avatars + companions | **not validated** |
| Whole-world heap | ≤ 250 MB | **not validated** |

## Known limitations

1. No whole-world performance budget under furniture/NPC/multiplayer load.
2. No GPU memory profiling.
3. No prolonged-session test.
4. Measurements come from headless Chrome with host GPU flags; real-device performance may differ.

## Remaining blockers

- A multiplayer load harness and a GPU-capable profiling environment.

## Status

**PARTIAL.** Real measurements exist for venues, the editor and repeated transitions; scalability under multiplayer and prolonged sessions is not claimed.
