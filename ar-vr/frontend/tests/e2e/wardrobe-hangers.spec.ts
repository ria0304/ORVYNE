import { fileURLToPath } from 'node:url'
import { test, expect, type APIRequestContext, type Page } from '@playwright/test'

/**
 * Every garment stored in the user's WYA wardrobe hangs in their 3D wardrobe.
 * Needs live WYA (9002), BATISSE (9001), the gateway (8001) and the frontend (5173).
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

const VALID_IMAGE = 'data:image/gif;base64,R0lGODlhAQABAAAAACw='
const EXPIRED_IMAGE = 'data:image/png;base64,not-an-image'
const MESH_URL = 'data:model/gltf-binary;base64,Z2xURgIAAACgAQAAYAEAAEpTT057ImFzc2V0Ijp7InZlcnNpb24iOiIyLjAifSwic2NlbmUiOjAsInNjZW5lcyI6W3sibm9kZXMiOlswXX1dLCJub2RlcyI6W3sibWVzaCI6MH1dLCJtZXNoZXMiOlt7InByaW1pdGl2ZXMiOlt7ImF0dHJpYnV0ZXMiOnsiUE9TSVRJT04iOjB9fV19XSwiYnVmZmVycyI6W3siYnl0ZUxlbmd0aCI6MzZ9XSwiYnVmZmVyVmlld3MiOlt7ImJ1ZmZlciI6MCwiYnl0ZU9mZnNldCI6MCwiYnl0ZUxlbmd0aCI6MzYsInRhcmdldCI6MzQ5NjJ9XSwiYWNjZXNzb3JzIjpbeyJidWZmZXJWaWV3IjowLCJjb21wb25lbnRUeXBlIjo1MTI2LCJjb3VudCI6MywidHlwZSI6IlZFQzMiLCJtaW4iOlswLDAsMF0sIm1heCI6WzEsMSwwXX1dfSAgJAAAAEJJTgAAAAAAAAAAAAAAAAAAAIA/AAAAAAAAAAAAAAAAAACAPwAAAAA='

async function registerUser(request: APIRequestContext) {
  const user = `look-${Date.now()}-${Math.random().toString(36).slice(2)}@example.com`
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email: user, password, full_name: 'Look Tester' },
  })
  expect(res.status()).toBe(201)
  return String((await res.json()).access_token)
}

async function openStubbedBatisse(
  page: Page,
  token: string,
  options: { tryOnUrl?: string; meshStatus?: number; onMesh?: (body: any) => void; onSave?: (body: any) => void } = {},
) {
  const looks: any[] = []
  await page.addInitScript((t: string) => localStorage.setItem('orvyne_token', t), token)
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
  // This suite exercises the wardrobe, not home provisioning or live downstream
  // pacing. Keep the home and WYA report deterministic so the assertions do not
  // depend on the state of another service.
  await page.route('**/api/batisse/geometry', route => route.fulfill({
    status: 404, contentType: 'application/json', body: JSON.stringify({ detail: 'no plan' }),
  }))
  await page.route('**/api/home/starter', route => route.fulfill({
    status: 404, contentType: 'application/json', body: JSON.stringify({ detail: 'starter disabled in test' }),
  }))
  await page.route('**/api/home/assignment', route => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({ lot_index: 0, lot_count: 12, address: '1 Orvyne Lane' }),
  }))
  await page.route('**/api/integrate/room-assignments', route => route.fulfill({
    status: 200, contentType: 'application/json', body: JSON.stringify({ assignments: {} }),
  }))
  await page.route('**/api/wardrobe/browse', route => route.fulfill({
    status: 200, contentType: 'application/json', body: JSON.stringify({ items: [STUB_GARMENT] }),
  }))
  await page.route('**/api/wardrobe/3d', route => route.fulfill({
    status: 200, contentType: 'application/json', body: JSON.stringify({ items: [] }),
  }))
  await page.route('**/api/wardrobe/fabric-scan', route => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({ classification: { fabric: 'cotton', pattern: 'solid' } }),
  }))
  await page.route('**/api/tryon/generate', route => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({ url: options.tryOnUrl ?? VALID_IMAGE }),
  }))
  const meshStatus = options.meshStatus ?? 200
  await page.route('**/api/velaris/mesh', async route => {
    options.onMesh?.(route.request().postDataJSON())
    await route.fulfill({
      status: meshStatus,
      contentType: 'application/json',
      body: meshStatus >= 400
        ? JSON.stringify({ detail: 'VELARIS unavailable' })
        : JSON.stringify({ mesh_url: MESH_URL, description: 'round diamond ring' }),
    })
  })
  await page.goto('/batisse')
  await expect(page.getByRole('region', { name: 'Wardrobe' })).toContainText('White Tee', { timeout: 15000 })
  return { looks }
}

