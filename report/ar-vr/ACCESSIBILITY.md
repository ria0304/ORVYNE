# ORVYNE Accessibility Report

**Status: partial, not certified.** The interface has meaningful accessibility
work in it, but there is no automated audit wired into the project and no
assistive-technology verification has been recorded. This report states what
exists in code, what was checked, and what remains open.

**Last reviewed:** 2026-12-18
**Scope:** `ar-vr/frontend` (the game client). The FastAPI gateway serves JSON and
is covered by API tests, not by this UI report.

## What exists in the code

| Area | Evidence |
|---|---|
| Labelled 3D and touch surfaces | `WorldCanvas.tsx` labels the world canvas; `TouchControls.tsx` gives every movement button an `aria-label`. |
| Dialog semantics | `PauseMenu`, `StationWorkspace`, the HUD intro card, `EchoPanel` and the mission briefing use `role="dialog"` and (most) `aria-modal="true"` with an accessible name. |
| Form and control labels | Wardrobe, style and crafting panels label selects, inputs and icon buttons (`FashionPanels.tsx`, `StylePanels.tsx`, and others). A repository-wide grep finds several hundred `aria-*`/`role`/`alt` usages. |
| Reduced motion | CSS honours `prefers-reduced-motion` in `styles/game.css` and `styles/lane.css`; `WorldStreaming.ts` and `SideBar.tsx` check it in JavaScript; `quality.ts` drops film grain when reduced motion is requested. |
| Colour-independent cues | Palette membership dots carry an `aria-label`, not colour alone. |
| Image alternatives | The `<img>` elements found in the client (`EventsPanel`, `PhotoAvatarFlow`) provide `alt` text. |

A grep count is evidence of intent, not proof of coverage.

## What is missing or unverified

- **No automated audit.** `axe-core`/`@axe-core/playwright` is not a dependency and
  no accessibility spec exists in `tests/e2e`.
- **No screen-reader pass.** Keyboard-only play and NVDA/VoiceOver runs have not
  been recorded.
- **No contrast audit.** Colours live in `styles/tokens.css`; contrast ratios
  against WCAG 2.2 AA have not been measured.
- **Focus management is unverified.** Dialogs declare themselves modal, but I did
  not find tests proving focus is trapped inside them and returned to the opener
  on close.
- **The core loop is inherently visual.** Walking the Lane, entering a venue,
  trying outfits and talking to Luna are rendered in WebGL. The canvas has a
  label, but there is no non-visual equivalent of the world, so a blind player
  cannot complete the main loops today.
- **Reduced-motion coverage is partial.** CSS animations are covered in the
  stylesheets that were checked; canvas animation and camera motion have only
  the `SideBar`/`WorldStreaming` checks.
- **Live-region announcements** for game events (arrival, outfit saved, Luna
  reply) were not found in a targeted grep.

## How to run an audit

```bash
cd ar-vr/frontend
npm install --save-dev @axe-core/playwright   # not currently a dependency
npx playwright test                          # after adding an axe spec
```

Suggested first axe spec: open the signed-in shell, scan the title screen, the
HUD, the wardrobe drawer and the Luna drawer, and fail on `serious`/`critical`
violations. Manual checklist to pair with it:

1. Keyboard-only: reach and operate the four loops; open and close every drawer.
2. Focus: confirm trap + return for each `role="dialog"` surface.
3. Screen reader: title screen, HUD, wardrobe, Luna chat, error messages.
4. Contrast: tokens against AA (4.5:1 text, 3:1 large text/UI).
5. Reduced motion: OS setting on; confirm camera, cloth and UI animation settle.

## Acceptance checklist

- [ ] axe scan of the four core-loop screens with zero serious/critical findings
- [ ] keyboard-only run of walk → venue → outfit → Luna
- [ ] focus trap/return tests for every dialog
- [ ] contrast audit of `styles/tokens.css`
- [ ] reduced-motion pass over canvas animation
- [ ] one recorded screen-reader session
