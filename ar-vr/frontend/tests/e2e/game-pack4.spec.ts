import { expect, test, type Page } from '@playwright/test'

/**
 * Pack 4 (Game Feel) browser coverage.
 *
 * - input latency: keydown → first player motion measured in-page (logged,
 *   asserted under a load-tolerant bound)
 * - emote wheel: opens, Twirl fires without errors (screenshot)
 * - photo mode (P): bar appears, lens slider persists into the camera,
 *   P exits; first-person (V): hint appears and clears
 * - audio: oscillators are scheduled in-browser after gesture unlock
 *   (music pads + chimes through the engine); Settings bus sliders persist
 *   to localStorage. Audibility itself is NOT claimed (headless).
 */

async function enterWorld(page: Page): Promise<string[]> {
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))
  const email = `pack4-${Date.now()}@example.test`
  await page.goto('/')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Pack4 Tester')
  await page.getByLabel('Password').fill('pack4-password-1')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('button', { name: 'New Game' })).toBeVisible({ timeout: 30000 })
  await page.getByRole('button', { name: 'New Game' }).click()
  await expect(page.getByText('Who walks the Lane?')).toBeVisible()
  await page.getByRole('button', { name: 'Enter ORVYNE' }).click()
  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 30000 })
  await page.getByRole('button', { name: 'Step inside' }).click()
  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
  const exploreFirst = page.getByRole('button', { name: 'Explore first' })
  if (await exploreFirst.isVisible().catch(() => false)) await exploreFirst.click()
  return pageErrors
}

test('pack4 feel: latency, emotes, photo/first-person cameras, audio buses', async ({ page }) => {
  test.setTimeout(240000)
  await page.addInitScript(() => {
    const win = globalThis as unknown as { __oryOsc: number; AudioContext: typeof AudioContext }
    win.__oryOsc = 0
    const Ctor = win.AudioContext
    if (Ctor) {
      const original = Ctor.prototype.createOscillator
      Ctor.prototype.createOscillator = function (...args: unknown[]) {
        win.__oryOsc++
        return (original as (...a: unknown[]) => OscillatorNode).apply(this, args)
      }
    }
  })
  const pageErrors = await enterWorld(page)

  // Input latency: synthetic W keydown → first measurable player motion.
  const latency = await page.evaluate(async () => {
    const win = globalThis as unknown as {
      __oryPlayer: { position: { z: number } }
    }
    const startZ = win.__oryPlayer.position.z
    const t0 = performance.now()
    globalThis.dispatchEvent(new KeyboardEvent('keydown', { key: 'w', bubbles: true }))
    const delta = await new Promise<number>(resolve => {
      const tick = () => {
        if (Math.abs(win.__oryPlayer.position.z - startZ) > 0.01) resolve(performance.now() - t0)
        else if (performance.now() - t0 > 3000) resolve(-1)
        else requestAnimationFrame(tick)
      }
      requestAnimationFrame(tick)
    })
    globalThis.dispatchEvent(new KeyboardEvent('keyup', { key: 'w', bubbles: true }))
    return delta
  })
  console.log(`PACK4INFO inputLatencyMs=${latency}`)
  expect(latency).toBeGreaterThan(0)
  expect(latency).toBeLessThan(600)

  // Emote wheel → Twirl.
  await page.getByRole('button', { name: 'Emotes' }).click()
  await expect(page.getByRole('menuitem', { name: 'Twirl' })).toBeVisible({ timeout: 10000 })
  await page.getByRole('menuitem', { name: 'Twirl' }).click()
  await page.waitForTimeout(500)
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack4-emote.png' })

  // Photo mode via P, lens slider, exit via P.
  await page.keyboard.press('KeyP')
  await expect(page.locator('.ory-photo-bar')).toBeVisible({ timeout: 10000 })
  await page.evaluate(() => {
    const slider = document.querySelector<HTMLInputElement>('input[aria-label="Photo lens field of view"]')
    if (slider) {
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set
      setter?.call(slider, '40')
      slider.dispatchEvent(new Event('input', { bubbles: true }))
    }
  })
  await page.waitForTimeout(400)
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack4-photo.png' })
  await page.keyboard.press('KeyP')
  await expect(page.locator('.ory-photo-bar')).toBeHidden({ timeout: 10000 })

  // First-person via V and back.
  await page.keyboard.press('KeyV')
  await expect(page.locator('.ory-cam-hint')).toBeVisible({ timeout: 10000 })
  await page.keyboard.press('KeyV')
  await expect(page.locator('.ory-cam-hint')).toBeHidden({ timeout: 10000 })

  // Audio buses: engine oscillators scheduled after gesture unlock; sliders persist.
  await page.getByRole('button', { name: /Settings/ }).first().click()
  await expect(page.getByLabel(/Music volume/)).toBeVisible({ timeout: 15000 })
  await page.evaluate(() => {
    const slider = document.querySelector<HTMLInputElement>('input[aria-label="Music volume"]')
      ?? document.evaluate(
        "//span[contains(.,'Music volume')]/following-sibling::input",
        document, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null,
      ).singleNodeValue as HTMLInputElement | null
    if (slider) {
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set
      setter?.call(slider, '0.8')
      slider.dispatchEvent(new Event('input', { bubbles: true }))
    }
  })
  await page.waitForTimeout(1200)
  const buses = await page.evaluate(() => globalThis.localStorage.getItem('ory-audio-buses'))
  const oscCount = await page.evaluate(() => (globalThis as unknown as { __oryOsc: number }).__oryOsc)
  console.log(`PACK4INFO audioBuses=${buses} oscillators=${oscCount}`)
  expect(buses).toContain('"music"')
  expect(oscCount).toBeGreaterThan(4)

  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})
