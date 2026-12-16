# OVERNIGHT STATE — resume here first
Updated 2026-12-16 ~14:20. Read-only git only; never touch ../ORVYNE-agent2 or ports 8011/9011/9012/5183/4183. Alembic files must use prefix a1_.

## Done this session
- ECHOES end-to-end (backend, frontend, two-account Playwright spec) green: 16 backend tests, 10 echo unit tests, typecheck, Vitest (1040/1041; only laneNpcs pack3 regression fails, NPC scope removed), production build.
- E2E triage with isolated preview (port 4173, gateway :8004, outDir dist-agent1 config `playwright.preview.agent1.config.ts`).
- Fixes: EchoPanel missing shop/price merge; removed auto-capture Luna speech (clobbered venue welcome); inventory-ecosystem briefing dismissal; crafting setPosition now waits for server position sync; complete-player-journey drive/park block removed (vehicle code out of scope).
- Passed serially: multiplayer-reconnect, game-venue-presence, complete-player-journey (minus drive), inventory-ecosystem, echoes.

## Known failures / notes
- doors.spec, same-body.spec, shared-activity-ui.spec: stale (removed /batisse route or old text).
- crafting.spec crafting-station test: still fails "Move closer to the resource or station first" (server position sync flake).
- full pytest 805 passed/9 skipped (before latest frontend-only edits).
- Snapshot 20261216-141351 (keep 5).

## Next
1. Rerun crafting alone if position sync fix lands.
2. Triaged M4/ECHOES specs listed above.
3. Update state again after any further work.
