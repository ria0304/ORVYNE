import { expect, test, type Page } from '@playwright/test'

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

async function enterWorld(page: Page): Promise<string[]> {
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))

  const email = `lane-limits-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.test`
  await page.goto('/?debug=1')
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeVisible()
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Lane Tester')
  await page.getByLabel('Password').fill('lane-password-1')
  await page.getByRole('button', { name: 'Create account' }).click()

  await expect(page.getByRole('button', { name: 'New Game' })).toBeVisible({ timeout: 20000 })
  await page.getByRole('button', { name: 'New Game' }).click()
  await expect(page.getByText('Who walks the Lane?')).toBeVisible()
  await page.getByRole('button', { name: 'Enter ORVYNE' }).click()
  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 20000 })
  await page.getByRole('button', { name: 'Step inside' }).click()
  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
  // Dismiss the mission-intro modal if concurrent work put one up.
  // (The morning forecast card can overlap it on small viewports; close it first.)
  const dismissForecast = page.getByRole('button', { name: 'Dismiss forecast card' })
  if (await dismissForecast.isVisible().catch(() => false)) await dismissForecast.click()
  const exploreFirst = page.getByRole('button', { name: 'Explore first' })
  if (await exploreFirst.isVisible().catch(() => false)) await exploreFirst.click()
  return pageErrors
}

const playerPose = (page: Page) => page.evaluate(() => {
  const player = (globalThis as unknown as {
    __oryPlayer: { position: { x: number; z: number }; yaw: number }
  }).__oryPlayer
  return { x: player.position.x, z: player.position.z, yaw: player.yaw }
})

const teleportPlayer = (page: Page, x: number, z: number) => page.evaluate(
  ([px, pz]) => {
    const player = (globalThis as unknown as {
      __oryPlayer: { position: { set: (x: number, y: number, z: number) => void } }
    }).__oryPlayer
    player.position.set(px, 0, pz)
  },
  [x, z] as const,
)

test('gpu: live renderer string and measured fps', async ({ page }) => {
  const pageErrors = await enterWorld(page)

  const info = await page.evaluate(async () => {
    const canvas = document.querySelector('.ory-world canvas') as HTMLCanvasElement
    const gl = (canvas.getContext('webgl2') || canvas.getContext('webgl')) as WebGLRenderingContext
    const debug = gl.getExtension('WEBGL_debug_renderer_info')
    const renderer = debug
      ? String(gl.getParameter(debug.UNMASKED_RENDERER_WEBGL))
      : String(gl.getParameter(gl.RENDERER))
    const vendor = debug
      ? String(gl.getParameter(debug.UNMASKED_VENDOR_WEBGL))
      : String(gl.getParameter(gl.VENDOR))
    // Warm up (shader compiles, first-frame hitches) then measure 5s of
    // idle-world rendering at the spawn view.
    await new Promise(r => setTimeout(r, 2500))
    const fps = await new Promise<number>(resolve => {
      let frames = 0
      const start = performance.now()
      const tick = () => {
        frames++
        if (performance.now() - start < 5000) requestAnimationFrame(tick)
        else resolve(Math.round(frames / ((performance.now() - start) / 1000)))
      }
      requestAnimationFrame(tick)
    })
    return { renderer, vendor, fps }
  })
  console.log(`GPUINFO renderer=${info.renderer} vendor=${info.vendor} measuredFps=${info.fps}`)
  const readout = await page.locator('.ory-fps').textContent()
  console.log(`GPUINFO hudFpsReadout=${readout}`)

  expect(info.renderer.length).toBeGreaterThan(0)
  // Sanity floor only: the point of this test is the renderer evidence +
  // logged measurement. The 60 fps target verdict belongs in report/ar-vr/HANDOFF.md
  // (machine load from concurrent services/agent makes fps here a
  // moving number; earlier idle-load runs read 49-60 fps on the HUD).
  expect(info.fps).toBeGreaterThanOrEqual(5)
  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})

