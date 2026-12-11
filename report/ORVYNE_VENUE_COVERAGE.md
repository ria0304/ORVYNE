# ORVYNE Venue Coverage

**Date**: 2026-12-11
**Status**: COMPLETE for single-user exploration of all catalogue destinations (PARTIAL for in-venue multiplayer/NPCs)

## What was inspected

- `ar-vr/frontend/src/lib/worldDestinations.ts` — the catalogue (24 destinations, not 23).
- `ar-vr/frontend/src/lib/venues3d.ts` — venue blueprints, procedural asset factory, shell, colliders, interactives, disposal.
- `ar-vr/frontend/src/components/VenueExplorer.tsx` — first-person traversal, collision, interaction, streaming/LOD, exit.
- `ar-vr/frontend/src/pages/StudioPage.tsx` — catalogue cards, enter/exit, layout loading and editing.
- `ar-vr/frontend/tests/e2e/venue-studio.spec.ts`, `venue-performance.spec.ts`, `venue-coverage.spec.ts`.

## What was implemented

- 24 venue blueprints, one per destination: museum, wellness lounge, furniture atelier, shopping avenue, jewellery district, library, botanical glasshouse, entertainment arcade, residential courtyard, apartment lobby, waterfront harbour, mountain cabin, countryside greenhouse, technology hall, food market, beach, island pavilion, theme park, sports hall, art gallery, historical quarter, concert hall, theatre, festival ground.
- 10 additional procedural assets (boat, fireplace, terminal, market stall, beach umbrella, carousel horse, gym rack, grand piano, theatre stage, festival lantern) plus collision radii.
- Each venue has a distinct palette and layout, 12–29 props, four interactives, an entrance, a spawn, wall/prop colliders and a disposal path.
- Luna follows the owner inside each venue using that venue's colliders.

## What was tested

| Test | Result |
|---|---|
| Blueprint invariants for every venue (unique destination, bounds, props ≥ 10, interactives ≥ 4, unique keys, in-bounds interactives) | passed |
| Every venue builds, disposes to zero children, and spawns clear of prop colliders | passed (this test found and fixed five overlapping spawns) |
| Every catalogue card offers "Enter 3D venue" and no "no venue yet" label remains | passed |
| Real browser: enter all 24 venues one by one, unique venue id each time, canvas visible, HUD fps, Luna present, clean exit, no page errors | **passed in 45.2 s** |
| Enter → edit → marquee select → save → return with persisted object → second account isolation → exit | passed |
| Venue performance | 60 fps, 16.67 ms avg, p95 17.1 ms, 128 draws, 36 MB heap, 1240 ms open |

## Known limitations

- Venues are single-user: no avatar/companion presence inside them (venue scopes are not in the presence allow-list).
- No NPC inhabitants inside venues.
- Interactive object state is shared per venue location, but visitors cannot see each other.
- The venue existence test checks rendered canvas + frame loop; it does not visually grade art quality.

## Remaining blockers

- None external for single-user coverage.
- In-venue multiplayer requires the presence scope/protocol extension.

## Status

**COMPLETE** for "every destination loads a real, explorable, exitable 3D scene"; **PARTIAL** for shared presence inside venues.
