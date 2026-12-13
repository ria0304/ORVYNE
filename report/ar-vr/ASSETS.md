# ORVYNE asset licence list

Packs 1–2 add **no third-party asset files** — no downloads, no copied
models, textures or audio. Everything below is generated at runtime.
(Pack 2 was done as a procedural art pass under the local-only rule; see
the CC0 note at the bottom.)

| Asset / need | Source | Licence | Notes |
|---|---|---|---|
| Player avatar body & clothing | `src/lib/avatar.ts` parametric rig (project code) | Project code | Geometry generated at runtime; no external mesh |
| Neighbour figures (Packs 1–2) | Same `createAvatar` rig; Pack 2 adds per-NPC avatar forms (human/elf/cat) and worn outfits from `npcSchedule.ts` | Project code | Rigged, walk/idle animated by the rig; garments are rig-generated meshes |
| Luna follower | `src/game/world/scene.ts` sphere/torus geometry | Project code | No external mesh |
| Lane, home, Studio 12 | `src/game/world/scene.ts` (project code) | Project code | Three.js primitives |
| Neighbourhood buildings (Packs 1–2) | `src/game/world/neighbourhood.ts` | Project code | Structured procedural buildings: stone plinths, framed window grids, bay windows, chimneys, hip/flat roofs, awnings, doors; shared emissive window material. No longer plain boxes |
| Street trees (Pack 2) | `makeTree` in `neighbourhood.ts` | Project code | Tapered cylinder trunks with clustered sphere canopies |
| Painted signs (Pack 2) | Canvas-generated textures (`signTexture` in `neighbourhood.ts` / `scene.ts`) | Project code | Text drawn at runtime; no image files |
| NPC schedules/places | `src/game/world/npcSchedule.ts` | Project code | Data only |
| Sky, sun/moon, rain particles | `src/lib/environment.ts` | Project code | Points/lights generated at runtime |
| UI icons | Text glyphs (`◉ ▣ ⌂` …) in `src/game/ui/SideBar.tsx` | Project code | No icon pack |
| Sound (Pack 1) | `src/lib/audio.ts` WebAudio chimes | Project code | Synthesised oscillators; no sampled audio files |
| Street props, skyline, posters, puddles (Pack 2) | `src/game/world/props.ts` (project code) | Project code | Café tables, planters, bins, bicycle, canvas poster boards, window display; skyline blocks with instanced lit windows (shared geometry/materials); glossy puddle discs. All procedural |
| Art-direction tokens (Pack 2) | `src/game/art/palette.ts` + `report/ar-vr/ART_DIRECTION.md` | Project code | Colour tokens mirroring `tokens.css`; data only |
| Luna voice (Pack 2) | Browser device voices via Web Speech API (`src/game/luna/lunaVoice.ts`) | Platform-provided | No audio files shipped; synthesis uses voices installed on the player's device, opt-in, nothing uploaded |
| Fonts | Fraunces + Inter with system fallbacks (existing dependency) | SIL OFL 1.1 | Not CC0; pre-existing, unchanged by Pack 1 |

## Future CC0 proposals (not yet used)

Recorded in `ORVYNE_GAME_REDESIGN.md` §8.0. Nothing here has been
downloaded or shipped. Pack 2 was completed procedurally instead (see
table above) because this workspace works on local files only. To adopt
real CC0 files later: supply/download the pack, verify the specific
licence file inside it, add a table row above *before* shipping, and run
it through the existing rig verification (`lib/avatarRig` —
`verifyRig`/`fitGlbToHeight`) for characters:

- Quaternius modular characters / nature packs — CC0 (proposed)
- Kenney furniture / UI / audio kits — CC0 (proposed)
- Poly Haven HDRIs and textures — CC0 (proposed)
- ambientCG materials — CC0 (proposed)
