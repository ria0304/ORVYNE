# ORVYNE Implementation Status

**Environment**: local workspace, Python 3.14.4, Node 22.22.1, Chrome + Playwright 1.65.1, gateway :8001, frontend :5173, BATISSE :9001, WYA :9002, TryOn :9003, VELARIS :9004
**Last verification in this workspace**: 2026-12-11 (Phase 6)
**Repository**: local monorepo only; no remote services, deployments or GitHub operations.

This is the project-wide status index. Detailed evidence lives in the reports below; where counts disagree, the newest dated report wins.

| Report | Purpose |
|---|---|
| `ORVYNE_PHASE6_FEATURE_ROADMAP.md` | Phase 6 dependency-aware roadmap, acceptance criteria, Phase 7 recommendations |
| `ORVYNE_PHASE6_IMPLEMENTATION.md` | What Phase 6 built, changed, secured and verified |
| `ORVYNE_PHASE4_FEATURE_ROADMAP.md` | Phase 4 plan, dependency map, acceptance criteria |
| `ORVYNE_PHASE4_IMPLEMENTATION.md` | What Phase 4 built, changed, secured and verified |
| `ORVYNE_PHASE3_FEATURE_ROADMAP.md` / `ORVYNE_PHASE3_IMPLEMENTATION.md` | Phase 3 (living NPCs, memories timeline, agents) |
| `ORVYNE_PHASE2_FEATURE_ROADMAP.md` / `ORVYNE_PHASE2_IMPLEMENTATION.md` | Phase 2 (pets, Luna reminders) |
| `ORVYNE_NEW_FEATURE_ROADMAP.md` / `ORVYNE_NEW_FEATURE_IMPLEMENTATION.md` | Phase 1 (Luna identity, follow, summon, continuity) |
| `ORVYNE_MASTER_ACCEPTANCE.md` | Weighted acceptance matrix (earlier full regression) |
| `ORVYNE_AUTONOMOUS_PROGRESS.md` | Task progress of an earlier sprint |
| `IMPLEMENTATION_MATRIX.md` | Subsystem audit updated with later evidence |

> No Phase 5 report exists in this workspace; the index previously stopped at Phase 4. Phase 6 builds on the Phase 4 verified baseline and the current code.

---

## Verified checks (Phase 6, 2026-12-11)

| Check | Result |
|---|---|
| Gateway pytest (excluding the two WebSocket deadlock files) | **524 passed, 9 skipped, 0 failed** (120.4 s) |
| Frontend Vitest | **406 passed in 57 files** |
| TypeScript `tsc --noEmit` | **passed** |
| Production build | **passed** (1.53 s) |
| Playwright Studio journey (`studio.spec.ts`) | **1 passed** |
| Playwright in-world objects (`world-objects.spec.ts`) | **1 passed** |
| Playwright world-controls regression (`world-controls.spec.ts`) | **14 passed** |

Commands:

```bash
cd ar-vr && PYTHONPATH=backend python3 -m pytest -q --ignore=tests/test_presence.py --ignore=tests/test_home_visit_access.py
cd ar-vr/frontend && npm test && npx tsc --noEmit && npm run build
cd ar-vr/frontend && PLAYWRIGHT_CHANNEL=chrome npx playwright test --workers=2
```

## Not re-run in this session

- The full Playwright suite (only Studio, world-objects and world-controls were run).
- The flaky WYA wardrobe browser journey (`interaction-systems.spec.ts:578`).
- FPS/memory profiling of the expanded world.
- Live WYA/TryOn/VELARIS generation beyond health checks; the AI experience live model path was not exercised.
- Manual multi-process presence verification beyond the automated cross-process tests.

## Cumulative product capabilities

- **Identity & home**: ORVYNE accounts with JWT isolation, BATISSE floor plans to walkable homes, furniture, collections, captures, mall wallet/ledger, vehicles, day/night/weather/seasons.
- **Companions**: one persistent, customisable Luna per user (follow, avoidance, recovery, summon, in-world speech); up to two persistent pets with needs, care and 3D behaviour; Luna reminders and a cross-system daily briefing.
- **Intelligence**: Luna chat with explicit mock/live modes, memory with opt-out, proactive suggestions, living NPCs with personas and per-user relationship memory, and coordinated fashion/architecture/jewellery/world/organisation agents.
- **Society**: friends, invitations, permissioned home visits with revocation, presence, chat/emotes, mall activities, and persistent communities with roles, privacy, moderation and a shared wall.
- **Progression**: five mastery pillars plus six career tracks and skills driven by real activity, with idempotent in-world credit and XP rewards.
- **Continuity**: unified ORVYNE Memories timeline across six source systems with filters, pagination and bounded favourites.
- **Phase 6 creation & experience layer**: persistent interactive world objects; 23-destination discovery catalogue; user-generated environment/building/object documents with immutable versions, collaborators, grouping and an editor core; virtual-credit marketplace with moderation, wishlists, ratings, reviews, ownership records, blocking and content reports; four optional replayable stories with achievements; private/friends/public photo albums over existing captures; honest AI experience generation boundary.

## Known gaps and limitations

1. **VELARIS ML classifiers and CatVTON** are blocked by missing trained checkpoints, dataset fixtures, model dependencies, CatVTON weights and optional API credentials.
2. **Photorealistic avatars** are blocked by the absence of a compatible trained reconstruction model and required data.
3. **Distributed presence**: automated cross-process tests passed this session (including a test that starts two real gateway processes), but manual verification is still outstanding and `PresenceHub` remains single-process without a broker for horizontal scale.
4. **Remote Luna and pet companions** still require correct companion state in the distributed presence protocol; not verified.
5. **WYA wardrobe browser journey**: the flaky `interaction-systems.spec.ts:578` journey remains tracked until repeatable browser-test success is demonstrated.
6. **WebSocket pytest deadlock** in `test_presence.py` and `test_home_visit_access.py` (Starlette `TestClient` nested connections); both files were excluded. Product sockets were previously verified against uvicorn.
7. **Downstream live services** are required for WYA/TryOn/VELARIS generation; the gateway reports `degraded` rather than faking results.
8. **TryOn** is image-based + parametric 3D fitting, not cloth simulation. **VELARIS** uses deterministic fallbacks when trained models are absent.
9. **Multiplayer** is partial: mall presence, friends/visits, chat/emotes and shared mall activities exist; remote Luna/pets, home movement sync and shared editing do not.
10. **Phase 6 3D scenes**: the destination catalogue is not yet bound to new 3D venues; the editor has no Three.js viewport; marketplace previews are metadata; stories have no 3D triggers; streaming/LOD policy is not yet wired into the renderer.
11. **AI experience generation** live path is unverified; in mock mode it correctly returns an explicit 503 blocker.
12. **Communities** have one wall (no threads) and no community-level report queue; the global moderation queue handles reports. Invitations from the UI are friend-only.
13. **Careers** have two templates per track and small rewards; reputation is displayed but has no economic effect yet.
14. **Luna briefing** is on demand (no push) and has no events section because events are not built.
15. **NPC dialogue** is persona-composed, not LLM-generated; NPC-to-NPC relationships are static notes.
16. **Agents** are deterministic read-only advisers; live model orchestration is unverified.
17. **Companions/pets** are owner-only in 3D; pet needs decay on read; reminders are announced only while the tab is open.
18. **Performance** has no FPS/memory budget and no geometry LOD in the renderer; Phase 6 added the streaming policy module only.
19. **Luna follow** is collider-aware steering with recovery, not full navmesh pathfinding.
20. **Cross-platform**: responsive desktop/mobile-browser layout exists, but touch gestures and controller support are not implemented.
