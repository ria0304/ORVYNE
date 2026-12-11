# ORVYNE Phase 3 Implementation

**Date**: 2026-12-10 · **Repository**: local ORVYNE monorepo · **Scope**: `ar-vr/` (gateway + unified frontend)
**Roadmap**: `ORVYNE_PHASE3_FEATURE_ROADMAP.md`

Three vertical slices were implemented and verified: **living NPC intelligence**, the **ORVYNE Memories timeline**, and the **coordinated agent ecosystem**. Every claim below is backed by code and an executed test; unimplemented roadmap items are not listed as done.

---

## 1. Implemented features

### 1.1 Living NPC intelligence (roadmap P0-1)

- Seven world inhabitants now have personas: traits, personality weights, interests and relationships with each other.
- Per-user relationship state persists across sessions: familiarity (tier `stranger → acquaintance → familiar → friend`), affinity, the last six topics discussed, and a 20-entry dialogue history.
- Replies are composed deterministically by `npc_dialogue.build_npc_reply` from the inhabitant's scheduled line and activity, time-of-day greeting, weather, persona interests, previous conversations, the user's avatar and whether Luna is nearby. The topic rotates so an inhabitant never immediately repeats herself.
- The interaction response now includes `tier`, `familiarity`, `affinity` and `topic`; the NPC list exposes the persona and relationship.
- The user can erase their personal history with one inhabitant (`DELETE /api/npcs/{npc_id}/relationship`) from the conversation panel ("Forget our chats"); it resets familiarity, topics, history and count for that user only.
- The existing scheduled-dialogue contract is preserved (the reply still opens with the inhabitant's line for the hour), so earlier behaviour and tests remain valid.

### 1.2 ORVYNE Memories personal timeline (roadmap P0-2)

- `GET /api/memories/timeline` merges the caller's own rows from six owning systems: activity events, gallery captures, Galleria orders, pet care, Luna reminders and progression. It supports source filters, `limit` (1–100) and `before` cursor pagination, and is newest-first.
- Favourites are stored per user (`memory_favourites`, unique per user + memory) as bounded, typed snapshots (source allowlist, 120-char title, short timestamp, primitive detail values, 2 KB maximum), so a favourite remains meaningful if its source row is later deleted.
- Luna gains the read-only `get_recent_memories` tool for contextual retrieval, scoped to the caller.
- Frontend Memories panel: source filter chips, day grouping (Today/Yesterday/date), favourites section, star/unstar with optimistic server round-trip, and loading/empty/error states.

### 1.2 Coordinated agent ecosystem (roadmap P0-3)

- Five agents are declared in `agents.py`: fashion, architecture, jewellery, world and organiser. Each spec lists exactly the context domains and tools it may use.
- `GET /api/agents` publishes the registry; `GET /api/agents/{name}/brief` assembles a deterministic brief through the existing Luna context engine and tool registry, reporting per-domain status and per-tool availability. Downstream failures become `unavailable` entries, never invented data.
- Luna orchestrates the agents through the read-only `consult_agent` tool, so there is one permission model and one coordinator rather than five disconnected chatbots.
- Frontend Agent hub: one card per agent with a "Brief me" action, highlights, unavailable services, and context/tool status chips.

---

## 2. Partially implemented

| Item | State | What remains |
|---|---|---|
| NPC intelligence | Persona + per-user memory implemented | LLM-enriched conversation, dynamic NPC-to-NPC relationships, NPC reactions to pets/events |
| Memories timeline | Aggregation + favourites implemented | Entries are read-only at source; no per-entry hiding (source systems own deletion); cursor is per-source-then-merge, not a single global index |
| Agent ecosystem | Deterministic briefs implemented | No live LLM orchestration test path; agents are read-only advisers, not autonomous actors |
| Luna contextual use of memories/agents | Tools registered and tested | Live provider conversation quality not verifiable in this environment |

## 3. Not implemented (roadmapped)

Remote companions in multiplayer, social events and shared memories, careers, discovery/collectibles, creator studio and marketplace, voice conversation, environment/accessibility expansions, the personal dashboard, the autonomous world director, and adaptive Luna personality.

---

## 4. Files created and modified

### Backend (`ar-vr/backend`)
| File | Change |
|---|---|
| `app/database.py` | `NpcStates.familiarity/affinity/topics` (+ additive migrations); new `MemoryFavourites` model |
| `app/npc_dialogue.py` | **New**: deterministic persona-driven reply composer |
| `app/memory_service.py` | **New**: cross-system timeline aggregation and bounded favourites |
| `app/agents.py` | **New**: agent registry, authorised brief builder, deterministic summaries |
| `app/main.py` | NPC personas + relationship-aware interact/list/reset endpoints; memories endpoints; agents endpoints; imports |
| `app/luna_tools.py` | Read-only `get_recent_memories` and `consult_agent` tools |
| `app/schemas.py` | `MemoryFavouriteSnapshot`, `MemoryFavouriteBody` |

### Backend tests
| File | Change |
|---|---|
| `ar-vr/tests/test_npc_intelligence.py` | **New**: 13 tests |
| `ar-vr/tests/test_memories.py` | **New**: 9 tests |
| `ar-vr/tests/test_agents.py` | **New**: 7 tests |

### Frontend (`ar-vr/frontend`)
| File | Change |
|---|---|
| `src/lib/memories.ts` · `memories.test.ts` | **New**: normalisation, grouping, filters (9 tests) |
| `src/lib/agents.ts` · `agents.test.ts` | **New**: agent/brief normalisation (6 tests) |
| `src/components/MemoriesPanel.tsx` | **New**: timeline UI with filters and favourites |
| `src/components/AgentsPanel.tsx` | **New**: agent hub with briefs |
| `src/components/LunaHUD.tsx` | Memories and Agents entry points |
| `src/hooks/useHUD.ts` | `memories`, `agents` world panels |
| `src/pages/BatissePage.tsx` | NPC tier/Luna presence/forget wiring; memories and agents state, API calls and panels |
| `tests/e2e/memories.spec.ts` | **New**: timeline, filter and favourite persistence |
| `tests/e2e/agents.spec.ts` | **New**: authorised briefs from the user's own data |

---

## 5. Architecture changes

- **Relationship state is part of the inhabitant model.** Persona data is static catalog data; relationship data is per-user state, stored on `npc_states` and always scoped by `user_id`.
- **Dialogue composition is a pure module.** `npc_dialogue` has no database or framework dependency, so it is deterministic, testable and provider-independent.
- **History is aggregated, not duplicated.** `memory_service` reads from the systems that own each record and writes nothing back; only user-chosen favourites are stored separately, as bounded snapshots.
- **Agents are capability bundles, not services.** They cannot access the database directly; they only receive context slices and registered tools, which enforces the shared permission model by construction. Luna is the single orchestrator.

## 6. Database changes

- Additive columns on `npc_states`: `familiarity INTEGER DEFAULT 0 NOT NULL`, `affinity INTEGER DEFAULT 0 NOT NULL`, `topics TEXT DEFAULT '[]' NOT NULL` (JSON on PostgreSQL).
- New table `memory_favourites`: `user_id`, `memory_id`, `snapshot` JSON, timestamps, unique `(user_id, memory_id)`.
- No existing table or column was removed or rewritten.

## 7. API changes

| Method | Path | Change |
|---|---|---|
| `POST` | `/api/npcs/{npc_id}/interact` | Accepts `luna_present`; returns `tier`, `familiarity`, `affinity`, `topic` |
| `GET` | `/api/npcs` | Returns `tier`, `affinity`, `topics`, `persona` per inhabitant |
| `DELETE` | `/api/npcs/{npc_id}/relationship` | **New**: owner-only privacy reset |
| `GET` | `/api/memories/timeline` | **New**: unified personal timeline (`sources`, `limit`, `before`) |
| `GET/POST` | `/api/memories/favourites` | **New**: list / save bounded favourite |
| `DELETE` | `/api/memories/favourites/{memory_id}` | **New**: remove favourite |
| `GET` | `/api/agents` | **New**: agent registry |
| `GET` | `/api/agents/{name}/brief` | **New**: authorised deterministic brief |
| Luna tools | `get_recent_memories`, `consult_agent` | **New** read-only tools |

All endpoints require the ORVYNE JWT.

## 8. Security considerations

- Every new query is filtered by the authenticated `user_id`; foreign NPC/pet/reminder/favourite ids return 404 rather than confirming existence.
- Favourite snapshots are typed, allowlisted by source, truncated per field and rejected above 2 KB.
- Agent access is constrained twice: the spec declares domains and tools, and the underlying services re-check ownership. Agents are read-only.
- The timeline never mixes accounts and the Luna tool returns only the caller's own summary.
- The NPC reset endpoint rejects visit-mode writes like the other world-state mutations.
- No credential, secret or external service was introduced.

## 9. Tests and results

| Check | Result |
|---|---|
| Backend pytest (excluding the two WebSocket deadlock files) | **451 passed, 8 skipped, 0 failed** (36.2 s) |
| Frontend Vitest | **352 passed in 49 files** |
| TypeScript `tsc --noEmit` | **passed** |
| Production build | **passed** (343 ms) |
| Playwright: agents, memories, pets, luna-reminders, luna-companion, luna-chat, world-exploration | **21 passed** (2.1 min) |

One existing NPC personalisation test failed during regression because the new reply composer had dropped the scheduled dialogue opener; the composer was corrected to preserve that contract and the full suite then passed. This is recorded as evidence that the regression suite was actually protective.

## 10. Performance observations

- NPC interaction: O(1) string composition plus one row read/write. No per-frame cost.
- Memories: at most six indexed per-source queries of `limit` rows, merged in memory and capped at 100; only fetched when the panel opens or filters change.
- Agents: briefs run only on explicit request, over a bounded context and tool set.
- No new npm or Python dependency; bundle sizes are unchanged in order of magnitude (BatissePage remains dominated by Three.js).

## 11. External dependencies

None added. WYA/VELARIS-dependent agent capabilities degrade honestly when those services are unavailable.

## 12. Remaining limitations

- NPC conversation is persona-composed, not LLM-generated; NPC relationships with each other are static notes, not simulated dynamics.
- Timeline pagination merges per-source pages; with very large histories a single global cursor index would be more exact.
- Favourites are snapshots, not live references.
- Agents produce deterministic briefs; live model orchestration is not verified here.
- Remote Luna/pets, social events, careers, discovery and the creator marketplace remain future work.
- The two WebSocket pytest files remain blocked by the Starlette `TestClient` deadlock; the full Playwright suite was not re-run.
- Performance (FPS/memory) is still unmeasured and there is no geometry LOD.

## 13. Phase 4 recommendations

1. **Remote companions** (Luna, pets) in multiplayer with owner-scoped payloads, then **social events** with shared memories.
2. **Careers** tied to the existing wallet ledger and agent coaching, plus **discovery/collectibles** feeding the memories timeline.
3. **Voice conversation** and **accessibility pack** (subtitles for Luna, text scale, gamepad) for reach.
4. **Creator studio + moderated marketplace** once moderation and economy invariants are designed; no real money.
5. **Environment/LOD/performance profiling** before heavier interiors.
6. **World director** (dynamic NPC relationships and spontaneous events) as the first experimental P3 after the above.
