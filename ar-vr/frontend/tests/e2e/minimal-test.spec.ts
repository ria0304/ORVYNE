import { test, expect } from '@playwright/test'

test.describe('Minimal test', () => {
  test('passes', async ({}) => {
    expect(true).toBe(true)
  })
})
})