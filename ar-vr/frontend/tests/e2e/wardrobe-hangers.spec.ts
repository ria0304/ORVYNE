import { fileURLToPath } from 'node:url'
import { test, expect, type APIRequestContext, type Page } from '@playwright/test'
import { enterWorld, enterWorldWithPlan, openSignedIn } from './helpers'

/**
 * Wardrobe (current shell): every garment in the user's WYA wardrobe is
 * listed in the Wardrobe drawer, wearing one updates the shared avatar,
 * and complete looks can be saved/worn/deleted from the drawer's Saved
 * looks section (gateway /api/integrate/looks). The pre-redesign model
 * (select garment → compose with fabric scan + generated jewellery in
 * the old BatissePage workspace) was replaced by direct wear + save the
 * worn look, so composition legs assert the current equivalents and say
 * so where they differ. Needs live WYA (9002, spawned by global-setup),
 * BATISSE (9001), gateway and frontend.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const WYA = process.env.E2E_WYA ?? 'http://127.0.0.1:9002'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))
const email = `wardrobe-${Date.now()}@example.com`
const password = 'correct-horse-1'

const GARMENTS = [
  { name: 'White Tee', category: 'Tops', color: 'White', fabric: 'cotton' },
  { name: 'Blue Jeans', category: 'Bottoms', color: 'Blue', fabric: 'denim' },
  { name: 'Black Blazer', category: 'Outerwear', color: 'Black', fabric: 'wool' },
  { name: 'Red Dress', category: 'Dresses', color: 'Red', fabric: 'silk' },
  { name: 'White Sneakers', category: 'Shoes', color: 'White', fabric: 'leather' },
  { name: 'Tan Tote', category: 'Bags', color: 'Tan', fabric: 'leather' },
]

const STUB_GARMENT = {
  item_id: 'wya-tee', name: 'White Tee', category: 'Tops', color: 'White', fabric: 'cotton',
  brand: 'ORVYNE', image_url: 'data:image/gif;base64,R0lGODlhAQABAAAAACw=', wear_count: 2,
  price: 25, sustainability_score: 8,
}
const advanceFrames = async (page: Page, frames = 30) => {
  await page.evaluate((total) => new Promise<void>((resolve) => {
    let remaining = total
    const step = () => {
      remaining -= 1
      if (remaining <= 0) resolve()
      else requestAnimationFrame(step)
    }
    requestAnimationFrame(step)
  }), frames)
}

async function registerUser(request: APIRequestContext) {
  const user = `look-${Date.now()}-${Math.random().toString(36).slice(2)}@example.com`
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email: user, password, full_name: 'Look Tester' },
  })
  expect(res.status()).toBe(201)
  return String((await res.json()).access_token)
}

/**
 * Stubbed complete-looks API (in-memory list) + stubbed wardrobe browse,
 * then enter the world and open the Wardrobe drawer. Routes must be
 * registered before navigation so the panel's first load sees them.
 */
async function openWardrobeStubbed(
  page: Page,
  token: string,
  options: { onSave?: (body: any) => void } = {},
) {
  const looks: any[] = []
  await page.route('**/api/integrate/looks', route => route.fulfill({
    status: 200, contentType: 'application/json', body: JSON.stringify({ success: true, looks }),
  }))
  await page.route('**/api/integrate/looks/*', async route => {
    const lookId = decodeURIComponent(route.request().url().split('/').pop() ?? '')
    const index = looks.findIndex(look => look.look_id === lookId)
    if (index >= 0) looks.splice(index, 1)
    await route.fulfill({
      status: 200, contentType: 'application/json', body: JSON.stringify({ success: true, look_id: lookId }),
    })
  })
  await page.route('**/api/integrate/save-look', async route => {
    const body = route.request().postDataJSON()
    options.onSave?.(body)
    looks.push({
      look_id: `look-${looks.length + 1}`,
      name: String(body?.name ?? 'Look'),
      garment_type: String(body?.garment_type ?? 'outfit'),
      items: Array.isArray(body?.items) ? body.items : [],
      rating: body?.rating ?? null,
      created_at: new Date().toISOString(),
      version: 1,
    })
    await route.fulfill({
      status: 200, contentType: 'application/json', body: JSON.stringify({ success: true }),
    })
  })
  // WardrobePanel loads via GET /api/wardrobe (fashionApi.loadWardrobe);
  // sub-paths (wear/edit/delete) pass through to the real gateway.
  await page.route('**/api/wardrobe', route => {
    if (new URL(route.request().url()).pathname === '/api/wardrobe') {
      return route.fulfill({
        status: 200, contentType: 'application/json', body: JSON.stringify({ items: [STUB_GARMENT] }),
      })
    }
    return route.continue()
  })
  await openSignedIn(page, token)
  await enterWorld(page)
  await page.getByRole('button', { name: 'Wardrobe' }).click()
  const panel = page.getByRole('complementary', { name: 'Wardrobe' })
  await expect(panel).toBeVisible()
  return { panel, looks }
}

