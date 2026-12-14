# assets_incoming — drop real art here (Pack 2b)

This folder is empty by design. The game ships with fully procedural art;
to upgrade to real CC0 assets, drop licensed files here and run the checker.
Nothing in this folder is used by the game until it passes `npm run assets:check`
and is written into the generated manifest — **an asset without its licence
row never ships** (see `report/ar-vr/ASSETS.md`).

## How to add a pack

1. Create one subfolder per pack, e.g. `assets_incoming/quaternius-nature/`.
2. Put the files in it: `.glb`/`.gltf` characters or props, `.hdr` HDRI,
   `.png`/`.jpg`/`.webp` textures.
3. Add a `LICENCE.txt` (or `LICENSE`, `COPYING`, `LICENSE.txt`, …) **in the
   same folder** containing the licence text or a pointer to it (copyright
   holder, licence name/URL, date accessed). One licence file per pack.
4. From `ar-vr/frontend`, run:

   ```bash
   npm run assets:check
   ```

   The checker verifies each pack has a licence file, validates glTF/GLB
   files (skeleton joints vs the shared rig, triangle counts, texture/image
   inventory), reports whether compression tooling (`gltfpack`/`toktx`) is
   available, appends a licence row per pack to `report/ar-vr/ASSETS.md`,
   and regenerates `frontend/src/lib/assetPackManifest.json`. Only packs
   that pass licence + validation enter the manifest the game loader reads.
5. Review the diff (ASSETS.md rows + manifest), then commit both if you
   want the assets in the build. Optional: `npm run assets:check -- --compress`
   writes meshopt-optimised copies next to the originals (`.opt.glb`) when
   `gltfpack` is installed; originals are never overwritten.

## What the game does with valid packs

- **Characters** (`.glb` with a skin): loaded through the existing avatar
  GLB path — the skeleton must expose the shared rig joints
  (hips/spine/head/arms/legs, see `src/lib/avatarRig.ts`), and the model is
  scaled to the avatar height. Bad rigs are rejected with a reason, never
  silently T-posed.
- **Props** (`.glb` without a skin): loaded as placeable objects through the
  existing furniture/GLB loaders.
- **HDRI** (`.hdr`): used as image-based lighting via PMREM when a valid
  pack provides one; otherwise the procedural sky runs as today.
- **Textures**: referenced by the glTFs above; loose textures are inventoried
  by the checker for the licence record.

If no valid pack exists (the current state), the loader returns nothing and
the game keeps its procedural art — that path is unit-tested.

## Licensing rules

- CC0 / public-domain packs are the goal (Quaternius, Kenney, Poly Haven,
  ambientCG were the original proposals). Record the exact licence from the
  pack's own file in `LICENCE.txt` — do not rely on a website summary.
- One pack = one folder = one licence file. Mixed-licence folders will fail
  the checker (licence file present but validation/attribution unclear is
  still blocked: fix the folder split first).
- Files with no licence file are reported as `missing-licence` and excluded
  from the manifest, no matter how good they look.
