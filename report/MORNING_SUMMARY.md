# MORNING SUMMARY (refreshed ~every 2h and at end; max 40 lines)

- Run started 2026-12-16 ~00:05, unattended, no GitHub/git mutations, changes uncommitted.
- What works: nothing newly verified yet this run. Prior evidence only: agents unit tests 7 passed; gateway health ok with DB ok (downstream unreachable = honest degraded).
- What is broken: `game-venue-presence.spec.ts` reported failing (title timeout / Museum Luna speech / New Game button). Reproduction in progress.
- Needs owner: `git rm --cached` the two tracked DB sidecars; all GitHub/push/PR/CI actions; resolving concurrent-session edits (root README.md is being edited by another session — not mine).
- First 3 things to review when you wake: (1) this file + `report/LOCAL_PROGRESS.md` evidence, (2) `report/OVERNIGHT_STATE.md` known failures, (3) `git diff` (read-only) for uncommitted overnight changes.