test.describe.configure({ mode: 'serial', timeout: 60_000 })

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
  await page.goto('/batisse')
  await expect(page.getByText(/Starter home · \d+ Orvyne Lane/)).toBeVisible()
  await page.getByLabel('Floor plan file').setInputFiles(PLAN)
  const scale = page.getByRole('group', { name: 'Set plan scale' })
  await expect(scale).toBeVisible({ timeout: 30000 })
  await scale.getByLabel(/longest wall/).fill('10')
  await scale.getByRole('button', { name: 'Set scale' }).click()
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })

  const panel = page.getByRole('region', { name: 'Wardrobe' })
  await expect(panel).toContainText('Wardrobe: 6 items (4 hanging, 2 on the shelf)')
  for (const g of GARMENTS) await expect(panel.getByRole('button', { name: g.name })).toBeVisible()
  await page.screenshot({ path: 'test-results/wardrobe-orbit.png' })
})

test('walk up to the wardrobe and look at it', async () => {
  test.skip(!wyaAvailable, 'WYA service is not running')
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await page.locator('canvas').first().hover()
  await advanceFrames(page)
  await page.screenshot({ path: 'test-results/wardrobe-walk.png' })
})

test('picking a hanger shows the garment and its fabric from WYA', async () => {
  test.skip(!wyaAvailable, 'WYA service is not running')
  const panel = page.getByRole('region', { name: 'Wardrobe' })
  await panel.getByRole('button', { name: 'Blue Jeans' }).click()
  const card = page.getByRole('region', { name: 'Selected garment' })
  await expect(card).toContainText('Blue Jeans')
  await expect(card).toContainText('denim')
  await page.screenshot({ path: 'test-results/wardrobe-selected.png' })
  await card.getByRole('button', { name: 'Put back' }).click()
  await expect(card).toHaveCount(0)
})

