import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const password = 'correct-horse-1'

async function register(request: APIRequestContext, name: string): Promise<string> {
  const email = `venue-presence-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password, full_name: name },
  })
  expect(response.status()).toBe(201)
  return (await response.json()).access_token as string
}

async function enterFirstVenue(page: Page, token: string): Promise<string> {
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)
  await page.goto('/studio')
  await expect(page.getByRole('heading', { name: 'ORVYNE Studio' })).toBeVisible({ timeout: 30000 })
  await page.getByRole('button', { name: 'Enter 3D venue' }).first().click()
  const venue = page.getByRole('dialog', { name: /venue$/ })
  await expect(venue).toBeVisible({ timeout: 30000 })
  await expect(page.getByTestId('venue-canvas')).toBeVisible()
  const id = await venue.getAttribute('data-venue-id')
  if (!id) throw new Error('venue has no destination id')
  return id
}

test('two visitors share venue presence, avatars, Luna and pets inside a venue', async ({ browser, request }) => {
  test.setTimeout(180000)
  const aliceToken = await register(request, 'Venue Alice')
  const bobToken = await register(request, 'Venue Bob')

  const aliceContext = await browser.newContext()
  const bobContext = await browser.newContext()
  const alice = await aliceContext.newPage()
  const bob = await bobContext.newPage()
  try {
    const aliceVenue = await enterFirstVenue(alice, aliceToken)
    const bobVenue = await enterFirstVenue(bob, bobToken)
    expect(bobVenue).toBe(aliceVenue)

    const aliceDialog = alice.getByRole('dialog', { name: /venue$/ })
    const bobDialog = bob.getByRole('dialog', { name: /venue$/ })

    const visitorCount = async (page: Page) => {
      const text = await page.getByRole('dialog', { name: /venue$/ })
        .getByRole('status', { name: 'Venue presence' }).textContent()
      return Number(/(\d+)/.exec(text ?? '')?.[1] ?? 0)
    }
    await expect.poll(() => visitorCount(alice), { timeout: 30000 }).toBeGreaterThanOrEqual(2)
    await expect.poll(() => visitorCount(bob), { timeout: 30000 }).toBeGreaterThanOrEqual(2)

    // Each visitor renders the other visitor's avatar and shared Luna companion
    // inside the venue, not only the presence count. Other test visitors may
    // share the public venue, so assert at least one remote of each kind.
    const remoteCount = async (dialog: ReturnType<Page['getByRole']>, attribute: string) => {
      return Number(await dialog.getAttribute(attribute) ?? '0')
    }
    await expect.poll(() => remoteCount(aliceDialog, 'data-remote-avatars'), { timeout: 30000 }).toBeGreaterThanOrEqual(1)
    await expect.poll(() => remoteCount(bobDialog, 'data-remote-avatars'), { timeout: 30000 }).toBeGreaterThanOrEqual(1)
    await expect.poll(() => remoteCount(aliceDialog, 'data-remote-companions'), { timeout: 30000 }).toBeGreaterThanOrEqual(1)
    await expect.poll(() => remoteCount(bobDialog, 'data-remote-companions'), { timeout: 30000 }).toBeGreaterThanOrEqual(1)

    // Venue-scoped chat travels over the same presence socket.
    await alice.getByTestId('venue-chat').locator('summary').click()
    await bob.getByTestId('venue-chat').locator('summary').click()
    await bob.getByLabel('Message nearby shoppers').fill('Hello from the venue')
    await bob.getByTestId('venue-chat').getByRole('button', { name: 'Send' }).click()
    await expect(alice.getByRole('log', { name: 'Venue chat messages' })).toContainText('Hello from the venue', { timeout: 30000 })

    // Shared activities are scoped to the venue too.
    await alice.getByTestId('venue-chat').getByRole('button', { name: 'Start Dance circle' }).click()
    await expect(alice.getByTestId('mall-activity')).toContainText('Dance circle', { timeout: 30000 })
    await bob.getByTestId('venue-chat').getByRole('button', { name: 'Join activity' }).click()
    await expect(alice.getByTestId('mall-activity')).toContainText('in progress', { timeout: 30000 })
    await expect(bob.getByTestId('mall-activity')).toContainText('in progress', { timeout: 30000 })
  } finally {
    await aliceContext.close()
    await bobContext.close()
  }
})
