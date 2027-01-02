import { test, expect } from '@playwright/test'

/**
 * Account-recovery UI: the login card exposes the recovery request form, it
 * reports the gateway's honest answer (503 when email delivery is not
 * configured locally), and a recovery link with ?recovery_token= opens the
 * set-new-password form with client-side validation.
 */
test.describe('account recovery UI', () => {
  test('forgot password asks the gateway and reports its honest answer', async ({ page }) => {
    await page.goto('/')
    await page.getByRole('button', { name: 'Forgot password?' }).click()
    await page.getByLabel('Email').fill('nobody@example.com')
    await page.getByRole('button', { name: 'Send recovery link' }).click()
    // Local E2E runs without SMTP: the gateway answers 503, never a fake success.
    const alert = page.getByRole('alert')
    const status = page.getByRole('status')
    await expect(alert.or(status)).toBeVisible()
    const text = await alert.or(status).textContent()
    expect(text).toMatch(/not configured|recovery link/i)
    await page.getByRole('button', { name: 'Back to sign in' }).click()
    await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible()
  })

  test('a recovery link opens the reset form and validates matching passwords', async ({ page }) => {
    await page.goto('/?recovery_token=not-a-real-token-value-123456')
    await expect(page.getByRole('button', { name: 'Set new password' })).toBeVisible()
    await page.getByLabel('New password', { exact: true }).fill('new-password-1')
    await page.getByLabel('Confirm new password', { exact: true }).fill('different-password-2')
    await page.getByRole('button', { name: 'Set new password' }).click()
    await expect(page.getByRole('alert')).toContainText('do not match')
    // A malformed code is rejected by the backend, not accepted.
    await page.getByLabel('Confirm new password', { exact: true }).fill('new-password-1')
    await page.getByRole('button', { name: 'Set new password' }).click()
    await expect(page.getByRole('alert')).toContainText(/invalid or expired recovery token/i)
  })
})
