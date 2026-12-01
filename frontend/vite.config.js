import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

const target = 'http://127.0.0.1:8000'

export default defineConfig({
  base: '/app/',
  plugins: [react(), tailwindcss()],
  test: { environment: 'jsdom', restoreMocks: true, unstubGlobals: true },
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': { target, changeOrigin: true, rewrite: path => path.replace(/^\/api/, '') },
    },
  },
  preview: {
    host: '127.0.0.1',
    proxy: {
      '^/(admin|appointments|automation|customers|services|health|sessions|chat|voice|transcribe|synthesize)(/|\\?|$)': {
        target, changeOrigin: true,
      },
    },
  },
})
