# ORVYNE accessibility audit (R2 E1/E2, 2026-12-14)

Honest state of play after the Round-2 sweep. "Verified" means a spec or
unit test exercises it headless; physical devices/ears are never claimed.

## Speech, subtitles, captions

- **Subtitles: present.** Every Luna/NPC spoken line (chat replies, mission
  narration, weather comments, emote-chat arrivals) renders as text in the
  Luna speech bubble, which is the subtitle surface for both typed and
  spoken (speech-synthesis) lines. Settings → "Subtitles for Luna and
  neighbour speech" (default **on**) hides the bubble via
  `.ory-game--no-subtitles` when off.
- **Non-speech sound captions: partial.** Key events are narrated in text
  (mission rewards, Dance Floor grades/counts, venue actions), and the
  dance floor is fully visual (notes + live counts). There is no dedicated
  caption track for footsteps/ambient beds; those sounds have visual peers
  (footstep dust, rain streaks) but are not captioned as text. Recorded as
  a remaining gap, not claimed as done.

## Controls & remapping

- **Interact key remap: present and verified** (Settings select E/F,
  persisted, pack11 spec round-trips it across reload).
- **Full key remap UI: NOT implemented** (remaining gap). Movement/jump/
  sprint/crouch/photo keys are fixed (WASD/arrows, Space, Shift, C, P),
  with southpaw gamepad layout, gamepad (synthetic-pad spec), and touch
  (emulated-touch spec) alternatives. Extending the settings schema +
  InputController keymap for every action is the follow-up.
- **Focus order / hit targets:** drawers use native buttons/inputs in
  reading order; touch targets are the standard buttons and lane pads.
  Verified by mouse/keyboard specs; a dedicated focus-order audit pass over
  every new drawer (capsule/co-op) was code-reviewed, not device-tested.

## Motion & photosensitivity

Reviewed every animation in `styles/*.css` plus the two in-world flashes:

| Element | Behaviour | Verdict |
|---|---|---|
| Portal fade | opacity transition (~0.5 s tokens) | safe |
| Edge glow (discoveries) | one 1 s fade-out, no repeat | safe |
| Storm flash (rain) | +0.22 hemisphere for 120 ms every 14–28 s | rare, low amplitude |
| Dance notes | spawn ≤ ~1.9/s (112 BPM chart), static colours, no strobe; Calm cues mode slows approach + mutes beat | safe |
| `ory-pulse` (CTA) | 2.4 s box-shadow breathing (0.42 Hz) | safe |
| Star pop / page flip / emote-in / slide-in | one-shot, < 1 s | safe |
| Loading slide / float / breathe loops | slow transforms, no luminance flashes | safe |

No element flashes brighter/darker more than 3 times per second. 
`prefers-reduced-motion` media queries exist in game.css/lane.css/drawers.css
(collapse durations, hide coin-fly), and the touch/reduced-motion browser
spec asserts the CSS applies. The in-game Settings also carry dyslexia type,
high contrast, one-handed touch layout, colour-vision simulation filters
and text scaling (all persisted; colour-blind persistence spec-checked).

## Onboarding (E3)

First entry shows three intro cards (step-through or "Skip tour" on any
card, no timers). Card copy now teaches the working loop in order: move
(WASD/drag/Shift) on card 1, mirror-then-Studio-12 and E-to-interact on
card 2, Luna + P photo mode on card 3 — followed by the mission briefing
(dismissible, "Explore first"). The persistent HUD control hints remain
visible in play. Verified by the bonus/pack11 specs' intro click-throughs.

## Honest limits

- Audio audibility, physical gamepad/touch hardware, and focus visibility
  on real displays cannot be tested headless — synthesis scheduling,
  synthetic pads and emulated touch are what the specs prove.
- Full per-action key remapping and a text caption track for non-speech
  SFX remain open (see above).
