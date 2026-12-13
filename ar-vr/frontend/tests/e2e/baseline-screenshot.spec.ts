import { test, expect } from '@playwright/test'

test('baseline screenshot of the ORVYNE world home', async ({ request, page }) => {
  const email = `baseline-${Date.now()}@orvyne.local`
  const res = await request.post('http://127.0.0.1:8001/api/auth/register', {
    data: { email, password: 'Baseline123!', full_name: 'Baseline Tester' },
  })
  expect(res.ok()).toBeTruthy()
  const body = await res.json()
  const token = body.access_token

  await page.goto('http://127.0.0.1:5173/')
  await page.evaluate((t: string) => localStorage.setItem('orvyne_token', t), token)
  await page.reload()
  await page.waitForURL('http://127.0.0.1:5173/')
  await page.waitForSelector('.ory-app', { state: 'visible' })
  await page.waitForTimeout(3000)
  await page.screenshot({ path: '/home/user/Downloads/ORVYNE-main/report/baseline-home.png', fullPage: true })
})
