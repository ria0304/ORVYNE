import { expect, test, type APIRequestContext } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const auth = (token: string) => ({ Authorization: `Bearer ${token}` })

async function register(request: APIRequestContext, name: string): Promise<string> {
  const email = `shared-rides-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.test`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: name },
  })
  expect(response.status()).toBe(201)
  return (await response.json()).access_token
}

test('two residents share a car through the seat board and hand over the wheel', async ({ browser, request }) => {
  const alice = await register(request, 'Ride Alice')
  const bob = await register(request, 'Ride Bob')
  const vehicleId = `shared-${Date.now().toString(36)}`
  const aliceContext = await browser.newContext()
  const bobContext = await browser.newContext()
  const alicePage = await aliceContext.newPage()
  const bobPage = await bobContext.newPage()
  try {
    await openSignedIn(alicePage, alice)
    await enterWorld(alicePage)
    await openSignedIn(bobPage, bob)
    await enterWorld(bobPage)

    await alicePage.getByRole('button', { name: 'Friends' }).click()
    const alicePanel = alicePage.getByRole('complementary', { name: 'Friends' })
    await alicePanel.getByLabel('Shared vehicle id').fill(vehicleId)
    await alicePanel.getByRole('button', { name: 'Start or join ride' }).click()
    await expect(alicePanel.getByText('Your seat in ' + vehicleId + ' is held.')).toBeVisible()
    await expect(alicePanel.getByText(/1\/4 seats/)).toBeVisible()
    await expect(alicePanel.getByRole('button', { name: 'Step out and hand over wheel' })).toBeVisible()

    await bobPage.getByRole('button', { name: 'Friends' }).click()
    const bobPanel = bobPage.getByRole('complementary', { name: 'Friends' })
    await expect(bobPanel.getByText(vehicleId)).toBeVisible({ timeout: 15000 })
    await bobPanel.getByRole('button', { name: 'Take a passenger seat' }).click()
    await expect(bobPanel.getByText('Your seat in ' + vehicleId + ' is held.')).toBeVisible()
    await expect(bobPanel.getByRole('button', { name: 'Leave seat' })).toBeVisible()

    await expect(alicePanel.getByText(/2\/4 seats/)).toBeVisible({ timeout: 15000 })
    await expect(alicePanel.getByText(/Passenger seat 1 ·/)).toBeVisible()

    await alicePanel.getByRole('button', { name: 'Step out and hand over wheel' }).click()
    await expect(bobPanel.getByRole('button', { name: 'Step out and hand over wheel' })).toBeVisible({ timeout: 15000 })
    await expect(bobPanel.getByText(/you hold the wheel/)).toBeVisible({ timeout: 15000 })

    await bobPanel.getByRole('button', { name: 'Step out and hand over wheel' }).click()
    await expect(alicePanel.getByText(/Parked · 0\/4 seats/)).toBeVisible({ timeout: 15000 })

    const session = await request.get(`${GATEWAY}/api/vehicles/${vehicleId}/session`, { headers: auth(alice) })
    const body = (await session.json()).session
    expect(body.parked).toBe(true)
    expect(body.occupants).toEqual([])
  } finally {
    await aliceContext.close()
    await bobContext.close()
  }
})
