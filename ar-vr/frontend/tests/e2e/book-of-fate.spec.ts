import { expect, test } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

/**
 * Book of Fate (current shell): the Stories drawer reports chapters
 * written by living them (backend progression state), with the current
 * chapter marked "being lived". The pre-redesign paged-book dialog
 * (Contents heading, arrow-key page turns remembered in localStorage)
 * was replaced by this chapters list, so paging assertions are gone;
 * the earned-progress assertions are unchanged.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

test('Book of Fate opens and reports earned progress', async ({ page, request }) => {
  const email = `book-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const registered = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Book Check' },
  })
  expect(registered.status()).toBe(201)
  const token = (await registered.json()).access_token as string

  await openSignedIn(page, token)
  await enterWorld(page)

  await page.getByRole('button', { name: 'Stories' }).click()
  const panel = page.getByRole('complementary', { name: 'Stories' })
  await expect(panel).toBeVisible()
  await expect(panel.getByText(/\d+ of \d+ chapters written by living them/)).toBeVisible()
  await expect(panel.getByText(/being lived/i).first()).toBeVisible()

  await panel.getByRole('button', { name: 'Close' }).click()
  await expect(panel).toBeHidden({ timeout: 10000 })
})
