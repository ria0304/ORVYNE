# Luna Verification Report

**Date**: 2026-12-11
**Sources**: `ar-vr/backend/app/luna_companion.py`, `luna_service.py`, `luna_context.py`, `luna_follow.ts`, `luna.ts`, `hooks/useLunaController.ts`, `tests/test_luna_*.py`, `src/lib/luna*.test.ts`

## Identity and ownership

- Exactly one Luna per account, enforced by a unique `user_id` index. Concurrent first requests race safely: the loser rolls back and returns the winner's row.
- Repeated reads never create a second companion; two users have fully independent companions; invalid updates are rejected without changing stored values.
- Appearance (name, shell/eye/accent colours, theme, accessory) is persisted by the gateway and restored in the 3D world.
- `share_in_presence` is an owner setting: the gateway strips companion data from presence messages when it is off.

Evidence: `test_luna_companion.py` (8 tests) plus the full gateway suite.

## Movement and physical presence

| Behaviour | Implementation | Verification |
|---|---|---|
| Follow behind/beside the owner for any facing | `lunaFollow.ts` steering | `lunaFollow.test.ts` |
| Comfortable stop distance | steering target | `lunaFollow.test.ts`, `luna.test.ts` |
| Wait / stay | command handling + controller state | `lunaCommands.test.ts` ("stay requests") |
| Resume / follow | command handling | `lunaCommands.test.ts` ("follow requests") |
| Recall / summon | `summon()` + summon token | `lunaFollow.test.ts` ("moves closer when summoned") |
| Obstacle avoidance (never through walls) | collider-aware candidates | `lunaFollow.test.ts`, `luna.test.ts` |
| Lost-companion recovery | recovery ring search next to owner | `lunaFollow.test.ts` ("recovers when left far behind", "sealed in and stuck") |
| Frame-time clamp | capped step | `lunaFollow.test.ts` |
| Idle/walking/reaction animation | `animateIdle`, `animateWalking`, `animateReaction` | `luna.test.ts` |
| No duplicate meshes | one Luna per owner in the world layer | owner-only single companion; `test_luna_companion.py` uniqueness |
| Venue presence | **new**: Luna follows inside every venue using that venue's colliders; appearance loaded from the gateway; disposed with the scene | `venue-studio.spec.ts` enters a venue in a real browser; typecheck + full suite |

Luna's basic movement does not depend on the AI provider.

## Destination transitions

- Each venue remounts Luna with the persisted identity, so her appearance and ownership survive transitions.
- Position is not carried between venues (she respawns beside the owner at the venue spawn). This is continuity of identity, not of simulated position.

## Multiplayer visibility

- Companion cosmetics and mode travel in the presence protocol (owner-controlled).
- Remote companions are normalised with strict allow-lists and rendered beside remote avatars.
- No control channel exists for another user's companion; only cosmetic state is copied.
- Memory, speech, reminders and AI context are never shared.

## AI capabilities

- Chat has explicit mock and live modes. Mock output is labelled and never treated as inference.
- Live mode forwards world context to the WYA Luna provider and keeps real provider errors (never silently falls back to mock).
- Local command handling, movement, reminders and briefings work without a provider.

### Live AI: UNVERIFIED
No provider key is configured in this workspace (`LUNA_CHAT_MODE` defaults to mock). One real provider-backed chat turn has not been executed here.

## Remaining gaps

1. Live provider-backed AI turn (needs `OPENROUTER_API_KEY`, `LUNA_CHAT_MODE=live`).
2. Full navmesh pathfinding: current steering is collider-aware with recovery, not a navmesh.
3. Position continuity between venues.
4. Remote companion browser test (E2E) not yet written.
