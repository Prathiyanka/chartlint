import { fileURLToPath, URL } from 'node:url'

import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  build: {
    // The Vega runtime (~830 kB) is lazy-loaded by VegaChart in its own chunk; the entry
    // chunk stays ~270 kB. Raise the warning limit so only real regressions are flagged.
    chunkSizeWarningLimit: 900,
  },
  server: {
    port: 5173,
    proxy: {
      // Forward API calls to the FastAPI dev server (uv run uvicorn chartlint_api.main:app)
      '/api': {
        target: process.env.CHARTLINT_API_URL ?? 'http://127.0.0.1:8000',
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    // Stylesheets are stubbed in tests, except index.css, which the contrast test reads.
    css: { include: [/index\.css/] },
  },
})
