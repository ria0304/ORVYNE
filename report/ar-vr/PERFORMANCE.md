# ORVYNE Performance Report

**Status: budgets and instrumentation exist; no full measurement is recorded in
this pass.** The client already has explicit low-end budgets, quality tiers and
LOD/throttling logic, and the gateway now exposes metrics. This report records
what is enforced in code, what can be measured, and what is still missing.

**Last reviewed:** 2026-12-18
**Scope:** `ar-vr` gateway and game client.

## What exists in the code

### Frontend budgets (`ar-vr/frontend/src/game/world/perfBudget.ts`)

| Budget | Low-end limit |
|---|---|
| Minimum FPS | 30 |
| Draw calls | 900 |
| Geometries | 1400 |
| Textures | 220 |
| JS heap | 420 MB |
| Texture memory | 256 MB |

`evaluatePerf()` turns a renderer sample into pass/fail with named failures.
`updateStride()` throttles far traffic/NPC updates per quality tier, and
`fpsFromFrameTimes()` computes FPS from rAF deltas.

### Quality tiers (`ar-vr/frontend/src/game/world/quality.ts`)

- `low` - direct render, pixel ratio ≤ 1, no bloom/grade
- `medium` - bloom composer, pixel ratio ≤ 1.5
- `high` - bloom + grade, pixel ratio ≤ 2, grain disabled under reduced motion
- `auto` - resolves to medium; the governor steps down under sustained load

Related work already in the tree: distance LOD and streaming (`lod.ts`,
`worldStreaming.ts`), cloth budgets/frame skipping (`clothSimulation.ts`), a
per-frame perf governor (`realism.ts`), update stride per tier, and scene
quality selection in `rendererPipeline.ts`.

### Gateway metrics (new)

`GET /metrics` on the gateway exposes Prometheus text:

- `orvyne_http_requests_total{method,path,status}`
- `orvyne_http_request_duration_seconds{method,path}` (histogram)
- `orvyne_downstream_requests_total{service,status}`
- `orvyne_downstream_request_duration_seconds{service}` (histogram)
- `orvyne_feature_frozen_total{feature}`

Every gateway request now carries `X-Request-Id` (accepted from the caller when
safe, otherwise generated) and downstream adapters forward it, so a slow request
can be followed across BATISSE/WYA/TryOn/VELARIS logs. Metrics are in-process and
reset on restart; scrape each worker or run one gateway process.

## Measured this pass

| Check | Result |
|---|---|
| Backend unit tests | Targeted subset run (`test_integration.py`: 34 passed) before the full-suite verification; see the implementation status for the dated full count. |
| Frontend render/bundle numbers | **Not measured in this pass.** A parallel frontend test process was active in the workspace during review, so no clean FPS/draw-call sample was taken. |
| Bundle size | **Not measured.** |

The numbers above are correctness checks, not performance measurements. Do not
read them as an FPS or latency result.

## How to measure

```bash
# Frontend: run the Playwright harness that prints renderer samples
cd ar-vr/frontend
npx playwright test tests/e2e/game-slice-limits.spec.ts

# Frontend unit checks for the budget math
npx vitest run src/game/avatar/avatarConsistency.test.ts src/lib/realism.test.ts

# Bundle
npm run build && du -sh dist

# Gateway: scrape metrics while exercising the app
curl -s http://127.0.0.1:8001/metrics | grep orvyne_http_request_duration_seconds

# Gateway latency smoke (any load generator works)
hey -n 200 -c 10 http://127.0.0.1:8001/api/health
```

Example PromQL once a scraper exists:

```promql
histogram_quantile(0.95, rate(orvyne_http_request_duration_seconds_bucket[5m]))
sum by (service) (rate(orvyne_downstream_requests_total{status!~"2.."}[5m]))
```

## Known gaps

- No CI performance gate: the budgets judge a sample but nothing fails a build on
  a regression.
- No bundle-size budget or tracked baseline.
- Metrics are per-process in-memory with no exporter/aggregation, and there is no
  distributed tracing backend (request ids only).
- Downstream metrics cover calls made through the shared adapter hooks; direct
  one-off HTTP clients are only partially instrumented.
- The 3D client's FPS/draw-call numbers depend on the machine, GPU and
  browser; the low-end budget is a target, not yet a verified floor on a named
  device.
