# Neighbourhood Destination Status

**Date**: 2026-12-11
**Catalogue**: `ar-vr/frontend/src/lib/worldDestinations.ts` (24 destinations)
**Venue blueprints**: `ar-vr/frontend/src/lib/venues3d.ts` (24 blueprints, one per destination)
**Explorer**: `ar-vr/frontend/src/components/VenueExplorer.tsx`

> The planning documents say "23 destinations"; the actual catalogue contains **24**. This report uses the real count.

## Status: every destination is explorable

Each venue is a real Three.js interior with:
- an architectural shell (floor, ceiling, walls, entrance opening) and lighting;
- its own palette, size and prop layout (12–29 props, not one generic room);
- four interactive objects wired to the gateway state machine (`/api/world/objects`);
- a spawn point clear of prop colliders (asserted by test);
- collision against walls and props, keyboard + gamepad movement, touch controls;
- the shared streaming/LOD policy and a performance HUD;
- an exit that returns to the Studio catalogue without a reload;
- a `dispose()` path that detaches every child (asserted for all 24).

| # | Destination | Category | Venue name | Style | Props | Interactives | Status |
|---:|---|---|---|---|---:|---:|---|
| 1 | Luxury Residential District | residential | Luxury Residential District | gallery | 15 | 4 | COMPLETE |
| 2 | Modern Apartment Complex | residential | Modern Apartment Complex | atelier | 13 | 4 | COMPLETE |
| 3 | Waterfront Residences | residential | Waterfront Residences | lounge | 12 | 4 | COMPLETE |
| 4 | Mountain Retreats | residential | Mountain Retreats | atelier | 12 | 4 | COMPLETE |
| 5 | Countryside Villas | residential | Countryside Villas | lounge | 13 | 4 | COMPLETE |
| 6 | Luxury Shopping Avenue | commercial | Luxury Shopping Avenue | gallery | 21 | 4 | COMPLETE |
| 7 | Jewellery District | commercial | Jewellery District | gallery | 18 | 4 | COMPLETE |
| 8 | Furniture Market | commercial | Furniture Market Atelier | atelier | 19 | 4 | COMPLETE |
| 9 | Technology Centre | commercial | Technology Centre | atelier | 12 | 4 | COMPLETE |
| 10 | Libraries & Bookstores | commercial | Libraries & Bookstores | lounge | 22 | 4 | COMPLETE |
| 11 | Food Markets | commercial | Food Markets | atelier | 13 | 4 | COMPLETE |
| 12 | Entertainment Complex | commercial | Entertainment Complex | atelier | 17 | 4 | COMPLETE |
| 13 | ORVYNE Beach | recreational | ORVYNE Beach | lounge | 12 | 4 | COMPLETE |
| 14 | Island Getaway | recreational | Island Getaway | lounge | 12 | 4 | COMPLETE |
| 15 | Botanical Gardens | recreational | Botanical Gardens Glasshouse | lounge | 18 | 4 | COMPLETE |
| 16 | Theme & Amusement Parks | recreational | Theme & Amusement Parks | atelier | 14 | 4 | COMPLETE |
| 17 | Sports Complex | recreational | Sports Complex | atelier | 13 | 4 | COMPLETE |
| 18 | Wellness Centre | recreational | Wellness Centre | lounge | 17 | 4 | COMPLETE |
| 19 | ORVYNE Museum | cultural | ORVYNE Museum | gallery | 29 | 4 | COMPLETE |
| 20 | Art Galleries | cultural | Art Galleries | gallery | 15 | 4 | COMPLETE |
| 21 | Historical Quarter | cultural | Historical Quarter | gallery | 14 | 4 | COMPLETE |
| 22 | Concert Venues | cultural | Concert Venues | atelier | 12 | 4 | COMPLETE |
| 23 | Theatres | cultural | Theatres | gallery | 12 | 4 | COMPLETE |
| 24 | Cultural Festivals | cultural | Cultural Festivals | lounge | 14 | 4 | COMPLETE |

"COMPLETE" here means: the venue exists, builds, disposes, is reachable from the catalogue, and supports movement, interaction and exit. It does **not** mean multiplayer presence or NPCs exist inside it.

## Verification

| Check | Command | Result |
|---|---|---|
| One blueprint per catalogue destination, unique names/descriptions, in-bounds interactives, spawn clear of prop colliders | `npx vitest run src/lib/venues3d.test.ts` | **9 passed** |
| Every catalogue card offers a 3D venue; no "Discovery catalogue only" label remains | `PLAYWRIGHT_CHANNEL=chrome npx playwright test tests/e2e/venue-studio.spec.ts` | **2 passed** |
| Enter → edit → marquee select �� save → return with persisted object → second account sees none → exit | same spec | **passed** |
| Venue renders and reports real frame statistics | `venue-performance.spec.ts` | **passed** (1240 ms open, 60 fps) |

## Fixes made during this audit

The new all-venue spawn-clearance test found four venues where a prop collider overlapped the spawn point, which could trap the player on entry:

- `jewellery-district` (counter at the spawn) — spawn moved back;
- `waterfront-residences` (counter at the spawn) — spawn moved back;
- `countryside-villas` (bench at the spawn) — bench relocated;
- `food-markets` (counter at the spawn) — counter relocated;
- `cultural-festivals` (bench at the spawn) — bench relocated.

## Remaining limitations

- Venues are single-user spaces: no avatar/companion presence inside them yet (venue scopes are not part of the multiplayer scope allow-list).
- No NPC inhabitants inside venues.
- Interactives share state per venue location, so two visitors see the same door/light state but not each other.
- Memory across repeated enter/leave cycles is not yet measured (disposal is unit-tested, not GPU-profiled).
