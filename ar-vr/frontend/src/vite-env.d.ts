/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_URL?: string
  readonly VITE_TRYON_FRONTEND_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
