# Cross-Platform Input Report

**Date**: 2026-12-11
**Sources**: `src/lib/input.ts`, `src/hooks/usePlayerControls.ts`, `src/components/VenueExplorer.tsx`, `src/components/EditorViewport.tsx`, `src/components/TouchJoystick.tsx`, `src/pages/BatissePage.tsx`

## Supported inputs

| Input | World (home / mall) | Venue explorer | World editor |
|---|---|---|---|
| Keyboard + mouse | full movement and actions | WASD/arrows, Shift sprint, E interact, Esc exit | full editor shortcuts |
| Touch | virtual joystick + UI buttons | on-screen move pad, E button, drag-to-look | OrbitControls touch, marquee toggle |
| Gamepad | — | left stick move, right stick look, RT boost, A interact, B exit | camera pan/orbit/dolly |

### Keyboard / mouse
`usePlayerControls` binds movement, jump, crouch, sprint and one-shot actions (interact, rotate, place, build, remove, perspective, hotbar, inventory, minimap, Luna, world, collections, gallery, coordinates, escape). Typing targets are ignored so chat and form inputs never move the player.

### Touch
- `TouchJoystick` drives world movement; the venue explorer has a four-direction hold pad plus an interact button.
- Drag-to-look works through pointer events (mouse, touch and pen share one path).
- The editor uses OrbitControls' touch gestures and a marquee toggle for touch selection.
- `classifyTouchGesture` classifies one-finger orbit vs two-finger pinch/pan in a pure, tested function.

### Gamepad
- `readGamepad` reads the first connected standard pad, applies an 18 % deadzone and normalises buttons/triggers.
- `gamepadCameraDelta` / `applyGamepadToCamera` drive the editor's orbit camera with clamped, non-inverting transforms.
- `gamepadFirstPersonIntent` / `gamepadButtonPressed` drive the venue explorer: movement and look every frame, interact and exit edge-triggered so a held button cannot repeat.
- A disconnected pad is reported as disconnected; nothing is faked.
- Switching inputs needs no restart: the pad is read every frame while keyboard state is tracked independently.
- Simultaneous inputs are combined, with per-frame movement clamped and one-shot actions edge-triggered to prevent duplicates.

## Verification

| Check | Result |
|---|---|
| `input.test.ts` (deadzone, triggers, camera pose, touch gestures, first-person intent, button edges) | **15 passed** |
| Full frontend suite | **445 passed** |
| Browser tests (keyboard/mouse) | venue, editor and world Playwright specs pass |
| Hardware controller | **TEST BLOCKED** — no physical controller in this environment |

## Not implemented

1. **Controller UI navigation** (menus, inventory, avatar customisation, building tools, destination catalogue). The 3D camera/movement paths are controller-ready; DOM focus navigation is not.
2. **Remappable bindings**: keys are fixed in `usePlayerControls`.
3. **On-screen controller detection indicator**: state is available but not surfaced in the HUD.
4. **Crouch/jump in the venue explorer**: the venue uses first-person walking without jump/crouch (the shell has no vertical traversal).

## Recommended next steps

1. Add a focus-navigation layer for controller-driven UI (spatial focus + confirm/cancel).
2. Extract the key map into a persisted binding configuration with a settings UI.
3. Test with a real controller (Xbox/PlayStation layout) once hardware is available.
