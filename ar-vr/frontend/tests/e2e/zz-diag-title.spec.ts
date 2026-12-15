import { expect, test, type Page } from '@playwright/test'

test('diag title delay', async ({ page }) => {
  test.setTimeout(120000)
  const t0 = Date.now()
  const since = () => `+${Date.now() - t0}ms`
  page.on('request', req => {
    if (req.url().includes('/api/') || req.url().includes(':8001')) console.log(`REQ ${since()} ${req.method()} ${req.url()}`)
  })
  page.on('response', res => {
    if (res.url().includes('/api/') || res.url().includes(':8001')) console.log(`RES ${since()} ${res.status()} ${res.url()}`)
  })
  page.on('pageerror', e => console.log(`PAGEERROR ${e.message}`))
  page.on('console', m => { if (m.type() === 'error' || m.type() === 'warning') console.log(`CONSOLE ${m.type()} ${m.text()}`) })
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeVisible()
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(`diag4-${Date.now()}@example.test`)
  await page.getByLabel('Name').fill('Diag Four')
  await page.getByLabel('Password').fill('lane-password-1')
  console.log(`SUBMIT ${since()}`)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('button', { name: 'New Game' })).toBeVisible({ timeout: 40000 })
  console.log(`NEWGAME ${since()}`)
})
