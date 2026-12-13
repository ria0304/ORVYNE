import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))

test('Book of Fate opens and reports earned progress', async ({ page, request }) => {
  const email = `book-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const registered = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Book Check' },
  })
  expect(registered.status()).toBe(201)
  const token = (await registered.json()).access_token as string
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)

  await page.goto('/batisse')
  await page.getByLabel('Floor plan file').setInputFiles(PLAN)
  const scale = page.getByRole('group', { name: 'Set plan scale' })
  await expect(scale).toBeVisible({ timeout: 30000 })
  await scale.getByLabel(/longest wall/).fill('10')
  await scale.getByRole('button', { name: 'Set scale' }).click()
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) {
    await welcome.getByRole('button', { name: 'Got it' }).click()
  }
  await page.getByRole('button', { name: 'Walk inside' }).click()

  const bookButton = page.getByRole('button', { name: 'Open the Book of Fate' })
  await expect(bookButton).toBeVisible({ timeout: 30000 })
  await bookButton.evaluate((el: HTMLElement) => el.click())
  const dialog = page.getByRole('dialog', { name: 'Book of Fate' })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByRole('heading', { name: 'Contents' })).toBeVisible()
  await expect(dialog.getByText(/pages written/)).toBeVisible()
  await expect(dialog.getByText(/being lived/i).first()).toBeVisible()
  // Arrow keys turn pages, and the reading place is remembered per user.
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('ArrowLeft')
  const savedPage = await page.evaluate(() => {
    for (let i = 0; i < localStorage.length; i += 1) {
      const key = localStorage.key(i)
      if (key?.startsWith('orvyne.book-page.v1.')) return localStorage.getItem(key)
    }
    return null
  })
  expect(savedPage).toBeTruthy()
  await dialog.getByRole('button', { name: 'Close the book' }).evaluate((el: HTMLElement) => el.click())
  await expect(dialog).toBeHidden({ timeout: 10000 })
})
