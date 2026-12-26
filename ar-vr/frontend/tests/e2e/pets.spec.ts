import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

async function createAccount(request: APIRequestContext): Promise<string> {
  const email = `pets-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Pet Owner' },
  })
  expect(response.status()).toBe(201)
  return (await response.json()).access_token
}

// Entry uses the shared current-shell helper (title -> Continue/avatar ->
// Step inside); product assertions below are unchanged.

test('adopting, caring for and reloading a pet', async ({ page, request }) => {
  const token = await createAccount(request)
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  await openSignedIn(page, token)
  await enterWorld(page)

  // Current shell: pets live in the Friends drawer ("Companion pet"
  // section) — species select, name input, care actions by lowercase verb.
  await page.getByRole('button', { name: 'Friends' }).click()
  const panel = page.getByRole('complementary', { name: 'Friends' })
  await expect(panel).toBeVisible()

  await panel.getByLabel('Pet species').selectOption('dog')
  await panel.getByLabel('Pet name').fill('Biscuit')
  await panel.getByRole('button', { name: 'Adopt Biscuit' }).click()

  await expect(panel.getByText(/Biscuit · dog/)).toBeVisible()
  await expect(panel.getByText(/fullness \d+/i)).toBeVisible()

  await panel.getByRole('button', { name: /^feed/i }).click()
  await expect(panel.getByRole('button', { name: /^feed/i })).toBeDisabled()

  // Close the panel so the 3D world resumes with the pet entity in the scene.
  await page.keyboard.press('Escape')
  await page.waitForTimeout(1200)
  expect(errors).toEqual([])

  await expect.poll(async () => {
    const response = await request.get(`${GATEWAY}/api/pets`, { headers: { Authorization: `Bearer ${token}` } })
    const body = await response.json()
    return body.pets?.[0]?.name
  }).toBe('Biscuit')

  await page.reload()
  await enterWorld(page)
  await page.getByRole('button', { name: 'Friends' }).click()
  await expect(page.getByRole('complementary', { name: 'Friends' }).getByText(/Biscuit · dog/)).toBeVisible()
  await expect(page.getByRole('complementary', { name: 'Friends' }).getByText(/fullness \d+/i)).toBeVisible()
})

test('a second account never sees the first account\'s pet', async ({ page, request }) => {
  const first = await createAccount(request)
  await openSignedIn(page, first)
  await enterWorld(page)
  await page.getByRole('button', { name: 'Friends' }).click()
  const panel = page.getByRole('complementary', { name: 'Friends' })
  await panel.getByLabel('Pet name').fill('Mochi')
  await panel.getByRole('button', { name: 'Adopt Mochi' }).click()
  await expect(panel.getByText(/Mochi · dog/)).toBeVisible()

  const second = await createAccount(request)
  const response = await request.get(`${GATEWAY}/api/pets`, { headers: { Authorization: `Bearer ${second}` } })
  const body = await response.json()
  expect(body.pets).toEqual([])
})
