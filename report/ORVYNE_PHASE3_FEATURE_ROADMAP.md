# ORVYNE Phase 3 Feature Roadmap

**Prepared**: 2026-12-10 · **Repository**: local ORVYNE monorepo (no remote access)
**Basis**: re-inspection of `ar-vr/` code plus the Phase 1 and Phase 2 reports (`ORVYNE_NEW_FEATURE_*`, `ORVYNE_PHASE2_*`, `ORVYNE_IMPLEMENTATION_STATUS.md`).

Phase 3 makes ORVYNE intelligent and connected: inhabitants that remember, a personal timeline that unifies the user's history, and specialised agents that share one permission model. Features marked **[BUILT]** were implemented and tested in this iteration; everything else is a plan.

---

## 1. Where Phases 1–2 left the product (verified against code)

| Capability | Status | Evidence |
|---|---|---|
| One persistent Luna per user with appearance | Complete | `luna_companions` unique per user; `GET/PUT /api/luna/companion` |
| Luna follow, avoidance, recovery, summon | Complete | `lib/lunaFollow.ts` + `ThreeViewer` |
| Pets with needs, care, 3D companions | Complete | `pets`/`pet_events`, `PetsPanel`, `petBehaviour` |
| Luna reminders | Complete | `luna_reminders`, parser + panel |
| NPC identities/personalities/relationship memory | **Missing before this phase** | NPCs had fixed schedules and a template reply |
| Unified personal history | **Missing before this phase** | History was scattered across `activity_events`, captures, orders, pet events, reminders, progression |
| Specialised agents | **Missing before this phase** | Only Luna existed |
| Remote Luna/pets in multiplayer | Pending | Only local companions render |
| WebSocket pytest deadlock | Blocked | Starlette `TestClient` limitation |
| Performance profiling / LOD | Open | Unmeasured |

Architectural limits carried forward: no navmesh (steering + recovery), mall-scoped single-process presence, and no live LLM orchestration test path.

---

## 2. Priority legend

| Priority | Meaning |
|---|---|
| **P0** | Critical functionality or architectural gap |
| **P1** | High-value immersive experience |
| **P2** | Advanced lifestyle/social system |
| **P3** | Long-term enhancement |

Complexity: **S** (< 1 day), **M** (1–3 days), **L** (1–2 weeks), **XL** (multi-week).

---

## 3. Selected for this iteration

### P0-1 · Living NPC intelligence **[BUILT]**

- **Description**: Each inhabitant has a persona (traits, personality weights, interests, relationships) and a per-user relationship built over time: familiarity tiers, affinity, the topics already discussed, and a dialogue history. Replies are composed from persona + time + weather + current activity + previous conversations + the user's avatar + whether Luna is nearby, and rotate so the same NPC does not repeat itself.
- **User benefit**: The neighbourhood feels inhabited by individuals who remember you, without requiring a live LLM.
- **Existing status**: 7 scheduled NPCs with fixed schedules, a template reply, interaction counts and a 20-entry history.
- **Dependencies**: `npc_states`, world state, avatar profile, Luna presence.
- **Architecture**: Static persona catalog in the gateway; `npc_dialogue` is a pure deterministic composer; `npc_states` stores the per-user relationship (familiarity, affinity, topics, history). The frontend displays the reply and offers an owner-controlled "forget our chats" reset.
- **Database changes**: additive `familiarity`, `affinity`, `topics` columns on `npc_states`.
- **Backend requirements**: contextual reply composition, tier progression, memory callbacks, relationship reset, per-user scoping.
- **Frontend requirements**: pass Luna presence, show the familiarity tier, forget control.
- **3D requirements**: none beyond existing NPC presence.
- **AI requirements**: none; provider-independent. An LLM can later enrich the same grounded inputs.
- **Security implications**: all rows scoped by user; reset requires ownership; no cross-user history; visit-mode writes rejected.
- **Performance implications**: O(1) composition and one row read/write per interaction.
- **Testing requirements**: determinism, variation, tier thresholds, topic rotation, memory callback, Luna/avatar context, isolation, reset, invalid requests.
- **Complexity**: M.
- **Acceptance criteria**: Two consecutive talks raise familiarity and tier; the third references the earlier visit; the same NPC never immediately repeats its topic; another user's familiarity is unaffected; "forget our chats" clears only the caller's history; a disabled or unknown NPC fails honestly.