test.describe.configure({ mode: 'serial', timeout: 120_000 })

let page: Page
let token = ''
let wyaAvailable = false
const pageErrors: string[] = []

test.beforeAll(async ({ browser, request }) => {
  // One ORVYNE account; the gateway links WYA with the same credentials.
  const reg = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password, full_name: 'Wardrobe Tester' } })
  expect(reg.status()).toBe(201)
  const body = await reg.json()
  token = body.access_token
  wyaAvailable = body.services.wya === 'linked'
  if (!wyaAvailable) return

  // The user's garments live in WYA (same login).
  const wya = await (await request.post(`${WYA}/api/auth/login`, { data: { email, password } })).json()
  for (const g of GARMENTS) {
    const r = await request.post(`${WYA}/api/wardrobe`, { headers: { Authorization: `Bearer ${wya.access_token}` }, form: g })
    expect(r.ok()).toBe(true)
  }

  page = await browser.newPage()
  page.on('pageerror', e => pageErrors.push(e.message))
  await page.addInitScript((t: string) => localStorage.setItem('orvyne_token', t), token)
})
test.afterAll(async () => {
  await page?.close()
})

test('home from a floor plan, then every WYA garment is in the wardrobe', async () => {
  test.skip(!wyaAvailable, 'WYA service is not running')
  await page.goto('/')
  await enterWorldWithPlan(page, PLAN)
  await page.getByRole('button', { name: 'Wardrobe' }).click()
  const panel = page.getByRole('complementary', { name: 'Wardrobe' })
  await expect(panel).toBeVisible({ timeout: 30000 })
  for (const g of GARMENTS) await expect(panel.getByText(g.name).first()).toBeVisible()
  await page.screenshot({ path: 'test-results/wardrobe-orbit.png' })
})

test('walk up to the wardrobe and look at it', async () => {
  test.skip(!wyaAvailable, 'WYA service is not running')
  await page.locator('canvas').first().hover()
  await advanceFrames(page)
  await page.screenshot({ path: 'test-results/wardrobe-walk.png' })
})

test('picking a garment shows it worn with its fabric from WYA', async () => {
  test.skip(!wyaAvailable, 'WYA service is not running')
  const panel = page.getByRole('complementary', { name: 'Wardrobe' })
  await panel.getByRole('button', { name: 'Wear Blue Jeans' }).click()
  await expect(panel.getByText('Blue Jeans').first()).toBeVisible()
  await expect(panel).toContainText('denim')
})

test('wardrobe survives a reload and follows the room the user assigns', async () => {
  test.skip(!wyaAvailable, 'WYA service is not running')
  await page.reload()
  await enterWorld(page)
  await page.getByRole('button', { name: 'Wardrobe' }).click()
  await expect(page.getByRole('complementary', { name: 'Wardrobe' })).toContainText('White Tee', { timeout: 30000 })

  await page.getByRole('button', { name: 'Home Build' }).click()
  await page.getByLabel(/Function for/).first().selectOption('wardrobe')
  await page.getByRole('button', { name: 'Save home' }).click()
  await expect.poll(async () => {
    const r = await page.request.get(`${GATEWAY}/api/integrate/room-assignments`, { headers: { Authorization: `Bearer ${token}` } })
    return Object.values((await r.json()).assignments)
  }, { timeout: 20000 }).toContain('wardrobe')
  await page.screenshot({ path: 'test-results/wardrobe-living.png' })
})

test('no uncaught page errors', async () => {
  test.skip(!wyaAvailable, 'WYA service is not running')
  expect(pageErrors).toEqual([])
})

