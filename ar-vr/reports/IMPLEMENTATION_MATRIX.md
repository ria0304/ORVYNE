# Implementation Matrix


## 2026-12-08 local pass (code + targeted verification)
- Vehicle persistence: added `world_states.vehicle_state` + additive migration, schema `WorldVehicleStateBody`, GET/PUT `/api/world/state` sanitizes owner-scoped personal cruiser, parked speed forced to 0, out-of-envelope position reset.
- Vehicle UX/access: cruiser restore on load, reset-to-dock action, exit marks parked, pagehide/beforeunload best-effort save, signed-in access check for entering personal cruiser.
- NPC/traffic coordination: NPC simulation considers player/cruiser/ambient-car colliders; ambient cars yield to player/pedestrians/NPC snapshots and stop for red/amber junction state; pedestrians pause for approaching car hazard.
- NPC behavior: added `shop_assistant` and `visitor` scheduled roles and role-aware interaction hint/dialogue; talking NPC id passed to NPC layer for idle/talk pose.
- Tests: py_compile backend touched files; pytest world_state/world_personalisation/world_vehicle_state selected pass; vitest NPC/player/district/worldNavigation/vehicleHud/city/ambient/realism targeted pass; Playwright vehicle.spec.ts passed (1 test).

Status caveat: NOT a full 28/28 completion. Browser E2E acceptance journeys A-F not fully rerun, multi-user shared vehicle driver-exclusivity not implemented beyond per-user cruiser ownership, traffic lights are basic stop/yield (not full deadlock-proof system), NPC animation/state machine still partial, no full memory/leak audit.
