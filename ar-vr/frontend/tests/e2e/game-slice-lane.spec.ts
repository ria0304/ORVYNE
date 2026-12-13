import { expect, test } from '@playwright/test'

/**
 * Pack 1 living-Lane smoke: register -> title -> avatar -> arrive -> play.
 * Asserts the world canvas mounts, the HUD Lane clock ticks in, the fps
 * readout leaves its placeholder, and the page throws no JS errors.
 * Needs the gateway on :8001 (see ar-vr/README); downstream services may
 * be down — the slice uses gateway endpoints only.
 */
test('living lane: register, enter the world, clock and canvas are alive', async ({ page }) => {
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))

  const stamp = Date.now()
  const email = `lane-pack1-${stamp}@example.test`

  await page.goto('/')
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

  // The always-mounted 3D world and HUD arrive.
  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
  await expect(page.locator('.ory-clock')).toContainText(/\d{2}:\d{2}/, { timeout: 30000 })
  await expect(page.locator('.ory-fps')).not.toHaveText('— fps', { timeout: 30000 })

  // Walk a little; movement must not throw. (No canvas click: HUD
  // overlays legitimately intercept pointer events over the canvas,
  // and WorldCanvas listens for keys on window.)
  await page.keyboard.down('KeyW')
  await page.waitForTimeout(1200)
  await page.keyboard.up('KeyW')

  await page.screenshot({ path: '/tmp/opencode/orvyne-lane-smoke.png' })
  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})