test.describe('complete look save and restore', () => {
  test('saves, lists, and restores a garment-only look', async ({ browser, request }) => {
    const token = await registerUser(request)
    const context = await browser.newContext()
    const page = await context.newPage()
    const { panel } = await openWardrobeStubbed(page, token)

    const saved = panel.getByLabel('Saved looks')
    await expect(saved).toContainText('No saved looks yet')
    await panel.getByRole('button', { name: 'Wear White Tee' }).click()
    await saved.getByLabel('Look name').fill('Garment only')
    await saved.getByRole('button', { name: 'Save current look' }).click()

    const look = saved.getByRole('group', { name: 'Saved look Garment only' })
    await expect(look).toBeVisible()
    await expect(look).toContainText('Garment: White Tee')
    await look.getByRole('button', { name: 'Wear the Garment only look' }).click()
    await expect.poll(async () => {
      const res = await request.get(`${GATEWAY}/api/identity/outfit`, { headers: { Authorization: `Bearer ${token}` } })
      const body = await res.json()
      return (body.items ?? []).some((item: any) => item.item_id === 'wya-tee')
    }, { timeout: 15000 }).toBe(true)
    await context.close()
  })

  test('deletes a saved look and keeps the list in sync', async ({ browser, request }) => {
    const token = await registerUser(request)
    const context = await browser.newContext()
    const page = await context.newPage()
    const { panel } = await openWardrobeStubbed(page, token)

    const saved = panel.getByLabel('Saved looks')
    await panel.getByRole('button', { name: 'Wear White Tee' }).click()
    await saved.getByLabel('Look name').fill('Disposable look')
    await saved.getByRole('button', { name: 'Save current look' }).click()
    const look = saved.getByRole('group', { name: 'Saved look Disposable look' })
    await expect(look).toBeVisible()
    await look.getByRole('button', { name: 'Delete look Disposable look' }).click()
    await expect(look).toHaveCount(0)
    await expect(saved).toContainText('No saved looks yet')
    await context.close()
  })

  test('save controls stay disabled until a garment is worn', async ({ browser, request }) => {
    const token = await registerUser(request)
    const context = await browser.newContext()
    const page = await context.newPage()
    const { panel } = await openWardrobeStubbed(page, token)

    const saved = panel.getByLabel('Saved looks')
    await expect(saved.getByLabel('Look name')).toBeDisabled()
    await expect(saved.getByRole('button', { name: 'Save current look' })).toBeDisabled()
    await expect(saved).toContainText('Select a garment to save a look.')
    await context.close()
  })

  test('lists the saved look again after a page reload', async ({ browser, request }) => {
    const token = await registerUser(request)
    const context = await browser.newContext()
    const page = await context.newPage()
    const { panel, looks } = await openWardrobeStubbed(page, token)

    await panel.getByRole('button', { name: 'Wear White Tee' }).click()
    const saved = panel.getByLabel('Saved looks')
    await saved.getByLabel('Look name').fill('Reload look')
    await saved.getByRole('button', { name: 'Save current look' }).click()
    await expect(saved.getByRole('group', { name: 'Saved look Reload look' })).toBeVisible()

    await page.reload()
    await enterWorld(page)
    await page.getByRole('button', { name: 'Wardrobe' }).click()
    await expect(page.getByRole('complementary', { name: 'Wardrobe' })).toContainText('White Tee', { timeout: 15000 })
    await expect(page.getByLabel('Saved looks')).toContainText('Reload look')
    expect(looks).toHaveLength(1)
    // Current save contract: worn pieces persist as avatar_outfit items
    // (the pre-redesign composer wrote wya_garment/fabric_scan kinds).
    expect(looks[0].items.map((item: any) => item.kind)).toEqual(['avatar_outfit'])
    await context.close()
  })

  test('saves optional components and never stores a raw GLB', async ({ browser, request }) => {
    const token = await registerUser(request)
    // Seed a worn look with a jewellery piece via the identity outfit API:
    // the current save flow persists the worn look as-is.
    const seeded = await request.put(`${GATEWAY}/api/identity/outfit`, {
      headers: { Authorization: `Bearer ${token}` },
      data: {
        items: [
          { slot: 'top', source: 'wya', item_id: 'tee', name: 'White Tee', category: 'Tops', color: '#ffffff', fabric: 'cotton', metadata: {} },
          { slot: 'ring', source: 'velaris', item_id: 'velaris:ring:gold:diamond:round', name: 'diamond ring', category: 'ring', color: '#e8eef2', metadata: { metal: 'gold', gemstone: 'diamond' } },
        ],
      },
    })
    expect(seeded.ok()).toBe(true)
    const context = await browser.newContext()
    const page = await context.newPage()
    let savedBody: any = null
    const { panel } = await openWardrobeStubbed(page, token, { onSave: body => { savedBody = body } })

    const saved = panel.getByLabel('Saved looks')
    await saved.getByLabel('Look name').fill('Full look')
    await saved.getByRole('button', { name: 'Save current look' }).click()

    const look = saved.getByRole('group', { name: 'Saved look Full look' })
    await expect(look).toBeVisible()
    await expect(look).toContainText('Garment: White Tee')
    expect(savedBody?.items?.map((item: any) => item.slot)).toEqual(expect.arrayContaining(['top', 'ring']))
    expect(JSON.stringify(savedBody)).not.toContain('data:model/')
    await context.close()
  })

  test('reports failed mesh generation honestly', async ({ browser, request }) => {
    const token = await registerUser(request)
    const context = await browser.newContext()
    const page = await context.newPage()
    await openWardrobeStubbed(page, token)

    await page.route('**/api/velaris/mesh', route => route.fulfill({
      status: 503, contentType: 'application/json', body: JSON.stringify({ detail: 'VELARIS unavailable' }),
    }))
    await page.getByRole('button', { name: 'Jewellery' }).click()
    const panel = page.getByRole('complementary', { name: 'Jewellery boutique' })
    await expect(panel).toBeVisible()
    await panel.getByRole('button', { name: 'Generate 3D piece' }).click()
    await expect(panel.getByRole('alert')).toContainText('VELARIS unavailable')
    await context.close()
  })
})
