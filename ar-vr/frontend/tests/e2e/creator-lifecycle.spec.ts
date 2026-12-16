import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

/**
 * Full creator lifecycle through the living game shell: create a Studio
 * creation, add and move an object in LiveCoEdit, save a shared version,
 * submit for publication (unapproved = not discoverable), approve as the
 * seeded admin account, then let another resident discover and visit the
 * resident-built destination on North Avenue.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const ADMIN_EMAIL = 'orvyne-e2e-admin@example.test'

async function register(request: APIRequestContext, name: string, email?: string): Promise<{ token: string; email: string }> {
  const address = email ?? `creator-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.test`
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email: address, password: 'correct-horse-1', full_name: name },
  })
  expect(res.status(), await res.text()).toBe(201)
  return { token: (await res.json()).access_token, email: address }
}

const dynamicslug = (creationId: string) => {
  const slug = creationId.toLowerCase().replace(/^cr[_-]/, '').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '')
  return `cr-${slug || 'venue'}`
}

async function openStudio(page: Page): Promise<void> {
  await page.getByRole('button', { name: 'Studio', exact: true }).click()
  await expect(page.getByLabel('New creation title')).toBeVisible({ timeout: 15000 })
}

test.describe.configure({ timeout: 180_000 })

test('creator creates, co-edits, publishes, gets approved, is discovered and visited', async ({ browser, request }) => {
  const creator = await register(request, 'Creator Resident')
  const visitor = await register(request, 'Visitor Resident')
  const admin = await register(request, 'E2E Admin', ADMIN_EMAIL)
  const title = `E2E Pavilion ${Date.now().toString(36)}`
  const creatorAuth = { Authorization: `Bearer ${creator.token}` }
  const visitorAuth = { Authorization: `Bearer ${visitor.token}` }
  const adminAuth = { Authorization: `Bearer ${admin.token}` }

  const creatorContext = await browser.newContext()
  const visitorContext = await browser.newContext()
  const creatorPage = await creatorContext.newPage()
  const visitorPage = await visitorContext.newPage()
  try {
    await openSignedIn(creatorPage, creator.token)
    await enterWorld(creatorPage)
    await openStudio(creatorPage)

    await creatorPage.getByLabel('New creation title').fill(title)
    await creatorPage.getByLabel('Creation kind').selectOption('environment')
    await creatorPage.getByRole('button', { name: 'Create', exact: true }).click()
    const item = creatorPage.locator('.ory-codex-item').filter({ hasText: title })
    await expect(item).toBeVisible({ timeout: 20000 })

    await item.getByRole('button', { name: 'Co-edit live' }).click()
    const live = creatorPage.getByLabel(`Live co-editing ${title}`)
    await expect(live).toBeVisible({ timeout: 15000 })
    await expect(live).toContainText('add a piece below')
    await live.getByRole('button', { name: 'Add piece' }).click()
    await expect(live.getByLabel('Objects in this creation').getByRole('button')).toHaveCount(1)
    await live.getByRole('button', { name: 'Move east' }).click()
    await live.getByRole('button', { name: 'Save shared version' }).click()
    await expect(live.getByRole('status')).toContainText('Saved version', { timeout: 20000 })

    const listed = await (await request.get(`${GATEWAY}/api/creations`, { headers: creatorAuth })).json() as {
      creations: Array<{ creation_id: string; title: string; current_version?: number }>
    }
    const creation = listed.creations.find(row => row.title === title)
    expect(creation, 'created creation is listed').toBeTruthy()
    const creationId = creation!.creation_id

    const detail = await (await request.get(`${GATEWAY}/api/creations/${creationId}`, { headers: creatorAuth })).json() as {
      current_version?: number
      data?: { objects?: Array<{ asset_id: string; position: { x: number; z: number } }> }
    }
    expect(detail.data?.objects?.length ?? 0).toBeGreaterThanOrEqual(1)
    expect(detail.data!.objects![0].position.x).toBeGreaterThan(-0.1)
    expect(detail.current_version ?? 0).toBeGreaterThanOrEqual(2)

    // Launch in Explore: submitted for moderation, but not discoverable yet.
    await item.getByRole('button', { name: 'Launch in Explore' }).click()
    await expect(creatorPage.getByRole('status').filter({ hasText: 'submitted for moderation' })).toBeVisible({ timeout: 20000 })
    const beforeApproval = await (await request.get(`${GATEWAY}/api/creations/discover`, {
      headers: visitorAuth, params: { q: title },
    })).json() as { creations: Array<{ creation_id: string }> }
    expect(beforeApproval.creations.some(row => row.creation_id === creationId)).toBe(false)

    // Non-admin cannot approve; the seeded admin email can.
    const forbidden = await request.post(`${GATEWAY}/api/creations/${creationId}/moderate`, {
      headers: visitorAuth, data: { decision: 'approve' },
    })
    expect(forbidden.status()).toBe(403)
    const approved = await request.post(`${GATEWAY}/api/creations/${creationId}/moderate`, {
      headers: adminAuth, data: { decision: 'approve' },
    })
    expect(approved.status(), await approved.text()).toBe(200)
    expect((await approved.json()).moderation_status).toBe('approved')

    // Visitor discovers it in the Studio drawer and visits the dynamic venue.
    await openSignedIn(visitorPage, visitor.token)
    await enterWorld(visitorPage)
    await openStudio(visitorPage)
    await visitorPage.getByLabel('Search destinations').fill(title)
    const searchRow = visitorPage.locator('.ory-row').filter({ has: visitorPage.getByLabel('Search destinations') })
    await searchRow.getByRole('button', { name: 'Search' }).click()
    const card = visitorPage.locator('.ory-event-card').filter({ hasText: title }).first()
    await expect(card).toBeVisible({ timeout: 20000 })
    await card.getByRole('button', { name: 'Visit' }).click()
    await expect(visitorPage.locator('.ory-luna-speech p')).toContainText(`Welcome to ${title}`, { timeout: 20000 })
    await expect.poll(() => visitorPage.evaluate(
      () => (globalThis as unknown as { __oryPlace?: string | null }).__oryPlace ?? null,
    ), { timeout: 20000 }).toBe(dynamicslug(creationId))
  } finally {
    await creatorContext.close()
    await visitorContext.close()
  }
})
