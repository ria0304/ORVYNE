import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Node's process global (vite.config runs under Node, not the browser bundle).
declare const process: { env: Record<string, string | undefined> }

const devPort = Number(process.env.ORVYNE_E2E_FRONTEND_PORT || 5173)
const previewPort = Number(process.env.ORVYNE_E2E_PREVIEW_PORT || 4173)

export default defineConfig({
  plugins: [react()],
  base: '/',
  server: {
    port: devPort,
    strictPort: true,
    host: true,
    fs: { allow: ['..'] },
  },
  preview: {
    port: previewPort,
    strictPort: true,
    host: true,
  },
  envDir: './',
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes('/node_modules/three/examples/')) return 'three-addons'
          if (id.includes('/node_modules/three/')) return 'three-core'
          if (id.includes('/node_modules/react/') || id.includes('/node_modules/react-dom/') || id.includes('/node_modules/scheduler/')) return 'react'
          if (id.includes('/node_modules/')) return 'vendor'
          if (id.includes('/src/game/world/')) return 'world'
          if (id.includes('/src/game/ui/')) return 'ui'
          return undefined
        },
      },
    },
  },
})
