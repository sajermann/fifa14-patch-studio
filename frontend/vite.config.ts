import fs from 'node:fs'
import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

// Dev server proxies the API to the FastAPI backend (backend, port 8773; F14_API_PORT for another one)
const apiPort = process.env.F14_API_PORT ?? '8773'
// the app version lives only in the desktop app config (also used by the release workflow)
const tauriConfig = JSON.parse(fs.readFileSync(path.resolve(__dirname, '../desktop/src-tauri/tauri.conf.json'), 'utf-8'))

// Node cuts a request that takes more than 5 minutes to arrive, and a package to import can have more than 10 GB
const longUploads: Plugin = {
  name: 'long-uploads',
  configureServer(server) {
    if (server.httpServer && 'requestTimeout' in server.httpServer) server.httpServer.requestTimeout = 0
  },
}

export default defineConfig({
  plugins: [react(), tailwindcss(), longUploads],
  define: { __APP_VERSION__: JSON.stringify(tauriConfig.version) },
  resolve: { alias: { '@': path.resolve(__dirname, './src') } },
  server: { port: 5177, proxy: { '/api': `http://127.0.0.1:${apiPort}` } },
  // another backend = a second dev server: with the same cache, one erases the files the other is serving
  cacheDir: apiPort === '8773' ? 'node_modules/.vite' : `node_modules/.vite-${apiPort}`,
  build: { chunkSizeWarningLimit: 1500 },
})
