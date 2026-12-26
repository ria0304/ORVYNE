# Gateway operations: scope, observability and capability reporting

This page documents the product-scope flags, request correlation, metrics and
capability matrix added to the gateway under `ar-vr/`.

## Product scope: four loops first

The four loops that make ORVYNE a game are named in
`ar-vr/backend/app/feature_flags.py`:

| Loop | Key | Route prefixes |
|---|---|---|
| Walk the Lane | `walk_lane` | `/api/world`, `/api/presence`, `/api/navigation` |
| Enter a venue | `enter_venue` | `/api/room`, `/api/npcs`, `/api/npc-depth` |
| Try outfits | `try_outfits` | `/api/wardrobe`, `/api/tryon`, `/api/inventory` |
| Talk to Luna | `talk_luna` | `/api/luna` |

Everything else (crafting, pets, careers, communities, marketplace, stories,
echoes, social, creator studio, vehicles, economy/mall, albums, memories,
commissions, AI agents, moderation, avatar creation, home build, jewellery) is a
**frozen surface**: still present, still tested, switchable without deleting it.

### Profiles and overrides

1. `ORVYNE_FEATURE_PROFILE=core|full` - default `full` in development/test and
   `core` elsewhere.
2. `ORVYNE_FEATURE_<KEY>=on|off` - per-feature override, e.g.
   `ORVYNE_FEATURE_CRAFTING=off` or `ORVYNE_FEATURE_PETS=on`.

### Enforcement

Enforcement is opt-in so the existing suite keeps exercising every feature:

```bash
ORVYNE_ENFORCE_FEATURE_FLAGS=true ORVYNE_FEATURE_PROFILE=core \
  uvicorn app.main:app --port 8001
```

A request to a frozen prefix then answers `404` with an explicit body:

```json
{"detail": "Feature 'crafting' is frozen by the current product scope",
 "feature": "crafting", "request_id": "..."}
```

Auth, health and paths that match no feature stay available.

## Request correlation and structured logging

`ar-vr/backend/app/request_context.py` owns two context variables carried across
`await` boundaries:

- `request_id_var` - set by the HTTP middleware from a safe inbound
  `X-Request-Id` (≤ 64 chars, `[A-Za-z0-9_-]`) or a generated id. It is echoed on
  the response and forwarded by every downstream adapter (`X-Request-Id`).
- `client_ip_var` - browser address, forwarded as `X-Forwarded-For`.

Logs include the request id. Format selection:

```bash
ORVYNE_LOG_FORMAT=json     # one JSON object per line (default outside development)
ORVYNE_LOG_FORMAT=plain    # human-readable line (default in development)
ORVYNE_LOG_LEVEL=INFO
```

Example JSON line:

```json
{"ts":"2026-12-18T16:00:00.000Z","level":"INFO","logger":"app.main",
 "message":"[abc123] GET /api/health → 200 (12.4ms)","request_id":"abc123",
 "method":"GET","path":"/api/health","status":200,"duration_ms":12.4}
```

## Metrics

`GET /metrics` returns Prometheus text (no extra dependency):

| Metric | Type | Labels |
|---|---|---|
| `orvyne_http_requests_total` | counter | `method`, `path`, `status` |
| `orvyne_http_request_duration_seconds` | histogram | `method`, `path` |
| `orvyne_downstream_requests_total` | counter | `service`, `status` |
| `orvyne_downstream_request_duration_seconds` | histogram | `service` |
| `orvyne_feature_frozen_total` | counter | `feature` |
| `orvyne_job_queue_pending` | gauge | - |
| `orvyne_presence_outbox_backlog` | gauge | - |
| `orvyne_presence_dead_letter_events` | gauge | - |

`path` uses the route template (e.g. `/api/pets/{pet_id}`), not raw URLs, to cap
cardinality. Metrics are per process and reset on restart. Queue and presence gauges are
refreshed by the job worker and presence bridge on each cycle.

### Probes and load smoke

- `GET /livez` - process liveness (always 200 once the server answers).
- `GET /readyz` - readiness gate on the coordination database only; downstream
  wardrobe/try-on services are reported by `/api/health` and do not evict a
  healthy gateway from rotation.
- `python ar-vr/scripts/load_test.py --base-url http://127.0.0.1:8001 --path /api/health --requests 100 --concurrency 10 --p95-ms 500`
  runs a bounded concurrent load smoke, prints status counts and p50/p95/p99
  latency JSON, and exits non-zero when error-rate or p95 thresholds fail. CI
  runs it against a migrated PostgreSQL + Redis stack in the
  `production-validation` job.

## Capability matrix

`GET /api/capabilities` returns a matrix generated from code and configuration:
adapter modules, configured Luna mode, model-readiness probes, presence
transport status and the feature scope. Statuses are `real`, `mock` or
`unavailable`; live service reachability is a separate question answered by
`/api/health`.

Regenerate the committed report after changing capabilities or flags:

```bash
python ar-vr/scripts/capability_matrix.py
# writes report/CAPABILITY_MATRIX.md and report/CAPABILITY_MATRIX.json
```
