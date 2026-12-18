// 17dda971bdc1621b9e4ac7fa2ed7b9af6d0ba6dd
import { expect, test } from '@playwright/test';

/**
 * Pack 1 limitation-fix coverage. Each test states exactly what it proves:
 *
 * 1. GPU/fps — reads the live WebGL UNMASKED_RENDERER string and measures
 *    rAF fps in the running world. The renderer string decides whether a
 *    "real GPU" claim is honest on this machine (SwiftShader/llvmpipe =
 *    software). Run with `--enable-gpu --use-angle=gl` (config default).
 * 2. Sound — spies on AudioContext.createOscillator (installed before any
 *    page script) and asserts a real E-key interaction schedules the
 *    `interact` chime notes. Proves synthesis is *scheduled* in-browser;
 *    human audibility still needs ears + a device and is NOT claimed.
 * 3. Gamepad — injects a synthetic standard-mapping pad and drives the
 *    wheels via the app's tested lib/input mapping (movement, look,
 *    button-0 interact). Proves the code path; no physical pad involved.
 * 4. Touch + reduced motion (mobile context) — bottom bar + on-screen
 *    touch controls actually move the player; with reducedMotion:'reduce'
 *    the CSS media rule collapses animation durations as designed.
 */

async function enterWorld(page) {
  const pageErrors = [];
  page.on('pageerror', error => pageErrors.push(error.message));
  const email = `lane-limits-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.test`;
  await page.goto('/?debug=1');
  await expect(page.getByRole('button', {
    name: 'Create an account'
  })).toBeVisible();
  await page.getByRole('button', {
    name: 'Create an account'
  }).click();
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Name').fill('Lane Tester');
  await page.getByLabel('Password').fill('lane-password-1');
  await page.getByRole('button', {
    name: 'Create account'
  }).click();
  await expect(page.getByRole('button', {
    name: 'New Game'
  })).toBeVisible({
    timeout: 20000
  });
  await page.getByRole('button', {
    name: 'New Game'
  }).click();
  await expect(page.getByText('Who walks the Lane?')).toBeVisible();
  await page.getByRole('button', {
    name: 'Enter ORVYNE'
  }).click();
  await expect(page.getByRole('button', {
    name: 'Step inside'
  })).toBeVisible({
    timeout: 20000
  });
  await page.getByRole('button', {
    name: 'Step inside'
  }).click();
  await expect(page.locator('.ory-world canvas')).toBeVisible({
    timeout: 30000
  });
  // Dismiss the mission-intro modal if concurrent work put one up.
  // (The morning forecast card can overlap it on small viewports; close it first.)
  const dismissForecast = page.getByRole('button', {
    name: 'Dismiss forecast card'
  });
  if (await dismissForecast.isVisible().catch(() => false)) await dismissForecast.click();
  const exploreFirst = page.getByRole('button', {
    name: 'Explore first'
  });
  if (await exploreFirst.isVisible().catch(() => false)) await exploreFirst.click();
  return pageErrors;
}
const playerPose = page => page.evaluate(() => {
  const player = globalThis.__oryPlayer;
  return {
    x: player.position.x,
    z: player.position.z,
    yaw: player.yaw
  };
});
const teleportPlayer = (page, x, z) => page.evaluate(([px, pz]) => {
  const player = globalThis.__oryPlayer;
  player.position.set(px, 0, pz);
}, [x, z]);
test('gpu: live renderer string and measured fps', async ({
  page
}) => {
  const pageErrors = await enterWorld(page);
  const info = await page.evaluate(async () => {
    const canvas = document.querySelector('.ory-world canvas');
    const gl = canvas.getContext('webgl2') || canvas.getContext('webgl');
    const debug = gl.getExtension('WEBGL_debug_renderer_info');
    const renderer = debug ? String(gl.getParameter(debug.UNMASKED_RENDERER_WEBGL)) : String(gl.getParameter(gl.RENDERER));
    const vendor = debug ? String(gl.getParameter(debug.UNMASKED_VENDOR_WEBGL)) : String(gl.getParameter(gl.VENDOR));
    // Warm up (shader compiles, first-frame hitches) then measure 5s of
    // idle-world rendering at the spawn view.
    await new Promise(r => setTimeout(r, 2500));
    const fps = await new Promise(resolve => {
      let frames = 0;
      const start = performance.now();
      const tick = () => {
        frames++;
        if (performance.now() - start < 5000) requestAnimationFrame(tick);else resolve(Math.round(frames / ((performance.now() - start) / 1000)));
      };
      requestAnimationFrame(tick);
    });
    return {
      renderer,
      vendor,
      fps
    };
  });
  console.log(`GPUINFO renderer=${info.renderer} vendor=${info.vendor} measuredFps=${info.fps}`);
  const readout = await page.locator('.ory-fps').textContent();
  console.log(`GPUINFO hudFpsReadout=${readout}`);
  expect(info.renderer.length).toBeGreaterThan(0);
  // Sanity floor only: the point of this test is the renderer evidence +
  // logged measurement. The 60 fps target verdict belongs in report/ar-vr/HANDOFF.md
  // (machine load from concurrent services/agent makes fps here a
  // moving number; earlier idle-load runs read 49-60 fps on the HUD).
  expect(info.fps).toBeGreaterThanOrEqual(5);
  expect(pageErrors, pageErrors.join('\n')).toEqual([]);
});
test('sound: real interaction schedules synth chime oscillators', async ({
  page
}) => {
  await page.addInitScript(() => {
    const win = globalThis;
    win.__oryOsc = [];
    const Ctor = win.AudioContext;
    if (Ctor) {
      const original = Ctor.prototype.createOscillator;
      Ctor.prototype.createOscillator = function (...args) {
        const osc = original.apply(this, args);
        // Capture the *scheduled* frequency: playChime calls
        // setValueAtTime(freq, t) before start(t), and .value stays at the
        // 440 default for future-scheduled events.
        let scheduledFreq = osc.frequency.value;
        const setValueAtTime = osc.frequency.setValueAtTime.bind(osc.frequency);
        osc.frequency.setValueAtTime = (value, startTime) => {
          scheduledFreq = value;
          return setValueAtTime(value, startTime);
        };
        const start = osc.start.bind(osc);
        osc.start = (...a) => {
          win.__oryOsc.push({
            type: osc.type,
            freq: scheduledFreq
          });
          return start(...a);
        };
        return osc;
      };
    }
  });
  const pageErrors = await enterWorld(page);
  const before = await page.evaluate(() => globalThis.__oryOsc.length);

  // Stand at the mirror and press E for real: opens the mirror drawer and
  // plays the `interact` chime (notes 587.33 / 783.99 Hz).
  await teleportPlayer(page, -2.2, 8);
  await expect(page.locator('.ory-interact')).toContainText('mirror', {
    timeout: 15000
  });
  await page.keyboard.press('KeyE');
  const started = await page.evaluate(from => globalThis.__oryOsc.slice(from), before);
  console.log(`SOUNDINFO oscillatorsAfterInteract=${JSON.stringify(started)}`);
  expect(started.length).toBeGreaterThanOrEqual(2);
  expect(started.map(o => o.freq)).toContain(587.33);
  expect(pageErrors, pageErrors.join('\n')).toEqual([]);
});
test('gamepad: synthetic pad moves, turns and interacts', async ({
  page
}) => {
  await page.addInitScript(() => {
    const win = globalThis;
    const pad = {
      index: 0,
      id: 'Synthetic Standard Pad (test)',
      connected: true,
      mapping: 'standard',
      axes: [0, 0, 0, 0],
      buttons: Array.from({
        length: 17
      }, () => ({
        pressed: false,
        value: 0
      })),
      timestamp: 0
    };
    win.__fakePad = pad;
    Object.defineProperty(navigator, 'getGamepads', {
      configurable: true,
      value: () => [pad]
    });
  });
  const pageErrors = await enterWorld(page);
  const start = await playerPose(page);

  // Left stick up (axes[1] < 0) = forward.
  await page.evaluate(() => {
    ;
    globalThis.__fakePad.axes[1] = -0.9;
  });
  await page.waitForTimeout(900);
  await page.evaluate(() => {
    ;
    globalThis.__fakePad.axes[1] = 0;
  });
  const afterMove = await playerPose(page);
  console.log(`GAMEPADINFO start=${JSON.stringify(start)} afterMove=${JSON.stringify(afterMove)}`);
  expect(start.z - afterMove.z).toBeGreaterThan(0.5);

  // Right stick right (axes[2] > 0) = look right: yaw must change.
  await page.evaluate(() => {
    ;
    globalThis.__fakePad.axes[2] = 0.9;
  });
  await page.waitForTimeout(600);
  await page.evaluate(() => {
    ;
    globalThis.__fakePad.axes[2] = 0;
  });
  const afterLook = await playerPose(page);
  expect(Math.abs(afterLook.yaw - afterMove.yaw)).toBeGreaterThan(0.1);

  // Button 0 (bottom face button) = interact, same routing as E.
  await teleportPlayer(page, -2.2, 8);
  await expect(page.locator('.ory-interact')).toContainText('mirror', {
    timeout: 15000
  });
  await page.evaluate(() => {
    const pad = globalThis.__fakePad;
    pad.buttons[0].pressed = true;
  });
  await expect(page.locator('.ory-drawer')).toContainText(/mirror/i, {
    timeout: 15000
  });
  await page.evaluate(() => {
    const pad = globalThis.__fakePad;
    pad.buttons[0].pressed = false;
  });
  expect(pageErrors, pageErrors.join('\n')).toEqual([]);
});
test('pack2 street view: roofs, bay windows and café sign render', async ({
  page
}) => {
  const pageErrors = await enterWorld(page);
  // Morning light via the dev clock seek, then stand mid-Lane facing the
  // east-side café frontage (sign, awning, roofs and bays in frame).
  await page.evaluate(() => {
    const win = globalThis;
    win.__orySeekLane(16); // day 0, 10:00
    win.__oryPlayer.position.set(-4, 0, -12);
    win.__oryPlayer.yaw = -Math.PI / 2 // face +X (the café side)
;
    win.__oryPlayer.pitch = 0.6; // tilt up toward rooflines
  });
  await expect(page.locator('.ory-clock')).toContainText('10:', {
    timeout: 15000
  });
  await page.waitForTimeout(800);
  await page.screenshot({
    path: '/tmp/opencode/orvyne-pack2-street.png'
  });
  expect(pageErrors, pageErrors.join('\n')).toEqual([]);
});
test.describe('touch + reduced motion (mobile context)', () => {
  test.use({
    hasTouch: true,
    reducedMotion: 'reduce',
    viewport: {
      width: 390,
      height: 844
    }
  });
  test('touch controls move the player; reduced-motion CSS applies', async ({
    page
  }) => {
    const pageErrors = await enterWorld(page);
    const reduced = await page.evaluate(() => globalThis.matchMedia('(prefers-reduced-motion: reduce)').matches);
    expect(reduced).toBe(true);

    // Phone bottom bar (five + More) replaces the desktop sidebar.
    await expect(page.locator('.ory-side-bottom button', {
      hasText: 'Missions'
    })).toBeVisible();

    // Hold the on-screen forward button via real pointer events.
    const start = await playerPose(page);
    await page.evaluate(() => {
      const btn = document.querySelector('button[aria-label="Move forward"]');
      btn === null || btn === void 0 || btn.dispatchEvent(new PointerEvent('pointerdown', {
        bubbles: true,
        pointerId: 7
      }));
    });
    await page.waitForTimeout(1000);
    await page.evaluate(() => {
      const btn = document.querySelector('button[aria-label="Move forward"]');
      btn === null || btn === void 0 || btn.dispatchEvent(new PointerEvent('pointerup', {
        bubbles: true,
        pointerId: 7
      }));
    });
    const afterTouch = await playerPose(page);
    // Spawn yaw is 0, so forward is -Z.
    expect(start.z - afterTouch.z).toBeGreaterThan(0.5);

    // Reduced-motion CSS actually collapses the interact prompt pulse.
    await teleportPlayer(page, -2.2, 8);
    await expect(page.locator('.ory-interact')).toBeVisible({
      timeout: 15000
    });
    const duration = await page.evaluate(() => {
      const el = document.querySelector('.ory-interact');
      return el ? globalThis.getComputedStyle(el).animationDuration : 'missing';
    });
    console.log(`REDUCEDMOTIONINFO animationDuration=${duration}`);
    // Chrome serializes 0.001ms as "1e-06s"; compare numerically in ms.
    const durationMs = duration.endsWith('ms') ? parseFloat(duration) : parseFloat(duration) * 1000;
    expect(durationMs).toBeLessThanOrEqual(1);
    expect(pageErrors, pageErrors.join('\n')).toEqual([]);
  });
});
//# sourceMappingURL=data:application/json;charset=utf-8;base64,eyJ2ZXJzaW9uIjozLCJuYW1lcyI6WyJleHBlY3QiLCJ0ZXN0IiwiZW50ZXJXb3JsZCIsInBhZ2UiLCJwYWdlRXJyb3JzIiwib24iLCJlcnJvciIsInB1c2giLCJtZXNzYWdlIiwiZW1haWwiLCJEYXRlIiwibm93IiwiTWF0aCIsImZsb29yIiwicmFuZG9tIiwiZ290byIsImdldEJ5Um9sZSIsIm5hbWUiLCJ0b0JlVmlzaWJsZSIsImNsaWNrIiwiZ2V0QnlMYWJlbCIsImZpbGwiLCJ0aW1lb3V0IiwiZ2V0QnlUZXh0IiwibG9jYXRvciIsImRpc21pc3NGb3JlY2FzdCIsImlzVmlzaWJsZSIsImNhdGNoIiwiZXhwbG9yZUZpcnN0IiwicGxheWVyUG9zZSIsImV2YWx1YXRlIiwicGxheWVyIiwiZ2xvYmFsVGhpcyIsIl9fb3J5UGxheWVyIiwieCIsInBvc2l0aW9uIiwieiIsInlhdyIsInRlbGVwb3J0UGxheWVyIiwicHgiLCJweiIsInNldCIsImluZm8iLCJjYW52YXMiLCJkb2N1bWVudCIsInF1ZXJ5U2VsZWN0b3IiLCJnbCIsImdldENvbnRleHQiLCJkZWJ1ZyIsImdldEV4dGVuc2lvbiIsInJlbmRlcmVyIiwiU3RyaW5nIiwiZ2V0UGFyYW1ldGVyIiwiVU5NQVNLRURfUkVOREVSRVJfV0VCR0wiLCJSRU5ERVJFUiIsInZlbmRvciIsIlVOTUFTS0VEX1ZFTkRPUl9XRUJHTCIsIlZFTkRPUiIsIlByb21pc2UiLCJyIiwic2V0VGltZW91dCIsImZwcyIsInJlc29sdmUiLCJmcmFtZXMiLCJzdGFydCIsInBlcmZvcm1hbmNlIiwidGljayIsInJlcXVlc3RBbmltYXRpb25GcmFtZSIsInJvdW5kIiwiY29uc29sZSIsImxvZyIsInJlYWRvdXQiLCJ0ZXh0Q29udGVudCIsImxlbmd0aCIsInRvQmVHcmVhdGVyVGhhbiIsInRvQmVHcmVhdGVyVGhhbk9yRXF1YWwiLCJqb2luIiwidG9FcXVhbCIsImFkZEluaXRTY3JpcHQiLCJ3aW4iLCJfX29yeU9zYyIsIkN0b3IiLCJBdWRpb0NvbnRleHQiLCJvcmlnaW5hbCIsInByb3RvdHlwZSIsImNyZWF0ZU9zY2lsbGF0b3IiLCJhcmdzIiwib3NjIiwiYXBwbHkiLCJzY2hlZHVsZWRGcmVxIiwiZnJlcXVlbmN5IiwidmFsdWUiLCJzZXRWYWx1ZUF0VGltZSIsImJpbmQiLCJzdGFydFRpbWUiLCJhIiwidHlwZSIsImZyZXEiLCJiZWZvcmUiLCJ0b0NvbnRhaW5UZXh0Iiwia2V5Ym9hcmQiLCJwcmVzcyIsInN0YXJ0ZWQiLCJmcm9tIiwic2xpY2UiLCJKU09OIiwic3RyaW5naWZ5IiwibWFwIiwibyIsInRvQ29udGFpbiIsInBhZCIsImluZGV4IiwiaWQiLCJjb25uZWN0ZWQiLCJtYXBwaW5nIiwiYXhlcyIsImJ1dHRvbnMiLCJBcnJheSIsInByZXNzZWQiLCJ0aW1lc3RhbXAiLCJfX2Zha2VQYWQiLCJPYmplY3QiLCJkZWZpbmVQcm9wZXJ0eSIsIm5hdmlnYXRvciIsImNvbmZpZ3VyYWJsZSIsIndhaXRGb3JUaW1lb3V0IiwiYWZ0ZXJNb3ZlIiwiYWZ0ZXJMb29rIiwiYWJzIiwiX19vcnlTZWVrTGFuZSIsIlBJIiwicGl0Y2giLCJzY3JlZW5zaG90IiwicGF0aCIsImRlc2NyaWJlIiwidXNlIiwiaGFzVG91Y2giLCJyZWR1Y2VkTW90aW9uIiwidmlld3BvcnQiLCJ3aWR0aCIsImhlaWdodCIsInJlZHVjZWQiLCJtYXRjaE1lZGlhIiwibWF0Y2hlcyIsInRvQmUiLCJoYXNUZXh0IiwiYnRuIiwiZGlzcGF0Y2hFdmVudCIsIlBvaW50ZXJFdmVudCIsImJ1YmJsZXMiLCJwb2ludGVySWQiLCJhZnRlclRvdWNoIiwiZHVyYXRpb24iLCJlbCIsImdldENvbXB1dGVkU3R5bGUiLCJhbmltYXRpb25EdXJhdGlvbiIsImR1cmF0aW9uTXMiLCJlbmRzV2l0aCIsInBhcnNlRmxvYXQiLCJ0b0JlTGVzc1RoYW5PckVxdWFsIl0sInNvdXJjZXMiOlsiZ2FtZS1zbGljZS1saW1pdHMuc3BlYy50cyJdLCJzb3VyY2VzQ29udGVudCI6WyJpbXBvcnQgeyBleHBlY3QsIHRlc3QsIHR5cGUgUGFnZSB9IGZyb20gJ0BwbGF5d3JpZ2h0L3Rlc3QnXG5cbi8qKlxuICogUGFjayAxIGxpbWl0YXRpb24tZml4IGNvdmVyYWdlLiBFYWNoIHRlc3Qgc3RhdGVzIGV4YWN0bHkgd2hhdCBpdCBwcm92ZXM6XG4gKlxuICogMS4gR1BVL2ZwcyDigJQgcmVhZHMgdGhlIGxpdmUgV2ViR0wgVU5NQVNLRURfUkVOREVSRVIgc3RyaW5nIGFuZCBtZWFzdXJlc1xuICogICAgckFGIGZwcyBpbiB0aGUgcnVubmluZyB3b3JsZC4gVGhlIHJlbmRlcmVyIHN0cmluZyBkZWNpZGVzIHdoZXRoZXIgYVxuICogICAgXCJyZWFsIEdQVVwiIGNsYWltIGlzIGhvbmVzdCBvbiB0aGlzIG1hY2hpbmUgKFN3aWZ0U2hhZGVyL2xsdm1waXBlID1cbiAqICAgIHNvZnR3YXJlKS4gUnVuIHdpdGggYC0tZW5hYmxlLWdwdSAtLXVzZS1hbmdsZT1nbGAgKGNvbmZpZyBkZWZhdWx0KS5cbiAqIDIuIFNvdW5kIOKAlCBzcGllcyBvbiBBdWRpb0NvbnRleHQuY3JlYXRlT3NjaWxsYXRvciAoaW5zdGFsbGVkIGJlZm9yZSBhbnlcbiAqICAgIHBhZ2Ugc2NyaXB0KSBhbmQgYXNzZXJ0cyBhIHJlYWwgRS1rZXkgaW50ZXJhY3Rpb24gc2NoZWR1bGVzIHRoZVxuICogICAgYGludGVyYWN0YCBjaGltZSBub3Rlcy4gUHJvdmVzIHN5bnRoZXNpcyBpcyAqc2NoZWR1bGVkKiBpbi1icm93c2VyO1xuICogICAgaHVtYW4gYXVkaWJpbGl0eSBzdGlsbCBuZWVkcyBlYXJzICsgYSBkZXZpY2UgYW5kIGlzIE5PVCBjbGFpbWVkLlxuICogMy4gR2FtZXBhZCDigJQgaW5qZWN0cyBhIHN5bnRoZXRpYyBzdGFuZGFyZC1tYXBwaW5nIHBhZCBhbmQgZHJpdmVzIHRoZVxuICogICAgd2hlZWxzIHZpYSB0aGUgYXBwJ3MgdGVzdGVkIGxpYi9pbnB1dCBtYXBwaW5nIChtb3ZlbWVudCwgbG9vayxcbiAqICAgIGJ1dHRvbi0wIGludGVyYWN0KS4gUHJvdmVzIHRoZSBjb2RlIHBhdGg7IG5vIHBoeXNpY2FsIHBhZCBpbnZvbHZlZC5cbiAqIDQuIFRvdWNoICsgcmVkdWNlZCBtb3Rpb24gKG1vYmlsZSBjb250ZXh0KSDigJQgYm90dG9tIGJhciArIG9uLXNjcmVlblxuICogICAgdG91Y2ggY29udHJvbHMgYWN0dWFsbHkgbW92ZSB0aGUgcGxheWVyOyB3aXRoIHJlZHVjZWRNb3Rpb246J3JlZHVjZSdcbiAqICAgIHRoZSBDU1MgbWVkaWEgcnVsZSBjb2xsYXBzZXMgYW5pbWF0aW9uIGR1cmF0aW9ucyBhcyBkZXNpZ25lZC5cbiAqL1xuXG5hc3luYyBmdW5jdGlvbiBlbnRlcldvcmxkKHBhZ2U6IFBhZ2UpOiBQcm9taXNlPHN0cmluZ1tdPiB7XG4gIGNvbnN0IHBhZ2VFcnJvcnM6IHN0cmluZ1tdID0gW11cbiAgcGFnZS5vbigncGFnZWVycm9yJywgZXJyb3IgPT4gcGFnZUVycm9ycy5wdXNoKGVycm9yLm1lc3NhZ2UpKVxuXG4gIGNvbnN0IGVtYWlsID0gYGxhbmUtbGltaXRzLSR7RGF0ZS5ub3coKX0tJHtNYXRoLmZsb29yKE1hdGgucmFuZG9tKCkgKiAxZTYpfUBleGFtcGxlLnRlc3RgXG4gIGF3YWl0IHBhZ2UuZ290bygnLz9kZWJ1Zz0xJylcbiAgYXdhaXQgZXhwZWN0KHBhZ2UuZ2V0QnlSb2xlKCdidXR0b24nLCB7IG5hbWU6ICdDcmVhdGUgYW4gYWNjb3VudCcgfSkpLnRvQmVWaXNpYmxlKClcbiAgYXdhaXQgcGFnZS5nZXRCeVJvbGUoJ2J1dHRvbicsIHsgbmFtZTogJ0NyZWF0ZSBhbiBhY2NvdW50JyB9KS5jbGljaygpXG4gIGF3YWl0IHBhZ2UuZ2V0QnlMYWJlbCgnRW1haWwnKS5maWxsKGVtYWlsKVxuICBhd2FpdCBwYWdlLmdldEJ5TGFiZWwoJ05hbWUnKS5maWxsKCdMYW5lIFRlc3RlcicpXG4gIGF3YWl0IHBhZ2UuZ2V0QnlMYWJlbCgnUGFzc3dvcmQnKS5maWxsKCdsYW5lLXBhc3N3b3JkLTEnKVxuICBhd2FpdCBwYWdlLmdldEJ5Um9sZSgnYnV0dG9uJywgeyBuYW1lOiAnQ3JlYXRlIGFjY291bnQnIH0pLmNsaWNrKClcblxuICBhd2FpdCBleHBlY3QocGFnZS5nZXRCeVJvbGUoJ2J1dHRvbicsIHsgbmFtZTogJ05ldyBHYW1lJyB9KSkudG9CZVZpc2libGUoeyB0aW1lb3V0OiAyMDAwMCB9KVxuICBhd2FpdCBwYWdlLmdldEJ5Um9sZSgnYnV0dG9uJywgeyBuYW1lOiAnTmV3IEdhbWUnIH0pLmNsaWNrKClcbiAgYXdhaXQgZXhwZWN0KHBhZ2UuZ2V0QnlUZXh0KCdXaG8gd2Fsa3MgdGhlIExhbmU/JykpLnRvQmVWaXNpYmxlKClcbiAgYXdhaXQgcGFnZS5nZXRCeVJvbGUoJ2J1dHRvbicsIHsgbmFtZTogJ0VudGVyIE9SVllORScgfSkuY2xpY2soKVxuICBhd2FpdCBleHBlY3QocGFnZS5nZXRCeVJvbGUoJ2J1dHRvbicsIHsgbmFtZTogJ1N0ZXAgaW5zaWRlJyB9KSkudG9CZVZpc2libGUoeyB0aW1lb3V0OiAyMDAwMCB9KVxuICBhd2FpdCBwYWdlLmdldEJ5Um9sZSgnYnV0dG9uJywgeyBuYW1lOiAnU3RlcCBpbnNpZGUnIH0pLmNsaWNrKClcbiAgYXdhaXQgZXhwZWN0KHBhZ2UubG9jYXRvcignLm9yeS13b3JsZCBjYW52YXMnKSkudG9CZVZpc2libGUoeyB0aW1lb3V0OiAzMDAwMCB9KVxuICAvLyBEaXNtaXNzIHRoZSBtaXNzaW9uLWludHJvIG1vZGFsIGlmIGNvbmN1cnJlbnQgd29yayBwdXQgb25lIHVwLlxuICAvLyAoVGhlIG1vcm5pbmcgZm9yZWNhc3QgY2FyZCBjYW4gb3ZlcmxhcCBpdCBvbiBzbWFsbCB2aWV3cG9ydHM7IGNsb3NlIGl0IGZpcnN0LilcbiAgY29uc3QgZGlzbWlzc0ZvcmVjYXN0ID0gcGFnZS5nZXRCeVJvbGUoJ2J1dHRvbicsIHsgbmFtZTogJ0Rpc21pc3MgZm9yZWNhc3QgY2FyZCcgfSlcbiAgaWYgKGF3YWl0IGRpc21pc3NGb3JlY2FzdC5pc1Zpc2libGUoKS5jYXRjaCgoKSA9PiBmYWxzZSkpIGF3YWl0IGRpc21pc3NGb3JlY2FzdC5jbGljaygpXG4gIGNvbnN0IGV4cGxvcmVGaXJzdCA9IHBhZ2UuZ2V0QnlSb2xlKCdidXR0b24nLCB7IG5hbWU6ICdFeHBsb3JlIGZpcnN0JyB9KVxuICBpZiAoYXdhaXQgZXhwbG9yZUZpcnN0LmlzVmlzaWJsZSgpLmNhdGNoKCgpID0+IGZhbHNlKSkgYXdhaXQgZXhwbG9yZUZpcnN0LmNsaWNrKClcbiAgcmV0dXJuIHBhZ2VFcnJvcnNcbn1cblxuY29uc3QgcGxheWVyUG9zZSA9IChwYWdlOiBQYWdlKSA9PiBwYWdlLmV2YWx1YXRlKCgpID0+IHtcbiAgY29uc3QgcGxheWVyID0gKGdsb2JhbFRoaXMgYXMgdW5rbm93biBhcyB7XG4gICAgX19vcnlQbGF5ZXI6IHsgcG9zaXRpb246IHsgeDogbnVtYmVyOyB6OiBudW1iZXIgfTsgeWF3OiBudW1iZXIgfVxuICB9KS5fX29yeVBsYXllclxuICByZXR1cm4geyB4OiBwbGF5ZXIucG9zaXRpb24ueCwgejogcGxheWVyLnBvc2l0aW9uLnosIHlhdzogcGxheWVyLnlhdyB9XG59KVxuXG5jb25zdCB0ZWxlcG9ydFBsYXllciA9IChwYWdlOiBQYWdlLCB4OiBudW1iZXIsIHo6IG51bWJlcikgPT4gcGFnZS5ldmFsdWF0ZShcbiAgKFtweCwgcHpdKSA9PiB7XG4gICAgY29uc3QgcGxheWVyID0gKGdsb2JhbFRoaXMgYXMgdW5rbm93biBhcyB7XG4gICAgICBfX29yeVBsYXllcjogeyBwb3NpdGlvbjogeyBzZXQ6ICh4OiBudW1iZXIsIHk6IG51bWJlciwgejogbnVtYmVyKSA9PiB2b2lkIH0gfVxuICAgIH0pLl9fb3J5UGxheWVyXG4gICAgcGxheWVyLnBvc2l0aW9uLnNldChweCwgMCwgcHopXG4gIH0sXG4gIFt4LCB6XSBhcyBjb25zdCxcbilcblxudGVzdCgnZ3B1OiBsaXZlIHJlbmRlcmVyIHN0cmluZyBhbmQgbWVhc3VyZWQgZnBzJywgYXN5bmMgKHsgcGFnZSB9KSA9PiB7XG4gIGNvbnN0IHBhZ2VFcnJvcnMgPSBhd2FpdCBlbnRlcldvcmxkKHBhZ2UpXG5cbiAgY29uc3QgaW5mbyA9IGF3YWl0IHBhZ2UuZXZhbHVhdGUoYXN5bmMgKCkgPT4ge1xuICAgIGNvbnN0IGNhbnZhcyA9IGRvY3VtZW50LnF1ZXJ5U2VsZWN0b3IoJy5vcnktd29ybGQgY2FudmFzJykgYXMgSFRNTENhbnZhc0VsZW1lbnRcbiAgICBjb25zdCBnbCA9IChjYW52YXMuZ2V0Q29udGV4dCgnd2ViZ2wyJykgfHwgY2FudmFzLmdldENvbnRleHQoJ3dlYmdsJykpIGFzIFdlYkdMUmVuZGVyaW5nQ29udGV4dFxuICAgIGNvbnN0IGRlYnVnID0gZ2wuZ2V0RXh0ZW5zaW9uKCdXRUJHTF9kZWJ1Z19yZW5kZXJlcl9pbmZvJylcbiAgICBjb25zdCByZW5kZXJlciA9IGRlYnVnXG4gICAgICA/IFN0cmluZyhnbC5nZXRQYXJhbWV0ZXIoZGVidWcuVU5NQVNLRURfUkVOREVSRVJfV0VCR0wpKVxuICAgICAgOiBTdHJpbmcoZ2wuZ2V0UGFyYW1ldGVyKGdsLlJFTkRFUkVSKSlcbiAgICBjb25zdCB2ZW5kb3IgPSBkZWJ1Z1xuICAgICAgPyBTdHJpbmcoZ2wuZ2V0UGFyYW1ldGVyKGRlYnVnLlVOTUFTS0VEX1ZFTkRPUl9XRUJHTCkpXG4gICAgICA6IFN0cmluZyhnbC5nZXRQYXJhbWV0ZXIoZ2wuVkVORE9SKSlcbiAgICAvLyBXYXJtIHVwIChzaGFkZXIgY29tcGlsZXMsIGZpcnN0LWZyYW1lIGhpdGNoZXMpIHRoZW4gbWVhc3VyZSA1cyBvZlxuICAgIC8vIGlkbGUtd29ybGQgcmVuZGVyaW5nIGF0IHRoZSBzcGF3biB2aWV3LlxuICAgIGF3YWl0IG5ldyBQcm9taXNlKHIgPT4gc2V0VGltZW91dChyLCAyNTAwKSlcbiAgICBjb25zdCBmcHMgPSBhd2FpdCBuZXcgUHJvbWlzZTxudW1iZXI+KHJlc29sdmUgPT4ge1xuICAgICAgbGV0IGZyYW1lcyA9IDBcbiAgICAgIGNvbnN0IHN0YXJ0ID0gcGVyZm9ybWFuY2Uubm93KClcbiAgICAgIGNvbnN0IHRpY2sgPSAoKSA9PiB7XG4gICAgICAgIGZyYW1lcysrXG4gICAgICAgIGlmIChwZXJmb3JtYW5jZS5ub3coKSAtIHN0YXJ0IDwgNTAwMCkgcmVxdWVzdEFuaW1hdGlvbkZyYW1lKHRpY2spXG4gICAgICAgIGVsc2UgcmVzb2x2ZShNYXRoLnJvdW5kKGZyYW1lcyAvICgocGVyZm9ybWFuY2Uubm93KCkgLSBzdGFydCkgLyAxMDAwKSkpXG4gICAgICB9XG4gICAgICByZXF1ZXN0QW5pbWF0aW9uRnJhbWUodGljaylcbiAgICB9KVxuICAgIHJldHVybiB7IHJlbmRlcmVyLCB2ZW5kb3IsIGZwcyB9XG4gIH0pXG4gIGNvbnNvbGUubG9nKGBHUFVJTkZPIHJlbmRlcmVyPSR7aW5mby5yZW5kZXJlcn0gdmVuZG9yPSR7aW5mby52ZW5kb3J9IG1lYXN1cmVkRnBzPSR7aW5mby5mcHN9YClcbiAgY29uc3QgcmVhZG91dCA9IGF3YWl0IHBhZ2UubG9jYXRvcignLm9yeS1mcHMnKS50ZXh0Q29udGVudCgpXG4gIGNvbnNvbGUubG9nKGBHUFVJTkZPIGh1ZEZwc1JlYWRvdXQ9JHtyZWFkb3V0fWApXG5cbiAgZXhwZWN0KGluZm8ucmVuZGVyZXIubGVuZ3RoKS50b0JlR3JlYXRlclRoYW4oMClcbiAgLy8gU2FuaXR5IGZsb29yIG9ubHk6IHRoZSBwb2ludCBvZiB0aGlzIHRlc3QgaXMgdGhlIHJlbmRlcmVyIGV2aWRlbmNlICtcbiAgLy8gbG9nZ2VkIG1lYXN1cmVtZW50LiBUaGUgNjAgZnBzIHRhcmdldCB2ZXJkaWN0IGJlbG9uZ3MgaW4gcmVwb3J0L2FyLXZyL0hBTkRPRkYubWRcbiAgLy8gKG1hY2hpbmUgbG9hZCBmcm9tIGNvbmN1cnJlbnQgc2VydmljZXMvYWdlbnQgbWFrZXMgZnBzIGhlcmUgYVxuICAvLyBtb3ZpbmcgbnVtYmVyOyBlYXJsaWVyIGlkbGUtbG9hZCBydW5zIHJlYWQgNDktNjAgZnBzIG9uIHRoZSBIVUQpLlxuICBleHBlY3QoaW5mby5mcHMpLnRvQmVHcmVhdGVyVGhhbk9yRXF1YWwoNSlcbiAgZXhwZWN0KHBhZ2VFcnJvcnMsIHBhZ2VFcnJvcnMuam9pbignXFxuJykpLnRvRXF1YWwoW10pXG59KVxuXG50ZXN0KCdzb3VuZDogcmVhbCBpbnRlcmFjdGlvbiBzY2hlZHVsZXMgc3ludGggY2hpbWUgb3NjaWxsYXRvcnMnLCBhc3luYyAoeyBwYWdlIH0pID0+IHtcbiAgYXdhaXQgcGFnZS5hZGRJbml0U2NyaXB0KCgpID0+IHtcbiAgICBjb25zdCB3aW4gPSBnbG9iYWxUaGlzIGFzIHVua25vd24gYXMge1xuICAgICAgX19vcnlPc2M6IHsgdHlwZTogc3RyaW5nOyBmcmVxOiBudW1iZXIgfVtdXG4gICAgICBBdWRpb0NvbnRleHQ6IHR5cGVvZiBBdWRpb0NvbnRleHRcbiAgICB9XG4gICAgd2luLl9fb3J5T3NjID0gW11cbiAgICBjb25zdCBDdG9yID0gd2luLkF1ZGlvQ29udGV4dFxuICAgIGlmIChDdG9yKSB7XG4gICAgICBjb25zdCBvcmlnaW5hbCA9IEN0b3IucHJvdG90eXBlLmNyZWF0ZU9zY2lsbGF0b3JcbiAgICAgIEN0b3IucHJvdG90eXBlLmNyZWF0ZU9zY2lsbGF0b3IgPSBmdW5jdGlvbiAoLi4uYXJnczogdW5rbm93bltdKSB7XG4gICAgICAgIGNvbnN0IG9zYyA9IChvcmlnaW5hbCBhcyAoLi4uYTogdW5rbm93bltdKSA9PiBPc2NpbGxhdG9yTm9kZSkuYXBwbHkodGhpcywgYXJncylcbiAgICAgICAgLy8gQ2FwdHVyZSB0aGUgKnNjaGVkdWxlZCogZnJlcXVlbmN5OiBwbGF5Q2hpbWUgY2FsbHNcbiAgICAgICAgLy8gc2V0VmFsdWVBdFRpbWUoZnJlcSwgdCkgYmVmb3JlIHN0YXJ0KHQpLCBhbmQgLnZhbHVlIHN0YXlzIGF0IHRoZVxuICAgICAgICAvLyA0NDAgZGVmYXVsdCBmb3IgZnV0dXJlLXNjaGVkdWxlZCBldmVudHMuXG4gICAgICAgIGxldCBzY2hlZHVsZWRGcmVxID0gb3NjLmZyZXF1ZW5jeS52YWx1ZVxuICAgICAgICBjb25zdCBzZXRWYWx1ZUF0VGltZSA9IG9zYy5mcmVxdWVuY3kuc2V0VmFsdWVBdFRpbWUuYmluZChvc2MuZnJlcXVlbmN5KVxuICAgICAgICBvc2MuZnJlcXVlbmN5LnNldFZhbHVlQXRUaW1lID0gKHZhbHVlOiBudW1iZXIsIHN0YXJ0VGltZTogbnVtYmVyKSA9PiB7XG4gICAgICAgICAgc2NoZWR1bGVkRnJlcSA9IHZhbHVlXG4gICAgICAgICAgcmV0dXJuIHNldFZhbHVlQXRUaW1lKHZhbHVlLCBzdGFydFRpbWUpXG4gICAgICAgIH1cbiAgICAgICAgY29uc3Qgc3RhcnQgPSBvc2Muc3RhcnQuYmluZChvc2MpXG4gICAgICAgIG9zYy5zdGFydCA9ICguLi5hOiB1bmtub3duW10pID0+IHtcbiAgICAgICAgICB3aW4uX19vcnlPc2MucHVzaCh7IHR5cGU6IG9zYy50eXBlLCBmcmVxOiBzY2hlZHVsZWRGcmVxIH0pXG4gICAgICAgICAgcmV0dXJuIChzdGFydCBhcyAoLi4ueDogdW5rbm93bltdKSA9PiB2b2lkKSguLi5hKVxuICAgICAgICB9XG4gICAgICAgIHJldHVybiBvc2NcbiAgICAgIH1cbiAgICB9XG4gIH0pXG5cbiAgY29uc3QgcGFnZUVycm9ycyA9IGF3YWl0IGVudGVyV29ybGQocGFnZSlcbiAgY29uc3QgYmVmb3JlID0gYXdhaXQgcGFnZS5ldmFsdWF0ZSgoKSA9PiAoZ2xvYmFsVGhpcyBhcyB1bmtub3duIGFzIHsgX19vcnlPc2M6IHVua25vd25bXSB9KS5fX29yeU9zYy5sZW5ndGgpXG5cbiAgLy8gU3RhbmQgYXQgdGhlIG1pcnJvciBhbmQgcHJlc3MgRSBmb3IgcmVhbDogb3BlbnMgdGhlIG1pcnJvciBkcmF3ZXIgYW5kXG4gIC8vIHBsYXlzIHRoZSBgaW50ZXJhY3RgIGNoaW1lIChub3RlcyA1ODcuMzMgLyA3ODMuOTkgSHopLlxuICBhd2FpdCB0ZWxlcG9ydFBsYXllcihwYWdlLCAtMi4yLCA4KVxuICBhd2FpdCBleHBlY3QocGFnZS5sb2NhdG9yKCcub3J5LWludGVyYWN0JykpLnRvQ29udGFpblRleHQoJ21pcnJvcicsIHsgdGltZW91dDogMTUwMDAgfSlcbiAgYXdhaXQgcGFnZS5rZXlib2FyZC5wcmVzcygnS2V5RScpXG5cbiAgY29uc3Qgc3RhcnRlZCA9IGF3YWl0IHBhZ2UuZXZhbHVhdGUoXG4gICAgKGZyb206IG51bWJlcikgPT4gKGdsb2JhbFRoaXMgYXMgdW5rbm93biBhcyB7IF9fb3J5T3NjOiB7IGZyZXE6IG51bWJlciB9W10gfSkuX19vcnlPc2Muc2xpY2UoZnJvbSksXG4gICAgYmVmb3JlLFxuICApXG4gIGNvbnNvbGUubG9nKGBTT1VORElORk8gb3NjaWxsYXRvcnNBZnRlckludGVyYWN0PSR7SlNPTi5zdHJpbmdpZnkoc3RhcnRlZCl9YClcbiAgZXhwZWN0KHN0YXJ0ZWQubGVuZ3RoKS50b0JlR3JlYXRlclRoYW5PckVxdWFsKDIpXG4gIGV4cGVjdChzdGFydGVkLm1hcChvID0+IG8uZnJlcSkpLnRvQ29udGFpbig1ODcuMzMpXG4gIGV4cGVjdChwYWdlRXJyb3JzLCBwYWdlRXJyb3JzLmpvaW4oJ1xcbicpKS50b0VxdWFsKFtdKVxufSlcblxudGVzdCgnZ2FtZXBhZDogc3ludGhldGljIHBhZCBtb3ZlcywgdHVybnMgYW5kIGludGVyYWN0cycsIGFzeW5jICh7IHBhZ2UgfSkgPT4ge1xuICBhd2FpdCBwYWdlLmFkZEluaXRTY3JpcHQoKCkgPT4ge1xuICAgIGNvbnN0IHdpbiA9IGdsb2JhbFRoaXMgYXMgdW5rbm93biBhcyBSZWNvcmQ8c3RyaW5nLCB1bmtub3duPlxuICAgIGNvbnN0IHBhZCA9IHtcbiAgICAgIGluZGV4OiAwLFxuICAgICAgaWQ6ICdTeW50aGV0aWMgU3RhbmRhcmQgUGFkICh0ZXN0KScsXG4gICAgICBjb25uZWN0ZWQ6IHRydWUsXG4gICAgICBtYXBwaW5nOiAnc3RhbmRhcmQnLFxuICAgICAgYXhlczogWzAsIDAsIDAsIDBdLFxuICAgICAgYnV0dG9uczogQXJyYXkuZnJvbSh7IGxlbmd0aDogMTcgfSwgKCkgPT4gKHsgcHJlc3NlZDogZmFsc2UsIHZhbHVlOiAwIH0pKSxcbiAgICAgIHRpbWVzdGFtcDogMCxcbiAgICB9XG4gICAgd2luLl9fZmFrZVBhZCA9IHBhZFxuICAgIE9iamVjdC5kZWZpbmVQcm9wZXJ0eShuYXZpZ2F0b3IsICdnZXRHYW1lcGFkcycsIHtcbiAgICAgIGNvbmZpZ3VyYWJsZTogdHJ1ZSxcbiAgICAgIHZhbHVlOiAoKSA9PiBbcGFkXSxcbiAgICB9KVxuICB9KVxuXG4gIGNvbnN0IHBhZ2VFcnJvcnMgPSBhd2FpdCBlbnRlcldvcmxkKHBhZ2UpXG4gIGNvbnN0IHN0YXJ0ID0gYXdhaXQgcGxheWVyUG9zZShwYWdlKVxuXG4gIC8vIExlZnQgc3RpY2sgdXAgKGF4ZXNbMV0gPCAwKSA9IGZvcndhcmQuXG4gIGF3YWl0IHBhZ2UuZXZhbHVhdGUoKCkgPT4ge1xuICAgIDsoZ2xvYmFsVGhpcyBhcyB1bmtub3duIGFzIHsgX19mYWtlUGFkOiB7IGF4ZXM6IG51bWJlcltdIH0gfSkuX19mYWtlUGFkLmF4ZXNbMV0gPSAtMC45XG4gIH0pXG4gIGF3YWl0IHBhZ2Uud2FpdEZvclRpbWVvdXQoOTAwKVxuICBhd2FpdCBwYWdlLmV2YWx1YXRlKCgpID0+IHtcbiAgICA7KGdsb2JhbFRoaXMgYXMgdW5rbm93biBhcyB7IF9fZmFrZVBhZDogeyBheGVzOiBudW1iZXJbXSB9IH0pLl9fZmFrZVBhZC5heGVzWzFdID0gMFxuICB9KVxuICBjb25zdCBhZnRlck1vdmUgPSBhd2FpdCBwbGF5ZXJQb3NlKHBhZ2UpXG4gIGNvbnNvbGUubG9nKGBHQU1FUEFESU5GTyBzdGFydD0ke0pTT04uc3RyaW5naWZ5KHN0YXJ0KX0gYWZ0ZXJNb3ZlPSR7SlNPTi5zdHJpbmdpZnkoYWZ0ZXJNb3ZlKX1gKVxuICBleHBlY3Qoc3RhcnQueiAtIGFmdGVyTW92ZS56KS50b0JlR3JlYXRlclRoYW4oMC41KVxuXG4gIC8vIFJpZ2h0IHN0aWNrIHJpZ2h0IChheGVzWzJdID4gMCkgPSBsb29rIHJpZ2h0OiB5YXcgbXVzdCBjaGFuZ2UuXG4gIGF3YWl0IHBhZ2UuZXZhbHVhdGUoKCkgPT4ge1xuICAgIDsoZ2xvYmFsVGhpcyBhcyB1bmtub3duIGFzIHsgX19mYWtlUGFkOiB7IGF4ZXM6IG51bWJlcltdIH0gfSkuX19mYWtlUGFkLmF4ZXNbMl0gPSAwLjlcbiAgfSlcbiAgYXdhaXQgcGFnZS53YWl0Rm9yVGltZW91dCg2MDApXG4gIGF3YWl0IHBhZ2UuZXZhbHVhdGUoKCkgPT4ge1xuICAgIDsoZ2xvYmFsVGhpcyBhcyB1bmtub3duIGFzIHsgX19mYWtlUGFkOiB7IGF4ZXM6IG51bWJlcltdIH0gfSkuX19mYWtlUGFkLmF4ZXNbMl0gPSAwXG4gIH0pXG4gIGNvbnN0IGFmdGVyTG9vayA9IGF3YWl0IHBsYXllclBvc2UocGFnZSlcbiAgZXhwZWN0KE1hdGguYWJzKGFmdGVyTG9vay55YXcgLSBhZnRlck1vdmUueWF3KSkudG9CZUdyZWF0ZXJUaGFuKDAuMSlcblxuICAvLyBCdXR0b24gMCAoYm90dG9tIGZhY2UgYnV0dG9uKSA9IGludGVyYWN0LCBzYW1lIHJvdXRpbmcgYXMgRS5cbiAgYXdhaXQgdGVsZXBvcnRQbGF5ZXIocGFnZSwgLTIuMiwgOClcbiAgYXdhaXQgZXhwZWN0KHBhZ2UubG9jYXRvcignLm9yeS1pbnRlcmFjdCcpKS50b0NvbnRhaW5UZXh0KCdtaXJyb3InLCB7IHRpbWVvdXQ6IDE1MDAwIH0pXG4gIGF3YWl0IHBhZ2UuZXZhbHVhdGUoKCkgPT4ge1xuICAgIGNvbnN0IHBhZCA9IChnbG9iYWxUaGlzIGFzIHVua25vd24gYXMgeyBfX2Zha2VQYWQ6IHsgYnV0dG9uczogeyBwcmVzc2VkOiBib29sZWFuIH1bXSB9IH0pLl9fZmFrZVBhZFxuICAgIHBhZC5idXR0b25zWzBdLnByZXNzZWQgPSB0cnVlXG4gIH0pXG4gIGF3YWl0IGV4cGVjdChwYWdlLmxvY2F0b3IoJy5vcnktZHJhd2VyJykpLnRvQ29udGFpblRleHQoL21pcnJvci9pLCB7IHRpbWVvdXQ6IDE1MDAwIH0pXG4gIGF3YWl0IHBhZ2UuZXZhbHVhdGUoKCkgPT4ge1xuICAgIGNvbnN0IHBhZCA9IChnbG9iYWxUaGlzIGFzIHVua25vd24gYXMgeyBfX2Zha2VQYWQ6IHsgYnV0dG9uczogeyBwcmVzc2VkOiBib29sZWFuIH1bXSB9IH0pLl9fZmFrZVBhZFxuICAgIHBhZC5idXR0b25zWzBdLnByZXNzZWQgPSBmYWxzZVxuICB9KVxuICBleHBlY3QocGFnZUVycm9ycywgcGFnZUVycm9ycy5qb2luKCdcXG4nKSkudG9FcXVhbChbXSlcbn0pXG5cbnRlc3QoJ3BhY2syIHN0cmVldCB2aWV3OiByb29mcywgYmF5IHdpbmRvd3MgYW5kIGNhZsOpIHNpZ24gcmVuZGVyJywgYXN5bmMgKHsgcGFnZSB9KSA9PiB7XG4gIGNvbnN0IHBhZ2VFcnJvcnMgPSBhd2FpdCBlbnRlcldvcmxkKHBhZ2UpXG4gIC8vIE1vcm5pbmcgbGlnaHQgdmlhIHRoZSBkZXYgY2xvY2sgc2VlaywgdGhlbiBzdGFuZCBtaWQtTGFuZSBmYWNpbmcgdGhlXG4gIC8vIGVhc3Qtc2lkZSBjYWbDqSBmcm9udGFnZSAoc2lnbiwgYXduaW5nLCByb29mcyBhbmQgYmF5cyBpbiBmcmFtZSkuXG4gIGF3YWl0IHBhZ2UuZXZhbHVhdGUoKCkgPT4ge1xuICAgIGNvbnN0IHdpbiA9IGdsb2JhbFRoaXMgYXMgdW5rbm93biBhcyB7XG4gICAgICBfX29yeVNlZWtMYW5lOiAoczogbnVtYmVyKSA9PiB2b2lkXG4gICAgICBfX29yeVBsYXllcjogeyBwb3NpdGlvbjogeyBzZXQ6ICh4OiBudW1iZXIsIHk6IG51bWJlciwgejogbnVtYmVyKSA9PiB2b2lkIH07IHlhdzogbnVtYmVyIH1cbiAgICB9XG4gICAgd2luLl9fb3J5U2Vla0xhbmUoMTYpIC8vIGRheSAwLCAxMDowMFxuICAgIHdpbi5fX29yeVBsYXllci5wb3NpdGlvbi5zZXQoLTQsIDAsIC0xMilcbiAgICB3aW4uX19vcnlQbGF5ZXIueWF3ID0gLU1hdGguUEkgLyAyIC8vIGZhY2UgK1ggKHRoZSBjYWbDqSBzaWRlKVxuICAgIDsod2luLl9fb3J5UGxheWVyIGFzIHVua25vd24gYXMgeyBwaXRjaDogbnVtYmVyIH0pLnBpdGNoID0gMC42IC8vIHRpbHQgdXAgdG93YXJkIHJvb2ZsaW5lc1xuICB9KVxuICBhd2FpdCBleHBlY3QocGFnZS5sb2NhdG9yKCcub3J5LWNsb2NrJykpLnRvQ29udGFpblRleHQoJzEwOicsIHsgdGltZW91dDogMTUwMDAgfSlcbiAgYXdhaXQgcGFnZS53YWl0Rm9yVGltZW91dCg4MDApXG4gIGF3YWl0IHBhZ2Uuc2NyZWVuc2hvdCh7IHBhdGg6ICcvdG1wL29wZW5jb2RlL29ydnluZS1wYWNrMi1zdHJlZXQucG5nJyB9KVxuICBleHBlY3QocGFnZUVycm9ycywgcGFnZUVycm9ycy5qb2luKCdcXG4nKSkudG9FcXVhbChbXSlcbn0pXG5cbnRlc3QuZGVzY3JpYmUoJ3RvdWNoICsgcmVkdWNlZCBtb3Rpb24gKG1vYmlsZSBjb250ZXh0KScsICgpID0+IHtcbiAgdGVzdC51c2UoeyBoYXNUb3VjaDogdHJ1ZSwgcmVkdWNlZE1vdGlvbjogJ3JlZHVjZScsIHZpZXdwb3J0OiB7IHdpZHRoOiAzOTAsIGhlaWdodDogODQ0IH0gfSlcblxuICB0ZXN0KCd0b3VjaCBjb250cm9scyBtb3ZlIHRoZSBwbGF5ZXI7IHJlZHVjZWQtbW90aW9uIENTUyBhcHBsaWVzJywgYXN5bmMgKHsgcGFnZSB9KSA9PiB7XG4gICAgY29uc3QgcGFnZUVycm9ycyA9IGF3YWl0IGVudGVyV29ybGQocGFnZSlcblxuICAgIGNvbnN0IHJlZHVjZWQgPSBhd2FpdCBwYWdlLmV2YWx1YXRlKFxuICAgICAgKCkgPT4gZ2xvYmFsVGhpcy5tYXRjaE1lZGlhKCcocHJlZmVycy1yZWR1Y2VkLW1vdGlvbjogcmVkdWNlKScpLm1hdGNoZXMsXG4gICAgKVxuICAgIGV4cGVjdChyZWR1Y2VkKS50b0JlKHRydWUpXG5cbiAgICAvLyBQaG9uZSBib3R0b20gYmFyIChmaXZlICsgTW9yZSkgcmVwbGFjZXMgdGhlIGRlc2t0b3Agc2lkZWJhci5cbiAgICBhd2FpdCBleHBlY3QocGFnZS5sb2NhdG9yKCcub3J5LXNpZGUtYm90dG9tIGJ1dHRvbicsIHsgaGFzVGV4dDogJ01pc3Npb25zJyB9KSkudG9CZVZpc2libGUoKVxuXG4gICAgLy8gSG9sZCB0aGUgb24tc2NyZWVuIGZvcndhcmQgYnV0dG9uIHZpYSByZWFsIHBvaW50ZXIgZXZlbnRzLlxuICAgIGNvbnN0IHN0YXJ0ID0gYXdhaXQgcGxheWVyUG9zZShwYWdlKVxuICAgIGF3YWl0IHBhZ2UuZXZhbHVhdGUoKCkgPT4ge1xuICAgICAgY29uc3QgYnRuID0gZG9jdW1lbnQucXVlcnlTZWxlY3RvcjxIVE1MQnV0dG9uRWxlbWVudD4oJ2J1dHRvblthcmlhLWxhYmVsPVwiTW92ZSBmb3J3YXJkXCJdJylcbiAgICAgIGJ0bj8uZGlzcGF0Y2hFdmVudChuZXcgUG9pbnRlckV2ZW50KCdwb2ludGVyZG93bicsIHsgYnViYmxlczogdHJ1ZSwgcG9pbnRlcklkOiA3IH0pKVxuICAgIH0pXG4gICAgYXdhaXQgcGFnZS53YWl0Rm9yVGltZW91dCgxMDAwKVxuICAgIGF3YWl0IHBhZ2UuZXZhbHVhdGUoKCkgPT4ge1xuICAgICAgY29uc3QgYnRuID0gZG9jdW1lbnQucXVlcnlTZWxlY3RvcjxIVE1MQnV0dG9uRWxlbWVudD4oJ2J1dHRvblthcmlhLWxhYmVsPVwiTW92ZSBmb3J3YXJkXCJdJylcbiAgICAgIGJ0bj8uZGlzcGF0Y2hFdmVudChuZXcgUG9pbnRlckV2ZW50KCdwb2ludGVydXAnLCB7IGJ1YmJsZXM6IHRydWUsIHBvaW50ZXJJZDogNyB9KSlcbiAgICB9KVxuICAgIGNvbnN0IGFmdGVyVG91Y2ggPSBhd2FpdCBwbGF5ZXJQb3NlKHBhZ2UpXG4gICAgLy8gU3Bhd24geWF3IGlzIDAsIHNvIGZvcndhcmQgaXMgLVouXG4gICAgZXhwZWN0KHN0YXJ0LnogLSBhZnRlclRvdWNoLnopLnRvQmVHcmVhdGVyVGhhbigwLjUpXG5cbiAgICAvLyBSZWR1Y2VkLW1vdGlvbiBDU1MgYWN0dWFsbHkgY29sbGFwc2VzIHRoZSBpbnRlcmFjdCBwcm9tcHQgcHVsc2UuXG4gICAgYXdhaXQgdGVsZXBvcnRQbGF5ZXIocGFnZSwgLTIuMiwgOClcbiAgICBhd2FpdCBleHBlY3QocGFnZS5sb2NhdG9yKCcub3J5LWludGVyYWN0JykpLnRvQmVWaXNpYmxlKHsgdGltZW91dDogMTUwMDAgfSlcbiAgICBjb25zdCBkdXJhdGlvbiA9IGF3YWl0IHBhZ2UuZXZhbHVhdGUoKCkgPT4ge1xuICAgICAgY29uc3QgZWwgPSBkb2N1bWVudC5xdWVyeVNlbGVjdG9yKCcub3J5LWludGVyYWN0JylcbiAgICAgIHJldHVybiBlbCA/IGdsb2JhbFRoaXMuZ2V0Q29tcHV0ZWRTdHlsZShlbCkuYW5pbWF0aW9uRHVyYXRpb24gOiAnbWlzc2luZydcbiAgICB9KVxuICAgIGNvbnNvbGUubG9nKGBSRURVQ0VETU9USU9OSU5GTyBhbmltYXRpb25EdXJhdGlvbj0ke2R1cmF0aW9ufWApXG4gICAgLy8gQ2hyb21lIHNlcmlhbGl6ZXMgMC4wMDFtcyBhcyBcIjFlLTA2c1wiOyBjb21wYXJlIG51bWVyaWNhbGx5IGluIG1zLlxuICAgIGNvbnN0IGR1cmF0aW9uTXMgPSBkdXJhdGlvbi5lbmRzV2l0aCgnbXMnKSA/IHBhcnNlRmxvYXQoZHVyYXRpb24pIDogcGFyc2VGbG9hdChkdXJhdGlvbikgKiAxMDAwXG4gICAgZXhwZWN0KGR1cmF0aW9uTXMpLnRvQmVMZXNzVGhhbk9yRXF1YWwoMSlcbiAgICBleHBlY3QocGFnZUVycm9ycywgcGFnZUVycm9ycy5qb2luKCdcXG4nKSkudG9FcXVhbChbXSlcbiAgfSlcbn0pXG4iXSwibWFwcGluZ3MiOiJBQUFBLFNBQVNBLE1BQU0sRUFBRUMsSUFBSSxRQUFtQixrQkFBa0I7O0FBRTFEO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTs7QUFFQSxlQUFlQyxVQUFVQSxDQUFDQyxJQUFVLEVBQXFCO0VBQ3ZELE1BQU1DLFVBQW9CLEdBQUcsRUFBRTtFQUMvQkQsSUFBSSxDQUFDRSxFQUFFLENBQUMsV0FBVyxFQUFFQyxLQUFLLElBQUlGLFVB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