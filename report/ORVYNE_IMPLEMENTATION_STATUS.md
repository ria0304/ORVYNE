# ORVYNE Implementation Status

**Environment**: local workspace, Python 3.12+, Node 22+, gateway `:8001`, frontend `:5173` (dev) / `:4173` (preview), BATISSE `:9001`, WYA `:9002`, TryOn `:9003`, VELARIS `:9004`.
**Repository**: local monorepo. No remote services, deployments or GitHub operations are verified from this workspace.
**Last recorded verification**: 2026-12-20 at HEAD `ca3fe08` + uncommitted presence edits. Counts are a dated snapshot, not a live guarantee; re-run after the tree settles.

## Current status

| Area | State | Evidence |
|---|---|---|
| Gateway API | Green | Gateway pytest: **958 passed, 9 skipped** (includes the eight cross-phase scenarios; plus 24 legacy P1 tests in `backend/app/tests`) |
| Frontend unit tests | Green | Vitest: **1168 passed in 147 files** |
| Frontend types + build | Green | `tsc --noEmit` and production build passed |
| Python lint + types | Green | `ruff check .` clean repo-wide; `mypy` clean (159 modules) |
| Targeted E2E | Green | Playwright smoke suite (destinations, multiplayer, presence, home-visit): **10 passed**; this pass: `sso-home` **9 passed**, `account-recovery` **2 passed**, `account-security` **1 passed**, `creator-lifecycle` **1 passed**, `complete-player-journey` **1 passed**, `careers` **1 passed**, `home-visit` **1 passed** |
| Full E2E suite | Not verified | Only targeted/smoke runs recorded; the full suite is not run on every change |
| Redis presence transport | Unverified locally | Database outbox is the verified transport; the Redis adapter is selected only while its broker answers a ping, and a working broker is wrapped in a fallback that degrades to the database on outage and recovers afterwards |
| Subproject suites | Green | WYA 76, VELARIS 53, TryOn 130, Luna Stylist 12, BATISSE backend 49 (+1 skipped), BATISSE frontend 11, shared 7 |
| Mobile / physical devices | Not tested | No device-lab or phone runs recorded |
| Performance budgets | Specified, not proven | Budget specs exist, but no mid-range-hardware frame-rate, draw-call or asset-size baseline is recorded |
| Deployment / CD | Not implemented | No image publishing or staged deploy exists |

The durable history behind this table lives in [`CHANGELOG.md`](./CHANGELOG.md) (dated entries, newest first).

## Vision vs. verified reality

The product intent is one continuous personal world, not a SaaS dashboard or a menu of service panels (see [`THE_VISION.md`](../THE_VISION.md)). The implementation has the world shell, gateway and service adapters in place, but "it runs" is not the same as "it is a game". Before that claim is fair, the following gates are open:

1. **Performance on mid-range hardware** — frame-rate budgets, draw calls, GPU/CPU cost and asset sizes measured on a representative phone and laptop, with regressions tracked.
2. **Mobile testing** — touch controls, small-screen layout, orientation, and thermal/battery behaviour on real devices.
3. **Entry-path stability** — verified for the smoke suite (destinations, multiplayer, presence and home-visit journeys all reach the world and pass); a full-suite nightly verdict is still the long-term arbiter.
4. **Full-suite confidence** — CI now runs a smoke suite on pull requests and the full E2E suite nightly; the nightly has not yet been observed green locally.

Feature work is secondary to those gates until they are green.

## Known gaps

- UI register → title can still be slow while services are cold (the smoke suite passes on a warm harness; the full suite remains the arbiter).
- Redis presence is exercised only where a broker is available (CI); local runs use the database outbox. Selection now requires a ping, and a broker outage after selection falls back to the database (`FallbackPresenceStore`) and recovers on the next successful probe; the Redis adapter's own contract test still needs a real broker.
- Downstream WYA/TryOn/VELARIS flows require those services to be running; unavailable services are reported honestly rather than faked.
- Sign-in has per-IP rate limits and per-account lockout (5 failures in 15 minutes locks that account for 15 minutes). Signed-in password change revokes every other session. Settings lists devices and sessions, marks the current device, and can sign out one device or all other devices.
- Account recovery is implemented end to end (single-use expiring tokens, session revocation, audit events) and tested with a fake mail transport. Real email delivery needs `SMTP_HOST`/`SMTP_FROM` (and credentials) configured; without them the endpoint honestly answers 503. Real SMTP delivery was not verified here.
- Multiplayer is partial: presence, social state and shared editing work; full movement sync between every scene is incomplete.
- Avatar generation is parametric/photo-derived, not photogrammetry; VELARIS trained classifiers and live model providers are optional upgrades.
- The eight cross-phase scenarios are automated against the gateway HTTP/DB layer (`ar-vr/tests/test_eight_scenarios.py`); full-browser equivalents are covered piecewise by targeted Playwright specs, not as one eight-scenario browser run.

## Related reports

- [`ORVYNE_CURRENT_ARCHITECTURE.md`](./ORVYNE_CURRENT_ARCHITECTURE.md) — how the gateway, services and frontend fit together.
- [`CHANGELOG.md`](./CHANGELOG.md) — dated historical entries with counts and commit hashes.
