# LOCAL PROGRESS — overnight run (updated after every task group)

## Done (with evidence)
- Setup: overnight state/decision/changelog/progress files created (this run). Evidence: files exist; `git status` read-only checks performed.
- Baseline observation (not this session's work): isolated-DB E2E already landed in commit `0c5f1b3` (2026-12-15 23:34) — `global-setup.ts` spawns gateway on fresh temp SQLite, `global-teardown.ts` cleans up; both playwright configs reference them. `.gitignore` already covers `*.db*`. Prior-session check: `tests/test_agents.py` 7 passed (seen earlier this session before overnight instructions).
- Concurrent-session hazard identified: 3 other opencode sessions live; root `README.md` modified by them (+111 lines, uncommitted). I will not touch it.

## In progress
- Task 1: reproduce `game-venue-presence.spec.ts` on fresh DB; regression guard first.

## Blocked / Needs owner
- Needs owner: `git rm --cached ar-vr/backend/arvr_integration.db-shm ar-vr/backend/arvr_integration.db-wal` (tracked runtime DB sidecars; `.gitignore` already updated by a prior session). I must not run git mutations.
- Needs owner: all GitHub items (push/PR/CI/untracking commits) — forbidden for me this run.
- Blocked: none yet.

## Honest completion estimate per subsystem (provisional, pre-Task-1-verification)
- Gateway/backend unit: strong per task brief (778 pytest claimed) — UNVERIFIED by me yet.
- Frontend unit/typecheck/build: claimed 1,002 Vitest — UNVERIFIED by me yet.
- E2E integration: weak spot; venue-presence failing per brief — reproducing now.
- Multiplayer/world/fashion/creator: not yet assessed this run.
(Estimates revised only with command evidence below.)

## Update 2026-12-16 ~01:25 — Task 1 evidence
- Backend: `PYTHONPATH=backend pytest -q` (timeout 900) → 788 passed, 9 skipped.
- Frontend: `npm test` → 130 files / 1002 passed. `npm run typecheck` → pass. `VITE_API_URL=http://127.0.0.1:8001 npm run build` → pass.
- Playwright full (run #2, dev config alt-port 8003, workers=2, 45.9m): 45 passed, 66 failed, 12 skipped, 78 did-not-run (serial-file aborts). Log: /tmp/opencode/orvyne-overnight/pw-full2.log; parsed failures: failures2.txt.
- venue-presence (task-named spec): PASS x4 evidence (dev fresh-DB x2, preview x1, alt-port new-setup x1). Root cause of original report = reused polluted dev DB; isolated-DB global setup is the fix (landed prior session); my hardening stops cross-run gateway kills.
- Dominant failure root cause: ~25 specs use pre-redesign shell entry (token-seeded `/batisse`, 'Walk inside', floor-plan wizard, email-in-header) — current shell is title→avatar→'Step inside' (Screens.tsx:604) with drawers. Graded fix per spec: migrate entry to current flow (keep product assertions); restore missing agents panel; investigate current-shell failures (game-pack3/7, presence, world-24) individually.
- Perf specs (performance, world-city-performance, world-long-session, world-multiplayer-performance, world-shell-performance): failed under workers=2 + other sessions' load — reclassify solo/preview before claiming bugs.
- .gitignore: verified via `git check-ignore` (all *.db* patterns hit). Needs owner: `git rm --cached ar-vr/backend/arvr_integration.db-shm ar-vr/backend/arvr_integration.db-wal`.

## Update 2026-12-16 ~02:45 — batches and blocked
- PASSING after fixes (each verified solo on alt-port 8003 unless noted): agents, avatar-outfit, pets (2), luna-reminders, careers, communities, memories.
- Real bugs fixed: gateway /api/batisse/upload omitted geometry (client could never build rooms); extractRooms floors[] descent + NaN-origin skip for BATISSE polygon rooms (unit tests added homeApi.test.ts, 3 pass); Continue disabled for signed-in users without saved avatar.
- E2E infra: global-setup now also spawns isolated BATISSE (or reuses a healthy :9001 read-only, never kills it) and points the gateway at it; pid-keyed state + orphan reaping.
- Blocked (UI removed in redesign a02ce97; backend intact + pytest-covered; spec kept, not skipped/deleted):
  - crafting.spec.ts — no crafting prompt/workspace/nodes UI in src (no 'Station prompt'); preamble migration + plan fixes done, fails at station prompt. Needs owner/future: restore crafting world UI.
  - vehicle.spec.ts — 'Cruiser (W accelerate' prompt + F3 Coordinates HUD gone (VehicleController exists; prompt wording changed); needs rework against current prompt/hook-based position. Needs owner/future.
