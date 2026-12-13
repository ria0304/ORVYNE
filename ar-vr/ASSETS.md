# ORVYNE asset licence list

Pack 1 adds **no third-party asset files** — no downloads, no copied
models, textures or audio. Everything below is generated at runtime.

| Asset / need | Source | Licence | Notes |
|---|---|---|---|
| Player avatar body & clothing | `src/lib/avatar.ts` parametric rig (project code) | Project code | Geometry generated at runtime; no external mesh |
| Neighbour figures (Pack 1) | Same `createAvatar` rig with per-NPC colours | Project code | Rigged, walk/idle animated by the rig |
| Luna follower | `src/game/world/scene.ts` sphere/torus geometry | Project code | No external mesh |
| Lane, home, Studio 12 | `src/game/world/scene.ts` (project code) | Project code | Three.js primitives |
| Neighbourhood buildings (Pack 1) | `src/game/world/neighbourhood.ts` | Project code | Procedural boxes with window grids, awnings, doors; shared emissive window material |
| NPC schedules/places | `src/game/world/npcSchedule.ts` | Project code | Data only |
| Sky, sun/moon, rain particles | `src/lib/environment.ts` | Project code | Points/lights generated at runtime |
| UI icons | Text glyphs (`◉ ▣ ⌂` …) in `src/game/ui/SideBar.tsx` | Project code | No icon pack |
| Sound (Pack 1) | `src/lib/audio.ts` WebAudio chimes | Project code | Synthesised oscillators; no sampled audio files |
| Fonts | Fraunces + Inter with system fallbacks (existing dependency) | SIL OFL 1.1 | Not CC0; pre-existing, unchanged by Pack 1 |

## Future CC0 proposals (not yet used)

Recorded in `ORVYNE_GAME_REDESIGN.md` §8.0. Nothing here has been
downloaded or shipped; each pack that needs richer art (Pack 2) must
check the specific pack's licence file and add a row above before use:

- Quaternius modular characters / nature packs — CC0 (proposed)
- Kenney furniture / UI / audio kits — CC0 (proposed)
- Poly Haven HDRIs and textures — CC0 (proposed)
- ambientCG materials — CC0 (proposed)
