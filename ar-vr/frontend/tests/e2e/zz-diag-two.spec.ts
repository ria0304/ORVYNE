import { expect, test, type Page } from '@playwright/test'

async function enterWorld(page: Page, name: string): Promise<void> {
  console.log(`[${name}] start ${new Date().toISOString()}`)
  page.on('pageerror', e => console.log(`[${name}] pageerror ${e.message}`))
  page.on('request', req => {
    if (req.url().includes('/api/auth/register')) console.log(`[${name}] register request @ ${new Date().toISOString()}`)
  })
  page.on('response', async res => {
    if (res.url().includes('/api/auth/register')) console.log(`[${name}] register response ${res.status()} @ ${new Date().toISOString()}`)
  })
  const email = `diag3-${Date.now()}-${Math.random().toString(36).slice(2, 6)}@example.test`
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeVisible()
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill(name)
  await page.getByLabel('Password').fill('lane-password-1')
  await page.getByRole('button', { name: 'Create account' }).click()
  const t0 = Date.now()
  await expect(page.getByRole('button', { name: 'New Game' })).toBeVisible({ timeout: 45000 })
  console.log(`[${name}] New Game visible +${Date.now() - t0}ms after submit`)
  await page.getByRole('button', { name: 'New Game' }).click()
  await expect(page.getByText('Who walks the Lane?')).toBeVisible()
  await page.getByRole('button', { name: 'Enter ORVYNE' }).click()
  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 20000 })
  await page.getByRole('button', { name: 'Step inside' }).click()
  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
  const exploreFirst = page.getByRole('button', { name: 'Explore first' })
  if (await exploreFirst.isVisible().catch(() => false)) {
    await exploreFirst.click()
    await page.waitForTimeout(500)
  }
  console.log(`[${name}] in world @ ${new Date().toISOString()}`)
}

test('diag two registers under load', async ({ browser }) => {
  test.setTimeout(240000)
  const a = await browser.newContext()
  const b = await browser.newContext()
  const ap = await a.newPage()
  const bp = await b.newPage()
  await enterWorld(ap, 'Diag Alice')
  await ap.waitForTimeout(3000)
  await enterWorld(bp, 'Diag Bob')
  await a.close()
  await b.close()
})
