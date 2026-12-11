# ORVYNE Implementation Status

**Environment**: local workspace, Python 3.14.4, Node 22.22.1, Chrome + Playwright 1.65.1, gateway :8001, frontend :5173, BATISSE :9001, WYA :9002, TryOn :9003, VELARIS :9004
**Last verification in this workspace**: 2026-12-10 (Phase 4)
**Repository**: local monorepo only; no remote services, deployments or GitHub operations.

This is the project-wide status index. Detailed evidence lives in the reports below; where counts disagree, the newest dated report wins.

| Report | Purpose |
|---|---|
| `ORVYNE_PHASE4_FEATURE_ROADMAP.md` | Phase 4 plan, dependency map, acceptance criteria |
| `ORVYNE_PHASE4_IMPLEMENTATION.md` | What Phase 4 built, changed, secured and verified |
| `ORVYNE_PHASE3_FEATURE_ROADMAP.md` / `ORVYNE_PHASE3_IMPLEMENTATION.md` | Phase 3 (living NPCs, memories timeline, agents) |
| `ORVYNE_PHASE2_FEATURE_ROADMAP.md` / `ORVYNE_PHASE2_IMPLEMENTATION.md` | Phase 2 (pets, Luna reminders) |
| `ORVYNE_NEW_FEATURE_ROADMAP.md` / `ORVYNE_NEW_FEATURE_IMPLEMENTATION.md` | Phase 1 (Luna identity, follow, summon, continuity) |
| `ORVYNE_MASTER_ACCEPTANCE.md` | Weighted acceptance matrix (earlier full regression) |
| `ORVYNE_AUTONOMOUS_PROGRESS.md` | Task progress of an earlier sprint |
| `IMPLEMENTATION_MATRIX.md` | Subsystem audit updated with later evidence |

---

## Verified checks (Phase 4, 2026-12-10)

| Check | Result |
|---|---|
| Gateway pytest (excluding the two WebSocket deadlock files) | **486 passed, 8 skipped, 0 failed** (41.1 s) |
| Frontend Vitest | **372 passed in 53 files** |
| TypeScript `tsc --noEmit` | **passed** |
| Production build | **passed** (354 ms) |
| Playwright `luna-chat` (incl. `briefing`) | **13 passed** |
| Playwright: communities, careers, agents, memories, pets, luna-reminders, luna-companion | **10 passed** (59.4 s) |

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

## Cumulative product capabilities

- **Identity & home**: ORVYNE accounts with JWT isolation, BATISSE floor plans to walkable homes, furniture, collections, captures, mall wallet/ledger, vehicles, day/night/weather/seasons.
- **Companions**: one persistent, customisable Luna per user (follow, avoidance, recovery, summon, in-world speech); up to two persistent pets with needs, care and 3D behaviour; Luna reminders and a cross-system daily briefing.
- **Intelligence**: Luna chat with explicit mock/live modes, memory with opt-out, proactive suggestions, living NPCs with personas and per-user relationship memory, and coordinated fashion/architecture/jewellery/world/organisation agents.
- **Society**: friends, invitations, permissioned home visits with revocation, presence, chat/emotes, mall activities, and persistent communities with roles, privacy, moderation and a shared wall.
- **Progression**: five mastery pillars plus six career tracks and skills driven by real activity, with idempotent in-world credit and XP rewards.
- **Continuity**: unified ORVYNE Memories timeline across six source systems with filters, pagination and bounded favourites.

## Known gaps and limitations

1. **WebSocket pytest deadlock** in `test_presence.py` and `test_home_visit_access.py` (Starlette `TestClient` nested connections); product sockets were previously verified against uvicorn.
2. **Downstream live services** are required for WYA/TryOn/VELARIS generation; the gateway reports `degraded` rather than faking results.
3. **TryOn** is image-based + parametric 3D fitting, not cloth simulation. **VELARIS** uses deterministic fallbacks when trained models are absent.
4. **Multiplayer** is partial: mall presence, friends/visits, chat/emotes and shared mall activities exist; remote Luna/pets, home movement sync and shared editing do not.
5. **Communities** have one wall (no threads) and no community-level report queue; the global moderation queue handles reports. Invitations from the UI are friend-only.
6. **Careers** have two templates per track and small rewards; reputation is displayed but has no economic effect yet.
7. **Luna briefing** is on demand (no push) and has no events section because events are not built.
8. **NPC dialogue** is persona-composed, not LLM-generated; NPC-to-NPC relationships are static notes.
9. **Agents** are deterministic read-only advisers; live model orchestration is unverified.
10. **Companions/pets** are owner-only in 3D; pet needs decay on read; reminders are announced only while the tab is open.
11. **Performance** is unmeasured (no FPS/memory budget) and there is no geometry LOD.
12. **PresenceHub** is single-process (needs a broker to scale horizontally).
13. **Luna follow** is collider-aware steering with recovery, not full navmesh pathfinding.
