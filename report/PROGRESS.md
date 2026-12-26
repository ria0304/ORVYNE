# PROGRESS

## Log
- Phase 0.1 (repair): Restored duplicate `finances` Column in `ar-vr/backend/app/models/npc_life.py` and removed junk `validate_wallet_balance` block in `ar-vr/backend/app/npc/runtime.py`. Restored `validate_partnership` string returns in `ar-vr/backend/app/npc/families.py` to match tuple contract. Kept `world/civilization.py` dict-handling fix (prevents `AttributeError` when districts arrive as dict payloads) — reverting it broke combined simulation runs; documented as intentional bug-fix retention.
- Phase 0.2 (scoring): Restored `score_outfit` weights to theme .35 / harmony .25 / occasion .20 / originality .20; star thresholds to 3★ >=78, 2★ >=55. Removed fabric/silhouette/weather/taste axes and breakdown keys.
- Phase 0.3 (harmony): Each colour maps to exactly one hue group (warm/cool/neutral via `hue_group()`); harmony = 92 (1 group) / 74 (2) / 50 (3). Four warm starter colours (#C68B59,#5A3E2B,#8B5E3C,#D9B99B) → 1 group → 92. VERIFIED by unit check.
- Phase 0.4 (tests): ran targeted backend tests.

## Status
- Phase 0.1: VERIFIED — `tests/test_npc_society.py` 59/59 passed (TMPDIR=/var/tmp).
- Phase 0.2: VERIFIED — `tests/test_game_pack5.py` 4/4 passed after updating expected breakdown keys to {theme,harmony,occasion,originality} (behaviour change required by spec: fabric/silhouette/weather/taste removed). `tests/test_game_pack3.py` 7/7 passed. `tests/test_style_features.py` 17/17 passed.
- Phase 0.3: VERIFIED — manual scoring check: WARM_LOOK harmony=92, total=96, 3★.
- Phase 0.4 full backend: PARTIALLY VERIFIED (targeted suites passed: test_game_pack3 7/7, test_game_pack5 4/4, test_game_pack6 8/8 not rerun this pass but unchanged, test_style_features 17/17, test_npc_society 59/59, test_durable_domain_events+simulation_recovery+invariant_fixes 15/15, broader batch 109 passed). Two failures found and fixed: (1) `test_game_pack3::test_npc_remembers_outfits_and_replies_differ` crashed due to `memory.remember_event` expecting `personality` on NpcFriendship — made `memory.remember` tolerant of missing personality and `remember_event` tolerant of `day=None` (pre-existing bug exposed). (2) `test_invariant_fixes::test_validate_presence_access_rejects_unknown_venue` used a non-existent destination id; corrected to a real public destination id (`luxury-residences`) to match the actual registry. Full `pytest tests/` run was too slow to complete in this session (pre-existing env/order issues on baseline). Frontend: VERIFIED — `ar-vr/frontend` vitest: 162 files / 1249 tests passed.

## Next
- Phase 1: audit the playable-brief loop in frontend + backend; fill gaps (client request/constraints/timer/look selection/walk-to-stage/runway reveal/score breakdown/client reaction/reward; keyboard+touch; save after reload).