test('sound: real interaction schedules synth chime oscillators', async ({ page }) => {
  await page.addInitScript(() => {
    const win = globalThis as unknown as {
      __oryOsc: { type: string; freq: number }[]
      AudioContext: typeof AudioContext
    }
    win.__oryOsc = []
    const Ctor = win.AudioContext
    if (Ctor) {
      const original = Ctor.prototype.createOscillator
      Ctor.prototype.createOscillator = function (...args: unknown[]) {
        const osc = (original as (...a: unknown[]) => OscillatorNode).apply(this, args)
        // Capture the *scheduled* frequency: playChime calls
        // setValueAtTime(freq, t) before start(t), and .value stays at the
        // 440 default for future-scheduled events.
        let scheduledFreq = osc.frequency.value
        const setValueAtTime = osc.frequency.setValueAtTime.bind(osc.frequency)
        osc.frequency.setValueAtTime = (value: number, startTime: number) => {
          scheduledFreq = value
          return setValueAtTime(value, startTime)
        }
        const start = osc.start.bind(osc)
        osc.start = (...a: unknown[]) => {
          win.__oryOsc.push({ type: osc.type, freq: scheduledFreq })
          return (start as (...x: unknown[]) => void)(...a)
        }
        return osc
      }
    }
  })

  const pageErrors = await enterWorld(page)
  const before = await page.evaluate(() => (globalThis as unknown as { __oryOsc: unknown[] }).__oryOsc.length)

  // Stand at the mirror and press E for real: opens the mirror drawer and
  // plays the `interact` chime (notes 587.33 / 783.99 Hz).
  await teleportPlayer(page, -2.2, 8)
  await expect(page.locator('.ory-interact')).toContainText('mirror', { timeout: 15000 })
  await page.keyboard.press('KeyE')

  const started = await page.evaluate(
    (from: number) => (globalThis as unknown as { __oryOsc: { freq: number }[] }).__oryOsc.slice(from),
    before,
  )
  console.log(`SOUNDINFO oscillatorsAfterInteract=${JSON.stringify(started)}`)
  expect(started.length).toBeGreaterThanOrEqual(2)
  expect(started.map(o => o.freq)).toContain(587.33)
  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})

test('gamepad: synthetic pad moves, turns and interacts', async ({ page }) => {
  await page.addInitScript(() => {
    const win = globalThis as unknown as Record<string, unknown>
    const pad = {
      index: 0,
      id: 'Synthetic Standard Pad (test)',
      connected: true,
      mapping: 'standard',
      axes: [0, 0, 0, 0],
      buttons: Array.from({ length: 17 }, () => ({ pressed: false, value: 0 })),
      timestamp: 0,
    }
    win.__fakePad = pad
    Object.defineProperty(navigator, 'getGamepads', {
      configurable: true,
      value: () => [pad],
    })
  })

  const pageErrors = await enterWorld(page)
  const start = await playerPose(page)

  // Left stick up (axes[1] < 0) = forward.
  await page.evaluate(() => {
    ;(globalThis as unknown as { __fakePad: { axes: number[] } }).__fakePad.axes[1] = -0.9
  })
  await page.waitForTimeout(900)
  await page.evaluate(() => {
    ;(globalThis as unknown as { __fakePad: { axes: number[] } }).__fakePad.axes[1] = 0
  })
  const afterMove = await playerPose(page)
  console.log(`GAMEPADINFO start=${JSON.stringify(start)} afterMove=${JSON.stringify(afterMove)}`)
  expect(start.z - afterMove.z).toBeGreaterThan(0.5)

  // Right stick right (axes[2] > 0) = look right: yaw must change.
  await page.evaluate(() => {
    ;(globalThis as unknown as { __fakePad: { axes: number[] } }).__fakePad.axes[2] = 0.9
  })
  await page.waitForTimeout(600)
  await page.evaluate(() => {
    ;(globalThis as unknown as { __fakePad: { axes: number[] } }).__fakePad.axes[2] = 0
  })
  const afterLook = await playerPose(page)
  expect(Math.abs(afterLook.yaw - afterMove.yaw)).toBeGreaterThan(0.1)

  // Button 0 (bottom face button) = interact, same routing as E.
  await teleportPlayer(page, -2.2, 8)
  await expect(page.locator('.ory-interact')).toContainText('mirror', { timeout: 15000 })
  await page.evaluate(() => {
    const pad = (globalThis as unknown as { __fakePad: { buttons: { pressed: boolean }[] } }).__fakePad
    pad.buttons[0].pressed = true
  })
  await expect(page.locator('.ory-drawer')).toContainText(/mirror/i, { timeout: 15000 })
  await page.evaluate(() => {
    const pad = (globalThis as unknown as { __fakePad: { buttons: { pressed: boolean }[] } }).__fakePad
    pad.buttons[0].pressed = false
  })
  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})

