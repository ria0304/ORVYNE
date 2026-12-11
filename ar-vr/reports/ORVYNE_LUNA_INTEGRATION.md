# ORVYNE Luna Integration

**Date**: 2026-12-11
**Status**: PARTIAL (deterministic companion complete; live generative AI UNVERIFIED)

## What was inspected

- Backend: `luna_companion.py`, `luna_service.py`, `luna_context.py`, `luna_intent.py`, `luna_tools.py`, `luna_memory.py`, `luna_proactive.py`, `luna_reminders.py`, `luna_briefing.py`.
- Frontend: `lib/luna.ts`, `lunaFollow.ts`, `lunaChat.ts`, `lunaCommands.ts`, `lunaReminders.ts`, `lunaBriefing.ts`, `hooks/useLunaController.ts`, `components/LunaHUD.tsx`, `LunaCompanion.tsx`.
- Presence: `presence.py` companion sanitisation, `lib/presence.ts` normalisation, `hooks/usePresence.ts` companion payload, `ThreeViewer.tsx` remote companion rendering.
- Gateway: `/api/luna/companion`, `/api/luna/state`, chat/reminders/briefing routes.
- Tests: `test_luna_companion.py`, `test_luna_chat.py`, `test_luna_context.py`, `test_luna_memory.py`, `test_luna_intent.py`, `test_luna_tools.py`, `test_luna_reminders.py`, `test_luna_briefing.py`, `test_luna_companion.py`, Luna Vitest suites.

## What is implemented

| Capability | Implementation |
|---|---|
| Local companion state | `LunaState`: following, expression, battery, zone, voice, speech; owned by the controller |
| Persistent identity | One `LunaCompanion` row per user (unique index), name/colours/theme/accessory |
| Persistent conversation context | gateway memory service with opt-out |
| Message sending/receiving | chat API with mock/live modes; social chat and emotes in presence |
| Message normalisation | bounded text, printable-only, 280 chars; appearance normalisation for colours/accessories |
| Contextual rendering | Luna robot in the home and venues; speech bubble bounded; expressions |
| Navigation assistance | follow steering with obstacle avoidance and recovery; summon; zone reporting |
| World interaction intents | `luna_intent.py` / `luna_tools.py` map requests to supported commands and integrations |
| Safe confirmation | consequential tools are gated; unsupported requests are reported as distinct from real commands |
| Failure handling/reconnection | presence reconnect snapshot; AI provider errors surfaced, never silently mocked |
| Multi-user isolation | owner-only companion rows; presence shares cosmetics only, stripped when sharing is off |
| Remote companion presence | companion cosmetics/mode in presence payloads, rendered beside remote avatars |

## What was tested

- `test_luna_companion.py`: auth required, exactly one Luna provisioned, repeated reads, unique index, updates persist/normalise, two users independent, invalid updates rejected.
- `test_luna_chat.py`: mock labelled, live errors preserved, live source labelled, history/memory, context forwarding.
- `lunaFollow.test.ts`: follow offset, approach, stop distance, summon, wall penetration, far/stuck recovery, progress, frame clamp, recovery ring.
- `luna.test.ts`: scale, follow without overwriting height/facing, comfortable distance, wall avoidance, appearance validation, accessory toggle, remote payload normalisation, reactions, speech bounds, battery bounds.
- `lunaCommands.test.ts`: follow/stay phrasing, integrations, navigation/outfit commands, unsupported requests, briefing, canonical tokens.
- Full gateway and frontend suites pass.

## Known limitations

- **Live AI is UNVERIFIED**: no `OPENROUTER_API_KEY`/live provider in this workspace; mock responses are labelled.
- Following is collider-aware steering, not navmesh pathfinding.
- Position is not continuous across venue transitions (identity persists; position resets).
- No E2E test yet for remote companion rendering.
- NPC dialogue is persona-composed, not LLM-generated.

## Remaining blockers

- A configured live AI provider and key for one verified generative turn.
- Optional GPU for local models (none configured).

## Status

**PARTIAL.** The companion's deterministic, privacy-preserving behaviour is complete and tested; advanced live generative behaviour remains unverified.
