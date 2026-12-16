# OVERNIGHT STATE — resume here first

Started: 2026-12-16 (this session). Rules: no GitHub, no git mutations (no commit/add/reset/checkout/stash/etc). Read-only git only. Leave changes uncommitted. Snapshots to `../orvyne-snapshots/` (outside repo), keep last 5. Timeout every long command. Kill only PIDs I started.

## Current task
CONTINUED 2026-12-16 ~03:45 (user said CONTINUE). Task 1 done. Now migrating remaining stale specs in batches (luna-chat, book-of-fate, mall-wallet, sso-home, doors, sandbox/world-*, wardrobe-hangers, creation-collections, gamification), each solo-verified on alt-port 8003. Blocked: crafting/vehicle/pack3-Mara (UI/prompt semantics), inventory manager + world overview UIs removed. Regression guard before each batch.

## Completed items
- [x] Session setup: read AGENTS/task, README, agents/playwright configs. Created this state file + DECISIONS.md + CHANGELOG_LOCAL.md + LOCAL_PROGRESS.md + MORNING_SUMMARY.md (root for DECISIONS/CHANGELOG per literal instruction).
- [x] Observed (evidence, not my work): `ar-vr/frontend/tests/e2e/global-setup.ts` (tracked) spawns a gateway per run on a throwaway `mkdtemp` SQLite DB (`DATABASE_URL=sqlite:///<tmp>/e2e.db`), refuses if :8001 already occupied unless `ORVYNE_E2E_REUSE_GATEWAY=1`; `global-teardown.ts` kills that PID and deletes the temp dir. Both `playwright.config.ts` and `playwright.preview.config.ts` reference setup+teardown (landed in commit 0c5f1b3, 2026-12-15 23:34, NOT by this session).
- [x] .gitignore already contains `*.db*` family + `/ar-vr/*.db*` + `/ar-vr/backend/*.db*` (verified in root `.gitignore`). Tracked DB files still in tree: `ar-vr/backend/arvr_integration.db-shm`, `...db-wal` (`git ls-files`) → Needs owner (`git rm --cached`), I will not run it.
- [x] Concurrent sessions detected: 3 other `opencode` processes (pts/1, pts/2, pts/4). One committed `6168fad` at 2026-12-16 00:04:58 and root `README.md` has uncommitted edits (+111 lines) not by me. → I must re-check `git status` before edits, avoid README.md and files changing under me, log decisions.

## Next 5 items
1. Regression guard (fast subset): backend `test_agents.py` + frontend typecheck baseline, then reproduce `game-venue-presence.spec.ts` fresh-DB (no reused :8001 gateway; kill only my own preview/gateway PIDs).
2. Root-cause + fix venue-presence (title-screen timeout / Museum Luna speech / New Game button) without loosening assertions; rerun up to 3× to classify flake vs real.
3. Verify isolated-DB E2E for all specs (dev config + preview config); fix any spec bypassing global setup.
4. Full suite: `pytest`, Vitest, `tsc`, production build, Playwright; fix every failure; snapshot after Task 1 group.
5. Task 2 core journey Playwright legs, fixing transitions/purchase→inventory→wear.

## Known failures
- `game-venue-presence.spec.ts` — reported failing (title-screen timeout, Museum-door Luna speech assertion, New Game button not appearing). Not yet reproduced by this session.
- Downstream services unreachable at last check (BATISSE/WYA/TryOn/VELARIS) — gateway health `degraded/down` is honest behaviour, not a failure to fake.
- Root `README.md` uncommitted edits by a concurrent session — DO NOT TOUCH.

## Commands to run test suites
- Backend: `timeout 600 bash -c 'PYTHONPATH=backend python3 -m pytest -q'` from `ar-vr/` (log to `logs/`, tail only). Fast subset: `... pytest tests/test_agents.py -q`.
- Frontend unit: `timeout 600 npm test` from `ar-vr/frontend/` (check `package.json` scripts first).
- Typecheck: `timeout 300 npm run typecheck` from `ar-vr/frontend/`.
- Build: `timeout 600 npm run build` from `ar-vr/frontend/`.
- Playwright (dev): `timeout 900 npx playwright test tests/e2e/game-venue-presence.spec.ts --workers=1` from `ar-vr/frontend/` — requires NO gateway already on :8001 (global-setup spawns its own fresh-DB gateway; set `ORVYNE_E2E_REUSE_GATEWAY=1` only deliberately). Preview variant: `npx playwright test -c playwright.preview.config.ts ...` (needs built `dist` + preview on :4173).

## PIDs I started
- (none yet — update whenever I start a server; kill only these)

## Blocked
- CatVTON weights / live downstream providers: stub behind flag + document, never fake (per rules when reached).

## Update 2026-12-16 ~00:40 (Task 1 in progress)
- Backend full: `pytest -q` → 788 passed, 9 skipped. Vitest: 130 files, 1002 passed. `tsc --noEmit`: pass. Production build (`VITE_API_URL=http://127.0.0.1:8001 npm run build`): pass.
- venue-presence: PASS dev x2, preview x1, alt-port(8003, new setup/teardown) x1. Root cause of original failure = reused polluted dev DB; fresh-DB global setup fixes baseline (no assertion loosened). One preview failure occurred only while a concurrent session's Playwright run overlapped (shared port-keyed state) → setup/teardown hardened (pid-keyed state, orphan-only reaping with dead-parent + uvicorn-cmdline guard, parent-dead fallback in teardown, E2E_GATEWAY published from configs in both playwright configs).
- Full Playwright run #2 in progress: alt-port 8003 dev config, workers=2, PID in /tmp/opencode/orvyne-overnight/pw-full2.pid, log pw-full2.log. Run #1 was aborted by me (workers didn't inherit setup-mutated env → split-brain gateway; config-level E2E_GATEWAY default in both configs fixes inheritance for later runs; agents solo rerun then got past account creation to the real stale-UI failure).
- NEW FINDING (stale shell): ~25 specs use token-seeded `/batisse` entry expecting old shell ('Walk inside', 'Furniture count', email in header, 'Open agents' panel) — all absent in current game shell (src/game/screens/Screens.tsx 'Step inside'; no "Personal agents" UI in src; only src/lib/agents.ts + backend remain). Continue button disabled for fresh accounts (`avatar.saved` false) even though onContinue already routes to avatar creation — candidate app fix. Plan after full run: triage each failure (stale-shell → update spec entry to current title flow keeping product assertions; missing agents panel → restore UI from lib/agents.ts; real bugs → fix code).
- Concurrent sessions still active; presence.py/main.py/gameRuntime etc changing under me. Orphan gateway PID 162244 still on :8001 (not mine — do not kill). BATISSE :9001 now up (concurrent session), preview :4173 still up (prior session).
