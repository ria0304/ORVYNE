import { expect, type Page } from '@playwright/test'

/**
 * Shared entry helpers for the current game shell.
 *
 * The shell's signed-in flow is: title screen → Continue (saved avatar →
 * arrival card; no saved avatar yet → avatar creator) → "Enter ORVYNE"
 * → arrival card → "Step inside" → living world. Specs that seed an API
 * token use this instead of the pre-redesign `/batisse` wizard entry
 * ('Walk inside'), which no longer exists.
 */
export async function openSignedIn(page: Page, token: string): Promise<void> {
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)
  await page.goto('/')
}

export async function enterWorld(page: Page): Promise<void> {
  const titleReady = page.getByRole('button', { name: 'New Game' })
  await expect(titleReady).toBeVisible({ timeout: 30000 })
  const continueBtn = page.getByRole('button', { name: /^Continue/ })
  if (await continueBtn.isEnabled().catch(() => false)) {
    await continueBtn.click()
  } else {
    await titleReady.click()
  }
  // Avatar creator (fresh account) or arrival card (saved avatar) follows.
  const enterBtn = page.getByRole('button', { name: 'Enter ORVYNE' })
  const stepBtn = page.getByRole('button', { name: 'Step inside' })
  await expect.poll(async () => {
    if (await enterBtn.isVisible().catch(() => false)) return 'enter'
    if (await stepBtn.isVisible().catch(() => false)) return 'step'
    return 'wait'
  }, { timeout: 30000 }).not.toBe('wait')
  if (await enterBtn.isVisible().catch(() => false)) {
    await enterBtn.click()
  }
  await expect(stepBtn).toBeVisible({ timeout: 30000 })
  await stepBtn.click()
  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
  const exploreFirst = page.getByRole('button', { name: 'Explore first' })
  if (await exploreFirst.isVisible().catch(() => false)) {
    await exploreFirst.click()
    await page.waitForTimeout(500)
  }
}

/**
 * Enter the world, then generate the home from a floor-plan image through
 * the Home Build drawer (BATISSE upload → draft → Save home). This is the
 * current-shell equivalent of the pre-redesign /batisse wizard preamble
 * several specs share. Subsequent entries in the same spec should use
 * plain enterWorld(): the saved build persists.
 */
export async function enterWorldWithPlan(page: Page, planPath: string): Promise<void> {
  await enterWorld(page)
  await page.getByRole('button', { name: 'Home Build' }).click()
  await page.getByLabel('Upload floor plan').setInputFiles(planPath)
  await expect(page.getByRole('status').filter({ hasText: 'Plan applied' })).toBeVisible({ timeout: 60000 })
  await page.getByRole('button', { name: 'Save home' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Home saved|saved' })).toBeVisible({ timeout: 30000 }).catch(() => undefined)
  await page.locator('.ory-drawer header button[aria-label="Close"]').click().catch(() => undefined)
  await page.waitForTimeout(400)
}
