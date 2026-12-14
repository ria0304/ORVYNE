# Autonomous decisions (overnight run, started 2026-12-13 23:18 IST)

## D-OV-1: Driving kept, not removed (supersedes prompt default)
- Decision: Keep the parallel session's finished driving implementation
  (car model, stepVehicle, chase camera, carToggle wiring).
- Alternatives: (a) remove wholesale per Pack 10 deferral — rejected: owner
  explicitly chose "let driving finish" earlier tonight after being asked;
  (b) keep as-is. 
- Reason: Owner decision this evening outranks the generic overnight
  default; work is complete and green. Pack 10 will extend (radio,
  autopilot already partly in lib).

## D-OV-2: Height/build stays preview-only
- Decision: Keep device-local preview sliders from Pack 2; no backend
  fields added overnight (prompt allows additive optional fields, but
  preview-only already ships and works; avoid churn).
- Alternatives: additive backend height/build fields with round-trip test.
- Reason: Simpler, testable, already verified live in Pack 2.

## D-OV-3: Photo-to-avatar scan deferred to Pack 11 settings/QA if time
- Decision: Local-only colour extraction (no upload) when implemented;
  not in Pack 4-10 critical path.
- Reason: Prompt pre-made decision allows it; low pillar value vs packs.

## D-OV-4: Snapshots replace git commits
- Decision: tar snapshots to ../orvyne_snapshots/ at baseline and after
  every GREEN item; keep newest 12 of mine. The environment watcher may
  still auto-commit locally (observed all evening) — that is pre-existing
  environment behaviour, not initiated by this agent; no git commands run.
- Reason: Hard limit 1 forbids git history changes.

## D-OV-5: WorldCanvas.tsx over 500 lines (646-818 during Pack 4)
- Decision: Pack 4 adds camera/emote/dust wiring there; split deferred to
  Pack 11 performance pass (extract input handling) rather than risky
  mid-night refactor of the most-edited file.
- Alternatives: split now (camera extraction done via cameraRig.ts pure
  math; remaining bulk is driving + input + render loop interwoven).
- Reason: Simpler/safer; debt recorded in HANDOFF each pack.

## D-OV-6: Canonical docs live in report/ar-vr/
- Decision: All non-README markdown canonical location is now
  `report/ar-vr/` (HANDOFF, ASSETS, ART_DIRECTION, DECISIONS,
  OVERNIGHT_LOG, IMPLEMENTATION_MATRIX, ORVYNE_GAME_REDESIGN) plus
  OVERNIGHT_STATE.json. README.md files stay at repo root and ar-vr/.
  The move was performed by the concurrent writer at ~23:28 into
  report/<original-path> (downstream docs under report/TryOn-main/ etc);
  Pack 4 agent verified presence and adopted it rather than moving back.
- Reason: Owner instruction "all .md except readme.md saved in report/".
  Relative links between the moved docs still resolve.
- Follow-up: update stale `ar-vr/HANDOFF.md`-style path references in code
  comments opportunistically; MORNING_REPORT.md will be written at
  report/ar-vr/MORNING_REPORT.md.

## D-OV-7: Luna chat provider errors propagate (no local fallback)
- Decision: Reverted a temporary labelled local-reply fallback in
  `POST /api/luna/chat`. The existing contract test
  (`test_live_chat_keeps_real_wya_errors_and_never_falls_back_to_mock`)
  deliberately requires honest propagation; the panel already surfaces
  the gateway detail to the player (F8.6 honesty), and navigation
  commands work locally regardless.
- Alternatives: (a) labelled local fallback on 502/503/424 — rejected:
  contradicts the tested contract; (b) propagate (chosen).
- Reason: Existing tested contract wins; Pack 8 spec now asserts either
  a live/local reply or the honest error, both being correct behaviour
  depending on WYA Luna provider health.

## D-OV-8: Twilight daylight curve + streak rain + soft particles
- Decision: In `lib/environment.ts`, daylight = clamp((elevation + 0.12)
  * 1.9) so dawn/dusk keep a civil-twilight glow; rain is drawn as
  `THREE.LineSegments` streaks (2 vertices/drop) instead of square Points;
  `ambientFx.ts` paints a code-generated radial sprite for petals/dust.
- Alternatives: (a) raise fixed exposure at night — rejected: washes out
  lamps and hides the night mood; (b) keep square Points rain — rejected:
  reads as snow in stills; (c) ship a texture file — rejected by the
  local-only/procedural asset rule.
- Reason: Directly serves Pack 2 "mornings are not dark" and "wet rain"
  pillars with no new assets. The one rain unit test that located rain by
  `isPoints` was updated to locate the named `rain` object and now also
  asserts both streak ends drift together — assertion strengthened, not
  weakened. New test covers the dawn-vs-midnight sky luminance lift.

## D-OV-9: Snapshot directory recreated
- Decision: `/home/user/Downloads/orvyne_snapshots` was empty/missing at
  session resume (environment cleanup). Recreated it and took a fresh
  baseline, then `polish3-1025.tgz`.
- Reason: Safety-net requirement; only new files created, nothing outside
  the allowed snapshot path touched.

