import { expect, test, type Page } from '@playwright/test'

async function enterWorld(page: Page, name: string, logAll = false): Promise<void> {
  const t0 = Date.now()
  const since = () => `+${Date.now() - t0}ms`
  if (logAll) {
    page.on('request', req => { if (req.url().includes('/api/')) console.log(`BOB REQ ${since()} ${req.method()} ${req.url()}`) })
    page.on('response', res => { if (res.url().includes('/api/')) console.log(`BOB RES ${since()} ${res.status()} ${res.url()}`) })
    page.on('pageerror', e => console.log(`BOB PAGEERROR ${since()} ${e.message}`))
    page.on('console', m => { if (m.type() === 'error') console.log(`BOB CONSOLE ${since()} ${m.text()}`) })
  }
  const email = `diag5-${name.replace(/\s/g, '')}-${Date.now()}@example.test`
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeVisible()
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill(name)
  await page.getByLabel('Password').fill('lane-password-1')
  console.log(`BOB SUBMIT ${since()}`)
  await page.bringToFront()
  await page.getByRole('button', { name: 'Create account' }).click()
  await page.waitForTimeout(50)
  await page.bringToFront()
  await expect(page.getByRole('button', { name: 'New Game' })).toBeVisible({ timeout: 45000 })
  console.log(`BOB NEWGAME ${since()}`)
  await page.getByRole('button', { name: 'New Game' }).click()
  await expect(page.getByText('Who walks the Lane?')).toBeVisible()
  await page.getByRole('button', { name: 'Enter ORVYNE' }).click()
  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 20000 })
  await page.getByRole('button', { name: 'Step inside' }).click()
  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
  console.log(`BOB WORLD ${since()}`)
}

test('diag bob delay under alice load', async ({ browser }) => {
  test.setTimeout(240000)
  const a = await browser.newContext()
  const b = await browser.newContext()
  const ap = await a.newPage()
  const bp = await b.newPage()
  await enterWorld(ap, 'Diag Alice')
  await ap.waitForTimeout(3000)
  await enterWorld(bp, 'Diag Bob2', true)
  await a.close()
  await b.close()
})
