import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'
import tailwindcss from '@tailwindcss/vite'

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'BRANDLENS_')
  return {
    plugins: [react(), tailwindcss()],
    server: {
      // Set BRANDLENS_API_PROXY_TARGET when the API uses a custom port.
      // BrandLens API default :8001. Keep :8000 free for the ARC vLLM SSH tunnel.
      // Allow Cloudflare quick tunnels (and similar) to hit the Vite host header.
      allowedHosts: true,
      proxy: { '/api': env.BRANDLENS_API_PROXY_TARGET || 'http://127.0.0.1:8001' },
    },
  }
})