### P0-2 · ORVYNE Memories personal timeline **[BUILT]**

- **Description**: One read-only feed over the user's own history from every owning system (activity events, gallery captures, Galleria orders, pet care, Luna reminders, progression), with source filters, cursor pagination, bounded favourites, and contextual retrieval for Luna through a read-only tool.
- **User benefit**: Continuity - the user can see what they have done and keep meaningful moments, and Luna can recall authorised context.
- **Existing status**: Captures, activity events, mall orders, pet events, reminders and progression each existed separately; there was no unified view.
- **Dependencies**: all systems above.
- **Architecture**: `memory_service` aggregates per-user queries without writing to sources; `memory_favourites` stores small validated snapshots; `get_recent_memories` exposes a limited summary to Luna's existing tool registry.
- **Database changes**: new `memory_favourites` table (unique per user and memory id).
- **Backend requirements**: timeline endpoint with sources/limit/before, favourites CRUD, snapshot size limits, Luna tool.
- **Frontend requirements**: Memories panel with filters, day grouping, favourite toggle, loading/empty/error states.
- **3D requirements**: none (the panel is a HUD view).
- **AI requirements**: optional; the Luna tool works with or without a provider.
- **Security implications**: every query filtered by user; no cross-user aggregation; favourites are typed, bounded and owner-only; no private data in the Luna tool beyond the caller's own summary.
- **Performance implications**: at most six indexed per-source queries of `limit` rows, merged in memory and capped at 100; loaded only when the panel opens.
- **Testing requirements**: merge/order, filters, pagination, isolation, favourite lifecycle/validation/size, auth, Luna tool scoping.
- **Complexity**: M.
- **Acceptance criteria**: The timeline shows real entries from at least six sources newest-first; filters and pagination work; a favourite survives reload; another user's timeline and favourites are empty; oversized or invalid favourites are rejected.

### P0-3 · Coordinated agent ecosystem **[BUILT]**

- **Description**: Five specialised agents (fashion, architecture, jewellery, world, organiser) defined as narrow capability bundles. Each declares the context domains and tools it may use; the gateway builds a deterministic brief from the authenticated user's data, reports unavailable services honestly, and Luna can consult any agent through one read-only tool.
- **User benefit**: Focused, useful assistance instead of one general chatbot, with a clear privacy boundary per agent.
- **Existing status**: Luna's context engine and tool registry existed; there were no agents.
- **Dependencies**: `luna_context`, `luna_tools`, WYA/VELARIS services where available.
- **Architecture**: `agents.py` registry + brief builder; agents never touch the database directly, only through context slices and registered tools. Luna is the orchestrator (`consult_agent`).
- **Database changes**: none.
- **Backend requirements**: `GET /api/agents`, `GET /api/agents/{name}/brief`, `consult_agent` tool, allowlist enforcement, unknown agent 404.
- **Frontend requirements**: agent hub panel with per-agent briefs, context/tool status chips, loading/error states.
- **3D requirements**: none.
- **AI requirements**: optional; briefs are deterministic and the LLM can later narrate them.
- **Security implications**: the single permission model is the existing auth + user-scoped services; an agent cannot read outside its declared domains/tools; no agent can perform state-changing actions.
- **Performance implications**: briefs run only on request; each runs a bounded set of context reads and tools.
- **Testing requirements**: registry/tool contract, unknown agent, real home data, owner isolation, honest unavailability, tool scoping.
- **Complexity**: M.
- **Acceptance criteria**: The agent list is stable; every declared tool exists; a brief uses only the caller's data; a missing downstream service is reported as unavailable rather than invented; another user's data never appears.

---

## 4. Next priorities (planned, not built)

