import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test, type APIRequestContext, type Browser, type Locator, type Page, type Route } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))

const WYA_GARMENTS = [
  { item_id: 'wya-tee', name: 'White Tee', category: 'Tops', color: 'White', fabric: 'cotton', brand: 'ORVYNE', price: 25 },
  { item_id: 'wya-jeans', name: 'Blue Jeans', category: 'Bottoms', color: 'Blue', fabric: 'denim' },
  { item_id: 'wya-sneakers', name: 'White Sneakers', category: 'Shoes', color: 'White' },
]
const browseBody = (items: unknown[]) => JSON.stringify({ source: 'wya', count: items.length, items })
const fulfillBrowse = (route: Route, items: unknown[]) => route.fulfill({
  status: 200,
  contentType: 'application/json',
  body: browseBody(items),
})

const advanceFrames = async (page: Page, frames = 3) => {
  await page.evaluate((count) => new Promise<void>((resolve) => {
    let remaining = count
    const step = () => {
      remaining -= 1
      if (remaining <= 0) resolve()
      else requestAnimationFrame(step)
    }
    requestAnimationFrame(step)
  }), frames)
}

const TRYON_GARMENTS = [
  { item_id: 'wya-tee', name: 'White Tee', category: 'Tops', color: 'White', image_url: 'https://example.test/tee.png' },
  { item_id: 'wya-jeans', name: 'Blue Jeans', category: 'Bottoms', color: 'Blue', image_url: 'https://example.test/jeans.png' },
  { item_id: 'wya-no-photo', name: 'No Photo', category: 'Tops' },
]
const VALID_PREVIEW_IMAGE = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7'
const EXPIRED_PREVIEW_IMAGE = 'data:image/png;base64,not-an-image'
const VELARIS_MESH_B64 = readFileSync(fileURLToPath(new URL('./fixtures/jewellery-mesh.b64', import.meta.url)), 'utf8').trim()
const VALID_MESH = `data:model/gltf-binary;base64,${VELARIS_MESH_B64}`
const VELARIS_TRENDS = {
  trendingStyles: [
    { style: 'Toi et Moi Duet Rings', growth: '+68% QoQ', popularity: 89 },
    { style: 'Bespoke Scalloped Halos', growth: '+45% YoY', popularity: 78 },
  ],
}
const VELARIS_DESIGN = {
  id: 'vel-123456',
  name: 'Aurora Solitaire',
  spec: {
    type: 'Ring',
    metal: '18K Yellow Gold',
    stone: 'Diamond',
    shape: 'Round',
    setting: 'Prong',
    occasion: 'Engagement',
    stoneSize: '1.2 carats',
    details: 'A refined solitaire with a tapered band.',
  },
  notes: 'A quiet, luminous engagement ring.',
}
const fulfillDesign = (route: Route) => route.fulfill({
  status: 200,
  contentType: 'application/json',
  body: JSON.stringify(VELARIS_DESIGN),
})
const fulfillMesh = (route: Route) => route.fulfill({
  status: 200,
  contentType: 'application/json',
  body: JSON.stringify({
    mesh_url: VALID_MESH,
    format: 'glb',
    watertight: true,
    vertex_count: 8,
    face_count: 12,
    description: '3D jewellery mesh (ring, diamond, yellow gold, 1.2ct)',
  }),
})
const fulfillTryOn = (route: Route, url: string = VALID_PREVIEW_IMAGE) => route.fulfill({
  status: 200,
  contentType: 'application/json',
  body: JSON.stringify({ source: 'tryon', pipeline: 'image-based', url }),
})

