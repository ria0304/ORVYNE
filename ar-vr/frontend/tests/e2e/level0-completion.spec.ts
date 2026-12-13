import { test, expect } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = 'tests/e2e/fixtures/plan.png'

const VENUES = [
  'luxury-residences',
  'luxury-shopping-avenue',
  'jewellery-district',
  'furniture-market',
  'technology-centre',
]

test('level 0 completion: headed renderer string + screenshots', async ({ browser, request }) => {
  test.setTimeout(300000)
  const email = `l0-${Date.now()}@orvyne.local`
  const registration = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'L0Baseline123!', full_name: 'L0 Baseline' },
  })
  expect(registration.status()).toBe(201)
  const token = (await registration.json()).access_token as string

  const context = await browser.newContext()
  const page = await context.newPage()
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)

  // --- renderer string from the live WebGL context ---
  const renderer = await page.evaluate(() => {
    const canvas = document.querySelector('canvas')
    if (!canvas) return null
    const gl = canvas.getContext('webgl2') ?? canvas.getContext('webgl')
    if (!gl) return null
    return {
      renderer: gl.getParameter(gl.RENDERER),
      vendor: gl.getParameter(gl.VENDOR),
      version: gl.getParameter(gl.VERSION),
      shadingLanguageVersion: gl.getParameter(gl.SHADING_LANGUAGE_VERSION),
    }
  })
  console.log(`LEVEL0_RENDERER ${JSON.stringify(renderer)}`)

  // --- home / street: /batisse, upload plan, walk inside ---
  await page.goto('/batisse')
  await page.getByLabel('Floor plan file').setInputFiles(PLAN)
  const scale = page.getByRole('group', { name: 'Set plan scale' })
  await expect(scale).toBeVisible({ timeout: 30000 })
  await scale.getByLabel(/longest wall/).fill('10')
  await scale.getByRole('button', { name: 'Set scale' }).click()
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if ((await welcome.isVisible().catch(() => false))) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await expect(page.getByRole('button', { name: 'Exit walk mode' })).toBeVisible()
  await page.waitForTimeout(2000)
  await page.screenshot({ path: '/home/user/Downloads/ORVYNE-main/report/level0-home.png', fullPage: true })

  // --- avatar studio ---
  await page.goto('/avatar')
  await page.waitForTimeout(2000)
  await page.screenshot({ path: '/home/user/Downloads/ORVYNE-main/report/level0-avatar.png', fullPage: true })

  // --- 5 venues from studio explore ---
  await page.goto('/studio')
  await expect(page.getByRole('heading', { name: 'ORVYNE Studio' })).toBeVisible()
  await page.getByRole('button', { name: 'Explore' }).click()
  const entered = new Set<string>()
  while (entered.size < 5) {
    const buttons = page.getByRole('button', { name: 'Enter 3D venue' })
    let clicked = false
    for (let i = 0; i < (await buttons.count()); i += 1) {
      await buttons.nth(i).click()
      const venue = page.getByRole('dialog', { name: /venue$/ })
      await expect(venue).toBeVisible({ timeout: 30000 })
      await expect(page.getByTestId('venue-canvas')).toBeVisible()
      const vid = await venue.getAttribute('data-venue-id')
      if (!vid || entered.has(vid)) {
        await page.getByRole('button', { name: 'Leave venue' }).click()
        await expect(venue).toBeHidden()
        continue
      }
      entered.add(vid)
      await page.waitForTimeout(1500)
      await page.screenshot({ path: `/home/user/Downloads/ORVYNE-main/report/level0-venue-${vid}.png`, fullPage: true })
      await page.getByRole('button', { name: 'Leave venue' }).click()
      await expect(venue).toBeHidden()
      clicked = true
      break
    }
    if (!clicked) break
  }

  await context.close()
})
