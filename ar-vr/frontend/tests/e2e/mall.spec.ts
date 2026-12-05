import { expect, test } from '@playwright/test'

/**
 * Galleria smoke test. Requires the gateway (8001) and BATISSE (9001) like the other journeys.
 * It only asserts what the UI exposes: the journey bar and its stages. Navigating the escalators by simulated
 * key presses is deliberately left to the unit tests in src/lib/mall.test.ts, which simulate the physics directly.
 */
test('journey bar is visible in walk mode and starts with Home complete', async ({ page }) => {
  await page.goto('/')
  const walk = page.getByRole('button', { name: /walk inside/i })
  test.skip(!(await walk.isVisible().catch(() => false)), 'Needs a signed-in session with a generated home')
  await walk.click()
  const bar = page.getByTestId('journey-bar')
  await expect(bar).toBeVisible()
  await expect(page.getByTestId('journey-home')).toHaveAttribute('data-done', 'true')
  await expect(page.getByTestId('journey-shop')).toHaveAttribute('data-done', 'false')
})
