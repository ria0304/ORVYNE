# ORVYNE Architecture Decision Records

Each record: context, decision, alternatives, consequences. Status is one of Proposed, Accepted, Superseded. No records are invented as "Accepted" without the decision actually being made in this redesign.

---

## ADR-001 - Keep the existing web stack; add a world runtime instead of a game engine

- **Status:** Accepted
- **Context:** The client is React 19 + Three.js with 444 unit tests and a large working world UI. The task forbids replacing Three.js without detailed justification.
- **Decision:** Introduce a runtime layer (`frontend/src/world`) inside the existing client. Do not adopt Unity/Unreal/Godot.
- **Alternatives:** (A) polish the dashboard; (B) rewrite on a game engine; (C) runtime in existing client.
- **Consequences:** Lower risk and effort; must discipline the runtime to avoid React re-render costs (state lives in refs/stores, not per-frame React state). Engine-grade physics remains out of scope.

## ADR-002 - One coordination database stays; no database merge or split

- **Status:** Accepted
- **Context:** 78 tables already serve identity, world, economy, social, progression and Luna in one coordination DB. Downstream services have their own DBs.
- **Decision:** Keep the coordination DB as the world's persistent store. Add tables/columns additively. Never merge downstream databases, never split the coordination DB for architectural aesthetics.
- **Alternatives:** per-domain databases; merge everything into one.
- **Consequences:** Transaction boundaries stay simple (one DB for cross-domain world state). Scale-out is via Postgres and connection pooling, not sharding (not needed yet).

## ADR-003 - The gateway remains the single trust boundary

- **Status:** Accepted
- **Context:** Browser → gateway only; downstream credentials are coordinated by the gateway.
- **Decision:** All world-state writes that matter go through the authenticated gateway. Downstream services stay behind adapters.
- **Consequences:** One place for authorization; gateway is a scaling hot spot that must be kept stateless (sessions already in DB).

## ADR-004 - Server-authoritative persistent state, client-predicted local movement

- **Status:** Accepted
- **Context:** Multiplayer presence already clamps/validates positions but does not simulate.
- **Decision:**
  - Server owns: identity, home layout, world objects, inventory, economy, social relationships, NPC state, story progress, progression.
  - Client predicts: local player movement and animation (immediate feel).
  - Server validates consequential actions (purchases, object state transitions, activity completion, trades).
  - Shared objects use explicit ownership + version fields.
  - Private home data is never shared through presence.
- **Alternatives:** fully server-authoritative movement (heavy, unnecessary for a lifestyle world); fully client-authoritative (unsafe for economy/objects).
- **Consequences:** Movement stays smooth; abuse surface for persistent state is bounded. Reconciliation for remote players is periodic snapshots, not lockstep.

## ADR-005 - Destination lifecycle is uniform and data-driven

- **Status:** Accepted
- **Context:** 26 catalogue destinations already have 26 interior blueprints, but entry is ad hoc (`VenueExplorer` mounted from `StudioPage` state) and there are two parallel destination concepts (`worldDestinations` and `district` venues).
- **Decision:** One `DestinationDescriptor` contract and one session lifecycle (`discover → load → initialize → enter → interact → persist → exit → unload`). Reuse scene components.
- **Alternatives:** keep separate implementations per destination; merge everything into one giant scene.
- **Consequences:** New destinations are data + a blueprint, not code. The existing `VenueExplorer` becomes a consumer of the lifecycle rather than its owner.

## ADR-006 - One typed world event envelope

- **Status:** Accepted
- **Context:** Events exist in fragments (`presence` outbox, `ActivityEvents`, `ProgressionEvent`, `emit_world_event`) with no shared contract.
- **Decision:** Define `WorldEvent { id, kind, source, destinationId, actorId, timestamp, payload }` in the client runtime and a matching server-side activity event contract. Existing stores remain the sinks.
- **Alternatives:** keep ad-hoc call sites; introduce Kafka/NATS (rejected: infrastructure without need).
- **Consequences:** New activities need a definition, not gateway edits. Event ordering is per-source; no global ordering guarantee.

## ADR-007 - Progression unifies three stores, without forced grinding

- **Status:** Accepted
- **Context:** Mastery XP (server), activity history (server) and the browser journey are disconnected.
- **Decision:** Server records journey/quest progress. World activities emit events that (a) append to activity history, (b) award mastery XP via existing rules, (c) advance journey/quests. Essential functionality is never gated behind XP or payment.
- **Alternatives:** client-only journey (current, not authoritative); XP-gated access (rejected).
- **Consequences:** Cross-device progress. Need an explicit mapping table from activity → progression event.

## ADR-008 - Luna is one companion system with explicit live/fallback modes

- **Status:** Accepted
- **Context:** Luna exists in the gateway (10 modules), WYA (LLM router) and luna-stylist (standalone BFF/UI).
- **Decision:** Gateway Luna orchestration is the single companion authority for context, memory and tools. WYA is one inference provider behind an adapter. The world must run when Luna is unavailable.
- **Alternatives:** merge all Luna code; keep three independent Lunas.
- **Consequences:** Provider swaps are possible; UI must always show mode/source honestly.

## ADR-009 - Avatar identity has one authority

- **Status:** Accepted
- **Context:** Appearance logic is duplicated in gateway profile, frontend model/identity modules, TryOn and the avatar studio.
- **Decision:** `avatar_profiles` is authoritative; the frontend derives every surface from it via one identity module; TryOn and wardrobe consume the same identity.
- **Consequences:** No per-surface avatar forks. Photo-derived and parametric generation are labeled honestly (not photogrammetry).

## ADR-010 - Multiplayer scales by extending presence, not by claiming MMO capacity

- **Status:** Accepted
- **Context:** Presence is a validated single-process hub with a DB outbox; Redis adapter unverified.
- **Decision:** Add destination scopes and session state on the existing design. Capacity claims must come from load tests; none are made in this redesign.
- **Consequences:** Works for small shared instances (the product's realistic scope). Large-scale sharding is future work.

## ADR-011 - AI capabilities are optional modules

- **Status:** Accepted
- **Context:** Many models are checkpoint-blocked (`ORVYNE_DEPENDENCY_READINESS.md`).
- **Decision:** Every AI capability is registered in a model registry with readiness; the world uses deterministic fallbacks and labels them. Model unavailability never blocks entry or movement.
- **Consequences:** Honest UX; gradual upgrades as checkpoints/keys arrive.

## ADR-012 - Economy is server-authoritative and auditable

- **Status:** Accepted
- **Context:** `mall.py` already implements locked transactional purchases, idempotency and an append-only ledger.
- **Decision:** No visual game mechanic may bypass wallet/ledger validation. In-world shop interactions call the same server operations as any other purchase.
- **Consequences:** Slower than "optimistic credit", but auditable and correct.

## ADR-013 - Strangler migration; every stage stays shippable

- **Status:** Accepted
- **Context:** A big-bang rewrite would destroy verified functionality.
- **Decision:** Each migration stage leaves the application working and tested. Old paths are removed only after the replacement is verified.
- **Consequences:** Temporary duplication (e.g. journey in client + server) is explicit, listed and removed on a schedule.
