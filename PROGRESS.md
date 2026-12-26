# PROGRESS

## Log
- Phase 0.1 (repair): Restored duplicate `finances` Column in `ar-vr/backend/app/models/npc_life.py` and removed junk `validate_wallet_balance` block in `ar-vr/backend/app/npc/runtime.py`. Restored `validate_partnership` string returns in `ar-vr/backend/app/npc/families.py` to match tuple contract. Kept `world/civilization.py` dict-handling fix (prevents `AttributeError` when districts arrive as dict payloads) — reverting it broke combined simulation runs; documented as intentional bug-fix retention.
- Phase 0.2 (scoring): Restored `score_outfit` weights to theme .35 / harmony .25 / occasion .20 / originality .20; star thresholds to 3★ >=78, 2★ >=55. Removed fabric/silhouette/weather/taste axes and breakdown keys.
- Phase 0.3 (harmony): Each colour maps to exactly one hue group (warm/cool/neutral via `hue_group()`); harmony = 92 (1 group) / 74 (2) / 50 (3). Four warm starter colours (#C68B59,#5A3E2B,#8B5E3C,#D9B99B) → 1 group → 92. VERIFIED by unit check.
- Phase 0.4 (tests): ran targeted backend + frontend tests.
- Phase 1 (playable brief, code): Mission payload includes `time_limit_seconds` (180s default) (`ar-vr/backend/app/game/missions.py`, `engine._mission_payload`). `complete_mission` returns `client_reaction` (giver line/mood/stars) for first score and replay (`ar-vr/backend/app/game/engine.py`). Frontend: MissionBriefing shows client request + dress code + present-at location + timer (`screens/Screens.tsx`). Timer starts/persists per accepted mission in localStorage (`state/mission.ts` load/saveMissionTimer) and is shown in HUD + Challenge drawer (`OrvyneGame.tsx`, `ui/Hud.tsx`, `ui/Drawers.tsx`). Presenting at stage: HUD shows a touch/click "P · Present look" CTA when at mission spot with a look (`Hud.tsx`), keyboard `P` opens Challenge at spot (`OrvyneGame.tsx`), Challenge submit still enforces at-spot distance (`runtime.submitMission`). Runway reveal: submit triggers a ~1.8s reveal camera mode before scoring (`OrvyneGame.tsx` revealMode -> WorldCanvas mode `reveal`), then score breakdown + client reaction + rewards render in Challenge drawer (`Drawers.tsx`). Reward/client reaction surfaced (`net/gameApi.ts`, `runtime/gameRuntime.ts`, `state/types.ts`). Save/reload: mission progress/score server-persisted; timer persisted locally; outfit saved server-side via confirmLook; local resume position/camera persisted (`settings.ts`).

## Status
- Phase 0.1: VERIFIED — `tests/test_npc_society.py` 59/59 passed (TMPDIR=/var/tmp).
- Phase 0.2: VERIFIED — `tests/test_game_pack5.py` 4/4 passed (breakdown keys updated to {theme,harmony,occasion,originality} per spec). `tests/test_game_pack3.py` 7/7 passed. `tests/test_style_features.py` 17/17 passed.
- Phase 0.3: VERIFIED — manual scoring check: WARM_LOOK harmony=92, total=96, 3★.
- Phase 0.4: PARTIALLY VERIFIED — frontend vitest 162 files / 1249 tests passed; backend targeted suites passed (game_pack3/5/style + npc_society + durable/sim recovery/invariant fixes = 109 passed in combined batch). Full `pytest tests/` not completed in session (baseline env/order issues). Fixed 2 exposed failures: `memory.remember` tolerant of missing personality / `remember_event` tolerant of day=None (pre-existing crash in NPC talk path); corrected `test_invariant_fixes` venue id to real public destination.
- Phase 1: PARTIALLY VERIFIED — code+build pass (`npm run build` ok, `tsc --noEmit` clean). NOT TESTED end-to-end in browser/device; touch verified only by code path (button/CTA present) not on real device; "walk to stage" is proximity-gated + HUD present CTA (no dedicated stage prop/animation).
- Phase 2-7: NOT STARTED.

## Next
- Phase 2: Luna-guided first 15 minutes (home, wardrobe, first client, first reward, first unlock) with in-game guidance only.
- Then Phase 3 feel, Phase 4 variety/progression, Phase 5 menu/places, Phase 6 characters/world, Phase 7 stability.