| Feature | Description / benefit | Existing status | Dependencies | Architecture & data | Backend | Frontend & 3D | AI | Security & performance | Testing | Complexity | Acceptance criteria | Priority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Remote companions in multiplayer | See friends' Luna and pets in shared spaces | Local-only companions | Presence payload, ownership | Validated companion snapshots keyed by owner | Payload validation | Owner-scoped remote robot/pet maps | None | No cross-owner commands; no memory in payload | Two-user presence, malformed payloads | L | Two users in the mall see two correctly-owned robots | P1 |
| Social events and shared memories | Parties, housewarmings, fashion shows, group photos | Friends/visits/photos exist | Visit permissions, memories | `events`, invites, RSVP, shared album | Event CRUD, capacity, revocation | Invite UI, event HUD, group photo | Luna as optional host assistant | Guests only per policy; revoke closes access | Attendance, revocation, isolation | L | A host invites two friends, revokes one, and access ends immediately | P1 |
| Career activities | Fashion/interior/jewellery designer, photographer, artist, event organiser | Stations, crafting, commissions, wallet | Economy, agents, memories | `careers` progress + server-validated payouts to the existing ledger | Activity validation, idempotent rewards | Career board, task UI | Agents coach the work | No client-granted currency; no real money | Reward-once, replay, isolation | L | Completing a career task pays exactly once and appears in the timeline | P1 |
| Discovery and collectibles | Hidden places, landmarks, seasonal finds, guided tours | Venues, districts, journey events | Destinations, memories | `discoveries` per user with place ids | Visit recording, achievements | Map/list, tour UI | Luna points to nearby discoveries | No location leakage across users | Discovery once, persistence | M | Ten discoverable landmarks each record once and appear in memories | P1 |
| Creator studio and marketplace | User-made decor, environments, fashion, jewellery with attribution and moderation | Crafting, design saves, wallet | Moderation, economy | `creations` with visibility/moderation/licence; listings | CRUD, review states, idempotent purchase | Studio, gallery, storefront | Luna curation | Private by default; no duplication; no real money | Moderation, ownership, double-spend | XL | A creation is published, moderated, purchased once and attributed to its creator | P2 |
| Voice conversation | Speech in/out with barge-in and mute | Browser TTS/STT hooks exist | Luna chat | Client speech around the existing chat API | Existing | Voice HUD states | LLM intent with validated actions | Mic only on explicit action; nothing stored | Permission denial, provider failure | M | A user speaks a command, hears the reply and can mute it persistently | P1 |
| Immersive environment | Richer lighting, reflections, particles, audio, animation blending | Day/night, weather, seasons, wind | Environment system | Client effects + persisted settings | None | Shader/audio/pose improvements with quality presets | None | Toggle for low-end devices; measure frame time | Visual/perf regression | L | Default preset shows richer weather and audio without measurable frame-time regression | P1 |
| Accessibility and devices | Text scale, subtitles, controller support, accessible prompts | Sensitivity, reduced motion, audio settings exist | Settings | Local preferences (+ optional server sync) | Optional preferences endpoint | Settings UI, subtitles for Luna speech, gamepad mapping | None | Must not weaken auth | Keyboard-only E2E, contrast | M | A keyboard-only user completes the core loop; text scale and subtitles apply everywhere | P1 |
| Personal dashboard | Daily summary, goals, wardrobe/home/shopping/social overview, reminders, achievements | Data exists in separate systems | Memories, reminders, wallet, progression | Aggregation over existing APIs | Thin aggregation or reuse | Dashboard panel | Luna daily summary | Own data only | Each widget matches its source | M | Every widget shows real data from its owning system | P2 |
| Autonomous world director | Spontaneous events, NPC-to-NPC relationship changes, venue reactions | NPC personas + schedules exist | Living NPCs, events | `world_events` + relationship deltas, bounded | Event generation rules | World reactions, notices | Optional LLM narration | Server-authoritative; no unbounded growth | Event bounds, determinism | L | NPCs occasionally hold a spontaneous activity and relationships evolve visibly | P3 |
| Adaptive Luna personality | Luna learns tone preferences from explicit feedback | Memory + preferences exist | Luna identity | Explicit preference rows, visible and deletable | Preference CRUD | Tone selector | Prompt shaping only | No inferred sensitive traits | Persistence, reset | M | A user picks a tone, it persists and can be reset | P3 |

---

## 5. Dependency map

```
Auth + user isolation (done)
 ├─ Luna identity/movement (done) ── Remote companions ── Social events
 ├─ Pets (done) ──────────────────── Shared memories ──── Dashboard
 ├─ Living NPCs (done) ───────────── World director
 ├─ Memories timeline (done) ─────── Careers ── Marketplace
 └─ Agents (done) ────────────────── Voice conversation ── Accessibility
Destinations ── Discovery ── Events ── Creator studio
```

## 6. This iteration's selection

P0-1, P0-2 and P0-3 are built now because together they make ORVYNE *remember and respond*: inhabitants remember the user, the user's history is unified, and specialised agents can act on that authorised context through Luna. They add no external dependency and each is verifiable locally.
