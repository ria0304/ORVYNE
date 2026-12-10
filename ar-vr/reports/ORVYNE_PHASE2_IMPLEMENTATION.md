# ORVYNE Phase 2 Implementation

**Date**: 2026-12-10 · **Repository**: local ORVYNE monorepo · **Scope**: `ar-vr/` (gateway + unified frontend)
**Roadmap**: `ORVYNE_PHASE2_FEATURE_ROADMAP.md`

This report covers the two vertical slices built in Phase 2: the **virtual pet ecosystem** and **Luna reminders/scheduling**. Everything claimed here was executed locally and is covered by tests; features from the roadmap that were not built are listed in section 2 and are not claimed as done.

---

## 1. Features implemented

### 1.1 Virtual pet ecosystem (roadmap P0-1)

**Persistence and ownership**
- New gateway-owned `pets` table: one row per adopted animal, unique `(user_id, pet_id)`, owned by exactly one user.
- Up to two pets per account; the limit is enforced inside a per-user lock so concurrent adoptions cannot exceed it.
- `pet_events` is an append-only care history (adoption and every care action).
- All lookups are scoped by the authenticated user; a foreign pet id returns **404**, never 403, so another user's pet ids are not confirmed to exist.

**Server-authoritative needs**
- Needs (`fullness`, `happiness`, `energy`, `hygiene`, `bond`) decay with real elapsed time since the last care action, capped at 72 hours so a long absence does not erase a pet's bond.
- Care actions (`feed`, `play`, `groom`, `rest`, `walk`, `train`) have different effects and independent cooldowns (60–300 s), all validated server-side. The browser can never grant itself a care effect.
- A prioritised mood (`sleepy`, `hungry`, `happy`, `sad`, `content`) is computed from needs and drives both the UI and the 3D behaviour.

