import { expect, test, type Page } from '@playwright/test'
import { submitRegistrationAndWaitForTitle } from './helpers'

/**
 * Signed-in password change: the Settings drawer verifies the current
 * password, updates it, and keeps this device signed in. The old password
 * then fails and the new one signs in.
 */
async function enterWorld(page: Page): Promise<string> {
  const email = `security-${Date.now()}@example.test`
  await page.goto('/')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Security Tester')
  await page.getByLabel('Password').fill('old-password-1')
  await submitRegistrationAndWaitForTitle(page)
  await page.getByRole('button', { name: 'New Game' }).click()
  await expect(page.getByText('Who walks the Lane?')).toBeVisible()
  await page.getByRole('button', { name: 'Enter ORVYNE' }).click()
  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 30000 })
  await page.getByRole('button', { name: 'Step inside' }).click()
  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
  const exploreFirst = page.getByRole('button', { name: 'Explore first' })
  if (await exploreFirst.isVisible().catch(() => false)) await exploreFirst.click()
  return email
}

test('change password from Settings, then sign in with the new password', async ({ page }) => {
  test.setTimeout(180000)
  const email = await enterWorld(page)

  await page.getByRole('button', { name: /Settings/ }).first().click()
  await expect(page.getByRole('button', { name: 'Change password' })).toBeVisible({ timeout: 15000 })

  // Mismatched confirmation is refused before any request is sent.
  await page.getByLabel('Current password').fill('old-password-1')
  await page.getByLabel('New password (at least 8 characters)').fill('new-password-2')
  const drawer = page.locator('.ory-drawer')
  await page.getByLabel('Confirm new password').fill('different-password-3')
  await page.getByRole('button', { name: 'Change password' }).click()
  await expect(drawer.getByRole('alert')).toContainText('do not match')

  await page.getByLabel('Confirm new password').fill('new-password-2')
  await page.getByRole('button', { name: 'Change password' }).click()
  await expect(drawer.getByText('Password changed')).toBeVisible({ timeout: 15000 })

  await drawer.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeVisible()

  // The old password no longer works.
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill('old-password-1')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('alert')).toContainText('Invalid email or password')

  // The new password signs in.
  await page.getByLabel('Password').fill('new-password-2')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('button', { name: 'New Game', exact: true })).toBeVisible({ timeout: 30000 })
})
