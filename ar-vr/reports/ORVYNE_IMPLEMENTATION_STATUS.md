# ORVYNE Implementation Status

**Environment**: local workspace, Python 3.14.4, Node 22.22.1, Chrome + Playwright 1.65.1, gateway :8001, frontend :5173, BATISSE :9001, WYA :9002, TryOn :9003, VELARIS :9004
**Last verification in this workspace**: 2026-12-10 (Phase 2)
**Repository**: local monorepo only; no remote services, deployments or GitHub operations.

This is the project-wide status index. Detailed evidence lives in the reports below; where counts disagree, the newest dated report wins.

| Report | Purpose |
|---|---|
| `ORVYNE_PHASE2_FEATURE_ROADMAP.md` | Phase 2 plan: prior outcome, new features, priorities, dependencies, acceptance criteria |
| `ORVYNE_PHASE2_IMPLEMENTATION.md` | What Phase 2 built, changed and verified |
| `ORVYNE_NEW_FEATURE_ROADMAP.md` | Phase 1 plan |
| `ORVYNE_NEW_FEATURE_IMPLEMENTATION.md` | Phase 1 implementation (Luna identity, follow, summon, continuity) |
| `ORVYNE_MASTER_ACCEPTANCE.md` | Weighted acceptance matrix (earlier full regression) |
| `ORVYNE_AUTONOMOUS_PROGRESS.md` | Task progress of the earlier sprint |
| `IMPLEMENTATION_MATRIX.md` | Subsystem audit updated with later evidence |

---

## Verified checks (Phase 2, 2026-12-10)

| Check | Result |
|---|---|
| Gateway pytest (excluding the two WebSocket deadlock files) | **422 passed, 8 skipped, 0 failed** (34.8 s) |
| Frontend Vitest | **338 passed in 47 files** |
| TypeScript `tsc --noEmit` | **passed** |
| Production build | **passed** (326 ms) |
| Playwright `luna-chat` + `luna-companion` + `pets` + `luna-reminders` | **18 passed** (2.3 min) |
| Playwright `pets.spec.ts` with a 3D-running no-page-error assertion | **2 passed** |

Commands:

```bash
cd ar-vr && PYTHONPATH=backend python3 -m pytest -q --ignore=tests/test_presence.py --ignore=tests/test_home_visit_access.py
cd ar-vr/frontend && npm test && npx tsc --noEmit && npm run build
cd ar-vr/frontend && PLAYWRIGHT_CHANNEL=chrome npx playwright test --workers=2
```

## Not re-run in this session

- The full Playwright suite (targeted specs were run).
- FPS/memory profiling and LOD work.
- Live WYA/TryOn/VELARIS generation beyond health checks and the flows the targeted specs exercise.

## New in Phase 2

- **Virtual pet ecosystem**: persistent pets per user, real-time need decay, care actions with server-validated cooldowns, 3D pets that wander/follow/rest in the home, pet furniture, Luna tools for pet and reminder context.
- **Luna reminders**: natural-language "remind me" parsing, per-user persistence, due announcements through Luna's speech/bubble, reminder list with complete/delete.

## Known gaps and limitations

1. **WebSocket pytest deadlock** in `test_presence.py` and `test_home_visit_access.py` (Starlette `TestClient` nested connections); product sockets were previously verified against uvicorn.
2. **Downstream live services** are required for WYA/TryOn/VELARIS generation; the gateway reports `degraded` rather than faking results.
3. **TryOn** is image-based + parametric 3D garment fitting, not cloth simulation. **VELARIS** uses deterministic mesh fallbacks when trained models are absent.
4. **Multiplayer** is partial: mall-scoped presence, friends/visits with revocation, chat/emotes and shared activities exist; remote Luna/pets, home movement sync and shared editing do not.
5. **Pets** are owner-only in 3D, needs decay on read (no worker), and care is free (cooldown-limited).
6. **Reminders** are announced only while the tab is open, once per client session.
7. **Performance** is unmeasured (no FPS/memory budget) and there is no geometry LOD.
8. **PresenceHub** is single-process (needs a broker to scale horizontally).
9. **Luna follow** is collider-aware steering with recovery, not full navmesh pathfinding; only the local owner's robot is rendered.

## Subsystem status summary

| Area | Status |
|---|---|
| Auth, per-user isolation, security | Working, server-authoritative, tested |
| Homes (BATISSE), furniture, collections | Working, persisted |
| World navigation, collision, city, mall | Working |
| Avatar, wardrobe, TryOn, VELARIS | Working with downstream-service caveats |
| Luna identity, customisation, movement | Working (Phase 1); reminders added in Phase 2 |
| Pets | Working (Phase 2); owner-only 3D |
| Luna chat/memory/proactive/tools | Working with explicit mock/live modes; tools now expose pets and reminders |
| Multiplayer and social | Partial |
| Performance and full browser regression | Open |
