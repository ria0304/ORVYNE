import { defineConfig } from 'vitest/config'

export default defineConfig({
  test: {
    include: ['src/**/*.test.ts'],
    exclude: ['node_modules/**', 'dist/**', 'tests/**'],
    // The district/world-navigation suites build and walk every venue and can
    // exceed Vitest's 5 s default while the machine is loaded. Give them room;
    // a genuine hang still fails well before the CI timeout.
    testTimeout: 20000,
  },
})