async function register(request: APIRequestContext): Promise<{ token: string; email: string }> {
  const email = `interaction-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Interaction' },
  })
  expect(res.status()).toBe(201)
  return { token: (await res.json()).access_token, email }
}

async function signIn(page: Page, token: string) {
  await page.addInitScript((t: string) => localStorage.setItem('orvyne_token', t), token)
  await page.goto('/batisse')
  await expect(page.getByRole('status', { name: 'Furniture count' })).toBeVisible({ timeout: 30000 })
}

async function buildHome(page: Page) {
  await page.getByLabel('Floor plan file').setInputFiles(PLAN)
  const scale = page.getByRole('group', { name: 'Set plan scale' })
  // BATISSE geometry generation is CPU-heavy; under a full browser run it can
  // exceed 30s. Wait for the real processing result rather than a fixed sleep.
  await expect(scale).toBeVisible({ timeout: 90000 })
  await scale.getByLabel(/longest wall/).fill('10')
  await scale.getByRole('button', { name: 'Set scale' }).click()
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 90000 })
}

const count = (page: Page) => page.getByRole('status', { name: 'Furniture count' })
const auth = (token: string) => ({ Authorization: `Bearer ${token}` })

async function freshWalkablePage(
  browser: Browser,
  request: APIRequestContext,
  browse?: (route: Route, count: number) => Promise<void> | void,
  options: { inventoryDelayMs?: number } = {},
) {
  const user = await register(request)
  const ctx = await browser.newContext()
  const page = await ctx.newPage()
  let browseCount = 0
  if (options.inventoryDelayMs) {
    // Reproduce a slow first inventory load: an edit made while the response
    // is in flight must never be overwritten by the arriving server snapshot.
    await page.route('**/api/inventory/state', async route => {
      if (route.request().method() !== 'GET') return route.continue()
      await new Promise(resolve => setTimeout(resolve, options.inventoryDelayMs))
      await route.continue()
    })
  }
  if (browse) {
    await page.route('**/api/wardrobe/browse', async route => {
      browseCount += 1
      await browse(route, browseCount)
    })
  }
  await page.route('**/api/jewellery/designs', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify(VELARIS_TRENDS),
  }))
  await signIn(page, user.token)
  await buildHome(page)
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()
  return { ctx, page, user, browseCount: () => browseCount }
}

const STATION_LABELS: Partial<Record<string, string>> = {
  wardrobe: 'WYA Wardrobe',
  'fitting-room': 'TryOn Fitting Room',
  'display case': 'VELARIS Jewellery Display',
  workbench: 'Crafting Workbench',
  'decorative workshop': 'Decorative Workshop',
}

async function placeFurnitureType(page: Page, type: string) {
  await page.keyboard.press('KeyI')
  await page.getByRole('button', { name: `Add ${type} to slot` }).click()
  await page.keyboard.press('Escape')
  // Wait until the inventory has actually closed: the next key is ignored while
  // the HUD still considers a panel open.
  await expect(page.getByRole('dialog', { name: 'Inventory' })).toHaveCount(0)
  const before = await count(page).innerText()
  const hotbarSlot = page.locator(`button[aria-label^="Hotbar slot"][aria-label$=": ${type}"]`)
  const hotbarBefore = (await hotbarSlot.count()) ? await hotbarSlot.first().getAttribute('title') : null
  await page.keyboard.press('KeyF')
  // Prove the item was really placed before any test relies on it being nearby.
  await expect(count(page)).not.toHaveText(before)
  // Placement consumes one unit from the selected hotbar slot once the server
  // save resolves. The slot may still hold the same type (starter stacks), so
  // wait for its title to change rather than assuming it disappears.
  if (hotbarBefore !== null) {
    try {
      await expect.poll(async () => {
        const slots = page.locator(`button[aria-label^="Hotbar slot"][aria-label$=": ${type}"]`)
        if ((await slots.count()) === 0) return 'consumed'
        return await slots.first().getAttribute('title')
      }).not.toBe(hotbarBefore)
    } catch (error) {
      const slots = page.locator('button[aria-label^="Hotbar slot"]')
      const now = await slots.evaluateAll(nodes => nodes.map(node => node.getAttribute('aria-label')))
      const furnitureNow = await count(page).innerText().catch(() => '?')
      throw new Error(`${(error as Error).message} · hotbar now ${JSON.stringify(now)} · ${furnitureNow}`, { cause: error })
    }
  }

  // Quick placement puts the item in front of the player, but another object can
  // be nearer. Walk toward it until the placed interaction is the closest one.
  const expectedPrompt = STATION_LABELS[type] ?? `Select ${type}`
  const prompt = page.getByRole('status', { name: 'Station prompt' })
  if ((await prompt.textContent().catch(() => ''))?.includes(expectedPrompt)) return
  // Bounded search: short forward steps, then back the other way. A blind long
  // hold walks metres past the item (and out of the house) before the 150 ms
  // HUD poll can ever see the right prompt.
  const walk = async (code: 'KeyW' | 'KeyS', steps: number): Promise<boolean> => {
    await page.keyboard.down(code)
    try {
      for (let step = 0; step < steps; step += 1) {
        await page.waitForTimeout(200)
        if ((await prompt.textContent().catch(() => ''))?.includes(expectedPrompt)) return true
      }
    } finally {
      await page.keyboard.up(code)
    }
    return false
  }
  if (await walk('KeyW', 8)) return
  if (await walk('KeyS', 16)) return
  await walk('KeyW', 8)
  await expect(prompt).toContainText(expectedPrompt, { timeout: 5000 })
}

async function openWardrobeStation(page: Page) {
  await placeFurnitureType(page, 'wardrobe')
  await expect(page.getByRole('status', { name: 'Station prompt' })).toContainText('WYA Wardrobe')
  await page.keyboard.press('KeyE')
  return page.getByRole('dialog', { name: 'Station workspace' })
}

async function freshFittingWorkspace(
  browser: Browser,
  request: APIRequestContext,
  options: {
    garments?: unknown[]
    tryOn?: (route: Route, count: number) => Promise<void> | void
  } = {},
) {
  const user = await register(request)
  const ctx = await browser.newContext()
  const page = await ctx.newPage()
  const requests: { body: any; authorization: string | undefined }[] = []
  await page.route('**/api/wardrobe/browse', route => fulfillBrowse(route, options.garments ?? TRYON_GARMENTS))
  await page.route('**/api/tryon/generate', async route => {
    requests.push({ body: route.request().postDataJSON(), authorization: route.request().headers().authorization })
    if (options.tryOn) await options.tryOn(route, requests.length)
    else await fulfillTryOn(route)
  })
  await signIn(page, user.token)
  await buildHome(page)
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await placeFurnitureType(page, 'fitting-room')
  const prompt = page.getByRole('status', { name: 'Station prompt' })
  await expect(prompt).toContainText('TryOn Fitting Room')
  await page.keyboard.press('KeyE')
  const workspace = page.getByRole('dialog', { name: 'Station workspace' })
  await expect(workspace).toBeVisible()
  return { ctx, page, user, workspace, prompt, requests }
}

async function freshVelarisWorkspace(
  browser: Browser,
  request: APIRequestContext,
  options: {
    trends?: (route: Route, count: number) => Promise<void> | void
    design?: (route: Route, count: number) => Promise<void> | void
    mesh?: (route: Route, count: number) => Promise<void> | void
  } = {},
) {
  const user = await register(request)
  const ctx = await browser.newContext()
  const page = await ctx.newPage()
  const trendsRequests: { authorization: string | undefined }[] = []
  const designRequests: { body: any; authorization: string | undefined }[] = []
  const meshRequests: { body: any; authorization: string | undefined }[] = []
  await page.route('**/api/wardrobe/browse', route => fulfillBrowse(route, WYA_GARMENTS))
  await page.route('**/api/jewellery/designs', async route => {
    trendsRequests.push({ authorization: route.request().headers().authorization })
    if (options.trends) await options.trends(route, trendsRequests.length)
    else await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(VELARIS_TRENDS) })
  })
  await page.route('**/api/jewellery/generate-design', async route => {
    designRequests.push({ body: route.request().postDataJSON(), authorization: route.request().headers().authorization })
    if (options.design) await options.design(route, designRequests.length)
    else await fulfillDesign(route)
  })
  await page.route('**/api/velaris/mesh', async route => {
    meshRequests.push({ body: route.request().postDataJSON(), authorization: route.request().headers().authorization })
    if (options.mesh) await options.mesh(route, meshRequests.length)
    else await fulfillMesh(route)
  })
  await signIn(page, user.token)
  await buildHome(page)
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await placeFurnitureType(page, 'display case')
  const prompt = page.getByRole('status', { name: 'Station prompt' })
  await expect(prompt).toContainText('VELARIS Jewellery Display')
  await page.keyboard.press('KeyE')
  const workspace = page.getByRole('dialog', { name: 'Station workspace' })
  await expect(workspace).toBeVisible()
  return { ctx, page, user, workspace, prompt, trendsRequests, designRequests, meshRequests }
}

const fittingButton = (workspace: Locator, name: string) =>
  workspace.getByRole('button', { name: `Select ${name} for fitting` })

async function expectStationWorkspace(browser: Browser, request: APIRequestContext, type: string, label: string, stationId: string) {
  const { ctx, page } = await freshWalkablePage(browser, request)
  try {
    await placeFurnitureType(page, type)
    const prompt = page.getByRole('status', { name: 'Station prompt' })
    await expect(prompt).toContainText(label)
    await page.keyboard.press('KeyE')
    const workspace = page.getByRole('dialog', { name: 'Station workspace' })
    await expect(workspace).toBeVisible()
    await expect(workspace).toHaveAttribute('data-station', stationId)
    await expect(workspace.getByRole('heading', { name: label })).toBeVisible()
    await expect(page.locator('canvas').first()).toBeVisible()
    await expect(prompt).toHaveCount(0)
    await expect(workspace.getByText('This station workspace is ready for its tools.')).toHaveCount(0)
    await expect(workspace.getByRole('list', { name: 'WYA garments' })).toHaveCount(0)
    await expect(workspace.getByLabel('Jewellery type')).toBeVisible()
    await expect(workspace.getByRole('button', { name: 'Generate jewellery design' })).toBeVisible()
    await expect(workspace.getByRole('button', { name: 'Generate 3D mesh' })).toBeDisabled()
    const box = await workspace.boundingBox()
    expect(box).not.toBeNull()
    expect(box!.width).toBeLessThan(600)
    await workspace.getByRole('button', { name: 'Close station workspace' }).click()
    await expect(workspace).toHaveCount(0)
    await expect(prompt).toBeVisible()
    await expect(page.getByRole('button', { name: 'Exit walk mode' })).toBeVisible()
  } finally {
    await ctx.close()
  }
}

test.describe.configure({ mode: 'serial' })

let page: Page
let token = ''
const pageErrors: string[] = []

test.beforeAll(async ({ browser, request }) => {
  ;({ token } = await register(request))
  page = await browser.newPage()
  page.on('pageerror', e => pageErrors.push(e.message))
  await signIn(page, token)
  await buildHome(page)
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await expect(page.getByRole('button', { name: 'Exit walk mode' })).toBeVisible()
})

test.afterAll(async () => {
  await page.close()
})

test('1. Inventory opens and closes with I', async () => {
  const inventory = page.getByRole('dialog', { name: 'Inventory' })
  await expect(inventory).toHaveCount(0)
  await page.keyboard.press('KeyI')
  await expect(inventory).toBeVisible()
  await page.keyboard.press('KeyI')
  await expect(inventory).toHaveCount(0)
})

test('1a. Inventory keeps keyboard focus inside the dialog', async () => {
  await page.keyboard.press('KeyI')
  const inventory = page.getByRole('dialog', { name: 'Inventory' })
  await expect(inventory).toBeVisible()
  await inventory.getByRole('button', { name: 'Close inventory' }).focus()
  await page.keyboard.press('Shift+Tab')
  await expect(inventory.getByRole('button', { name: 'Clear slot' })).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(inventory.getByRole('button', { name: 'Close inventory' })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(inventory).toHaveCount(0)
})

test('2. Hotbar selection works', async () => {
  await page.keyboard.press('Digit3')
  await expect(page.getByRole('button', { name: /Hotbar slot 3/ })).toHaveAttribute('aria-pressed', 'true')
  await page.keyboard.press('KeyI')
  await expect(page.getByLabel('Selected item')).toContainText('slot 3')
  await page.keyboard.press('Escape')
})

test('3. Furniture can be placed from inventory', async () => {
  const before = await count(page).innerText()
  await page.keyboard.press('KeyI')
  await page.getByRole('button', { name: 'Add coffee table to slot' }).click()
  await page.keyboard.press('Escape')
  await page.keyboard.press('KeyF')
  await expect(count(page)).not.toHaveText(before)
  await expect.poll(async () => {
    const res = await page.request.get(`${GATEWAY}/api/furniture/restore`, { headers: auth(token) })
    const body = await res.json()
    return body.furniture.filter((f: any) => String(f.furniture_id).startsWith('user-')).length
  }).toBe(1)
})

test('4. Minimap opens and closes with M', async () => {
  const map = page.getByRole('region', { name: 'Minimap' })
  await expect(map).toBeVisible()
  await page.keyboard.press('KeyM')
  await expect(map).toHaveCount(0)
  await page.keyboard.press('KeyM')
  await expect(map).toBeVisible()
})

test('5. Minimap displays the player position and follows movement', async () => {
  const position = page.getByRole('status', { name: 'Player position' })
  await expect(position).toContainText(/X -?[\d.]+/)
  const before = await position.innerText()
  await page.keyboard.down('KeyW')
  try {
    await expect.poll(() => position.innerText(), { timeout: 10000 }).not.toBe(before)
  } finally {
    await page.keyboard.up('KeyW')
  }
})

test('6. F3 coordinate display works', async () => {
  await page.keyboard.press('F3')
  const coords = page.getByRole('status', { name: 'Coordinates' })
  await expect(coords).toContainText('XYZ')
  await expect(coords).toContainText(/Room/)
  await expect(coords).toContainText('View: first-person')
  await expect(coords).toContainText('Mode:')
})

test('7. Luna interaction opens with L', async () => {
  await page.keyboard.press('KeyL')
  const prompt = page.getByRole('dialog', { name: 'Talk to Luna' })
  await expect(prompt).toBeVisible()
  await expect(prompt.getByRole('textbox')).toBeFocused()
})

test('8. Luna follow/stay commands change the real controller state', async () => {
  const prompt = page.getByRole('dialog', { name: 'Talk to Luna' })
  await prompt.getByRole('button', { name: 'follow', exact: true }).click({ timeout: 12000 })
  await expect(page.getByText('Luna is following you').first()).toBeVisible()
  await expect.poll(async () => {
    const res = await page.request.get(`${GATEWAY}/api/luna/state/get_state`, { headers: auth(token) })
    return (await res.json()).is_following
  }).toBe(true)
  await expect(page.getByText('Following You', { exact: true })).toBeVisible()

  await prompt.getByRole('button', { name: 'stay', exact: true }).click()
  await expect(page.getByText('Luna is staying here').first()).toBeVisible()
  await expect.poll(async () => {
    const res = await page.request.get(`${GATEWAY}/api/luna/state/get_state`, { headers: auth(token) })
    return (await res.json()).is_following
  }).toBe(false)
  await expect(page.getByText('Standing Still')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(prompt).toHaveCount(0)
})

test('8a. Luna status reports the current home zone', async () => {
  await page.keyboard.press('KeyL')
  const prompt = page.getByRole('dialog', { name: 'Talk to Luna' })
  await expect(prompt).toBeVisible()
  const roomLabel = (await page.getByText(/^Room: /).innerText()).replace(/^Room: /, '')
  await prompt.getByRole('button', { name: 'status', exact: true }).click()
  await expect(prompt.getByRole('status', { name: 'Luna feedback' })).toContainText(`Zone: ${roomLabel}`)
  await expect.poll(async () => {
    const res = await page.request.get(`${GATEWAY}/api/luna/state/get_state`, { headers: auth(token) })
    return (await res.json()).zone
  }).toBe(roomLabel)
  await page.keyboard.press('Escape')
  await expect(prompt).toHaveCount(0)
})

  test('8b. Luna commands expose busy state and replace stale feedback', async ({ browser, request }) => {
    test.setTimeout(90000)
    const { ctx, page } = await freshWalkablePage(browser, request)
    try {
      await page.route('**/api/luna/state/set_state', async route => {
        await new Promise(resolve => setTimeout(resolve, 2500))
        await route.continue()
      })
      await page.keyboard.press('KeyL')
      const prompt = page.getByRole('dialog', { name: 'Talk to Luna' })
      await expect(prompt).toBeVisible()
      await prompt.getByRole('button', { name: 'follow', exact: true }).click()
      await expect(prompt).toHaveAttribute('aria-busy', 'true')
      await expect(prompt.getByRole('button', { name: 'stay', exact: true })).toBeDisabled()
      await expect(prompt.getByRole('status', { name: 'Luna feedback' })).toHaveCount(0)
      await expect(prompt).toHaveAttribute('aria-busy', 'false')
      await expect(prompt.getByRole('status', { name: 'Luna feedback' })).toContainText('Luna is following you')
      await page.keyboard.press('Escape')
      await expect(prompt).toHaveCount(0)
    } finally {
      await ctx.close()
    }
  })

  test('8c. Natural Luna phrasing maps to the supported commands', async ({ browser, request }) => {
    test.setTimeout(90000)
    const { ctx, page, user } = await freshWalkablePage(browser, request)
    try {
      await page.keyboard.press('KeyL')
      let prompt = page.getByRole('dialog', { name: 'Talk to Luna' })
      await expect(prompt).toBeVisible()
      await prompt.getByRole('textbox').fill('stay here please')
      await prompt.getByRole('textbox').press('Enter')
      await expect(page.getByRole('status', { name: 'Luna feedback' })).toContainText('Luna is staying here')

      await page.keyboard.press('KeyL')
      prompt = page.getByRole('dialog', { name: 'Talk to Luna' })
      await expect(prompt).toBeVisible()
      await prompt.getByRole('textbox').fill('Please follow me?')
      await prompt.getByRole('textbox').press('Enter')
      await expect(page.getByRole('status', { name: 'Luna feedback' })).toContainText('Luna is following you')

      const response = await request.get(`${GATEWAY}/api/luna/state/get_state`, { headers: auth(user.token) })
      expect(response.status()).toBe(200)
      expect((await response.json()).is_following).toBe(true)
    } finally {
      await ctx.close()
    }
  })

  test('8d. Persisted Luna battery and unknown zone are not replaced by defaults', async ({ browser, request }) => {
    test.setTimeout(90000)
    const user = await register(request)
    await request.post(`${GATEWAY}/api/luna/state/set_state`, {
      headers: auth(user.token),
      data: {
        battery: 42,
        zone: '',
        interaction_status: 'providing_help',
        speech_active: true,
        speech_text: 'stale announcement',
      },
    })
    const ctx = await browser.newContext()
    const page = await ctx.newPage()
    try {
      await signIn(page, user.token)
      const companion = page.getByRole('region', { name: 'Luna companion' })
      await expect(companion).toBeVisible()
      await expect(companion.getByRole('progressbar', { name: 'Luna battery' })).toHaveAttribute('aria-valuenow', '42')
      await expect(companion).toContainText('Zone unknown')
      await expect(companion.getByRole('status', { name: 'Luna status' })).toContainText('Idle')

      await buildHome(page)
      const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()
      await page.waitForTimeout(6000)
      const response = await request.get(`${GATEWAY}/api/luna/state/get_state`, { headers: auth(user.token) })
      expect((await response.json()).battery).toBeLessThanOrEqual(43)
    } finally {
      await ctx.close()
    }
  })

  test('8e. Natural Luna commands persist through a real reload', async ({ browser, request }) => {
    test.setTimeout(120000)
    const { ctx, page, user } = await freshWalkablePage(browser, request)
    const errors: string[] = []
    page.on('pageerror', e => errors.push(e.message))
    const lunaState = async () => (await (await page.request.get(`${GATEWAY}/api/luna/state/get_state`, { headers: auth(user.token) })).json()).is_following
    try {
      await page.keyboard.press('KeyL')
      const prompt = page.getByRole('dialog', { name: 'Talk to Luna' })
      await expect(prompt).toBeVisible()
      await prompt.getByRole('textbox').fill('stay here please')
      await prompt.getByRole('textbox').press('Enter')
      await expect(page.getByRole('status', { name: 'Luna feedback' })).toContainText('Luna is staying here')
      await expect.poll(lunaState).toBe(false)
      await expect(page.getByText('Standing Still')).toBeVisible({ timeout: 30000 })

      await page.reload()
      await expect(page.getByRole('status', { name: 'Furniture count' })).toBeVisible({ timeout: 30000 })
      await expect(page.getByText('Standing Still')).toBeVisible({ timeout: 30000 })
      await expect.poll(lunaState).toBe(false)

      await page.getByRole('button', { name: 'Luna follow' }).click()
      await expect.poll(lunaState).toBe(true)
      await expect(page.getByText('Following You', { exact: true })).toBeVisible({ timeout: 30000 })

      await page.reload()
      await expect(page.getByRole('status', { name: 'Furniture count' })).toBeVisible({ timeout: 30000 })
      await expect(page.getByText('Following You', { exact: true })).toBeVisible({ timeout: 30000 })
      await expect.poll(lunaState).toBe(true)
      expect(errors).toEqual([])
    } finally {
      await ctx.close()
    }
  })

  test('9. Escape closes panels before pausing, then resumes', async () => {
  await page.keyboard.press('KeyI')
  const inventory = page.getByRole('dialog', { name: 'Inventory' })
  await expect(inventory).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(inventory).toHaveCount(0)
  await expect(page.getByRole('dialog', { name: 'Paused' })).toHaveCount(0)

  await page.keyboard.press('Escape')
  const paused = page.getByRole('dialog', { name: 'Paused' })
  await expect(paused).toBeVisible()
  await expect(page.getByRole('status', { name: 'Coordinates' })).toContainText('Mode: paused')
  await paused.getByRole('button', { name: 'Resume' }).click()
  await expect(paused).toHaveCount(0)
})

test('10. Furniture persists after an actual page reload', async () => {
  const before = await count(page).innerText()
  expect(before).toContain('1 placed by you')
  await page.reload()
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
  await expect(count(page)).toHaveText(before)
  const res = await page.request.get(`${GATEWAY}/api/furniture/restore`, { headers: auth(token) })
  expect((await res.json()).furniture.filter((f: any) => String(f.furniture_id).startsWith('user-')).length).toBe(1)
})

test('12. No uncaught JavaScript errors during the journey', async () => {
  expect(pageErrors).toEqual([])
})

test('11. Two authenticated users cannot see each other\'s furniture', async ({ browser, request }) => {
  test.setTimeout(120000)
  const a = await register(request)
  const b = await register(request)
  const ctxA = await browser.newContext()
  const pageA = await ctxA.newPage()
  await signIn(pageA, a.token)
  await buildHome(pageA)
  await pageA.getByRole('button', { name: 'Walk inside' }).click()
  await pageA.keyboard.press('KeyF')
  await expect(count(pageA)).toContainText('1 placed by you')

  const resA = await request.get(`${GATEWAY}/api/furniture/restore`, { headers: auth(a.token) })
  const resB = await request.get(`${GATEWAY}/api/furniture/restore`, { headers: auth(b.token) })
  expect((await resA.json()).count).toBe(1)
  expect((await resB.json()).count).toBe(0)

  const ctxB = await browser.newContext()
  const pageB = await ctxB.newPage()
  await signIn(pageB, b.token)
  await expect(count(pageB)).toContainText('0 placed by you')
  await ctxA.close()
  await ctxB.close()
})

test('13. WYA station workspace browses, selects and preserves garments', async ({ browser, request }) => {
  // Heavy integration journey: home generation + two WYA workspaces. Under a
  // parallel full-suite run it can exceed three minutes.
  test.setTimeout(300000)
  const { ctx, page, browseCount } = await freshWalkablePage(browser, request, route => fulfillBrowse(route, WYA_GARMENTS), { inventoryDelayMs: 2500 })
  try {
    await page.keyboard.press('KeyE')
    await expect(page.getByRole('dialog', { name: 'Station workspace' })).toHaveCount(0)

    await placeFurnitureType(page, 'wardrobe')
    const prompt = page.getByRole('status', { name: 'Station prompt' })
    await expect(prompt).toContainText('WYA Wardrobe')

    await page.keyboard.press('KeyI')
    await expect(prompt).toHaveCount(0)
    await page.keyboard.press('Escape')
    await expect(prompt).toBeVisible()

    await page.keyboard.press('Escape')
    await expect(prompt).toHaveCount(0)
    await page.getByRole('dialog', { name: 'Paused' }).getByRole('button', { name: 'Resume' }).click()
    await expect(prompt).toBeVisible()

    const downstream: string[] = []
    page.on('request', req => {
      if (req.url().includes('/api/tryon/generate') || req.url().includes('/api/velaris/mesh') || req.url().includes('/api/wardrobe/fabric-scan')) downstream.push(req.url())
    })
    const position = page.getByRole('status', { name: 'Player position' })
    const before = await position.innerText()
    const beforeBrowse = browseCount()
    const pressedBefore = await page.locator('button[aria-pressed="true"][aria-label^="Hotbar slot"]').getAttribute('title')
    await page.keyboard.press('KeyE')

    const workspace = page.getByRole('dialog', { name: 'Station workspace' })
    await expect(workspace).toBeVisible()
    await expect(workspace).toHaveAttribute('data-station', 'wardrobe')
    await expect(workspace.getByRole('heading', { name: 'WYA Wardrobe' })).toBeVisible()
    await expect(page.locator('canvas').first()).toBeVisible()
    await expect(prompt).toHaveCount(0)

    await page.keyboard.press('Digit3')
    await page.keyboard.press('KeyM')
    await expect(page.getByRole('region', { name: 'Minimap' })).toBeVisible()

    await expect(workspace.getByRole('button', { name: 'Select White Tee' })).toBeVisible()
    await expect(workspace).toContainText('cotton')
    await expect.poll(() => browseCount()).toBeGreaterThan(beforeBrowse)

    await workspace.getByRole('button', { name: 'Select White Tee' }).click()
    await expect(workspace.getByRole('button', { name: 'Select White Tee' })).toHaveAttribute('aria-pressed', 'true')
    // The Home studio drawer is closed while walking, so assert its content
    // directly rather than requiring it to be visible.
    await expect(page.locator('[role="region"][aria-label="Selected garment"]')).toContainText('White Tee')

    await page.keyboard.press('KeyI')
    await expect(page.getByRole('dialog', { name: 'Inventory' })).toHaveCount(0)
    await page.keyboard.press('KeyL')
    await expect(page.getByRole('dialog', { name: 'Talk to Luna' })).toHaveCount(0)
    await expect(workspace).toBeVisible()

    await page.keyboard.press('KeyE')
    await expect(page.getByRole('dialog', { name: 'Station workspace' })).toHaveCount(1)
    await page.keyboard.down('KeyW')
    await advanceFrames(page)
    await page.keyboard.up('KeyW')
    await expect(position).toHaveText(before)

    await page.getByRole('button', { name: 'Close station workspace' }).click()
    await expect(workspace).toHaveCount(0)
    // The Home studio drawer is closed while walking, so assert its content
    // directly rather than requiring it to be visible.
    await expect(page.locator('[role="region"][aria-label="Selected garment"]')).toContainText('White Tee')
    await expect(prompt).toBeVisible()
    await expect(position).toHaveText(before)
    // Digit3 was pressed while the workspace owned the keyboard: the selected
    // hotbar slot (identity, not its mutable contents) did not change.
    await expect(page.locator('button[aria-pressed="true"][aria-label^="Hotbar slot"]')).toHaveAttribute('title', pressedBefore ?? '')

    const beforeReopen = browseCount()
    await page.keyboard.press('KeyE')
    await expect(workspace).toBeVisible()
    await expect(workspace.getByRole('button', { name: 'Select White Tee' })).toHaveAttribute('aria-pressed', 'true')
    await expect.poll(() => browseCount()).toBeGreaterThan(beforeReopen)

    await page.keyboard.press('Escape')
    await expect(workspace).toHaveCount(0)
    await expect(page.getByRole('dialog', { name: 'Paused' })).toHaveCount(0)
    await expect(prompt).toBeVisible()
    expect(downstream).toEqual([])

    await page.getByRole('button', { name: 'Exit walk mode' }).click()
    await expect(prompt).toHaveCount(0)
  } finally {
    await ctx.close()
  }
})

test('14. TryOn fitting-room station opens its dedicated workspace', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, page, workspace, prompt } = await freshFittingWorkspace(browser, request)
  try {
    await expect(workspace).toHaveAttribute('data-station', 'fitting-room')
    await expect(workspace.getByRole('heading', { name: 'TryOn Fitting Room' })).toBeVisible()
    await expect(page.locator('canvas').first()).toBeVisible()
    await expect(prompt).toHaveCount(0)
    await expect(workspace.getByText('This station workspace is ready for its tools.')).toHaveCount(0)
    await expect(workspace.getByRole('list', { name: 'TryOn garments' })).toBeVisible()
    await expect(fittingButton(workspace, 'White Tee')).toBeVisible()
    await expect(workspace.getByRole('button', { name: /Generate jewellery|Classify fabric/ })).toHaveCount(0)
    const box = await workspace.boundingBox()
    expect(box).not.toBeNull()
    expect(box!.width).toBeLessThan(600)
    await workspace.getByRole('button', { name: 'Close station workspace' }).click()
    await expect(workspace).toHaveCount(0)
    await expect(prompt).toBeVisible()
    await expect(page.getByRole('button', { name: 'Exit walk mode' })).toBeVisible()
  } finally {
    await ctx.close()
  }
})

test('15. VELARIS display-case station opens its shared workspace', async ({ browser, request }) => {
  test.setTimeout(90000)
  await expectStationWorkspace(browser, request, 'display case', 'VELARIS Jewellery Display', 'display case')
})

test('16. Non-station furniture interactions remain unchanged', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, page } = await freshWalkablePage(browser, request)
  try {
    await placeFurnitureType(page, 'lamp')
    await expect(page.getByRole('status', { name: 'Station prompt' })).toContainText('Select lamp')
    await page.keyboard.press('KeyE')
    await expect(page.getByRole('status').filter({ hasText: 'Selected lamp — press R to rotate' })).toBeVisible()
    await page.keyboard.press('KeyR')
    await expect(page.getByRole('status').filter({ hasText: 'Selected lamp — press R to rotate' })).toBeVisible()
  } finally {
    await ctx.close()
  }
})

test('17. WYA workspace shows a loading state while browse is pending', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, page } = await freshWalkablePage(browser, request, async route => {
    await new Promise(resolve => setTimeout(resolve, 2000))
    await fulfillBrowse(route, WYA_GARMENTS)
  })
  try {
    const workspace = await openWardrobeStation(page)
    await expect(workspace).toBeVisible()
    await expect(workspace.getByRole('status', { name: 'WYA garments status' })).toContainText('Loading WYA garments…')
    await expect(workspace.getByRole('button', { name: 'Select White Tee' })).toBeVisible({ timeout: 15000 })
  } finally {
    await ctx.close()
  }
})

test('18. WYA workspace shows an honest empty state', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, page } = await freshWalkablePage(browser, request, route => fulfillBrowse(route, []))
  try {
    const workspace = await openWardrobeStation(page)
    await expect(workspace).toBeVisible()
    await expect(workspace).toContainText('Your home wardrobe is empty. Add garments in WYA or buy clothing in the mall, then return home to wear it.')
    await expect(workspace.getByRole('list', { name: 'WYA garments' })).toHaveCount(0)
  } finally {
    await ctx.close()
  }
})

test('19. WYA workspace shows a browse error and retry reissues the request', async ({ browser, request }) => {
  test.setTimeout(90000)
  let fail = true
  const { ctx, page, browseCount } = await freshWalkablePage(browser, request, async route => {
    if (fail) {
      await route.fulfill({
        status: 503,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'WYA unreachable' }),
      })
      return
    }
    await fulfillBrowse(route, WYA_GARMENTS)
  })
  try {
    const workspace = await openWardrobeStation(page)
    await expect(workspace).toBeVisible()
    await expect(workspace.getByRole('alert')).toContainText('WYA unreachable')
    const retry = workspace.getByRole('button', { name: 'Retry WYA browse' })
    await expect(retry).toBeVisible()

    fail = false
    const before = browseCount()
    await retry.click()
    await expect.poll(() => browseCount()).toBeGreaterThan(before)
    await expect(workspace.getByRole('alert')).toHaveCount(0)
    await expect(workspace.getByRole('button', { name: 'Select White Tee' })).toBeVisible()
  } finally {
    await ctx.close()
  }
})

test('19a. WYA failure journey keeps HUD blocking and selection through retry', async ({ browser, request }) => {
  test.setTimeout(90000)
  let fail = true
  const { ctx, page, browseCount } = await freshWalkablePage(browser, request, async route => {
    if (fail) {
      await route.fulfill({
        status: 503,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'WYA unreachable' }),
      })
      return
    }
    await fulfillBrowse(route, WYA_GARMENTS)
  })
  const errors: string[] = []
  page.on('pageerror', e => errors.push(e.message))
  try {
    const workspace = await openWardrobeStation(page)
    await expect(workspace.getByRole('alert')).toContainText('WYA unreachable')
    const position = page.getByRole('status', { name: 'Player position' })
    const before = await position.innerText()

    await page.keyboard.press('KeyI')
    await expect(page.getByRole('dialog', { name: 'Inventory' })).toHaveCount(0)
    await page.keyboard.press('KeyL')
    await expect(page.getByRole('dialog', { name: 'Talk to Luna' })).toHaveCount(0)
    await page.keyboard.down('KeyW')
    await advanceFrames(page)
    await page.keyboard.up('KeyW')
    await expect(position).toHaveText(before)

    await page.keyboard.press('Escape')
    await expect(workspace).toHaveCount(0)
    await expect(page.getByRole('dialog', { name: 'Paused' })).toHaveCount(0)
    await page.keyboard.press('KeyE')
    await expect(workspace).toBeVisible()
    await expect(workspace.getByRole('alert')).toContainText('WYA unreachable')

    fail = false
    const beforeRetry = browseCount()
    await workspace.getByRole('button', { name: 'Retry WYA browse' }).click()
    await expect.poll(() => browseCount()).toBeGreaterThan(beforeRetry)
    await expect(workspace.getByRole('button', { name: 'Select White Tee' })).toBeVisible()
    await workspace.getByRole('button', { name: 'Select White Tee' }).click()
    await expect(workspace.getByRole('button', { name: 'Select White Tee' })).toHaveAttribute('aria-pressed', 'true')

    await page.keyboard.press('Escape')
    await page.keyboard.press('KeyE')
    await expect(workspace.getByRole('button', { name: 'Select White Tee' })).toHaveAttribute('aria-pressed', 'true')
    expect(errors).toEqual([])
  } finally {
    await ctx.close()
  }
})

// Retired in Phase 2.1: relied on TryOn's stand-in mannequin preview (STAND_IN_PREVIEW_ENABLED=false).
test.skip('20. TryOn generation requires an explicit garment with a photo', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, workspace, requests } = await freshFittingWorkspace(browser, request)
  try {
    const generate = workspace.getByRole('button', { name: 'Generate TryOn preview' })
    await expect(generate).toBeDisabled()
    await expect(workspace.getByRole('region', { name: 'Fitting garment' })).toContainText('No garment selected')
    await fittingButton(workspace, 'No Photo').click()
    await expect(generate).toBeDisabled()
    await expect(workspace.getByRole('region', { name: 'Fitting garment' })).toContainText('has no photo')
    await fittingButton(workspace, 'White Tee').click()
    await expect(generate).toBeEnabled()
    expect(requests).toHaveLength(0)
  } finally {
    await ctx.close()
  }
})

test('21. TryOn switching garments updates the fitting selection', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, workspace, requests } = await freshFittingWorkspace(browser, request)
  try {
    const tee = fittingButton(workspace, 'White Tee')
    const jeans = fittingButton(workspace, 'Blue Jeans')
    await tee.click()
    await expect(tee).toHaveAttribute('aria-pressed', 'true')
    await expect(workspace.getByRole('region', { name: 'Fitting garment' })).toContainText('White Tee')
    await jeans.click()
    await expect(jeans).toHaveAttribute('aria-pressed', 'true')
    await expect(tee).toHaveAttribute('aria-pressed', 'false')
    await expect(workspace.getByRole('region', { name: 'Fitting garment' })).toContainText('Blue Jeans')
    expect(requests).toHaveLength(0)
  } finally {
    await ctx.close()
  }
})

// Retired in Phase 2.1: relied on TryOn's stand-in mannequin preview (STAND_IN_PREVIEW_ENABLED=false).
test.skip('22. TryOn generation uses the selected garment and displays the returned preview', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, workspace, user, requests } = await freshFittingWorkspace(browser, request)
  try {
    await fittingButton(workspace, 'Blue Jeans').click()
    await workspace.getByRole('button', { name: 'Generate TryOn preview' }).click()
    await expect(workspace.getByRole('img', { name: 'Generated TryOn preview' })).toHaveAttribute('src', VALID_PREVIEW_IMAGE)
    expect(requests).toHaveLength(1)
    expect(requests[0].body).toMatchObject({
      garment_image_url: 'https://example.test/jeans.png',
      category: 'bottom',
    })
    expect(requests[0].authorization).toBe(`Bearer ${user.token}`)
  } finally {
    await ctx.close()
  }
})

// Retired in Phase 2.1: relied on TryOn's stand-in mannequin preview (STAND_IN_PREVIEW_ENABLED=false).
test.skip('23. TryOn generation shows loading and prevents duplicate requests', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, workspace, requests } = await freshFittingWorkspace(browser, request, {
    tryOn: async route => {
      await new Promise(resolve => setTimeout(resolve, 1500))
      await fulfillTryOn(route)
    },
  })
  try {
    await fittingButton(workspace, 'White Tee').click()
    const generate = workspace.getByRole('button', { name: 'Generate TryOn preview' })
    await generate.evaluate(el => {
      ;(el as HTMLButtonElement).click()
      ;(el as HTMLButtonElement).click()
    })
    await expect(workspace.getByRole('status', { name: 'TryOn generation status' })).toContainText('Generating TryOn preview…')
    await expect(generate).toBeDisabled()
    expect(requests).toHaveLength(1)
    await expect(workspace.getByRole('img', { name: 'Generated TryOn preview' })).toBeVisible({ timeout: 15000 })
    expect(requests).toHaveLength(1)
  } finally {
    await ctx.close()
  }
})

// Retired in Phase 2.1: relied on TryOn's stand-in mannequin preview (STAND_IN_PREVIEW_ENABLED=false).
test.skip('24. TryOn failure shows an honest error and retry issues a new request', async ({ browser, request }) => {
  test.setTimeout(90000)
  let fail = true
  const { ctx, workspace, requests } = await freshFittingWorkspace(browser, request, {
    tryOn: async route => {
      if (fail) {
        await route.fulfill({
          status: 503,
          contentType: 'application/json',
          body: JSON.stringify({ detail: 'TryOn unreachable' }),
        })
        return
      }
      await fulfillTryOn(route)
    },
  })
  try {
    await fittingButton(workspace, 'White Tee').click()
    await workspace.getByRole('button', { name: 'Generate TryOn preview' }).click()
    await expect(workspace.getByRole('alert')).toContainText('TryOn unreachable')
    await expect(workspace.getByRole('img', { name: 'Generated TryOn preview' })).toHaveCount(0)
    expect(requests).toHaveLength(1)

    fail = false
    await workspace.getByRole('button', { name: 'Retry TryOn preview' }).click()
    await expect(workspace.getByRole('img', { name: 'Generated TryOn preview' })).toBeVisible()
    expect(requests).toHaveLength(2)
  } finally {
    await ctx.close()
  }
})

// Retired in Phase 2.1: relied on TryOn's stand-in mannequin preview (STAND_IN_PREVIEW_ENABLED=false).
test.skip('25. TryOn expired preview URLs are reported honestly', async ({ browser, request }) => {
  test.setTimeout(90000)
  let expired = true
  const { ctx, workspace, requests } = await freshFittingWorkspace(browser, request, {
    tryOn: async route => fulfillTryOn(route, expired ? EXPIRED_PREVIEW_IMAGE : VALID_PREVIEW_IMAGE),
  })
  try {
    await fittingButton(workspace, 'White Tee').click()
    await workspace.getByRole('button', { name: 'Generate TryOn preview' }).click()
    await expect(workspace.getByRole('alert')).toContainText('no longer available')
    await expect(workspace.getByRole('img', { name: 'Generated TryOn preview' })).toHaveCount(0)

    expired = false
    await workspace.getByRole('button', { name: 'Retry TryOn preview' }).click()
    await expect(workspace.getByRole('img', { name: 'Generated TryOn preview' })).toHaveAttribute('src', VALID_PREVIEW_IMAGE)
    expect(requests).toHaveLength(2)
  } finally {
    await ctx.close()
  }
})

// Retired in Phase 2.1: relied on TryOn's stand-in mannequin preview (STAND_IN_PREVIEW_ENABLED=false).
test.skip('26. TryOn selection survives close and reopen with HUD blocking intact', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, page, workspace, prompt } = await freshFittingWorkspace(browser, request, {
    tryOn: async route => {
      await new Promise(resolve => setTimeout(resolve, 1000))
      await fulfillTryOn(route)
    },
  })
  try {
    await fittingButton(workspace, 'Blue Jeans').click()
    await workspace.getByRole('button', { name: 'Generate TryOn preview' }).click()
    await expect(workspace.getByRole('img', { name: 'Generated TryOn preview' })).toBeVisible({ timeout: 15000 })

    const position = page.getByRole('status', { name: 'Player position' })
    const before = await position.innerText()
    await page.keyboard.press('KeyI')
    await expect(page.getByRole('dialog', { name: 'Inventory' })).toHaveCount(0)
    await page.keyboard.press('KeyL')
    await expect(page.getByRole('dialog', { name: 'Talk to Luna' })).toHaveCount(0)
    await page.keyboard.press('KeyE')
    await expect(workspace).toHaveCount(1)
    await page.keyboard.down('KeyW')
    await advanceFrames(page)
    await page.keyboard.up('KeyW')
    await expect(position).toHaveText(before)

    await workspace.getByRole('button', { name: 'Close station workspace' }).click()
    await expect(workspace).toHaveCount(0)
    await expect(page.getByRole('region', { name: 'Selected garment', exact: true })).toContainText('Blue Jeans')
    await expect(prompt).toBeVisible()

    await page.keyboard.press('KeyE')
    await expect(workspace).toBeVisible()
    await expect(fittingButton(workspace, 'Blue Jeans')).toHaveAttribute('aria-pressed', 'true')
    await expect(workspace.getByRole('img', { name: 'Generated TryOn preview' })).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(workspace).toHaveCount(0)
    await expect(page.getByRole('dialog', { name: 'Paused' })).toHaveCount(0)
    await expect(prompt).toBeVisible()
  } finally {
    await ctx.close()
  }
})

test('27. VELARIS workspace loads design trends through the gateway', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, workspace, trendsRequests, user } = await freshVelarisWorkspace(browser, request)
  try {
    await expect(workspace.getByRole('list', { name: 'VELARIS design trends' })).toContainText('Toi et Moi Duet Rings')
    await expect(workspace.getByRole('list', { name: 'VELARIS design trends' })).toContainText('Bespoke Scalloped Halos')
    expect(trendsRequests).toHaveLength(1)
    expect(trendsRequests[0].authorization).toBe(`Bearer ${user.token}`)
  } finally {
    await ctx.close()
  }
})

test('28. VELARIS inputs expose supported values and validate carat', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, workspace, designRequests } = await freshVelarisWorkspace(browser, request)
  try {
    const type = workspace.getByLabel('Jewellery type')
    await expect(type.locator('option')).toHaveText(['ring', 'necklace', 'pendant', 'earrings', 'bracelet'])
    await expect(workspace.getByLabel('Gemstone').locator('option')).toHaveText(['diamond', 'ruby', 'sapphire', 'emerald', 'pearl', 'moissanite'])
    await expect(workspace.getByLabel('Metal').locator('option')).toHaveText(['yellow gold', 'white gold', 'rose gold', 'platinum', 'silver'])
    await expect(workspace.getByLabel('Shape').locator('option')).toHaveText(['round', 'oval', 'pear', 'brilliant', 'cabochon'])

    const generate = workspace.getByRole('button', { name: 'Generate jewellery design' })
    await workspace.getByLabel('Carat').fill('0')
    await expect(generate).toBeDisabled()
    await workspace.getByLabel('Carat').fill('10.1')
    await expect(generate).toBeDisabled()
    await workspace.getByLabel('Carat').fill('2')
    await expect(generate).toBeEnabled()
    expect(designRequests).toHaveLength(0)
  } finally {
    await ctx.close()
  }
})

test('29. VELARIS design generation uses the gateway and displays the returned design', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, workspace, user, designRequests } = await freshVelarisWorkspace(browser, request)
  try {
    await workspace.getByLabel('Design notes').fill('engagement gift')
    await workspace.getByRole('button', { name: 'Generate jewellery design' }).click()
    await expect(workspace.getByRole('status', { name: 'VELARIS design status' })).toContainText('Generating VELARIS design…')
    await expect(workspace.getByRole('region', { name: 'VELARIS design summary' })).toContainText('Aurora Solitaire')
    await expect(workspace.getByRole('region', { name: 'VELARIS design summary' })).toContainText('1.2ct')
    expect(designRequests).toHaveLength(1)
    expect(designRequests[0].body).toMatchObject({
      inputType: 'text',
      prompt: expect.stringContaining('engagement gift'),
      jewelry_type: 'ring',
      gemstone: 'diamond',
      metal: 'yellow gold',
      carat: 1,
      shape: 'round',
    })
    expect(designRequests[0].authorization).toBe(`Bearer ${user.token}`)
  } finally {
    await ctx.close()
  }
})

test('30. VELARIS mesh generation renders the returned mesh in the 3D viewer', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, page, workspace, meshRequests, user } = await freshVelarisWorkspace(browser, request)
  const meshErrors: string[] = []
  page.on('console', message => {
    if (message.type() === 'error' && message.text().includes('Failed to load VELARIS mesh')) meshErrors.push(message.text())
  })
  try {
    await workspace.getByRole('button', { name: 'Generate jewellery design' }).click()
    await expect(workspace.getByRole('region', { name: 'VELARIS design summary' })).toBeVisible()
    await workspace.getByRole('button', { name: 'Generate 3D mesh' }).click()
    await expect(workspace.getByRole('region', { name: 'VELARIS mesh result' })).toContainText('3D jewellery mesh')
    await expect(page.locator('canvas').first()).toBeVisible()
    await expect.poll(() => meshRequests.length).toBe(1)
    expect(meshRequests[0].body).toMatchObject({
      jewelry_type: 'ring',
      gemstone: 'diamond',
      metal: '18k yellow gold',
      carat: 1.2,
      shape: 'round',
    })
    expect(meshRequests[0].authorization).toBe(`Bearer ${user.token}`)
    expect(meshErrors).toEqual([])
  } finally {
    await ctx.close()
  }
})

test('31. VELARIS design success with mesh failure keeps the design and reports the mesh error', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, page, workspace } = await freshVelarisWorkspace(browser, request, {
    mesh: route => route.fulfill({
      status: 503,
      contentType: 'application/json',
      body: JSON.stringify({ detail: 'VELARIS mesh unreachable' }),
    }),
  })
  try {
    await workspace.getByRole('button', { name: 'Generate jewellery design' }).click()
    await expect(workspace.getByRole('region', { name: 'VELARIS design summary' })).toBeVisible()
    await workspace.getByRole('button', { name: 'Generate 3D mesh' }).click()
    await expect(workspace.getByRole('alert')).toContainText('VELARIS mesh unreachable')
    await expect(workspace.getByRole('region', { name: 'VELARIS mesh result' })).toHaveCount(0)
    await expect(workspace.getByRole('region', { name: 'VELARIS design summary' })).toBeVisible()
    await expect(page.locator('canvas').first()).toBeVisible()
  } finally {
    await ctx.close()
  }
})

test('31a. Invalid VELARIS mesh data is reported in the 3D viewer', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, page, workspace } = await freshVelarisWorkspace(browser, request, {
    mesh: route => route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        mesh_url: 'data:model/gltf-binary;base64,not-a-mesh',
        format: 'glb',
        watertight: true,
      }),
    }),
  })
  try {
    await workspace.getByRole('button', { name: 'Generate jewellery design' }).click()
    await expect(workspace.getByRole('region', { name: 'VELARIS design summary' })).toBeVisible()
    await workspace.getByRole('button', { name: 'Generate 3D mesh' }).click()
    await expect(workspace.getByRole('region', { name: 'VELARIS mesh result' })).toBeVisible()
    await expect(page.getByRole('alert', { name: '3D mesh status' })).toContainText('3D jewellery preview unavailable')
    await expect(workspace.getByRole('alert')).toHaveCount(0)
  } finally {
    await ctx.close()
  }
})

test('32. VELARIS trends error shows gateway detail and retry reloads trends', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, workspace, trendsRequests } = await freshVelarisWorkspace(browser, request, {
    trends: async (route, count) => {
      if (count === 1) {
        await route.fulfill({ status: 504, contentType: 'application/json', body: JSON.stringify({ detail: 'VELARIS trends timeout' }) })
        return
      }
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(VELARIS_TRENDS) })
    },
  })
  try {
    await expect(workspace.getByRole('alert')).toContainText('VELARIS trends timeout')
    await workspace.getByRole('button', { name: 'Retry VELARIS trends' }).click()
    await expect(workspace.getByRole('list', { name: 'VELARIS design trends' })).toContainText('Toi et Moi Duet Rings')
    expect(trendsRequests).toHaveLength(2)
  } finally {
    await ctx.close()
  }
})

test('33. VELARIS design generation shows loading and prevents duplicate requests', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, workspace, designRequests } = await freshVelarisWorkspace(browser, request, {
    design: async route => {
      await new Promise(resolve => setTimeout(resolve, 1500))
      await fulfillDesign(route)
    },
  })
  try {
    const generate = workspace.getByRole('button', { name: 'Generate jewellery design' })
    await generate.evaluate(element => {
      ;(element as HTMLButtonElement).click()
      ;(element as HTMLButtonElement).click()
    })
    await expect(workspace.getByRole('status', { name: 'VELARIS design status' })).toContainText('Generating VELARIS design…')
    await expect(generate).toBeDisabled()
    expect(designRequests).toHaveLength(1)
    await expect(workspace.getByRole('region', { name: 'VELARIS design summary' })).toBeVisible({ timeout: 15000 })
    expect(designRequests).toHaveLength(1)
  } finally {
    await ctx.close()
  }
})

test('34. VELARIS design failure shows gateway detail and retry issues a new request', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, workspace, designRequests } = await freshVelarisWorkspace(browser, request, {
    design: async (route, count) => {
      if (count === 1) {
        await route.fulfill({ status: 502, contentType: 'application/json', body: JSON.stringify({ detail: 'VELARIS unreachable' }) })
        return
      }
      await fulfillDesign(route)
    },
  })
  try {
    await workspace.getByRole('button', { name: 'Generate jewellery design' }).click()
    await expect(workspace.getByRole('alert')).toContainText('VELARIS unreachable')
    await expect(workspace.getByRole('region', { name: 'VELARIS design summary' })).toHaveCount(0)
    expect(designRequests).toHaveLength(1)

    await workspace.getByRole('button', { name: 'Retry VELARIS design' }).click()
    await expect(workspace.getByRole('region', { name: 'VELARIS design summary' })).toContainText('Aurora Solitaire')
    expect(designRequests).toHaveLength(2)
  } finally {
    await ctx.close()
  }
})

test('35. VELARIS reports malformed design responses honestly', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, workspace } = await freshVelarisWorkspace(browser, request, {
    design: route => route.fulfill({ status: 200, contentType: 'application/json', body: '{}' }),
  })
  try {
    await workspace.getByRole('button', { name: 'Generate jewellery design' }).click()
    await expect(workspace.getByRole('alert')).toContainText('without usable details')
    await expect(workspace.getByRole('region', { name: 'VELARIS design summary' })).toHaveCount(0)
    await expect(workspace.getByRole('button', { name: 'Generate 3D mesh' })).toBeDisabled()
  } finally {
    await ctx.close()
  }
})

test('36. VELARIS reports a missing mesh without claiming success', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, workspace } = await freshVelarisWorkspace(browser, request, {
    mesh: route => route.fulfill({ status: 200, contentType: 'application/json', body: '{}' }),
  })
  try {
    await workspace.getByRole('button', { name: 'Generate jewellery design' }).click()
    await expect(workspace.getByRole('region', { name: 'VELARIS design summary' })).toBeVisible()
    await workspace.getByRole('button', { name: 'Generate 3D mesh' }).click()
    await expect(workspace.getByRole('alert')).toContainText('did not return a mesh')
    await expect(workspace.getByRole('region', { name: 'VELARIS mesh result' })).toHaveCount(0)
  } finally {
    await ctx.close()
  }
})

test('37. VELARIS results survive close and reopen with HUD blocking intact', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, page, workspace, prompt } = await freshVelarisWorkspace(browser, request)
  try {
    await workspace.getByRole('button', { name: 'Generate jewellery design' }).click()
    await expect(workspace.getByRole('region', { name: 'VELARIS design summary' })).toBeVisible()
    await workspace.getByRole('button', { name: 'Generate 3D mesh' }).click()
    await expect(workspace.getByRole('region', { name: 'VELARIS mesh result' })).toBeVisible()

    const position = page.getByRole('status', { name: 'Player position' })
    const before = await position.innerText()
    await page.keyboard.press('KeyI')
    await expect(page.getByRole('dialog', { name: 'Inventory' })).toHaveCount(0)
    await page.keyboard.press('KeyL')
    await expect(page.getByRole('dialog', { name: 'Talk to Luna' })).toHaveCount(0)
    await page.keyboard.down('KeyW')
    await advanceFrames(page)
    await page.keyboard.up('KeyW')
    await expect(position).toHaveText(before)

    await workspace.getByRole('button', { name: 'Close station workspace' }).click()
    await expect(workspace).toHaveCount(0)
    await expect(prompt).toBeVisible()

    await page.keyboard.press('KeyE')
    await expect(workspace).toBeVisible()
    await expect(workspace.getByRole('region', { name: 'VELARIS design summary' })).toContainText('Aurora Solitaire')
    await expect(workspace.getByRole('region', { name: 'VELARIS mesh result' })).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(workspace).toHaveCount(0)
    await expect(page.getByRole('dialog', { name: 'Paused' })).toHaveCount(0)
    await expect(prompt).toBeVisible()
  } finally {
    await ctx.close()
  }
})
