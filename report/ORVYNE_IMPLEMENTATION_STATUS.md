# ORVYNE Implementation Status

**Environment**: local workspace, Python 3.12+, Node 22+, gateway `:8001`, frontend `:5173` (dev) / `:4173` (preview), BATISSE `:9001`, WYA `:9002`, TryOn `:9003`, VELARIS `:9004`.
**Repository**: local monorepo. No remote services, deployments or GitHub operations are verified from this workspace.
**Last recorded verification**: 2026-12-16 at HEAD `75ec00d` + uncommitted edits. Counts are a dated snapshot, not a live guarantee; re-run after the tree settles.

## Current status

| Area | State | Evidence |
|---|---|---|
| Gateway API | Green | Gateway pytest: **789 passed, 9 skipped** |
| Frontend unit tests | Green | Vitest: **1005 passed in 131 files** |
| Frontend types + build | Green | `tsc --noEmit` and production build passed |
| Targeted E2E | Flaky / red at entry | 7 targeted specs: **5 passed, 2 failed** (`game-destinations`, `game-venue-presence` stall at UI create-account → title) |
| Full E2E suite | Not verified | Only targeted runs recorded; the full suite is not run on every change |
| Redis presence transport | Unverified locally | Database outbox is the verified transport; the Redis adapter runs only where a broker exists (CI provisions one) |
| Subproject suites | Green at last check | WYA 76, VELARIS 53, TryOn 126, Luna Stylist 12; BATISSE backend in the CI matrix and BATISSE frontend in its own CI job |
| Mobile / physical devices | Not tested | No device-lab or phone runs recorded |
| Performance budgets | Specified, not proven | Budget specs exist, but no mid-range-hardware frame-rate, draw-call or asset-size baseline is recorded |
| Deployment / CD | Not implemented | No image publishing or staged deploy exists |

The durable history behind this table lives in [`CHANGELOG.md`](./CHANGELOG.md) (dated entries, newest first).

## Vision vs. verified reality

The product intent is one continuous personal world, not a SaaS dashboard or a menu of service panels (see [`THE_VISION.md`](../THE_VISION.md)). The implementation has the world shell, gateway and service adapters in place, but "it runs" is not the same as "it is a game". Before that claim is fair, the following gates are open:

1. **Performance on mid-range hardware** — frame-rate budgets, draw calls, GPU/CPU cost and asset sizes measured on a representative phone and laptop, with regressions tracked.
2. **Mobile testing** — touch controls, small-screen layout, orientation, and thermal/battery behaviour on real devices.
3. **Entry-path stability** — the UI register → title stall is the current E2E blocker. The harness now pre-warms services and waits on the register response plus hydration instead of a fixed 20 s timeout; a clean full run is still needed to call it fixed.
4. **Full-suite confidence** — CI now runs a smoke suite on pull requests and the full E2E suite nightly; the nightly has not yet been observed green.

Feature work is secondary to those gates until they are green.

## Known gaps

- UI register → title can stall while services are cold; the harness now pre-warms services and the specs wait on explicit state instead of a fixed 20 s timeout.
- Redis presence is exercised only where a broker is available (CI); local runs use the database outbox.
- Downstream WYA/TryOn/VELARIS flows require those services to be running; unavailable services are reported honestly rather than faked.
- Multiplayer is partial: presence, social state and shared editing work; full movement sync between every scene is incomplete.
- Avatar generation is parametric/photo-derived, not photogrammetry; VELARIS trained classifiers and live model providers are optional upgrades.

## Related reports

- [`ORVYNE_CURRENT_ARCHITECTURE.md`](./ORVYNE_CURRENT_ARCHITECTURE.md) — how the gateway, services and frontend fit together.
- [`CHANGELOG.md`](./CHANGELOG.md) — dated historical entries with counts and commit hashes.
