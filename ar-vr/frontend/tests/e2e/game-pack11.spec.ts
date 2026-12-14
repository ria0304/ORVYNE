import { expect, test, type Page } from '@playwright/test'

/**
 * Pack 11 (Performance, Platforms & Final QA) browser coverage:
 * - settings persistence across a full reload (interact key remap, text scale)
 * - resume save: position written locally, restored on Continue → Step inside
 * - debug overlay (F9): live fps/draw-call/triangle readout is visible
 *   and its numbers are logged for report/ar-vr/PERFORMANCE.md
 */

async function enterWorld(page: Page): Promise<string[]> {
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))
  const email = `pack11-${Date.now()}@example.test`
  await page.goto('/')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Pack11 Tester')
  await page.getByLabel('Password').fill('pack11-password-1')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('button', { name: 'New Game' })).toBeVisible({ timeout: 30000 })
  await page.getByRole('button', { name: 'New Game' }).click()
  await expect(page.getByText('Who walks the Lane?')).toBeVisible()
  await page.getByRole('button', { name: 'Enter ORVYNE' }).click()
  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 30000 })
  await page.getByRole('button', { name: 'Step inside' }).click()
  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
  const dismissForecast = page.getByRole('button', { name: 'Dismiss forecast card' })
  if (await dismissForecast.isVisible().catch(() => false)) await dismissForecast.click()
  // Intro cards first (briefing is gated behind them), then forecast + briefing.
  for (let i = 0; i < 3; i++) {
    const next = page.getByRole('button', { name: 'Continue' })
    const done = page.getByRole('button', { name: 'Step into the Lane' })
    if (await done.isVisible().catch(() => false)) { await done.click(); break }
    if (await next.isVisible().catch(() => false)) await next.click()
    else break
  }
  for (let i = 0; i < 3; i++) {
    const dismissForecast = page.getByRole('button', { name: 'Dismiss forecast card' })
    if (await dismissForecast.isVisible().catch(() => false)) await dismissForecast.click()
    const exploreFirst = page.getByRole('button', { name: 'Explore first' })
    if (await exploreFirst.isVisible().catch(() => false)) await exploreFirst.click()
    else break
    await page.waitForTimeout(300)
  }
  return pageErrors
}

const playerPos = (page: Page) => page.evaluate(() => {
  const player = (globalThis as unknown as { __oryPlayer: { position: { x: number; z: number } } }).__oryPlayer
  return { x: player.position.x, z: player.position.z }
})

test('pack11 settings persist + resume position + debug overlay stats', async ({ page }) => {
  test.setTimeout(300000)
  const pageErrors = await enterWorld(page)

  // Remap interact key + text scale in Settings.
  await page.getByRole('button', { name: /Settings/ }).first().click()
  await expect(page.getByLabel('Interact key')).toBeVisible({ timeout: 15000 })
  await page.getByLabel('Interact key').selectOption('f')
  await page.evaluate(() => {
    const slider = document.querySelector<HTMLInputElement>('input[aria-label="Text size"]')
    if (slider) {
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set
      setter?.call(slider, '115')
      slider.dispatchEvent(new Event('input', { bubbles: true }))
    }
  })
  await page.getByRole('button', { name: 'Close' }).click()

  // Move to Studio 12 and wait for the periodic resume save (>8s interval).
  await page.evaluate(() => {
    const win = globalThis as unknown as {
      __oryPlayer: { position: { set: (x: number, y: number, z: number) => void }; yaw: number }
    }
    win.__oryPlayer.position.set(0, 0, -20)
    win.__oryPlayer.yaw = 0
  })
  await page.waitForTimeout(9500)
  const saved = await page.evaluate(() => globalThis.localStorage.getItem('ory-save-v1'))
  console.log(`PACK11INFO resumeSave=${saved}`)
  expect(saved).toContain('"version":2')
  expect(saved).toContain('"z":-20')

  // Debug overlay with live renderer stats (numbers feed PERFORMANCE.md).
  await page.keyboard.press('F9')
  await expect(page.locator('.ory-debug-overlay')).toBeVisible({ timeout: 10000 })
  await page.waitForTimeout(1200)
  const stats = await page.locator('.ory-debug-overlay').innerText()
  console.log(`PACK11INFO debugStats=${stats.replace(/\s+/g, ' ')}`)
  expect(stats).toContain('calls')
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack11-debug.png' })
  await page.keyboard.press('F9')

  // Full reload: auth restores, settings persist, Continue resumes position.
  await page.reload()
  await expect(page.getByRole('button', { name: /Continue/ })).toBeVisible({ timeout: 30000 })
  await page.getByRole('button', { name: /Continue/ }).click()
  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 20000 })
  await page.getByRole('button', { name: 'Step inside' }).click()
  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
  // Briefing modal and the morning forecast card can stack after reload;
  // wait for the briefing (it renders after hydrate), then dismiss in a loop.
  await expect(page.getByRole('button', { name: 'Explore first' })).toBeVisible({ timeout: 20000 })
  for (let i = 0; i < 4; i++) {
    const dismissForecast = page.getByRole('button', { name: 'Dismiss forecast card' })
    if (await dismissForecast.isVisible().catch(() => false)) await dismissForecast.click()
    const exploreFirst = page.getByRole('button', { name: 'Explore first' })
    if (await exploreFirst.isVisible().catch(() => false)) await exploreFirst.click()
    else break
    await page.waitForTimeout(300)
  }

  const pos = await playerPos(page)
  console.log(`PACK11INFO resumedPos=${JSON.stringify(pos)}`)
  expect(Math.hypot(pos.x - 0, pos.z - (-20))).toBeLessThan(4)

  await page.getByRole('button', { name: /Settings/ }).first().click()
  await expect(page.getByLabel('Interact key')).toBeVisible({ timeout: 15000 })
  await expect(page.getByLabel('Interact key')).toHaveValue('f')
  await expect(page.getByLabel('Text size')).toHaveValue('115')

  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})