**Frontend**
- Pets panel in the world HUD (opened from Luna's HUD actions): adoption with species and name, need bars, mood, cooldown-aware care buttons that count down live, rename, accessory selection and coat swatches. Loading, empty and error states are explicit.
- All writes are optimistic with rollback and a visible error message on failure.

**3D**
- Procedural low-poly dog, cat and bird (no external assets), with leg/wing/tail animation, blinking, mood-dependent movement and toggleable accessories.
- Pets inhabit the home: they wander around the home anchor, follow their owner when left far behind, seek a bed/armchair/pet bed when sleepy, avoid walls and furniture using the shared collider-aware steering, and react to Luna when close.
- One mesh per `pet_id`: updates mutate in place, removal disposes geometry and materials, and no duplicate pet is spawned on re-render.
- New placeable furniture: `pet bed` and `pet bowl`.
- The whole 3D behaviour is AI-independent.

**Luna integration**
- Two new read-only Luna tools: `get_pets` and `get_reminders`, so Luna can answer questions about the owner's pets and schedule through the existing authorised tool registry.

### 1.2 Luna reminders and personal scheduling (roadmap P0-2)

**Persistence and ownership**
- New `luna_reminders` table, unique `(user_id, reminder_id)`, indexed by user and due time.
- Create/list/complete/delete endpoints are owner-scoped; foreign ids return 404. Completion is idempotent.
- Validation: text 1–200 visible characters, due date strictly in the future and at most 365 days ahead, unknown fields rejected.

**Natural-language parsing (pure client module)**
- Understands: `remind me to X in N minutes/hours/days`, `remind me in N hours to X`, `remind me at 18:30 to X`, `remind me to X at 7pm`.
- Absolute times in the past roll to tomorrow; contradictory time expressions are refused; a reminder without a time is refused with a helpful message instead of being silently sent to the chat provider.

**Delivery**
- Luna's controller handles reminder requests locally (no LLM call), creates the reminder through the gateway, and confirms with the parsed due time.
- A 15-second client check announces a due reminder exactly once through Luna's existing speech channel (voice + in-world speech bubble). The announced set is per client session.
- A reminders panel in the home studio lists pending reminders with due descriptions, complete and delete actions.

---

## 2. Features partially implemented or not implemented

| Item | Status | Notes |
|---|---|---|
| Pet needs decay | Implemented on read | No background worker; values are recomputed whenever the API is called. The UI reflects them after fetch/care. |
| Pets in multiplayer | Not implemented | Only the local owner's pets render; visitors do not see them yet. |
| Pet care economy | Not implemented | Care actions are free (cooldown-limited), not paid with inventory items. |
| Pet training/walking in the world | Partial | The actions exist and affect needs; there is no dedicated walk activity in the world.
| Reminder background delivery | Not implemented | Announcements require the ORVYNE tab to be open; no push/email. |
| Reminder editing | Not implemented | Create, complete and delete only. |
| Remote Luna, smart-home scenes, home activities, destinations, events, dashboard, creator studio | Not implemented | Planned in the Phase 2 roadmap. |

---

## 3. Files created and modified

### Backend (`ar-vr/backend`)
| File | Change |
|---|---|
| `app/database.py` | Added `Pets`, `PetEvents`, `LunaReminders` models |
| `app/pet_service.py` | **New**: needs decay, care actions/cooldowns, adoption limit, ownership |
| `app/luna_reminders.py` | **New**: reminder validation, CRUD, UTC serialisation |
| `app/schemas.py` | Added `PetAdoptBody`, `PetUpdateBody`, `PetCareBody`, `ReminderCreateBody`; `datetime` import |
| `app/main.py` | Pet and reminder routes; imports |
| `app/luna_tools.py` | Registered read-only `get_pets` and `get_reminders` tools |

### Backend tests
| File | Change |
|---|---|
| `ar-vr/tests/test_pets.py` | **New**: 15 tests |
| `ar-vr/tests/test_luna_reminders.py` | **New**: 13 tests |
| `ar-vr/tests/test_luna_tools.py` | Extended with 2 tests for the new tools |

### Frontend (`ar-vr/frontend`)
| File | Change |
|---|---|
| `src/lib/pets.ts` | **New**: types, validation, needs/mood/cooldown helpers |
| `src/lib/pets.test.ts` | **New**: 8 tests |
| `src/lib/petBehaviour.ts` | **New**: deterministic wander/follow/rest behaviour |
| `src/lib/petBehaviour.test.ts` | **New**: 8 tests |
| `src/lib/petModel.ts` | **New**: procedural 3D pet, animation, accessories, disposal |
| `src/lib/lunaReminders.ts` | **New**: parser, normalisation, due selection, due description |
| `src/lib/lunaReminders.test.ts` | **New**: 10 tests |
| `src/lib/lunaFollow.ts` | Steering is now parameterised (`maxSpeed`, `stopDistance`) and reused by pets |
| `src/lib/furniture.ts` | Added `pet bed` and `pet bowl` furniture types |
| `src/components/PetsPanel.tsx` | **New**: adoption, care, customisation UI |
| `src/components/LunaRemindersPanel.tsx` | **New**: reminder list with complete/delete |
| `src/components/LunaHUD.tsx` | Added the Pets entry point |
| `src/components/ThreeViewer.tsx` | Pet layer, per-pet behaviour and animation, Luna-pet reactions |
| `src/hooks/useHUD.ts` | Added the `pets` world panel |
| `src/hooks/useLunaController.ts` | Local reminder parsing/execution in the command router |
| `src/hooks/WorldHud.tsx` | Luna prompt hint mentions reminders |
| `src/pages/BatissePage.tsx` | Pet and reminder state, API wiring, panels, due announcements |
| `tests/e2e/pets.spec.ts` | **New**: 2 browser tests |
| `tests/e2e/luna-reminders.spec.ts` | **New**: 1 browser test |

---

## 4. Architectural changes

- **One mover-steering module for multiple entities.** `lunaFollow.ts` is now a general collider-aware steering primitive (speed/stop distance are inputs). Pets reuse it instead of duplicating wall avoidance and recovery.
- **Pets follow the existing user-ownership pattern.** The gateway is the only writer of pet state; the 3D layer is a projection of the API list keyed by `pet_id`, which prevents duplicate entities.
- **Reminder intelligence is split from delivery.** Parsing is pure and local, persistence is server-authoritative, and delivery reuses Luna's existing speech/bubble channel rather than adding a second notification system.
- **Luna's tool registry is the integration point** for the new domains, keeping one permission model.

## 5. Database changes

- `pets` (`user_id`, `pet_id`, `species`, `name`, `coat_color`, `accessory`, `needs` JSON, `cooldowns` JSON, `last_cared_at`, timestamps; unique `ux_pets_user_pet`).
- `pet_events` (append-only history).
- `luna_reminders` (`user_id`, `reminder_id`, `text`, `due_at`, `completed_at`, timestamps; unique `ux_luna_reminders_user_reminder`).

All are additive tables created by `Base.metadata.create_all`; no existing table or column was altered.

## 6. API changes

| Method | Path | Notes |
|---|---|---|
| `GET` | `/api/pets` | List own pets with needs/mood/cooldowns and the adoption limit |
| `POST` | `/api/pets/adopt` | Adopt (`species`, `name`, optional `coat_color`) |
| `PUT` | `/api/pets/{pet_id}` | Rename / accessory / coat colour |
| `POST` | `/api/pets/{pet_id}/care` | `feed`, `play`, `groom`, `rest`, `walk`, `train` |
| `GET` | `/api/luna/reminders` | List own pending reminders (`include_completed` optional) |
| `POST` | `/api/luna/reminders` | Create (`text`, `due_at` ISO timestamp) |
| `POST` | `/api/luna/reminders/{reminder_id}/complete` | Mark complete (idempotent) |
| `DELETE` | `/api/luna/reminders/{reminder_id}` | Delete |

All routes require the ORVYNE JWT and are scoped to its user.

## 7. Tests executed and results

| Check | Result |
|---|---|
| Backend pytest (excluding the two WebSocket deadlock files) | **422 passed, 8 skipped, 0 failed** (34.8 s) |
| Frontend Vitest | **338 passed in 47 files** |
| TypeScript `tsc --noEmit` | **passed** |
| Production build | **passed** (326 ms) |
| Playwright: `luna-chat`, `luna-companion`, `pets`, `luna-reminders` | **18 passed** (2.3 min) |
| Playwright `pets.spec.ts` after adding a no-page-error assertion while the 3D world runs with a pet | **2 passed** |

Test coverage added in this phase: 15 pet backend tests, 13 reminder backend tests, 2 Luna tool tests, 26 frontend unit tests and 3 browser tests.

## 8. Known limitations

- Needs are decayed on read; there is no background scheduler, so nothing changes until the client talks to the gateway.
- Pets are not synchronised to visitors in multiplayer.
- Reminder announcements only run while the ORVYNE tab is open, and each reminder is announced once per client session.
- The reminder parser supports common English phrasings; anything else is refused honestly rather than guessed.
- Pet 3D integration is verified by unit tests plus a browser run with no page errors; there is no visual assertion of the mesh itself.
- The full Playwright suite was not re-run; targeted Luna/pet/reminder specs were.
- The two WebSocket pytest files remain blocked by the Starlette `TestClient` deadlock (pre-existing).

## 9. External dependencies

None added. The work uses only the existing FastAPI/SQLAlchemy/React/Three.js stack and local SQLite. No new service, credential or cloud dependency was introduced.

## 10. Recommended Phase 3

1. **Remote Luna and pets** through the presence channel with owner-scoped identity and no private data in payloads.
2. **Smart-home scenes** (lamps, curtains, appliances, audio) wired to furniture world state and Luna tools.
3. **Home activities**: cooking from inventory, reading progress, painting into the capture/gallery system, gardening stages.
4. **Destinations**: give ten neighbourhood venues one real interaction each.
5. **Social events**: parties, housewarmings and shared photography on top of the visit/permission system.
6. **Dashboard and Discovery** as aggregators over the now-richer systems.
7. Performance profiling and geometry LOD before adding heavier interiors.