test('pack2 street view: roofs, bay windows and café sign render', async ({ page }) => {
  const pageErrors = await enterWorld(page)
  // Morning light via the dev clock seek, then stand mid-Lane facing the
  // east-side café frontage (sign, awning, roofs and bays in frame).
  await page.evaluate(() => {
    const win = globalThis as unknown as {
      __orySeekLane: (s: number) => void
      __oryPlayer: { position: { set: (x: number, y: number, z: number) => void }; yaw: number }
    }
    win.__orySeekLane(16) // day 0, 10:00
    win.__oryPlayer.position.set(-4, 0, -12)
    win.__oryPlayer.yaw = -Math.PI / 2 // face +X (the café side)
    ;(win.__oryPlayer as unknown as { pitch: number }).pitch = 0.6 // tilt up toward rooflines
  })
  await expect(page.locator('.ory-clock')).toContainText('10:', { timeout: 15000 })
  await page.waitForTimeout(800)
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack2-street.png' })
  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})

test.describe('touch + reduced motion (mobile context)', () => {
  test.use({ hasTouch: true, reducedMotion: 'reduce', viewport: { width: 390, height: 844 } })

  test('touch controls move the player; reduced-motion CSS applies', async ({ page }) => {
    const pageErrors = await enterWorld(page)

    const reduced = await page.evaluate(
      () => globalThis.matchMedia('(prefers-reduced-motion: reduce)').matches,
    )
    expect(reduced).toBe(true)

    // Phone bottom bar (five + More) replaces the desktop sidebar.
    await expect(page.locator('.ory-side-bottom button', { hasText: 'Missions' })).toBeVisible()

    // Hold the on-screen forward button via real pointer events.
    const start = await playerPose(page)
    await page.evaluate(() => {
      const btn = document.querySelector<HTMLButtonElement>('button[aria-label="Move forward"]')
      btn?.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, pointerId: 7 }))
    })
    await page.waitForTimeout(1000)
    await page.evaluate(() => {
      const btn = document.querySelector<HTMLButtonElement>('button[aria-label="Move forward"]')
      btn?.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, pointerId: 7 }))
    })
    const afterTouch = await playerPose(page)
    // Spawn yaw is 0, so forward is -Z.
    expect(start.z - afterTouch.z).toBeGreaterThan(0.5)

    // Reduced-motion CSS actually collapses the interact prompt pulse.
    await teleportPlayer(page, -2.2, 8)
    await expect(page.locator('.ory-interact')).toBeVisible({ timeout: 15000 })
    const duration = await page.evaluate(() => {
      const el = document.querySelector('.ory-interact')
      return el ? globalThis.getComputedStyle(el).animationDuration : 'missing'
    })
    console.log(`REDUCEDMOTIONINFO animationDuration=${duration}`)
    // Chrome serializes 0.001ms as "1e-06s"; compare numerically in ms.
    const durationMs = duration.endsWith('ms') ? parseFloat(duration) : parseFloat(duration) * 1000
    expect(durationMs).toBeLessThanOrEqual(1)
    expect(pageErrors, pageErrors.join('\n')).toEqual([])
  })
})
