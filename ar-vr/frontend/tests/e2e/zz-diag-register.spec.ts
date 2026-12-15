import { test } from '@playwright/test'

test('diag register', async ({ page }) => {
  const errors: string[] = []
  const consoles: string[] = []
  page.on('pageerror', e => errors.push(`pageerror: ${e.message}\n${e.stack ?? ''}`))
  page.on('console', m => consoles.push(`${m.type()}: ${m.text()}`))
  page.on('requestfailed', r => consoles.push(`requestfailed: ${r.url()} ${r.failure()?.errorText ?? ''}`))
  await page.goto('/')
  await page.getByRole('button', { name: 'Create an account' }).click()
  const email = `diag-${Date.now()}@example.test`
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Diag User')
  await page.getByLabel('Password').fill('lane-password-1')
  await page.getByRole('button', { name: 'Create account' }).click()
  await page.waitForTimeout(25000)
  console.log('URL:', page.url())
  console.log('BODY:', (await page.locator('body').innerText().catch(() => '<no body>')).slice(0, 2000))
  console.log('STORAGE:', await page.evaluate(() => JSON.stringify({ ...localStorage })))
  console.log('ERRORS:', JSON.stringify(errors, null, 2))
  console.log('CONSOLE:', JSON.stringify(consoles.slice(-40), null, 2))
  await page.screenshot({ path: '/tmp/opencode/diag-register.png', fullPage: true })
})
