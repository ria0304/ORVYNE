import { defineConfig } from '@playwright/test'
import baseConfig from './playwright.config'

/**
 * Pull-request smoke suite: the short, high-signal journeys that prove the
 * world boots, a second account can join, presence works and a home can be
 * visited. The full suite stays the nightly authority (playwright.config.ts).
 */
export default defineConfig({
  ...baseConfig,
  testMatch: [
    '**/game-destinations.spec.ts',
    '**/multiplayer.spec.ts',
    '**/presence.spec.ts',
    '**/home-visit.spec.ts',
  ],
})
