# Retired legacy Studio specs (2026-12-15, R3)

These nine Playwright specs drive the legacy `/studio` web app
("ORVYNE Studio" heading, `Enter 3D venue` flow). That route no longer
exists: the frontend entry (`src/main.tsx`) mounts only the game shell
(`OrvyneGame`), per the Priority-1 redesign to one renderer/one game.

They are **retired, not deleted**: moved here intact and excluded from
default runs via `testIgnore: ['**/legacy-studio/**']` in
`playwright.config.ts` and `playwright.preview.config.ts`. Their
in-shell replacements/existing coverage:

- `venue-presence.spec.ts` → `../game-venue-presence.spec.ts` (two real
  game clients share a streamed Museum venue; scope isolation checked)
- `studio-collab-sync.spec.ts` → backend `test_creation_collab.py` +
  `studioCollab` unit tests (protocol-level convergence unchanged)
- `venue-coverage` / `venue-studio` → `../game-destinations.spec.ts` +
  `../world-24-destinations.spec.ts`
- `venue-*-performance` → `../world-multiplayer-performance.spec.ts`
  family (verify applicability before relying on them)
- `studio.spec.ts`, `level0-completion.spec.ts` → `../game-pack*.spec.ts`
  journey specs

To revive any of these: restore the `/studio` route and remove this
folder from `testIgnore` in both configs.

Note: ~30 other specs navigate to other legacy routes (`/batisse`,
`/tryon`, `/avatar`) that are likewise unrouted in the game-shell-only
frontend. They were left in place (owner scope was `/studio`); retire
or revive them the same way when their surfaces are decided.
