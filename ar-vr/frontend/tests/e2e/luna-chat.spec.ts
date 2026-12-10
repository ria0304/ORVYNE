import { fileURLToPath } from 'node:url'
import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))

async function createAccount(request: APIRequestContext): Promise<string> {
  const email = `luna-chat-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Luna Chat' },
  })
  expect(response.status()).toBe(201)
  return (await response.json()).access_token
}

async function openSignedIn(page: Page, token: string, path: string) {
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)
  await page.goto(path)
}

test('Luna page renders a labelled transcript and structured fixture data', async ({ page, request }) => {
  const token = await createAccount(request)
  let chatBody: { message: string; intent?: string } | null = null

  await page.route('**/api/luna/capabilities', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({
      mode: 'mock',
      provider: 'fixture',
      source: 'mock-fixture',
      intents: ['outfit-help', 'gap-analysis', 'conversation'],
      conversation_history: true,
      authenticated: true,
    }),
  }))
  await page.route('**/api/luna/history', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({
      messages: [
        { role: 'user', text: 'Earlier question' },
        { role: 'assistant', text: 'Earlier answer' },
      ],
      mode: 'mock',
      source: 'wya-conversation-memory',
      conversation_history: true,
    }),
  }))
  await page.route('**/api/luna/chat', async route => {
    chatBody = route.request().postDataJSON()
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        reply: 'Mock fixture: a wardrobe gap analysis was not generated from a live service.',
        outfits: [],
        gap_analysis: { missing: ['light jacket'] },
        mode: 'mock',
        source: 'mock-fixture',
        intent: 'gap-analysis',
        fixture_id: 'gap-analysis',
        warnings: ['Mock fixture response; no live provider was contacted.'],
      }),
    })
  })

  await openSignedIn(page, token, '/luna')
  await expect(page.getByText('Source: Mock fixture')).toBeVisible()
  await page.getByLabel('Message for Luna').fill('What is missing from my wardrobe?')
  await page.getByLabel('Luna intent').selectOption('gap-analysis')
  await page.getByRole('button', { name: 'Ask Luna' }).click()

  const log = page.getByRole('log', { name: 'Luna conversation' })
  await expect(log).toContainText('You')
  await expect(log).toContainText('Earlier question')
  await expect(log).toContainText('Earlier answer')
  await expect(log).toContainText('What is missing from my wardrobe?')
  await expect(log).toContainText('Luna · Mock fixture')
  await expect(log).toContainText('Mock fixture: a wardrobe gap analysis was not generated from a live service.')
  await expect(log).toContainText('light jacket')
  expect(chatBody?.intent).toBe('gap-analysis')
})

test('free-form in-world questions use the configured Luna chat provider', async ({ page, request }) => {
  const token = await createAccount(request)
  let chatBody: { message: string; intent?: string } | null = null

  await page.route('**/api/luna/chat', async route => {
    chatBody = route.request().postDataJSON()
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        reply: 'Mock fixture: no live stylist was contacted.',
        mode: 'mock',
        source: 'mock-fixture',
        intent: 'outfit-help',
        fixture_id: 'outfit-help',
        warnings: ['Mock fixture response; no live provider was contacted.'],
      }),
    })
  })

  await openSignedIn(page, token, '/batisse')
  await expect(page.getByRole('status', { name: 'Furniture count' })).toBeVisible({ timeout: 30000 })
  await page.getByLabel('Floor plan file').setInputFiles(PLAN)
  const scale = page.getByRole('group', { name: 'Set plan scale' })
  await expect(scale).toBeVisible({ timeout: 30000 })
  await scale.getByLabel(/longest wall/).fill('10')
  await scale.getByRole('button', { name: 'Set scale' }).click()
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()

  await page.keyboard.press('KeyL')
  const prompt = page.getByRole('dialog', { name: 'Talk to Luna' })
  await expect(prompt).toBeVisible()
  await prompt.getByRole('textbox').fill('What should I wear to dinner?')
  await prompt.getByRole('textbox').press('Enter')

  await expect(page.getByText('[Mock fixture] Mock fixture: no live stylist was contacted.')).toBeVisible({ timeout: 30000 })
  expect(chatBody?.message).toBe('What should I wear to dinner?')
  expect(chatBody?.intent).toBeUndefined()
})

const COMMANDS = ['follow', 'stay', 'closer', 'wardrobe', 'studio', 'come_home', 'go_shopping', 'find_match', 'help', 'status']

for (const cmd of COMMANDS) {
  test(`Luna command "${cmd}" executes successfully`, async ({ page, request }) => {
    const token = await createAccount(request)
    let chatBody: { message: string; intent?: string } | null = null

    await page.route(`**/api/luna/chat`, async route => {
      chatBody = route.request().postDataJSON()
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          reply: `Mock fixture: ${cmd} command executed.`,
          mode: 'mock',
          source: 'mock-fixture',
          intent: cmd,
          fixture_id: `${cmd}-command`,
          warnings: ['Mock fixture response; no live provider was contacted.'],
        }),
      })
    })

    await openSignedIn(page, token, '/batisse')
    await expect(page.getByRole('status', { name: 'Furniture count' })).toBeVisible({ timeout: 30000 })
    await page.getByRole('button', { name: 'Walk inside' }).click()

    await page.keyboard.press('KeyL')
    const prompt = page.getByRole('dialog', { name: 'Talk to Luna' })
    await expect(prompt).toBeVisible()

    await prompt.getByRole('textbox').fill(cmd)
    await prompt.getByRole('textbox').press('Enter')

    await expect(page.getByText(`[Mock fixture] Mock fixture: ${cmd} command executed.`)).toBeVisible({ timeout: 30000 })
    expect(chatBody?.message).toBe(cmd)
    expect(chatBody?.intent).toBe(cmd)
  })
}
