# ORVYNE — Art Direction Bible (Pack 2, F2.1)

One page. Every new asset, material and UI surface in ORVYNE follows this doc.
CSS tokens live in `frontend/src/styles/tokens.css`; the 3D-side mirror of the
same values lives in `frontend/src/game/art/palette.ts` (keep the two in sync —
`palette.test.ts` guards the hex values).

## Palette

| Token | Hex | Used for |
|---|---|---|
| Obsidian (base) | `#0a0b10` | World base, deep backgrounds — never pure black text fields |
| Charcoal (elevated) | `#11131a` / `#161922` | Buildings in shade, panels |
| Champagne gold | `#d8b98a` (bright `#f0d9b5`) | Hairlines, signage, rewards, the "ORVYNE" frame — highlights only, never body fills at large area |
| Ivory | `#f4efe7` | Primary text/type on dark surfaces |
| Muted text | `#a6a7b0` | Secondary text |

Domain accents (small areas only — badges, rings, garment tags):
jade `#7fbfa8` (WYA wardrobe) · amber `#e0a86a` (TryOn fitting) ·
amethyst `#b49ae0` (VELARIS jewellery) · rose `#e08aa8` (Luna).

## Shape language

- Architecture: softened boxes — plinths, cornices, bay windows, hip/flat
  roofs, framed window grids. Nothing razor-sharp reads "placeholder cube";
  every building gets at least a base, a window rhythm and a roof line.
- Characters: rounded parametric forms (no hard capsule look) — sphere head,
  tapered limbs, garment shells that drape. Distinct silhouettes per person
  via form (human/elf/cat), palette and outfit, never via body-type scoring.
- Props: chunky, readable at 10 m. If it can't be read from the Lane, it
  doesn't ship.

## Material rules

- Matte first: roughness 0.7–1.0 for walls, wood, fabric. Gloss is reserved
  for glass, wet road in rain, jewellery metal and mirror.
- Colour is in the albedo, not in emissive. Emissive is for things that make
  light: lamps, lit windows, signs, Luna's eye/ring.
- One shared material per repeated role (lit windows, lamp heads, foliage)
  so night-time intensity changes are a single uniform, not a hunt.
- Canvas-painted textures (signs, posters) are generated at runtime —
  no downloaded image files in the procedural packs (Pack 2b may add
  CC0 files, licence logged in `ASSETS.md` before shipping).

## Lighting moods

| Moment | Sky | Sun | Practicals |
|---|---|---|---|
| Dawn (06:00–08:00) | Warm horizon, cool top | Low, golden, long shadows | Lamps fading off, windows dimming |
| Noon | Pale blue / overcast grey in rain | High, neutral | Off |
| Dusk (17:00–19:00) | Amber→indigo gradient | Very low, deep gold | Lamps + windows + café + signs on — the Lane's signature hour |
| Night | Deep blue-black | Moon only | All practicals on; fog carries silhouettes |
| Rain | Grey, flattened | Dimmed ×0.4 | Wet road (roughness drops), puddle sheen, reflections doubled |

The street must never read as a black slot at any hour: exposure follows
daylight (see `quality.ts`/`environment.ts`), ambient fill lifts shadowed
frontages in the morning.

## UI motion rules

- Durations from tokens: fast 160 ms, base 280 ms, slow 520 ms; easing
  `--ory-ease` (out-expo curve). Nothing teleports: drawers slide, numbers
  count, stars pop with a gold sweep.
- Reduced motion: system `prefers-reduced-motion` collapses durations and
  disables grain/speed-blur in the grade pass. No flashing above 3/sec.
- Colour-blind safety: state is never colour-only (icons/text labels carry
  meaning too); the five domain accents differ in lightness as well as hue.

## Asset rules (Pack 2 / 2b)

- Procedural-first (Three.js primitives + canvas textures, project code).
- Future CC0 (Quaternius, Kenney, Poly Haven, ambientCG): check the pack's
  own licence file, log it in `ASSETS.md` *before* the file ships, prefer
  glTF + Draco/meshopt and KTX2. Characters must pass `lib/avatarRig`
  (`verifyRig`/`fitGlbToHeight`) before replacing the parametric rig.
