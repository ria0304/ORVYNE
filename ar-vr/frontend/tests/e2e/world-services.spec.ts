import { expect, test } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

test('in-world service doors open the real service without leaving the world', async ({ page, request }) => {
  const email = `world-services-${Date.now()}@example.com`
  const registration = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password: 'correct-horse-1' } })
  expect(registration.status()).toBe(201)
  const token = (await registration.json()).access_token as string
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)
  await page.goto('/')
  await expect(page.getByRole('navigation', { name: 'ORVYNE world navigation' })).toBeVisible({ timeout: 30000 })

  await page.evaluate(() => window.dispatchEvent(new CustomEvent('orvyne:open-service', { detail: { service: 'wya' } })))
  const wya = page.getByRole('dialog', { name: 'WYA Wardrobe' })
  await expect(wya).toBeVisible()
  await expect(wya.getByRole('heading', { name: 'Your wardrobe, dressed for the world.' })).toBeVisible()
  await wya.getByRole('button', { name: 'Back to world' }).click()
  await expect(wya).toHaveCount(0)

  await page.evaluate(() => window.dispatchEvent(new CustomEvent('orvyne:open-service', { detail: { service: 'tryon' } })))
  const tryon = page.getByRole('dialog', { name: 'TryOn Fitting Room' })
  await expect(tryon).toBeVisible()
  await expect(tryon.getByRole('heading', { name: 'See the piece on your avatar.' })).toBeVisible()
  await tryon.getByRole('button', { name: 'Back to world' }).click()
  await expect(tryon).toHaveCount(0)
})
