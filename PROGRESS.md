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
- Phase 0.4 full backend: IN PROGRESS (full `pytest tests/` run started; baseline has pre-existing env-order failures). Frontend: NOT TESTED (no `orvyne-frontend` package in repo; batisse frontend present but not the ORVYNE game client).

## Next
- Finish Phase 0.4 full backend run and record real result.
- Phase 1: one playable brief (client request with constraints, timer, look selection, walk to stage, runway reveal, score breakdown, client reaction, reward; keyboard+touch; save after reload).
