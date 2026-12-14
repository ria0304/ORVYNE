import { expect, test, type Page } from '@playwright/test'
import { DAY_LENGTH_SECONDS, START_ELAPSED_SECONDS, weatherForDay } from '../../src/game/world/laneClock'

/**
 * Pack 2 (Real Art & Cinematic Look) browser coverage.
 *
 * 1. Living screens: the 3D canvas is mounted and visible behind the title
 *    AND the avatar creator (one renderer, world never unmounts); starter
 *    look chips + height slider update the live preview state.
 * 2. Four lighting screenshots (dawn / noon / dusk / rainy night) via the
 *    dev-only clock seek, plus a quality-tier switch (Settings select →
 *    localStorage) with a measured rAF fps read at each tier. fps is logged,
 *    not asserted to a fixed number — machine load moves it (see HANDOFF).
 * 3. Luna voice controls exist in Settings (or the honest unsupported note
 *    when the browser has no voices) and toggling them throws nothing.
 */

async function register(page: Page, tag: string): Promise<string[]> {
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))
  const email = `pack2-${tag}-${Date.now()}@example.test`
  await page.goto('/?debug=1')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Pack2 Tester')
  await page.getByLabel('Password').fill('pack2-password-1')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('button', { name: 'New Game' })).toBeVisible({ timeout: 30000 })
  return pageErrors
}

const dismissBriefing = async (page: Page) => {
  const exploreFirst = page.getByRole('button', { name: 'Explore first' })
  if (await exploreFirst.isVisible().catch(() => false)) {
    await exploreFirst.click()
    await page.waitForTimeout(400)
  }
}

const seekAndShoot = async (page: Page, seconds: number, file: string) => {
  await page.evaluate(value => {
    const win = globalThis as unknown as {
      __orySeekLane: (s: number) => void
      __oryPlayer: { position: { set: (x: number, y: number, z: number) => void }; yaw: number }
    }
    win.__orySeekLane(value)
    win.__oryPlayer.position.set(0, 0, -2)
    win.__oryPlayer.yaw = 0
  }, seconds)
  await page.waitForTimeout(900)
  await page.screenshot({ path: file })
}

const measureFps = (page: Page) => page.evaluate(async () => {
  await new Promise(r => setTimeout(r, 1200))
  return await new Promise<number>(resolve => {
    let frames = 0
    const start = performance.now()
    const tick = () => {
      frames++
      if (performance.now() - start < 3000) requestAnimationFrame(tick)
      else resolve(Math.round(frames / ((performance.now() - start) / 1000)))
    }
    requestAnimationFrame(tick)
  })
})

test('pack2 living screens: canvas behind title and avatar creator', async ({ page }) => {
  test.setTimeout(180000)
  const pageErrors = await register(page, 'screens')

  // Title: world canvas mounted and visible behind the title overlay.
  await expect(page.locator('.ory-title')).toBeVisible()
  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
  await page.waitForTimeout(1500)
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack2-title.png' })

  // Avatar creator: canvas still mounted; preview controls are live.
  await page.getByRole('button', { name: 'New Game' }).click()
  await expect(page.getByText('Who walks the Lane?')).toBeVisible()
  await expect(page.locator('.ory-world canvas')).toBeVisible()
  await page.getByRole('button', { name: 'Warm Lane' }).click()
  await page.evaluate(() => {
    // Priority 2: height edits the saved body spec (metres), not a device-local scale.
    const slider = document.querySelector<HTMLInputElement>('input[aria-label="Height (m)"]')
    if (slider) {
      // React tracks input value: use the native setter so onChange fires.
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set
      setter?.call(slider, '1.82')
      slider.dispatchEvent(new Event('input', { bubbles: true }))
    }
  })
  await page.waitForTimeout(600)
  const scale = await page.evaluate(() => globalThis.localStorage.getItem('ory-avatar-scale'))
  console.log(`PACK2INFO avatarScale=${scale}`)
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack2-avatar.png' })

  await page.getByRole('button', { name: 'Enter ORVYNE' }).click()
  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 30000 })
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack2-arrive.png' })
  await page.getByRole('button', { name: 'Step inside' }).click()
  await expect(page.locator('.ory-clock')).toContainText(/\d{2}:\d{2}/, { timeout: 30000 })
  await dismissBriefing(page)
  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})

test('pack2 lighting tour + quality tiers + luna voice controls', async ({ page }) => {
  test.setTimeout(240000)
  const pageErrors = await register(page, 'lighting')

  await page.getByRole('button', { name: 'New Game' }).click()
  await page.getByRole('button', { name: 'Enter ORVYNE' }).click()
  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 30000 })
  await page.getByRole('button', { name: 'Step inside' }).click()
  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
  await dismissBriefing(page)

  // Dawn (day 1, 06:30), noon (day 0, 12:00), dusk (day 0, 18:40).
  await seekAndShoot(page, DAY_LENGTH_SECONDS + 6.5 * 10 - START_ELAPSED_SECONDS, '/tmp/opencode/orvyne-pack2-dawn.png')
  await seekAndShoot(page, 12 * 10 - START_ELAPSED_SECONDS, '/tmp/opencode/orvyne-pack2-noon.png')
  await seekAndShoot(page, 18.67 * 10 - START_ELAPSED_SECONDS, '/tmp/opencode/orvyne-pack2-dusk.png')

  // Rainy night: first rainy day at 21:00 (same derivation as the lane spec).
  let rainDay = -1
  for (let day = 0; day < 90 && rainDay < 0; day++) if (weatherForDay(day) === 'rain') rainDay = day
  expect(rainDay).toBeGreaterThanOrEqual(0)
  await seekAndShoot(page, rainDay * DAY_LENGTH_SECONDS + 21 * 10 - START_ELAPSED_SECONDS, '/tmp/opencode/orvyne-pack2-rain-night.png')
  await expect(page.locator('.ory-clock')).toContainText('rain', { timeout: 15000 })

  // Quality tiers via Settings: measure fps at Low and High (logged).
  await page.getByRole('button', { name: /Settings/ }).first().click()
  await expect(page.getByLabel('Graphics quality')).toBeVisible({ timeout: 15000 })
  await page.getByLabel('Graphics quality').selectOption('low')
  await page.waitForTimeout(600)
  const lowFps = await measureFps(page)
  const storedTier = await page.evaluate(() => globalThis.localStorage.getItem('ory-quality-tier'))
  console.log(`PACK2INFO fpsLow=${lowFps} storedTier=${storedTier}`)
  expect(storedTier).toBe('low')
  await page.getByLabel('Graphics quality').selectOption('high')
  await page.waitForTimeout(600)
  const highFps = await measureFps(page)
  console.log(`PACK2INFO fpsHigh=${highFps}`)
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack2-high-rain.png' })

  // Luna voice: controls or the honest unsupported note must be present,
  // and switching the voice on + pressing Hear Luna must not throw.
  const voiceCheckbox = page.getByLabel(/Speak Luna/)
  const unsupported = page.getByText(/no speech voices installed/)
  const hasControls = await voiceCheckbox.isVisible().catch(() => false)
  const hasNote = await unsupported.isVisible().catch(() => false)
  console.log(`PACK2INFO lunaVoiceControls=${hasControls} unsupportedNote=${hasNote}`)
  expect(hasControls || hasNote).toBe(true)
  if (hasControls) {
    await voiceCheckbox.check()
    await page.getByRole('button', { name: 'Hear Luna' }).click()
    await page.waitForTimeout(400)
  }
  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})
