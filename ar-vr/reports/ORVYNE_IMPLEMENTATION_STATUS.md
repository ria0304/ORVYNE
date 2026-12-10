# ORVYNE Implementation Status

**Environment**: local workspace, Python 3.14.4, Node 22.22.1, Chrome + Playwright 1.65.1, gateway :8001, frontend :5173, BATISSE :9001, WYA :9002, TryOn :9003, VELARIS :9004
**Last full verification in this workspace**: 2026-12-10
**Repository**: local monorepo only; no remote services, no deployments, no GitHub operations.

This is the project-wide status index. Detailed evidence lives in the reports below; where counts disagree, the newest dated report wins.

| Report | Purpose |
|---|---|
| `ORVYNE_NEW_FEATURE_ROADMAP.md` | Prioritised feature plan with dependencies and acceptance criteria |
| `ORVYNE_NEW_FEATURE_IMPLEMENTATION.md` | What this iteration implemented, changed and verified |
| `ORVYNE_MASTER_ACCEPTANCE.md` | Weighted acceptance matrix (last full regression sprint) |
| `ORVYNE_AUTONOMOUS_PROGRESS.md` | Task-by-task progress of the previous sprint |
| `IMPLEMENTATION_MATRIX.md` | Static audit of every subsystem, updated with later evidence |

---

## Verified checks (2026-12-10)

| Check | Result |
|---|---|
| Gateway pytest (excluding the two WebSocket deadlock files) | **392 passed, 8 skipped, 0 failed** |
| Frontend Vitest | **313 passed in 44 files** |
| TypeScript `tsc --noEmit` | **passed** |
| Production build | **passed** (352 ms; BatissePage 426.62 kB / gzip 128.87 kB) |
| Playwright `luna-chat.spec.ts` | **12 passed** |
| Playwright `world-controls.spec.ts` + `orvyne-journeys.spec.ts` | **22 passed** |
| Playwright `interaction-systems.spec.ts` tests 7–8 | **2 passed** |
| Playwright `luna-companion.spec.ts` (new) | **3 passed** |

Commands:

```bash
cd ar-vr && PYTHONPATH=backend python3 -m pytest -q --ignore=tests/test_presence.py --ignore=tests/test_home_visit_access.py
cd ar-vr/frontend && npm test && npx tsc --noEmit && npm run build
cd ar-vr/frontend && PLAYWRIGHT_CHANNEL=chrome npx playwright test --workers=2
```

## Not re-run in this session

- The full Playwright suite (targeted specs above were run instead).
- FPS/memory profiling and LOD work.
- Live WYA/TryOn/VELARIS generation beyond the health checks and the flows the targeted specs exercise.

## Known gaps and limitations

1. **WebSocket pytest deadlock** in `test_presence.py` and `test_home_visit_access.py` (Starlette `TestClient` nested connections). Product sockets were previously verified against uvicorn; the files are excluded rather than silently passing.
2. **Downstream live services** are required for WYA/TryOn/VELARIS generation; the gateway reports `degraded` when they are unavailable instead of faking results.
3. **TryOn** is image-based + parametric 3D garment fitting, not cloth simulation. **VELARIS** uses deterministic mesh fallbacks when trained ML models are absent.
4. **Multiplayer** is partial: mall-scoped presence, friends/visits with revocation, chat/emotes and shared activities exist; remote Luna companions, home movement sync and full shared editing do not.
5. **Performance** is unmeasured (no FPS/memory budget) and there is no geometry LOD.
6. **PresenceHub** is single-process (needs a broker to scale horizontally).
7. **Luna follow** is collider-aware steering with recovery, not full navmesh pathfinding; themes are palette presets, and only the local owner's robot is rendered.

## Subsystem status summary

| Area | Status |
|---|---|
| Auth, per-user isolation, security | Working, server-authoritative, tested |
| Homes (BATISSE), furniture, collections | Working, persisted |
| World navigation, collision, city, mall | Working |
| Avatar, wardrobe, TryOn, VELARIS | Working with downstream-service caveats |
| Luna identity and customisation | **New this session**: one persistent companion per user |
| Luna movement | **Improved this session**: avoidance, recovery, summon |
| Luna chat/memory/proactive/tools | Working with explicit mock/live modes |
| Multiplayer and social | Partial |
| Performance and full browser regression | Open |
