# SESSION STATE — resume here first

Updated 2026-12-16. Rules: no GitHub, no git mutations (read-only git). Leave changes uncommitted. Snapshots in ../orvyne-snapshots (keep 5). Do not touch sibling checkouts; use env-configured non-default ports for parallel servers. Alembic revision files use descriptive names.

## Current milestone
M5 ECHOES implemented end-to-end (backend + frontend + tests). Moving to full Playwright triage (M0/M4 regression), then M1/M2/M3/M7/M8.

## Done (this session)
- ECHOES backend: models_echoes.py (settings/echoes/inspections/rewards), echoes.py (36 anchors, server-resolved outfit, rate limit/dedupe/retention, anonymity, blocklist+mute, forget, report, inspects+cosmetic reward once, deterministic district trends, nearby, inspirations), routes_echoes.py mounted in main; models in database.
- ECHOES frontend: world/echoes.ts (capped/LOD/fade ghost layer, marker fallback, reduced motion, sampler), net/echoesApi.ts, gateway.echoes, WorldCanvas echo rendering + interact priority, OrvyneGame auto-lingering capture + inspect panel + privacy controls (opt-out/home/reduced motion/forget), EchoPanel UI.
- Book of Fate epilogue now reports real echo inspirations (no chapter-order change).
- Tests green: backend tests/test_echoes.py 16 passed; full pytest 805 passed/9 skipped; Vitest 132 files/1016 passed; tsc pass; production build pass; two-account Playwright echoes.spec.ts pass (preview, gateway :8004).
- Snapshot 20261216-124815.

## Next 5 items
1. Run full Playwright suite (preview config, isolated gateway :8004) and triage failures root-cause (stale-shell specs vs real bugs).
2. Fix real regressions without loosening assertions; update stale specs only to current-shell entry semantics preserving product assertions.
3. M2 onboarding/mission + First Day bot legs (skip vehicle step if vehicle-owned failures).
4. M3 shared wardrobe state across WYA/TryOn/VELARIS (verify existing tests; fix gaps).
5. M4 two-account presence/home-visit/shared activity/reconnect specs x3; M7 publish-and-visit; M8 audio/lighting/settings/loading + error states.

## Known failures / notes
- Full pytest 805 passed/9 skipped. Vitest/tsc/build green.
- Prior session: ~25 legacy specs seeded `/batisse` expecting removed shell; current-shell entry = helpers.enterWorld.
- Concurrent sessions own ports 8001/8003/5173/9001/9002; start my own isolated gateway on free ports (used 8004) and never kill others.
- ECHOES trend endpoint: GET /api/echoes/trends returns {day_index, districts{vector}, lane_mood, most_active_district}; stable server fn echoes.district_trends(db, day_index).
- Vehicle, NPC-depth, avatar-rig and perf scopes live in the merged tree (see backend/app/npc_depth.py, backend/app/vehicle_rules.py, frontend/src/game/world/perfBudget.ts and their specs). First Day drive step is smoke-only/skippable.

## Commands
- Backend: from ar-vr `timeout 1200 env PYTHONPATH=backend python3 -m pytest -q` (runs ~4.5 min; log to logs/).
- Vitest: from ar-vr/frontend `npm test`; tsc `npm run typecheck`; build `VITE_API_URL=http://127.0.0.1:8004 npm run build`.
- Playwright preview: from ar-vr/frontend `ORVYNE_E2E_GATEWAY_PORT=8004 E2E_GATEWAY=http://127.0.0.1:8004 npx playwright test -c playwright.preview.config.ts ... --workers=1`.

## PIDs I started
- none persistent (pytest/builds finished; killed duplicate pytest 549029/55424x).