test('wardrobe survives a reload and follows the room the user assigns', async () => {
  test.skip(!wyaAvailable, 'WYA service is not running')
  await page.goto('/batisse')
  await expect(page.getByRole('region', { name: 'Wardrobe' })).toContainText('6 items')
  // No upload needed again: the home is the user's saved BATISSE project.
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
  await page.getByRole('button', { name: /Living|Room 1/ }).first().click()
  await page.getByRole('button', { name: /Use the selected room as my wardrobe room/ }).click()
  await expect.poll(async () => {
    const r = await page.request.get(`${GATEWAY}/api/integrate/room-assignments`, { headers: { Authorization: `Bearer ${token}` } })
    return Object.values((await r.json()).assignments)
  }).toContain('wardrobe')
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
    await openStubbedBatisse(page, token)

    const saved = page.getByRole('region', { name: 'Saved looks' })
    await expect(saved).toContainText('No saved looks yet')
    await page.getByRole('region', { name: 'Wardrobe' }).getByRole('button', { name: 'White Tee' }).click()
    await saved.getByLabel('Look name').fill('Garment only')
    await saved.getByRole('button', { name: 'Save current look' }).click()

    const look = saved.getByRole('group', { name: 'Saved look Garment only' })
    await expect(look).toBeVisible()
    await expect(look).toContainText('Garment: White Tee')
    await page.getByRole('button', { name: 'Put back' }).click()
    await expect(page.getByRole('region', { name: 'Selected garment' })).toHaveCount(0)
    await look.getByRole('button', { name: 'Restore' }).click()
    await expect(page.getByRole('region', { name: 'Selected garment' })).toContainText('White Tee')
    await context.close()
  })

  test('deletes a saved look and keeps the list in sync', async ({ browser, request }) => {
    const token = await registerUser(request)
    const context = await browser.newContext()
    const page = await context.newPage()
    await openStubbedBatisse(page, token)

    const saved = page.getByRole('region', { name: 'Saved looks' })
    await page.getByRole('region', { name: 'Wardrobe' }).getByRole('button', { name: 'White Tee' }).click()
    await saved.getByLabel('Look name').fill('Disposable look')
    await saved.getByRole('button', { name: 'Save current look' }).click()
    const look = saved.getByRole('group', { name: 'Saved look Disposable look' })
    await expect(look).toBeVisible()
    await look.getByRole('button', { name: 'Delete look Disposable look' }).click()
    await expect(look).toHaveCount(0)
    await expect(saved).toContainText('No saved looks yet')
    await context.close()
  })

  test('save controls stay disabled until a garment is selected', async ({ browser, request }) => {
    const token = await registerUser(request)
    const context = await browser.newContext()
    const page = await context.newPage()
    await openStubbedBatisse(page, token)

    const saved = page.getByRole('region', { name: 'Saved looks' })
    await expect(saved.getByLabel('Look name')).toBeDisabled()
    await expect(saved.getByRole('button', { name: 'Save current look' })).toBeDisabled()
    await expect(saved).toContainText('Select a garment to save a look.')
    await context.close()
  })

  test('lists the saved look again after a page reload', async ({ browser, request }) => {
    const token = await registerUser(request)
    const context = await browser.newContext()
    const page = await context.newPage()
    const { looks } = await openStubbedBatisse(page, token)

    await page.getByRole('region', { name: 'Wardrobe' }).getByRole('button', { name: 'White Tee' }).click()
    const saved = page.getByRole('region', { name: 'Saved looks' })
    await saved.getByLabel('Look name').fill('Reload look')
    await saved.getByRole('button', { name: 'Save current look' }).click()
    await expect(saved.getByRole('group', { name: 'Saved look Reload look' })).toBeVisible()

    await page.reload()
    await expect(page.getByRole('region', { name: 'Wardrobe' })).toContainText('White Tee', { timeout: 15000 })
    await expect(page.getByRole('region', { name: 'Saved looks' })).toContainText('Reload look')
    expect(looks).toHaveLength(1)
    expect(looks[0].items.map((item: any) => item.kind)).toEqual(['wya_garment'])
    await context.close()
  })

  test('saves optional components and never stores a raw GLB', async ({ browser, request }) => {
    const token = await registerUser(request)
    const context = await browser.newContext()
    const page = await context.newPage()
    const meshBodies: any[] = []
    let savedBody: any = null
    await openStubbedBatisse(page, token, {
      onMesh: body => meshBodies.push(body),
      onSave: body => { savedBody = body },
    })

    const card = page.getByRole('region', { name: 'Wardrobe' })
    await card.getByRole('button', { name: 'White Tee' }).click()
    await card.getByRole('button', { name: 'Classify fabric (WYA)' }).click()
    await expect(page.getByLabel('Fabric classification')).toContainText('cotton')
    // The stand-in TryOn photo preview is retired (STAND_IN_PREVIEW_ENABLED=false);
    // garments are fitted on the saved 3D avatar instead.
    await expect(card.getByRole('button', { name: 'Try on (TryOn)' })).toHaveCount(0)
    await card.getByRole('button', { name: 'Generate jewellery (VELARIS)' }).click()

    const saved = page.getByRole('region', { name: 'Saved looks' })
    await saved.getByLabel('Look name').fill('Full look')
    await saved.getByRole('button', { name: 'Save current look' }).click()

    const look = saved.getByRole('group', { name: 'Saved look Full look' })
    await expect(look).toBeVisible()
    await expect(look).toContainText('Fabric: cotton')
    await expect(look).toContainText('Jewellery: ring · diamond')
    expect(meshBodies.at(-1)).toMatchObject({ jewelry_type: 'ring', gemstone: 'diamond' })
    expect(meshBodies.at(-1)).not.toHaveProperty('mesh_url')
    expect(savedBody?.items?.map((item: any) => item.kind)).toEqual([
      'wya_garment', 'fabric_scan', 'velaris_design',
    ])
    expect(JSON.stringify(savedBody)).not.toContain('data:model/')
    await context.close()
  })

  test('reports expired previews and failed mesh regeneration honestly', async ({ browser, request }) => {
    const token = await registerUser(request)
    const context = await browser.newContext()
    const page = await context.newPage()
    const { looks } = await openStubbedBatisse(page, token)

    const card = page.getByRole('region', { name: 'Wardrobe' })
    await card.getByRole('button', { name: 'White Tee' }).click()
    await card.getByRole('button', { name: 'Classify fabric (WYA)' }).click()
    await card.getByRole('button', { name: 'Try on (TryOn)' }).click()
    await card.getByRole('button', { name: 'Generate jewellery (VELARIS)' }).click()
    const saved = page.getByRole('region', { name: 'Saved looks' })
    await saved.getByLabel('Look name').fill('Stale look')
    await saved.getByRole('button', { name: 'Save current look' }).click()
    await expect(saved.getByRole('group', { name: 'Saved look Stale look' })).toBeVisible()

    await page.unroute('**/api/velaris/mesh')
    await page.route('**/api/velaris/mesh', route => route.fulfill({
      status: 503, contentType: 'application/json', body: JSON.stringify({ detail: 'VELARIS unavailable' }),
    }))
    for (const look of looks) {
      for (const item of look?.items ?? []) {
        if (item?.kind === 'tryon_preview') item.url = EXPIRED_IMAGE
      }
    }
    await saved.getByRole('button', { name: 'Refresh saved looks' }).click()
    await expect(saved).toContainText('Garment: White Tee')
    await saved.getByRole('group', { name: 'Saved look Stale look' }).getByRole('button', { name: 'Restore' }).click()

    await expect(page.getByRole('region', { name: 'Selected garment' })).toContainText('White Tee')
    await expect(page.getByLabel('Fabric classification')).toContainText('cotton')
    await expect(page.getByRole('img', { name: 'Try-on result' })).toHaveCount(0)
    await expect(page.getByRole('status').filter({ hasText: /saved TryOn preview is no longer available/ })).toBeVisible()
    await expect(page.getByRole('status').filter({ hasText: /jewellery mesh could not be regenerated/ })).toBeVisible()
    await context.close()
  })
})
